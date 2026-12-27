# HyperMAML Studio GUI

![Studio](images/injector-gui.png)

## Launch

Windows release: extract `HyperMAML-Studio-Portable-v1.0.1.zip` and run `HyperMAML-Studio-Portable.exe`. ADB is bundled; building from WebM requires `ffmpeg` and `ffprobe` in `PATH`.

Source mode:

```bash
python -m pip install -r requirements.txt
python tools/maml_studio.py
python tools/maml_studio.py --serial <SERIAL>
python tools/maml_studio.py --demo
```

`--demo` uses a read-only mock phone for UI preview. `--screenshot PATH` captures the client area and exits. `--adb PATH` overrides the ADB executable.

## Main window

- **Device picker** — ADB serial/model, HyperOS version, Android version and root state.
- **Widget package** — preview, title, span, package size, frame count, typeTag, version, product UUID and path.
- **Installed on device** — all MAML widgets in `launcher<cols>x<rows>.db` with desktop page, column, row, span, widget ID and product UUID.
- **Restore points** — snapshots in `maml_injector_backups/` beside the EXE (or in `tools/` in source mode).
- **Activity** — live, timestamped log of device and injector actions.

### Buttons

| Button | Result |
|---|---|
| Refresh / Reload | Read-only device, database and snapshot refresh |
| Browse MTZ | Load an existing widget package |
| Install to Desktop | Install a new package with confirmation and automatic snapshot |
| Reinstall Widget | Same product already installed: refresh payload in place, keeping page, slot, IDs and saved configuration |
| Remove Selected | Delete the selected widget row, resources and config |
| Restore Selected | Roll launcher database back to a saved snapshot |
| + Create MTZ from WebM | Open the integrated authoring dialog |

Only one write/build task runs at a time. The main window remains responsive while work runs in a worker thread.

## Create MTZ from WebM

![WebM builder](images/webm-builder.png)

1. Browse to the **Normal animation** WebM and **Action animation** WebM. Transparent VP8 with `alpha_mode=1` is the intended input.
2. Set the widget title.
3. Choose **Desktop widget size**: `4x4` or `2x2`.
4. Choose **Frame resolution**: `Auto` (4x4 -> 512 px, 2x2 -> 320 px) or a manual square value 320–768 px.
5. Choose **Target frame rate**: 24, 30 or 60 fps.
6. Choose **WebP quality**: Compact 76, Balanced 84, High 90, Maximum 94.
7. Pick the output `.mtz` path and click **Build MTZ**.

The progress is streamed into the build log. On success the new package is loaded into the workbench, where it can be installed immediately. Inputs are aspect-fitted onto a transparent square canvas; they do not need to be 1233x1233.

## Packaged runtime

The portable EXE bundles Python, Tk, Pillow, NumPy, the injector, the WebM builder and platform-tools ADB. FFmpeg remains external because of its size. In frozen mode the GUI calls the injector module in-process; diagnostics, snapshots and output go to the portable folder:

```text
HyperMAML-Studio-Portable.exe
_internal/                 runtime, bundled sample, adb
maml_injector_backups/     created on first inject
output/                    default MTZ build destination
```
