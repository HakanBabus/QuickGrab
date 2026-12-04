from __future__ import annotations

import re
from urllib.parse import urlparse


MAX_URL_LENGTH = 4096

_RATE_LIMIT_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*([kKmMgG])?[bB]?(?:/s)?$")


def _host_pattern(*domains: str) -> re.Pattern[str]:
    joined = "|".join(re.escape(d) for d in domains)
    return re.compile(rf"^(?:[^.]+\.)*(?:{joined})$", re.IGNORECASE)


SUPPORTED_PLATFORMS: list[tuple[str, re.Pattern[str], str]] = [
    ("YouTube", _host_pattern("youtube.com", "youtu.be", "youtube-nocookie.com"), "#FF3B30"),
    ("Instagram", _host_pattern("instagram.com", "instagr.am"), "#E1306C"),
    ("TikTok", _host_pattern("tiktok.com"), "#00B8C4"),
    ("X / Twitter", _host_pattern("twitter.com", "x.com", "t.co"), "#1DA1F2"),
    ("Reddit", _host_pattern("reddit.com", "redd.it", "v.redd.it"), "#FF4500"),
    ("Facebook", _host_pattern("facebook.com", "fb.watch", "fb.com"), "#1877F2"),
    ("Twitch", _host_pattern("twitch.tv"), "#9146FF"),
    ("Kick", _host_pattern("kick.com"), "#22C55E"),
    ("Threads", _host_pattern("threads.net", "threads.com"), "#4B5563"),
    ("Pinterest", _host_pattern("pinterest.com", "pin.it"), "#E60023"),
    ("Vimeo", _host_pattern("vimeo.com"), "#1AB7EA"),
    ("Dailymotion", _host_pattern("dailymotion.com", "dai.ly"), "#0066DC"),
    ("LinkedIn", _host_pattern("linkedin.com"), "#0A66C2"),
    ("Snapchat", _host_pattern("snapchat.com"), "#CA8A04"),
    ("SoundCloud", _host_pattern("soundcloud.com"), "#FF5500"),
    ("Bandcamp", _host_pattern("bandcamp.com"), "#1DA0C3"),
    ("Bilibili", _host_pattern("bilibili.com", "b23.tv"), "#00A1D6"),
    ("Streamable", _host_pattern("streamable.com"), "#0F90FA"),
    ("Loom", _host_pattern("loom.com"), "#625DF5"),
    ("VK", _host_pattern("vk.com", "vkvideo.ru"), "#0077FF"),
    ("Bluesky", _host_pattern("bsky.app"), "#0285FF"),
    ("Rumble", _host_pattern("rumble.com"), "#85C742"),
]


def normalize_url(url: str) -> str:
    if not isinstance(url, str):
        return ""
    cleaned = url.strip()
    if len(cleaned) >= 2 and cleaned[0] in "<\"'" and cleaned[-1] in ">\"'":
        cleaned = cleaned[1:-1].strip()
    return cleaned


def is_valid_url(url: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    cleaned = url.strip()
    if not cleaned or len(cleaned) > MAX_URL_LENGTH:
        return False
    if any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        return False
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return False
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host or "." not in host:
        return False
    if host.startswith(".") or host.endswith(".") or ".." in host:
        return False
    try:
        _ = parsed.port
    except ValueError:
        return False
    return True


def is_safe_http_url(url: str) -> bool:
    """Strict HTTP/HTTPS URL check for remote asset fetches (blocks file://, data:, etc.)."""
    return is_valid_url(url)


def detect_platform_info(url: str) -> tuple[str | None, str]:
    if not is_valid_url(url):
        return None, "#2B2D30"
    host = (urlparse(url.strip()).hostname or "").lower()
    if not host:
        return None, "#2B2D30"
    for name, pattern, color in SUPPORTED_PLATFORMS:
        if pattern.match(host):
            return name, color
    return None, "#3B82F6"


def detect_platform(url: str) -> str | None:
    name, _ = detect_platform_info(url)
    return name


def is_playlist_url(url: str) -> bool:
    if not is_valid_url(url):
        return False
    cleaned = url.strip()
    if re.search(r"[?&]list=RD", cleaned, re.IGNORECASE):
        return False
    return bool(re.search(r"([?&]list=|/playlist\b|/sets/)", cleaned, re.IGNORECASE))


def parse_time_to_seconds(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return float(text)
    parts = text.split(":")
    if len(parts) not in (2, 3) or not all(re.fullmatch(r"\d+(\.\d+)?", p) for p in parts):
        raise ValueError(f"Invalid time format: '{value}'. Example: 00:15 or 01:30:00")
    nums = [float(p) for p in parts]
    if len(nums) == 2:
        if nums[1] >= 60:
            raise ValueError(f"Invalid seconds value: '{value}'. Seconds must be between 0 and 59.")
        return nums[0] * 60 + nums[1]
    if nums[1] >= 60 or nums[2] >= 60:
        raise ValueError(f"Invalid time value: '{value}'. Minutes and seconds must be between 0 and 59.")
    return nums[0] * 3600 + nums[1] * 60 + nums[2]


def parse_time_range(
    start_text: str,
    end_text: str,
    duration_seconds: float | None = None,
) -> tuple[float, float] | None:
    start_s = parse_time_to_seconds(start_text)
    end_s = parse_time_to_seconds(end_text)
    if start_s is None and end_s is None:
        return None
    start_val = start_s if start_s is not None else 0.0
    end_val = end_s if end_s is not None else float("inf")
    if end_val <= start_val:
        raise ValueError("End time must be greater than start time.")
    if duration_seconds is not None and duration_seconds > 0:
        if start_val >= duration_seconds:
            raise ValueError("Start time must be less than video duration.")
    return (start_val, end_val)


def parse_rate_limit(value: str) -> int | None:
    """Convert strings like '5M', '500K', '2.5M' to bytes/sec, or None for unlimited."""
    cleaned = (value or "").strip()
    if not cleaned or cleaned.lower() in ("0", "unlimited"):
        return None
    match = _RATE_LIMIT_RE.fullmatch(cleaned)
    if not match:
        raise ValueError(f"Invalid speed limit: '{value}'. Example: 5M, 500K, or empty for unlimited.")
    amount = float(match.group(1))
    if amount <= 0:
        return None
    unit = (match.group(2) or "").lower()
    multiplier = {"": 1, "k": 1024, "m": 1024 * 1024, "g": 1024 * 1024 * 1024}[unit]
    return int(amount * multiplier)


def validate_proxy_url(value: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        return ""
    try:
        parsed = urlparse(cleaned)
    except ValueError as exc:
        raise ValueError(f"Invalid proxy URL: '{value}'") from exc
    if parsed.scheme.lower() not in ("http", "https", "socks4", "socks5", "socks5h") or not parsed.hostname:
        raise ValueError("Proxy URL must start with http://, https://, or socks5://.")
    return cleaned


def validate_subtitle_langs(value: str) -> list[str]:
    cleaned = (value or "").strip()
    langs = [lang.strip().lower() for lang in cleaned.split(",") if re.fullmatch(r"[a-zA-Z0-9_-]{2,15}", lang.strip())]
    return langs or ["en"]
