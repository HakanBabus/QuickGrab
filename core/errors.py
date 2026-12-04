from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")


class ErrorCategory(str, Enum):
    CANCELLED = "cancelled"
    FFMPEG_MISSING = "ffmpeg_missing"
    AUTH_REQUIRED = "auth_required"
    COOKIE_LOCKED = "cookie_locked"
    UNAVAILABLE = "unavailable"
    GEO_BLOCKED = "geo_blocked"
    RATE_LIMITED = "rate_limited"
    NETWORK = "network"
    DISK_FULL = "disk_full"
    PERMISSION = "permission"
    INVALID_INPUT = "invalid_input"
    UNKNOWN = "unknown"


class FFmpegMissingError(RuntimeError):
    """Raised when an operation strictly requires FFmpeg but it is not installed."""


@dataclass(frozen=True)
class ClassifiedError:
    category: ErrorCategory
    user_message: str
    hint: str
    retryable: bool
    raw_message: str


def strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "")


def classify_error(exc_or_msg: Exception | str) -> ClassifiedError:
    raw = strip_ansi(str(exc_or_msg)).strip()
    lower = raw.lower()
    first_line = raw.splitlines()[0].strip() if raw else "Unknown error"

    # Cancellation
    if (
        exc_or_msg.__class__.__name__ == "DownloadCancelled"
        or "cancelled" in lower
        or "canceled" in lower
    ):
        return ClassifiedError(
            category=ErrorCategory.CANCELLED,
            user_message="Download cancelled.",
            hint="",
            retryable=True,
            raw_message=raw,
        )

    # FFmpeg missing
    if (
        isinstance(exc_or_msg, FFmpegMissingError)
        or "ffmpeg is not installed" in lower
        or "ffprobe and ffmpeg not found" in lower
        or ("ffmpeg" in lower and ("not found" in lower or "missing" in lower or "required" in lower))
    ):
        return ClassifiedError(
            category=ErrorCategory.FFMPEG_MISSING,
            user_message="FFmpeg is required for this operation.",
            hint="Run 'winget install Gyan.FFmpeg' in PowerShell, then click Refresh in Settings.",
            retryable=True,
            raw_message=raw,
        )

    # Browser cookie database lock / DPAPI (common on Windows when Chrome/Edge is open)
    if (
        "could not copy chrome cookie database" in lower
        or "could not copy edge cookie database" in lower
        or "cookie database" in lower
        or "failed to decrypt with dpapi" in lower
        or ("cookies" in lower and ("permission denied" in lower or "locked" in lower or "sqlite" in lower))
    ):
        return ClassifiedError(
            category=ErrorCategory.COOKIE_LOCKED,
            user_message="Could not read the browser cookie database.",
            hint="Close your browser completely and try again, or select Firefox cookies.",
            retryable=True,
            raw_message=raw,
        )

    # Bot check / Rate limit (HTTP 429 / Sign in to confirm you're not a bot)
    if (
        "confirm you're not a bot" in lower
        or "confirm you’re not a bot" in lower
        or "http error 429" in lower
        or "too many requests" in lower
        or "rate-limit" in lower
        or "rate limit" in lower
    ):
        return ClassifiedError(
            category=ErrorCategory.RATE_LIMITED,
            user_message="The site temporarily rate-limited requests (bot check / HTTP 429).",
            hint="Select your signed-in browser under Browser Cookies and try again.",
            retryable=True,
            raw_message=raw,
        )

    # Authentication / Login / Age restriction / Members-only
    if (
        "sign in to confirm your age" in lower
        or "age-restricted" in lower
        or "login required" in lower
        or "sign in" in lower
        or "members-only" in lower
        or "authentication" in lower
        or "requires authentication" in lower
        or "private video" in lower
        or "http error 401" in lower
        or "http error 403" in lower
        or ("instagram" in lower and "cookies" in lower)
    ):
        return ClassifiedError(
            category=ErrorCategory.AUTH_REQUIRED,
            user_message="This content requires authentication.",
            hint="Select your signed-in browser under Browser Cookies and try again.",
            retryable=True,
            raw_message=raw,
        )

    # Geo-blocked
    if (
        "not available in your country" in lower
        or "geo-restricted" in lower
        or "uploader has not made this video available in your country" in lower
    ):
        return ClassifiedError(
            category=ErrorCategory.GEO_BLOCKED,
            user_message="This video is not available in your region.",
            hint="Configure a proxy in Settings or use a VPN.",
            retryable=False,
            raw_message=raw,
        )

    # Unavailable / Deleted / 404
    if (
        "video unavailable" in lower
        or "this video is unavailable" in lower
        or "has been removed" in lower
        or "does not exist" in lower
        or "http error 404" in lower
        or "deleted" in lower
    ):
        return ClassifiedError(
            category=ErrorCategory.UNAVAILABLE,
            user_message="Video is unavailable or has been removed.",
            hint="Verify that the link is valid and publicly accessible.",
            retryable=False,
            raw_message=raw,
        )

    # Disk space
    if "no space left" in lower or "errno 28" in lower or "disk full" in lower:
        return ClassifiedError(
            category=ErrorCategory.DISK_FULL,
            user_message="Not enough free disk space.",
            hint="Free up disk space or choose another download folder in Settings.",
            retryable=False,
            raw_message=raw,
        )

    # File permission
    if isinstance(exc_or_msg, PermissionError) or "access is denied" in lower or "permission denied" in lower:
        return ClassifiedError(
            category=ErrorCategory.PERMISSION,
            user_message="Write permission denied for the download folder.",
            hint="Choose a folder you have write permissions for in Settings.",
            retryable=False,
            raw_message=raw,
        )

    # Validation / Invalid input / Unsupported URL
    if (
        isinstance(exc_or_msg, ValueError)
        or "unsupported url" in lower
        or "invalid time" in lower
        or "end time must be" in lower
        or "invalid" in lower
    ):
        return ClassifiedError(
            category=ErrorCategory.INVALID_INPUT,
            user_message=first_line[:130],
            hint="Check the URL or clip trim timestamps and try again.",
            retryable=False,
            raw_message=raw,
        )

    # Network / Timeout / SSL
    if (
        "timed out" in lower
        or "timeout" in lower
        or "unable to download webpage" in lower
        or "getaddrinfo failed" in lower
        or "connection reset" in lower
        or "connection refused" in lower
        or "temporary failure in name resolution" in lower
        or "ssl:" in lower
        or "urlopen error" in lower
        or "network is unreachable" in lower
    ):
        return ClassifiedError(
            category=ErrorCategory.NETWORK,
            user_message="Network connection error or timeout.",
            hint="Check your internet connection and retry.",
            retryable=True,
            raw_message=raw,
        )

    # Fallback
    clean_first = re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*)?", "", first_line, flags=re.IGNORECASE).strip()
    return ClassifiedError(
        category=ErrorCategory.UNKNOWN,
        user_message=clean_first[:130] if clean_first else "An unexpected download error occurred.",
        hint="Try updating yt-dlp or inspect the log file in Settings.",
        retryable=True,
        raw_message=raw,
    )
