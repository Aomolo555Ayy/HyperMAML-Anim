# HyperMAML-Anim

**Animated, transparent MAML widgets for HyperOS 4 — with a working root-ADB installer.**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

HyperMAML-Anim is both a reference widget and a toolkit. The included demo turns two transparent WebM clips into a 4x4 native MAML home-screen widget: the idle clip loops continuously, a tap plays a one-shot action, and the widget returns to idle. The repository also contains the root-only injector that made the widget appear in the HyperOS launcher without replacing the system Smart Assistant.

## Demo

![NIKKE widget preview](dist/NikkeLive-preview.png)

- **[Download the current widget MTZ](dist/NikkeLive.mtz)** — 15,196,704 bytes, 512x512 RGBA WebP frames.
- **SHA-256:** `21d438c3e6c03eb3980f9056a1c9c5078aab9c52d9435dd6f75e1a47dcca51b6`
- **[First 600px build, archived](dist/archive/NikkeLive-v1-600.mtz)** — kept for performance comparison.
- Preview background is opaque for presentation; the actual widget has no backplate.

## What works

- 4x4 transparent MAML widget with no background element.
- Normal idle loop: 82 frames at 30 fps, 2.733 seconds per cycle.
- Tap anywhere on the widget to play a 2.733-second action; repeated taps during playback are ignored.
- The action fades from the rest pose and back to rest; its first and last output frames are byte-identical to idle frame 0.
- Idle loop seam is smoothed by blending the final eight frames toward frame 0; the wrap discontinuity is zero.
- Root ADB injector tested on a connected Xiaomi 12S (`2206123SC` / `mayfly`) running HyperOS 4 / Android 17. It backs up the launcher database, registers the MAML widget, stages runtime resources and restarts HOME. Remove and restore commands are included.

## HyperMAML Studio GUI

![HyperMAML Studio injector GUI](docs/images/injector-gui.png)

The root injector now has a desktop workbench. Launch it with `python -X utf8 tools/maml_studio.py` (or pass `--serial <SERIAL>`).

- Connected-device picker with model, HyperOS version and root status.
- MTZ package workbench with artwork preview, title chips, frame count, typeTag, version and product UUID.
- Live table of widgets already registered in the launcher database, including desktop page / column / row.
- Restore-point browser for local database snapshots, guarded by confirmation dialogs.
- Threaded CLI backend with busy-state locking, color-coded activity log and automatic refresh after writes.
- `--demo` read-only mode and `--screenshot` for docs/CI. The live GUI was smoke-tested against the connected phone and listed both widgets plus four snapshots without modifying it.

See [docs/GUI.md](docs/GUI.md) for controls, safety behavior and screenshot mode.

## Repository layout

```text
dist/NikkeLive.mtz                 Current 512px widget artifact
dist/NikkeLive-preview.png         Picker / store preview
dist/archive/NikkeLive-v1-600.mtz  First build, useful for benchmarks
normal.webm, action.webm           Demo source clips (VP8 alpha, 1233x1233)
widget/manifest.xml                MAML runtime logic
widget/description.xml             MTZ metadata
tools/build_nikke_widget.py        WebM -> RGBA WebP -> nested MTZ pipeline
tools/validate_nikke_widget.py     Offline ZIP, alpha and continuity checks
tools/maml_widget_injector.py      Root ADB HyperOS launcher injector
tools/maml_studio.py               HyperMAML Studio desktop GUI
docs/ARCHITECTURE.md               Asset pipeline, MAML logic, memory model
docs/INJECTOR.md                   Database schema, swap procedure, rollback
docs/GUI.md                        GUI usage, demo mode and smoke-test notes
docs/RESEARCH.md                   Device audit and community research
ROADMAP.md                         Planned widget and injector improvements
CHANGELOG.md                       Release history
```

## Quick start

### 1. Root ADB injection (verified on the test device)

