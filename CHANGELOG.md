# Changelog

All notable changes to HyperMAML-Anim are recorded here.

## [0.2.0] - 2026-12-27

### Added
- Root ADB MAML widget injector for HyperOS 4 (`tools/maml_widget_injector.py`).
- Automatic free-grid slot selection, launcher database snapshot, integrity checks, rollback and removal commands.
- English project documentation, architecture notes, roadmap and MIT license.

### Changed
- **Performance:** rebuilt the NIKKE widget at 512x512 / WebP quality 84 instead of 600x600 / quality 88.
- **Performance:** removed the always-looping `FramerateController`; the widget now requests 30 fps directly through root `frameRate="30"`.
- Repacked `dist/NikkeLive.mtz`: 15,196,704 bytes, 164 RGBA frames at 512px.
- Kept the first 600px build under `dist/archive/` for comparison.

### Verified
- First build displayed as a native MAML home-screen widget and responded to taps on the connected Xiaomi 12S running HyperOS 4 / Android 17.
- Second build was injected and registered in the launcher database; visual smoothness still needs final user evaluation.

## [0.1.0] - 2026-12-27

### Added
- 4x4 transparent MAML click widget generated from transparent VP8 WebM clips.
- Normal idle loop and click-triggered one-shot action with blended loop seam / action transitions.
- Offline structure, alpha and continuity validator.
