# Architecture and asset pipeline

## Deliverable format

The shipping package is a standard MAML widget MTZ:

```text
NikkeLive.mtz (ZIP)
├── description.xml
├── preview/
│   ├── widget_4x4.png
│   └── widget_4x4_dark.png
└── widget_4x4 (nested ZIP)
    ├── manifest.xml
    └── assets/
        ├── normal/pic_0.webp … pic_81.webp
        └── action/pic_0.webp … pic_81.webp
```

The outer metadata declares `resourceType=widgets`, `uiVersion=12`, `osVersion=4`, `typeTag=theme_clock`, and a single 4x4 widget payload. The preview background is opaque for presentation only; the widget itself draws no background.

## Transparent WebM to MAML sequence

MAML widgets do not have a reliable general-purpose transparent WebM playback path. The project therefore converts VP8 alpha video into integer-indexed RGBA WebP sequences and drives them through the official `srcid` mechanism used by preinstalled HyperOS widgets.

Build stages:

1. Decode both VP8+alpha inputs with FFmpeg `libvpx`, `-fps_mode passthrough` and raw RGBA output, yielding 82 normal frames and 163 action frames at 1233x1233.
2. Clean the codec's first-frame alpha floor (`alpha <= 4 → 0`) and zero RGB under transparent pixels.
3. Downsample in premultiplied `RGBa` with Lanczos to the target size.
4. For normal, blend the final eight frames toward resting frame 0 so the last frame is identical to frame 0. This removes the loop wrap discontinuity.
5. For action, keep even source frames (163 → 82, ~59.94 → 30 fps). Blend the first six frames from rest into action and the final ten frames from action back to rest. Both ends become the exact rest frame.
6. Encode straight RGBA WebP with alpha quality 100 and pack the nested MTZ.

The current build uses 512x512 and WebP quality 84. The initial build used 600x600 / quality 88 and is kept in `dist/archive/`.

## MAML runtime logic

```text
root frameRate=30
  mode = 0
  normalFrame: VariableAnimation(loop=true, initPause=true), 0 → 81 over 2733.33 ms
  actionFrame: VariableAnimation(loop=false, initPause=true), 0 → 81 over 2733.33 ms
  Image normal: asset normal/pic.webp, srcid=int(#normalFrame), visible when mode==0
  Image action: asset action/pic.webp, srcid=int(#actionFrame), visible when mode==1
  Button tap area: Trigger action=up → onTap
```

Event flow:

- `init` / `resume` → `startIdle()` → `mode=0`, restart normalFrame.
- Tap while `mode==0` → `mode=1`, play actionFrame from frame 0.
- `actionFrame` `Trigger action="end"` → `finishAction()` → `mode=0`, restart normalFrame at frame 0.
- Taps while `mode==1` are ignored by the `IfCommand`.

The root `frameRate=30` is intentional for continuous idle playback. `FramerateController` remains the right tool for wake-up bursts or mixed normal/action frame rates, but the v1 experiment showed that wrapping an already continuous animation in a looping controller adds avoidable scheduling overhead.

## Memory model

| Build | Frames | Frame size | Theoretical RGBA bitmap total | MTZ size |
|---|---:|---:|---:|---:|
| v1 (archived) | 164 | 600x600 | ~225 MiB | 20,301,539 bytes |
| v2 (current) | 164 | 512x512 | ~164 MiB | 15,196,704 bytes |

The bitmap numbers are `frames × width × height × 4`, excluding engine objects, GPU textures, codec/cache overhead and the rest of the launcher. They are a design budget, not a promise of process PSS. A single immediate `dumpsys meminfo` reading after v2 injection showed about 148 MB total PSS for the whole launcher, but this was not a sustained playback measurement.

## Frame pacing trade-off

v2 uses 30 fps for both states. That matches the normal clip's native cadence and halves action's native 59.94 fps. If action alone feels less fluid than the source, the next profile should keep normal at 30 fps but drive a 60 fps action pass from a non-looping `FramerateController` that is started on tap. That will raise frame count / memory and should be measured, not assumed better.
