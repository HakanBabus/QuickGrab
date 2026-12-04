from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Callable
import urllib.error
import urllib.request
import zipfile

from config import APP_DIR, APP_VERSION, GITHUB_REPO

_logger = logging.getLogger("quickgrab.updater")

PRESERVED_NAMES = {
    ".venv",
    ".git",
    "config.json",
    "history.json",
    "queue.json",
    "ipc.json",
    "quickgrab.log",
    "__pycache__",
}

MAX_INSTALLER_BYTES = 250 * 1024 * 1024  # 250 MB safety cap
MIN_INSTALLER_BYTES = 100 * 1024  # 100 KB sanity minimum
DOWNLOAD_CHUNK_SIZE = 64 * 1024


@dataclass
class UpdateInfo:
    available: bool
    current_version: str
    latest_version: str
    release_url: str
    method: str  # "release" | "git" | "none"
    message: str
    release_notes: str = ""


def parse_version(tag: str) -> tuple[int, ...]:
    cleaned = tag.strip().lstrip("vV")
    parts: list[int] = []
    for chunk in cleaned.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) if parts else (0,)


def _github_get_json(url: str, timeout: int = 10) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"QuickGrab/{APP_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download_file_stream(
    url: str,
    dest_path: Path,
    timeout: int = 120,
    max_bytes: int = MAX_INSTALLER_BYTES,
    on_progress: Callable[[float], None] | None = None,
) -> tuple[Path, str]:
    """Stream a URL to dest_path atomically via a .part file and return (path, sha256_hex)."""
    part_path = dest_path.with_suffix(dest_path.suffix + ".part")
    hasher = hashlib.sha256()
    total_read = 0

    req = urllib.request.Request(url, headers={"User-Agent": f"QuickGrab/{APP_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content_length = int(resp.headers.get("Content-Length") or 0)
            with part_path.open("wb") as out:
                while True:
                    chunk = resp.read(DOWNLOAD_CHUNK_SIZE)
                    if not chunk:
                        break
                    total_read += len(chunk)
                    if total_read > max_bytes:
                        raise ValueError("Downloaded file exceeds maximum allowed size.")
                    out.write(chunk)
                    hasher.update(chunk)
                    if on_progress and content_length > 0:
                        on_progress(min(total_read / content_length, 1.0))

        os.replace(part_path, dest_path)
        return dest_path, hasher.hexdigest()
    except Exception:
        if part_path.exists():
            try:
                part_path.unlink()
            except OSError:
                pass
        raise


def _parse_sha256sums(content: str, target_filename: str) -> str | None:
    target_lower = target_filename.lower()
    for line in content.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2:
            digest = parts[0].strip().lower()
            fname = parts[-1].lstrip("*").strip().lower()
            if fname == target_lower and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest):
                return digest
    return None


def _get_local_git_sha(app_dir: Path = APP_DIR) -> str | None:
    if not (app_dir / ".git").exists() or not shutil.which("git"):
        return None
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(app_dir),
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return None


def check_for_updates(app_dir: Path = APP_DIR) -> UpdateInfo:
    """Check GitHub Releases first, then fall back to comparing main branch commit SHA."""
    repo_url = f"https://github.com/{GITHUB_REPO}"
    release_api = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"

    try:
        rel = _github_get_json(release_api)
        tag = str(rel.get("tag_name") or "").strip()
        html_url = str(rel.get("html_url") or repo_url)
        notes = str(rel.get("body") or "").strip()[:500]
        if tag:
            clean_ver = tag.lstrip("vV")
            if parse_version(tag) > parse_version(APP_VERSION):
                return UpdateInfo(
                    available=True,
                    current_version=APP_VERSION,
                    latest_version=clean_ver,
                    release_url=html_url,
                    method="release",
                    message=f"New version available: v{clean_ver} (Current: v{APP_VERSION})",
                    release_notes=notes,
                )
            return UpdateInfo(
                available=False,
                current_version=APP_VERSION,
                latest_version=clean_ver,
                release_url=html_url,
                method="release",
                message=f"QuickGrab is up to date (v{APP_VERSION}).",
                release_notes=notes,
            )
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            return UpdateInfo(
                available=False,
                current_version=APP_VERSION,
                latest_version=APP_VERSION,
                release_url=repo_url,
                method="none",
                message=f"Could not check for updates (HTTP {exc.code}).",
            )
    except Exception as exc:
        return UpdateInfo(
            available=False,
            current_version=APP_VERSION,
            latest_version=APP_VERSION,
            release_url=repo_url,
            method="none",
            message=f"Could not check for updates: {exc}",
        )

    # Fallback: compare latest commit on main branch when no formal Release tag exists
    local_sha = _get_local_git_sha(app_dir)
    if local_sha:
        try:
            commit_data = _github_get_json(f"https://api.github.com/repos/{GITHUB_REPO}/commits/main")
            remote_sha = str(commit_data.get("sha") or "").strip()
            if remote_sha and remote_sha != local_sha:
                return UpdateInfo(
                    available=True,
                    current_version=local_sha[:7],
                    latest_version=remote_sha[:7],
                    release_url=f"{repo_url}/commits/main",
                    method="git",
                    message=f"New update available ({remote_sha[:7]}).",
                )
            return UpdateInfo(
                available=False,
                current_version=APP_VERSION,
                latest_version=APP_VERSION,
                release_url=repo_url,
                method="git",
                message=f"QuickGrab is up to date (v{APP_VERSION}).",
            )
        except Exception as exc:
            return UpdateInfo(
                available=False,
                current_version=APP_VERSION,
                latest_version=APP_VERSION,
                release_url=repo_url,
                method="none",
                message=f"Could not check for updates: {exc}",
            )

    return UpdateInfo(
        available=False,
        current_version=APP_VERSION,
        latest_version=APP_VERSION,
        release_url=repo_url,
        method="none",
        message=f"QuickGrab is up to date (v{APP_VERSION}).",
    )


def _sync_requirements(app_dir: Path = APP_DIR) -> None:
    req_file = app_dir / "requirements.txt"
    if not req_file.exists():
        return
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", str(req_file), "--quiet"],
            cwd=str(app_dir),
            capture_output=True,
            text=True,
            timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass


def _safe_extract_zip(zf: zipfile.ZipFile, target_dir: Path) -> None:
    """Extract zip members safely while blocking Zip Slip path traversal."""
    root = target_dir.resolve()
    for member in zf.infolist():
        dest = (root / member.filename).resolve()
        try:
            dest.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"Unsafe path in update archive: {member.filename}") from exc
    zf.extractall(root)


