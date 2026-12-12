from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable

from core.engine import download_video
from core.errors import ErrorCategory, classify_error
from core.models import DownloadProgress, DownloadTask, TaskStatus
from core.storage import append_history_file, load_queue_file, save_queue_file
from core.validators import detect_platform_info

_logger = logging.getLogger("quickgrab.manager")

EventListener = Callable[[str, Any], None]


class DownloadManager:
    """
    Unified, thread-safe, persistent download orchestrator.
    Handles single downloads, multi-item queues, concurrency throttling,
    per-task cancellation, retries, and crash-safe persistence.
    """

    def __init__(
        self,
        config: dict[str, Any],
        queue_path: Path | None = None,
        history_path: Path | None = None,
        download_fn: Callable[..., tuple[str, str]] | None = None,
    ) -> None:
        self._config = config
        self._queue_path = queue_path
        self._history_path = history_path
        self._download_fn = download_fn or download_video

        self._lock = threading.RLock()
        self._tasks: list[DownloadTask] = []
        self._cancel_events: dict[str, threading.Event] = {}
        self._listeners: list[EventListener] = []
        self._active_ids: set[str] = set()
        self._auto_queue_running = False
        self._shutdown = False
        self._max_concurrent = max(1, min(3, int(config.get("max_concurrent_downloads", 2))))

        self._executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="qg-dl")
        self._meta_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="qg-meta")

        if self._queue_path is not None:
            self._tasks = load_queue_file(self._queue_path)

    # ------------------------------------------------------------------
    # Observer / Events
    # ------------------------------------------------------------------
    def subscribe(self, listener: EventListener) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(listener)

        def _unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return _unsubscribe

    def _emit(self, event: str, payload: Any = None) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(event, payload)
            except Exception:
                _logger.exception("DownloadManager listener error on event '%s'", event)

    # ------------------------------------------------------------------
    # Configuration & State Queries
    # ------------------------------------------------------------------
    def set_max_concurrent(self, limit: int) -> None:
        with self._lock:
            self._max_concurrent = max(1, min(3, int(limit)))
            if self._auto_queue_running:
                self._dispatch_locked()

    def get_tasks(self) -> list[DownloadTask]:
        with self._lock:
            return list(self._tasks)

    def get_task(self, task_id: str) -> DownloadTask | None:
        with self._lock:
            for task in self._tasks:
                if task.id == task_id:
                    return task
            return None

    def active_count(self) -> int:
        with self._lock:
            return len(self._active_ids)

    def pending_count(self) -> int:
        with self._lock:
            return sum(1 for t in self._tasks if t.status == TaskStatus.PENDING)

    def has_active_downloads(self) -> bool:
        with self._lock:
            return bool(self._active_ids)

    def is_queue_running(self) -> bool:
        with self._lock:
            return self._auto_queue_running or bool(self._active_ids)

    def submit_metadata(self, fn: Callable[..., Any], *args: Any, **kwargs: Any):
        with self._lock:
            if self._shutdown:
                return None
            try:
                return self._meta_executor.submit(fn, *args, **kwargs)
            except RuntimeError:
                return None

    # ------------------------------------------------------------------
    # Queue Manipulation
    # ------------------------------------------------------------------
    def _persist_locked(self) -> None:
        if self._queue_path is not None:
            save_queue_file(self._queue_path, list(self._tasks))

    def create_task(
        self,
        url: str,
        *,
        title: str = "",
        quality: str | None = None,
        container: str | None = None,
        cookie_browser: str | None = None,
        playlist_mode: bool | None = None,
        download_subtitles: bool | None = None,
        subtitle_langs: str | None = None,
        trim_start: str = "",
        trim_end: str = "",
        filename_template_key: str | None = None,
        download_dir: str | None = None,
    ) -> DownloadTask:
        platform, _ = detect_platform_info(url)
        return DownloadTask(
            url=url.strip(),
            platform=platform or "Web",
            title=title.strip(),
            quality=quality or str(self._config.get("default_quality", "best")),
            container=container or str(self._config.get("default_format", "mp4")),
            cookie_browser=cookie_browser if cookie_browser is not None else str(self._config.get("cookie_browser", "none")),
            playlist_mode=bool(self._config.get("playlist_mode", False)) if playlist_mode is None else bool(playlist_mode),
            download_subtitles=bool(self._config.get("download_subtitles", False)) if download_subtitles is None else bool(download_subtitles),
            subtitle_langs=subtitle_langs if subtitle_langs is not None else str(self._config.get("subtitle_langs", "en")),
            trim_start=trim_start.strip(),
            trim_end=trim_end.strip(),
            filename_template_key=filename_template_key or str(self._config.get("filename_template", "title_id")),
            download_dir=download_dir or str(self._config.get("download_dir", "")),
            rate_limit=str(self._config.get("rate_limit", "")),
            proxy_url=str(self._config.get("proxy_url", "")),
            concurrent_fragments=max(1, min(8, int(self._config.get("concurrent_fragments", 4)))),
            embed_metadata=bool(self._config.get("embed_metadata", True)),
            embed_thumbnail=bool(self._config.get("embed_thumbnail", False)),
        )

    def enqueue(self, task: DownloadTask) -> DownloadTask:
        with self._lock:
            self._tasks.append(task)
            self._persist_locked()
            if self._auto_queue_running:
                self._dispatch_locked()
        self._emit("task_added", task)
        self._emit("queue_changed", self.get_tasks())
        return task

    def enqueue_many(self, tasks: list[DownloadTask]) -> list[DownloadTask]:
        if not tasks:
            return []
        with self._lock:
            self._tasks.extend(tasks)
            self._persist_locked()
            if self._auto_queue_running:
                self._dispatch_locked()
        for task in tasks:
            self._emit("task_added", task)
        self._emit("queue_changed", self.get_tasks())
        return tasks

    def enqueue_and_start(self, task: DownloadTask) -> DownloadTask:
        with self._lock:
            self._tasks.insert(0, task)
            self._persist_locked()
            self._start_task_locked(task)
        self._emit("task_added", task)
        self._emit("queue_changed", self.get_tasks())
        return task

    def start_all_pending(self) -> int:
        started = 0
        with self._lock:
            if not any(t.status == TaskStatus.PENDING for t in self._tasks):
                return 0
            self._auto_queue_running = True
            started = self._dispatch_locked()
        self._emit("queue_changed", self.get_tasks())
        return started

    def stop_queue(self) -> int:
        """Stop auto-dispatching new pending tasks and cancel active ones."""
        with self._lock:
            self._auto_queue_running = False
        return self.cancel_all(include_pending=False)

    def cancel_task(self, task_id: str) -> bool:
        target: DownloadTask | None = None
        cancelled_immediately = False
        with self._lock:
            for task in self._tasks:
                if task.id == task_id:
                    target = task
                    break
            if target is None:
                return False

            if target.status == TaskStatus.PENDING:
                target.status = TaskStatus.CANCELLED
                target.progress_text = "Cancelled"
                cancelled_immediately = True
                self._persist_locked()
            elif target.status.is_active:
                ev = self._cancel_events.get(task_id)
                if ev is not None:
                    ev.set()
                target.progress_text = "Cancelling..."
            else:
                return False

        if cancelled_immediately:
            self._emit("task_cancelled", target)
        else:
            self._emit("task_updated", target)
        self._emit("queue_changed", self.get_tasks())
        return True

    def cancel_all(self, include_pending: bool = True) -> int:
        count = 0
        with self._lock:
            self._auto_queue_running = False
            ids = [
                t.id
                for t in self._tasks
                if t.status.is_active or (include_pending and t.status == TaskStatus.PENDING)
            ]
        for tid in ids:
            if self.cancel_task(tid):
                count += 1
        return count

    def retry_task(self, task_id: str) -> bool:
        target: DownloadTask | None = None
        with self._lock:
            for task in self._tasks:
                if task.id == task_id:
                    target = task
                    break
            if target is None or target.status not in (TaskStatus.FAILED, TaskStatus.CANCELLED):
                return False
            target.status = TaskStatus.PENDING
            target.progress = 0.0
            target.progress_text = "Queued"
            target.error_message = ""
            target.error_hint = ""
            # Refresh current network/cookie settings on retry
            target.cookie_browser = str(self._config.get("cookie_browser", target.cookie_browser))
            target.proxy_url = str(self._config.get("proxy_url", ""))
            target.rate_limit = str(self._config.get("rate_limit", ""))
            self._persist_locked()
            self._start_task_locked(target)
        self._emit("task_updated", target)
        self._emit("queue_changed", self.get_tasks())
        return True

    def retry_all_failed(self) -> int:
        count = 0
        with self._lock:
            for task in self._tasks:
                if task.status in (TaskStatus.FAILED, TaskStatus.CANCELLED):
                    task.status = TaskStatus.PENDING
                    task.progress = 0.0
                    task.progress_text = "Queued"
                    task.error_message = ""
                    task.error_hint = ""
                    count += 1
            if count > 0:
                self._persist_locked()
                self._auto_queue_running = True
                self._dispatch_locked()
        if count > 0:
            self._emit("queue_changed", self.get_tasks())
        return count

    def remove_task(self, task_id: str) -> bool:
        with self._lock:
            target = next((t for t in self._tasks if t.id == task_id), None)
            if target is None:
                return False
            if target.status.is_active:
                ev = self._cancel_events.get(task_id)
                if ev is not None:
                    ev.set()
            self._tasks = [t for t in self._tasks if t.id != task_id]
            self._persist_locked()
        self._emit("queue_changed", self.get_tasks())
        return True

    def clear_finished(self) -> int:
        with self._lock:
            before = len(self._tasks)
            self._tasks = [t for t in self._tasks if not t.status.is_terminal]
            removed = before - len(self._tasks)
            if removed > 0:
                self._persist_locked()
        if removed > 0:
            self._emit("queue_changed", self.get_tasks())
        return removed

    # ------------------------------------------------------------------
    # Worker Dispatch & Execution
    # ------------------------------------------------------------------
    def _dispatch_locked(self) -> int:
        if self._shutdown:
            return 0
        started = 0
        for task in self._tasks:
            if len(self._active_ids) >= self._max_concurrent:
                break
            if task.status == TaskStatus.PENDING:
                self._start_task_locked(task)
                started += 1
        return started

    def _start_task_locked(self, task: DownloadTask) -> None:
        if self._shutdown or task.id in self._active_ids:
            return
        cancel_ev = threading.Event()
        self._cancel_events[task.id] = cancel_ev
        self._active_ids.add(task.id)
        task.status = TaskStatus.DOWNLOADING
        task.progress = 0.0
        task.progress_text = "Starting download..."
        task.error_message = ""
        task.error_hint = ""
        try:
            self._executor.submit(self._run_worker, task, cancel_ev)
        except RuntimeError:
            self._active_ids.discard(task.id)
            self._cancel_events.pop(task.id, None)
            task.status = TaskStatus.PENDING
            task.progress_text = "Queued"

    def _run_worker(self, task: DownloadTask, cancel_ev: threading.Event) -> None:
        last_emit_ts = 0.0

        def on_progress(pct: float, msg: str) -> None:
            nonlocal last_emit_ts
            now = time.monotonic()
            stage = "processing" if "processing" in msg.lower() or "converting" in msg.lower() else "downloading"
            with self._lock:
                task.progress = pct
                task.progress_text = msg
                task.status = TaskStatus.PROCESSING if stage == "processing" else TaskStatus.DOWNLOADING

            # Throttle progress events slightly (max ~12/sec per task) unless complete/stage change
            if pct >= 1.0 or stage == "processing" or (now - last_emit_ts) >= 0.08:
                last_emit_ts = now
                self._emit(
                    "task_progress",
                    DownloadProgress(
                        task_id=task.id,
                        fraction=pct,
                        status_text=msg,
                        stage=stage,
                    ),
                )

        try:
            saved_path, title = self._download_fn(
                url=task.url,
                download_dir=task.download_dir or str(self._config.get("download_dir", "")),
                quality=task.quality,
                container=task.container,
                cookie_browser=task.cookie_browser,
                playlist_mode=task.playlist_mode,
                download_subtitles=task.download_subtitles,
                subtitle_langs=task.subtitle_langs,
                trim_start=task.trim_start,
                trim_end=task.trim_end,
                filename_template_key=task.filename_template_key,
                on_progress=on_progress,
                cancel_check=cancel_ev.is_set,
                rate_limit=task.rate_limit,
                proxy_url=task.proxy_url,
                concurrent_fragments=task.concurrent_fragments,
                embed_metadata=task.embed_metadata,
                embed_thumbnail=task.embed_thumbnail,
            )

            with self._lock:
                task.title = title or task.title or os.path.basename(saved_path)
                task.saved_path = saved_path
                task.status = TaskStatus.COMPLETED
                task.progress = 1.0
                task.progress_text = "Completed"
                self._active_ids.discard(task.id)
                self._cancel_events.pop(task.id, None)
                self._persist_locked()

            if self._history_path is not None:
                append_history_file(
                    self._history_path,
                    {
                        "title": task.title,
                        "url": task.url,
                        "platform": task.platform,
                        "format": task.container.upper(),
                        "quality": task.quality,
                        "path": saved_path,
                    },
                )

            self._emit("task_completed", task)
        except Exception as exc:
            classified = classify_error(exc)
            is_cancelled = classified.category == ErrorCategory.CANCELLED or cancel_ev.is_set()
            if not is_cancelled:
                _logger.warning("Download failed for %s [%s]: %s", task.url, classified.category.value, exc)

            with self._lock:
                task.status = TaskStatus.CANCELLED if is_cancelled else TaskStatus.FAILED
                task.progress_text = "Cancelled" if is_cancelled else classified.user_message
                task.error_message = "" if is_cancelled else classified.user_message
                task.error_hint = "" if is_cancelled else classified.hint
                self._active_ids.discard(task.id)
                self._cancel_events.pop(task.id, None)
                self._persist_locked()

            self._emit("task_cancelled" if is_cancelled else "task_failed", task)
        finally:
            drained = False
            with self._lock:
                if self._auto_queue_running:
                    self._dispatch_locked()
                    if not self._active_ids and not any(t.status == TaskStatus.PENDING for t in self._tasks):
                        self._auto_queue_running = False
                        drained = True
            self._emit("queue_changed", self.get_tasks())
            if drained:
                self._emit("queue_drained", None)

    def shutdown(self, wait: bool = False) -> None:
        with self._lock:
            self._shutdown = True
            self._auto_queue_running = False
            for ev in self._cancel_events.values():
                ev.set()
            self._persist_locked()
        self._executor.shutdown(wait=wait, cancel_futures=True)
        self._meta_executor.shutdown(wait=wait, cancel_futures=True)
