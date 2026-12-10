"""Chrome Multi Launcher - desktop app (CustomTkinter).

Opens many Chrome profile shortcuts (1.lnk .. 45.lnk and -1.lnk .. -30.lnk on
your Desktop) in one click, by batch.
A typed link is opened; an empty link box opens Chrome on its New Tab page.
"""
from __future__ import annotations

import math
import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

import chrome_windows
import launcher_core as core
from launcher_core import GROUP_MINUS, Target

APP_TITLE = "Chrome Multi Launcher"
CONFIRM_ABOVE = 20  # ask before opening more windows than this

BG = "#323C4D"
PANEL = "#3D485B"
FIELD = "#4A566B"
HOVER = "#57647B"
BORDER = "#5F6D85"
ACCENT = "#3B82F6"
ACCENT_HOVER = "#2F6FDB"
STOP = "#B91C1C"
TEXT = "#F7F9FC"
MUTED = "#C5CEDD"
COLUMNS = 5
BATCH_SIZES = ["5", "8", "10", "15"]


def resource_path(relative: str) -> Path:
    """Find bundled files both from source and from a PyInstaller exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


def button(parent, text, command, **kw):
    options = dict(height=36, corner_radius=10, fg_color=FIELD, hover_color=HOVER,
                   border_width=1, border_color=BORDER, text_color=TEXT)
    options.update(kw)
    return ctk.CTkButton(parent, text=text, command=command, **options)


def entry(parent, **kw):
    return ctk.CTkEntry(parent, corner_radius=10, fg_color=FIELD, border_width=1,
                        border_color=BORDER, text_color=TEXT, **kw)


def panel(parent):
    frame = ctk.CTkFrame(parent, fg_color=PANEL, corner_radius=12, border_width=1, border_color=BORDER)
    frame.pack(fill="x", padx=4, pady=6)
    return frame


class App(ctk.CTk):
    def __init__(self) -> None:
        super().__init__(fg_color=BG)
        self.cfg = core.load_config()
        self.counts = {g: int(self.cfg[f"{g}_count"]) for g in core.GROUPS}
        self.selected = {g: set() for g in core.GROUPS}  # chosen batch indexes
        self.custom = None  # targets from the From/To boxes, or None when they are empty
        self.chips = {}
        self.events = queue.Queue()
        self.stop_flag = threading.Event()
        self.worker = None
        self.tracker = chrome_windows.Tracker()
        self.track_until = 0.0
        self.closing = False

        self.title(APP_TITLE)
        self.geometry("760x520")
        self.minsize(680, 300)
        icon = resource_path("assets/icon.ico")
        if sys.platform.startswith("win") and icon.exists():
            # CustomTkinter sets its own icon shortly after start-up, so set ours later.
            self.after(250, lambda: self.iconbitmap(str(icon)))

        self.url_var = ctk.StringVar(value=str(self.cfg["url"]))
        self.folder_var = ctk.StringVar(value=str(self.cfg["folder"]))
        self.delay_var = ctk.StringVar(value=str(self.cfg["delay_ms"]))
        self.size_var = ctk.StringVar(value=str(self.cfg["batch_size"]))
        self.custom_group = ctk.StringVar(value="Main")

        self._build_ui()
        self._draw_batches()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._drain_events)
        self.after(500, self._track_windows)
        self.after(400, self._fit_height)  # again once display scaling is known

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(16, 6))
        ctk.CTkLabel(header, text=APP_TITLE, text_color=TEXT,
                     font=ctk.CTkFont(size=20, weight="bold")).pack(side="left")
        button(header, "\u2699 Settings", self._toggle_settings, width=100).pack(side="right")

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=20, pady=(4, 16))
        footer.grid_columnconfigure(0, weight=1)
        self.count_label = ctk.CTkLabel(footer, text="", text_color=TEXT, anchor="w",
                                        font=ctk.CTkFont(size=16, weight="bold"))
        self.count_label.grid(row=0, column=0, sticky="w")
        self.status = ctk.CTkLabel(footer, text="Ready", text_color=MUTED, anchor="w")
        self.status.grid(row=1, column=0, sticky="w")
        self.go = button(footer, "", self._go, width=210, height=46, fg_color=ACCENT,
                         hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=15, weight="bold"))
        self.go.grid(row=0, column=2, rowspan=2)
        self.close_btn = button(footer, "Close opened (0)", self._close_opened, width=170, height=46)
        self.close_btn.grid(row=0, column=1, rowspan=2, padx=(0, 10))
        self.progress = ctk.CTkProgressBar(footer, height=5, fg_color=FIELD, progress_color=ACCENT)
        self.progress.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.progress.set(0)

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="x", padx=10)

        self.settings = ctk.CTkFrame(self.body, fg_color=PANEL, corner_radius=12,
                                     border_width=1, border_color=BORDER)
        row = ctk.CTkFrame(self.settings, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(row, text="Shortcut folder", text_color=MUTED).pack(side="left")
        entry(row, textvariable=self.folder_var).pack(side="left", fill="x", expand=True, padx=8)
        button(row, "Browse", self._browse, width=80).pack(side="left")
        row = ctk.CTkFrame(self.settings, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(4, 12))
        ctk.CTkLabel(row, text="Batch size", text_color=MUTED).pack(side="left")
        ctk.CTkOptionMenu(row, values=BATCH_SIZES, variable=self.size_var, width=80,
                          fg_color=FIELD, button_color=BORDER, button_hover_color=HOVER,
                          command=lambda _v: self._resize_batches()).pack(side="left", padx=(8, 24))
        ctk.CTkLabel(row, text="Delay (ms)", text_color=MUTED).pack(side="left")
        entry(row, textvariable=self.delay_var, width=80).pack(side="left", padx=8)

        self.link_panel = panel(self.body)
        url = entry(self.link_panel, textvariable=self.url_var, height=42)
        url.pack(fill="x", padx=14, pady=(14, 4))
        url.bind("<Return>", lambda _e: self._start())
        self.hint = ctk.CTkLabel(self.link_panel, text="", text_color=MUTED, anchor="w")
        self.hint.pack(fill="x", padx=16, pady=(0, 8))
        self.url_var.trace_add("write", lambda *_: self._update_hint())
        self._update_hint()

        card = panel(self.body)
        self.grids = {}
        for group in core.GROUPS:
            title = "Minus" if group == GROUP_MINUS else "Main"
            ctk.CTkLabel(card, text=title, text_color=MUTED, anchor="w").pack(fill="x", padx=16, pady=(8, 0))
            grid = ctk.CTkFrame(card, fg_color="transparent")
            grid.pack(fill="x", padx=10)
            grid.grid_columnconfigure(tuple(range(COLUMNS)), weight=1, uniform="batch")
            self.grids[group] = grid
        ctk.CTkLabel(card, text="Custom range", text_color=MUTED, anchor="w").pack(fill="x", padx=16, pady=(8, 0))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(4, 12))
        # No textvariable here: CustomTkinter hides the placeholder when one is set.
        self.from_box = entry(row, width=80, height=36, placeholder_text="From", justify="center")
        self.from_box.pack(side="left")
        ctk.CTkLabel(row, text="to", text_color=MUTED).pack(side="left", padx=8)
        self.to_box = entry(row, width=80, height=36, placeholder_text="To", justify="center")
        self.to_box.pack(side="left")
        for box in (self.from_box, self.to_box):
            box.bind("<KeyRelease>", lambda e: self._custom_changed() if e.keysym != "Return" else None)
            box.bind("<Return>", lambda _e: self._start())
        ctk.CTkSegmentedButton(row, values=["Main", "Minus"], variable=self.custom_group, height=36, width=150,
                               fg_color=FIELD, selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                               unselected_color=FIELD, unselected_hover_color=HOVER, text_color=TEXT,
                               command=lambda _v: self._custom_changed()).pack(side="left", padx=(12, 0))
        button(row, "Clear", self._clear, width=80).pack(side="right")
        button(row, "Select all", self._select_all, width=100).pack(side="right", padx=8)

    def _toggle_settings(self) -> None:
        if self.settings.winfo_manager():
            self.settings.pack_forget()
            self._fit_height()
        else:
            self.settings.pack(fill="x", padx=4, pady=6, before=self.link_panel)
        self._fit_height()

    def _fit_height(self) -> None:
        """Size the window to exactly what it holds, so there is no empty area."""
        if self.state() == "zoomed":
            return
        self.update_idletasks()
        scale = ctk.ScalingTracker.get_window_scaling(self)
        self.geometry(f"760x{math.ceil(self.winfo_reqheight() / scale)}")

    def _update_hint(self) -> None:
        text = self.url_var.get().strip()
        if len(text) > 70:
            text = text[:67] + "..."
        self.hint.configure(text=f"Opens {text}" if text else "Website link is optional. Empty opens a new tab.")

    # ------------------------------------------------------------- batches
    def _batch_size(self) -> int:
        return int(self.size_var.get())

    def _draw_batches(self) -> None:
        for chip in self.chips.values():
            chip.destroy()
        self.chips = {}
        for group in core.GROUPS:
            for index, numbers in enumerate(core.batches(self.counts[group], self._batch_size())):
                first, last = numbers[0], numbers[-1]
                if group == GROUP_MINUS:
                    text = f"-{first} to -{last}"
                else:
                    text = f"{first} \u2013 {last}"
                chip = button(self.grids[group], text, lambda g=group, i=index: self._toggle(g, i),
                              width=80, height=46, font=ctk.CTkFont(size=15))
                chip.grid(row=index // COLUMNS, column=index % COLUMNS, sticky="ew", padx=4, pady=4)
                self.chips[group, index] = chip
        self._refresh()
        self._fit_height()

    def _resize_batches(self) -> None:
        if self._running():
            self.size_var.set(str(self.cfg["batch_size"]))
            return
        self.cfg["batch_size"] = self._batch_size()
        self.selected = {g: set() for g in core.GROUPS}
        self._draw_batches()

    def _clear_custom(self) -> None:
        for box in (self.from_box, self.to_box):
            if box.get():
                box.delete(0, "end")
        self.custom = None

    def _custom_changed(self) -> None:
        """Typing in From/To replaces the batch buttons with that exact range."""
        start, end = self.from_box.get(), self.to_box.get()
        if not start.strip() and not end.strip():
            self.custom = None
            self._refresh()
            return
        group = GROUP_MINUS if self.custom_group.get() == "Minus" else core.GROUP_MAIN
        self.selected = {g: set() for g in core.GROUPS}
        try:
            numbers = core.parse_range(start, end, self.counts[group])
        except ValueError as exc:
            self.custom = []
            if not self._running():
                self.status.configure(text=str(exc))
        else:
            self.custom = [Target(group, n) for n in numbers]
            if not self._running():
                self.status.configure(text=f"Opens {self.custom[0].label} to {self.custom[-1].label}")
        self._refresh()

    def _toggle(self, group: str, index: int) -> None:
        self._clear_custom()
        self.selected[group] ^= {index}
        self._refresh()

    def _select_all(self) -> None:
        self._clear_custom()
        for group, index in self.chips:
            self.selected[group].add(index)
        self._refresh()

    def _clear(self) -> None:
        self._clear_custom()
        self.selected = {g: set() for g in core.GROUPS}
        self._refresh()

    def _targets(self):
        if self.custom is not None:
            return list(self.custom)
        targets = []
        for group in core.GROUPS:
            split = core.batches(self.counts[group], self._batch_size())
            targets.extend(Target(group, n) for i in sorted(self.selected[group]) for n in split[i])
        return targets

    def _refresh(self) -> None:
        for (group, index), chip in self.chips.items():
            on = index in self.selected[group]
            chip.configure(fg_color=ACCENT if on else FIELD,
                           hover_color=ACCENT_HOVER if on else HOVER,
                           border_color=ACCENT if on else BORDER)
        total = len(self._targets())
        self.count_label.configure(text=f"{total} Chrome selected")
        if not self._running():
            self.go.configure(text=f"Open {total} Chrome")

    # ------------------------------------------------------------ settings
    def _read_delay(self) -> int:
        try:
            return max(0, min(10000, int(self.delay_var.get().strip())))
        except ValueError:
            return 600

    def _save_settings(self) -> None:
        self.cfg.update(folder=self.folder_var.get().strip(), url=self.url_var.get().strip(),
                        delay_ms=self._read_delay(), batch_size=self._batch_size())
        core.save_config(self.cfg)

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(title="Select the folder that holds your Chrome shortcuts",
                                         initialdir=self.folder_var.get() or None)
        if chosen:
            self.folder_var.set(chosen.replace("/", "\\") if sys.platform.startswith("win") else chosen)

    # ------------------------------------------------------------- launching
    def _running(self) -> bool:
        return self.worker is not None

    def _go(self) -> None:
        if self._running():
            self.stop_flag.set()
            self.status.configure(text="Stopping...")
        else:
            self._start()

    def _start(self) -> None:
        if self._running():
            return
        targets = self._targets()
        if not targets:
            if self.custom is None:
                self.status.configure(text="Select a batch or type a range first.")
            return
        folder = self.folder_var.get().strip()
        if not folder or not Path(folder).is_dir():
            messagebox.showerror(APP_TITLE, "The shortcut folder was not found. Open Settings and press Browse.")
            return
        try:
            url = core.normalize_url(self.url_var.get())
        except ValueError as exc:
            messagebox.showerror("Link problem", str(exc))
            return
        if len(targets) > CONFIRM_ABOVE and not messagebox.askyesno(
            APP_TITLE, f"You are about to open {len(targets)} Chrome windows. Continue?"
        ):
            return

        self._save_settings()
        self.stop_flag.clear()
        self.closing = False
        self.tracker.begin()
        self.attributes("-topmost", True)  # stay above the Chrome windows while opening
        self.track_until = float("inf")
        self.progress.set(0)
        self.status.configure(text="Starting...")
        self.worker = threading.Thread(
            target=self._worker_main, args=(targets, folder, url, self._read_delay()), daemon=True
        )
        self.go.configure(text="Stop", fg_color=STOP, hover_color=STOP)
        self.worker.start()

    def _worker_main(self, targets, folder, url, delay_ms) -> None:
        try:
            results = core.launch_targets(
                targets, folder, url=url, new_window=True, delay_ms=delay_ms,
                on_progress=lambda done, total, result: self.events.put(("progress", done, total)),
                should_stop=self.stop_flag.is_set,
            )
            self.events.put(("done", results))
        except Exception as exc:  # never leave the window stuck in "running"
            self.events.put(("error", str(exc) or exc.__class__.__name__))

    def _finish(self, status: str) -> None:
        self.worker = None
        self.track_until = time.monotonic() + 15  # slow windows may still be appearing
        self.status.configure(text=status)
        self.go.configure(fg_color=ACCENT, hover_color=ACCENT_HOVER)
        self._refresh()

    def _drain_events(self) -> None:
        self.after(100, self._drain_events)
        while not self.events.empty():
            event = self.events.get_nowait()
            if event[0] == "progress":
                _, done, total = event
                self.progress.set(done / total)
                self.status.configure(text=f"Opening {done} of {total}")
            elif event[0] == "error":
                self._finish(f"Error: {event[1]}")
            else:
                results = event[1]
                failed = [r for r in results if not r.ok]
                stopped = " (stopped)" if self.stop_flag.is_set() else ""
                self._finish(f"Finished{stopped}: {len(results) - len(failed)} opened, {len(failed)} failed.")
                if failed:
                    lines = "\n".join(f"{r.target.filename}: {r.message}" for r in failed[:15])
                    more = f"\n...and {len(failed) - 15} more" if len(failed) > 15 else ""
                    messagebox.showwarning(APP_TITLE, lines + more)

    # ------------------------------------------------------- opened windows
    def _track_windows(self) -> None:
        self.after(500, self._track_windows)
        if self.worker is None and time.monotonic() >= self.track_until:
            self.attributes("-topmost", False)
        count = self.tracker.scan(adopt=time.monotonic() < self.track_until)
        if self.closing:
            self.tracker.close_all()  # also catches windows that appear late
        self.close_btn.configure(text=f"Close opened ({count})")

    def _close_opened(self) -> None:
        count = self.tracker.scan(adopt=time.monotonic() < self.track_until)
        if not count and not self._running():
            self.status.configure(text="No Chrome opened by this app.")
            return
        if self._running():
            self.stop_flag.set()
        if not messagebox.askyesno(APP_TITLE, "Close all Chrome windows opened by this app?"):
            return
        self.closing = time.monotonic() < self.track_until
        self.tracker.scan(adopt=self.closing)
        self.status.configure(text=f"Closing {self.tracker.close_all()} Chrome windows")

    def _on_close(self) -> None:
        self._save_settings()
        self.destroy()


def main() -> int:
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    app = App()
    if "--selftest" in sys.argv:
        # Used by the GitHub build: start the window, draw it once, exit.
        app.update_idletasks()
        app.update()
        app.destroy()
        return 0
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
