# HyperMAML-Anim

**HyperMAML Studio — create transparent animated MAML widgets for HyperOS 4 and install them as native home-screen MTZ widgets.**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20HyperOS%204-5EEAD4)

HyperMAML Studio is a Windows desktop workbench and root-ADB toolkit. Import a transparent idle WebM and action WebM, choose the widget size and target frame rate, build a standard MAML `.mtz`, then register it directly with the HyperOS launcher as a native widget.

## Studio

![HyperMAML Studio](docs/images/injector-gui.png)

### Create from two transparent WebM clips

![WebM builder dialog](docs/images/webm-builder.png)

- Select a **normal/idle** WebM and an **action** WebM; VP8 alpha is supported.
- Pick a **4x4** or **2x2** widget. Auto resolution maps 4x4 to 512 px and 2x2 to 320 px; 320–768 px manual values are available.
- Choose **24 / 30 / 60 fps** timeline pacing and WebP quality 76–94.
- The builder decodes with `libvpx`, trims/resamples to the target cadence, preserves aspect ratio on a transparent square canvas, applies premultiplied-alpha Lanczos resizing, blends the loop/transition seams, writes nested MAML ZIPs, and emits a ready `.mtz`.
- Built packages load straight back into the Studio workbench for preview and one-click installation.

### Inject as a real HyperOS MAML widget

- Detects rooted ADB devices and displays model, HyperOS version and root status.
- Shows every MAML widget in the launcher database: title, desktop page/column/row, span, widget ID and product UUID.
- **Install**, **Reinstall / Repair**, **Remove** and **Restore snapshot** actions with confirmation dialogs.
- Before every write, snapshots the launcher database. Restore points are listed in the GUI; same-payload reinstall keeps the widget's position and configuration.
- Threaded backend, progress indicator, colored activity log and `list --json` automation support.

## Quick start — Windows portable

1. Download `HyperMAML-Studio-Portable-v1.0.1.zip` from [Releases](https://github.com/Aomolo555Ayy/HyperMAML-Anim/releases/latest) and extract it.
2. Enable **USB debugging** and **root ADB** on a rooted HyperOS 4 phone, then connect USB.
3. Run `HyperMAML-Studio-Portable.exe`. ADB is bundled.
4. To build a new widget, install FFmpeg with `ffmpeg` and `ffprobe` in `PATH` (for example `winget install Gyan.FFmpeg` or a static FFmpeg build), then click **+ Create MTZ from WebM**.
5. To install, choose an MTZ, click **Install to Desktop** and confirm. The desktop restarts and the widget appears on a free slot. For the included NIKKE demo, the current build is `dist/NikkeLive.mtz`, product `3dad7dc0-1ee6-5a99-9eb2-bc38e53096d4`.

The portable folder keeps launcher snapshots in `maml_injector_backups/` beside the EXE and built MTZ files in `output/`.

## Included widget

![NIKKE widget preview](dist/NikkeLive-preview.png)

- **4x4 transparent MAML widget**, no backplate.
- Normal: 82 frames at 30 fps, 2.733 s loop.
- Tap: one-shot action, 82 frames at 30 fps, cross-faded from and back to rest, then idle restarts.
- Current 512x512 RGBA WebP build: **15,196,704 bytes**, SHA-256 `21d438c3e6c03eb3980f9056a1c9c5078aab9c52d9435dd6f75e1a47dcca51b6`.
- **[dist/NikkeLive.mtz](dist/NikkeLive.mtz)**

## Repository layout

```text
tools/maml_studio.py              Desktop GUI + integrated WebM builder dialog
tools/webm_builder.py             Generic transparent WebM -> MAML MTZ pipeline
tools/maml_widget_injector.py     Root ADB launcher injector / CLI
tools/build_nikke_widget.py       Reproducible demo asset builder
tools/validate_nikke_widget.py    Offline ZIP / alpha / continuity validator
widget/                           Demo manifest and description source
normal.webm, action.webm          Demo transparent clips
dist/NikkeLive.mtz                Current demo package
packaging/studio.ico              Windows application icon
docs/GUI.md                       Studio usage
docs/INJECTOR.md                  Launcher injection guide
docs/ARCHITECTURE.md              Format and runtime notes
ROADMAP.md, CHANGELOG.md, LICENSE
```

## Source mode

Requirements: Python 3.10+, `Pillow`, `numpy`; `ffmpeg`/`ffprobe` with `libvpx` for building video; `adb` and root on the phone for installation.

```bash
python -m pip install -r requirements.txt
python tools/maml_studio.py
python tools/maml_studio.py --serial <SERIAL>
```

Headless equivalents:

```bash
python tools/webm_builder.py --normal normal.webm --action action.webm --output dist/MyWidget.mtz --title "My Widget" --span 4x4 --size 512 --fps 30 --quality 84
python tools/maml_widget_injector.py --serial <SERIAL> inject dist/MyWidget.mtz
python tools/maml_widget_injector.py --serial <SERIAL> inject --replace dist/NikkeLive.mtz
python tools/maml_widget_injector.py --serial <SERIAL> list --json
python tools/maml_widget_injector.py --serial <SERIAL> remove <PRODUCT_UUID>
python tools/maml_widget_injector.py --serial <SERIAL> restore <BACKUP_ID>
```

## MTZ injector guide

See **[docs/INJECTOR.md](docs/INJECTOR.md)** for the complete guide: requirements, database layout, free-slot placement, backup/rollback, reinstall behavior and compatibility notes. Typical HyperOS 4 database:

```text
/data/user_de/0/com.miui.home/databases/launcher4x6.db
/data/user_de/0/com.miui.home/files/maml/res/0/<uuid>/<version>/<uuid>/{widget_4x4,meta.json}
```

The injector runs only over root ADB and targets HyperOS 4's SQLite MAML storage. It is independent of the system For Designers assistant, does not modify system APKs, and does not bypass paid-widget licensing.

## License

Code and original documentation: MIT, Copyright (c) 2026 Aomolo555Ayy. Demo artwork/video supplied for the NIKKE example remains the property of its respective rights holders; replace the demo clips before distributing commercial or public widgets.
