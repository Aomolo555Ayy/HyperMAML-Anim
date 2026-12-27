#!/usr/bin/env python3
"""Build the transparent NIKKE click widget as a self-contained MAML MTZ.

Run with the bundled Python (Pillow + numpy are required):
    python tools/build_nikke_widget.py

Inputs are the two transparent WebM files in the workspace root.  Decoded
frames and other large intermediates stay in the OS temporary directory.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


W = H = 1233
SRC_FPS_NORMAL = 359 / 12
SRC_FPS_ACTION = 60000 / 1001

OUT_FPS = 30
NORMAL_KEEP = 82              # native ~29.92 fps: keep all frames
ACTION_FRAMES = 82            # native 163 at 59.94 fps: keep even indices
NORMAL_LOOP_BLEND = 8         # 267 ms: blend tail into resting frame 0
ACTION_FADE_IN = 6            # 200 ms: rest pose -> action
ACTION_FADE_OUT = 10          # 333 ms: action -> rest pose

SIZE = 512                    # tuned for smoother on-device playback (original v1 used 600)
WEBP_QUALITY = 84            # v1 used 88; 512 / 84 is the current shipping setting
WEBP_METHOD = 4               # method 6 is much slower on detailed alpha frames; 4 is visually equivalent here
ALPHA_CUTOFF = 4              # libvpx's first alpha frame leaves a 2/255 floor

ROOT = Path(__file__).resolve().parents[1]
TEMP = Path(os.environ.get("TEMP", os.environ.get("TMP", ROOT / ".cache"))) / "nikke_widget_build_final"
DIST = ROOT / "dist"


def log(msg: str) -> None:
    print(f"[build] {msg}", flush=True)


def run_checked(args: list[str]) -> subprocess.CompletedProcess[bytes]:
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode:
        sys.stderr.buffer.write(proc.stderr)
        raise SystemExit(f"command failed ({proc.returncode}): {' '.join(args)}")
    return proc


def decode_to_raw(src: Path, dest: Path, expected: int) -> np.memmap:
    """Decode VP8 alpha using libvpx with no CFR resampling/duplication."""
    if not dest.exists() or dest.stat().st_size != expected * W * H * 4:
        log(f"decoding {src.name} with libvpx alpha")
        args = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-c:v", "libvpx", "-i", str(src),
            "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgba",
            str(dest),
        ]
        run_checked(args)
    count = dest.stat().st_size // (W * H * 4)
    if count != expected:
        raise SystemExit(f"{src.name}: expected {expected} decoded frames, got {count}")
    frames = np.memmap(dest, dtype=np.uint8, mode="r+", shape=(expected, H, W, 4))
    # Clean the sparse alpha floor and strip RGB under fully transparent pixels.
    for i in range(expected):
        alpha = frames[i, :, :, 3]
        alpha[alpha <= ALPHA_CUTOFF] = 0
        frames[i, :, :, :3][alpha == 0] = 0
    frames.flush()
    log(f"{src.name}: {expected} frames, cleaned alpha <= {ALPHA_CUTOFF}")
    return frames


def premult_resize(frame: np.ndarray, size: int) -> np.ndarray:
    """Alpha-correct LANCZOS downsample; returns premultiplied RGBa bytes."""
    src = Image.fromarray(np.asarray(frame), "RGBA")
    small = src.convert("RGBa").resize((size, size), Image.Resampling.LANCZOS)
    return np.asarray(small, dtype=np.uint8).copy()


def blend_pm(a: np.ndarray, b: np.ndarray, w: float) -> np.ndarray:
    """Blend two premultiplied RGBa frames: (1-w)*a + w*b."""
    if w <= 0:
        return a.copy()
    if w >= 1:
        return b.copy()
    return np.clip(np.rint(a.astype(np.float32) * (1 - w) + b.astype(np.float32) * w), 0, 255).astype(np.uint8)


def unpremultiply(pm: np.ndarray) -> np.ndarray:
    """Convert premultiplied RGBa bytes to straight RGBA bytes for WebP."""
    a = pm[..., 3].astype(np.float32)
    out = np.zeros(pm.shape, dtype=np.uint8)
    out[..., 3] = pm[..., 3]
    mask = a > 0
    for c in range(3):
        rgb = pm[..., c].astype(np.float32) * 255.0 / np.maximum(a, 1)
        out[..., c] = np.where(mask, np.clip(np.rint(rgb), 0, 255), 0).astype(np.uint8)
    return out


def pm_to_rgba_image(pm: np.ndarray) -> Image.Image:
    return Image.fromarray(unpremultiply(pm), "RGBA")


def save_webp(im: Image.Image, path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(
        path, "WEBP", quality=WEBP_QUALITY, method=WEBP_METHOD,
        alpha_quality=100, exact=False,
    )
    return path.stat().st_size


def make_preview(rest_rgba: Image.Image, size: int = 948) -> Image.Image:
    """Opaque store/picker preview.  This background is preview-only."""
    # Cool dark-gradient studio background with two soft coloured light pools.
    y = np.linspace(0, 1, size, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, size, dtype=np.float32)[None, :]
    top = np.array([13, 20, 39], dtype=np.float32)
    bot = np.array([48, 31, 72], dtype=np.float32)
    grad = top[None, None, :] * (1 - y[..., None]) + bot[None, None, :] * y[..., None]
    grad = np.broadcast_to(grad, (size, size, 3)).copy()
    for cx, cy, radius, colour, strength in (
        (0.30, 0.32, 0.54, (78, 131, 224), 0.28),
        (0.72, 0.70, 0.48, (154, 95, 202), 0.23),
        (0.50, 0.05, 0.46, (54, 92, 155), 0.16),
    ):
        d2 = (x - cx) ** 2 + (y - cy) ** 2
        g = np.exp(-d2 / (2 * radius * radius))[..., None] * strength
        grad = grad * (1 - g) + np.array(colour, dtype=np.float32)[None, None, :] * g
    # Faint diagonal sheen keeps the dark background from looking flat.
    sheen = (np.exp(-((x * 0.85 + y * 0.35 - 0.52) / 0.035) ** 2) * 8.0)[..., None]
    grad = np.clip(grad + sheen, 0, 255).astype(np.uint8)
    bg = Image.fromarray(grad, "RGB").convert("RGBA")
    art = rest_rgba.resize((size, size), Image.Resampling.LANCZOS)
    bg.alpha_composite(art)
    return bg.convert("RGB")


def write_inner_widget(path: Path, manifest: bytes, frame_dir: Path) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("manifest.xml", manifest)
        for mode in ("normal", "action"):
            for p in sorted((frame_dir / mode).glob("pic_*.webp"), key=lambda q: int(q.stem.split("_")[-1])):
                z.write(p, f"assets/{mode}/{p.name}")


def write_mtz(path: Path, description: bytes, previews: dict[str, bytes], inner_widget: Path) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("description.xml", description)
        z.writestr("widget_4x4", inner_widget.read_bytes())
        for name, data in previews.items():
            z.writestr(name, data)


def main() -> None:
    global SIZE, WEBP_QUALITY
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=SIZE)
    parser.add_argument("--quality", type=int, default=WEBP_QUALITY)
    parser.add_argument("--output", default="NikkeLive.mtz")
    args = parser.parse_args()
    SIZE, WEBP_QUALITY = args.size, args.quality

    t0 = time.time()
    normal_src, action_src = ROOT / "normal.webm", ROOT / "action.webm"
    for p in (normal_src, action_src):
        if not p.exists():
            raise SystemExit(f"missing source: {p}")
    TEMP.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(parents=True, exist_ok=True)

    normal_raw = decode_to_raw(normal_src, TEMP / "normal_82x1233x1233.rgba", 82)
    action_raw = decode_to_raw(action_src, TEMP / "action_163x1233x1233.rgba", 163)

    log(f"downsampling to {SIZE}px with premultiplied-alpha LANCZOS")
    normal_pm = [premult_resize(normal_raw[i], SIZE) for i in range(82)]
    action_even_pm = [premult_resize(action_raw[i], SIZE) for i in range(0, 163, 2)]
    assert len(action_even_pm) == ACTION_FRAMES

    # Smooth the non-seamless source loop by blending its final eight frames
    # toward resting frame 0.  The last output frame is therefore exactly
    # frame 0, so the wrap back to the first frame has zero visual jump.
    normal_out: list[np.ndarray] = []
    loop_base = NORMAL_KEEP - NORMAL_LOOP_BLEND
    for i in range(NORMAL_KEEP):
        if i < loop_base:
            normal_out.append(normal_pm[i])
        else:
            j = i - loop_base
            w = (j + 1) / NORMAL_LOOP_BLEND
            normal_out.append(blend_pm(normal_pm[i], normal_pm[0], w))

    rest = normal_pm[0]
    action_out: list[np.ndarray] = []
    for i in range(ACTION_FRAMES):
        if i < ACTION_FADE_IN:
            w = i / (ACTION_FADE_IN - 1)
            action_out.append(blend_pm(rest, action_even_pm[i], w))
        elif i >= ACTION_FRAMES - ACTION_FADE_OUT:
            j = i - (ACTION_FRAMES - ACTION_FADE_OUT)
            w = j / (ACTION_FADE_OUT - 1)
            action_out.append(blend_pm(action_even_pm[i], rest, w))
        else:
            action_out.append(action_even_pm[i])

    frames_dir = TEMP / "frames"
    for mode in ("normal", "action"):
        old = frames_dir / mode
        if old.exists():
            shutil.rmtree(old)
    total_bytes = 0
    sizes: dict[str, list[int]] = {"normal": [], "action": []}
    for mode, seq in (("normal", normal_out), ("action", action_out)):
        for idx, pm in enumerate(seq):
            dest = frames_dir / mode / f"pic_{idx}.webp"
            b = save_webp(pm_to_rgba_image(pm), dest)
            total_bytes += b
            sizes[mode].append(b)
        log(f"encoded {mode}: {len(seq)} frames, {sum(sizes[mode]) / 1024 / 1024:.2f} MiB")

    # Rest image at 948px is used only for the opaque picker/store preview.
    rest_948 = pm_to_rgba_image(premult_resize(normal_raw[0], 948))
    preview = make_preview(rest_948, 948)
    pbuf = io.BytesIO()
    preview.save(pbuf, "PNG", optimize=True)
    preview_bytes = pbuf.getvalue()

    manifest = (ROOT / "widget" / "manifest.xml").read_bytes()
    description = (ROOT / "widget" / "description.xml").read_bytes()
    inner = TEMP / "widget_4x4"
    write_inner_widget(inner, manifest, frames_dir)
    out = DIST / args.output
    write_mtz(out, description, {
        "preview/widget_4x4.png": preview_bytes,
        "preview/widget_4x4_dark.png": preview_bytes,
    }, inner)

    # Also leave a human-viewable preview alongside the built artifact.
    preview.save(DIST / "NikkeLive-preview.png", "PNG", optimize=True)

    stats = {
        "output": str(out),
        "size_bytes": out.stat().st_size,
        "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "inner_bytes": inner.stat().st_size,
        "frames_size_bytes": total_bytes,
        "frame_px": SIZE,
        "quality": WEBP_QUALITY,
        "normal_frames": len(normal_out),
        "action_frames": len(action_out),
        "normal_fps": OUT_FPS,
        "action_fps": OUT_FPS,
        "normal_total_bytes": sum(sizes["normal"]),
        "action_total_bytes": sum(sizes["action"]),
        "normal_min_max": (min(sizes["normal"]), max(sizes["normal"])),
        "action_min_max": (min(sizes["action"]), max(sizes["action"])),
        "seconds": round(time.time() - t0, 1),
    }
    import json
    (TEMP / "build_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    log(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