Requirements: Python 3.10+, `adb` in `PATH`, a rooted HyperOS 4 device, and USB debugging authorized. The injector uses only the Python standard library.

```bash
python tools/maml_widget_injector.py --serial <SERIAL> list
python tools/maml_widget_injector.py --serial <SERIAL> inject dist/NikkeLive.mtz
```

Or do the same interactively:

```bash
python -X utf8 tools/maml_studio.py --serial <SERIAL>
```

The tool snapshots the launcher database, selects a free rectangular slot, writes the cached package layout, inserts one `favorites` row with `itemType=19`, and restarts HOME. The returned output includes a `product_id` and a backup ID. For the current build:

```text
product_id = 3dad7dc0-1ee6-5a99-9eb2-bc38e53096d4
```

Remove or roll back:

```bash
python tools/maml_widget_injector.py --serial <SERIAL> remove 3dad7dc0-1ee6-5a99-9eb2-bc38e53096d4
python tools/maml_widget_injector.py --serial <SERIAL> restore <backup_id>
```

This is a version-specific reference implementation, not an official Xiaomi installation API. Read [docs/INJECTOR.md](docs/INJECTOR.md) before using it on another build. Launcher database snapshots contain personal layout data and are excluded from version control.

### 2. Rebuild from source

Requirements: Python 3.10+, Pillow, numpy, and an FFmpeg build with `libvpx` for VP8 alpha decoding.

```bash
python -m pip install -r requirements.txt
python tools/build_nikke_widget.py --size 512 --quality 84
python tools/validate_nikke_widget.py
```

Large decoded intermediates stay under the OS temporary directory (`nikke_widget_build_final`), never in the repository. Build settings and blend windows are constants at the top of `tools/build_nikke_widget.py`.

### 3. Other HyperOS devices

The common community path is a version-matched "For Designers" Smart Assistant APK: install it, open its launcher icon, import the MTZ, then add the widget from the home screen. The public Xiaomi tools page currently distributes an old alpha build; OS4-compatible designer builds were circulated by community authors. This route is less invasive but depends on the exact Smart Assistant version. See [docs/RESEARCH.md](docs/RESEARCH.md).

## Asset pipeline

| Property | Source normal.webm | Source action.webm | Output normal | Output action |
|---|---|---|---|---|
| Codec | VP8 + alpha (`alpha_mode=1`) | VP8 + alpha | RGBA WebP | RGBA WebP |
| Resolution | 1233x1233 | 1233x1233 | 512x512 | 512x512 |
| Frames | 82 | 163 | 82 | 82 |
| Rate | 29.92 fps | 59.94 fps (jittery timestamps) | 30 fps | 30 fps (even source frames) |
| Duration | ~2.74 s | ~2.72 s | 2.733 s | 2.733 s |
| On-disk size | 4.05 MB | 8.01 MB | 6.65 MiB | 6.56 MiB |

Build details:

- Decode with FFmpeg `libvpx` and `-fps_mode passthrough`; default rawvideo output would timestamp-resample and duplicate action frames.
- The first libvpx alpha frame has a `2/255` floor on nominally transparent pixels. The pipeline zeros `alpha <= 4` and clears RGB where alpha is zero.
- Downsampling uses Pillow's premultiplied `RGBa` mode with Lanczos so transparent edges do not pick up dark or white halos.
- Normal tail: frames 74-81 blend toward frame 0. Action intro: first 6 frames blend from rest into the source action. Action outro: final 10 frames blend from source action back to rest.
- Action is decimated 163 -> 82 before blending. Its on-screen rate is 30 fps, half the optional source cadence.

Memory budget (theoretical RGBA bitmaps only):

| Build | Frames | Frame size | RGBA bitmap data | MTZ |
|---|---:|---:|---:|---:|
| v1, archived | 164 | 600x600 | ~225 MiB | 20,301,539 bytes |
| v2, current | 164 | 512x512 | ~164 MiB | 15,196,704 bytes |

The table excludes engine objects, decoded caches, GPU textures and the rest of the launcher.

