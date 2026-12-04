import logging
import os
import queue
import subprocess
import threading
import tkinter as tk
from dataclasses import dataclass
from tkinter import filedialog
from typing import Any, Callable

import customtkinter as ctk
from PIL import Image
import pyperclip

from config import (
    APP_VERSION,
    FILENAME_TEMPLATES,
    ICON_PATH,
    SUPPORTED_PLATFORMS,
    append_history,
    clear_history,
    detect_platform_info,
    is_playlist_url,
    is_valid_url,
    load_history,
    save_config,
)
from downloader import (
    AUDIO_FORMATS,
    COOKIE_OPTIONS,
    FORMAT_OPTIONS,
    QUALITY_OPTIONS,
    VideoInfo,
    download_video,
    fetch_thumbnail_image,
    fetch_video_info,
    find_ffmpeg_location,
    get_yt_dlp_version,
    update_yt_dlp,
)
from updater import apply_update

# Modern Midnight Obsidian + Electric Indigo/Blue Palette
BG_DARK = "#0B0F1A"
SURFACE_BG = "#121827"
INPUT_BG = "#0D1321"
HOVER_BG = "#1E293B"
BORDER_COLOR = "#1F2A40"
BORDER_ACCENT = "#2E3D59"
TEXT_PRIMARY = "#F1F5F9"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"

ACCENT_BLUE = "#3B82F6"
ACCENT_HOVER = "#2563EB"
ACCENT_SOFT = "#172554"
SUCCESS_GREEN = "#10B981"
SUCCESS_HOVER = "#059669"
DANGER_RED = "#E11D48"
DANGER_HOVER = "#BE123C"
WARN_AMBER = "#F59E0B"


def _apply_window_icon(win: tk.Misc) -> None:
    """Apply app_icon.ico immediately and again after CustomTkinter's 200ms default icon timer."""
    if not ICON_PATH.exists():
        return
    icon_str = str(ICON_PATH)

    def _set() -> None:
        try:
            if win.winfo_exists():
                win.wm_iconbitmap(icon_str)  # type: ignore[attr-defined]
        except Exception:
            pass

    _set()
    win.after(230, _set)
    win.after(500, _set)


@dataclass
class QueueItem:
    url: str
    platform: str
    quality: str
    container: str
    cookie_browser: str
    playlist_mode: bool
    download_subtitles: bool
    trim_start: str
    trim_end: str
    status: str = "Bekliyor"


