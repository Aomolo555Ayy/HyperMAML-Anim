# Changelog

All notable changes to HyperMAML-Anim are recorded here.

## [0.3.0] - 2026-12-27

### Added
- **HyperMAML Studio**: a dark-themed desktop GUI for the root-ADB injector (`tools/maml_studio.py`).
- Device picker with model / HyperOS / root status, package workbench with preview and metadata, installed MAML widget table, restore-point browser and color-coded activity log.
- Threaded CLI backend, confirmation prompts for writes, busy-state locking and live refresh after inject / remove / restore.
- Read-only `--demo` mode and `--screenshot` capture for documentation (`docs/images/injector-gui.png`).
- `list --json` machine-readable output from the injector.
- `docs/GUI.md` usage and architecture notes.

### Verified
- GUI demo screenshot captured cleanly.
- Live GUI run against the connected Xiaomi 12S listed both MAML widgets and all four restore points without modifying the device.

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