## MAML runtime

```xml
<Widget version="2" screenWidth="1080" frameRate="30" ...>
  <Var name="normalFrame" type="number" expression="0">
    <VariableAnimation loop="true" initPause="true">
      <Item value="0" dtime="0"/>
      <Item value="#normalLast" dtime="2733.33"/>
    </VariableAnimation>
  </Var>

  <Image srcExp="'assets/normal/pic.webp'" srcid="int(#normalFrame)"
         visibility="#mode == 0" .../>
  <Button w="#view_width" h="#view_height" interceptTouch="true">
    <Triggers><Trigger action="up"><FunctionCommand target="onTap"/></Trigger></Triggers>
  </Button>
</Widget>
```

- `normalFrame` and `actionFrame` are numeric variables animated by `VariableAnimation`.
- `Image srcid` selects `assets/<state>/pic_<index>.webp`; names mirror the preinstalled weather widget's `pic_0.webp ...` convention.
- `mode=0` shows idle; `onTap` sets `mode=1` and plays the one-shot action. Its `end` trigger calls `finishAction`, which restores `mode=0` and restarts idle at frame 0.
- `init` / `resume` restart idle. HOME owns off-screen pause and freeze.
- v2 uses root `frameRate="30"` directly. v1 wrapped continuous playback in a looping `FramerateController` with 0-1000 ms control points; the extra controller boundary was removed in v2.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full package layout and frame pacing analysis.

## Performance status

The first 600px build rendered and responded to taps on-device, but the owner reported slight animation stutter. The v2 changes were:

1. Reduce frame resolution 600 -> 512 and WebP quality 88 -> 84, cutting theoretical decoded frame data by about 27% and MTZ size from 19.4 to 14.5 MiB.
2. Remove the always-looping `FramerateController`; request 30 fps directly from the root node.

v2 was injected successfully and the launcher stayed healthy. Its subjective smoothness and sustained FPS still need final device evaluation. If idle remains heavy, the next experiments are 448/384px frames or a lower idle rate. If only the action feels choppy, the next step is a mixed-rate profile: idle 30 fps, action 60 fps via a one-shot `FramerateController`. These options are tracked in [ROADMAP.md](ROADMAP.md).

## Verification

- Offline validator: outer and nested ZIP CRC, XML parsing, contiguous frame indexes, 512x512 RGBA on all 164 frames, transparent corners, alpha range, zero mean premultiplied discontinuity at loop wrap, and byte-identical rest frame at `normal[0]`, `normal[81]`, `action[0]`, `action[81]`.
- On-device: v1 displayed as a native MAML widget and responded to taps. v2 was registered in the live launcher database; `com.miui.home` stayed alive. An immediate post-injection `dumpsys meminfo` sample showed about 148 MB total PSS for the whole launcher; this is not a sustained playback measurement.

## License and assets

Code and original documentation are released under the [MIT License](LICENSE), copyright 2026 Aomolo555Ayy. The demo includes NIKKE-derived artwork/video supplied by the project owner; those third-party assets remain the property of their respective rights holders and are not relicensed by MIT. Replace `normal.webm`, `action.webm` and the generated frames if you redistribute a commercial or public widget based on this template.

## References

- [Xiaomi MAML grammar](https://zhuti.designer.xiaomi.com/docs/grammar/)
- [Xiaomi Widget Studio manual](https://zhuti.designer.xiaomi.com/docs/widget-editor/userManual/)
- [Xiaomi widget tools / designer APK download](https://zhuti.designer.xiaomi.com/docs/widget-editor/tools/)
- [Coolapk homemade widget tutorial](https://www.coolapk.com/feed/53065965)
- [Coolapk direct tablet widget injection tutorial](https://www.coolapk.com/feed/61692312)
- [Coolapk OS4 designer-assistant discussion](https://www.coolapk.com/feed/74418644)

Research notes: [docs/RESEARCH.md](docs/RESEARCH.md).
