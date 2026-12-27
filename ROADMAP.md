# Roadmap

HyperMAML-Anim is a research playground for high-quality animated MAML widgets on HyperOS. The current release proves the asset pipeline and a root-only launcher integration path.

## Near term

- [ ] Evaluate the 512px / direct-30fps build on device and record subjective smoothness plus sustained FPS.
- [ ] Add a normal-30 / action-60 profile using two controllers, measuring the memory and battery cost.
- [ ] Test 448px and 384px performance profiles for low-memory devices.
- [ ] Add multiple size entries (for example `widget_2x2` and `widget_4x4`) generated from one project.
- [ ] Preload / cache strategy experiments for long loops; evaluate whether `srcidAutoRelease` can be used safely with replayable clips.

## Injector hardening

- [ ] Support more HyperOS 4 launcher database names and layouts.
- [ ] Add a dry-run mode showing the chosen screen, cells, widget id and resource directory before writing.
- [ ] Validate the modified database on a copy before replacing the live file (currently done, keep regression tests).
- [ ] Add automated post-injection verification by reading the row back and checking `com.miui.home` health.
- [ ] Investigate a launcher-side LSPosed/Rust hook so a widget can be registered in the picker without editing SQLite.
- [ ] Add an uninstaller / restore verification path.
- [x] Add a desktop GUI with device status, preview, installed widgets, restore points and streamed activity log.
- [ ] Add a Windows standalone executable build and signed releases.
- [ ] Add a drag-and-drop MTZ queue and batch operations.

## Widget features

- [ ] Optional Soft-Glass / `HyperMaterial` backplate while keeping fully transparent as the default.
- [ ] Runtime-editable options: scale, position, playback FPS, tap haptics, pause.
- [ ] Multiple interaction zones or gesture states.
- [ ] Media-session integration for music-aware reactive animation.
- [ ] Dynamic animation selection from a configurable action library.

## Packaging and sharing

- [ ] Investigate whether a Xiaomi designer-published widget can serve as the no-root distribution path.
- [ ] Publish reproducible checksums and generated preview sheets for releases.
- [ ] Add CI for the offline validator and Python syntax checks.
- [ ] Add contributor notes for replacing the demo artwork with redistributable assets.

## Non-goals

- No license-bypass or paid-widget piracy tooling.
- No claim that the current SQLite injector is portable across unrelated launchers or OEM skins.
