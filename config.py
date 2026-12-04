from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any

from core.storage import (
    append_history_file,
    clear_history_file,
    delete_history_entry,
    load_config_file,
    load_history_file,
    load_queue_file,
    save_config_file,
    save_queue_file,
    write_json_atomic as _write_json_atomic,
)
from core.validators import (
    SUPPORTED_PLATFORMS,
    detect_platform,
    detect_platform_info,
    is_playlist_url,
    is_valid_url,
    normalize_url,
)

APP_NAME = "QuickGrab"
APP_VERSION = "2.0.3"
GITHUB_REPO = "HakanBabus/QuickGrab"
ENABLE_BROWSER_COOKIES = False

IS_FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent

if IS_FROZEN:
    _local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    DATA_DIR = _local_app_data / APP_NAME
    DATA_DIR.mkdir(parents=True, exist_ok=True)
else:
    DATA_DIR = APP_DIR

CONFIG_PATH = DATA_DIR / "config.json"
HISTORY_PATH = DATA_DIR / "history.json"
QUEUE_PATH = DATA_DIR / "queue.json"
IPC_PATH = DATA_DIR / "ipc.json"
LOG_PATH = DATA_DIR / "quickgrab.log"
ICON_PATH = (APP_DIR / "app_icon.ico") if (APP_DIR / "app_icon.ico").exists() else (DATA_DIR / "app_icon.ico")

DEFAULT_DOWNLOAD_DIR = str(Path.home() / "Downloads" / "VideoDownloader")

DEFAULT_CONFIG: dict[str, Any] = {
    "schema_version": 2,
    "download_dir": DEFAULT_DOWNLOAD_DIR,
    "default_quality": "best",
    "default_format": "mp4",
    "auto_clipboard": False,
    "cookie_browser": "none",
    "download_subtitles": False,
    "subtitle_langs": "en",
    "playlist_mode": False,
    "filename_template": "title_id",
    "max_concurrent_downloads": 2,
    "concurrent_fragments": 4,
    "rate_limit": "",
    "proxy_url": "",
    "embed_metadata": True,
    "embed_thumbnail": False,
    "minimize_to_tray": True,
    "auto_check_updates": True,
}

FILENAME_TEMPLATES: dict[str, tuple[str, str]] = {
    "title_id": ("Title [ID]", "%(title).120B [%(id)s].%(ext)s"),
    "uploader_title": ("Channel - Title [ID]", "%(uploader).40B - %(title).100B [%(id)s].%(ext)s"),
    "title_only": ("Title Only", "%(title).140B.%(ext)s"),
}

RATE_LIMIT_OPTIONS: list[tuple[str, str]] = [
    ("", "Unlimited"),
    ("1M", "1 MB/s"),
    ("2M", "2 MB/s"),
    ("5M", "5 MB/s"),
    ("10M", "10 MB/s"),
    ("25M", "25 MB/s"),
]


def load_config() -> dict[str, Any]:
    return load_config_file(CONFIG_PATH, DEFAULT_CONFIG)


def save_config(config: dict[str, Any]) -> None:
    save_config_file(CONFIG_PATH, config, DEFAULT_CONFIG)


def load_history() -> list[dict[str, Any]]:
    return load_history_file(HISTORY_PATH)


def append_history(entry: dict[str, Any], limit: int = 200) -> dict[str, Any]:
    return append_history_file(HISTORY_PATH, entry, limit=limit)


def delete_history(entry_id: str) -> bool:
    return delete_history_entry(HISTORY_PATH, entry_id)


def clear_history() -> None:
    clear_history_file(HISTORY_PATH)


def load_saved_queue():
    return load_queue_file(QUEUE_PATH)


def save_queue(tasks) -> None:
    save_queue_file(QUEUE_PATH, tasks)


__all__ = [
    "APP_DIR",
    "APP_NAME",
    "APP_VERSION",
    "CONFIG_PATH",
    "DATA_DIR",
    "DEFAULT_CONFIG",
    "DEFAULT_DOWNLOAD_DIR",
    "ENABLE_BROWSER_COOKIES",
    "FILENAME_TEMPLATES",
    "GITHUB_REPO",
    "HISTORY_PATH",
    "ICON_PATH",
    "IPC_PATH",
    "IS_FROZEN",
    "LOG_PATH",
    "QUEUE_PATH",
    "RATE_LIMIT_OPTIONS",
    "SUPPORTED_PLATFORMS",
    "_write_json_atomic",
    "append_history",
    "clear_history",
    "delete_history",
    "detect_platform",
    "detect_platform_info",
    "is_playlist_url",
    "is_valid_url",
    "load_config",
    "load_history",
    "load_saved_queue",
    "normalize_url",
    "save_config",
    "save_queue",
]