def _apply_zip_bytes(zip_bytes: bytes, app_dir: Path) -> int:
    """Extract a GitHub source archive over app_dir while preserving user state & .venv."""
    updated_count = 0
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            _safe_extract_zip(zf, tmp_root)
        roots = [p for p in tmp_root.iterdir() if p.is_dir()]
        src_root = roots[0] if roots else tmp_root

        for item in src_root.iterdir():
            if item.name in PRESERVED_NAMES:
                continue
            dest = app_dir / item.name
            if item.is_dir():
                if dest.exists():
                    shutil.rmtree(dest, ignore_errors=True)
                shutil.copytree(item, dest)
            else:
                shutil.copy2(item, dest)
            updated_count += 1
    return updated_count


def _verify_pe_executable(path: Path) -> bool:
    try:
        if path.stat().st_size < MIN_INSTALLER_BYTES:
            return False
        with path.open("rb") as f:
            return f.read(2) == b"MZ"
    except OSError:
        return False


def _apply_frozen_exe_update(
    app_dir: Path,
    on_progress: Callable[[float], None] | None = None,
) -> tuple[bool, str, bool]:
    """Download QuickGrab-Setup.exe from latest GitHub Release, verify integrity, and launch silent upgrade."""
    release_api = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    try:
        rel = _github_get_json(release_api, timeout=10)
        tag = str(rel.get("tag_name") or "").strip()
        clean_ver = tag.lstrip("vV") or "latest"
        if tag and parse_version(tag) <= parse_version(APP_VERSION):
            return True, f"QuickGrab is already up to date (v{APP_VERSION}).", False

        asset_url = None
        checksum_url = None
        for asset in rel.get("assets") or []:
            name = str(asset.get("name") or "").lower()
            if name == "quickgrab-setup.exe":
                asset_url = asset.get("browser_download_url")
            elif name in ("sha256sums.txt", "quickgrab-setup.exe.sha256"):
                checksum_url = asset.get("browser_download_url")

        if not asset_url:
            return False, "QuickGrab-Setup.exe was not found in the latest release.", False

        setup_path = Path(tempfile.gettempdir()) / f"QuickGrab-Setup-{clean_ver}.exe"
        _, actual_sha256 = _download_file_stream(
            asset_url,
            setup_path,
            timeout=180,
            on_progress=on_progress,
        )

        if not _verify_pe_executable(setup_path):
            try:
                setup_path.unlink()
            except OSError:
                pass
            return False, "Downloaded installer appears invalid or corrupted.", False

        # Verify cryptographic checksum if published in the release
        if checksum_url:
            try:
                req = urllib.request.Request(checksum_url, headers={"User-Agent": f"QuickGrab/{APP_VERSION}"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    sums_text = resp.read(65536).decode("utf-8", errors="replace")
                expected_sha256 = _parse_sha256sums(sums_text, "QuickGrab-Setup.exe")
                if expected_sha256 and expected_sha256 != actual_sha256:
                    try:
                        setup_path.unlink()
                    except OSError:
                        pass
                    _logger.error("Installer SHA-256 mismatch: expected=%s actual=%s", expected_sha256, actual_sha256)
                    return False, "Installer integrity verification (SHA-256) failed.", False
            except Exception as exc:
                _logger.warning("Could not fetch release checksum file: %s", exc)

        flags = getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen(
            [str(setup_path), "/SILENT", "/CLOSEAPPLICATIONS", "/RELAUNCH"],
            cwd=str(setup_path.parent),
            creationflags=flags,
            close_fds=True,
        )
        return True, f"Installing QuickGrab v{clean_ver}... QuickGrab will reopen automatically.", True
    except Exception as exc:
        return False, f"Failed to download update: {exc}", False


def apply_update(
    app_dir: Path = APP_DIR,
    on_progress: Callable[[float], None] | None = None,
) -> tuple[bool, str, bool]:
    """
    Update QuickGrab via verified installer (when frozen), git fast-forward pull
    (when inside a git checkout), or GitHub zip archive otherwise.
    Returns (ok, message, needs_restart).
    """
    if getattr(sys, "frozen", False):
        return _apply_frozen_exe_update(app_dir, on_progress=on_progress)
    if (app_dir / ".git").exists() and shutil.which("git"):
        try:
            proc = subprocess.run(
                ["git", "pull", "--ff-only", "origin", "main"],
                cwd=str(app_dir),
                capture_output=True,
                text=True,
                timeout=60,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            out = (proc.stdout or "").strip()
            err = (proc.stderr or "").strip()
            if proc.returncode != 0:
                return False, err or out or "Git update failed.", False
            if "already up to date" in out.lower() or "already up-to-date" in out.lower():
                return True, f"QuickGrab is already up to date (v{APP_VERSION}).", False
            _sync_requirements(app_dir)
            return True, "QuickGrab updated! Restarting to apply changes...", True
        except Exception as exc:
            return False, f"Update error: {exc}", False

    zip_url = f"https://github.com/{GITHUB_REPO}/archive/refs/heads/main.zip"
    try:
        req = urllib.request.Request(zip_url, headers={"User-Agent": f"QuickGrab/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw_zip = resp.read(50 * 1024 * 1024)
        _apply_zip_bytes(raw_zip, app_dir)
        _sync_requirements(app_dir)
        return True, "QuickGrab updated! Restarting...", True
    except Exception as exc:
        return False, f"Failed to download update: {exc}", False


def spawn_restarted_app(app_dir: Path = APP_DIR) -> None:
    """Launch a fresh QuickGrab process after the current instance releases its lock."""
    if getattr(sys, "frozen", False):
        # Inno Setup silent installer automatically relaunches QuickGrab.exe --restarted via [Run]
        return
    app_py = app_dir / "app.py"
    python_exe = sys.executable
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(
        [python_exe, str(app_py), "--restarted"],
        cwd=str(app_dir),
        creationflags=flags,
        close_fds=True,
    )
