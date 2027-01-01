# Launcher Animation Lab

Research branch: `research/launcher-animation-limits`

This lab studies the real transparent-animation ceiling of native MAML widgets on HyperOS 4 and evaluates the smallest persistent patch that could extend it without replacing or destabilizing the stock launcher.

## Stability contract

1. Keep the stock `com.miui.home` APK and its resources intact.
2. Keep MAML packages standard: no private launcher database dependency for the runtime experiment itself.
3. Prefer observable, reversible changes. Every device experiment must have a restore path.
4. Do not assume a patch is needed before measuring the unmodified launcher.
5. Compatibility target is the widest HyperOS 4 / Android 17 launcher family, not one exact build string.

## Working hypotheses

- **H1 — frame skipping under load:** `VariableAnimation` advances on wall-clock time. A late render tick advances `d_frames > 1`, so duration stays correct but unique frames are skipped. This is the primary explanation for long actions that feel rushed.
- **H2 — decode/cache pressure:** without `srcidAutoRelease`, image-sequence frames compete for memory; the first playback may decode lazily. 60 fps doubles the deadline pressure and frame count.
- **H3 — cadence amplification:** root `frameRate=60` runs the whole widget timeline at 60 Hz even when normal only has 30 unique frames/s.
- **H4 — hard limit:** the engine has no confirmed arbitrary 10-second or 300-frame cap. The lab will test durations and frame counts around and beyond the observed 302-frame / 10.094 s package.

## Why not start with a conventional Java LSPosed hook?

The inspected `MiuiHome.apk` is a Flutter/Dart + Rust application with no `classes.dex`; its MAML work runs through `librust_maml_sdk.so`. Conventional Java Xposed hooks cannot reach Rust animation loops. A meaningful persistent hook therefore requires a native/Zygisk probe or a KernelSU systemless overlay, both of which carry higher update risk. The lab first establishes where the ceiling is, then picks the least invasive mechanism.

## Layout

- [DESIGN.md](DESIGN.md) — architecture options, experiments and go/no-go gates.
- [bench/snapshot.py](bench/snapshot.py) — read-only root-ADB telemetry snapshot for a widget playback run.
- [profiles.json](profiles.json) — initial measurement matrix for resolution / fps / sequence length.

This branch is intentionally isolated from the stable `main` release.
