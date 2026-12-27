#!/usr/bin/env python3
"""HyperMAML Studio - a desktop GUI for the HyperOS MAML widget injector.

The GUI is a thin, threaded front end over tools/maml_widget_injector.py.
It uses only Tkinter (stdlib), Pillow for the preview, and an adb executable
available in PATH.  Root is required on the connected device.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import io
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
import traceback
from typing import Callable
import zipfile

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageGrab, ImageTk

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
INJECTOR = TOOLS / "maml_widget_injector.py"
BACKUPS = TOOLS / "maml_injector_backups"
LOCAL_MTZ = ROOT / "dist" / "NikkeLive.mtz"

APP_NAME = "HyperMAML Studio"
APP_VERSION = "0.2.0"

# Palette
BG = "#09111F"
HEADER = "#0D1727"
CARD = "#111D30"
CARD_2 = "#0D1829"
INPUT = "#0A1322"
BORDER = "#20314A"
BORDER_SOFT = "#18273D"
TEXT = "#EAF1FB"
MUTED = "#8EA3BF"
SUBTLE = "#617892"
ACCENT = "#5EEAD4"
ACCENT_DARK = "#0E766E"
ACCENT_BG = "#123A3B"
VIOLET = "#A78BFA"
VIOLET_BG = "#2A2355"
BLUE = "#60A5FA"
BLUE_BG = "#172E52"
SUCCESS = "#4ADE80"
WARN = "#FBBF24"
ERROR = "#FB7185"
DANGER_BG = "#3A1B29"
WHITE = "#FFFFFF"

FONT = "Segoe UI"
MONO = "Cascadia Mono"


def run_capture(cmd: list[str], timeout: float = 40) -> tuple[int, str, str]:
    try:
        p = subprocess_run(cmd, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except Exception as exc:  # Adapter raises a readable message
        return 127, "", str(exc)


def subprocess_run(cmd: list[str], timeout: float = 40):
    import subprocess
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    return subprocess.run(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace", timeout=timeout,
        creationflags=flags,
    )


@dataclass
class Device:
    serial: str
    state: str
    model: str = "Android device"
    codename: str = ""
    os_name: str = ""
    android: str = ""
    root: bool = False

    @property
    def display(self) -> str:
        bits = [self.model or self.serial]
        if self.os_name:
            bits.append(self.os_name)
        elif self.android:
            bits.append("Android " + self.android)
        return "  |  ".join(bits)


class Backend:
    """Synchronous backend calls; always invoked from a worker thread."""

    def __init__(self, adb: str = "adb"):
        self.adb = adb
        self.python = sys.executable
        self.env = dict(os.environ)
        self.env["PYTHONUTF8"] = "1"

    def _flags(self):
        import subprocess
        return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

    def list_devices(self) -> list[Device]:
        rc, out, err = run_capture([self.adb, "devices", "-l"])
        if rc != 0:
            raise RuntimeError((err or out or "adb could not be started").strip())
        devices: list[Device] = []
        for line in out.splitlines()[1:]:
            line = line.strip()
            if not line or line.startswith("*"):
                continue
            parts = line.split()
            serial = parts[0]
            state = parts[1] if len(parts) > 1 else "unknown"
            model = ""
            for token in parts[2:]:
                if token.startswith("model:"):
                    model = token.split(":", 1)[1].replace("_", " ")
            devices.append(Device(serial=serial, state=state, model=model or serial))
        return devices

    def inspect_device(self, serial: str) -> Device:
        cmd = [self.adb, "-s", serial, "shell",
               "getprop ro.product.model; getprop ro.product.device; "
               "getprop ro.mi.os.version.name; getprop ro.build.version.release; id"]
        rc, out, err = run_capture(cmd, timeout=15)
        lines = [x.strip() for x in out.splitlines() if x.strip()]
        while len(lines) < 5:
            lines.append("")
        return Device(
            serial=serial, state="device", model=lines[0] or serial,
            codename=lines[1], os_name=lines[2],
            android=lines[3], root="uid=0(root)" in lines[4],
        )

    def list_widgets(self, serial: str) -> dict:
        rc, out, err = run_capture(
            [self.python, "-X", "utf8", str(INJECTOR), "--serial", serial, "list", "--json"], timeout=40
        )
        if rc != 0:
            raise RuntimeError((err or out).strip() or "Unable to read launcher database")
        try:
            return json.loads(out.strip().splitlines()[-1])
        except Exception as exc:
            raise RuntimeError(f"Unexpected injector output: {out[:200]}") from exc

    def list_backups(self) -> list[dict]:
        result = []
        if not BACKUPS.exists():
            return result
        for p in sorted(BACKUPS.iterdir(), reverse=True):
            meta_file = p / "backup.json"
            if not p.is_dir() or not meta_file.exists():
                continue
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            bid = meta.get("backup_id", p.name)
            if bid.startswith("remove_"):
                kind = "Before removal"
            elif meta.get("product_id"):
                kind = "Before injection"
            else:
                kind = "Snapshot"
            try:
                stamp = datetime.strptime(bid.replace("remove_", ""), "%Y%m%d_%H%M%S")
                when = stamp.strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                when = bid
            result.append({"id": bid, "kind": kind, "when": when, "product_id": meta.get("product_id", "")})
        return result

    def stream(self, serial: str, args: list[str], on_line: Callable[[str], None]) -> int:
        import subprocess
        cmd = [self.python, "-X", "utf8", str(INJECTOR), "--serial", serial] + args
        p = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace", bufsize=1, env=self.env,
            creationflags=self._flags(),
        )
        assert p.stdout is not None
        for line in p.stdout:
            on_line(line.rstrip())
        return p.wait()


class DemoBackend(Backend):
    """Read-only canned backend used by --demo and documentation screenshots."""

    def list_devices(self) -> list[Device]:
        return [Device("DEMO-12S", "device", "Xiaomi 12S", "mayfly", "HyperOS 4.0", "17", True)]

    def inspect_device(self, serial: str) -> Device:
        return Device(serial, "device", "Xiaomi 12S", "mayfly", "HyperOS 4.0", "17", True)

    def list_widgets(self, serial: str) -> dict:
        return {
            "db": "/data/user_de/0/com.miui.home/databases/launcher4x6.db",
            "widgets": [
                {"id": 169, "product_id": "2de4564b-fe8b-43bc-8794-6aa5da84c88a",
                 "title": "Selected Photos", "screen": 1, "cellX": 0, "cellY": 2,
                 "spanX": 2, "spanY": 2, "appWidgetId": 101470003,
                 "originWidgetId": 101400043, "uri": "/data/.../widget_2x2"},
                {"id": 216, "product_id": "3dad7dc0-1ee6-5a99-9eb2-bc38e53096d4",
                 "title": "NIKKE Live Companion", "screen": 3, "cellX": 0, "cellY": 1,
                 "spanX": 4, "spanY": 4, "appWidgetId": 101470004,
                 "originWidgetId": 101470004, "uri": "/data/.../widget_4x4"},
            ],
        }

    def list_backups(self) -> list[dict]:
        return [
            {"id": "20261227_214021", "kind": "Before injection", "when": "2026-12-27 21:40:21", "product_id": "3dad7dc0"},
            {"id": "20261227_213719", "kind": "Before injection", "when": "2026-12-27 21:37:19", "product_id": "e9dcb8fc"},
        ]

    def stream(self, serial: str, args: list[str], on_line: Callable[[str], None]) -> int:
        on_line("[*] Demo mode is read-only. No device commands were executed.")
        return 0


def inspect_mtz_file(path: Path) -> tuple[dict, Image.Image, int]:
    """Read package metadata, picker preview and frame count for the workbench."""
    import maml_widget_injector as core
    info = core.parse_mtz(path)
    preview = None
    frames = 0
    with zipfile.ZipFile(path) as z:
        for name in (f"preview/{info['widget']}.png", f"preview/{info['widget']}_dark.png"):
            if name in z.namelist():
                preview = Image.open(io.BytesIO(z.read(name))).convert("RGBA")
                break
        for name in z.namelist():
            if name == info["widget"]:
                with zipfile.ZipFile(io.BytesIO(z.read(name))) as inner:
                    frames = sum(1 for n in inner.namelist() if n.startswith("assets/") and n.endswith(".webp"))
    if preview is None:
        preview = Image.new("RGBA", (600, 600), "#131F33")
    return {k: v for k, v in info.items() if k != "raw"}, preview, frames


def capture_window(widget: tk.Misc, path: Path) -> bool:
    """Capture only the Tk client area, excluding IME popups and other windows."""
    widget.update_idletasks()
    w, h = widget.winfo_width(), widget.winfo_height()
    if os.name != "nt":
        ImageGrab.grab(bbox=(widget.winfo_rootx(), widget.winfo_rooty(),
                             widget.winfo_rootx() + w, widget.winfo_rooty() + h)).save(path)
        return True
    import ctypes
    from ctypes import wintypes
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    hwnd = widget.winfo_id()
    hdc = user32.GetDC(hwnd)
    if not hdc:
        return False
    memdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(memdc, bmp)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
        ]

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth, bmi.biHeight = w, -h  # top-down DIB
    bmi.biPlanes, bmi.biBitCount, bmi.biCompression = 1, 32, 0
    buf = ctypes.create_string_buffer(w * h * 4)
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL
    ok = user32.PrintWindow(hwnd, memdc, 2)
    gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                                ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
    gdi32.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    gdi32.SelectObject(memdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(hwnd, hdc)
    if ok:
        Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1).save(path)
    return bool(ok)


class HyperMAMLStudio(tk.Tk):
    def __init__(self, backend: Backend, serial: str | None = None, demo: bool = False):
        super().__init__()
        self.backend = backend
        self.demo = demo
        self.requested_serial = serial
        self.queue: queue.Queue = queue.Queue()
        self.devices: list[Device] = []
        self.device_map: dict[str, str] = {}
        self.device: Device | None = None
        self.widgets: list[dict] = []
        self.backups: list[dict] = []
        self.busy = False
        self.current_mtz: Path | None = None
        self.current_info: dict | None = None
        self.current_frames = 0
        self.preview_ref = None
        self.icon_ref = None

        self.title(f"{APP_NAME} {APP_VERSION}")
        self.geometry("1260x830")
        self.minsize(1120, 760)
        self.configure(bg=BG)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._make_icon()
        self._setup_style()
        self._build_ui()
        self._update_controls()
        self.after(90, self._poll_queue)
        self.after(180, self.refresh_all)
        self.after(260, self._auto_load_local)
        if self.demo and LOCAL_MTZ.exists():
            self.current_mtz = LOCAL_MTZ

    # ------------------------------------------------------------------ visuals
    def _make_icon(self):
        size = 64
        icon = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(icon)
        d.rounded_rectangle((3, 3, 60, 60), radius=16, fill="#102B3A", outline="#5EEAD4", width=2)
        d.polygon([(32, 12), (51, 32), (32, 52), (13, 32)], fill="#5EEAD4")
        d.polygon([(32, 21), (42, 32), (32, 43), (22, 32)], fill="#0E766E")
        d.ellipse((29, 29, 35, 35), fill="#EAF1FB")
        self.icon_ref = ImageTk.PhotoImage(icon)
        self.iconphoto(True, self.icon_ref)

    def _setup_style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("TCombobox", fieldbackground=INPUT, background="#17263D", foreground=TEXT,
                    arrowcolor=ACCENT, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                    padding=(10, 7), selectbackground=INPUT, selectforeground=TEXT)
        s.map("TCombobox", fieldbackground=[("readonly", INPUT)], foreground=[("readonly", TEXT)],
              bordercolor=[("focus", ACCENT_DARK)], selectbackground=[("readonly", INPUT)])
        self.option_add("*TCombobox*Listbox.background", INPUT)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT_BG)
        self.option_add("*TCombobox*Listbox.selectForeground", ACCENT)
        self.option_add("*TCombobox*Listbox.font", (FONT, 10))

        s.configure("Treeview", background=CARD_2, fieldbackground=CARD_2, foreground=TEXT,
                    rowheight=34, borderwidth=0, font=(FONT, 10))
        s.map("Treeview", background=[("selected", "#143D41")], foreground=[("selected", "#F3FFFD")])
        s.configure("Treeview.Heading", background="#16263C", foreground=MUTED, relief="flat",
                    borderwidth=0, font=(FONT, 8, "bold"), padding=(8, 9))
        s.map("Treeview.Heading", background=[("active", "#1B2E47")])
        s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.configure("Dark.Vertical.TScrollbar", background="#213653", darkcolor="#213653",
                    lightcolor="#213653", troughcolor=CARD_2, bordercolor=CARD_2,
                    arrowcolor="#8EA3BF", arrowsize=12, gripcount=0, width=10, relief="flat")
        s.map("Dark.Vertical.TScrollbar", background=[("active", "#31517A"), ("pressed", "#3A628F")])
        s.configure("Accent.TButton", background=ACCENT, foreground="#052622", borderwidth=0,
                    focusthickness=0, padding=(16, 11), font=(FONT, 10, "bold"))
        s.map("Accent.TButton",
              background=[("disabled", "#1B3439"), ("pressed", "#39C7B2"), ("active", "#7AF3DE")],
              foreground=[("disabled", "#54716F")])
        s.configure("Secondary.TButton", background="#1A2C45", foreground=TEXT, borderwidth=0,
                    focusthickness=0, padding=(14, 9), font=(FONT, 9, "bold"))
        s.map("Secondary.TButton",
              background=[("disabled", "#152033"), ("pressed", "#223E60"), ("active", "#234263")],
              foreground=[("disabled", SUBTLE)])
        s.configure("Ghost.TButton", background=CARD, foreground=MUTED, borderwidth=0,
                    focusthickness=0, padding=(10, 7), font=(FONT, 9, "bold"))
        s.map("Ghost.TButton", background=[("active", "#182840")], foreground=[("active", TEXT)])
        s.configure("Danger.TButton", background=DANGER_BG, foreground="#FFB3BF", borderwidth=0,
                    focusthickness=0, padding=(12, 8), font=(FONT, 9, "bold"))
        s.map("Danger.TButton",
              background=[("disabled", "#241A25"), ("pressed", "#532337"), ("active", "#512839")],
              foreground=[("disabled", "#735463")])
        s.configure("Studio.Horizontal.TProgressbar", background=ACCENT, troughcolor=INPUT,
                    bordercolor=INPUT, lightcolor=ACCENT, darkcolor=ACCENT, thickness=4)

    def _card(self, parent) -> tk.Frame:
        return tk.Frame(parent, bg=CARD, highlightbackground=BORDER_SOFT, highlightthickness=1)

    def _scrollbar(self, parent) -> ttk.Scrollbar:
        return ttk.Scrollbar(parent, orient="vertical", style="Dark.Vertical.TScrollbar")

    def _build_ui(self):
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Header ---------------------------------------------------------------
        header = tk.Frame(self, bg=HEADER, height=82)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        header.grid_columnconfigure(1, weight=1)
        tk.Label(header, image=self.icon_ref, bg=HEADER).grid(row=0, column=0, rowspan=2, padx=(22, 12), pady=15)
        tk.Label(header, text="HyperMAML Studio", bg=HEADER, fg=TEXT, font=(FONT, 19, "bold")).grid(
            row=0, column=1, sticky="sw", pady=(14, 0))
        tk.Label(header, text="Native MAML widget workbench for HyperOS 4", bg=HEADER, fg=MUTED,
                 font=(FONT, 10)).grid(row=1, column=1, sticky="nw", pady=(1, 12))

        device_box = tk.Frame(header, bg=HEADER)
        device_box.grid(row=0, column=2, rowspan=2, padx=(12, 22), sticky="e")
        tk.Label(device_box, text="CONNECTED DEVICE", bg=HEADER, fg=SUBTLE, font=(FONT, 8, "bold")).pack(anchor="w")
        row = tk.Frame(device_box, bg=HEADER)
        row.pack(anchor="e", pady=(5, 0))
        self.device_combo = ttk.Combobox(row, state="readonly", width=37, font=(FONT, 10))
        self.device_combo.pack(side="left", ipady=1)
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_selected)
        self.refresh_btn = ttk.Button(row, text="Refresh", style="Secondary.TButton", command=self.refresh_all)
        self.refresh_btn.pack(side="left", padx=(8, 0))
        tk.Frame(self, bg=BORDER_SOFT, height=1).grid(row=0, column=0, sticky="sew")

        # Body -----------------------------------------------------------------
        body = tk.Frame(self, bg=BG)
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=16)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        # Left: package workbench
        left = self._card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        left.configure(width=354)
        left.grid_propagate(False)
        tk.Label(left, text="WIDGET PACKAGE", bg=CARD, fg=ACCENT, font=(FONT, 9, "bold")).pack(
            anchor="w", padx=20, pady=(18, 2))
        tk.Label(left, text="Choose a self-contained MAML .mtz", bg=CARD, fg=MUTED, font=(FONT, 9)).pack(
            anchor="w", padx=20)
        self.preview_frame = tk.Frame(left, bg=INPUT, width=316, height=300, highlightbackground=BORDER,
                                       highlightthickness=1)
        self.preview_frame.pack(padx=18, pady=(14, 14))
        self.preview_frame.pack_propagate(False)
        self.preview_label = tk.Label(self.preview_frame, bg=INPUT, fg=SUBTLE, text="No package selected",
                                      font=(FONT, 10))
        self.preview_label.pack(fill="both", expand=True)

        self.pkg_title = tk.Label(left, text="Nothing selected", bg=CARD, fg=TEXT, font=(FONT, 15, "bold"),
                                  anchor="w", wraplength=312, justify="left")
        self.pkg_title.pack(fill="x", padx=20)
        self.chip_row = tk.Frame(left, bg=CARD)
        self.chip_row.pack(fill="x", padx=20, pady=(10, 8))
        self.pkg_meta = tk.Label(left, text="Select a build from dist/ or browse for an MTZ.", bg=CARD,
                                 fg=MUTED, font=(FONT, 9), justify="left", anchor="w", wraplength=310)
        self.pkg_meta.pack(fill="x", padx=20)
        self.pkg_path = tk.Label(left, text="", bg=CARD, fg=SUBTLE, font=(MONO, 8), justify="left",
                                 anchor="w", wraplength=310)
        self.pkg_path.pack(fill="x", padx=20, pady=(6, 0))

        actions = tk.Frame(left, bg=CARD)
        actions.pack(side="bottom", fill="x", padx=20, pady=20)
        self.browse_btn = ttk.Button(actions, text="Browse MTZ", style="Secondary.TButton", command=self.browse_mtz)
        self.browse_btn.pack(side="left")
        self.install_btn = ttk.Button(actions, text="Install to Desktop", style="Accent.TButton", command=self.install_mtz)
        self.install_btn.pack(side="right")
        tk.Label(left, text="A launcher database snapshot is created before every write.",
                 bg=CARD, fg=SUBTLE, font=(FONT, 8)).pack(side="bottom", anchor="w", padx=20, pady=(0, 14))

        # Right side
        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(0, weight=3)
        right.grid_rowconfigure(1, weight=2)

        # Installed widgets
        installed = self._card(right)
        installed.grid(row=0, column=0, sticky="nsew", pady=(0, 14))
        installed.grid_columnconfigure(0, weight=1)
        installed.grid_rowconfigure(1, weight=1)
        top = tk.Frame(installed, bg=CARD)
        top.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 10))
        tk.Label(top, text="INSTALLED ON DEVICE", bg=CARD, fg=ACCENT, font=(FONT, 9, "bold")).pack(side="left")
        self.count_badge = tk.Label(top, text="0", bg=ACCENT_BG, fg=ACCENT, font=(FONT, 8, "bold"), padx=8, pady=2)
        self.count_badge.pack(side="left", padx=(10, 0))
        self.remove_btn = ttk.Button(top, text="Remove Selected", style="Danger.TButton", command=self.remove_selected)
        self.remove_btn.pack(side="right")
        self.reload_btn = ttk.Button(top, text="Reload", style="Ghost.TButton", command=self.refresh_all)
        self.reload_btn.pack(side="right", padx=(0, 5))

        table_wrap = tk.Frame(installed, bg=CARD_2)
        table_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        table_wrap.grid_rowconfigure(0, weight=1)
        table_wrap.grid_columnconfigure(0, weight=1)
        self.widget_tree = ttk.Treeview(
            table_wrap, columns=("title", "position", "size", "id", "product"), show="headings",
            selectmode="browse", height=5)
        for col, text, width, anchor, stretch in [
            ("title", "WIDGET", 230, "w", True), ("position", "DESKTOP SLOT", 150, "w", False),
            ("size", "SIZE", 65, "center", False), ("id", "WIDGET ID", 105, "center", False),
            ("product", "PRODUCT ID", 135, "w", False),
        ]:
            self.widget_tree.heading(col, text=text, anchor=anchor)
            self.widget_tree.column(col, width=width, anchor=anchor, stretch=stretch)
        self.widget_tree.grid(row=0, column=0, sticky="nsew")
        self.widget_tree.bind("<<TreeviewSelect>>", lambda e: self._update_controls())
        self.widget_scroll = self._scrollbar(table_wrap)
        self.widget_scroll.configure(command=self.widget_tree.yview)
        self.widget_scroll.grid(row=0, column=1, sticky="ns")
        self.widget_tree.configure(yscrollcommand=self.widget_scroll.set)

        # Lower panels
        lower = tk.Frame(right, bg=BG)
        lower.grid(row=1, column=0, sticky="nsew")
        lower.grid_rowconfigure(0, weight=1)
        lower.grid_columnconfigure(0, weight=1)
        lower.grid_columnconfigure(1, weight=1)

        backup_card = self._card(lower)
        backup_card.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        backup_card.grid_columnconfigure(0, weight=1)
        backup_card.grid_rowconfigure(1, weight=1)
        bh = tk.Frame(backup_card, bg=CARD)
        bh.grid(row=0, column=0, sticky="ew", padx=18, pady=(15, 8))
        tk.Label(bh, text="RESTORE POINTS", bg=CARD, fg=VIOLET, font=(FONT, 9, "bold")).pack(side="left")
        self.backup_count = tk.Label(bh, text="0", bg=VIOLET_BG, fg="#D8CCFF", font=(FONT, 8, "bold"), padx=8, pady=2)
        self.backup_count.pack(side="left", padx=(10, 0))
        bw = tk.Frame(backup_card, bg=CARD_2)
        bw.grid(row=1, column=0, sticky="nsew", padx=14)
        bw.grid_rowconfigure(0, weight=1)
        bw.grid_columnconfigure(0, weight=1)
        self.backup_tree = ttk.Treeview(bw, columns=("when", "kind", "id"), show="headings", selectmode="browse", height=4)
        for col, text, width, stretch in [("when", "CREATED", 128, True), ("kind", "KIND", 105, True), ("id", "REF", 80, False)]:
            self.backup_tree.heading(col, text=text, anchor="w")
            self.backup_tree.column(col, width=width, anchor="w", stretch=stretch)
        self.backup_tree.grid(row=0, column=0, sticky="nsew")
        bscroll = self._scrollbar(bw)
        bscroll.configure(command=self.backup_tree.yview)
        bscroll.grid(row=0, column=1, sticky="ns")
        self.backup_tree.configure(yscrollcommand=bscroll.set)
        self.backup_tree.bind("<<TreeviewSelect>>", lambda e: self._update_controls())
        bottom_b = tk.Frame(backup_card, bg=CARD)
        bottom_b.grid(row=2, column=0, sticky="ew", padx=14, pady=12)
        self.restore_btn = ttk.Button(bottom_b, text="Restore Selected", style="Secondary.TButton", command=self.restore_selected)
        self.restore_btn.pack(side="right")
        tk.Label(bottom_b, text="Rollback launcher DB", bg=CARD, fg=SUBTLE, font=(FONT, 8)).pack(side="left")

        activity = self._card(lower)
        activity.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        activity.grid_columnconfigure(0, weight=1)
        activity.grid_rowconfigure(1, weight=1)
        ah = tk.Frame(activity, bg=CARD)
        ah.grid(row=0, column=0, sticky="ew", padx=18, pady=(15, 8))
        tk.Label(ah, text="ACTIVITY", bg=CARD, fg=BLUE, font=(FONT, 9, "bold")).pack(side="left")
        tk.Button(ah, text="Clear", bg=CARD, fg=SUBTLE, activebackground=CARD, activeforeground=TEXT,
                  relief="flat", bd=0, font=(FONT, 8), cursor="hand2", command=self.clear_log).pack(side="right")
        log_wrap = tk.Frame(activity, bg=CARD_2)
        log_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        log_wrap.grid_rowconfigure(0, weight=1)
        log_wrap.grid_columnconfigure(0, weight=1)
        self.log = tk.Text(log_wrap, bg=CARD_2, fg="#C7D4E6", insertbackground=ACCENT, relief="flat",
                           bd=0, padx=10, pady=8, font=(MONO, 9), wrap="word", height=7, state="disabled",
                           selectbackground="#23445A")
        self.log.grid(row=0, column=0, sticky="nsew")
        lscroll = self._scrollbar(log_wrap)
        lscroll.configure(command=self.log.yview)
        lscroll.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=lscroll.set)
        self.log.tag_configure("time", foreground=SUBTLE)
        self.log.tag_configure("info", foreground="#BFD0E5")
        self.log.tag_configure("ok", foreground=SUCCESS)
        self.log.tag_configure("warn", foreground=WARN)
        self.log.tag_configure("error", foreground=ERROR)
        self.log.tag_configure("cmd", foreground=ACCENT)

        # Status bar -----------------------------------------------------------
        status = tk.Frame(self, bg=HEADER, height=36)
        status.grid(row=2, column=0, sticky="ew")
        status.grid_propagate(False)
        status.grid_columnconfigure(1, weight=1)
        self.status_dot = tk.Canvas(status, width=12, height=12, bg=HEADER, highlightthickness=0)
        self.status_dot.grid(row=0, column=0, padx=(20, 6))
        self.status_dot.create_oval(2, 2, 10, 10, fill=SUBTLE, outline="", tags="dot")
        self.status_text = tk.Label(status, text="Starting...", bg=HEADER, fg=MUTED, font=(FONT, 9))
        self.status_text.grid(row=0, column=1, sticky="w")
        self.progress = ttk.Progressbar(status, mode="indeterminate", length=130, style="Studio.Horizontal.TProgressbar")
        self.progress.grid(row=0, column=2, padx=(12, 14))
        self.footer = tk.Label(status, text="Root ADB  /  HyperOS 4 database injector", bg=HEADER, fg=SUBTLE, font=(FONT, 8))
        self.footer.grid(row=0, column=3, padx=(0, 20))

    # --------------------------------------------------------------- app events
    def _log(self, message: str, tag: str = "info"):
        self.log.configure(state="normal")
        self.log.insert("end", time.strftime("%H:%M:%S  "), "time")
        self.log.insert("end", message + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _status(self, text: str, color: str = SUBTLE):
        self.status_text.configure(text=text)
        self.status_dot.itemconfigure("dot", fill=color)

    def _set_busy(self, busy: bool, label: str | None = None):
        self.busy = busy
        if busy:
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
            self._status(label or "Working...", ACCENT)
        else:
            self.progress.stop()
            self.progress.configure(mode="determinate", value=0)
        self._update_controls()

    def _update_controls(self):
        idle = not self.busy
        self.browse_btn.configure(state="normal" if idle else "disabled")
        self.refresh_btn.configure(state="normal" if idle else "disabled")
        self.reload_btn.configure(state="normal" if idle else "disabled")
        self.install_btn.configure(state="normal" if idle and self.current_mtz else "disabled")
        self.remove_btn.configure(state="normal" if idle and bool(self.widget_tree.selection()) else "disabled")
        self.restore_btn.configure(state="normal" if idle and bool(self.backup_tree.selection()) else "disabled")
        self.device_combo.configure(state="readonly" if idle and self.devices else "disabled")

    def _poll_queue(self):
        try:
            while True:
                event = self.queue.get_nowait()
                kind = event[0]
                if kind == "log":
                    _, line, tag = event
                    self._log(line, tag)
                elif kind == "devices":
                    _, devices = event
                    self._apply_devices(devices)
                elif kind == "refreshed":
                    _, device, widgets, backups = event
                    self._apply_refresh(device, widgets, backups)
                elif kind == "done":
                    _, label, rc, refresh = event
                    self._set_busy(False)
                    if rc == 0:
                        self._log(f"{label}: completed successfully.", "ok")
                        self._status(f"{label}: complete", SUCCESS)
                    else:
                        self._log(f"{label}: failed with exit code {rc}.", "error")
                        self._status(f"{label}: failed", ERROR)
                    if refresh and rc == 0:
                        self.after(500, self.refresh_all)
                elif kind == "error":
                    _, where, msg = event
                    self._set_busy(False)
                    self._log(f"{where}: {msg}", "error")
                    self._status(f"{where}: failed", ERROR)
        except queue.Empty:
            pass
        self.after(90, self._poll_queue)

    def _worker(self, fn: Callable[[], None]):
        threading.Thread(target=fn, daemon=True).start()

    # ----------------------------------------------------------------- refresh
    def _auto_load_local(self):
        if self.current_info is None:
            candidate = self.current_mtz or LOCAL_MTZ
            if candidate.exists():
                self.load_mtz(candidate, quiet=True)

    def refresh_all(self):
        if self.busy:
            return
        self._set_busy(True, "Inspecting connected devices...")
        self._worker(self._refresh_worker)

    def _refresh_worker(self):
        try:
            devices = self.backend.list_devices()
            self.queue.put(("devices", devices))
            usable = [d for d in devices if d.state == "device"]
            if not usable:
                self.queue.put(("refreshed", None, [], self.backend.list_backups()))
                return
            desired = self.requested_serial or (self.device.serial if self.device and any(d.serial == self.device.serial for d in usable) else usable[0].serial)
            device = self.backend.inspect_device(desired)
            if not device.root:
                raise RuntimeError("ADB shell is not root. Enable root ADB (KernelSU/Magisk) first.")
            data = self.backend.list_widgets(desired)
            self.queue.put(("refreshed", device, data.get("widgets", []), self.backend.list_backups()))
        except Exception as exc:
            self.queue.put(("error", "Refresh", str(exc)))

    def _apply_devices(self, devices: list[Device]):
        self.devices = devices
        self.device_map = {}
        labels = []
        for d in devices:
            if d.state == "device":
                label = d.display
            else:
                label = f"{d.model or d.serial}  [{d.state.upper()}]"
            self.device_map[label] = d.serial
            labels.append(label)
        self.device_combo["values"] = labels
        if self.device and self.device.display in self.device_map:
            self.device_combo.set(self.device.display)
        elif labels and not self.device_combo.get():
            self.device_combo.set(labels[0])

    def _on_device_selected(self, _event=None):
        label = self.device_combo.get()
        serial = self.device_map.get(label)
        if serial:
            self.requested_serial = serial
            self.device = None
            self.refresh_all()

    def _apply_refresh(self, device: Device | None, widgets: list[dict], backups: list[dict]):
        self._set_busy(False)
        self.device = device
        self.widgets = widgets
        self.backups = backups
        self.widget_tree.delete(*self.widget_tree.get_children())
        for w in widgets:
            pos = f"Page {w['screen']}  -  col {w['cellX'] + 1}, row {w['cellY'] + 1}"
            self.widget_tree.insert("", "end", iid=w["product_id"], values=(
                w["title"], pos, f"{w['spanX']} x {w['spanY']}", w["appWidgetId"], w["product_id"][:13] + "..."))
        self.count_badge.configure(text=str(len(widgets)))
        self.backup_tree.delete(*self.backup_tree.get_children())
        for b in backups:
            ref = b["id"].split("_")[-1]
            self.backup_tree.insert("", "end", iid=b["id"], values=(b["when"], b["kind"], ref))
        self.backup_count.configure(text=str(len(backups)))
        # Reselect the live widget after a refresh when possible.
        if widgets:
            target = next((w for w in widgets if w["title"].lower().startswith("nikke")), widgets[-1])
            iid = target["product_id"]
            if self.widget_tree.exists(iid):
                self.widget_tree.selection_set(iid)
        if device:
            label = device.display
            if label in self.device_map:
                self.device_combo.set(label)
            self.footer.configure(text=f"{device.codename or 'android'}  /  root ADB  /  HyperOS 4 injector")
            self._status(f"Ready - {device.model} - {len(widgets)} MAML widget(s), {len(backups)} restore point(s)", SUCCESS)
            self._log(f"Device ready: {device.model} ({device.codename}), {device.os_name or 'HyperOS'}, Android {device.android}, root={device.root}.", "ok")
        else:
            self._status("No authorized device found. Connect a rooted HyperOS 4 phone with USB debugging.", WARN)
            self._log("No authorized ADB device was found.", "warn")
        self._update_controls()

    # ------------------------------------------------------------------ package
    def browse_mtz(self):
        initial = ROOT / "dist"
        path = filedialog.askopenfilename(
            title="Select a MAML widget package", initialdir=str(initial if initial.exists() else ROOT),
            filetypes=[("MAML widget packages", "*.mtz"), ("All files", "*.*")],
        )
        if path:
            self.load_mtz(Path(path))

    def load_mtz(self, path: Path, quiet: bool = False):
        try:
            info, preview, frames = inspect_mtz_file(path)
        except Exception as exc:
            messagebox.showerror("Unsupported package", str(exc), parent=self)
            self._log(f"Package rejected: {exc}", "error")
            return
        self.current_mtz = path
        self.current_info = info
        self.current_frames = frames
        img = preview.resize((298, 298), Image.Resampling.LANCZOS)
        # Fit without distortion by letterboxing on the dark input background.
        canvas = Image.new("RGBA", (314, 298), INPUT)
        w, h = img.size
        if h > 298:
            nw = int(w * 298 / h)
            img = img.resize((nw, 298), Image.Resampling.LANCZOS)
            w, h = img.size
        if w > 314:
            nh = int(h * 314 / w)
            img = img.resize((314, nh), Image.Resampling.LANCZOS)
            w, h = img.size
        canvas.alpha_composite(img, ((314 - w) // 2, (298 - h) // 2))
        self.preview_ref = ImageTk.PhotoImage(canvas.convert("RGB"))
        self.preview_label.configure(image=self.preview_ref, text="")
        display_title = info["title"]
        if self.demo and "NIKKE" in display_title:
            display_title = "NIKKE Live Companion"
        self.pkg_title.configure(text=display_title)
        for child in self.chip_row.winfo_children():
            child.destroy()
        for text, bg, fg in [
            (f"{info['spanX']} x {info['spanY']}", ACCENT_BG, ACCENT),
            (f"{len(path.read_bytes()) / 1048576:.1f} MiB", BLUE_BG, "#9BC8FF"),
            (f"{frames} frames", VIOLET_BG, "#D8CCFF"),
        ]:
            tk.Label(self.chip_row, text=text, bg=bg, fg=fg, font=(FONT, 8, "bold"), padx=8, pady=3).pack(side="left", padx=(0, 6))
        self.pkg_meta.configure(
            text=f"typeTag: {info['typeTag']}\nversion: {info['versionCode']}    widget: {info['widget']}\nproduct: {info['product_id']}"
        )
        try:
            shown = str(path.relative_to(ROOT))
        except Exception:
            shown = str(path)
        self.pkg_path.configure(text=shown)
        if not quiet:
            self._log(f"Loaded package: {info['title']} ({info['spanX']}x{info['spanY']}, {len(path.read_bytes())/1048576:.2f} MiB).", "info")
        self._update_controls()

    # ------------------------------------------------------------------ actions
    def _confirm(self, title: str, message: str) -> bool:
        return messagebox.askyesno(title, message, parent=self, icon="warning")

    def _run_injector(self, args: list[str], label: str, refresh: bool = True):
        if not self.device:
            messagebox.showwarning("No device", "No rooted device is selected.", parent=self)
            return
        self._set_busy(True, label)
        self._log(f"> {label}", "cmd")
        serial = self.device.serial
        def work():
            try:
                def on_line(line: str):
                    tag = "info"
                    if line.startswith("[*]"):
                        tag = "cmd"
                    elif line.lower().startswith(("error", "traceback")):
                        tag = "error"
                    self.queue.put(("log", line, tag))
                rc = self.backend.stream(serial, args, on_line)
                self.queue.put(("done", label, rc, refresh))
            except Exception as exc:
                self.queue.put(("error", label, str(exc)))
        self._worker(work)

    def install_mtz(self):
        if not self.current_mtz or not self.current_info:
            return
        if self.demo:
            self._log("Demo mode: install is disabled in the documentation preview.", "warn")
            return
        info = self.current_info
        message = (
            f"Install \"{info['title']}\" on {self.device.model if self.device else 'the connected device'}?\n\n"
            f"Package: {self.current_mtz.name}\nSize: {info['spanX']} x {info['spanY']}\n"
            f"Product: {info['product_id']}\n\n"
            "The injector will snapshot the launcher database, stage the MAML payload, update one favorites row and restart HOME."
        )
        if self._confirm("Install MAML widget", message):
            self._run_injector(["inject", str(self.current_mtz)], "Installing widget")

    def remove_selected(self):
        sel = self.widget_tree.selection()
        if not sel:
            return
        product_id = sel[0]
        row = next((w for w in self.widgets if w["product_id"] == product_id), None)
        if not row:
            return
        if self.demo:
            self._log("Demo mode: removal is disabled in the documentation preview.", "warn")
            return
        message = (
            f"Remove \"{row['title']}\" from the desktop?\n\n"
            f"Product: {product_id}\nSlot: page {row['screen']}, col {row['cellX'] + 1}, row {row['cellY'] + 1}\n\n"
            "A fresh snapshot is taken first. The widget resources and its favorites row will be deleted, then HOME restarts."
        )
        if self._confirm("Remove MAML widget", message):
            self._run_injector(["remove", product_id], "Removing widget")

    def restore_selected(self):
        sel = self.backup_tree.selection()
        if not sel:
            return
        backup_id = sel[0]
        if self.demo:
            self._log("Demo mode: restore is disabled in the documentation preview.", "warn")
            return
        message = (
            f"Restore launcher database from snapshot {backup_id}?\n\n"
            "This rolls the home-screen layout back to the snapshot. Widgets or icon moves made after it will be lost. "
            "The injected resource recorded in the snapshot metadata is removed, and HOME restarts."
        )
        if self._confirm("Restore snapshot", message):
            self._run_injector(["restore", backup_id], "Restoring snapshot")

    def _on_close(self):
        if self.busy and not messagebox.askyesno("Operation in progress", "The injector is still running. Close the window anyway?", parent=self):
            return
        self.destroy()


def main():
    ap = argparse.ArgumentParser(description="HyperMAML Studio GUI")
    ap.add_argument("--serial", help="preferred adb serial")
    ap.add_argument("--adb", default="adb", help="adb executable (default: adb from PATH)")
    ap.add_argument("--demo", action="store_true", help="read-only mock device for UI preview")
    ap.add_argument("--screenshot", type=Path, help="save a window screenshot, then exit")
    ap.add_argument("--capture-delay", type=float, default=2.5, help="seconds before screenshot")
    args = ap.parse_args()
    backend = DemoBackend(args.adb) if args.demo else Backend(args.adb)
    app = HyperMAMLStudio(backend, serial=args.serial, demo=args.demo)
    if args.screenshot:
        def capture():
            try:
                args.screenshot.parent.mkdir(parents=True, exist_ok=True)
                if not capture_window(app, args.screenshot):
                    raise RuntimeError("PrintWindow capture failed")
            finally:
                app.after(100, app.destroy)
        app.after(int(args.capture_delay * 1000), capture)
    app.mainloop()


if __name__ == "__main__":
    main()
