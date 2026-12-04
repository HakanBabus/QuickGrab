from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import threading
import time
from typing import Callable

from core.storage import read_json_safe, write_json_atomic

_logger = logging.getLogger("quickgrab.ipc")

DEFAULT_MUTEX_NAME = "Local\\QuickGrab_SingleInstance_Mutex_v2"
PREFERRED_IPC_PORT = 57432
ERROR_ALREADY_EXISTS = 183


class SingleInstanceServer:
    """
    Windows Named Mutex + authenticated localhost TCP IPC server.
    Guarantees reliable single-instance enforcement even if the preferred port is occupied,
    and supports forwarding CLI URLs from secondary launches to the running instance.
    """

    def __init__(
        self,
        ipc_path: Path,
        mutex_name: str = DEFAULT_MUTEX_NAME,
        preferred_port: int = PREFERRED_IPC_PORT,
    ) -> None:
        self.ipc_path = ipc_path
        self.mutex_name = mutex_name
        self.preferred_port = preferred_port
        self._mutex_handle: int | None = None
        self._socket: socket.socket | None = None
        self._token: str = ""
        self._port: int = 0
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return self._port

    @property
    def token(self) -> str:
        return self._token

    def acquire(self, forward_url: str = "", wait_seconds: float = 0.0) -> bool:
        """
        Try to become the primary instance.
        When wait_seconds > 0 (e.g. immediately after an update restart), waits for the
        previous instance to release its mutex before signaling.
        Returns True if acquired, False if another instance is still running.
        """
        deadline = time.monotonic() + max(0.0, wait_seconds)
        while not self._acquire_mutex():
            if time.monotonic() >= deadline:
                self.signal_running_instance(self.ipc_path, url=forward_url, fallback_port=self.preferred_port)
                return False
            time.sleep(0.2)

        self._token = secrets.token_hex(16)
        self._socket = self._bind_socket()
        self._port = self._socket.getsockname()[1]

        try:
            write_json_atomic(
                self.ipc_path,
                {
                    "port": self._port,
                    "token": self._token,
                    "pid": os.getpid(),
                },
            )
        except OSError as exc:
            _logger.warning("Failed to write IPC metadata file %s: %s", self.ipc_path, exc)

        return True

    def _acquire_mutex(self) -> bool:
        if os.name != "nt":
            return True
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            handle = kernel32.CreateMutexW(None, False, self.mutex_name)
            last_err = ctypes.get_last_error()
            if not handle:
                return True
            if last_err == ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                kernel32.CloseHandle.restype = wintypes.BOOL
                kernel32.CloseHandle(handle)
                return False
            self._mutex_handle = handle
            return True
        except Exception as exc:
            _logger.warning("Named mutex acquisition failed, continuing with socket lock: %s", exc)
            return True

    def _bind_socket(self) -> socket.socket:
        for port in (self.preferred_port, 0):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                except OSError:
                    pass
            try:
                sock.bind(("127.0.0.1", port))
                sock.listen(5)
                return sock
            except OSError:
                sock.close()
        raise OSError("Unable to bind local IPC socket.")

    def start_listening(self, on_open: Callable[[str], None]) -> None:
        if self._socket is None:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._listen_loop,
            args=(on_open,),
            name="qg-ipc",
            daemon=True,
        )
        self._thread.start()

    def _listen_loop(self, on_open: Callable[[str], None]) -> None:
        assert self._socket is not None
        self._socket.settimeout(0.8)
        while not self._stop_event.is_set():
            try:
                conn, _ = self._socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            try:
                with conn:
                    conn.settimeout(1.5)
                    raw = conn.recv(4096)
                    if not raw:
                        continue
                    # Support legacy plain "OPEN" as well as authenticated JSON payload
                    if raw == b"OPEN":
                        on_open("")
                        conn.sendall(b"OK")
                        continue
                    try:
                        msg = json.loads(raw.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    if not isinstance(msg, dict):
                        continue
                    if msg.get("token") != self._token:
                        _logger.warning("Rejected unauthenticated IPC message.")
                        continue
                    if msg.get("action") == "OPEN":
                        url = str(msg.get("url") or "").strip()
                        on_open(url)
                        conn.sendall(b'{"ok":true}')
            except OSError:
                continue
            except Exception:
                _logger.exception("IPC message handling failed")

    def close(self) -> None:
        self._stop_event.set()
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None

        if self.ipc_path.exists():
            try:
                data = read_json_safe(self.ipc_path, default={}, backup_corrupt=False)
                if isinstance(data, dict) and data.get("pid") == os.getpid():
                    self.ipc_path.unlink()
            except OSError:
                pass

        if self._mutex_handle is not None and os.name == "nt":
            try:
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                kernel32.CloseHandle.restype = wintypes.BOOL
                kernel32.CloseHandle(self._mutex_handle)
            except Exception:
                pass
            self._mutex_handle = None

    @staticmethod
    def signal_running_instance(
        ipc_path: Path,
        url: str = "",
        fallback_port: int = PREFERRED_IPC_PORT,
    ) -> bool:
        meta = read_json_safe(ipc_path, default={}, backup_corrupt=False)
        port = int(meta.get("port") or 0) if isinstance(meta, dict) else 0
        token = str(meta.get("token") or "") if isinstance(meta, dict) else ""

        if port > 0 and token:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1.5) as client:
                    payload = json.dumps({"token": token, "action": "OPEN", "url": url}).encode("utf-8")
                    client.sendall(payload)
                    resp = client.recv(64)
                    return b"true" in resp or resp == b"OK"
            except OSError:
                pass

        # Fallback to legacy port ping
        try:
            with socket.create_connection(("127.0.0.1", fallback_port), timeout=1.5) as client:
                client.sendall(b"OPEN")
                return True
        except OSError:
            return False
