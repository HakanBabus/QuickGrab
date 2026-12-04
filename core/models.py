from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any
import uuid


class TaskStatus(str, Enum):
    PENDING = "pending"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def display_label(self) -> str:
        return {
            TaskStatus.PENDING: "Queued",
            TaskStatus.DOWNLOADING: "Downloading...",
            TaskStatus.PROCESSING: "Processing...",
            TaskStatus.COMPLETED: "Completed",
            TaskStatus.FAILED: "Failed",
            TaskStatus.CANCELLED: "Cancelled",
        }[self]

    @property
    def is_terminal(self) -> bool:
        return self in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED)

    @property
    def is_active(self) -> bool:
        return self in (TaskStatus.DOWNLOADING, TaskStatus.PROCESSING)


@dataclass
class VideoInfo:
    title: str
    uploader: str
    duration_text: str
    available_heights: list[int]
    thumbnail_url: str | None = None
    is_playlist: bool = False
    playlist_count: int = 0
    extractor: str = ""
    duration_seconds: float | None = None
    webpage_url: str = ""
    filesize_approx: int | None = None
    has_subtitles: bool = False


@dataclass
class DownloadProgress:
    task_id: str
    fraction: float
    status_text: str
    speed_text: str = ""
    eta_text: str = ""
    downloaded_bytes: int = 0
    total_bytes: int = 0
    stage: str = "downloading"


@dataclass
class DownloadTask:
    url: str
    platform: str
    quality: str = "best"
    container: str = "mp4"
    cookie_browser: str = "none"
    playlist_mode: bool = False
    download_subtitles: bool = False
    subtitle_langs: str = "en"
    trim_start: str = ""
    trim_end: str = ""
    filename_template_key: str = "title_id"
    download_dir: str = ""
    rate_limit: str = ""
    proxy_url: str = ""
    concurrent_fragments: int = 4
    embed_metadata: bool = True
    embed_thumbnail: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    title: str = ""
    status: TaskStatus = TaskStatus.PENDING
    progress: float = 0.0
    progress_text: str = "Queued"
    saved_path: str = ""
    error_message: str = ""
    error_hint: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "url": self.url,
            "platform": self.platform,
            "title": self.title,
            "quality": self.quality,
            "container": self.container,
            "cookie_browser": self.cookie_browser,
            "playlist_mode": self.playlist_mode,
            "download_subtitles": self.download_subtitles,
            "subtitle_langs": self.subtitle_langs,
            "trim_start": self.trim_start,
            "trim_end": self.trim_end,
            "filename_template_key": self.filename_template_key,
            "download_dir": self.download_dir,
            "rate_limit": self.rate_limit,
            "proxy_url": self.proxy_url,
            "concurrent_fragments": self.concurrent_fragments,
            "embed_metadata": self.embed_metadata,
            "embed_thumbnail": self.embed_thumbnail,
            "status": self.status.value,
            "progress": self.progress,
            "progress_text": self.progress_text,
            "saved_path": self.saved_path,
            "error_message": self.error_message,
            "error_hint": self.error_hint,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DownloadTask | None:
        if not isinstance(data, dict):
            return None
        url = str(data.get("url") or "").strip()
        if not url:
            return None
        raw_status = str(data.get("status") or TaskStatus.PENDING.value)
        try:
            status = TaskStatus(raw_status)
        except ValueError:
            status = TaskStatus.PENDING

        progress = 0.0
        try:
            progress = min(max(float(data.get("progress", 0.0)), 0.0), 1.0)
        except (TypeError, ValueError):
            progress = 0.0

        # Recover tasks that were mid-flight when the app exited or crashed
        progress_text = str(data.get("progress_text") or status.display_label)
        if status.is_active:
            status = TaskStatus.PENDING
            progress = 0.0
            progress_text = "Ready to resume"

        try:
            conc_frags = max(1, min(8, int(data.get("concurrent_fragments", 4))))
        except (TypeError, ValueError):
            conc_frags = 4

        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:10]),
            url=url,
            platform=str(data.get("platform") or "Web"),
            title=str(data.get("title") or ""),
            quality=str(data.get("quality") or "best"),
            container=str(data.get("container") or "mp4"),
            cookie_browser=str(data.get("cookie_browser") or "none"),
            playlist_mode=bool(data.get("playlist_mode", False)),
            download_subtitles=bool(data.get("download_subtitles", False)),
            subtitle_langs=str(data.get("subtitle_langs") or "tr,en"),
            trim_start=str(data.get("trim_start") or ""),
            trim_end=str(data.get("trim_end") or ""),
            filename_template_key=str(data.get("filename_template_key") or "title_id"),
            download_dir=str(data.get("download_dir") or ""),
            rate_limit=str(data.get("rate_limit") or ""),
            proxy_url=str(data.get("proxy_url") or ""),
            concurrent_fragments=conc_frags,
            embed_metadata=bool(data.get("embed_metadata", True)),
            embed_thumbnail=bool(data.get("embed_thumbnail", False)),
            status=status,
            progress=progress,
            progress_text=progress_text,
            saved_path=str(data.get("saved_path") or ""),
            error_message=str(data.get("error_message") or ""),
            error_hint=str(data.get("error_hint") or ""),
            created_at=str(data.get("created_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )


@dataclass
class HistoryEntry:
    id: str
    title: str
    url: str
    platform: str
    format: str
    quality: str
    path: str
    timestamp: str
    filesize_bytes: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "url": self.url,
            "platform": self.platform,
            "format": self.format,
            "quality": self.quality,
            "path": self.path,
            "timestamp": self.timestamp,
            "filesize_bytes": self.filesize_bytes,
        }


def format_filesize(size_bytes: int | float | None) -> str:
    if not size_bytes or size_bytes <= 0:
        return ""
    units = ("B", "KB", "MB", "GB", "TB")
    val = float(size_bytes)
    for unit in units:
        if val < 1024.0 or unit == units[-1]:
            return f"{val:.0f} {unit}" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return ""
