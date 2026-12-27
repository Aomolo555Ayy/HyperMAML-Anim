# MTZ Injector Guide

`tools/maml_widget_injector.py` registers a self-contained MAML `.mtz` as a native home-screen widget on HyperOS 4. The GUI uses the same implementation.

## Requirements

- Rooted HyperOS 4 phone (KernelSU, Magisk or equivalent) with root granted to ADB shell.
- USB debugging enabled and the computer authorized.
- Windows release includes ADB. Source mode needs `adb` in `PATH`.

## Target storage

Tested launcher layout on Xiaomi 12S / OS4.0 / Android 17:

```text
/data/user_de/0/com.miui.home/databases/launcher4x6.db
/data/user_de/0/com.miui.home/files/maml/res/0/
└── <uuid>/<version>/
    ├── <uuid>.zip
    └── <uuid>/
        ├── description.xml
        ├── meta.json
        ├── preview/
        └── widget_4x4   (or widget_2x2)
```

The database row uses the native MAML shape: `itemType=19`, `container=-100`, `itemFlags=160`, `appWidgetProvider=NULL`, `product_id=<uuid>`, `uri=<extracted widget path>` and MAML-specific intent extras. `appWidgetId` is a launcher-internal positive ID and is not bound through Android AppWidgetService.

## Install

```bash
python tools/maml_widget_injector.py --serial <SERIAL> inject path/to/widget.mtz
```

Procedure:

1. Parse the outer MTZ and its `description.xml`; derive a stable UUIDv5 product ID from the package hash.
2. Build the launcher cache tree locally (`<version>` from description version, generated `meta.json`).
3. Snapshot the live launcher database and WAL after stopping `com.miui.home`.
4. Choose a free rectangular slot on the last desktop page, or create a new page when needed.
5. Insert one MAML row while preserving SQLite integrity (`PRAGMA integrity_check`).
6. Push resources and the replacement database, restore `com.miui.home` UID ownership and SELinux context, clear stale WAL/SHM, restart HOME.
7. Confirm the HOME process is alive.

## Reinstall / repair

```bash
python tools/maml_widget_injector.py --serial <SERIAL> inject --replace path/to/widget.mtz
```

For an already installed product ID, the existing row is updated in place: desktop page, column, row, internal widget IDs and saved configuration are preserved. The cached resource directory is rewritten. Studio automatically uses this mode when the loaded package is already installed and labels the action **Reinstall Widget**.

## Remove

```bash
python tools/maml_widget_injector.py --serial <SERIAL> remove <PRODUCT_UUID>
```

Snapshots first, removes the favorites row(s), config file and cached resource directory, then restarts HOME.

## Restore

```bash
python tools/maml_widget_injector.py --serial <SERIAL> restore <BACKUP_ID>
```

Checkpoints the snapshot database, replaces the live DB, restores ownership/context, removes the injected resource only when the snapshot was made before a fresh install, and restarts HOME. Layout changes made after the snapshot are rolled back.

## Backups

Snapshots live in `tools/maml_injector_backups/<timestamp>/` in source mode, or `maml_injector_backups/` beside the portable EXE. Each contains `backup.json` plus the database/WAL/SHM copy. These folders contain personal desktop layout data and are excluded from version control.

## Automation

```bash
python tools/maml_widget_injector.py --serial <SERIAL> list --json
```

Returns `{ "db": "...", "widgets": [{id, product_id, title, screen, cellX, cellY, spanX, spanY, appWidgetId, originWidgetId, uri}] }`.

## Compatibility and safety

- Implemented for the HyperOS 4 launcher SQLite schema. Other HyperOS releases, tablets or launcher layouts may differ; inspect `favorites` columns before adapting.
- HOME relaunches quickly after force-stop; the injector performs stop + swap inside one root shell command.
- Always keep snapshots until the widget is confirmed working.
- Root ADB access is required. No system APK is modified.
- The tool does not bypass paid-widget or theme licensing.
