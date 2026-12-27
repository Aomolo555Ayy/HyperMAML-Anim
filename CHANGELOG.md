# Changelog

## v1.0.1 - 2026-12-27

- Fixed the WebM builder dialog on shorter displays: action bar is pinned to the bottom and always shows **Build MTZ** / **Close**.
- Increased builder window to 700x720 and documented the build steps in the dialog.

## v1.0.0 - 2026-12-27

First public release of **HyperMAML Studio**.

- Windows portable GUI with device detection, MTZ preview, installed-widget table, restore points and activity log.
- Integrated **Create MTZ from WebM** builder: two transparent VP8/alpha clips, 4x4 or 2x2 widget span, automatic or manual frame resolution, 24/30/60 fps target pacing, WebP quality control, loop/action seam blending and nested MTZ output.
- Root-ADB MAML injector with install, in-place reinstall/repair (`--replace`), remove, restore and `list --json`.
- Demo 4x4 NIKKE transparent widget at 512x512, 30 fps and the reproducible source pipeline.
- Offline package / alpha / continuity validator.
- MIT license and English documentation.