class BatchUrlDialog(ctk.CTkToplevel):
    def __init__(self, master: ctk.CTkBaseClass, on_submit: Callable[[list[str]], None]) -> None:
        super().__init__(master)
        self.withdraw()
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass

        self.on_submit = on_submit
        self.title("Toplu Link Ekle")
        self.geometry("500x320")
        self.resizable(False, False)
        self.configure(fg_color=BG_DARK)
        self.transient(master)
        _apply_window_icon(self)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            self,
            text="Her satıra bir video linki yapıştırın",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=18, pady=(16, 8), sticky="w")

        self.textbox = ctk.CTkTextbox(
            self,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
        )
        self.textbox.grid(row=1, column=0, padx=18, pady=4, sticky="nsew")

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.grid(row=2, column=0, padx=18, pady=(10, 16), sticky="ew")
        btn_row.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            btn_row,
            text="İptal",
            width=92,
            height=34,
            corner_radius=8,
            fg_color=SURFACE_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            text_color=TEXT_SECONDARY,
            command=self.destroy,
        ).grid(row=0, column=0, sticky="e", padx=(0, 8))

        ctk.CTkButton(
            btn_row,
            text="Kuyruğa Ekle",
            width=128,
            height=34,
            corner_radius=8,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._submit,
        ).grid(row=0, column=1, sticky="e")

        self.bind("<Escape>", lambda _e: self.destroy())

        mx = master.winfo_rootx()
        my = master.winfo_rooty()
        mw = master.winfo_width()
        mh = master.winfo_height()
        x = mx + max(0, (mw - 500) // 2)
        y = my + max(0, (mh - 320) // 2)
        self.geometry(f"500x320+{x}+{y}")

        self.deiconify()
        self.update_idletasks()
        self.update()
        try:
            self.attributes("-alpha", 1.0)
        except Exception:
            pass
        self.grab_set()
        self.textbox.focus_set()

    def _submit(self) -> None:
        raw = self.textbox.get("1.0", "end").splitlines()
        urls = [line.strip() for line in raw if is_valid_url(line)]
        if urls:
            self.on_submit(urls)
        self.destroy()


class DownloaderWindow(ctk.CTkToplevel):
    def __init__(
        self,
        master: ctk.CTk,
        config: dict[str, Any],
        initial_url: str = "",
        on_notify: Callable[[str, str], None] | None = None,
        on_config_changed: Callable[[], None] | None = None,
        on_close_callback: Callable[[], None] | None = None,
        on_request_restart: Callable[[], None] | None = None,
        show_on_init: bool = True,
        icon_image: Image.Image | None = None,
    ) -> None:
        super().__init__(master)
        self.withdraw()
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass
        self.configure(fg_color=BG_DARK)

        self.config_data = config
        self.on_notify = on_notify
        self.on_config_changed = on_config_changed
        self.on_close_callback = on_close_callback
        self.on_request_restart = on_request_restart
        self._app_icon_pil = icon_image

        self._callback_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._is_downloading = False
        self._is_fetching_info = False
        self._has_video_info = False
        self._is_queue_running = False
        self._cancel_requested = False
        self._fetch_token = 0
        self._last_url_text = ""
        self._suppress_url_trace = False
        self._last_downloaded_path: str | None = None
        self._fetch_after_id: str | None = None
        self._fade_after_id: str | None = None
        self._topmost_after_id: str | None = None
        self._drain_after_id: str | None = None
        self._history_loaded = False
        self._active_tab = "download"
        self._thumb_ctk_image: ctk.CTkImage | None = None
        self._logo_ctk_image: ctk.CTkImage | None = None
        self._queue_items: list[QueueItem] = []

        self.title(f"QuickGrab v{APP_VERSION} • Medya İndirici")
        self.geometry("760x640")
        self.minsize(720, 600)
        _apply_window_icon(self)

        self._build_ui()
        self._center_window(760, 640)
        self.protocol("WM_DELETE_WINDOW", self._handle_close)
        self.bind("<Escape>", self._on_escape_pressed)

        # Start thread-safe callback drainer
        self._drain_after_id = self.after(30, self._drain_callbacks)

        # Pre-paint every CustomTkinter canvas and apply dark titlebar while invisible
        self.deiconify()
        self.update_idletasks()
        self.update()

        # Check FFmpeg asynchronously so startup never blocks on filesystem scanning
        threading.Thread(target=self._check_ffmpeg_worker, daemon=True).start()

        if show_on_init:
            self.present(initial_url=initial_url)
        else:
            self.withdraw()

    # ------------------------------------------------------------------
    # Thread-safe UI Callback Dispatcher
    # ------------------------------------------------------------------
    def _post_ui(self, fn: Callable[[], None]) -> None:
        self._callback_queue.put(fn)

    def _drain_callbacks(self) -> None:
        if not self.winfo_exists():
            return
        processed = 0
        while processed < 25:
            try:
                fn = self._callback_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                logging.exception("UI callback failed")
            processed += 1
        if self.winfo_exists():
            self._drain_after_id = self.after(30, self._drain_callbacks)

    def destroy(self) -> None:
        if self._drain_after_id:
            try:
                self.after_cancel(self._drain_after_id)
            except Exception:
                pass
            self._drain_after_id = None
        self._cancel_fade()
        self._cancel_pending_debounce()
        super().destroy()

    # ------------------------------------------------------------------
    # Window Presentation & Smooth Transitions
    # ------------------------------------------------------------------
    def _center_window(self, width: int, height: int) -> None:
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - width) // 2
        y = max(20, (sh - height) // 2 - 20)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def present(self, initial_url: str = "") -> None:
        if not self.winfo_exists():
            return
        self._cancel_fade()
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass
        self.deiconify()
        self.lift()
        _apply_window_icon(self)
        self.update_idletasks()

        if self._topmost_after_id:
            try:
                self.after_cancel(self._topmost_after_id)
            except Exception:
                pass
        try:
            self.attributes("-topmost", True)
            self._topmost_after_id = self.after(
                250,
                lambda: self.attributes("-topmost", False) if self.winfo_exists() else None,
            )
        except Exception:
            pass

        self.focus_force()
        self._animate_alpha((0.22, 0.50, 0.78, 0.94, 1.0), step_ms=12)

        if initial_url and is_valid_url(initial_url):
            self.after(20, lambda u=initial_url: self.set_url(u) if self.winfo_exists() else None)
        else:
            self.after(20, lambda: self.refresh_from_clipboard_if_idle() if self.winfo_exists() else None)

    def _cancel_fade(self) -> None:
        if self._fade_after_id:
            try:
                self.after_cancel(self._fade_after_id)
            except Exception:
                pass
            self._fade_after_id = None

    def _animate_alpha(
        self,
        steps: tuple[float, ...],
        step_ms: int = 12,
        on_done: Callable[[], None] | None = None,
    ) -> None:
        if not self.winfo_exists():
            return
        if not steps:
            self._fade_after_id = None
            if on_done:
                on_done()
            return
        try:
            self.attributes("-alpha", steps[0])
        except Exception:
            self._fade_after_id = None
            if on_done:
                on_done()
            return
        self._fade_after_id = self.after(
            step_ms,
            lambda: self._animate_alpha(steps[1:], step_ms=step_ms, on_done=on_done),
        )

    def _hide_smooth(self) -> None:
        if not self.winfo_exists():
            return
        self._cancel_fade()
        self._animate_alpha((0.65, 0.25, 0.0), step_ms=10, on_done=self.withdraw)

    def _on_escape_pressed(self, _event: tk.Event) -> None:
        if not self._is_downloading and not self._is_queue_running:
            self._hide_smooth()

    def _check_ffmpeg_worker(self) -> None:
        found = bool(find_ffmpeg_location())
        self._post_ui(lambda: self._apply_ffmpeg_status(found))

    def _apply_ffmpeg_status(self, found: bool) -> None:
        if not self.winfo_exists():
            return
        if found:
            self.ffmpeg_badge.configure(text="● FFmpeg Hazır", fg_color="#064E3B", text_color="#34D399")
        else:
            self.ffmpeg_badge.configure(text="● FFmpeg Eksik", fg_color="#7F1D1D", text_color="#FCA5A5")

    # ------------------------------------------------------------------
    # Main UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # ---- Top Header ----
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=22, pady=(18, 10), sticky="ew")
        header.grid_columnconfigure(1, weight=1)

        # Logo badge
        logo_pil = self._app_icon_pil
        if logo_pil is None and ICON_PATH.exists():
            try:
                with Image.open(ICON_PATH) as opened:
                    logo_pil = opened.convert("RGBA")
            except Exception:
                logo_pil = None

        if logo_pil is not None:
            self._logo_ctk_image = ctk.CTkImage(light_image=logo_pil, dark_image=logo_pil, size=(38, 38))
            ctk.CTkLabel(header, text="", image=self._logo_ctk_image).grid(
                row=0, column=0, padx=(0, 12), sticky="w"
            )

        title_stack = ctk.CTkFrame(header, fg_color="transparent")
        title_stack.grid(row=0, column=1, sticky="w")

        title_row = ctk.CTkFrame(title_stack, fg_color="transparent")
        title_row.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            title_row,
            text="QuickGrab",
            font=ctk.CTkFont(family="Segoe UI", size=20, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            title_row,
            text=f"v{APP_VERSION}",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=ACCENT_SOFT,
            text_color="#93C5FD",
            corner_radius=7,
            padx=8,
            pady=2,
        ).grid(row=0, column=1, padx=(8, 0), sticky="w")

        ctk.CTkLabel(
            title_stack,
            text="1000+ site için hızlı masaüstü video & ses indirici",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
        ).grid(row=1, column=0, sticky="w")

        self.platform_badge = ctk.CTkLabel(
            header,
            text="●  Link Bekleniyor",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=SURFACE_BG,
            text_color=TEXT_SECONDARY,
            corner_radius=16,
            padx=14,
            pady=6,
        )
        self.platform_badge.grid(row=0, column=2, sticky="e")

        # ---- Custom Sleek Segmented Pill Navigation ----
        nav_wrap = ctk.CTkFrame(
            self,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=12,
        )
        nav_wrap.grid(row=1, column=0, padx=22, pady=(0, 12), sticky="ew")
        nav_wrap.grid_columnconfigure((0, 1, 2), weight=1)

        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        nav_specs = [
            ("download", "⬇  İndir"),
            ("queue", "☰  Kuyruk & Geçmiş"),
            ("settings", "⚙  Ayarlar & Motor"),
        ]
        for col, (key, label) in enumerate(nav_specs):
            btn = ctk.CTkButton(
                nav_wrap,
                text=label,
                height=34,
                corner_radius=9,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                command=lambda k=key: self._switch_tab(k),
            )
            btn.grid(row=0, column=col, padx=4, pady=4, sticky="ew")
            self._nav_buttons[key] = btn

        # ---- Content Stack ----
        self.content_stack = ctk.CTkFrame(self, fg_color="transparent")
        self.content_stack.grid(row=2, column=0, padx=22, pady=(0, 18), sticky="nsew")
        self.content_stack.grid_columnconfigure(0, weight=1)
        self.content_stack.grid_rowconfigure(0, weight=1)

        self.tab_download = ctk.CTkFrame(self.content_stack, fg_color="transparent")
        self.tab_queue = ctk.CTkFrame(self.content_stack, fg_color="transparent")
        self.tab_settings = ctk.CTkFrame(self.content_stack, fg_color="transparent")

        for frame in (self.tab_download, self.tab_queue, self.tab_settings):
            frame.grid(row=0, column=0, sticky="nsew")

        self._build_download_tab()
        self._build_queue_tab()
        self._build_settings_tab()
        self._switch_tab("download")

    def _switch_tab(self, key: str) -> None:
        self._active_tab = key
        for tab_key, btn in self._nav_buttons.items():
            if tab_key == key:
                btn.configure(fg_color=ACCENT_BLUE, hover_color=ACCENT_HOVER, text_color="#FFFFFF")
            else:
                btn.configure(fg_color="transparent", hover_color=HOVER_BG, text_color=TEXT_SECONDARY)

        mapping = {
            "download": self.tab_download,
            "queue": self.tab_queue,
            "settings": self.tab_settings,
        }
        mapping[key].tkraise()

        if key == "queue" and not self._history_loaded:
            self._history_loaded = True
            self._refresh_history_list()

    # ------------------------------------------------------------------
    # Tab 1: Download
    # ------------------------------------------------------------------
    def _build_download_tab(self) -> None:
        tab = self.tab_download
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(3, weight=1)

        # ---- URL Input Bar Card ----
        url_card = ctk.CTkFrame(
            tab,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            corner_radius=12,
        )
        url_card.grid(row=0, column=0, pady=(0, 12), sticky="ew")
        url_card.grid_columnconfigure(0, weight=1)

        self.url_var = tk.StringVar()
        self.url_var.trace_add("write", self._on_url_var_write)

        self.url_entry = ctk.CTkEntry(
            url_card,
            textvariable=self.url_var,
            placeholder_text="YouTube, Instagram, TikTok, X veya herhangi bir video linkini yapıştırın...",
            height=42,
            fg_color=INPUT_BG,
            border_color=BORDER_COLOR,
            border_width=1,
            corner_radius=9,
            font=ctk.CTkFont(family="Segoe UI", size=13),
            text_color=TEXT_PRIMARY,
        )
        self.url_entry.grid(row=0, column=0, padx=(8, 6), pady=8, sticky="ew")
        self.url_entry.bind("<Return>", lambda _e: self._start_download())

        ctk.CTkButton(
            url_card,
            text="Yapıştır",
            width=82,
            height=40,
            corner_radius=9,
            fg_color=HOVER_BG,
            hover_color=BORDER_ACCENT,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._paste_from_clipboard,
        ).grid(row=0, column=1, padx=(0, 6), pady=8)

        ctk.CTkButton(
            url_card,
            text="↻",
            width=40,
            height=40,
            corner_radius=9,
            fg_color=INPUT_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(size=16),
            command=self._retry_info_fetch,
        ).grid(row=0, column=2, padx=(0, 6), pady=8)

        ctk.CTkButton(
            url_card,
            text="✕",
            width=40,
            height=40,
            corner_radius=9,
            fg_color=INPUT_BG,
            hover_color="#7F1D1D",
            border_width=1,
            border_color=BORDER_COLOR,
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(size=13),
            command=self._clear_url,
        ).grid(row=0, column=3, padx=(0, 8), pady=8)

        # ---- Media Preview Card ----
        info_card = ctk.CTkFrame(
            tab,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=14,
        )
        info_card.grid(row=1, column=0, pady=(0, 12), sticky="ew")
        info_card.grid_columnconfigure(1, weight=1)

        thumb_wrap = ctk.CTkFrame(
            info_card,
            fg_color=INPUT_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=10,
            width=176,
            height=99,
        )
        thumb_wrap.grid(row=0, column=0, rowspan=2, padx=14, pady=14, sticky="w")
        thumb_wrap.grid_propagate(False)
        thumb_wrap.grid_columnconfigure(0, weight=1)
        thumb_wrap.grid_rowconfigure(0, weight=1)

        self.thumb_lbl = ctk.CTkLabel(
            thumb_wrap,
            text="▶  Önizleme",
            fg_color="transparent",
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.thumb_lbl.grid(row=0, column=0, sticky="nsew")

        self.video_title_lbl = ctk.CTkLabel(
            info_card,
            text="Video linki yapıştırdığınızda başlık, küçük resim ve kaliteler burada görünür.",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=475,
        )
        self.video_title_lbl.grid(row=0, column=1, padx=(0, 16), pady=(16, 4), sticky="sew")

        self.video_meta_lbl = ctk.CTkLabel(
            info_card,
            text="YouTube • Instagram • TikTok • X • Reddit • Kick • Twitch • Vimeo",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=475,
        )
        self.video_meta_lbl.grid(row=1, column=1, padx=(0, 16), pady=(2, 16), sticky="new")

        # ---- Format / Quality / Cookie & Extras Card ----
        opts_card = ctk.CTkFrame(
            tab,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=14,
        )
        opts_card.grid(row=2, column=0, pady=(0, 12), sticky="ew")
        opts_card.grid_columnconfigure((0, 1, 2), weight=1)

        label_font = ctk.CTkFont(family="Segoe UI", size=11, weight="bold")

        # Format
        ctk.CTkLabel(opts_card, text="FORMAT", font=label_font, text_color=TEXT_MUTED).grid(
            row=0, column=0, padx=14, pady=(12, 4), sticky="w"
        )
        self._format_label_to_key = {label: key for key, label in FORMAT_OPTIONS}
        self._format_key_to_label = {key: label for key, label in FORMAT_OPTIONS}
        self.format_menu = ctk.CTkOptionMenu(
            opts_card,
            values=[label for _, label in FORMAT_OPTIONS],
            height=36,
            corner_radius=8,
            fg_color=INPUT_BG,
            button_color=HOVER_BG,
            button_hover_color=BORDER_ACCENT,
            dropdown_fg_color=SURFACE_BG,
            dropdown_hover_color=HOVER_BG,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._on_format_selected,
        )
        self.format_menu.set(
            self._format_key_to_label.get(self.config_data.get("default_format", "mp4"), FORMAT_OPTIONS[0][1])
        )
        self.format_menu.grid(row=1, column=0, padx=14, pady=(0, 12), sticky="ew")

        # Quality
        ctk.CTkLabel(opts_card, text="KALİTE", font=label_font, text_color=TEXT_MUTED).grid(
            row=0, column=1, padx=8, pady=(12, 4), sticky="w"
        )
        self._quality_label_to_key = {label: key for key, label in QUALITY_OPTIONS}
        self._quality_key_to_label = {key: label for key, label in QUALITY_OPTIONS}
        self.quality_menu = ctk.CTkOptionMenu(
            opts_card,
            values=[label for _, label in QUALITY_OPTIONS],
            height=36,
            corner_radius=8,
            fg_color=INPUT_BG,
            button_color=HOVER_BG,
            button_hover_color=BORDER_ACCENT,
            dropdown_fg_color=SURFACE_BG,
            dropdown_hover_color=HOVER_BG,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._on_quality_selected,
        )
        self.quality_menu.set(
            self._quality_key_to_label.get(self.config_data.get("default_quality", "best"), QUALITY_OPTIONS[0][1])
        )
        self.quality_menu.grid(row=1, column=1, padx=8, pady=(0, 12), sticky="ew")

        # Cookie browser
        ctk.CTkLabel(opts_card, text="TARAYICI ÇEREZİ", font=label_font, text_color=TEXT_MUTED).grid(
            row=0, column=2, padx=14, pady=(12, 4), sticky="w"
        )
        self._cookie_label_to_key = {label: key for key, label in COOKIE_OPTIONS}
        self._cookie_key_to_label = {key: label for key, label in COOKIE_OPTIONS}
        self.cookie_menu = ctk.CTkOptionMenu(
            opts_card,
            values=[label for _, label in COOKIE_OPTIONS],
            height=36,
            corner_radius=8,
            fg_color=INPUT_BG,
            button_color=HOVER_BG,
            button_hover_color=BORDER_ACCENT,
            dropdown_fg_color=SURFACE_BG,
            dropdown_hover_color=HOVER_BG,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._on_cookie_selected,
        )
        self.cookie_menu.set(
            self._cookie_key_to_label.get(self.config_data.get("cookie_browser", "none"), COOKIE_OPTIONS[0][1])
        )
        self.cookie_menu.grid(row=1, column=2, padx=14, pady=(0, 12), sticky="ew")

        # Hairline divider
        ctk.CTkFrame(opts_card, height=1, fg_color=BORDER_COLOR).grid(
            row=2, column=0, columnspan=3, padx=14, sticky="ew"
        )

        # Extra options row: Subtitles + Playlist + Trim
        extras = ctk.CTkFrame(opts_card, fg_color="transparent")
        extras.grid(row=3, column=0, columnspan=3, padx=14, pady=12, sticky="ew")
        extras.grid_columnconfigure(2, weight=1)

        self.subs_var = tk.BooleanVar(value=bool(self.config_data.get("download_subtitles", False)))
        self.subs_chk = ctk.CTkCheckBox(
            extras,
            text="Altyazı (TR/EN)",
            variable=self.subs_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
            border_color=BORDER_ACCENT,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=self._save_inline_toggles,
        )
        self.subs_chk.grid(row=0, column=0, padx=(0, 18), sticky="w")

        self.playlist_var = tk.BooleanVar(value=bool(self.config_data.get("playlist_mode", False)))
        self.playlist_chk = ctk.CTkCheckBox(
            extras,
            text="Playlist Modu",
            variable=self.playlist_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
            border_color=BORDER_ACCENT,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=self._save_inline_toggles,
        )
        self.playlist_chk.grid(row=0, column=1, padx=(0, 18), sticky="w")

        trim_box = ctk.CTkFrame(extras, fg_color="transparent")
        trim_box.grid(row=0, column=2, sticky="e")

        ctk.CTkLabel(
            trim_box,
            text="Kesit:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_SECONDARY,
        ).grid(row=0, column=0, padx=(0, 8))

        self.trim_start_entry = ctk.CTkEntry(
            trim_box,
            placeholder_text="00:00",
            width=70,
            height=30,
            corner_radius=7,
            fg_color=INPUT_BG,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        self.trim_start_entry.grid(row=0, column=1)

        ctk.CTkLabel(trim_box, text="–", text_color=TEXT_MUTED).grid(row=0, column=2, padx=5)

        self.trim_end_entry = ctk.CTkEntry(
            trim_box,
            placeholder_text="Bitiş",
            width=70,
            height=30,
            corner_radius=7,
            fg_color=INPUT_BG,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        self.trim_end_entry.grid(row=0, column=3)

        self._sync_quality_state()

        # ---- Progress & Footer Section ----
        footer = ctk.CTkFrame(tab, fg_color="transparent")
        footer.grid(row=3, column=0, sticky="sew")
        footer.grid_columnconfigure(0, weight=1)

        self.progress_bar = ctk.CTkProgressBar(
            footer,
            height=8,
            corner_radius=4,
            fg_color=SURFACE_BG,
            progress_color=ACCENT_BLUE,
        )
        self.progress_bar.set(0)
        self.progress_bar.grid(row=0, column=0, sticky="ew", pady=(4, 8))

        self.status_lbl = ctk.CTkLabel(
            footer,
            text="Hazır  •  Kısayollar: Ctrl+Alt+D  |  Alt+Shift+D  |  Esc gizle",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.status_lbl.grid(row=1, column=0, sticky="w", pady=(0, 12))

        actions = ctk.CTkFrame(footer, fg_color="transparent")
        actions.grid(row=2, column=0, sticky="ew")
        actions.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(
            actions,
            text="Klasörü Aç",
            width=108,
            height=40,
            corner_radius=10,
            fg_color=SURFACE_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._open_download_folder,
        ).grid(row=0, column=0, padx=(0, 8), sticky="w")

        self.reveal_btn = ctk.CTkButton(
            actions,
            text="✓  Dosyayı Göster",
            width=136,
            height=40,
            corner_radius=10,
            fg_color=SUCCESS_GREEN,
            hover_color=SUCCESS_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._reveal_last_file,
        )
        self.reveal_btn.grid(row=0, column=1, sticky="w")
        self.reveal_btn.grid_remove()

        ctk.CTkButton(
            actions,
            text="+  Kuyruğa Ekle",
            width=132,
            height=40,
            corner_radius=10,
            fg_color=SURFACE_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._add_current_to_queue,
        ).grid(row=0, column=2, padx=(0, 10), sticky="e")

        self.download_btn = ctk.CTkButton(
            actions,
            text="⬇  İndir",
            width=164,
            height=40,
            corner_radius=10,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            state="disabled",
            command=self._on_download_btn_click,
        )
        self.download_btn.grid(row=0, column=3, sticky="e")

    # ------------------------------------------------------------------
    # Tab 2: Queue & History
    # ------------------------------------------------------------------
    def _build_queue_tab(self) -> None:
        tab = self.tab_queue
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(1, weight=1)
        tab.grid_rowconfigure(3, weight=1)

        # Queue header
        q_head = ctk.CTkFrame(tab, fg_color="transparent")
        q_head.grid(row=0, column=0, pady=(0, 6), sticky="ew")
        q_head.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            q_head,
            text="İndirme Kuyruğu",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            q_head,
            text="+ Toplu Link",
            width=106,
            height=30,
            corner_radius=8,
            fg_color=SURFACE_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._open_batch_dialog,
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            q_head,
            text="Temizle",
            width=76,
            height=30,
            corner_radius=8,
            fg_color=SURFACE_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._clear_completed_queue,
        ).grid(row=0, column=2, padx=(0, 6))

        self.run_queue_btn = ctk.CTkButton(
            q_head,
            text="▶  Başlat",
            width=108,
            height=30,
            corner_radius=8,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._start_queue,
        )
        self.run_queue_btn.grid(row=0, column=3)

        self.queue_scroll = ctk.CTkScrollableFrame(
            tab,
            height=150,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=12,
        )
        self.queue_scroll.grid(row=1, column=0, pady=(0, 12), sticky="nsew")
        self.queue_scroll.grid_columnconfigure(0, weight=1)
        self._refresh_queue_list()

        # History header
        h_head = ctk.CTkFrame(tab, fg_color="transparent")
        h_head.grid(row=2, column=0, pady=(2, 6), sticky="ew")
        h_head.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            h_head,
            text="Son İndirilenler",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            h_head,
            text="Geçmişi Temizle",
            width=122,
            height=30,
            corner_radius=8,
            fg_color=SURFACE_BG,
            hover_color="#7F1D1D",
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._clear_all_history,
        ).grid(row=0, column=1)

        self.history_scroll = ctk.CTkScrollableFrame(
            tab,
            height=180,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=12,
        )
        self.history_scroll.grid(row=3, column=0, sticky="nsew")
        self.history_scroll.grid_columnconfigure(0, weight=1)

    # ------------------------------------------------------------------
    # Tab 3: Settings & Engine
    # ------------------------------------------------------------------
    def _build_settings_tab(self) -> None:
        tab = self.tab_settings
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(2, weight=1)

        # Folder & naming card
        cfg_card = ctk.CTkFrame(
            tab,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=14,
        )
        cfg_card.grid(row=0, column=0, pady=(0, 12), sticky="ew")
        cfg_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            cfg_card,
            text="Kayıt Klasörü",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=16, pady=(14, 8), sticky="w")

        self.settings_folder_lbl = ctk.CTkLabel(
            cfg_card,
            text=self.config_data["download_dir"],
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.settings_folder_lbl.grid(row=0, column=1, padx=8, pady=(14, 8), sticky="ew")

        ctk.CTkButton(
            cfg_card,
            text="Değiştir",
            width=88,
            height=30,
            corner_radius=8,
            fg_color=INPUT_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._choose_folder,
        ).grid(row=0, column=2, padx=16, pady=(14, 8), sticky="e")

        ctk.CTkLabel(
            cfg_card,
            text="Dosya Adı Şablonu",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=1, column=0, padx=16, pady=8, sticky="w")

        self._tmpl_label_to_key = {label: key for key, (label, _) in FILENAME_TEMPLATES.items()}
        self._tmpl_key_to_label = {key: label for key, (label, _) in FILENAME_TEMPLATES.items()}
        self.template_menu = ctk.CTkOptionMenu(
            cfg_card,
            values=[label for label, _ in FILENAME_TEMPLATES.values()],
            height=32,
            corner_radius=8,
            fg_color=INPUT_BG,
            button_color=HOVER_BG,
            button_hover_color=BORDER_ACCENT,
            dropdown_fg_color=SURFACE_BG,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._on_template_selected,
        )
        self.template_menu.set(
            self._tmpl_key_to_label.get(self.config_data.get("filename_template", "title_id"), "Başlık [ID]")
        )
        self.template_menu.grid(row=1, column=1, columnspan=2, padx=16, pady=8, sticky="ew")

        ctk.CTkLabel(
            cfg_card,
            text="Altyazı Dilleri",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=2, column=0, padx=16, pady=8, sticky="w")

        self.subs_lang_entry = ctk.CTkEntry(
            cfg_card,
            height=32,
            corner_radius=8,
            fg_color=INPUT_BG,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        self.subs_lang_entry.insert(0, self.config_data.get("subtitle_langs", "tr,en"))
        self.subs_lang_entry.bind("<FocusOut>", lambda _e: self._save_sub_langs())
        self.subs_lang_entry.grid(row=2, column=1, columnspan=2, padx=16, pady=8, sticky="ew")

        ctk.CTkFrame(cfg_card, height=1, fg_color=BORDER_COLOR).grid(
            row=3, column=0, columnspan=3, padx=16, pady=(6, 0), sticky="ew"
        )

        self.auto_clip_var = tk.BooleanVar(value=bool(self.config_data.get("auto_clipboard", False)))
        ctk.CTkSwitch(
            cfg_card,
            text="Otomatik Pano İzleme (Desteklenen link kopyalanınca pencereyi otomatik aç)",
            variable=self.auto_clip_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_BLUE,
            command=self._on_auto_clip_toggled,
        ).grid(row=4, column=0, columnspan=3, padx=16, pady=(12, 14), sticky="w")

        # Engine & Version status card
        eng_card = ctk.CTkFrame(
            tab,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=14,
        )
        eng_card.grid(row=1, column=0, pady=(0, 12), sticky="ew")
        eng_card.grid_columnconfigure(2, weight=1)

        self.app_version_badge = ctk.CTkLabel(
            eng_card,
            text=f"QuickGrab v{APP_VERSION}",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color="#1E1B4B",
            text_color="#A5B4FC",
            corner_radius=8,
            padx=10,
            pady=5,
        )
        self.app_version_badge.grid(row=0, column=0, padx=(14, 6), pady=14, sticky="w")

        self.ytdlp_badge = ctk.CTkLabel(
            eng_card,
            text=f"yt-dlp v{get_yt_dlp_version()}",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=ACCENT_SOFT,
            text_color="#93C5FD",
            corner_radius=8,
            padx=10,
            pady=5,
        )
        self.ytdlp_badge.grid(row=0, column=1, padx=4, pady=14, sticky="w")

        self.ffmpeg_badge = ctk.CTkLabel(
            eng_card,
            text="● FFmpeg Kontrol...",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=HOVER_BG,
            text_color=TEXT_SECONDARY,
            corner_radius=8,
            padx=10,
            pady=5,
        )
        self.ffmpeg_badge.grid(row=0, column=2, padx=4, pady=14, sticky="w")

        self.update_engine_btn = ctk.CTkButton(
            eng_card,
            text="yt-dlp Güncelle",
            width=112,
            height=32,
            corner_radius=8,
            fg_color=HOVER_BG,
            hover_color=BORDER_ACCENT,
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._run_yt_dlp_update,
        )
        self.update_engine_btn.grid(row=0, column=3, padx=(6, 6), pady=14, sticky="e")

        self.update_app_btn = ctk.CTkButton(
            eng_card,
            text="Uygulamayı Güncelle",
            width=136,
            height=32,
            corner_radius=8,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._run_app_update,
        )
        self.update_app_btn.grid(row=0, column=4, padx=(0, 14), pady=14, sticky="e")

        # Supported platforms card
        plat_card = ctk.CTkFrame(
            tab,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=14,
        )
        plat_card.grid(row=2, column=0, sticky="nsew")
        plat_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            plat_card,
            text="Doğrudan Tanınan Platformlar (+ yt-dlp ile 1000+ site)",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=16, pady=(12, 6), sticky="w")

        names = "  •  ".join(name for name, _, _ in SUPPORTED_PLATFORMS)
        ctk.CTkLabel(
            plat_card,
            text=names,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=670,
        ).grid(row=1, column=0, padx=16, pady=(0, 14), sticky="nw")

    # ------------------------------------------------------------------
    # URL & Metadata Handling (Bug-Fixed & Thread-Safe)
    # ------------------------------------------------------------------
    def _cancel_pending_debounce(self) -> None:
        if self._fetch_after_id:
            try:
                self.after_cancel(self._fetch_after_id)
            except Exception:
                pass
            self._fetch_after_id = None

    def _set_fetching_indicator(self, active: bool) -> None:
        if not self.winfo_exists():
            return
        if active:
            self.progress_bar.configure(mode="indeterminate", progress_color=ACCENT_BLUE)
            self.progress_bar.start()
        else:
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate")
            if not self._is_downloading:
                self.progress_bar.set(0)

    def set_url(self, url: str) -> None:
        cleaned = url.strip()
        self._cancel_pending_debounce()
        self._suppress_url_trace = True
        try:
            self.url_var.set(cleaned)
        finally:
            self._suppress_url_trace = False
        self._last_url_text = cleaned
        self._update_platform_badge(cleaned)
        if is_playlist_url(cleaned):
            self.playlist_var.set(True)
        if is_valid_url(cleaned):
            self._schedule_info_fetch(cleaned)

    def _clear_url(self) -> None:
        self._cancel_pending_debounce()
        self._fetch_token += 1
        self._is_fetching_info = False
        self._has_video_info = False
        self._set_fetching_indicator(False)
        if not self._is_downloading:
            self.download_btn.configure(state="disabled", text="⬇  İndir")
        self._suppress_url_trace = True
        try:
            self.url_var.set("")
        finally:
            self._suppress_url_trace = False
        self._last_url_text = ""
        self._update_platform_badge("")
        self._clear_thumbnail()
        self.video_title_lbl.configure(
            text="Video linki yapıştırdığınızda başlık, küçük resim ve kaliteler burada görünür."
        )
        self.video_meta_lbl.configure(text="YouTube • Instagram • TikTok • X • Reddit • Kick • Twitch • Vimeo")
        self.status_lbl.configure(
            text="Hazır  •  Kısayollar: Ctrl+Alt+D  |  Alt+Shift+D  |  Esc gizle",
            text_color=TEXT_MUTED,
        )

    def _retry_info_fetch(self) -> None:
        url = self.url_var.get().strip()
        if is_valid_url(url) and not self._is_downloading:
            self._cancel_pending_debounce()
            self._schedule_info_fetch(url)

    def _paste_from_clipboard(self, silent: bool = False) -> None:
        try:
            clip = (pyperclip.paste() or "").strip()
        except Exception:
            clip = ""

        if is_valid_url(clip):
            self.set_url(clip)
        elif not silent:
            self.status_lbl.configure(text="Panoda geçerli bir video linki bulunamadı.", text_color=WARN_AMBER)

    def _on_url_var_write(self, *_args: Any) -> None:
        if self._suppress_url_trace:
            return
        url = self.url_var.get().strip()
        if url == self._last_url_text:
            return
        self._last_url_text = url
        self._cancel_pending_debounce()
        self._has_video_info = False
        if not self._is_downloading:
            self.download_btn.configure(state="disabled", text="⬇  İndir")
        self._update_platform_badge(url)

        if is_valid_url(url):
            if is_playlist_url(url):
                self.playlist_var.set(True)
            self._fetch_after_id = self.after(300, lambda u=url: self._schedule_info_fetch(u))
        else:
            self._fetch_token += 1
            self._is_fetching_info = False
            self._set_fetching_indicator(False)

    def _update_platform_badge(self, url: str) -> None:
        platform, color = detect_platform_info(url)
        if platform:
            self.platform_badge.configure(text=f"●  {platform}", fg_color=color, text_color="#FFFFFF")
        elif is_valid_url(url):
            self.platform_badge.configure(text="●  Web Video", fg_color=ACCENT_BLUE, text_color="#FFFFFF")
        else:
            self.platform_badge.configure(text="●  Link Bekleniyor", fg_color=SURFACE_BG, text_color=TEXT_SECONDARY)

    def _clear_thumbnail(self) -> None:
        self._thumb_ctk_image = None
        self.thumb_lbl.configure(image=None, text="▶  Önizleme")

    def _schedule_info_fetch(self, url: str) -> None:
        self._fetch_after_id = None
        if not is_valid_url(url):
            return
        self._fetch_token += 1
        token = self._fetch_token
        self._is_fetching_info = True
        self._has_video_info = False
        if not self._is_downloading:
            self.download_btn.configure(state="disabled", text="Bilgi Alınıyor...")
            self._set_fetching_indicator(True)
        self._clear_thumbnail()
        self.video_title_lbl.configure(text="Video bilgileri alınıyor...")
        self.video_meta_lbl.configure(text="Lütfen bekleyin, mevcut kaliteler ve başlık yükleniyor...")

        cookie_browser = self._get_selected_cookie()
        playlist_mode = bool(self.playlist_var.get())
        threading.Thread(
            target=self._fetch_info_worker,
            args=(token, url, cookie_browser, playlist_mode),
            daemon=True,
        ).start()

    def _fetch_info_worker(self, token: int, url: str, cookie_browser: str, playlist_mode: bool) -> None:
        try:
            info = fetch_video_info(url, cookie_browser=cookie_browser, playlist_mode=playlist_mode)
            self._post_ui(lambda: self._apply_video_info(token, info))
            if info.thumbnail_url:
                thumb_pil = fetch_thumbnail_image(info.thumbnail_url, size=(176, 99))
                if thumb_pil is not None:
                    self._post_ui(lambda: self._apply_thumbnail(token, thumb_pil))
        except Exception as exc:
            logging.warning("fetch_video_info failed for %s: %s", url, exc)
            err = str(exc)
            self._post_ui(lambda: self._apply_info_error(token, err))

    def _apply_thumbnail(self, token: int, thumb_pil: Any) -> None:
        if token != self._fetch_token or not self.winfo_exists():
            return
        self._thumb_ctk_image = ctk.CTkImage(light_image=thumb_pil, dark_image=thumb_pil, size=(176, 99))
        self.thumb_lbl.configure(image=self._thumb_ctk_image, text="")

    def _apply_video_info(self, token: int, info: VideoInfo) -> None:
        if token != self._fetch_token or not self.winfo_exists():
            return

        self._is_fetching_info = False
        self._has_video_info = True
        self._set_fetching_indicator(False)
        if not self._is_downloading:
            self.download_btn.configure(state="normal", text="⬇  İndir")

        if not info.thumbnail_url:
            self._clear_thumbnail()

        self.video_title_lbl.configure(text=info.title)
        meta_parts = []
        if info.uploader:
            meta_parts.append(info.uploader)
        if info.duration_text and info.duration_text != "--:--":
            meta_parts.append(f"Süre: {info.duration_text}")
        if info.is_playlist:
            meta_parts.append(f"Oynatma Listesi ({info.playlist_count} öğe)")
        elif info.available_heights:
            top_heights = [f"{h}p" for h in info.available_heights[:5]]
            meta_parts.append(f"Mevcut: {', '.join(top_heights)}")
        self.video_meta_lbl.configure(text=" • ".join(meta_parts) if meta_parts else "İndirmeye hazır")
        self.status_lbl.configure(text="İndirmeye hazır  •  Enter veya İndir ile başlayabilirsiniz.", text_color=SUCCESS_GREEN)

        values = []
        selected_key = self._get_selected_quality()
        selected_label = QUALITY_OPTIONS[0][1]
        self._quality_label_to_key = {}
        for key, base_label in QUALITY_OPTIONS:
            label = f"{base_label} ✓" if (key.isdigit() and int(key) in info.available_heights) else base_label
            self._quality_label_to_key[label] = key
            if key == selected_key:
                selected_label = label
            values.append(label)
        self.quality_menu.configure(values=values)
        self.quality_menu.set(selected_label)

    def _apply_info_error(self, token: int, err: str) -> None:
        if token != self._fetch_token or not self.winfo_exists():
            return
        self._is_fetching_info = False
        self._has_video_info = False
        self._set_fetching_indicator(False)
        if not self._is_downloading:
            self.download_btn.configure(state="disabled", text="⬇  İndir")
        short_err = err.splitlines()[0][:110] if err else "Bilgi alınamadı"
        self.video_title_lbl.configure(text="Video bilgileri alınamadı — gerekirse Tarayıcı Çerezi seçip ↻ ile yenileyin.")
        self.video_meta_lbl.configure(text=short_err)
        self.status_lbl.configure(text="Bilgi alınamadı. Çerez seçip ↻ ile tekrar deneyebilirsiniz.", text_color=WARN_AMBER)

    # ------------------------------------------------------------------
    # Option Getters & Settings Callbacks
    # ------------------------------------------------------------------
    def _get_selected_format(self) -> str:
        return self._format_label_to_key.get(self.format_menu.get(), "mp4")

    def _get_selected_quality(self) -> str:
        return self._quality_label_to_key.get(self.quality_menu.get(), "best")

    def _get_selected_cookie(self) -> str:
        return self._cookie_label_to_key.get(self.cookie_menu.get(), "none")

    def _sync_quality_state(self) -> None:
        fmt = self._get_selected_format()
        is_audio = fmt in AUDIO_FORMATS
        self.quality_menu.configure(state="disabled" if is_audio else "normal")
        self.subs_chk.configure(state="disabled" if is_audio else "normal")

    def _on_format_selected(self, choice: str) -> None:
        self.config_data["default_format"] = self._format_label_to_key.get(choice, "mp4")
        save_config(self.config_data)
        self._sync_quality_state()

    def _on_quality_selected(self, choice: str) -> None:
        self.config_data["default_quality"] = self._quality_label_to_key.get(choice, "best")
        save_config(self.config_data)

    def _on_cookie_selected(self, choice: str) -> None:
        self.config_data["cookie_browser"] = self._cookie_label_to_key.get(choice, "none")
        save_config(self.config_data)
        url = self.url_var.get().strip()
        if is_valid_url(url) and not self._is_downloading:
            self._schedule_info_fetch(url)

    def _save_inline_toggles(self) -> None:
        self.config_data["download_subtitles"] = bool(self.subs_var.get())
        self.config_data["playlist_mode"] = bool(self.playlist_var.get())
        save_config(self.config_data)

    def _on_template_selected(self, choice: str) -> None:
        self.config_data["filename_template"] = self._tmpl_label_to_key.get(choice, "title_id")
        save_config(self.config_data)

    def _save_sub_langs(self) -> None:
        self.config_data["subtitle_langs"] = self.subs_lang_entry.get().strip() or "tr,en"
        save_config(self.config_data)

    def _on_auto_clip_toggled(self) -> None:
        self.config_data["auto_clipboard"] = bool(self.auto_clip_var.get())
        save_config(self.config_data)
        if self.on_config_changed:
            self.on_config_changed()

    def sync_from_config(self) -> None:
        self.auto_clip_var.set(bool(self.config_data.get("auto_clipboard", False)))

    def _choose_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.config_data["download_dir"], parent=self)
        if chosen:
            self.config_data["download_dir"] = chosen
            save_config(self.config_data)
            self.settings_folder_lbl.configure(text=chosen)

    def _open_download_folder(self) -> None:
        os.makedirs(self.config_data["download_dir"], exist_ok=True)
        os.startfile(self.config_data["download_dir"])

    def _reveal_last_file(self) -> None:
        if self._last_downloaded_path and os.path.exists(self._last_downloaded_path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(self._last_downloaded_path)])
        else:
            self._open_download_folder()

    def _run_yt_dlp_update(self) -> None:
        self.update_engine_btn.configure(state="disabled", text="Güncelleniyor...")
        threading.Thread(target=self._yt_dlp_update_worker, daemon=True).start()

    def _yt_dlp_update_worker(self) -> None:
        ok, msg = update_yt_dlp()
        found = bool(find_ffmpeg_location(force_refresh=True))
        self._post_ui(lambda: self._on_yt_dlp_updated(ok, msg, found))

    def _on_yt_dlp_updated(self, ok: bool, msg: str, ffmpeg_found: bool) -> None:
        if not self.winfo_exists():
            return
        self.update_engine_btn.configure(state="normal", text="yt-dlp Güncelle")
        self.ytdlp_badge.configure(text=f"yt-dlp v{get_yt_dlp_version()}")
        self._apply_ffmpeg_status(ffmpeg_found)
        if self.on_notify:
            self.on_notify("yt-dlp Güncelleme" if ok else "Güncelleme Hatası", msg)

    def _run_app_update(self) -> None:
        self.update_app_btn.configure(state="disabled", text="Kontrol Ediliyor...")
        threading.Thread(target=self._app_update_worker, daemon=True).start()

    def _app_update_worker(self) -> None:
        ok, msg, needs_restart = apply_update()
        self._post_ui(lambda: self._on_app_updated(ok, msg, needs_restart))

    def _on_app_updated(self, ok: bool, msg: str, needs_restart: bool) -> None:
        if not self.winfo_exists():
            return
        self.update_app_btn.configure(state="normal", text="Uygulamayı Güncelle")
        if self.on_notify:
            self.on_notify("QuickGrab Güncelleme" if ok else "Güncelleme Hatası", msg)
        if ok and needs_restart and self.on_request_restart:
            self.after(600, self.on_request_restart)

    # ------------------------------------------------------------------
    # Single Download
    # ------------------------------------------------------------------
    def _on_download_btn_click(self) -> None:
        if self._is_downloading:
            self._cancel_requested = True
            self.status_lbl.configure(text="İptal ediliyor...", text_color=WARN_AMBER)
            self.download_btn.configure(state="disabled")
            return
        self._start_download()

    def _start_download(self) -> None:
        url = self.url_var.get().strip()
        if not is_valid_url(url):
            self.status_lbl.configure(text="Lütfen geçerli bir video linki girin.", text_color=DANGER_RED)
            return
        if self._is_fetching_info:
            self.status_lbl.configure(text="Video bilgileri henüz alınıyor, lütfen bekleyin...", text_color=WARN_AMBER)
            return
        if not self._has_video_info:
            self.status_lbl.configure(text="Önce video bilgilerinin başarıyla alınması gerekiyor.", text_color=WARN_AMBER)
            return

        self._save_sub_langs()
        self._is_downloading = True
        self._cancel_requested = False
        self._last_downloaded_path = None
        self.reveal_btn.grid_remove()
        self.progress_bar.stop()
        self.progress_bar.configure(mode="determinate", progress_color=ACCENT_BLUE)
        self.progress_bar.set(0)
        self.status_lbl.configure(text="İndirme başlatılıyor...", text_color="#60A5FA")
        self.download_btn.configure(text="✕  İptal Et", fg_color=DANGER_RED, hover_color=DANGER_HOVER)

        params = {
            "url": url,
            "download_dir": self.config_data["download_dir"],
            "quality": self._get_selected_quality(),
            "container": self._get_selected_format(),
            "cookie_browser": self._get_selected_cookie(),
            "playlist_mode": bool(self.playlist_var.get()),
            "download_subtitles": bool(self.subs_var.get()),
            "subtitle_langs": self.config_data.get("subtitle_langs", "tr,en"),
            "trim_start": self.trim_start_entry.get().strip(),
            "trim_end": self.trim_end_entry.get().strip(),
            "filename_template_key": self.config_data.get("filename_template", "title_id"),
        }

        threading.Thread(target=self._download_worker, args=(params,), daemon=True).start()

    def _download_worker(self, params: dict[str, Any]) -> None:
        def on_progress(pct: float, msg: str) -> None:
            self._post_ui(lambda p=pct, m=msg: self._update_progress(p, m))

        try:
            saved_path, title = download_video(
                **params,
                on_progress=on_progress,
                cancel_check=lambda: self._cancel_requested,
            )
            self._post_ui(lambda: self._on_download_success(saved_path, title, params))
        except Exception as exc:
            err = str(exc)
            self._post_ui(lambda: self._on_download_error(err))

    def _update_progress(self, pct: float, msg: str) -> None:
        if not self.winfo_exists():
            return
        self.progress_bar.set(pct)
        self.status_lbl.configure(text=msg, text_color="#93C5FD")

    def _on_download_success(self, saved_path: str, title: str, params: dict[str, Any]) -> None:
        if not self.winfo_exists():
            return
        self._is_downloading = False
        self._last_downloaded_path = saved_path
        self.progress_bar.configure(progress_color=SUCCESS_GREEN)
        self.progress_bar.set(1.0)
        filename = os.path.basename(saved_path)
        self.status_lbl.configure(text=f"Tamamlandı: {filename}", text_color=SUCCESS_GREEN)
        self.download_btn.configure(text="⬇  İndir", state="normal", fg_color=ACCENT_BLUE, hover_color=ACCENT_HOVER)
        self.reveal_btn.grid()

        platform, _ = detect_platform_info(params["url"])
        append_history(
            {
                "title": title,
                "url": params["url"],
                "platform": platform or "Web",
                "format": params["container"].upper(),
                "quality": params["quality"],
                "path": saved_path,
            }
        )
        self._refresh_history_list()

        if self.on_notify:
            self.on_notify("İndirme Tamamlandı", filename)

    def _on_download_error(self, err: str) -> None:
        if not self.winfo_exists():
            return
        self._is_downloading = False
        is_cancel = "iptal" in err.lower() or self._cancel_requested
        text = "İndirme iptal edildi." if is_cancel else f"Hata: {err.splitlines()[0][:100]}"
        color = WARN_AMBER if is_cancel else DANGER_RED
        self.status_lbl.configure(text=text, text_color=color)
        self.download_btn.configure(text="⬇  İndir", state="normal", fg_color=ACCENT_BLUE, hover_color=ACCENT_HOVER)

    # ------------------------------------------------------------------
    # Queue & History
    # ------------------------------------------------------------------
    def _add_current_to_queue(self) -> None:
        url = self.url_var.get().strip()
        if not is_valid_url(url):
            self.status_lbl.configure(text="Kuyruğa eklemek için geçerli bir link girin.", text_color=WARN_AMBER)
            return
        self._enqueue_urls([url])
        self.status_lbl.configure(
            text="Link kuyruğa eklendi. 'Kuyruk & Geçmiş' sekmesinden yönetebilirsiniz.",
            text_color=SUCCESS_GREEN,
        )

    def _open_batch_dialog(self) -> None:
        BatchUrlDialog(self, on_submit=self._enqueue_urls)

    def _enqueue_urls(self, urls: list[str]) -> None:
        for url in urls:
            platform, _ = detect_platform_info(url)
            self._queue_items.append(
                QueueItem(
                    url=url,
                    platform=platform or "Web",
                    quality=self._get_selected_quality(),
                    container=self._get_selected_format(),
                    cookie_browser=self._get_selected_cookie(),
                    playlist_mode=bool(self.playlist_var.get()),
                    download_subtitles=bool(self.subs_var.get()),
                    trim_start=self.trim_start_entry.get().strip(),
                    trim_end=self.trim_end_entry.get().strip(),
                )
            )
        self._refresh_queue_list()

    def _clear_completed_queue(self) -> None:
        self._queue_items = [q for q in self._queue_items if q.status in ("Bekliyor", "İndiriliyor...")]
        self._refresh_queue_list()

    def _refresh_queue_list(self) -> None:
        for child in self.queue_scroll.winfo_children():
            child.destroy()

        if not self._queue_items:
            ctk.CTkLabel(
                self.queue_scroll,
                text="Kuyruk boş. '+ Kuyruğa Ekle' veya '+ Toplu Link' ile link ekleyebilirsiniz.",
                text_color=TEXT_MUTED,
                font=ctk.CTkFont(family="Segoe UI", size=12),
            ).grid(row=0, column=0, padx=14, pady=24)
            return

        for idx, item in enumerate(self._queue_items):
            row = ctk.CTkFrame(self.queue_scroll, fg_color=INPUT_BG, border_width=1, border_color=BORDER_COLOR, corner_radius=9)
            row.grid(row=idx, column=0, padx=4, pady=4, sticky="ew")
            row.grid_columnconfigure(1, weight=1)

            ctk.CTkLabel(
                row,
                text=item.platform,
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                fg_color=HOVER_BG,
                text_color=TEXT_PRIMARY,
                corner_radius=6,
                padx=8,
                pady=2,
            ).grid(row=0, column=0, padx=(10, 8), pady=8, sticky="w")

            ctk.CTkLabel(
                row,
                text=f"{item.url[:56]}{'...' if len(item.url) > 56 else ''}",
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color=TEXT_SECONDARY,
                anchor="w",
            ).grid(row=0, column=1, padx=4, pady=8, sticky="ew")

            status_color = (
                SUCCESS_GREEN if item.status == "Tamamlandı" else DANGER_RED if item.status.startswith("Hata") else "#93C5FD"
            )
            ctk.CTkLabel(
                row,
                text=item.status,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                text_color=status_color,
            ).grid(row=0, column=2, padx=12, pady=8, sticky="e")

    def _start_queue(self) -> None:
        if self._is_queue_running or not any(q.status == "Bekliyor" for q in self._queue_items):
            return
        self._is_queue_running = True
        self.run_queue_btn.configure(state="disabled", text="İndiriliyor...")
        threading.Thread(target=self._queue_worker, daemon=True).start()

    def _queue_worker(self) -> None:
        for item in list(self._queue_items):
            if not self.winfo_exists():
                break
            if item.status != "Bekliyor":
                continue

            item.status = "İndiriliyor..."
            self._post_ui(self._refresh_queue_list)

            try:
                saved_path, title = download_video(
                    url=item.url,
                    download_dir=self.config_data["download_dir"],
                    quality=item.quality,
                    container=item.container,
                    cookie_browser=item.cookie_browser,
                    playlist_mode=item.playlist_mode,
                    download_subtitles=item.download_subtitles,
                    subtitle_langs=self.config_data.get("subtitle_langs", "tr,en"),
                    trim_start=item.trim_start,
                    trim_end=item.trim_end,
                    filename_template_key=self.config_data.get("filename_template", "title_id"),
                )
                item.status = "Tamamlandı"
                append_history(
                    {
                        "title": title,
                        "url": item.url,
                        "platform": item.platform,
                        "format": item.container.upper(),
                        "quality": item.quality,
                        "path": saved_path,
                    }
                )
            except Exception as exc:
                item.status = f"Hata: {str(exc).splitlines()[0][:30]}"

            self._post_ui(self._refresh_queue_list)
            self._post_ui(self._refresh_history_list)

        self._post_ui(self._on_queue_finished)

    def _on_queue_finished(self) -> None:
        self._is_queue_running = False
        if self.winfo_exists():
            self.run_queue_btn.configure(state="normal", text="▶  Başlat")
            if self.on_notify:
                self.on_notify("Kuyruk Tamamlandı", "Listedeki indirmeler işlendi.")

    def _refresh_history_list(self) -> None:
        self._history_loaded = True
        for child in self.history_scroll.winfo_children():
            child.destroy()

        history = load_history()
        if not history:
            ctk.CTkLabel(
                self.history_scroll,
                text="Henüz indirme geçmişi yok.",
                text_color=TEXT_MUTED,
                font=ctk.CTkFont(family="Segoe UI", size=12),
            ).grid(row=0, column=0, padx=14, pady=24)
            return

        for idx, entry in enumerate(history[:30]):
            row = ctk.CTkFrame(self.history_scroll, fg_color=INPUT_BG, border_width=1, border_color=BORDER_COLOR, corner_radius=9)
            row.grid(row=idx, column=0, padx=4, pady=4, sticky="ew")
            row.grid_columnconfigure(0, weight=1)

            title = entry.get("title") or "Video"
            if len(title) > 54:
                title = title[:51] + "..."
            meta = f"{entry.get('platform', 'Web')} • {entry.get('format', 'MP4')} • {entry.get('timestamp', '')}"

            ctk.CTkLabel(
                row,
                text=title,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                text_color=TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=0, padx=12, pady=(8, 0), sticky="ew")

            ctk.CTkLabel(
                row,
                text=meta,
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color=TEXT_MUTED,
                anchor="w",
            ).grid(row=1, column=0, padx=12, pady=(0, 8), sticky="ew")

            path = entry.get("path", "")
            url = entry.get("url", "")

            ctk.CTkButton(
                row,
                text="Göster",
                width=68,
                height=28,
                corner_radius=7,
                fg_color=SURFACE_BG,
                hover_color=HOVER_BG,
                border_width=1,
                border_color=BORDER_ACCENT,
                font=ctk.CTkFont(family="Segoe UI", size=11),
                command=lambda p=path: self._reveal_specific(p),
            ).grid(row=0, column=1, rowspan=2, padx=(0, 6), pady=8)

            ctk.CTkButton(
                row,
                text="Tekrar",
                width=68,
                height=28,
                corner_radius=7,
                fg_color=ACCENT_BLUE,
                hover_color=ACCENT_HOVER,
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                command=lambda u=url: self._reload_from_history(u),
            ).grid(row=0, column=2, rowspan=2, padx=(0, 10), pady=8)

    def _reveal_specific(self, path: str) -> None:
        if path and os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            self._open_download_folder()

    def _reload_from_history(self, url: str) -> None:
        if url:
            self._switch_tab("download")
            self.set_url(url)

    def _clear_all_history(self) -> None:
        clear_history()
        self._refresh_history_list()

    def refresh_from_clipboard_if_idle(self) -> None:
        if self._is_downloading or self._is_fetching_info:
            return
        try:
            clip = (pyperclip.paste() or "").strip()
        except Exception:
            clip = ""
        if is_valid_url(clip) and clip != self.url_var.get().strip():
            self.set_url(clip)

    def _handle_close(self) -> None:
        if self._is_downloading or self._is_queue_running:
            self._cancel_requested = True
            if self.on_close_callback:
                self.on_close_callback()
            self.destroy()
            return
        self._hide_smooth()
