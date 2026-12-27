#!/usr/bin/env python3
"""Root-ADB injector for placing a self-contained MAML MTZ on HyperOS 4.

This targets the HyperOS 4 Flutter/Rust launcher database layout observed on
Xiaomi 12S (mayfly), OS4.0.100.1.XEOCNXM.  It is a research tool, not a
replacement for Xiaomi's designer publishing pipeline.

Usage:
    python tools/maml_widget_injector.py --serial c78e81ef list
    python tools/maml_widget_injector.py --serial c78e81ef inject dist/NikkeLive.mtz
    python tools/maml_widget_injector.py --serial c78e81ef remove <product_uuid>
    python tools/maml_widget_injector.py --serial c78e81ef restore <backup_id>

The injector backs up the launcher database before stopping the launcher and
writing anything.  ADB must already be running as root (KernelSU/Magisk).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BACKUP_ROOT = ROOT / "tools" / "maml_injector_backups"
TEMP_ROOT = Path(os.environ.get("TEMP", os.environ.get("TMP", str(ROOT / ".cache")))) / "maml_injector"
REMOTE_HOME = "/data/user_de/0/com.miui.home"
REMOTE_RES_PARENT = f"{REMOTE_HOME}/files/maml/res/0"
REMOTE_CONFIG = f"{REMOTE_HOME}/files/maml/config"

ADB = "adb"
SERIAL: str | None = None
IS_ROOT = False


def adb_run(args: list[str], binary: bool = False, check: bool = True) -> subprocess.CompletedProcess:
    cmd = [ADB] + (["-s", SERIAL] if SERIAL else []) + args
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and p.returncode:
        sys.stderr.write(p.stderr.decode("utf-8", "replace"))
        raise RuntimeError(f"adb failed: {' '.join(args)}")
    return p


def sh(cmd: str, check: bool = True) -> str:
    """Run a root shell command.  Root adbd is used directly when available."""
    args = ["shell", cmd if IS_ROOT else "su -c " + json.dumps(cmd)]
    p = adb_run(args, check=check)
    return p.stdout.decode("utf-8", "replace").strip()


def pull(remote: str, local: Path) -> None:
    local.parent.mkdir(parents=True, exist_ok=True)
    adb_run(["pull", remote, str(local)])


def push(local: Path, remote: str) -> None:
    adb_run(["push", str(local), remote])


def find_launcher_db() -> str:
    out = sh("ls -1 /data/user_de/0/com.miui.home/databases/launcher*.db 2>/dev/null")
    candidates = [x.strip() for x in out.splitlines() if re.search(r"/launcher\d+x\d+\.db$", x.strip())]
    if not candidates:
        raise RuntimeError("No launcher<cols>x<rows>.db found; this launcher version is not supported")
    if len(candidates) > 1:
        raise RuntimeError("Multiple launcher databases found; extend this tool for the active layout: " + ", ".join(candidates))
    return candidates[0]


def device_home_uid(db_remote: str) -> int:
    out = sh(f"stat -c %u {db_remote}")
    return int(out.splitlines()[0])


def parse_mtz(path: Path) -> dict:
    raw = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        bad = z.testzip()
        if bad:
            raise RuntimeError(f"MTZ CRC failure: {bad}")
        names = z.namelist()
        if "description.xml" not in names:
            raise RuntimeError("MTZ is missing description.xml")
        widgets = [n for n in names if re.fullmatch(r"widget_(\d+)x(\d+)", n)]
        if not widgets:
            raise RuntimeError("MTZ has no outer widget_<cols>x<rows>; not an injectable MAML widget package")
        widget = widgets[0]
        wx, wy = map(int, re.fullmatch(r"widget_(\d+)x(\d+)", widget).groups())
        desc = ET.fromstring(z.read("description.xml"))

        def text(tag: str, default: str = "") -> str:
            return (desc.findtext(tag) or default).strip()

        title = text("title") or "MAML Widget"
        desc_text = text("description") or title
        type_tag = text("typeTag") or "theme_clock"
        try:
            version_code = int(text("version", "1"))
        except ValueError:
            version_code = 1
    # Stable id for a given payload; replacing the file with a new build gives
    # a new id, which avoids mixing an old cached resource with new frames.
    product_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "maml-inject:" + hashlib.sha256(raw).hexdigest()))
    return {
        "raw": raw, "title": title, "description": desc_text, "typeTag": type_tag,
        "versionCode": version_code, "widget": widget, "spanX": wx, "spanY": wy,
        "product_id": product_id, "mtzSizeKb": max(1, (len(raw) + 1023) // 1024),
        "authors": [("fallback", text("author") or "HyperosWaifu"), ("zh_CN", text("author") or "HyperosWaifu"), ("en_US", text("author") or "HyperosWaifu")],
        "designers": [("fallback", text("designer") or "HyperosWaifu"), ("zh_CN", text("designer") or "HyperosWaifu"), ("en_US", text("designer") or "HyperosWaifu")],
    }


def make_meta(info: dict, title_en: str | None = None) -> dict:
    title = info["title"]
    desc = info["description"]
    return {
        "authorMap": dict(info["authors"]),
        "autoTheme": False,
        "bindAction": "",
        "bindApp": "",
        "bindAppPermission": "",
        "desc": desc,
        "descMap": {"fallback": desc, "zh_CN": desc, "en_US": desc},
        "designerMap": dict(info["designers"]),
        "editable": False,
        "id": info["product_id"],
        "isCustomEdit": False,
        "title": title,
        "titleMap": {"fallback": title, "zh_CN": title, "en_US": title_en or title},
        "typeTag": info["typeTag"],
        "versionCode": info["versionCode"],
        "widgetCategory": "",
    }


def stage_package(info: dict, local_root: Path) -> tuple[Path, Path]:
    """Return (uuid directory to push, uuid.zip)."""
    uid = info["product_id"]
    ver = str(info["versionCode"])
    base = local_root / uid
    unpacked = base / ver / uid
    unpacked.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(info["raw"])) as z:
        z.extractall(unpacked)
    (base / ver / f"{uid}.zip").write_bytes(info["raw"])
    (unpacked / "meta.json").write_text(json.dumps(make_meta(info), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return base, base / ver / f"{uid}.zip"


def build_intent(info: dict, remote_zip: str) -> str:
    uid = info["product_id"]
    ver = info["versionCode"]
    title = urllib.parse.quote(info["title"], safe="")
    uri = urllib.parse.quote("file://" + remote_zip, safe="")
    tag = info["typeTag"].split(":", 1)[0]
    w, h = info["spanX"], info["spanY"]
    picker = "ma_" + hashlib.md5(f"{uid}:{ver}".encode()).hexdigest()[:20]
    # Same Android Intent URI field ordering as the installed Xiaomi gallery
    # MAML widget in the observed launcher database.
    return (
        f"intent:#Intent;i.mamlVer={ver};i.mamlConfigSpanX={w};S.pickerID={picker};"
        f"i.status=1;S.appName={title};i.mamlFlag=1;i.source=1003;"
        f"S.appPackage=com.miui.personalassistant;B.isSpecialShapeWidget=false;"
        f"S.mamlUri={uri};B.enableLayerAnimation=false;S.verName={ver};i.ver={ver};"
        f"i.mamlConfigSpanY={h};i.mamlSize={info['mtzSizeKb']};S.mamlTagCategory={tag};end"
    )


def db_columns(cur: sqlite3.Cursor) -> list[str]:
    return [r[1] for r in cur.execute("PRAGMA table_info(favorites)")]


def find_slot(cur: sqlite3.Cursor, w: int, h: int, cols: int, rows: int) -> tuple[int, int, int, bool]:
    """Return screen, x, y, new_screen_needed. Prefer the last screen."""
    screens = cur.execute("SELECT _id,screenOrder FROM screens ORDER BY screenOrder DESC,_id DESC").fetchall()
    occupied = cur.execute("SELECT screen,cellX,cellY,spanX,spanY FROM favorites WHERE container=-100").fetchall()
    for screen_id, _ in screens:
        cells = [(x, y, sx, sy) for sc, x, y, sx, sy in occupied if sc == screen_id]
        for y in range(0, rows - h + 1):
            for x in range(0, cols - w + 1):
                if all(x + w <= ox or ox + osx <= x or y + h <= oy or oy + osy <= y for ox, oy, osx, osy in cells):
                    return int(screen_id), x, y, False
    max_id, max_order = cur.execute("SELECT COALESCE(MAX(_id),0),COALESCE(MAX(screenOrder),-1) FROM screens").fetchone()
    return int(max_id) + 1, 0, 0, True


def modify_db(local_db: Path, info: dict, cols: int, rows: int, replace: bool = False) -> dict:
    con = sqlite3.connect(local_db)
    try:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("PRAGMA journal_mode=DELETE")
        cur = con.cursor()
        cols_names = db_columns(cur)
        required = {"_id", "title", "intent", "container", "screen", "cellX", "cellY", "spanX", "spanY",
                    "itemType", "appWidgetId", "uri", "itemFlags", "profileId", "label", "originWidgetId",
                    "product_id", "widgetConfigSpanX", "widgetConfigSpanY"}
        missing = required - set(cols_names)
        if missing:
            raise RuntimeError("Incompatible launcher favorites schema; missing: " + ", ".join(sorted(missing)))
        existing = cur.execute(
            "SELECT _id,screen,cellX,cellY,appWidgetId,originWidgetId FROM favorites "
            "WHERE itemType=19 AND product_id=?", (info["product_id"],)
        ).fetchall()
        if existing and not replace:
            raise RuntimeError("This MTZ is already installed. Use --replace to reinstall it, or remove it first.")
        replaced = bool(existing)
        if replaced:
            # Refresh in place: keep the user's chosen desktop page/slot and
            # internal widget IDs, and discard any accidental duplicate rows.
            new_id, screen, x, y, new_widget_id, origin_widget_id = existing[0]
            for duplicate_id, *_ in existing[1:]:
                cur.execute("DELETE FROM favorites WHERE _id=?", (duplicate_id,))
            new_screen = False
            existing_screen, existing_x, existing_y = int(screen), int(x), int(y)
        else:
            screen, x, y, new_screen = find_slot(cur, info["spanX"], info["spanY"], cols, rows)
            if new_screen:
                cur.execute("INSERT INTO screens(_id,title,screenOrder,screenType) VALUES(?,?,?,0)",
                            (screen, None, cur.execute("SELECT COALESCE(MAX(screenOrder),-1)+1 FROM screens").fetchone()[0]))
            new_id = cur.execute("SELECT COALESCE(MAX(_id),0)+1 FROM favorites").fetchone()[0]
            used = {r[0] for r in cur.execute("SELECT appWidgetId FROM favorites UNION SELECT originWidgetId FROM favorites")}
            new_widget_id = 101470004
            while new_widget_id in used:
                new_widget_id += 1
            origin_widget_id = new_widget_id
        uid = info["product_id"]
        ver = str(info["versionCode"])
        remote_base = f"{REMOTE_RES_PARENT}/{uid}/{ver}/{uid}"
        widget_uri = f"{remote_base}/{info['widget']}"
        remote_zip = f"{REMOTE_RES_PARENT}/{uid}/{ver}/{uid}.zip"
        row = {name: None for name in cols_names}
        row.update({
            "_id": new_id, "title": info["title"], "label": info["title"],
            "intent": build_intent(info, remote_zip), "container": -100,
            "extendContainer": -1, "isOnlySupportExtend": None,
            "screen": screen, "cellX": x, "cellY": y,
            "spanX": info["spanX"], "spanY": info["spanY"],
            "itemType": 19, "appWidgetId": new_widget_id,
            "isShortcut": None, "iconType": None, "iconPackage": None, "iconResource": None, "icon": None,
            "uri": widget_uri, "displayMode": None, "launchCount": None, "sortMode": 0,
            "itemFlags": 160, "profileId": 0, "appWidgetProvider": None,
            "originWidgetId": origin_widget_id, "product_id": uid,
            "widgetConfigSpanX": -1, "widgetConfigSpanY": -1,
        })
        names = list(row)
        if replaced:
            # Preserve placement, _id and both widget IDs; refresh content and metadata.
            update_names = [n for n in names if n not in ("_id", "screen", "cellX", "cellY", "appWidgetId", "originWidgetId")]
            cur.execute(
                f"UPDATE favorites SET {','.join(n + '=?' for n in update_names)} WHERE _id=?",
                [row[n] for n in update_names] + [new_id],
            )
        else:
            cur.execute(f"INSERT INTO favorites({','.join(names)}) VALUES({','.join('?' for _ in names)})", [row[n] for n in names])
        con.commit()
        ok = cur.execute("PRAGMA integrity_check").fetchone()[0]
        if ok != "ok":
            raise RuntimeError("Modified database failed integrity_check: " + str(ok))
        return {"row_id": new_id, "appWidgetId": new_widget_id, "screen": screen, "cellX": x, "cellY": y,
                "new_screen": new_screen, "replaced": replaced, "remote_res": remote_base, "remote_zip": remote_zip}
    finally:
        con.close()


def stop_home() -> None:
    # HyperOS restarts its HOME activity immediately after force-stop.  Suspend
    # the package for the maintenance window so it cannot reopen the database
    # with stale WAL contents while it is being replaced.
    sh("cmd package suspend --user 0 com.miui.home")
    for _ in range(20):
        sh("am force-stop com.miui.home", check=False)
        pid = sh("pidof com.miui.home", check=False)
        if not pid:
            return
        time.sleep(0.25)
    sh("cmd package unsuspend --user 0 com.miui.home", check=False)
    raise RuntimeError("Launcher did not stop; refusing to modify the database")


def start_home() -> None:
    sh("cmd package unsuspend --user 0 com.miui.home", check=False)
    sh("am start -W -a android.intent.action.MAIN -c android.intent.category.HOME -n com.miui.home/.launcher.Launcher", check=False)


def backup_db(db_remote: str, backup_id: str, info: dict | None = None, remove_resource_on_restore: bool = True) -> Path:
    path = BACKUP_ROOT / backup_id
    path.mkdir(parents=True, exist_ok=True)
    remote_backup = f"/data/local/tmp/maml_injector_{backup_id}"
    # Do the stop + snapshot in one root shell invocation.  HyperOS relaunches
    # its HOME process almost immediately, so waiting in a host-side loop
    # leaves a race; these few shell builtins finish before the relaunch opens
    # the original WAL again.
    sh(f"am force-stop com.miui.home; rm -rf {remote_backup}; mkdir -p {remote_backup}; cp -a {db_remote}* {remote_backup}/")
    for suffix in ("", "-wal", "-shm"):
        r = remote_backup + "/" + Path(db_remote).name + suffix
        if sh(f"[ -f {r} ] && echo yes || true", check=False) == "yes":
            pull(r, path / (Path(db_remote).name + suffix))
    meta = {"backup_id": backup_id, "db_remote": db_remote, "remote_backup": remote_backup}
    if info:
        meta.update({"product_id": info["product_id"], "remote_res": f"{REMOTE_RES_PARENT}/{info['product_id']}",
                     "versionCode": info["versionCode"], "remove_resource_on_restore": remove_resource_on_restore})
    (path / "backup.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def swap_database(db_source: str, db_remote: str) -> None:
    """Replace DB and clear stale WAL in one root shell while HOME restarts."""
    app_uid = device_home_uid(db_remote)
    sh(
        f"am force-stop com.miui.home; cp {db_source} {db_remote}; "
        f"rm -f {db_remote}-wal {db_remote}-shm; chown {app_uid}:{app_uid} {db_remote}; "
        f"chmod 600 {db_remote}; restorecon {db_remote}"
    )


def list_rows(as_json: bool = False) -> None:
    db_remote = find_launcher_db()
    if not as_json:
        print("Root:", IS_ROOT, "| DB:", db_remote)
    db_local = TEMP_ROOT / "list" / "launcher.db"
    shutil.rmtree(db_local.parent, ignore_errors=True)
    db_local.parent.mkdir(parents=True, exist_ok=True)
    # adb pull is binary-safe (adb shell cat may translate LF/CRLF and corrupt SQLite).
    for suffix in ("", "-wal", "-shm"):
        dst = db_local.parent / (db_local.name + suffix)
        adb_run(["pull", db_remote + suffix, str(dst)], check=False)
    con = sqlite3.connect(db_local)
    cur = con.cursor()
    rows = [
        {
            "id": r[0], "product_id": r[1], "title": r[2], "screen": r[3],
            "cellX": r[4], "cellY": r[5], "spanX": r[6], "spanY": r[7],
            "appWidgetId": r[8], "originWidgetId": r[9], "uri": r[10],
        }
        for r in cur.execute(
            "SELECT _id,product_id,title,screen,cellX,cellY,spanX,spanY,"
            "appWidgetId,originWidgetId,uri FROM favorites WHERE itemType=19 ORDER BY _id"
        )
    ]
    con.close()
    if as_json:
        print(json.dumps({"db": db_remote, "widgets": rows}, ensure_ascii=False))
    else:
        for r in rows:
            print((r["id"], r["product_id"], r["title"], r["screen"], r["cellX"], r["cellY"],
                   r["spanX"], r["spanY"], r["appWidgetId"], r["originWidgetId"], r["uri"]))


def inject(mtz: Path, replace: bool = False) -> None:
    info = parse_mtz(mtz)
    db_remote = find_launcher_db()
    m = re.search(r"launcher(\d+)x(\d+)\.db$", db_remote)
    cols, rows = int(m.group(1)), int(m.group(2))
    if info["spanX"] > cols or info["spanY"] > rows:
        raise RuntimeError(f"Widget {info['spanX']}x{info['spanY']} exceeds launcher grid {cols}x{rows}")
    uid = info["product_id"]
    backup_id = time.strftime("%Y%m%d_%H%M%S")
    work = TEMP_ROOT / backup_id
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    stage_base, _ = stage_package(info, work / "stage")

    print(f"[*] MTZ: {mtz.name} | {info['title']} | {info['spanX']}x{info['spanY']} | id={uid}")
    print("[*] Snapshotting launcher database and preparing payload...")
    try:
        # On a same-payload reinstall the row already exists, so a restored
        # snapshot must keep the staged resource directory.
        backup = backup_db(db_remote, backup_id, info, remove_resource_on_restore=not replace)
        print("[*] Backup:", backup)
        # Edit a copy; the directory under BACKUP_ROOT stays pristine for restore.
        edit_dir = work / "edit"
        edit_dir.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm"):
            src = backup / (Path(db_remote).name + suffix)
            if src.exists():
                shutil.copy2(src, edit_dir / src.name)
        local_db = edit_dir / Path(db_remote).name
        result = modify_db(local_db, info, cols, rows, replace=replace)
        print("[*] Launcher entry:", result)
        # Resource directory contains <uuid>/<version>/<uuid>/{description,meta,widget,zip}.
        sh(f"mkdir -p {REMOTE_RES_PARENT}")
        sh(f"rm -rf {REMOTE_RES_PARENT}/{uid}")
        if not result.get("replaced"):
            sh(f"rm -f {REMOTE_CONFIG}/config_{result['appWidgetId']}")
        push(stage_base, f"{REMOTE_RES_PARENT}/")
        remote_new_db = f"/data/local/tmp/maml_inject_new_{backup_id}.db"
        push(local_db, remote_new_db)
        app_uid = device_home_uid(db_remote)
        sh(f"chown -R {app_uid}:{app_uid} {REMOTE_RES_PARENT}/{uid}; restorecon -R {REMOTE_RES_PARENT}/{uid}")
        swap_database(remote_new_db, db_remote)
        print("[*] Resource and database written; waiting for launcher restart...")
    finally:
        start_home()
    time.sleep(4)
    pid = sh("pidof com.miui.home", check=False)
    print("[*] com.miui.home pid:", pid or "NOT RUNNING")
    if not pid:
        raise RuntimeError("Launcher did not start and may have rejected the entry; run restore " + backup_id)
    print(f"[*] Done. Roll back with: python {Path(__file__).name} restore {backup_id}")


def remove_product(product_id: str) -> None:
    db_remote = find_launcher_db()
    backup_id = "remove_" + time.strftime("%Y%m%d_%H%M%S")
    work = TEMP_ROOT / backup_id
    work.mkdir(parents=True, exist_ok=True)
    try:
        backup = backup_db(db_remote, backup_id)
        edit_dir = work / "edit"
        edit_dir.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm"):
            src = backup / (Path(db_remote).name + suffix)
            if src.exists():
                shutil.copy2(src, edit_dir / src.name)
        local_db = edit_dir / Path(db_remote).name
        con = sqlite3.connect(local_db)
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("PRAGMA journal_mode=DELETE")
        cur = con.cursor()
        rows = cur.execute("SELECT _id,title,appWidgetId FROM favorites WHERE itemType=19 AND product_id=?", (product_id,)).fetchall()
        if not rows:
            con.close()
            print("[*] No widget found for:", product_id)
            return
        for rid, title, wid in rows:
            cur.execute("DELETE FROM favorites WHERE _id=?", (rid,))
            sh(f"rm -f {REMOTE_CONFIG}/config_{wid}")
        con.commit()
        if cur.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Database failed integrity_check after removal")
        con.close()
        remote_new_db = f"/data/local/tmp/maml_inject_remove_{backup_id}.db"
        push(local_db, remote_new_db)
        swap_database(remote_new_db, db_remote)
        sh(f"rm -rf {REMOTE_RES_PARENT}/{product_id}")
        print("[*] Removed:", rows)
    finally:
        start_home()


def restore(backup_id: str) -> None:
    bdir = BACKUP_ROOT / backup_id
    meta = json.loads((bdir / "backup.json").read_text(encoding="utf-8"))
    db_remote = meta["db_remote"]
    try:
        work = TEMP_ROOT / ("restore_" + backup_id)
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True, exist_ok=True)
        local_db = work / Path(db_remote).name
        for suffix in ("", "-wal", "-shm"):
            src = bdir / (Path(db_remote).name + suffix)
            if src.exists():
                shutil.copy2(src, work / (Path(db_remote).name + suffix))
        con = sqlite3.connect(local_db)
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("PRAGMA journal_mode=DELETE")
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Backup database failed integrity_check")
        con.close()
        remote_tmp = f"/data/local/tmp/maml_restore_{backup_id}.db"
        push(local_db, remote_tmp)
        swap_database(remote_tmp, db_remote)
        if meta.get("product_id") and meta.get("remove_resource_on_restore", True):
            sh(f"rm -rf {meta['remote_res']}")
        print("[*] Restored launcher database from snapshot:", backup_id)
    finally:
        start_home()


def main() -> None:
    global SERIAL, IS_ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_list = sub.add_parser("list")
    p_list.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    p_inj = sub.add_parser("inject")
    p_inj.add_argument("mtz", type=Path)
    p_inj.add_argument("--replace", action="store_true", help="reinstall/repair an existing same-product widget in place")
    p_rm = sub.add_parser("remove")
    p_rm.add_argument("product_id")
    p_res = sub.add_parser("restore")
    p_res.add_argument("backup_id")
    args = ap.parse_args()
    SERIAL = args.serial
    ident = sh("id")
    IS_ROOT = "uid=0(root)" in ident
    if not IS_ROOT:
        raise SystemExit("Root ADB is required (and su is not available)")
    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        if args.cmd == "list":
            list_rows(args.json)
        elif args.cmd == "inject":
            inject(args.mtz.resolve(), replace=args.replace)
        elif args.cmd == "remove":
            remove_product(args.product_id)
        elif args.cmd == "restore":
            restore(args.backup_id)
    except (RuntimeError, OSError, sqlite3.Error) as exc:
        print("ERROR:", exc, file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
