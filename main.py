"""Chrome Multi Launcher - desktop app (CustomTkinter).

Opens many Chrome profile shortcuts (1.lnk .. 45.lnk and -1.lnk .. -30.lnk on
your Desktop) in one click, with or without a link.
"""
from __future__ import annotations

import queue
import sys
import threading
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

import launcher_core as core
from launcher_core import GROUP_MAIN, GROUP_MINUS, Target

APP_TITLE = "Chrome Multi Launcher"
CONFIRM_ABOVE = 20  # ask before opening more windows than this

CHIP_OFF = ("#E2E8F0", "#2A2F3A")
CHIP_OFF_HOVER = ("#CBD5E1", "#374151")
CHIP_ON = "#2563EB"
CHIP_ON_HOVER = "#1D4ED8"
TEXT_OFF = ("#0F172A", "#E5E7EB")
TEXT_ON = "#FFFFFF"
TEXT_MISSING = "#EF4444"
WARNING = "#F59E0B"
MUTED = ("gray35", "gray65")


def resource_path(relative: str) -> Path:
    """Find bundled files both from source and from a PyInstaller exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


class App(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = core.load_config()
        self.counts = {
            GROUP_MAIN: int(self.cfg["main_count"]),
            GROUP_MINUS: int(self.cfg["minus_count"]),
        }
        self.selected = {group: set() for group in core.GROUPS}
        self.chips = {group: {} for group in core.GROUPS}
        self.quick_entries = {}
        self.tab_groups = {}
        self.missing = set()
        self.events = queue.Queue()
        self.stop_flag = threading.Event()
        self.worker = None

        self.title(APP_TITLE)
        self.geometry("940x760")
        self.minsize(880, 680)
        self._set_icon()

        self.url_var = ctk.StringVar(value=str(self.cfg["url"]))
        self.use_url_var = ctk.BooleanVar(value=bool(self.cfg["use_url"]))
        self.new_window_var = ctk.BooleanVar(value=bool(self.cfg["new_window"]))
        self.folder_var = ctk.StringVar(value=str(self.cfg["folder"]))
        self.delay_var = ctk.StringVar(value=str(self.cfg["delay_ms"]))

        self._build_ui()
        self._on_use_url()
        self._update_summary()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._drain_events)
        self.after(300, self._check_shortcuts)

    # ------------------------------------------------------------------ UI
    def _set_icon(self) -> None:
        icon = resource_path("assets/icon.ico")
        if sys.platform.startswith("win") and icon.exists():
            # CustomTkinter sets its own icon shortly after start-up, so set ours later.
            self.after(250, lambda: self._try_icon(icon))

    def _try_icon(self, icon: Path) -> None:
        try:
            self.iconbitmap(str(icon))
        except Exception:
            pass

    def _card(self, row: int) -> ctk.CTkFrame:
        card = ctk.CTkFrame(self, corner_radius=12)
        card.grid(row=row, column=0, sticky="ew", padx=20, pady=5)
        return card

    def _build_ui(self) -> None:
        bold = ctk.CTkFont(size=14, weight="bold")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(6, weight=1)

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=22, pady=(16, 4))
        ctk.CTkLabel(header, text=APP_TITLE, font=ctk.CTkFont(size=24, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text="Open many Chrome profile shortcuts at once - with a link or without.",
            text_color=MUTED,
        ).pack(anchor="w")

        # Link card
        card = self._card(1)
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(card, text="Website link", font=bold).grid(
            row=0, column=0, sticky="w", padx=16, pady=(12, 4)
        )
        self.url_entry = ctk.CTkEntry(
            card, textvariable=self.url_var, height=36, placeholder_text="https://example.com"
        )
        self.url_entry.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 8))
        options = ctk.CTkFrame(card, fg_color="transparent")
        options.grid(row=2, column=0, sticky="w", padx=16, pady=(0, 12))
        ctk.CTkSwitch(
            options, text="Open with this link", variable=self.use_url_var, command=self._on_use_url
        ).pack(side="left", padx=(0, 28))
        ctk.CTkCheckBox(options, text="Open in a new window", variable=self.new_window_var).pack(
            side="left"
        )

        # Folder card
        card = self._card(2)
        card.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(card, text="Shortcut folder", font=bold).grid(
            row=0, column=0, padx=(16, 10), pady=(12, 4)
        )
        ctk.CTkEntry(card, textvariable=self.folder_var, height=34).grid(
            row=0, column=1, sticky="ew", pady=(12, 4)
        )
        ctk.CTkButton(card, text="Browse", width=80, command=self._browse).grid(
            row=0, column=2, padx=8, pady=(12, 4)
        )
        ctk.CTkButton(card, text="Check", width=80, command=self._check_shortcuts).grid(
            row=0, column=3, padx=(0, 16), pady=(12, 4)
        )
        self.folder_status = ctk.CTkLabel(card, text="", text_color=MUTED, anchor="w")
        self.folder_status.grid(row=1, column=0, columnspan=4, sticky="w", padx=16, pady=(0, 10))

        # Selection card
        card = self._card(3)
        card.grid_columnconfigure(0, weight=1)
        self.tabs = ctk.CTkTabview(card, height=250)
        self.tabs.grid(row=0, column=0, sticky="ew", padx=12, pady=(6, 2))
        for group, title in (
            (GROUP_MAIN, f"Main  (1 - {self.counts[GROUP_MAIN]})"),
            (GROUP_MINUS, f"Minus  (-1 to -{self.counts[GROUP_MINUS]})"),
        ):
            tab = self.tabs.add(title)
            self.tab_groups[title] = group
            self._build_group_tab(tab, group)
        self.summary_label = ctk.CTkLabel(card, text="", anchor="w")
        self.summary_label.grid(row=1, column=0, sticky="w", padx=16, pady=(0, 10))

        # Action bar
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=4, column=0, sticky="ew", padx=20, pady=(6, 2))
        bar.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(bar, text="Delay between windows (ms)").grid(row=0, column=0, padx=(4, 8))
        ctk.CTkEntry(bar, textvariable=self.delay_var, width=80).grid(row=0, column=1)
        self.stop_btn = ctk.CTkButton(
            bar,
            text="Stop",
            width=90,
            height=42,
            fg_color="#B91C1C",
            hover_color="#991B1B",
            state="disabled",
            command=self._stop,
        )
        self.stop_btn.grid(row=0, column=3, padx=8)
        self.open_btn = ctk.CTkButton(
            bar,
            text="Open Chrome",
            width=170,
            height=42,
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._start,
        )
        self.open_btn.grid(row=0, column=4)

        # Progress + log
        self.progress = ctk.CTkProgressBar(self)
        self.progress.grid(row=5, column=0, sticky="ew", padx=24, pady=(8, 6))
        self.progress.set(0)
        self.log = ctk.CTkTextbox(self, height=110, font=ctk.CTkFont(family="Consolas", size=12))
        self.log.grid(row=6, column=0, sticky="nsew", padx=20, pady=(0, 16))
        self.log.configure(state="disabled")

    def _build_group_tab(self, tab, group: str) -> None:
        count = self.counts[group]

        bar = ctk.CTkFrame(tab, fg_color="transparent")
        bar.pack(fill="x", pady=(2, 8))
        ctk.CTkLabel(bar, text="Quick select").pack(side="left")
        entry = ctk.CTkEntry(bar, width=230, placeholder_text="1-8   or   1,3,5-9")
        entry.pack(side="left", padx=(8, 8))
        entry.bind("<Return>", lambda _e, g=group: self._apply_quick(g))
        self.quick_entries[group] = entry
        ctk.CTkButton(bar, text="Apply", width=70, command=lambda g=group: self._apply_quick(g)).pack(
            side="left", padx=(0, 6)
        )
        ctk.CTkButton(
            bar,
            text="Select all",
            width=90,
            fg_color=CHIP_OFF,
            hover_color=CHIP_OFF_HOVER,
            text_color=TEXT_OFF,
            command=lambda g=group: self._select_all(g),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            bar,
            text="Clear",
            width=70,
            fg_color=CHIP_OFF,
            hover_color=CHIP_OFF_HOVER,
            text_color=TEXT_OFF,
            command=lambda g=group: self._clear(g),
        ).pack(side="left")

        grid = ctk.CTkFrame(tab, fg_color="transparent")
        grid.pack(fill="both", expand=True)
        columns = 10
        for number in range(1, count + 1):
            label = f"-{number}" if group == GROUP_MINUS else str(number)
            chip = ctk.CTkButton(
                grid,
                text=label,
                width=58,
                height=32,
                corner_radius=8,
                fg_color=CHIP_OFF,
                hover_color=CHIP_OFF_HOVER,
                text_color=TEXT_OFF,
                command=lambda g=group, n=number: self._toggle(g, n),
            )
            chip.grid(row=(number - 1) // columns, column=(number - 1) % columns, padx=3, pady=3)
            self.chips[group][number] = chip

    # ----------------------------------------------------------- selection
    def _toggle(self, group: str, number: int) -> None:
        chosen = self.selected[group]
        chosen.symmetric_difference_update({number})
        self._refresh_group(group)

    def _apply_quick(self, group: str) -> None:
        try:
            numbers = core.parse_selection(self.quick_entries[group].get(), self.counts[group])
        except ValueError as exc:
            messagebox.showerror("Quick select", str(exc))
            return
        self.selected[group] = set(numbers)
        self._refresh_group(group)

    def _select_all(self, group: str) -> None:
        self.selected[group] = set(range(1, self.counts[group] + 1))
        self._refresh_group(group)

    def _clear(self, group: str) -> None:
        self.selected[group] = set()
        self._refresh_group(group)

    def _refresh_group(self, group: str) -> None:
        for number, chip in self.chips[group].items():
            on = number in self.selected[group]
            is_missing = Target(group, number) in self.missing
            chip.configure(
                fg_color=CHIP_ON if on else CHIP_OFF,
                hover_color=CHIP_ON_HOVER if on else CHIP_OFF_HOVER,
                text_color=TEXT_ON if on else (TEXT_MISSING if is_missing else TEXT_OFF),
            )
        self._update_summary()

    def _update_summary(self) -> None:
        main = len(self.selected[GROUP_MAIN])
        minus = len(self.selected[GROUP_MINUS])
        self.summary_label.configure(
            text=f"Selected: {main + minus} Chrome  (Main {main}, Minus {minus})"
        )

    def _collect_targets(self):
        targets = []
        for group in core.GROUPS:
            targets.extend(Target(group, n) for n in sorted(self.selected[group]))
        return targets

    # ------------------------------------------------------------ settings
    def _on_use_url(self) -> None:
        self.url_entry.configure(state="normal" if self.use_url_var.get() else "disabled")

    def _read_delay(self) -> int:
        try:
            return max(0, min(10000, int(self.delay_var.get().strip())))
        except ValueError:
            return 600

    def _save_settings(self) -> None:
        self.cfg.update(
            folder=self.folder_var.get().strip(),
            url=self.url_var.get().strip(),
            use_url=bool(self.use_url_var.get()),
            new_window=bool(self.new_window_var.get()),
            delay_ms=self._read_delay(),
        )
        core.save_config(self.cfg)

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(
            title="Select the folder that holds your Chrome shortcuts",
            initialdir=self.folder_var.get() or None,
        )
        if chosen:
            self.folder_var.set(chosen.replace("/", "\\") if sys.platform.startswith("win") else chosen)
            self._check_shortcuts()

    def _check_shortcuts(self) -> None:
        folder = self.folder_var.get().strip()
        targets = core.all_targets(self.counts[GROUP_MAIN], self.counts[GROUP_MINUS])
        if not folder or not Path(folder).is_dir():
            self.missing = set()
            self.folder_status.configure(
                text="Folder not found. Press Browse and pick the folder that holds your shortcuts.",
                text_color=TEXT_MISSING,
            )
        else:
            found, missing = core.check_shortcuts(folder, targets)
            self.missing = set(missing)
            if missing:
                shown = ", ".join(t.label for t in missing[:20])
                more = f" and {len(missing) - 20} more" if len(missing) > 20 else ""
                self.folder_status.configure(
                    text=f"Found {len(found)} of {len(targets)} shortcuts. Missing (red): {shown}{more}",
                    text_color=WARNING,
                )
            else:
                self.folder_status.configure(
                    text=f"All {len(targets)} shortcuts found.", text_color=MUTED
                )
        for group in core.GROUPS:
            self._refresh_group(group)

    # ------------------------------------------------------------- launching
    def _start(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            return

        targets = self._collect_targets()
        if not targets:
            messagebox.showinfo(APP_TITLE, "Select at least one Chrome first (click numbers or use Quick select).")
            return

        folder = self.folder_var.get().strip()
        if not folder or not Path(folder).is_dir():
            messagebox.showerror(APP_TITLE, "The shortcut folder was not found. Press Browse to choose it.")
            return

        url = None
        if self.use_url_var.get():
            try:
                url = core.normalize_url(self.url_var.get())
            except ValueError as exc:
                messagebox.showerror("Link problem", str(exc))
                return
            if url is None:
                messagebox.showerror(
                    "Link missing", "Type a link, or turn off 'Open with this link' to open Chrome without one."
                )
                return

        if len(targets) > CONFIRM_ABOVE and not messagebox.askyesno(
            APP_TITLE, f"You are about to open {len(targets)} Chrome windows. Continue?"
        ):
            return

        self._save_settings()
        self.stop_flag.clear()
        self.progress.set(0)
        self._set_running(True)
        self._log(
            f"Opening {len(targets)} Chrome" + (f" with {url}" if url else " (no link)")
            + (" in new windows" if self.new_window_var.get() else "")
        )

        self.worker = threading.Thread(
            target=self._worker_main,
            args=(targets, folder, url, bool(self.new_window_var.get()), self._read_delay()),
            daemon=True,
        )
        self.worker.start()

    def _worker_main(self, targets, folder, url, new_window, delay_ms) -> None:
        def on_progress(done, total, result):
            self.events.put(("progress", done, total, result))

        try:
            results = core.launch_targets(
                targets,
                folder,
                url=url,
                new_window=new_window,
                delay_ms=delay_ms,
                on_progress=on_progress,
                should_stop=self.stop_flag.is_set,
            )
            self.events.put(("done", results))
        except Exception as exc:  # never leave the window stuck in "running"
            self.events.put(("error", str(exc) or exc.__class__.__name__))

    def _stop(self) -> None:
        self.stop_flag.set()
        self.stop_btn.configure(state="disabled")
        self._log("Stopping after the current window...")

    def _set_running(self, running: bool) -> None:
        self.open_btn.configure(state="disabled" if running else "normal")
        self.stop_btn.configure(state="normal" if running else "disabled")

    def _drain_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "progress":
                    _, done, total, result = event
                    self.progress.set(done / total if total else 0)
                    status = "OK  " if result.ok else "FAIL"
                    self._log(f"{status} {result.target.label}.lnk - {result.message}")
                elif kind == "done":
                    results = event[1]
                    opened = sum(1 for r in results if r.ok)
                    failed = len(results) - opened
                    suffix = " (stopped)" if self.stop_flag.is_set() else ""
                    self._log(f"Finished{suffix}: {opened} opened, {failed} failed.")
                    self._set_running(False)
                elif kind == "error":
                    self._log(f"Error: {event[1]}")
                    self._set_running(False)
        except queue.Empty:
            pass
        self.after(100, self._drain_events)

    def _log(self, message: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", f"[{datetime.now():%H:%M:%S}] {message}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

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
