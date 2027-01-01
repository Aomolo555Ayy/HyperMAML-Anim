# Persistent Launcher Patch Study

## Objective

Determine the maximum resolution, frame count and cadence at which a transparent MAML widget can complete a long action without skipped source frames, then decide whether a small persistent patch can raise that limit for normal users.

## Phase 0 — baseline on stock launcher

No patch. Use rebuilt MTZs and measure:

- wall-clock action duration vs manifest `dtime`;
- unique source frames shown vs total frames;
- `com.miui.home` PSS/RSS over idle and action playback;
- present cadence and dropped frames from SurfaceFlinger / gfxinfo.

Measurements should be taken on a cool device at fixed brightness/refresh settings, with the launcher in the foreground.

## Phase 1 — engine-only experiments

These do not require a persistent patch:

1. Root cadence 24 / 30 / 60 fps at fixed 384 px.
2. Resolution 320 / 384 / 448 / 512 px at 30 fps.
3. 30 fps stored frames under root 30 vs root 60.
4. Cold first tap vs warm repeated tap.
5. Optional hidden preload animation at `init/resume`.
6. `srcidAutoRelease` only for one-shot clips, never for replayable actions.

If the stock engine sustains a target profile with no visible skipping, the ceiling is a packaging/performance budget, not a patch problem.

## Phase 2 — minimal persistent probe

Only after Phase 0/1 show a specific bottleneck:

- **Candidate A: KernelSU systemless overlay.** Mount a small config/resource override while leaving the APK untouched. Acceptable only if the engine reads a documented or clearly identified configuration key and rollback is removing the module.
- **Candidate B: native Zygisk probe.** Load a tiny companion into `com.miui.home` only to observe frame/decode timing or adjust a narrowly scoped runtime parameter. No replacement of the Rust engine, no broad class/function hooks.
- **Rejected baseline: Java LSPosed hook of launcher internals.** The launcher has no dex and the MAML pipeline is Rust/Dart. A Java module is suitable for theme/assistant services, not this renderer.
- **Rejected baseline: binary-patching `librust_maml_sdk.so`.** Too tied to one build and unsafe to distribute broadly.

Any candidate must survive launcher process restarts, leave stock APK hashes unchanged and have a one-command disable/restore path.

## Success criteria

A profile is accepted when:

- action duration error is under one frame interval;
- no whole source segments are skipped in a visual frame-step audit;
- repeated taps remain stable;
- launcher stays responsive and is not killed under memory pressure;
- a normal user can install the patch without per-build binary offsets.

## Decision log

- 2027-01-01: branch created; initial work is read-only baseline instrumentation. No persistent hook is selected yet.
