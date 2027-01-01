#!/usr/bin/env python3
"""Read-only root-ADB telemetry snapshot for MAML animation experiments.

The script does not reset counters or change device settings. Run it before
and after a playback segment and compare the saved JSON snapshots.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time


def adb(serial: str, args: list[str], timeout: int = 30) -> str:
    p = subprocess.run(["adb", "-s", serial] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    return p.stdout.decode("utf-8", "replace").strip()


def shell(serial: str, command: str, timeout: int = 30) -> str:
    return adb(serial, ["shell", command], timeout)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial", required=True)
    ap.add_argument("--label", default="snapshot")
    ap.add_argument("--out", type=Path, default=Path("snapshots"))
    args = ap.parse_args()
    s = args.serial
    now = time.time()
    props = shell(s, "getprop ro.product.model; getprop ro.product.device; getprop ro.mi.os.version.name; getprop ro.build.version.incremental; getprop ro.build.version.release").splitlines()
    while len(props) < 5:
        props.append("")
    pkg = shell(s, "dumpsys package com.miui.home | grep -m1 versionName=")
    pid = shell(s, "pidof com.miui.home").split()[0] if shell(s, "pidof com.miui.home").strip() else ""
    data = {
        "label": args.label, "epoch": now, "serial": s,
        "model": props[0], "device": props[1], "os": props[2], "incremental": props[3], "android": props[4],
        "launcher_version": pkg.split("=", 1)[-1], "home_pid": pid,
    }
    if pid:
        rollup = shell(s, f"cat /proc/{pid}/smaps_rollup")
        data["smaps_rollup"] = {k: v.strip() for k, v in (line.split(":", 1) for line in rollup.splitlines() if ":" in line)}
        maps = shell(s, f"grep -E 'libapp|rust_maml|libapp_launcher' /proc/{pid}/maps | head -12")
        data["maml_maps"] = maps.splitlines()
    gfx = shell(s, "dumpsys gfxinfo com.miui.home framestats", timeout=45)
    data["gfx_summary_lines"] = [line.strip() for line in gfx.splitlines() if re.search(r"Total frames rendered|Janky frames|50th percentile|90th percentile|95th percentile|99th percentile|Number Missed Vsync|Number High input latency|Number Slow UI thread|Number Slow bitmap uploads|Number Slow issue draw commands|HISTOGRAM", line)][:40]
    layers = shell(s, "dumpsys SurfaceFlinger --list | grep -E 'miui.home|Maml|MAML' | head -20")
    data["surface_layers"] = layers.splitlines()
    data["raw_gfxinfo"] = gfx
    args.out.mkdir(parents=True, exist_ok=True)
    dest = args.out / f"{args.label}.json"
    dest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    pretty = {k: v for k, v in data.items() if k != "raw_gfxinfo"}
    print(json.dumps(pretty, ensure_ascii=False, indent=2))
    print("saved", dest)


if __name__ == "__main__":
    main()
