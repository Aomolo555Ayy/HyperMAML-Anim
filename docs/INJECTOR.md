# Root ADB MAML widget injector

`tools/maml_widget_injector.py` places a self-contained MAML MTZ directly into the HyperOS launcher's native MAML widget storage. It was built because direct MTZ import through Theme Manager does not register third-party MAML widgets with the home-screen picker, while the usual community route depends on replacing `com.miui.personalassistant` with a version-specific designer build.

## Verified environment

- Device: Xiaomi 12S (`2206123SC` / `mayfly`)
- OS properties: `ro.mi.os.version.name=OS4.0`, Android 17 / SDK 37, incremental `OS4.0.100.1.XEOCNXM`
- Launcher: `com.miui.home` `RELEASE-8.01.03.1032-261123-12102056-R`
- Launcher process maps `librust_maml_sdk.so` from `/system_ext/lib64/`; the desktop is a Flutter/Dart + Rust MAML implementation.
- Launcher database: `/data/user_de/0/com.miui.home/databases/launcher4x6.db`
- Root: KernelSU 4.2.0-rc3, ADB shell `uid=0`

This is a version-specific research implementation. Other HyperOS builds may rename the database, change `favorites` columns, allocate different internal IDs, or validate the item through an additional cache.

## How it works

1. Parse the outer MTZ and find `widget_<cols>x<rows>`.
2. Derive a stable UUIDv5 `product_id` from the MTZ SHA-256, so rebuilding with different bytes creates a separate entry.
3. Stage the launcher's runtime cache layout:

```text
/data/user_de/0/com.miui.home/files/maml/res/0/<uuid>/
└── <version>/
    ├── <uuid>.zip
    └── <uuid>/
        ├── description.xml
        ├── meta.json
        ├── preview/
        └── widget_4x4
```

4. Snapshot the live launcher database and WAL in a single root shell right after `am force-stop com.miui.home`.
5. Modify a local copy of the snapshot with SQLite: checkpoint WAL, switch to rollback journal, calculate a free rectangular slot on a home-screen page, insert one `favorites` row, verify `PRAGMA integrity_check`.
6. Push the resource tree and modified database. In one short root shell, stop HOME again, copy the new database over the live one, delete old WAL/SHM, restore UID ownership and SELinux context.
7. Start `com.miui.home`, wait, verify the process, then read the database back.

Stopping HOME without a quick database swap is racy on this build because the system relaunches it almost immediately. The tool does not wait in a long host-side loop; all time-critical operations are grouped inside one device-side shell command.

## Database row template

The device already contained a native MAML AppWidget row (Xiaomi Gallery "Selected photos") with:

```text
itemType = 19
container = -100
itemFlags = 160
appWidgetProvider = NULL
widgetConfigSpanX = -1
widgetConfigSpanY = -1
intent = intent:#Intent;i.mamlVer=...;i.mamlConfigSpanX=...;S.pickerID=...;...
uri = /data/user_de/0/com.miui.home/files/maml/res/0/<uuid>/<version>/<uuid>/widget_2x2
```

The injector writes the same shape. `appWidgetId` is an internal positive integer chosen above existing values; it is not registered through Android's AppWidgetService. `originWidgetId` is set to the same fresh ID. The intent URI mirrors the observed field order while pointing `mamlUri` at the staged local zip.

The observed database had `screens = 1,2,3`, 4 columns x 6 rows. The injector chose screen 3, `(x=0,y=1)`, spanning 4x4 for the first build; the same slot was reused for v2 after the v1 row was removed. A later live read showed the launcher had normalized the active v2 row to `(x=0,y=0)`, so always treat the database as the source of truth rather than assuming the original target slot stays fixed.

## Commands

Requires Python 3.10+ and `adb` in PATH, with a rooted device connection.

```bash
python tools/maml_widget_injector.py --serial <SERIAL> list
python tools/maml_widget_injector.py --serial <SERIAL> inject dist/NikkeLive.mtz
python tools/maml_widget_injector.py --serial <SERIAL> remove <product_id>
python tools/maml_widget_injector.py --serial <SERIAL> restore <backup_id>
```

Snapshots are stored under `tools/maml_injector_backups/<timestamp>/` and are git-ignored because they contain the user's personal home-screen layout.

`list --json` returns the same rows in machine-readable form and is used by the GUI.

## GUI front end

`tools/maml_studio.py` wraps the same commands in a desktop interface. It does not duplicate database logic; the GUI streams the CLI output, updates tables from `list --json`, reads restore-point metadata locally, and handles confirmations plus busy-state locking. See [GUI.md](GUI.md).

## Rollback

Every successful snapshot can be restored:

```bash
python tools/maml_widget_injector.py --serial <SERIAL> restore 20261227_213719
```

`restore` checkpoints the backup into one clean database, pushes it, restores ownership/SELinux context, removes the injected `<uuid>` resource directory recorded in `backup.json`, and restarts HOME.

## Known risks

- Direct edits to a live launcher database are inherently riskier than an API call. Keep the generated backups and avoid clearing launcher data manually.
- Removing a widget while the launcher is actively writing could race; use the `remove` command, not raw SQL.
- Upgrading `.mtz` bytes creates a new `product_id`; remove the old version before injecting the new one to avoid two entries.
- The tool does not bypass paid-widget licensing and should not be presented as a generic piracy utility.
- HyperOS OTA may change the schema; treat this as a reference implementation to adapt, not a permanent ABI.
