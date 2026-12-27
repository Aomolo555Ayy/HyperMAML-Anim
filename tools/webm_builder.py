#!/usr/bin/env python3
"""Build a 4x4/2x2 MAML MTZ from two transparent WebM clips.

normal loops forever, action plays once on tap and fades back to normal[0].
Frames are alpha-correct downsampled to a square canvas and encoded as WebP.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from xml.sax.saxutils import escape
import zipfile

import numpy as np
from PIL import Image


def probe(path: Path) -> dict:
    cmd = ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
           "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,nb_read_frames:stream_tags=alpha_mode",
           "-of", "json", str(path)]
    data = json.loads(subprocess.check_output(cmd, text=True, encoding="utf-8"))
    s = data["streams"][0]
    rate = s.get("avg_frame_rate") or s.get("r_frame_rate") or "30/1"
    if rate in ("0/0", "0/1"):
        rate = s.get("r_frame_rate", "30/1")
    num, den = rate.split("/")
    fps = float(num) / float(den)
    return {"width": int(s["width"]), "height": int(s["height"]), "fps": fps,
            "frames": int(s.get("nb_read_frames") or 0), "alpha": s.get("tags", {}).get("alpha_mode", "")}


def decode_scaled(path: Path, info: dict, out_size: int, target_fps: float, on_line) -> tuple[list[np.ndarray], float]:
    duration = info["frames"] / info["fps"]
    effective = min(target_fps, info["fps"])
    count = max(1, int(round(duration * effective)))
    picks = []
    for k in range(count):
        picks.append(min(info["frames"] - 1, max(0, int(round(k * info["fps"] / effective)))))
    # Decode with passthrough timestamps; libvpx exposes VP8 alpha as RGBA.
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-c:v", "libvpx", "-i", str(path), "-fps_mode", "passthrough",
         "-f", "rawvideo", "-pix_fmt", "rgba", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    w, h = info["width"], info["height"]
    wanted = set(picks)
    source_frames: dict[int, np.ndarray] = {}
    n = 0
    while True:
        raw = proc.stdout.read(w * h * 4)
        if len(raw) < w * h * 4:
            break
        if n in wanted:
            arr = np.frombuffer(raw, np.uint8).reshape(h, w, 4).copy()
            alpha = arr[..., 3]
            alpha[alpha <= 4] = 0
            arr[alpha == 0, :3] = 0
            src = Image.fromarray(arr, "RGBA").convert("RGBa")
            # Preserve aspect ratio, with transparent padding to a square.
            scale = min(out_size / w, out_size / h)
            nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
            small = src.resize((nw, nh), Image.Resampling.LANCZOS)
            canvas = Image.new("RGBa", (out_size, out_size), (0, 0, 0, 0))
            canvas.paste(small, ((out_size - nw) // 2, (out_size - nh) // 2))
            source_frames[n] = np.asarray(canvas, dtype=np.uint8).copy()
        n += 1
    proc.stdout.close()
    err = proc.stderr.read().decode("utf-8", "replace")
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FFmpeg decode failed for {path.name}: {err.strip()}")
    if n < info["frames"]:
        raise RuntimeError(f"{path.name}: expected {info['frames']} decoded frames, got {n}")
    missing = [i for i in picks if i not in source_frames]
    frames = [source_frames[i] for i in picks]
    on_line(f"[*] {path.name}: {w}x{h}, {info['fps']:.2f} fps, {n} source frames -> {count} frames at {effective:.2f} fps, {out_size}px square")
    return frames, count / effective


def blend(a: np.ndarray, b: np.ndarray, w: float) -> np.ndarray:
    if w <= 0:
        return a.copy()
    if w >= 1:
        return b.copy()
    return np.clip(np.rint(a.astype(np.float32) * (1 - w) + b.astype(np.float32) * w), 0, 255).astype(np.uint8)


def to_rgba(pm: np.ndarray) -> Image.Image:
    a = pm[..., 3].astype(np.float32)
    out = np.zeros(pm.shape, dtype=np.uint8)
    out[..., 3] = pm[..., 3]
    mask = a > 0
    for c in range(3):
        out[..., c] = np.where(mask, np.clip(np.rint(pm[..., c].astype(np.float32) * 255 / np.maximum(a, 1)), 0, 255), 0).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def manifest(target_fps: int, normal_count: int, normal_ms: float, action_count: int, action_ms: float, tap_label: str) -> str:
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<Widget version="2" screenWidth="1080" frameRate="{target_fps}" scaleByDensity="false"
        supportBackgroundBlur="false" disableCutRoundCorner="true" allowScreenRotation="true" useVariableUpdater="none">
  <ExternalCommands>
    <Trigger action="init"><FunctionCommand target="startIdle"/></Trigger>
    <Trigger action="resume"><FunctionCommand target="startIdle"/></Trigger>
  </ExternalCommands>
  <Var name="mode" type="number" expression="0" const="true"/>
  <Var name="normalLast" type="number" expression="{normal_count - 1}" const="true"/>
  <Var name="actionLast" type="number" expression="{action_count - 1}" const="true"/>
  <Var name="normalFrame" type="number" expression="0">
    <VariableAnimation loop="true" initPause="true">
      <Item value="0" dtime="0"/>
      <Item value="#normalLast" dtime="{normal_ms:.3f}"/>
    </VariableAnimation>
  </Var>
  <Var name="actionFrame" type="number" expression="0">
    <VariableAnimation loop="false" initPause="true">
      <Item value="0" dtime="0"/>
      <Item value="#actionLast" dtime="{action_ms:.3f}"/>
      <Triggers><Trigger action="end" condition="#mode == 1"><FunctionCommand target="finishAction"/></Trigger></Triggers>
    </VariableAnimation>
  </Var>
  <Function name="startIdle">
    <VariableCommand name="mode" expression="0" type="number"/>
    <AnimationCommand target="normalFrame" command="play"/>
  </Function>
  <Function name="onTap">
    <IfCommand ifCondition="#mode == 0"><Consequent>
      <VariableCommand name="mode" expression="1" type="number"/>
      <AnimationCommand target="actionFrame" command="play"/>
    </Consequent></IfCommand>
  </Function>
  <Function name="finishAction">
    <VariableCommand name="mode" expression="0" type="number"/>
    <AnimationCommand target="normalFrame" command="play"/>
  </Function>
  <Image name="normalImage" x="#view_width/2" y="#view_height/2"
         w="min(#view_width,#view_height)" h="min(#view_width,#view_height)" align="center" alignV="center"
         srcExp="'assets/normal/pic.webp'" srcid="int(#normalFrame)" visibility="#mode == 0"/>
  <Image name="actionImage" x="#view_width/2" y="#view_height/2"
         w="min(#view_width,#view_height)" h="min(#view_width,#view_height)" align="center" alignV="center"
         srcExp="'assets/action/pic.webp'" srcid="int(#actionFrame)" visibility="#mode == 1"/>
  <Button name="tapArea" x="0" y="0" w="#view_width" h="#view_height" interceptTouch="true" contentDescriptionExp="'{escape(tap_label)}'">
    <Triggers><Trigger action="up"><FunctionCommand target="onTap"/></Trigger></Triggers>
  </Button>
</Widget>
'''


def make_preview(art: Image.Image, size: int) -> Image.Image:
    y = np.linspace(0, 1, size, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, size, dtype=np.float32)[None, :]
    grad = np.array([13, 20, 39], np.float32)[None, None, :] * (1 - y[..., None]) + np.array([48, 31, 72], np.float32)[None, None, :] * y[..., None]
    grad = np.broadcast_to(grad, (size, size, 3)).copy()
    for cx, cy, r, col, strength in ((.30, .32, .54, (78, 131, 224), .28), (.72, .70, .48, (154, 95, 202), .23), (.50, .05, .46, (54, 92, 155), .16)):
        g = np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * r * r))[..., None] * strength
        grad = grad * (1 - g) + np.array(col, np.float32)[None, None, :] * g
    bg = Image.fromarray(np.clip(grad, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    bg.alpha_composite(art.resize((size, size), Image.Resampling.LANCZOS))
    return bg.convert("RGB")


def build(normal: Path, action: Path, output: Path, title: str, span: str = "4x4", size: int = 512,
          fps: int = 30, quality: int = 84, on_line=print) -> dict:
    if span not in ("4x4", "2x2"):
        raise ValueError("Widget span must be 4x4 or 2x2 for the square-canvas builder")
    t0 = time.time()
    n_info, a_info = probe(normal), probe(action)
    for label, inf in (("Normal", n_info), ("Action", a_info)):
        if not inf["frames"]:
            raise RuntimeError(f"{label} clip has no decodable video frames")
    work = Path(os.environ.get("TEMP", os.environ.get("TMP", "."))) / "hypermaml_builder" / str(time.time_ns())
    work.mkdir(parents=True, exist_ok=True)
    on_line(f"[*] Normal: {normal.name} | Action: {action.name}")
    on_line(f"[*] Building {span} widget at {size}x{size}, {fps} fps target, WebP quality {quality}")
    normal_pm, normal_dur = decode_scaled(normal, n_info, size, fps, on_line)
    action_pm, action_dur = decode_scaled(action, a_info, size, fps, on_line)
    # Loop seam: blend the tail toward resting frame 0.
    k = min(8, max(1, len(normal_pm) // 4))
    loop_base = len(normal_pm) - k
    for j in range(k):
        normal_pm[loop_base + j] = blend(normal_pm[loop_base + j], normal_pm[0], (j + 1) / k)
    # Action intro/outro cross-fades to the exact rest pose.
    rest = normal_pm[0]
    kin, kout = min(6, max(1, len(action_pm) // 4)), min(10, max(1, len(action_pm) // 3))
    for i in range(len(action_pm)):
        if i < kin:
            action_pm[i] = blend(rest, action_pm[i], i / max(1, kin - 1))
        elif i >= len(action_pm) - kout:
            w = (i - (len(action_pm) - kout)) / max(1, kout - 1)
            action_pm[i] = blend(action_pm[i], rest, w)
    inner = work / f"widget_{span}"
    total = 0
    with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        mbytes = manifest(fps, len(normal_pm), normal_dur * 1000, len(action_pm), action_dur * 1000, "Tap to play action").encode("utf-8")
        z.writestr("manifest.xml", mbytes)
        for name, frames in (("normal", normal_pm), ("action", action_pm)):
            for i, pmf in enumerate(frames):
                buf = io.BytesIO()
                to_rgba(pmf).save(buf, "WEBP", quality=int(quality), method=4, alpha_quality=100, exact=False)
                z.writestr(f"assets/{name}/pic_{i}.webp", buf.getvalue())
                total += len(buf.getvalue())
            on_line(f"[*] Encoded {name}: {len(frames)} frames")
    title_xml = escape(title)
    desc_text = escape("Transparent idle loop with tap-to-play action and automatic return to idle.")
    desc = f'''<?xml version="1.0" encoding="utf-8"?>
<theme><version>1</version><osVersion>4</osVersion><resourceType>widgets</resourceType><uiVersion>12</uiVersion>
<author>HyperMAML Studio</author><designer>HyperMAML Studio</designer><title>{title_xml}</title><description>{desc_text}</description>
<editable>false</editable><frame>1</frame><typeTag>theme_clock</typeTag>
<authors><author locale="en_US">HyperMAML Studio</author></authors><designers><designer locale="en_US">HyperMAML Studio</designer></designers>
<titles><title locale="en_US">{title_xml}</title></titles><descriptions><description locale="en_US">{desc_text}</description></descriptions></theme>'''.encode("utf-8")
    preview = make_preview(to_rgba(rest), 948 if span == "4x4" else 440)
    pb = io.BytesIO(); preview.save(pb, "PNG", optimize=True); png = pb.getvalue()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("description.xml", desc)
        z.writestr(f"widget_{span}", inner.read_bytes())
        z.writestr(f"preview/widget_{span}.png", png)
        z.writestr(f"preview/widget_{span}_dark.png", png)
    result = {"output": str(output), "bytes": output.stat().st_size, "span": span, "frame_px": size, "fps": fps,
              "quality": quality, "normal_frames": len(normal_pm), "action_frames": len(action_pm),
              "normal_seconds": round(normal_dur, 3), "action_seconds": round(action_dur, 3),
              "frame_bytes": total, "seconds": round(time.time() - t0, 1)}
    on_line(f"[+] Built {output.name}: {result['bytes'] / 1048576:.2f} MiB in {result['seconds']} s")
    shutil.rmtree(work, ignore_errors=True)
    return result


def main():
    ap = argparse.ArgumentParser(description="Build a transparent MAML widget MTZ from two WebM clips")
    ap.add_argument("--normal", type=Path, required=True); ap.add_argument("--action", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True); ap.add_argument("--title", default="Transparent MAML Widget")
    ap.add_argument("--span", choices=["4x4", "2x2"], default="4x4"); ap.add_argument("--size", type=int, default=512)
    ap.add_argument("--fps", type=int, choices=[24, 30, 60], default=30); ap.add_argument("--quality", type=int, default=84)
    a = ap.parse_args()
    try:
        result = build(a.normal.resolve(), a.action.resolve(), a.output.resolve(), a.title, a.span, a.size, a.fps, a.quality)
        print(json.dumps(result, indent=2))
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr); raise SystemExit(1)


if __name__ == "__main__":
    main()
