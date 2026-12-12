from __future__ import annotations

import logging
import os
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog
from typing import Any, Callable

import customtkinter as ctk
from PIL import Image
import pyperclip

import config as app_config
from config import (
    APP_VERSION,
    FILENAME_TEMPLATES,
    ICON_PATH,
    LOG_PATH,
    RATE_LIMIT_OPTIONS,
    SUPPORTED_PLATFORMS,
    clear_history,
    delete_history,
    detect_platform_info,
    is_playlist_url,
    is_valid_url,
    load_history,
    normalize_url,
    save_config,
)
from core.errors import classify_error
from core.ffmpeg import FFmpegInfo, get_ffmpeg_info
from core.manager import DownloadManager
from core.models import DownloadProgress, DownloadTask, TaskStatus, VideoInfo, format_filesize
from core.validators import parse_time_range, validate_proxy_url
from downloader import (
    AUDIO_FORMATS,
    COOKIE_OPTIONS,
    FORMAT_OPTIONS,
    QUALITY_OPTIONS,
    fetch_thumbnail_image,
    fetch_video_info,
    find_ffmpeg_location,
    get_yt_dlp_version,
    update_yt_dlp,
)
from updater import UpdateInfo, apply_update

_logger = logging.getLogger("quickgrab.ui")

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


