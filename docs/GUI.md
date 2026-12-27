# HyperMAML Studio GUI

**Screenshot:** [injector-gui.png](images/injector-gui.png)

HyperMAML Studio is the desktop workflow for the root-ADB MAML injector. It is built with Python's standard Tkinter toolkit and Pillow; it launches the existing CLI as a subprocess instead of keeping a second copy of the database code.

## Launch

From the repository root, with a rooted device connected and USB debugging authorized:

```powershell
python -X utf8 tools/maml_studio.py
```

Optional arguments:

```text
--serial <SERIAL>     preselect a specific ADB device
--adb <PATH>          custom adb executable (default: adb from PATH)
--demo                read-only mock device, useful for UI development
--screenshot PATH     capture the client area and exit
```

The GUI requires the same dependencies as the rest of the repo for its preview (`Pillow`); Tkinter ships with the normal python.org Windows installer. On Linux, install the distro's `python3-tk` package if Tk is missing.

## Layout

- **Header / device picker** — serial or model, HyperOS property, root badge in the footer. The device list refreshes on demand.
- **Widget package** — preview artwork, title, 4x4 span, package size, frame count, typeTag, version, product UUID and relative path. `Browse MTZ` accepts any outer widget package the validator understands.
- **Installed on device** — every `itemType=19` MAML row from the launcher database: title, desktop page / column / row, span, widget ID and product UUID. The matching live widget is selected after refresh.
- **Restore points** — local injector snapshots under `tools/maml_injector_backups`, with creation time, kind (`Before injection`, `Before removal` or `Snapshot`) and a short reference. The full backup ID remains the tree item key used for restore.
- **Activity** — timestamped, colorized log of device discovery and streamed injector output.
- **Status bar** — readiness, restoring-point count and an indeterminate progress indicator while a task is running.

## Actions and safety

| Action | Behavior |
|---|---|
| Refresh / Reload | Read-only: `adb devices`, `getprop`, `list --json`, local backup metadata |
| Browse MTZ | Parses description and nested ZIP locally; never touches the phone |
| Install to Desktop | Confirmation dialog, then `inject <mtz>`; automatic DB snapshot and post-success refresh |
| Remove Selected | Confirmation dialog with widget title and slot, then `remove <product_id>` |
| Restore Selected | Warning that layout changes after the snapshot are lost, then `restore <backup_id>` |
| Clear | Clears only the GUI activity list |

Only one write task can run at a time. While busy, install/remove/restore/browse/device controls are disabled. The command continues in a worker thread; the Tk main loop only consumes queue events.

## Demo and documentation capture

```powershell
python -X utf8 tools/maml_studio.py --demo --screenshot docs/images/injector-gui.png --capture-delay 2.2
```

`--demo` supplies a mock Xiaomi 12S, two English-named widgets and two restore points. Mutating actions only emit a read-only notice. On Windows, `--screenshot` uses `PrintWindow` on the Tk client handle so floating IME previews and taskbar thumbnails do not cover the capture; other platforms use Pillow `ImageGrab`.

## Real-device smoke test

The GUI was launched against the connected `c78e81ef` device without pressing any mutating button. It displayed:

- device model `2206123SC`, codename `mayfly`, `OS4.0`, Android 17, root true;
- two MAML widgets: the Xiaomi built-in 2x2 widget and `NIKKE 流光伙伴` at page 3, 4x4, widget ID `101470004`;
- four restore points under `tools/maml_injector_backups`.

The visual screenshot in the README uses `--demo` so all UI text is English and no private device layout is exposed.
