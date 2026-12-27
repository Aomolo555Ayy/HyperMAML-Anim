# Architecture

## MAML package

A widget MTZ is a ZIP containing metadata, previews and a nested widget ZIP:

```text
MyWidget.mtz
├── description.xml                 resourceType=widgets, typeTag=theme_clock, title/version
├── preview/widget_4x4.png          opaque presentation preview
├── preview/widget_4x4_dark.png
└── widget_4x4 or widget_2x2        nested ZIP
    ├── manifest.xml
    └── assets/
        ├── normal/pic_0.webp … pic_N.webp
        └── action/pic_0.webp … pic_M.webp
```

## WebM builder pipeline

`tools/webm_builder.py` is the generic creator used by Studio.

1. `ffprobe` reads width, height, native cadence, frame count and alpha tag.
2. `ffmpeg -c:v libvpx -fps_mode passthrough` decodes VP8 alpha to RGBA without timestamp-driven duplicate frames.
3. Target timeline rate = `min(requested_fps, native_fps)`. Frames are chosen at evenly spaced source positions; the requested root `frameRate` drives display ticks. A 30 fps normal/60 fps source pair therefore stores 82 + 82 frames at a 30 fps target, or 82 + 163 at a 60 fps target.
4. Every frame is cleaned (`alpha <= 4` -> 0, transparent RGB zeroed), converted to premultiplied `RGBa`, aspect-fitted onto a transparent square canvas, and Lanczos-resized to the selected resolution.
5. Normal tail blends its last `min(8, n/4)` frames toward frame 0. Action opening blends from rest; action ending blends to rest. Rest frame = normal[0].
6. RGBA WebP frames are encoded with alpha quality 100, packed into the nested MAML ZIP, then wrapped into the final MTZ.

Resolution presets: 4x4 Auto = 512 px, 2x2 Auto = 320 px; manual 320/384/448/512/600/768. Target FPS choices: 24/30/60. Quality presets: 76/84/90/94.

## Runtime logic

```text
root frameRate = target FPS
mode = 0
normalFrame: VariableAnimation(loop=true, initPause=true), values 0..N-1 over normal duration
actionFrame: VariableAnimation(loop=false, initPause=true), values 0..M-1 over action duration
Image normal (mode==0): srcExp assets/normal/pic.webp, srcid int(#normalFrame)
Image action (mode==1): srcExp assets/action/pic.webp, srcid int(#actionFrame)
full-size transparent Button: Trigger up -> onTap
```

- `init` / `resume` -> `startIdle`: mode 0, play normalFrame.
- Tap in mode 0 -> mode 1, play actionFrame from start. Further taps during action are ignored.
- `VariableAnimation` end while mode 1 -> `finishAction`: mode 0, restart normal at frame 0.
- `srcid` resolves numbered files `pic_<index>.webp` beside the base `pic.webp` path, matching the naming used by preinstalled HyperOS weather widgets.
- The preview background is not part of the runtime widget. The widget draws no backplate.

## Memory model

Decoded RGBA bitmap budget is approximately `frames × width × height × 4`. The shipped 512 px demo has 164 frames, about 164 MiB of raw frame data before engine/GPU/launcher overhead. Higher resolution and 60 fps action increase the count and pixel budget proportionally.
