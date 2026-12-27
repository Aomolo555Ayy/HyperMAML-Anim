#!/usr/bin/env python3
"""Offline structural / alpha / continuity checks for the built NIKKE MTZ."""
from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MTZ = ROOT / "dist" / ("NikkeLive.mtz" if len(sys.argv) < 2 else sys.argv[1])


def pm(data: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA").convert("RGBa"), dtype=np.float32)


def diff(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.abs(a - b).mean())


def main() -> None:
    raw = MTZ.read_bytes()
    print("MTZ:", MTZ.name, len(raw), "bytes", "sha256=" + hashlib.sha256(raw).hexdigest())
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        bad = z.testzip()
        assert bad is None, f"outer CRC failure: {bad}"
        desc = ET.fromstring(z.read("description.xml"))
        print("title:", desc.findtext("title"), "| typeTag:", desc.findtext("typeTag"), "| resourceType:", desc.findtext("resourceType"))
        inner = z.read("widget_4x4")
    with zipfile.ZipFile(io.BytesIO(inner)) as z:
        bad = z.testzip()
        assert bad is None, f"inner CRC failure: {bad}"
        manifest = ET.fromstring(z.read("manifest.xml"))
        assert manifest.tag == "Widget" and manifest.attrib["version"] == "2"
        controllers = manifest.findall("FramerateController")
        # v2 performance build: continuous 30 fps is requested directly by root.
        assert not controllers and manifest.attrib["frameRate"] == "30"
        frames = {}
        for mode in ("normal", "action"):
            rx = re.compile(rf"assets/{mode}/pic_(\d+)\.webp$")
            items = sorted((int(m.group(1)), n) for n in z.namelist() if (m := rx.match(n)))
            assert [i for i, _ in items] == list(range(82)), f"{mode}: frame indexes invalid"
            frames[mode] = [z.read(n) for _, n in items]
        expected_size = None
        for mode, blobs in frames.items():
            for i, b in enumerate(blobs):
                im = Image.open(io.BytesIO(b))
                if expected_size is None:
                    expected_size = im.size
                assert im.size == expected_size and im.mode == "RGBA", (mode, i, im.size, im.mode)
                a = np.asarray(im.getchannel("A"))
                assert int(a.min()) == 0 and int(a.max()) == 255, (mode, i, a.min(), a.max())
                assert all(int(a[y, x]) == 0 for y, x in ((0, 0), (0, -1), (-1, 0), (-1, -1))), (mode, i, "opaque corner")
    print(f"archive: OK; nested widget: OK; frame indexes: normal/action 0..81; RGBA {expected_size[0]}x{expected_size[1]}; transparent corners on every frame")
    for mode, blobs in frames.items():
        first = pm(blobs[0])
        prev = first
        ds = []
        for b in blobs[1:]:
            cur = pm(b)
            ds.append(diff(prev, cur))
            prev = cur
        wrap = diff(prev, first)
        print(f"{mode}: adjacent premultiplied mean-abs diff min/avg/max = {min(ds):.3f}/{np.mean(ds):.3f}/{max(ds):.3f}; wrap = {wrap:.3f}")
    assert frames["normal"][0] == frames["normal"][81] == frames["action"][0] == frames["action"][81]
    print("pixel identity: normal[81] == normal[0] == action[0] == action[81] (byte-identical WebP)")
    print("RESULT: PASS")


if __name__ == "__main__":
    main()
