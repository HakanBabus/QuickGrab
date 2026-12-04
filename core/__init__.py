"""QuickGrab core foundation package."""

from core.errors import ClassifiedError, ErrorCategory, FFmpegMissingError, classify_error
from core.models import (
    DownloadProgress,
    DownloadTask,
    HistoryEntry,
    TaskStatus,
    VideoInfo,
)

__all__ = [
    "ClassifiedError",
    "DownloadProgress",
    "DownloadTask",
    "ErrorCategory",
    "FFmpegMissingError",
    "HistoryEntry",
    "TaskStatus",
    "VideoInfo",
    "classify_error",
]