class BatchUrlDialog(ctk.CTkToplevel):
    def __init__(self, master: ctk.CTkBaseClass, on_submit: Callable[[list[str]], None]) -> None:
        super().__init__(master)
        self.withdraw()
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass

        self.on_submit = on_submit
        self.title("Add Batch Links")
        self.geometry("520x340")
        self.resizable(False, False)
        self.configure(fg_color=BG_DARK)
        self.transient(master)
        _apply_window_icon(self)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            self,
            text="Paste one video URL per line",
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
            text="Cancel",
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
            text="Add to Queue",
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
        x = mx + max(0, (mw - 520) // 2)
        y = my + max(0, (mh - 340) // 2)
        self.geometry(f"520x340+{x}+{y}")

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
        urls: list[str] = []
        seen: set[str] = set()
        for line in raw:
            cleaned = normalize_url(line)
            if is_valid_url(cleaned) and cleaned not in seen:
                seen.add(cleaned)
                urls.append(cleaned)
        if urls:
            self.on_submit(urls)
        self.destroy()


class DownloaderWindow(ctk.CTkToplevel):
    def __init__(
        self,
        master: ctk.CTk,
        config: dict[str, Any],
        manager: DownloadManager | None = None,
        initial_url: str = "",
        on_notify: Callable[[str, str], None] | None = None,
        on_config_changed: Callable[[], None] | None = None,
        on_close_callback: Callable[[], None] | None = None,
        on_request_restart: Callable[[], None] | None = None,
        show_on_init: bool = True,
        icon_image: Image.Image | None = None,
        hotkey_status: dict[str, bool] | None = None,
    ) -> None:
        super().__init__(master)
        self.withdraw()
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass
        self.configure(fg_color=BG_DARK)

        self.config_data = config
        self._owns_manager = manager is None
        self.manager = manager or DownloadManager(
            config=config,
            queue_path=None,
            history_path=app_config.HISTORY_PATH,
        )
        self.on_notify = on_notify
        self.on_config_changed = on_config_changed
        self.on_close_callback = on_close_callback
        self.on_request_restart = on_request_restart
        self._app_icon_pil = icon_image
        self._hotkey_status = dict(hotkey_status or {})

        self._callback_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._is_fetching_info = False
        self._has_video_info = False
        self._current_video_info: VideoInfo | None = None
        self._active_single_task_id: str | None = None
        self._playlist_auto_enabled = False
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
        self._queue_row_widgets: dict[str, tuple[ctk.CTkProgressBar, ctk.CTkLabel]] = {}
        self._ffmpeg_info = FFmpegInfo(available=False)

        self._unsubscribe_manager = self.manager.subscribe(self._handle_manager_event)

        self.title(f"QuickGrab v{APP_VERSION} • Media Downloader")
        self.geometry("780x670")
        self.minsize(740, 620)
        _apply_window_icon(self)

        self._build_ui()
        self._center_window(780, 670)
        self.protocol("WM_DELETE_WINDOW", self._handle_close)

        # Keyboard shortcuts
        self.bind("<Escape>", self._on_escape_pressed)
        self.bind("<Control-l>", lambda _e: self._focus_url_entry())
        self.bind("<Control-L>", lambda _e: self._focus_url_entry())
        self.bind("<Control-Key-1>", lambda _e: self._switch_tab("download"))
        self.bind("<Control-Key-2>", lambda _e: self._switch_tab("queue"))
        self.bind("<Control-Key-3>", lambda _e: self._switch_tab("settings"))

        self._drain_after_id = self.after(30, self._drain_callbacks)

        self.deiconify()
        self.update_idletasks()
        self.update()

        self._refresh_queue_list()
        self._update_queue_nav_badge()

        # Check FFmpeg asynchronously so startup never blocks
        threading.Thread(target=self._check_ffmpeg_worker, args=(False,), daemon=True).start()

        if show_on_init:
            self.present(initial_url=initial_url)
        else:
            self.withdraw()

    @property
    def _is_downloading(self) -> bool:
        if not self._active_single_task_id:
            return False
        task = self.manager.get_task(self._active_single_task_id)
        return bool(task and task.status.is_active)

    # ------------------------------------------------------------------
    # Thread-safe UI Callback Dispatcher
    # ------------------------------------------------------------------
    def _post_ui(self, fn: Callable[[], None]) -> None:
        self._callback_queue.put(fn)

    def _drain_callbacks(self) -> None:
        if self._drain_after_id:
            try:
                self.after_cancel(self._drain_after_id)
            except Exception:
                pass
            self._drain_after_id = None
        if not self.winfo_exists():
            return
        processed = 0
        while processed < 30:
            try:
                fn = self._callback_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                _logger.exception("UI callback failed")
            processed += 1
        if self.winfo_exists():
            self._drain_after_id = self.after(30, self._drain_callbacks)

    def destroy(self) -> None:
        try:
            self._unsubscribe_manager()
        except Exception:
            pass
        if self._owns_manager:
            try:
                self.manager.shutdown(wait=False)
            except Exception:
                pass
        for attr in ("_drain_after_id", "_fade_after_id", "_fetch_after_id", "_topmost_after_id"):
            after_id = getattr(self, attr, None)
            if after_id:
                try:
                    self.after_cancel(after_id)
                except Exception:
                    pass
                setattr(self, attr, None)
        super().destroy()

    # ------------------------------------------------------------------
    # DownloadManager Event Bridge
    # ------------------------------------------------------------------
    def _handle_manager_event(self, event: str, payload: Any) -> None:
        if event == "task_progress" and isinstance(payload, DownloadProgress):
            self._post_ui(lambda p=payload: self._on_task_progress(p))
        elif event == "task_completed" and isinstance(payload, DownloadTask):
            self._post_ui(lambda t=payload: self._on_task_completed(t))
        elif event == "task_failed" and isinstance(payload, DownloadTask):
            self._post_ui(lambda t=payload: self._on_task_failed(t))
        elif event == "task_cancelled" and isinstance(payload, DownloadTask):
            self._post_ui(lambda t=payload: self._on_task_cancelled(t))
        elif event in ("task_added", "task_updated", "queue_changed", "queue_drained"):
            self._post_ui(self._on_queue_state_changed)

    def _on_task_progress(self, progress: DownloadProgress) -> None:
        if not self.winfo_exists():
            return
        # Update single download progress bar if this is the active download tab task
        if progress.task_id == self._active_single_task_id:
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate", progress_color=ACCENT_BLUE)
            self.progress_bar.set(progress.fraction)
            self.status_lbl.configure(text=progress.status_text, text_color="#93C5FD")
            self.hint_lbl.configure(text="")

        # Update queue row in-place without rebuilding all widgets
        row_pair = self._queue_row_widgets.get(progress.task_id)
        if row_pair is not None:
            pbar, status_lbl = row_pair
            try:
                if pbar.winfo_exists():
                    pbar.set(progress.fraction)
                if status_lbl.winfo_exists():
                    status_lbl.configure(text=progress.status_text, text_color="#93C5FD")
            except Exception:
                pass

    def _on_task_completed(self, task: DownloadTask) -> None:
        if not self.winfo_exists():
            return
        if task.id == self._active_single_task_id:
            self._active_single_task_id = None
            self._last_downloaded_path = task.saved_path
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate", progress_color=SUCCESS_GREEN)
            self.progress_bar.set(1.0)
            filename = os.path.basename(task.saved_path) if task.saved_path else task.title
            self.status_lbl.configure(text=f"Completed: {filename}", text_color=SUCCESS_GREEN)
            self.hint_lbl.configure(text="")
            self._reset_download_button()
            self.reveal_btn.grid()

        self._refresh_queue_list()
        self._update_queue_nav_badge()
        if self._history_loaded:
            self._refresh_history_list()

    def _on_task_failed(self, task: DownloadTask) -> None:
        if not self.winfo_exists():
            return
        if task.id == self._active_single_task_id:
            self._active_single_task_id = None
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate", progress_color=DANGER_RED)
            self.status_lbl.configure(text=f"Error: {task.error_message}", text_color=DANGER_RED)
            self.hint_lbl.configure(
                text=f"Tip: {task.error_hint}" if task.error_hint else "",
                text_color=WARN_AMBER,
            )
            self._reset_download_button()

        self._refresh_queue_list()
        self._update_queue_nav_badge()

    def _on_task_cancelled(self, task: DownloadTask) -> None:
        if not self.winfo_exists():
            return
        if task.id == self._active_single_task_id:
            self._active_single_task_id = None
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate", progress_color=WARN_AMBER)
            self.progress_bar.set(0)
            self.status_lbl.configure(text="Download cancelled.", text_color=WARN_AMBER)
            self.hint_lbl.configure(text="")
            self._reset_download_button()

        self._refresh_queue_list()
        self._update_queue_nav_badge()

    def _on_queue_state_changed(self) -> None:
        if not self.winfo_exists():
            return
        self._refresh_queue_list()
        self._update_queue_nav_badge()

    def _reset_download_button(self) -> None:
        if self._is_fetching_info:
            self.download_btn.configure(
                text="Fetching Info...",
                state="disabled",
                fg_color=ACCENT_BLUE,
                hover_color=ACCENT_HOVER,
            )
            return
        state = "normal" if self._has_video_info else "disabled"
        self.download_btn.configure(
            text="⬇  Download",
            state=state,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
        )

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
        self._animate_alpha((0.25, 0.55, 0.82, 1.0), step_ms=12)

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
        self._hide_smooth()

    def _focus_url_entry(self) -> None:
        self._switch_tab("download")
        self.url_entry.focus_set()
        self.url_entry.select_range(0, "end")

    # ------------------------------------------------------------------
    # FFmpeg & Update Banner Helpers
    # ------------------------------------------------------------------
    def _check_ffmpeg_worker(self, force_refresh: bool = False) -> None:
        # Use find_ffmpeg_location directly if monkeypatched in tests
        loc = find_ffmpeg_location(force_refresh=force_refresh)
        info = get_ffmpeg_info(force_refresh=force_refresh) if loc else FFmpegInfo(available=False)
        if loc and not info.available:
            info = FFmpegInfo(available=True, ffmpeg_dir=loc, source="path")
        self._post_ui(lambda: self._apply_ffmpeg_status(info))

    def _apply_ffmpeg_status(self, info: FFmpegInfo) -> None:
        if not self.winfo_exists():
            return
        self._ffmpeg_info = info
        if info.available:
            ver_text = f" ({info.version[:12]})" if info.version else ""
            src_text = f" [{info.source}]" if info.source and info.source != "none" else ""
            self.ffmpeg_badge.configure(
                text=f"● FFmpeg Ready{ver_text}{src_text}",
                fg_color="#064E3B",
                text_color="#34D399",
            )
        else:
            self.ffmpeg_badge.configure(
                text="● FFmpeg Missing",
                fg_color="#7F1D1D",
                text_color="#FCA5A5",
            )

    def show_update_banner(self, info: UpdateInfo) -> None:
        if not self.winfo_exists() or not info.available:
            return
        self.update_banner_lbl.configure(
            text=f"✨  QuickGrab v{info.latest_version} is available! (Current: v{info.current_version})"
        )
        self.update_banner.grid()

    def update_hotkey_status(self, status: dict[str, bool]) -> None:
        self._hotkey_status = dict(status)
        if not self.winfo_exists() or not hasattr(self, "hotkey_badge"):
            return
        active_keys = [k for k, ok in self._hotkey_status.items() if ok]
        if active_keys:
            self.hotkey_badge.configure(
                text=f"● Hotkeys: {' / '.join(active_keys)}",
                fg_color="#064E3B",
                text_color="#34D399",
            )
        else:
            self.hotkey_badge.configure(
                text="● Hotkeys: Unavailable",
                fg_color="#78350F",
                text_color="#FCD34D",
            )

    # ------------------------------------------------------------------
    # Main UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # ---- Top Header ----
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=22, pady=(16, 8), sticky="ew")
        header.grid_columnconfigure(1, weight=1)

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
            text="Fast desktop video & audio downloader for 1000+ sites",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
        ).grid(row=1, column=0, sticky="w")

        self.platform_badge = ctk.CTkLabel(
            header,
            text="●  Waiting for Link",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=SURFACE_BG,
            text_color=TEXT_SECONDARY,
            corner_radius=16,
            padx=14,
            pady=6,
        )
        self.platform_badge.grid(row=0, column=2, sticky="e")

        # ---- Update Available Banner (Hidden by default) ----
        self.update_banner = ctk.CTkFrame(
            self,
            fg_color="#172554",
            border_width=1,
            border_color="#2563EB",
            corner_radius=10,
        )
        self.update_banner.grid(row=1, column=0, padx=22, pady=(0, 8), sticky="ew")
        self.update_banner.grid_columnconfigure(0, weight=1)

        self.update_banner_lbl = ctk.CTkLabel(
            self.update_banner,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color="#DBEAFE",
            anchor="w",
        )
        self.update_banner_lbl.grid(row=0, column=0, padx=(12, 8), pady=7, sticky="ew")

        ctk.CTkButton(
            self.update_banner,
            text="Update Now",
            width=96,
            height=26,
            corner_radius=7,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._run_app_update,
        ).grid(row=0, column=1, padx=(0, 6), pady=6)

        ctk.CTkButton(
            self.update_banner,
            text="✕",
            width=26,
            height=26,
            corner_radius=7,
            fg_color="transparent",
            hover_color="#1E3A8A",
            text_color="#93C5FD",
            command=self.update_banner.grid_remove,
        ).grid(row=0, column=2, padx=(0, 8), pady=6)
        self.update_banner.grid_remove()

        # ---- Segmented Pill Navigation ----
        nav_wrap = ctk.CTkFrame(
            self,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=12,
        )
        nav_wrap.grid(row=2, column=0, padx=22, pady=(0, 12), sticky="ew")
        nav_wrap.grid_columnconfigure((0, 1, 2), weight=1)

        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        nav_specs = [
            ("download", "⬇  Download"),
            ("queue", "☰  Queue & History"),
            ("settings", "⚙  Settings & Engine"),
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
        self.content_stack.grid(row=3, column=0, padx=22, pady=(0, 16), sticky="nsew")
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

    def _update_queue_nav_badge(self) -> None:
        if not self.winfo_exists():
            return
        tasks = self.manager.get_tasks()
        active = sum(1 for t in tasks if t.status.is_active)
        pending = sum(1 for t in tasks if t.status == TaskStatus.PENDING)
        total_live = active + pending
        if total_live > 0:
            self._nav_buttons["queue"].configure(text=f"☰  Queue & History ({total_live})")
        else:
            self._nav_buttons["queue"].configure(text="☰  Queue & History")

        if hasattr(self, "queue_count_lbl"):
            self.queue_count_lbl.configure(
                text=f"Download Queue ({len(tasks)})" if tasks else "Download Queue"
            )
        if hasattr(self, "run_queue_btn"):
            if self.manager.is_queue_running():
                self.run_queue_btn.configure(
                    text="⏹  Stop",
                    fg_color=DANGER_RED,
                    hover_color=DANGER_HOVER,
                )
            else:
                self.run_queue_btn.configure(
                    text="▶  Start Queue",
                    fg_color=ACCENT_BLUE,
                    hover_color=ACCENT_HOVER,
                )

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
            placeholder_text="Paste any YouTube, Instagram, TikTok, X, or web video link...",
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
            text="Paste",
            width=76,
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
            text="▶  Preview",
            fg_color="transparent",
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.thumb_lbl.grid(row=0, column=0, sticky="nsew")

        self.video_title_lbl = ctk.CTkLabel(
            info_card,
            text="Paste a video link to preview title, thumbnail, duration, and available qualities.",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=490,
        )
        self.video_title_lbl.grid(row=0, column=1, padx=(0, 16), pady=(16, 4), sticky="sew")

        self.video_meta_lbl = ctk.CTkLabel(
            info_card,
            text="YouTube • Instagram • TikTok • X • Reddit • Kick • Twitch • Vimeo • 1000+ more",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=490,
        )
        self.video_meta_lbl.grid(row=1, column=1, padx=(0, 16), pady=(2, 16), sticky="new")

        # ---- Format / Quality (& optional Cookies) & Extras Card ----
        opts_card = ctk.CTkFrame(
            tab,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=14,
        )
        opts_card.grid(row=2, column=0, pady=(0, 12), sticky="ew")
        col_count = 3 if app_config.ENABLE_BROWSER_COOKIES else 2
        opts_card.grid_columnconfigure(tuple(range(col_count)), weight=1)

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
        ctk.CTkLabel(opts_card, text="QUALITY", font=label_font, text_color=TEXT_MUTED).grid(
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
        q_padx = 8 if app_config.ENABLE_BROWSER_COOKIES else (8, 14)
        self.quality_menu.grid(row=1, column=1, padx=q_padx, pady=(0, 12), sticky="ew")

        # Cookie browser (preserved behind ENABLE_BROWSER_COOKIES flag)
        self._cookie_label_to_key = {label: key for key, label in COOKIE_OPTIONS}
        self._cookie_key_to_label = {key: label for key, label in COOKIE_OPTIONS}
        self.cookie_menu: ctk.CTkOptionMenu | None = None
        if app_config.ENABLE_BROWSER_COOKIES:
            ctk.CTkLabel(opts_card, text="BROWSER COOKIES", font=label_font, text_color=TEXT_MUTED).grid(
                row=0, column=2, padx=14, pady=(12, 4), sticky="w"
            )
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

        ctk.CTkFrame(opts_card, height=1, fg_color=BORDER_COLOR).grid(
            row=2, column=0, columnspan=col_count, padx=14, sticky="ew"
        )

        extras = ctk.CTkFrame(opts_card, fg_color="transparent")
        extras.grid(row=3, column=0, columnspan=col_count, padx=14, pady=12, sticky="ew")
        extras.grid_columnconfigure(2, weight=1)

        self.subs_var = tk.BooleanVar(value=bool(self.config_data.get("download_subtitles", False)))
        self.subs_chk = ctk.CTkCheckBox(
            extras,
            text="Subtitles",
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
            text="Playlist Mode",
            variable=self.playlist_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
            border_color=BORDER_ACCENT,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=self._on_playlist_toggled,
        )
        self.playlist_chk.grid(row=0, column=1, padx=(0, 18), sticky="w")

        trim_box = ctk.CTkFrame(extras, fg_color="transparent")
        trim_box.grid(row=0, column=2, sticky="e")

        ctk.CTkLabel(
            trim_box,
            text="Trim:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_SECONDARY,
        ).grid(row=0, column=0, padx=(0, 8))

        self.trim_start_entry = ctk.CTkEntry(
            trim_box,
            placeholder_text="00:00",
            width=72,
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
            placeholder_text="End",
            width=72,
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
        self.progress_bar.grid(row=0, column=0, sticky="ew", pady=(4, 6))

        self.status_lbl = ctk.CTkLabel(
            footer,
            text="Ready  •  Shortcuts: Ctrl+Alt+D  |  Alt+Shift+D  |  Ctrl+L focus  |  Esc hide",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.status_lbl.grid(row=1, column=0, sticky="w", pady=(0, 2))

        self.hint_lbl = ctk.CTkLabel(
            footer,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=WARN_AMBER,
            anchor="w",
        )
        self.hint_lbl.grid(row=2, column=0, sticky="w", pady=(0, 8))

        actions = ctk.CTkFrame(footer, fg_color="transparent")
        actions.grid(row=3, column=0, sticky="ew")
        actions.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(
            actions,
            text="Open Folder",
            width=112,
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
            text="✓  Show File",
            width=126,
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
            text="+  Add to Queue",
            width=136,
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
            text="⬇  Download",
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

        self.queue_count_lbl = ctk.CTkLabel(
            q_head,
            text="Download Queue",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.queue_count_lbl.grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            q_head,
            text="+ Batch Links",
            width=102,
            height=30,
            corner_radius=8,
            fg_color=SURFACE_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._open_batch_dialog,
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            q_head,
            text="Retry Failed",
            width=92,
            height=30,
            corner_radius=8,
            fg_color=SURFACE_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._retry_all_failed,
        ).grid(row=0, column=2, padx=(0, 6))

        ctk.CTkButton(
            q_head,
            text="Clear Done",
            width=86,
            height=30,
            corner_radius=8,
            fg_color=SURFACE_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._clear_completed_queue,
        ).grid(row=0, column=3, padx=(0, 6))

        self.run_queue_btn = ctk.CTkButton(
            q_head,
            text="▶  Start Queue",
            width=112,
            height=30,
            corner_radius=8,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._toggle_queue_run,
        )
        self.run_queue_btn.grid(row=0, column=4)

        self.queue_scroll = ctk.CTkScrollableFrame(
            tab,
            height=165,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=12,
        )
        self.queue_scroll.grid(row=1, column=0, pady=(0, 12), sticky="nsew")
        self.queue_scroll.grid_columnconfigure(0, weight=1)

        # History header + search
        h_head = ctk.CTkFrame(tab, fg_color="transparent")
        h_head.grid(row=2, column=0, pady=(2, 6), sticky="ew")
        h_head.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            h_head,
            text="Recent Downloads",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=(0, 12), sticky="w")

        self.history_search_var = tk.StringVar()
        self.history_search_var.trace_add("write", lambda *_a: self._refresh_history_list())
        self.history_search_entry = ctk.CTkEntry(
            h_head,
            textvariable=self.history_search_var,
            placeholder_text="Search history...",
            height=30,
            corner_radius=8,
            fg_color=INPUT_BG,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11),
        )
        self.history_search_entry.grid(row=0, column=1, padx=(0, 8), sticky="ew")

        ctk.CTkButton(
            h_head,
            text="Clear History",
            width=106,
            height=30,
            corner_radius=8,
            fg_color=SURFACE_BG,
            hover_color="#7F1D1D",
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._clear_all_history,
        ).grid(row=0, column=2)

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
    # Tab 3: Settings & Engine (Scrollable)
    # ------------------------------------------------------------------
    def _build_settings_tab(self) -> None:
        self.tab_settings.grid_columnconfigure(0, weight=1)
        self.tab_settings.grid_rowconfigure(0, weight=1)

        scroll = ctk.CTkScrollableFrame(
            self.tab_settings,
            fg_color="transparent",
            corner_radius=0,
        )
        scroll.grid(row=0, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)

        # ---- Card 1: General & Storage ----
        cfg_card = ctk.CTkFrame(
            scroll,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=14,
        )
        cfg_card.grid(row=0, column=0, pady=(0, 10), sticky="ew")
        cfg_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            cfg_card,
            text="Download Folder",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=16, pady=(12, 6), sticky="w")

        self.settings_folder_lbl = ctk.CTkLabel(
            cfg_card,
            text=self.config_data["download_dir"],
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.settings_folder_lbl.grid(row=0, column=1, padx=8, pady=(12, 6), sticky="ew")

        ctk.CTkButton(
            cfg_card,
            text="Change",
            width=84,
            height=30,
            corner_radius=8,
            fg_color=INPUT_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._choose_folder,
        ).grid(row=0, column=2, padx=16, pady=(12, 6), sticky="e")

        ctk.CTkLabel(
            cfg_card,
            text="Filename Template",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=1, column=0, padx=16, pady=6, sticky="w")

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
            self._tmpl_key_to_label.get(self.config_data.get("filename_template", "title_id"), "Title [ID]")
        )
        self.template_menu.grid(row=1, column=1, columnspan=2, padx=16, pady=6, sticky="ew")

        ctk.CTkLabel(
            cfg_card,
            text="Subtitle Languages",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=2, column=0, padx=16, pady=6, sticky="w")

        self.subs_lang_entry = ctk.CTkEntry(
            cfg_card,
            height=32,
            corner_radius=8,
            fg_color=INPUT_BG,
            border_color=BORDER_ACCENT,
            placeholder_text="en, es, de",
            font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        self.subs_lang_entry.insert(0, self.config_data.get("subtitle_langs", "en"))
        self.subs_lang_entry.bind("<FocusOut>", lambda _e: self._save_sub_langs())
        self.subs_lang_entry.grid(row=2, column=1, columnspan=2, padx=16, pady=6, sticky="ew")

        ctk.CTkFrame(cfg_card, height=1, fg_color=BORDER_COLOR).grid(
            row=3, column=0, columnspan=3, padx=16, pady=(6, 4), sticky="ew"
        )

        toggles = ctk.CTkFrame(cfg_card, fg_color="transparent")
        toggles.grid(row=4, column=0, columnspan=3, padx=16, pady=(4, 12), sticky="ew")
        toggles.grid_columnconfigure((0, 1), weight=1)

        self.auto_clip_var = tk.BooleanVar(value=bool(self.config_data.get("auto_clipboard", False)))
        ctk.CTkSwitch(
            toggles,
            text="Auto Clipboard Monitor",
            variable=self.auto_clip_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_BLUE,
            command=self._on_behavior_toggled,
        ).grid(row=0, column=0, pady=5, sticky="w")

        self.minimize_tray_var = tk.BooleanVar(value=bool(self.config_data.get("minimize_to_tray", True)))
        ctk.CTkSwitch(
            toggles,
            text="Minimize to Tray on Close",
            variable=self.minimize_tray_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_BLUE,
            command=self._on_behavior_toggled,
        ).grid(row=0, column=1, pady=5, sticky="w")

        self.embed_meta_var = tk.BooleanVar(value=bool(self.config_data.get("embed_metadata", True)))
        ctk.CTkSwitch(
            toggles,
            text="Embed Media Metadata",
            variable=self.embed_meta_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_BLUE,
            command=self._on_behavior_toggled,
        ).grid(row=1, column=0, pady=5, sticky="w")

        self.embed_thumb_var = tk.BooleanVar(value=bool(self.config_data.get("embed_thumbnail", False)))
        ctk.CTkSwitch(
            toggles,
            text="Embed Cover Thumbnail",
            variable=self.embed_thumb_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_BLUE,
            command=self._on_behavior_toggled,
        ).grid(row=1, column=1, pady=5, sticky="w")

        self.auto_update_var = tk.BooleanVar(value=bool(self.config_data.get("auto_check_updates", True)))
        ctk.CTkSwitch(
            toggles,
            text="Check for Updates on Startup",
            variable=self.auto_update_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_BLUE,
            command=self._on_behavior_toggled,
        ).grid(row=2, column=0, columnspan=2, pady=(5, 2), sticky="w")

        # ---- Card 2: Performance & Network ----
        net_card = ctk.CTkFrame(
            scroll,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=14,
        )
        net_card.grid(row=1, column=0, pady=(0, 10), sticky="ew")
        net_card.grid_columnconfigure((1, 3), weight=1)

        ctk.CTkLabel(
            net_card,
            text="Concurrent Downloads",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=(16, 8), pady=(12, 8), sticky="w")

        self.concurrent_menu = ctk.CTkOptionMenu(
            net_card,
            values=["1", "2", "3"],
            height=30,
            corner_radius=8,
            fg_color=INPUT_BG,
            button_color=HOVER_BG,
            button_hover_color=BORDER_ACCENT,
            dropdown_fg_color=SURFACE_BG,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._on_concurrent_selected,
        )
        self.concurrent_menu.set(str(self.config_data.get("max_concurrent_downloads", 2)))
        self.concurrent_menu.grid(row=0, column=1, padx=(0, 14), pady=(12, 8), sticky="ew")

        ctk.CTkLabel(
            net_card,
            text="Speed Limit",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=2, padx=(6, 8), pady=(12, 8), sticky="w")

        self._rate_label_to_key = {label: key for key, label in RATE_LIMIT_OPTIONS}
        self._rate_key_to_label = {key: label for key, label in RATE_LIMIT_OPTIONS}
        self.rate_limit_menu = ctk.CTkOptionMenu(
            net_card,
            values=[label for _, label in RATE_LIMIT_OPTIONS],
            height=30,
            corner_radius=8,
            fg_color=INPUT_BG,
            button_color=HOVER_BG,
            button_hover_color=BORDER_ACCENT,
            dropdown_fg_color=SURFACE_BG,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._on_rate_limit_selected,
        )
        self.rate_limit_menu.set(
            self._rate_key_to_label.get(self.config_data.get("rate_limit", ""), "Unlimited")
        )
        self.rate_limit_menu.grid(row=0, column=3, padx=(0, 16), pady=(12, 8), sticky="ew")

        ctk.CTkLabel(
            net_card,
            text="Proxy URL (Optional)",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=1, column=0, padx=(16, 8), pady=(4, 12), sticky="w")

        self.proxy_entry = ctk.CTkEntry(
            net_card,
            height=30,
            corner_radius=8,
            fg_color=INPUT_BG,
            border_color=BORDER_ACCENT,
            placeholder_text="http://127.0.0.1:8080 or socks5://127.0.0.1:1080",
            font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        self.proxy_entry.insert(0, self.config_data.get("proxy_url", ""))
        self.proxy_entry.bind("<FocusOut>", lambda _e: self._save_proxy_url())
        self.proxy_entry.grid(row=1, column=1, columnspan=3, padx=(0, 16), pady=(4, 12), sticky="ew")

        # ---- Card 3: Engine & Diagnostics ----
        eng_card = ctk.CTkFrame(
            scroll,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=14,
        )
        eng_card.grid(row=2, column=0, pady=(0, 10), sticky="ew")
        eng_card.grid_columnconfigure(0, weight=1)

        badges_row = ctk.CTkFrame(eng_card, fg_color="transparent")
        badges_row.grid(row=0, column=0, padx=14, pady=(12, 8), sticky="ew")

        self.app_version_badge = ctk.CTkLabel(
            badges_row,
            text=f"QuickGrab v{APP_VERSION}",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color="#1E1B4B",
            text_color="#A5B4FC",
            corner_radius=8,
            padx=10,
            pady=5,
        )
        self.app_version_badge.grid(row=0, column=0, padx=(0, 6), sticky="w")

        self.ytdlp_badge = ctk.CTkLabel(
            badges_row,
            text=f"yt-dlp v{get_yt_dlp_version()}",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=ACCENT_SOFT,
            text_color="#93C5FD",
            corner_radius=8,
            padx=10,
            pady=5,
        )
        self.ytdlp_badge.grid(row=0, column=1, padx=(0, 6), sticky="w")

        self.ffmpeg_badge = ctk.CTkLabel(
            badges_row,
            text="● Checking FFmpeg...",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=HOVER_BG,
            text_color=TEXT_SECONDARY,
            corner_radius=8,
            padx=10,
            pady=5,
        )
        self.ffmpeg_badge.grid(row=0, column=2, padx=(0, 6), sticky="w")

        self.hotkey_badge = ctk.CTkLabel(
            badges_row,
            text="● Hotkeys: Checking...",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=HOVER_BG,
            text_color=TEXT_SECONDARY,
            corner_radius=8,
            padx=10,
            pady=5,
        )
        self.hotkey_badge.grid(row=0, column=3, sticky="w")
        if self._hotkey_status:
            self.update_hotkey_status(self._hotkey_status)

        eng_btns = ctk.CTkFrame(eng_card, fg_color="transparent")
        eng_btns.grid(row=1, column=0, padx=14, pady=(0, 12), sticky="ew")
        eng_btns.grid_columnconfigure(2, weight=1)

        ctk.CTkButton(
            eng_btns,
            text="Refresh FFmpeg",
            width=116,
            height=32,
            corner_radius=8,
            fg_color=INPUT_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._refresh_ffmpeg,
        ).grid(row=0, column=0, padx=(0, 8), sticky="w")

        ctk.CTkButton(
            eng_btns,
            text="Open Log File",
            width=106,
            height=32,
            corner_radius=8,
            fg_color=INPUT_BG,
            hover_color=HOVER_BG,
            border_width=1,
            border_color=BORDER_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._open_log_file,
        ).grid(row=0, column=1, sticky="w")

        self.update_engine_btn = ctk.CTkButton(
            eng_btns,
            text="Update yt-dlp",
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
        self.update_engine_btn.grid(row=0, column=3, padx=(0, 8), sticky="e")

        self.update_app_btn = ctk.CTkButton(
            eng_btns,
            text="Update App",
            width=116,
            height=32,
            corner_radius=8,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._run_app_update,
        )
        self.update_app_btn.grid(row=0, column=4, sticky="e")

        # ---- Card 4: Supported Platforms ----
        plat_card = ctk.CTkFrame(
            scroll,
            fg_color=SURFACE_BG,
            border_width=1,
            border_color=BORDER_COLOR,
            corner_radius=14,
        )
        plat_card.grid(row=3, column=0, pady=(0, 4), sticky="ew")
        plat_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            plat_card,
            text="Natively Recognized Platforms (+ 1000+ websites via yt-dlp)",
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
        ).grid(row=1, column=0, padx=16, pady=(0, 12), sticky="nw")

    # ------------------------------------------------------------------
    # URL & Metadata Handling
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

    def _apply_smart_playlist_toggle(self, url: str) -> None:
        if is_playlist_url(url):
            if not self.playlist_var.get():
                self.playlist_var.set(True)
                self._playlist_auto_enabled = True
        elif self._playlist_auto_enabled:
            self.playlist_var.set(bool(self.config_data.get("playlist_mode", False)))
            self._playlist_auto_enabled = False

    def set_url(self, url: str) -> None:
        cleaned = normalize_url(url)
        self._cancel_pending_debounce()
        self._suppress_url_trace = True
        try:
            self.url_var.set(cleaned)
        finally:
            self._suppress_url_trace = False
        self._last_url_text = cleaned
        self._update_platform_badge(cleaned)
        self._apply_smart_playlist_toggle(cleaned)
        if is_valid_url(cleaned):
            self._schedule_info_fetch(cleaned)
        else:
            self._fetch_token += 1
            self._is_fetching_info = False
            self._has_video_info = False
            self._current_video_info = None
            self._set_fetching_indicator(False)
            if not self._is_downloading:
                self.download_btn.configure(state="disabled", text="⬇  Download")

    def _clear_url(self) -> None:
        self._cancel_pending_debounce()
        self._fetch_token += 1
        self._is_fetching_info = False
        self._has_video_info = False
        self._current_video_info = None
        self._set_fetching_indicator(False)
        if not self._is_downloading:
            self.download_btn.configure(state="disabled", text="⬇  Download")
        self._suppress_url_trace = True
        try:
            self.url_var.set("")
        finally:
            self._suppress_url_trace = False
        self._last_url_text = ""
        self._apply_smart_playlist_toggle("")
        self._update_platform_badge("")
        self._clear_thumbnail()
        self.video_title_lbl.configure(
            text="Paste a video link to preview title, thumbnail, duration, and available qualities."
        )
        self.video_meta_lbl.configure(
            text="YouTube • Instagram • TikTok • X • Reddit • Kick • Twitch • Vimeo • 1000+ more"
        )
        self.status_lbl.configure(
            text="Ready  •  Shortcuts: Ctrl+Alt+D  |  Alt+Shift+D  |  Ctrl+L focus  |  Esc hide",
            text_color=TEXT_MUTED,
        )
        self.hint_lbl.configure(text="")

    def _retry_info_fetch(self) -> None:
        url = normalize_url(self.url_var.get())
        if is_valid_url(url) and not self._is_downloading:
            self._cancel_pending_debounce()
            self._schedule_info_fetch(url)

    def _paste_from_clipboard(self, silent: bool = False) -> None:
        try:
            clip = normalize_url(pyperclip.paste() or "")
        except Exception:
            clip = ""

        if is_valid_url(clip):
            self.set_url(clip)
        elif not silent:
            self.status_lbl.configure(text="No valid video URL found in clipboard.", text_color=WARN_AMBER)

    def _on_url_var_write(self, *_args: Any) -> None:
        if self._suppress_url_trace:
            return
        url = normalize_url(self.url_var.get())
        if url == self._last_url_text:
            return
        self._last_url_text = url
        self._cancel_pending_debounce()
        self._has_video_info = False
        self._current_video_info = None
        if not self._is_downloading:
            self.download_btn.configure(state="disabled", text="⬇  Download")
        self._update_platform_badge(url)

        if is_valid_url(url):
            self._apply_smart_playlist_toggle(url)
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
            self.platform_badge.configure(text="●  Waiting for Link", fg_color=SURFACE_BG, text_color=TEXT_SECONDARY)

    def _clear_thumbnail(self) -> None:
        if not self.winfo_exists():
            return
        # Clear the underlying tk.Label image while the CTkImage/PhotoImage is still alive.
        # CustomTkinter's CTkLabel.configure(image=None) does not reset _label's image option,
        # which otherwise leaves a dangling "pyimageN" reference and raises TclError after GC.
        inner_label = getattr(self.thumb_lbl, "_label", None)
        if inner_label is not None:
            try:
                inner_label.configure(image="")
            except Exception:
                pass
        try:
            self.thumb_lbl.configure(image=None, text="▶  Preview")
        except Exception:
            _logger.debug("Ignoring thumbnail clear error", exc_info=True)
        self._thumb_ctk_image = None

    def _schedule_info_fetch(self, url: str) -> None:
        self._fetch_after_id = None
        if not is_valid_url(url):
            return
        self._fetch_token += 1
        token = self._fetch_token
        self._is_fetching_info = True
        self._has_video_info = False
        self._current_video_info = None
        if not self._is_downloading:
            self.download_btn.configure(state="disabled", text="Fetching Info...")
            self._set_fetching_indicator(True)
        self._clear_thumbnail()
        self.video_title_lbl.configure(text="Fetching video metadata...")
        self.video_meta_lbl.configure(text="Loading title, thumbnail, and available stream resolutions...")
        self.hint_lbl.configure(text="")

        cookie_browser = self._get_selected_cookie()
        playlist_mode = bool(self.playlist_var.get())
        proxy_url = str(self.config_data.get("proxy_url", ""))
        fut = self.manager.submit_metadata(
            self._fetch_info_worker, token, url, cookie_browser, playlist_mode, proxy_url
        )
        if fut is None:
            self._is_fetching_info = False
            self._set_fetching_indicator(False)
            self._reset_download_button()

    def _fetch_info_worker(
        self,
        token: int,
        url: str,
        cookie_browser: str,
        playlist_mode: bool,
        proxy_url: str,
    ) -> None:
        if token != self._fetch_token:
            return
        try:
            kwargs: dict[str, Any] = {
                "cookie_browser": cookie_browser,
                "playlist_mode": playlist_mode,
            }
            if proxy_url:
                kwargs["proxy_url"] = proxy_url
            info = fetch_video_info(url, **kwargs)
            if token != self._fetch_token:
                return
            self._post_ui(lambda: self._apply_video_info(token, info))
            if info.thumbnail_url and token == self._fetch_token:
                thumb_pil = fetch_thumbnail_image(info.thumbnail_url, size=(176, 99))
                if thumb_pil is not None and token == self._fetch_token:
                    self._post_ui(lambda: self._apply_thumbnail(token, thumb_pil))
        except Exception as exc:
            if token != self._fetch_token:
                return
            _logger.warning("fetch_video_info failed for %s: %s", url, exc)
            classified = classify_error(exc)
            self._post_ui(lambda: self._apply_info_error(token, classified.user_message, classified.hint))

    def _apply_thumbnail(self, token: int, thumb_pil: Any) -> None:
        if token != self._fetch_token or not self.winfo_exists():
            return
        new_img = ctk.CTkImage(light_image=thumb_pil, dark_image=thumb_pil, size=(176, 99))
        # Detach any stale Tk image first, assign the new image before updating text,
        # and keep the previous CTkImage alive until the swap completes.
        inner_label = getattr(self.thumb_lbl, "_label", None)
        if inner_label is not None:
            try:
                inner_label.configure(image="")
            except Exception:
                pass
        self.thumb_lbl.configure(image=new_img)
        self.thumb_lbl.configure(text="")
        self._thumb_ctk_image = new_img

    def _apply_video_info(self, token: int, info: VideoInfo) -> None:
        if token != self._fetch_token or not self.winfo_exists():
            return

        self._is_fetching_info = False
        self._has_video_info = True
        self._current_video_info = info
        self._set_fetching_indicator(False)
        if not self._is_downloading:
            self.download_btn.configure(state="normal", text="⬇  Download")

        if not info.thumbnail_url:
            self._clear_thumbnail()

        self.video_title_lbl.configure(text=info.title)
        meta_parts: list[str] = []
        if info.uploader:
            meta_parts.append(info.uploader)
        if info.duration_text and info.duration_text != "--:--":
            meta_parts.append(f"Duration: {info.duration_text}")
        if info.filesize_approx:
            size_str = format_filesize(info.filesize_approx)
            if size_str:
                meta_parts.append(f"~{size_str}")
        if info.is_playlist:
            meta_parts.append(f"Playlist ({info.playlist_count} items)")
        elif info.available_heights:
            top_heights = [f"{h}p" for h in info.available_heights[:5]]
            meta_parts.append(f"Qualities: {', '.join(top_heights)}")
        if info.has_subtitles:
            meta_parts.append("CC")

        self.video_meta_lbl.configure(text=" • ".join(meta_parts) if meta_parts else "Ready to download")
        self.status_lbl.configure(
            text="Ready to download  •  Press Enter or click Download to begin.",
            text_color=SUCCESS_GREEN,
        )
        self.hint_lbl.configure(text="")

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

    def _apply_info_error(self, token: int, user_msg: str, hint: str) -> None:
        if token != self._fetch_token or not self.winfo_exists():
            return
        self._is_fetching_info = False
        self._has_video_info = False
        self._current_video_info = None
        self._set_fetching_indicator(False)
        if not self._is_downloading:
            self.download_btn.configure(state="disabled", text="⬇  Download")
        self.video_title_lbl.configure(text="Could not fetch video metadata")
        self.video_meta_lbl.configure(text=user_msg)
        self.status_lbl.configure(text=user_msg, text_color=WARN_AMBER)
        self.hint_lbl.configure(
            text=f"Tip: {hint}" if hint else "Click ↻ to retry fetching metadata.",
            text_color=WARN_AMBER,
        )

    # ------------------------------------------------------------------
    # Option Getters & Settings Callbacks
    # ------------------------------------------------------------------
    def _get_selected_format(self) -> str:
        return self._format_label_to_key.get(self.format_menu.get(), "mp4")

    def _get_selected_quality(self) -> str:
        return self._quality_label_to_key.get(self.quality_menu.get(), "best")

    def _get_selected_cookie(self) -> str:
        if not app_config.ENABLE_BROWSER_COOKIES or self.cookie_menu is None:
            return "none"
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
        url = normalize_url(self.url_var.get())
        if is_valid_url(url) and not self._is_downloading:
            self._schedule_info_fetch(url)

    def _save_inline_toggles(self) -> None:
        self.config_data["download_subtitles"] = bool(self.subs_var.get())
        self.config_data["playlist_mode"] = bool(self.playlist_var.get())
        save_config(self.config_data)

    def _on_playlist_toggled(self) -> None:
        self._playlist_auto_enabled = False
        self._save_inline_toggles()
        url = normalize_url(self.url_var.get())
        if is_valid_url(url) and not self._is_downloading:
            self._schedule_info_fetch(url)

    def _on_template_selected(self, choice: str) -> None:
        self.config_data["filename_template"] = self._tmpl_label_to_key.get(choice, "title_id")
        save_config(self.config_data)

    def _save_sub_langs(self) -> None:
        self.config_data["subtitle_langs"] = self.subs_lang_entry.get().strip() or "en"
        save_config(self.config_data)

    def _on_behavior_toggled(self) -> None:
        self.config_data["auto_clipboard"] = bool(self.auto_clip_var.get())
        self.config_data["minimize_to_tray"] = bool(self.minimize_tray_var.get())
        self.config_data["embed_metadata"] = bool(self.embed_meta_var.get())
        self.config_data["embed_thumbnail"] = bool(self.embed_thumb_var.get())
        self.config_data["auto_check_updates"] = bool(self.auto_update_var.get())
        save_config(self.config_data)
        if self.on_config_changed:
            self.on_config_changed()

    def _on_concurrent_selected(self, choice: str) -> None:
        try:
            val = max(1, min(3, int(choice)))
        except ValueError:
            val = 2
        self.config_data["max_concurrent_downloads"] = val
        save_config(self.config_data)
        self.manager.set_max_concurrent(val)
        if self.on_config_changed:
            self.on_config_changed()

    def _on_rate_limit_selected(self, choice: str) -> None:
        self.config_data["rate_limit"] = self._rate_label_to_key.get(choice, "")
        save_config(self.config_data)

    def _save_proxy_url(self) -> None:
        raw = self.proxy_entry.get().strip()
        try:
            clean = validate_proxy_url(raw)
            self.config_data["proxy_url"] = clean
            save_config(self.config_data)
            self.proxy_entry.configure(border_color=BORDER_ACCENT)
        except ValueError as exc:
            self.proxy_entry.configure(border_color=DANGER_RED)
            if self.on_notify:
                self.on_notify("Invalid Proxy URL", str(exc))

    def sync_from_config(self) -> None:
        self.auto_clip_var.set(bool(self.config_data.get("auto_clipboard", False)))
        self.minimize_tray_var.set(bool(self.config_data.get("minimize_to_tray", True)))

    def _choose_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.config_data["download_dir"], parent=self)
        if chosen:
            self.config_data["download_dir"] = chosen
            save_config(self.config_data)
            self.settings_folder_lbl.configure(text=self.config_data["download_dir"])

    def _open_download_folder(self) -> None:
        try:
            os.makedirs(self.config_data["download_dir"], exist_ok=True)
            os.startfile(self.config_data["download_dir"])
        except OSError as exc:
            _logger.warning("Could not open download folder: %s", exc)
            self.status_lbl.configure(text=f"Could not open folder: {exc}", text_color=DANGER_RED)

    def _open_log_file(self) -> None:
        if LOG_PATH.exists():
            os.startfile(str(LOG_PATH))
        elif self.on_notify:
            self.on_notify("Log File", "No log file has been generated yet.")

    def _refresh_ffmpeg(self) -> None:
        self.ffmpeg_badge.configure(text="● Checking FFmpeg...", fg_color=HOVER_BG, text_color=TEXT_SECONDARY)
        threading.Thread(target=self._check_ffmpeg_worker, args=(True,), daemon=True).start()

    def _reveal_last_file(self) -> None:
        self._reveal_specific(self._last_downloaded_path or "")

    def _run_yt_dlp_update(self) -> None:
        self.update_engine_btn.configure(state="disabled", text="Updating...")
        threading.Thread(target=self._yt_dlp_update_worker, daemon=True).start()

    def _yt_dlp_update_worker(self) -> None:
        ok, msg = update_yt_dlp()
        info = get_ffmpeg_info(force_refresh=True)
        self._post_ui(lambda: self._on_yt_dlp_updated(ok, msg, info))

    def _on_yt_dlp_updated(self, ok: bool, msg: str, ffmpeg_info: FFmpegInfo) -> None:
        if not self.winfo_exists():
            return
        self.update_engine_btn.configure(state="normal", text="Update yt-dlp")
        self.ytdlp_badge.configure(text=f"yt-dlp v{get_yt_dlp_version()}")
        self._apply_ffmpeg_status(ffmpeg_info)
        if self.on_notify:
            self.on_notify("yt-dlp Update" if ok else "Update Error", msg)

    def _run_app_update(self) -> None:
        self.update_app_btn.configure(state="disabled", text="Checking...")
        threading.Thread(target=self._app_update_worker, daemon=True).start()

    def _app_update_worker(self) -> None:
        ok, msg, needs_restart = apply_update()
        self._post_ui(lambda: self._on_app_updated(ok, msg, needs_restart))

    def _on_app_updated(self, ok: bool, msg: str, needs_restart: bool) -> None:
        if not self.winfo_exists():
            return
        self.update_app_btn.configure(state="normal", text="Update App")
        if self.on_notify:
            self.on_notify("QuickGrab Update" if ok else "Update Error", msg)
        if ok and needs_restart and self.on_request_restart:
            self.after(600, self.on_request_restart)

    # ------------------------------------------------------------------
    # Single Download (Unified through DownloadManager)
    # ------------------------------------------------------------------
    def _on_download_btn_click(self) -> None:
        if self._is_downloading and self._active_single_task_id:
            self.manager.cancel_task(self._active_single_task_id)
            self.status_lbl.configure(text="Cancelling download...", text_color=WARN_AMBER)
            self.download_btn.configure(state="disabled")
            return
        self._start_download()

    def _start_download(self) -> None:
        if self._is_downloading:
            self.status_lbl.configure(
                text="A download is already in progress. Use '+ Add to Queue' to queue another.",
                text_color=WARN_AMBER,
            )
            return
        url = normalize_url(self.url_var.get())
        if not is_valid_url(url):
            self.status_lbl.configure(text="Please enter a valid video URL.", text_color=DANGER_RED)
            return
        if self._is_fetching_info:
            self.status_lbl.configure(text="Still fetching video metadata, please wait...", text_color=WARN_AMBER)
            return
        if not self._has_video_info:
            self.status_lbl.configure(text="Video metadata must be loaded before downloading.", text_color=WARN_AMBER)
            return

        # Pre-validate trim range against known duration
        trim_start = self.trim_start_entry.get().strip()
        trim_end = self.trim_end_entry.get().strip()
        duration = self._current_video_info.duration_seconds if self._current_video_info else None
        try:
            parse_time_range(trim_start, trim_end, duration_seconds=duration)
        except ValueError as exc:
            self.status_lbl.configure(text=str(exc), text_color=DANGER_RED)
            self.hint_lbl.configure(text="Tip: Use MM:SS or HH:MM:SS format (e.g. 00:15 – 01:30).", text_color=WARN_AMBER)
            return

        self._save_sub_langs()
        self._save_proxy_url()
        self._last_downloaded_path = None
        self.reveal_btn.grid_remove()
        self.progress_bar.stop()
        self.progress_bar.configure(mode="determinate", progress_color=ACCENT_BLUE)
        self.progress_bar.set(0)
        self.status_lbl.configure(text="Starting download...", text_color="#60A5FA")
        self.hint_lbl.configure(text="")
        self.download_btn.configure(text="✕  Cancel", fg_color=DANGER_RED, hover_color=DANGER_HOVER)

        title = self._current_video_info.title if self._current_video_info else ""
        task = self.manager.create_task(
            url,
            title=title,
            quality=self._get_selected_quality(),
            container=self._get_selected_format(),
            cookie_browser=self._get_selected_cookie(),
            playlist_mode=bool(self.playlist_var.get()),
            download_subtitles=bool(self.subs_var.get()),
            subtitle_langs=self.config_data.get("subtitle_langs", "en"),
            trim_start=trim_start,
            trim_end=trim_end,
            filename_template_key=self.config_data.get("filename_template", "title_id"),
            download_dir=self.config_data["download_dir"],
        )
        self._active_single_task_id = task.id
        self.manager.enqueue_and_start(task)

    # ------------------------------------------------------------------
    # Queue & History
    # ------------------------------------------------------------------
    def _add_current_to_queue(self) -> None:
        url = normalize_url(self.url_var.get())
        if not is_valid_url(url):
            self.status_lbl.configure(text="Enter a valid URL to add to the queue.", text_color=WARN_AMBER)
            return
        trim_start = self.trim_start_entry.get().strip()
        trim_end = self.trim_end_entry.get().strip()
        duration = self._current_video_info.duration_seconds if (self._has_video_info and self._current_video_info) else None
        try:
            parse_time_range(trim_start, trim_end, duration_seconds=duration)
        except ValueError as exc:
            self.status_lbl.configure(text=str(exc), text_color=DANGER_RED)
            self.hint_lbl.configure(text="Tip: Use MM:SS or HH:MM:SS format (e.g. 00:15 – 01:30).", text_color=WARN_AMBER)
            return
        title = self._current_video_info.title if (self._has_video_info and self._current_video_info) else ""
        self._enqueue_urls([url], title=title, include_trim=True)
        self.status_lbl.configure(
            text="Added to queue. Manage it in the 'Queue & History' tab.",
            text_color=SUCCESS_GREEN,
        )

    def _open_batch_dialog(self) -> None:
        BatchUrlDialog(self, on_submit=self._enqueue_urls)

    def _enqueue_urls(self, urls: list[str], title: str = "", include_trim: bool = False) -> None:
        trim_start = self.trim_start_entry.get().strip() if include_trim else ""
        trim_end = self.trim_end_entry.get().strip() if include_trim else ""
        tasks = [
            self.manager.create_task(
                url,
                title=title if len(urls) == 1 else "",
                quality=self._get_selected_quality(),
                container=self._get_selected_format(),
                cookie_browser=self._get_selected_cookie(),
                playlist_mode=bool(self.playlist_var.get()) or is_playlist_url(url),
                download_subtitles=bool(self.subs_var.get()),
                subtitle_langs=self.config_data.get("subtitle_langs", "en"),
                trim_start=trim_start,
                trim_end=trim_end,
                filename_template_key=self.config_data.get("filename_template", "title_id"),
                download_dir=self.config_data["download_dir"],
            )
            for url in urls
            if is_valid_url(url)
        ]
        if tasks:
            self.manager.enqueue_many(tasks)

    def _clear_completed_queue(self) -> None:
        self.manager.clear_finished()

    def _retry_all_failed(self) -> None:
        self.manager.retry_all_failed()

    def _toggle_queue_run(self) -> None:
        if self.manager.is_queue_running():
            self.manager.stop_queue()
        else:
            self.manager.start_all_pending()

    def _refresh_queue_list(self) -> None:
        if not self.winfo_exists():
            return
        self._queue_row_widgets.clear()
        for child in self.queue_scroll.winfo_children():
            child.destroy()

        tasks = self.manager.get_tasks()
        if not tasks:
            ctk.CTkLabel(
                self.queue_scroll,
                text="Queue is empty. Use '+ Add to Queue' or '+ Batch Links' to queue downloads.",
                text_color=TEXT_MUTED,
                font=ctk.CTkFont(family="Segoe UI", size=12),
            ).grid(row=0, column=0, padx=14, pady=24)
            return

        for idx, task in enumerate(tasks):
            row = ctk.CTkFrame(
                self.queue_scroll,
                fg_color=INPUT_BG,
                border_width=1,
                border_color=BORDER_COLOR,
                corner_radius=9,
            )
            row.grid(row=idx, column=0, padx=4, pady=4, sticky="ew")
            row.grid_columnconfigure(1, weight=1)

            ctk.CTkLabel(
                row,
                text=task.platform,
                font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
                fg_color=HOVER_BG,
                text_color=TEXT_PRIMARY,
                corner_radius=6,
                padx=8,
                pady=2,
            ).grid(row=0, column=0, padx=(10, 8), pady=(8, 2), sticky="w")

            display_name = task.title or task.url
            if len(display_name) > 54:
                display_name = display_name[:51] + "..."
            ctk.CTkLabel(
                row,
                text=display_name,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                text_color=TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=1, padx=4, pady=(8, 2), sticky="ew")

            fmt_tag = f"{task.container.upper()} • {task.quality}"
            ctk.CTkLabel(
                row,
                text=fmt_tag,
                font=ctk.CTkFont(family="Segoe UI", size=10),
                text_color=TEXT_MUTED,
            ).grid(row=0, column=2, padx=(6, 8), pady=(8, 2), sticky="e")

            # Action buttons per status
            btn_col = 3
            if task.status.is_active:
                ctk.CTkButton(
                    row,
                    text="Cancel",
                    width=62,
                    height=24,
                    corner_radius=6,
                    fg_color=DANGER_RED,
                    hover_color=DANGER_HOVER,
                    font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                    command=lambda tid=task.id: self.manager.cancel_task(tid),
                ).grid(row=0, column=btn_col, rowspan=2, padx=(0, 8), pady=6)
            elif task.status in (TaskStatus.FAILED, TaskStatus.CANCELLED):
                ctk.CTkButton(
                    row,
                    text="Retry",
                    width=56,
                    height=24,
                    corner_radius=6,
                    fg_color=ACCENT_BLUE,
                    hover_color=ACCENT_HOVER,
                    font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                    command=lambda tid=task.id: self.manager.retry_task(tid),
                ).grid(row=0, column=btn_col, rowspan=2, padx=(0, 4), pady=6)
                ctk.CTkButton(
                    row,
                    text="✕",
                    width=26,
                    height=24,
                    corner_radius=6,
                    fg_color=SURFACE_BG,
                    hover_color="#7F1D1D",
                    font=ctk.CTkFont(size=11),
                    command=lambda tid=task.id: self.manager.remove_task(tid),
                ).grid(row=0, column=btn_col + 1, rowspan=2, padx=(0, 8), pady=6)
            elif task.status == TaskStatus.COMPLETED:
                ctk.CTkButton(
                    row,
                    text="Show",
                    width=56,
                    height=24,
                    corner_radius=6,
                    fg_color=SURFACE_BG,
                    hover_color=HOVER_BG,
                    border_width=1,
                    border_color=BORDER_ACCENT,
                    font=ctk.CTkFont(family="Segoe UI", size=11),
                    command=lambda p=task.saved_path: self._reveal_specific(p),
                ).grid(row=0, column=btn_col, rowspan=2, padx=(0, 4), pady=6)
                ctk.CTkButton(
                    row,
                    text="✕",
                    width=26,
                    height=24,
                    corner_radius=6,
                    fg_color=SURFACE_BG,
                    hover_color="#7F1D1D",
                    font=ctk.CTkFont(size=11),
                    command=lambda tid=task.id: self.manager.remove_task(tid),
                ).grid(row=0, column=btn_col + 1, rowspan=2, padx=(0, 8), pady=6)
            else:
                ctk.CTkButton(
                    row,
                    text="✕",
                    width=26,
                    height=24,
                    corner_radius=6,
                    fg_color=SURFACE_BG,
                    hover_color="#7F1D1D",
                    font=ctk.CTkFont(size=11),
                    command=lambda tid=task.id: self.manager.remove_task(tid),
                ).grid(row=0, column=btn_col, rowspan=2, padx=(0, 8), pady=6)

            # Row 2: Status + compact progress bar
            status_color = (
                SUCCESS_GREEN
                if task.status == TaskStatus.COMPLETED
                else DANGER_RED
                if task.status == TaskStatus.FAILED
                else WARN_AMBER
                if task.status == TaskStatus.CANCELLED
                else "#93C5FD"
            )
            status_lbl = ctk.CTkLabel(
                row,
                text=task.progress_text[:68],
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color=status_color,
                anchor="w",
            )
            status_lbl.grid(row=1, column=0, columnspan=2, padx=(10, 8), pady=(0, 7), sticky="ew")

            pbar = ctk.CTkProgressBar(
                row,
                height=5,
                width=96,
                corner_radius=3,
                fg_color=SURFACE_BG,
                progress_color=status_color,
            )
            pbar.set(task.progress)
            pbar.grid(row=1, column=2, padx=(4, 8), pady=(0, 7), sticky="e")
            self._queue_row_widgets[task.id] = (pbar, status_lbl)

    def _refresh_history_list(self) -> None:
        if not self.winfo_exists():
            return
        self._history_loaded = True
        for child in self.history_scroll.winfo_children():
            child.destroy()

        history = load_history()
        query = self.history_search_var.get().strip().lower() if hasattr(self, "history_search_var") else ""
        if query:
            history = [
                e
                for e in history
                if query in str(e.get("title", "")).lower()
                or query in str(e.get("platform", "")).lower()
                or query in str(e.get("url", "")).lower()
            ]

        if not history:
            empty_text = "No matching downloads found." if query else "No download history yet."
            ctk.CTkLabel(
                self.history_scroll,
                text=empty_text,
                text_color=TEXT_MUTED,
                font=ctk.CTkFont(family="Segoe UI", size=12),
            ).grid(row=0, column=0, padx=14, pady=24)
            return

        for idx, entry in enumerate(history[:50]):
            row = ctk.CTkFrame(
                self.history_scroll,
                fg_color=INPUT_BG,
                border_width=1,
                border_color=BORDER_COLOR,
                corner_radius=9,
            )
            row.grid(row=idx, column=0, padx=4, pady=4, sticky="ew")
            row.grid_columnconfigure(0, weight=1)

            title = str(entry.get("title") or "Video")
            if len(title) > 52:
                title = title[:49] + "..."
            meta_parts = [
                str(entry.get("platform", "Web")),
                str(entry.get("format", "MP4")),
            ]
            size_str = format_filesize(entry.get("filesize_bytes"))
            if size_str:
                meta_parts.append(size_str)
            if entry.get("timestamp"):
                meta_parts.append(str(entry["timestamp"]))

            ctk.CTkLabel(
                row,
                text=title,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                text_color=TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=0, padx=12, pady=(8, 0), sticky="ew")

            ctk.CTkLabel(
                row,
                text=" • ".join(meta_parts),
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color=TEXT_MUTED,
                anchor="w",
            ).grid(row=1, column=0, padx=12, pady=(0, 8), sticky="ew")

            path = str(entry.get("path", ""))
            url = str(entry.get("url", ""))
            entry_id = str(entry.get("id", ""))

            ctk.CTkButton(
                row,
                text="Show",
                width=60,
                height=28,
                corner_radius=7,
                fg_color=SURFACE_BG,
                hover_color=HOVER_BG,
                border_width=1,
                border_color=BORDER_ACCENT,
                font=ctk.CTkFont(family="Segoe UI", size=11),
                command=lambda p=path: self._reveal_specific(p),
            ).grid(row=0, column=1, rowspan=2, padx=(0, 5), pady=8)

            ctk.CTkButton(
                row,
                text="Reload",
                width=62,
                height=28,
                corner_radius=7,
                fg_color=ACCENT_BLUE,
                hover_color=ACCENT_HOVER,
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                command=lambda u=url: self._reload_from_history(u),
            ).grid(row=0, column=2, rowspan=2, padx=(0, 5), pady=8)

            ctk.CTkButton(
                row,
                text="✕",
                width=28,
                height=28,
                corner_radius=7,
                fg_color=SURFACE_BG,
                hover_color="#7F1D1D",
                font=ctk.CTkFont(size=11),
                command=lambda eid=entry_id: self._delete_history_item(eid),
            ).grid(row=0, column=3, rowspan=2, padx=(0, 10), pady=8)

    def _reveal_specific(self, path: str) -> None:
        if path and os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            self._open_download_folder()

    def _reload_from_history(self, url: str) -> None:
        if url:
            self._switch_tab("download")
            self.set_url(url)

    def _delete_history_item(self, entry_id: str) -> None:
        if entry_id:
            delete_history(entry_id)
            self._refresh_history_list()

    def _clear_all_history(self) -> None:
        clear_history()
        self._refresh_history_list()

    def refresh_from_clipboard_if_idle(self) -> None:
        if self._is_downloading or self._is_fetching_info:
            return
        try:
            clip = normalize_url(pyperclip.paste() or "")
        except Exception:
            clip = ""
        if is_valid_url(clip) and clip != normalize_url(self.url_var.get()):
            self.set_url(clip)

    def _handle_close(self) -> None:
        if self.config_data.get("minimize_to_tray", True):
            if self.manager.has_active_downloads() and self.on_notify:
                self.on_notify(
                    "Running in Background",
                    "Downloads continue in the system tray. Press Ctrl+Alt+D to reopen.",
                )
            self._hide_smooth()
            return

        if self.manager.has_active_downloads():
            self.manager.cancel_all()
        if self.on_close_callback:
            self.on_close_callback()
        self.destroy()
