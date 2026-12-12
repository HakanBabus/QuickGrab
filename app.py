from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
from logging.handlers import RotatingFileHandler
import os
import queue
import socket
import sys
import threading
import time
from typing import Any

import customtkinter as ctk
from PIL import Image, ImageChops, ImageDraw
import pyperclip
import pystray

from config import (
    APP_NAME,
    APP_VERSION,
    HISTORY_PATH,
    ICON_PATH,
    IPC_PATH,
    IS_FROZEN,
    LOG_PATH,
    QUEUE_PATH,
    detect_platform,
    is_valid_url,
    load_config,
    normalize_url,
    save_config,
)
from core.ipc import PREFERRED_IPC_PORT, SingleInstanceServer
from core.manager import DownloadManager
from core.models import DownloadTask
from downloader import update_yt_dlp
from ui import DownloaderWindow
from updater import UpdateInfo, apply_update, check_for_updates, spawn_restarted_app

_log_handler = RotatingFileHandler(
    str(LOG_PATH),
    maxBytes=1_500_000,
    backupCount=3,
    encoding="utf-8",
)
logging.basicConfig(
    handlers=[_log_handler],
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
_logger = logging.getLogger("quickgrab.app")

SINGLE_INSTANCE_PORT = PREFERRED_IPC_PORT
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
VK_D = 0x44
HOTKEY_ID_CTRL_ALT = 1
HOTKEY_ID_ALT_SHIFT = 2


def _install_global_exception_hooks() -> None:
    def _sys_hook(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        _logger.critical("Unhandled exception", exc_info=(exc_type, exc_value, exc_tb))

    def _thread_hook(args: threading.ExceptHookArgs) -> None:
        if args.exc_type is SystemExit:
            return
        _logger.error(
            "Unhandled exception in thread '%s'",
            getattr(args.thread, "name", "unknown"),
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = _sys_hook
    threading.excepthook = _thread_hook


def _build_diagonal_gradient(size: int) -> Image.Image:
    """Fast C-accelerated diagonal indigo -> royal blue -> cyan gradient."""
    grad_x = Image.linear_gradient("L").resize((size, size), Image.Resampling.BILINEAR)
    grad_y = grad_x.rotate(90, expand=False)
    diag = ImageChops.blend(grad_x, grad_y, 0.5)

    c1 = (79, 70, 229)   # #4F46E5 Indigo
    c2 = (37, 99, 235)   # #2563EB Royal Blue
    c3 = (6, 182, 212)   # #06B6D4 Cyan

    r_lut: list[int] = []
    g_lut: list[int] = []
    b_lut: list[int] = []
    for i in range(256):
        t = i / 255.0
        if t < 0.5:
            u = t * 2.0
            r_lut.append(int(c1[0] + (c2[0] - c1[0]) * u))
            g_lut.append(int(c1[1] + (c2[1] - c1[1]) * u))
            b_lut.append(int(c1[2] + (c2[2] - c1[2]) * u))
        else:
            u = (t - 0.5) * 2.0
            r_lut.append(int(c2[0] + (c3[0] - c2[0]) * u))
            g_lut.append(int(c2[1] + (c3[1] - c2[1]) * u))
            b_lut.append(int(c2[2] + (c3[2] - c2[2]) * u))

    r = diag.point(r_lut)
    g = diag.point(g_lut)
    b = diag.point(b_lut)
    a = Image.new("L", (size, size), 255)
    return Image.merge("RGBA", (r, g, b, a))


def create_app_icon_image(size: int = 256) -> Image.Image:
    """Render a crisp, supersampled gradient squircle download icon."""
    hi = max(512, size * 2)
    img = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    grad = _build_diagonal_gradient(hi)

    margin = int(hi * 0.055)
    radius = int(hi * 0.24)
    mask = Image.new("L", (hi, hi), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle(
        [margin, margin, hi - margin, hi - margin],
        radius=radius,
        fill=255,
    )
    img.paste(grad, (0, 0), mask)

    overlay = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    ov_draw.ellipse(
        [-int(hi * 0.15), -int(hi * 0.35), int(hi * 1.15), int(hi * 0.52)],
        fill=(255, 255, 255, 34),
    )
    ov_draw.rounded_rectangle(
        [margin + 4, margin + 4, hi - margin - 4, hi - margin - 4],
        radius=max(1, radius - 4),
        outline=(255, 255, 255, 55),
        width=max(2, int(hi * 0.012)),
    )
    img = Image.alpha_composite(
        img, Image.composite(overlay, Image.new("RGBA", (hi, hi), (0, 0, 0, 0)), mask)
    )

    cx = hi // 2
    stroke = max(4, int(hi * 0.095))
    shaft_top = int(hi * 0.22)
    shaft_bot = int(hi * 0.58)
    head_half = int(hi * 0.19)
    head_y = int(hi * 0.45)
    tip_y = int(hi * 0.64)

    tray_left = int(hi * 0.23)
    tray_right = int(hi * 0.77)
    tray_top = int(hi * 0.62)
    tray_bot = int(hi * 0.77)

    def _draw_glyph(layer: ImageDraw.ImageDraw, dx: int, dy: int, color: tuple[int, int, int, int]) -> None:
        r_cap = stroke // 2
        layer.line([(cx + dx, shaft_top + dy), (cx + dx, shaft_bot + dy)], fill=color, width=stroke)
        layer.ellipse([cx + dx - r_cap, shaft_top + dy - r_cap, cx + dx + r_cap, shaft_top + dy + r_cap], fill=color)
        layer.line([(cx - head_half + dx, head_y + dy), (cx + dx, tip_y + dy)], fill=color, width=stroke)
        layer.line([(cx + head_half + dx, head_y + dy), (cx + dx, tip_y + dy)], fill=color, width=stroke)
        for px_c, py_c in (
            (cx - head_half + dx, head_y + dy),
            (cx + head_half + dx, head_y + dy),
            (cx + dx, tip_y + dy),
        ):
            layer.ellipse([px_c - r_cap, py_c - r_cap, px_c + r_cap, py_c + r_cap], fill=color)
        layer.line([(tray_left + dx, tray_top + dy), (tray_left + dx, tray_bot + dy)], fill=color, width=stroke)
        layer.line([(tray_left + dx, tray_bot + dy), (tray_right + dx, tray_bot + dy)], fill=color, width=stroke)
        layer.line([(tray_right + dx, tray_top + dy), (tray_right + dx, tray_bot + dy)], fill=color, width=stroke)
        for px_c, py_c in (
            (tray_left + dx, tray_top + dy),
            (tray_left + dx, tray_bot + dy),
            (tray_right + dx, tray_bot + dy),
            (tray_right + dx, tray_top + dy),
        ):
            layer.ellipse([px_c - r_cap, py_c - r_cap, px_c + r_cap, py_c + r_cap], fill=color)

    glyph_layer = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(glyph_layer)
    shadow_off = max(2, int(hi * 0.02))
    _draw_glyph(g_draw, 0, shadow_off, (15, 23, 42, 75))
    _draw_glyph(g_draw, 0, 0, (255, 255, 255, 255))
    img = Image.alpha_composite(img, glyph_layer)

    if hi != size:
        img = img.resize((size, size), Image.Resampling.LANCZOS)
    return img


def ensure_icon_file(force: bool = False) -> Image.Image:
    if not force and ICON_PATH.exists():
        try:
            with Image.open(ICON_PATH) as existing:
                return existing.convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS)
        except Exception:
            pass

    img = create_app_icon_image(256)
    try:
        img.save(
            ICON_PATH,
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
    except Exception:
        pass
    return img


def try_signal_existing_instance() -> socket.socket | None:
    """Legacy single-instance socket helper kept for compatibility and isolated tests."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(("127.0.0.1", SINGLE_INSTANCE_PORT))
        sock.listen(5)
        return sock
    except OSError:
        sock.close()
        try:
            client = socket.create_connection(("127.0.0.1", SINGLE_INSTANCE_PORT), timeout=1.5)
            client.sendall(b"OPEN")
            client.close()
        except OSError:
            pass
        return None


class QuickGrabApp:
    def __init__(
        self,
        ipc_server: SingleInstanceServer,
        start_minimized: bool = False,
        initial_url: str = "",
        restarted: bool = False,
    ) -> None:
        self.ipc_server = ipc_server
        self.start_minimized = start_minimized and not restarted
        self.initial_url = initial_url
        self.restarted = restarted
        self.config: dict[str, Any] = load_config()
        self.icon_image = ensure_icon_file()
        self.popup: DownloaderWindow | None = None
        self.stop_event = threading.Event()
        self.ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._hotkey_thread_id: int | None = None
        self._last_open_ts: float = 0.0
        self._clipboard_resync_event = threading.Event()
        self.hotkey_status: dict[str, bool] = {"Ctrl+Alt+D": False, "Alt+Shift+D": False}
        self.pending_update: UpdateInfo | None = None

        self.manager = DownloadManager(
            config=self.config,
            queue_path=QUEUE_PATH,
            history_path=HISTORY_PATH,
        )
        self.manager.subscribe(self._on_manager_event)

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.root = ctk.CTk()
        self.root.withdraw()
        self.root.report_callback_exception = self._report_tk_exception
        if ICON_PATH.exists():
            try:
                self.root.iconbitmap(str(ICON_PATH))
                self.root.after(250, lambda: self.root.iconbitmap(str(ICON_PATH)))
            except Exception:
                pass

        self.tray_icon = pystray.Icon(
            APP_NAME,
            self.icon_image,
            self._tray_tooltip(),
            menu=self._build_tray_menu(),
        )

    def _report_tk_exception(self, exc, val, tb) -> None:
        _logger.error("Tkinter callback exception", exc_info=(exc, val, tb))

    def _tray_tooltip(self) -> str:
        active = self.manager.active_count()
        if active > 0:
            suffix = "download" if active == 1 else "downloads"
            return f"QuickGrab v{APP_VERSION} • {active} active {suffix}"
        return f"QuickGrab v{APP_VERSION} (Ctrl+Alt+D / Alt+Shift+D)"

    def _on_manager_event(self, event: str, payload: Any) -> None:
        if event in ("task_added", "task_completed", "task_failed", "task_cancelled", "queue_changed"):
            try:
                self.tray_icon.title = self._tray_tooltip()
            except Exception:
                pass

        if event == "task_completed" and isinstance(payload, DownloadTask):
            filename = os.path.basename(payload.saved_path) if payload.saved_path else (payload.title or "Download")
            self.notify("Download Completed", filename)
        elif event == "task_failed" and isinstance(payload, DownloadTask):
            self.notify("Download Failed", payload.error_message or "Could not download video.")
        elif event == "queue_drained":
            self.notify("Queue Finished", "All queued downloads have been processed.")

    def _build_tray_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(
                "Open QuickGrab (Ctrl+Alt+D)",
                lambda _icon, _item: self.ui_queue.put(("open", "")),
                default=True,
            ),
            pystray.MenuItem(
                "Auto Clipboard Monitor",
                self._toggle_auto_clipboard,
                checked=lambda _item: bool(self.config.get("auto_clipboard", False)),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Open Downloads Folder",
                lambda _icon, _item: self._open_folder(),
            ),
            pystray.MenuItem(
                "Update yt-dlp",
                lambda _icon, _item: threading.Thread(target=self._run_update, daemon=True).start(),
            ),
            pystray.MenuItem(
                "Check for App Updates",
                lambda _icon, _item: threading.Thread(target=self._run_app_update, daemon=True).start(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Quit QuickGrab",
                lambda _icon, _item: self.ui_queue.put(("shutdown", None)),
            ),
        )

    def _poll_ui_queue(self) -> None:
        while not self.ui_queue.empty():
            try:
                action, payload = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            if action == "open":
                self.open_popup(payload or "")
            elif action == "sync_config":
                if self.popup is not None and self.popup.winfo_exists():
                    self.popup.sync_from_config()
            elif action == "update_available":
                self.pending_update = payload
                if self.popup is not None and self.popup.winfo_exists():
                    self.popup.show_update_banner(payload)
            elif action == "hotkey_status":
                if self.popup is not None and self.popup.winfo_exists():
                    self.popup.update_hotkey_status(self.hotkey_status)
            elif action == "shutdown":
                self.shutdown()
                return
            elif action == "restart":
                self.restart()
                return
        if not self.stop_event.is_set():
            self.root.after(80, self._poll_ui_queue)

    def notify(self, title: str, message: str) -> None:
        try:
            self.tray_icon.notify(message, title)
        except Exception:
            pass

    def _create_popup(self, initial_url: str, show_on_init: bool) -> DownloaderWindow:
        win = DownloaderWindow(
            master=self.root,
            config=self.config,
            manager=self.manager,
            initial_url=initial_url,
            on_notify=self.notify,
            on_config_changed=self._on_ui_config_changed,
            on_close_callback=self._on_popup_closed,
            on_request_restart=lambda: self.ui_queue.put(("restart", None)),
            show_on_init=show_on_init,
            icon_image=self.icon_image,
            hotkey_status=self.hotkey_status,
        )
        if self.pending_update and self.pending_update.available:
            win.show_update_banner(self.pending_update)
        return win

    def _prewarm_popup(self) -> None:
        if self.stop_event.is_set() or (self.popup is not None and self.popup.winfo_exists()):
            return
        try:
            self.popup = self._create_popup(initial_url="", show_on_init=False)
            _logger.info("Pre-warmed DownloaderWindow in background")
        except Exception:
            _logger.exception("Failed to pre-warm DownloaderWindow")

    def open_popup(self, initial_url: str = "") -> None:
        now = time.monotonic()
        if not initial_url and (now - self._last_open_ts) < 0.25:
            return
        self._last_open_ts = now
        _logger.info("open_popup called (initial_url=%r)", initial_url)
        try:
            if self.popup is not None and self.popup.winfo_exists():
                self.popup.present(initial_url=initial_url)
                return
            self.popup = self._create_popup(initial_url=initial_url, show_on_init=True)
        except Exception:
            _logger.exception("Failed to open DownloaderWindow")

    def _on_ui_config_changed(self) -> None:
        self._clipboard_resync_event.set()
        self.manager.set_max_concurrent(int(self.config.get("max_concurrent_downloads", 2)))
        try:
            self.tray_icon.update_menu()
        except Exception:
            pass

    def _on_popup_closed(self) -> None:
        self.popup = None

    def _toggle_auto_clipboard(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        new_val = not bool(self.config.get("auto_clipboard", False))
        self.config["auto_clipboard"] = new_val
        save_config(self.config)
        self._clipboard_resync_event.set()
        self.tray_icon.update_menu()
        if self.popup is not None and self.popup.winfo_exists():
            self.ui_queue.put(("sync_config", None))
        state_text = "enabled" if new_val else "disabled"
        self.notify("Auto Clipboard Monitor", f"Clipboard monitoring {state_text}.")

    def _open_folder(self) -> None:
        try:
            os.makedirs(self.config["download_dir"], exist_ok=True)
            os.startfile(self.config["download_dir"])
        except OSError as exc:
            _logger.warning("Could not open download folder: %s", exc)
            self.notify("Folder Error", f"Could not open download folder: {exc}")

    def _run_update(self) -> None:
        self.notify("QuickGrab", "Updating yt-dlp...")
        ok, msg = update_yt_dlp()
        self.notify("yt-dlp Update" if ok else "Update Error", msg)

    def _run_app_update(self) -> None:
        self.notify("QuickGrab", "Checking for QuickGrab updates...")
        ok, msg, needs_restart = apply_update()
        self.notify("QuickGrab Update" if ok else "Update Error", msg)
        if ok and needs_restart:
            self.ui_queue.put(("restart", None))

    def _startup_update_check(self) -> None:
        time.sleep(4.0)
        if self.stop_event.is_set() or not self.config.get("auto_check_updates", True):
            return
        try:
            info = check_for_updates()
            if info.available:
                self.notify("QuickGrab Update Available", info.message)
                self.ui_queue.put(("update_available", info))
        except Exception:
            _logger.debug("Startup update check failed", exc_info=True)

    def _hotkey_listener(self) -> None:
        if os.name != "nt":
            return
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        user32.RegisterHotKey.argtypes = [ctypes.wintypes.HWND, ctypes.c_int, ctypes.wintypes.UINT, ctypes.wintypes.UINT]
        user32.RegisterHotKey.restype = ctypes.wintypes.BOOL
        user32.UnregisterHotKey.argtypes = [ctypes.wintypes.HWND, ctypes.c_int]
        user32.UnregisterHotKey.restype = ctypes.wintypes.BOOL
        user32.GetMessageW.argtypes = [
            ctypes.POINTER(ctypes.wintypes.MSG),
            ctypes.wintypes.HWND,
            ctypes.wintypes.UINT,
            ctypes.wintypes.UINT,
        ]
        user32.GetMessageW.restype = ctypes.wintypes.BOOL
        user32.TranslateMessage.argtypes = [ctypes.POINTER(ctypes.wintypes.MSG)]
        user32.TranslateMessage.restype = ctypes.wintypes.BOOL
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(ctypes.wintypes.MSG)]
        user32.DispatchMessageW.restype = ctypes.c_ssize_t
        kernel32.GetCurrentThreadId.argtypes = []
        kernel32.GetCurrentThreadId.restype = ctypes.wintypes.DWORD

        self._hotkey_thread_id = int(kernel32.GetCurrentThreadId())
        reg1 = bool(user32.RegisterHotKey(None, HOTKEY_ID_CTRL_ALT, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_D))
        reg2 = bool(user32.RegisterHotKey(None, HOTKEY_ID_ALT_SHIFT, MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, VK_D))
        self.hotkey_status = {"Ctrl+Alt+D": reg1, "Alt+Shift+D": reg2}
        self.ui_queue.put(("hotkey_status", None))
        _logger.info("Hotkeys registered: Ctrl+Alt+D=%s, Alt+Shift+D=%s", reg1, reg2)
        if not reg1 and not reg2:
            self.notify(
                "Global Hotkeys Unavailable",
                "Ctrl+Alt+D and Alt+Shift+D are already in use by another app. Open QuickGrab from the system tray.",
            )
            return
        try:
            msg = ctypes.wintypes.MSG()
            while not self.stop_event.is_set():
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                if msg.message == WM_HOTKEY and msg.wParam in (HOTKEY_ID_CTRL_ALT, HOTKEY_ID_ALT_SHIFT):
                    _logger.info("Hotkey triggered (id=%s)", msg.wParam)
                    self.ui_queue.put(("open", ""))
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            _logger.exception("Hotkey listener error")
        finally:
            if reg1:
                user32.UnregisterHotKey(None, HOTKEY_ID_CTRL_ALT)
            if reg2:
                user32.UnregisterHotKey(None, HOTKEY_ID_ALT_SHIFT)

    def _clipboard_watcher(self) -> None:
        def _safe_paste() -> str:
            try:
                raw = pyperclip.paste() or ""
                if len(raw) > 4096:
                    return ""
                return normalize_url(raw)
            except Exception:
                return ""

        last_clip = _safe_paste()
        while not self.stop_event.is_set():
            time.sleep(0.8)
            if self._clipboard_resync_event.is_set():
                self._clipboard_resync_event.clear()
                last_clip = _safe_paste()
                continue
            if not self.config.get("auto_clipboard", False):
                continue

            current = _safe_paste()
            if current and current != last_clip:
                last_clip = current
                if detect_platform(current):
                    self.ui_queue.put(("open", current))

    def run(self) -> None:
        self.tray_icon.run_detached()

        self.ipc_server.start_listening(lambda url: self.ui_queue.put(("open", url)))
        threading.Thread(target=self._hotkey_listener, name="qg-hotkey", daemon=True).start()
        threading.Thread(target=self._clipboard_watcher, name="qg-clipboard", daemon=True).start()
        threading.Thread(target=self._startup_update_check, name="qg-update-check", daemon=True).start()

        self.root.after(80, self._poll_ui_queue)
        if self.start_minimized and not self.initial_url:
            self.root.after(150, self._prewarm_popup)
            self.notify(f"QuickGrab v{APP_VERSION} Ready", "Press Ctrl+Alt+D or Alt+Shift+D anytime to open.")
        else:
            self.root.after(40, lambda: self.open_popup(self.initial_url))
            if self.restarted:
                self.notify("QuickGrab Updated", f"QuickGrab v{APP_VERSION} has been updated and restarted.")
        self.root.mainloop()

    def restart(self) -> None:
        self.shutdown()
        try:
            spawn_restarted_app()
        except Exception:
            _logger.exception("Failed to restart QuickGrab")

    def shutdown(self) -> None:
        if self.stop_event.is_set():
            return
        self.stop_event.set()
        if self._hotkey_thread_id and os.name == "nt":
            try:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.PostThreadMessageW.argtypes = [
                    ctypes.wintypes.DWORD,
                    ctypes.wintypes.UINT,
                    ctypes.wintypes.WPARAM,
                    ctypes.wintypes.LPARAM,
                ]
                user32.PostThreadMessageW.restype = ctypes.wintypes.BOOL
                user32.PostThreadMessageW(self._hotkey_thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
        try:
            self.manager.shutdown(wait=False)
        except Exception:
            _logger.exception("Error shutting down DownloadManager")
        try:
            self.ipc_server.close()
        except Exception:
            pass
        try:
            self.tray_icon.stop()
        except Exception:
            pass
        try:
            if self.popup is not None and self.popup.winfo_exists():
                self.popup.destroy()
        except Exception:
            pass
        self.root.quit()


def _set_windows_app_id() -> None:
    if os.name != "nt":
        return
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.wintypes.LPCWSTR]
        shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
        shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)
    except Exception:
        pass


def _parse_cli_args(argv: list[str]) -> tuple[bool, str, bool]:
    start_minimized = False
    restarted = False
    initial_url = ""
    for arg in argv:
        if arg in ("--minimized", "--background"):
            start_minimized = True
        elif arg == "--restarted":
            restarted = True
        elif not arg.startswith("-"):
            candidate = normalize_url(arg)
            if is_valid_url(candidate):
                initial_url = candidate
    return start_minimized, initial_url, restarted


def _detach_from_parent_console() -> None:
    """Release inherited console/pipe stdio handles in frozen GUI builds so caller terminals exit cleanly."""
    if not IS_FROZEN or os.name != "nt":
        return
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.FreeConsole.argtypes = []
        kernel32.FreeConsole.restype = ctypes.wintypes.BOOL
        kernel32.GetStdHandle.argtypes = [ctypes.wintypes.DWORD]
        kernel32.GetStdHandle.restype = ctypes.wintypes.HANDLE
        kernel32.SetStdHandle.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.HANDLE]
        kernel32.SetStdHandle.restype = ctypes.wintypes.BOOL
        kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
        kernel32.CloseHandle.restype = ctypes.wintypes.BOOL

        kernel32.FreeConsole()

        invalid_handle = ctypes.c_void_p(-1).value
        closed: set[int] = set()
        for std_id in (-10, -11, -12):
            handle = kernel32.GetStdHandle(std_id & 0xFFFFFFFF)
            if handle and handle != invalid_handle and handle not in closed:
                kernel32.SetStdHandle(std_id & 0xFFFFFFFF, None)
                kernel32.CloseHandle(handle)
                closed.add(handle)
    except Exception:
        pass


def main() -> None:
    _detach_from_parent_console()
    _install_global_exception_hooks()
    _set_windows_app_id()
    start_minimized, initial_url, restarted = _parse_cli_args(sys.argv[1:])

    ipc = SingleInstanceServer(ipc_path=IPC_PATH, preferred_port=SINGLE_INSTANCE_PORT)
    wait_seconds = 5.0 if restarted else 0.0
    if not ipc.acquire(forward_url=initial_url, wait_seconds=wait_seconds):
        _logger.info("Signaled existing instance to open (url=%r).", initial_url)
        sys.exit(0)

    try:
        app = QuickGrabApp(
            ipc,
            start_minimized=start_minimized,
            initial_url=initial_url,
            restarted=restarted,
        )
        app.run()
    except Exception:
        _logger.exception("Fatal error in QuickGrabApp")
        ipc.close()
        raise


if __name__ == "__main__":
    main()
