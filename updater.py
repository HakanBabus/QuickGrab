import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from config import APP_DIR, APP_VERSION, GITHUB_REPO

PRESERVED_NAMES = {
    ".venv",
    ".git",
    "config.json",
    "history.json",
    "quickgrab.log",
    "__pycache__",
}


@dataclass
class UpdateInfo:
    available: bool
    current_version: str
    latest_version: str
    release_url: str
    method: str  # "release" | "git" | "none"
    message: str


def parse_version(tag: str) -> tuple[int, ...]:
    cleaned = tag.strip().lstrip("vV")
    parts: list[int] = []
    for chunk in cleaned.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) if parts else (0,)


def _github_get_json(url: str, timeout: int = 8) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"QuickGrab/{APP_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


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
        if tag:
            if parse_version(tag) > parse_version(APP_VERSION):
                return UpdateInfo(
                    available=True,
                    current_version=APP_VERSION,
                    latest_version=tag.lstrip("vV"),
                    release_url=html_url,
                    method="release",
                    message=f"Yeni sürüm mevcut: v{tag.lstrip('vV')} (Mevcut: v{APP_VERSION})",
                )
            return UpdateInfo(
                available=False,
                current_version=APP_VERSION,
                latest_version=tag.lstrip("vV"),
                release_url=html_url,
                method="release",
                message=f"QuickGrab güncel (v{APP_VERSION}).",
            )
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            return UpdateInfo(
                available=False,
                current_version=APP_VERSION,
                latest_version=APP_VERSION,
                release_url=repo_url,
                method="none",
                message=f"Güncelleme kontrol edilemedi (HTTP {exc.code}).",
            )
    except Exception as exc:
        return UpdateInfo(
            available=False,
            current_version=APP_VERSION,
            latest_version=APP_VERSION,
            release_url=repo_url,
            method="none",
            message=f"Güncelleme kontrol edilemedi: {exc}",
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
                    message=f"Yeni güncelleme mevcut ({remote_sha[:7]}).",
                )
            return UpdateInfo(
                available=False,
                current_version=APP_VERSION,
                latest_version=APP_VERSION,
                release_url=repo_url,
                method="git",
                message=f"QuickGrab güncel (v{APP_VERSION}).",
            )
        except Exception as exc:
            return UpdateInfo(
                available=False,
                current_version=APP_VERSION,
                latest_version=APP_VERSION,
                release_url=repo_url,
                method="none",
                message=f"Güncelleme kontrol edilemedi: {exc}",
            )

    return UpdateInfo(
        available=False,
        current_version=APP_VERSION,
        latest_version=APP_VERSION,
        release_url=repo_url,
        method="none",
        message=f"QuickGrab güncel (v{APP_VERSION}).",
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


def _apply_zip_bytes(zip_bytes: bytes, app_dir: Path) -> int:
    """Extract a GitHub source archive over app_dir while preserving user state & .venv."""
    updated_count = 0
    with tempfile.TemporaryDirectory() as tmpdir:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            zf.extractall(tmpdir)
        roots = [p for p in Path(tmpdir).iterdir() if p.is_dir()]
        src_root = roots[0] if roots else Path(tmpdir)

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


def _apply_frozen_exe_update(app_dir: Path) -> tuple[bool, str, bool]:
    """Download QuickGrab.exe from latest GitHub Release and schedule an in-place swap."""
    release_api = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    try:
        rel = _github_get_json(release_api, timeout=10)
        tag = str(rel.get("tag_name") or "").strip()
        if tag and parse_version(tag) <= parse_version(APP_VERSION):
            return True, f"QuickGrab zaten güncel (v{APP_VERSION}).", False

        asset_url = None
        for asset in rel.get("assets") or []:
            if str(asset.get("name") or "").lower() == "quickgrab.exe":
                asset_url = asset.get("browser_download_url")
                break
        if not asset_url:
            return False, "Yeni sürümde QuickGrab.exe dosyası bulunamadı.", False

        target_exe = Path(sys.executable).resolve()
        new_exe = target_exe.with_name("QuickGrab.new.exe")
        req = urllib.request.Request(asset_url, headers={"User-Agent": f"QuickGrab/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=90) as resp:
            new_exe.write_bytes(resp.read())

        bat_path = app_dir / "_quickgrab_update.bat"
        bat_script = (
            "@echo off\r\n"
            "timeout /t 2 /nobreak >nul\r\n"
            f'move /y "{new_exe}" "{target_exe}" >nul\r\n'
            f'start "" "{target_exe}"\r\n'
            'del "%~f0"\r\n'
        )
        bat_path.write_text(bat_script, encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen(["cmd", "/c", str(bat_path)], cwd=str(app_dir), creationflags=flags, close_fds=True)
        return True, f"QuickGrab v{tag.lstrip('vV')} indirildi! Yeniden başlatılıyor...", True
    except Exception as exc:
        return False, f"Güncelleme indirilemedi: {exc}", False


def apply_update(app_dir: Path = APP_DIR) -> tuple[bool, str, bool]:
    """
    Update QuickGrab via release EXE swap (when frozen), git fast-forward pull
    (when inside a git checkout), or GitHub zip archive otherwise.
    Returns (ok, message, needs_restart).
    """
    if getattr(sys, "frozen", False):
        return _apply_frozen_exe_update(app_dir)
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
                return False, err or out or "Git güncellemesi başarısız oldu.", False
            if "already up to date" in out.lower() or "already up-to-date" in out.lower():
                return True, f"QuickGrab zaten güncel (v{APP_VERSION}).", False
            _sync_requirements(app_dir)
            return True, "QuickGrab güncellendi! Değişiklikler için yeniden başlatılıyor...", True
        except Exception as exc:
            return False, f"Güncelleme hatası: {exc}", False

    zip_url = f"https://github.com/{GITHUB_REPO}/archive/refs/heads/main.zip"
    try:
        req = urllib.request.Request(zip_url, headers={"User-Agent": f"QuickGrab/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw_zip = resp.read()
        _apply_zip_bytes(raw_zip, app_dir)
        _sync_requirements(app_dir)
        return True, "QuickGrab güncellendi! Yeniden başlatılıyor...", True
    except Exception as exc:
        return False, f"Güncelleme indirilemedi: {exc}", False


def spawn_restarted_app(app_dir: Path = APP_DIR) -> None:
    """Launch a fresh QuickGrab process after the current instance releases its socket."""
    if getattr(sys, "frozen", False):
        # Frozen update already scheduled restart via _quickgrab_update.bat
        return
    app_py = app_dir / "app.py"
    python_exe = sys.executable
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(
        [python_exe, str(app_py)],
        cwd=str(app_dir),
        creationflags=flags,
        close_fds=True,
    )
