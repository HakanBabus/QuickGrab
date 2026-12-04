import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
import uuid

import config
from core.ipc import SingleInstanceServer
from core.manager import DownloadManager
from core.models import TaskStatus
from core.storage import load_history_file


class TestDownloadManager(unittest.TestCase):
    def test_enqueue_concurrency_completion_and_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            q_path = Path(tmpdir) / "queue.json"
            h_path = Path(tmpdir) / "history.json"
            dl_dir = Path(tmpdir) / "dl"
            dl_dir.mkdir()

            cfg = dict(config.DEFAULT_CONFIG, download_dir=str(dl_dir), max_concurrent_downloads=2)
            active_now = 0
            max_seen = 0
            lock = threading.Lock()
            done_event = threading.Event()

            def fake_download(**kwargs):
                nonlocal active_now, max_seen
                with lock:
                    active_now += 1
                    max_seen = max(max_seen, active_now)
                on_progress = kwargs.get("on_progress")
                if on_progress:
                    on_progress(0.5, "Downloading 50%")
                time.sleep(0.08)
                out = dl_dir / f"{uuid.uuid4().hex[:6]}.mp4"
                out.write_bytes(b"video-data")
                with lock:
                    active_now -= 1
                return str(out), "Test Video"

            mgr = DownloadManager(config=cfg, queue_path=q_path, history_path=h_path, download_fn=fake_download)
            mgr.subscribe(lambda ev, _p: done_event.set() if ev == "queue_drained" else None)

            try:
                tasks = [
                    mgr.create_task(f"https://youtu.be/v{i}", quality="720", container="mp4")
                    for i in range(4)
                ]
                mgr.enqueue_many(tasks)
                self.assertEqual(mgr.pending_count(), 4)

                mgr.start_all_pending()
                self.assertTrue(done_event.wait(timeout=5.0))

                self.assertLessEqual(max_seen, 2)
                self.assertTrue(all(t.status == TaskStatus.COMPLETED for t in mgr.get_tasks()))
                history = load_history_file(h_path)
                self.assertEqual(len(history), 4)
            finally:
                mgr.shutdown(wait=True)

    def test_cancel_and_retry_failed_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            q_path = Path(tmpdir) / "queue.json"
            cfg = dict(config.DEFAULT_CONFIG, download_dir=tmpdir)
            attempts = {"count": 0}
            started = threading.Event()
            finished = threading.Event()

            def flaky_download(**kwargs):
                attempts["count"] += 1
                cancel_check = kwargs["cancel_check"]
                if attempts["count"] == 1:
                    started.set()
                    for _ in range(50):
                        if cancel_check():
                            raise RuntimeError("Download cancelled by user.")
                        time.sleep(0.02)
                out = Path(tmpdir) / "ok.mp4"
                out.write_bytes(b"ok")
                return str(out), "Recovered Video"

            mgr = DownloadManager(config=cfg, queue_path=q_path, download_fn=flaky_download)
            mgr.subscribe(lambda ev, _p: finished.set() if ev == "task_completed" else None)
            try:
                task = mgr.create_task("https://youtu.be/flaky")
                mgr.enqueue_and_start(task)
                self.assertTrue(started.wait(timeout=2.0))
                self.assertTrue(mgr.cancel_task(task.id))

                deadline = time.monotonic() + 2.0
                while task.status != TaskStatus.CANCELLED and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertEqual(task.status, TaskStatus.CANCELLED)

                # Retry should succeed on attempt 2
                self.assertTrue(mgr.retry_task(task.id))
                self.assertTrue(finished.wait(timeout=3.0))
                self.assertEqual(task.status, TaskStatus.COMPLETED)
                self.assertEqual(task.title, "Recovered Video")
            finally:
                mgr.shutdown(wait=True)

    def test_queue_persistence_across_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            q_path = Path(tmpdir) / "queue.json"
            cfg = dict(config.DEFAULT_CONFIG, download_dir=tmpdir)

            mgr1 = DownloadManager(config=cfg, queue_path=q_path)
            t = mgr1.create_task("https://youtu.be/persist1")
            mgr1.enqueue(t)
            mgr1.shutdown(wait=True)

            mgr2 = DownloadManager(config=cfg, queue_path=q_path)
            try:
                loaded = mgr2.get_tasks()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0].url, "https://youtu.be/persist1")
                self.assertEqual(loaded[0].status, TaskStatus.PENDING)
            finally:
                mgr2.shutdown(wait=True)


class TestSingleInstanceIPC(unittest.TestCase):
    def test_authenticated_ipc_and_url_forwarding(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ipc_path = Path(tmpdir) / "ipc.json"
            mutex_name = f"Local\\QuickGrab_Test_{uuid.uuid4().hex}"
            received: list[str] = []
            got_msg = threading.Event()

            primary = SingleInstanceServer(ipc_path=ipc_path, mutex_name=mutex_name, preferred_port=0)
            self.assertTrue(primary.acquire())
            primary.start_listening(lambda url: (received.append(url), got_msg.set()))

            try:
                self.assertTrue(ipc_path.exists())
                # Reject unauthenticated JSON payload
                with socket.create_connection(("127.0.0.1", primary.port), timeout=1.5) as bad_client:
                    bad_client.sendall(json.dumps({"token": "wrong", "action": "OPEN", "url": "https://evil.test"}).encode())
                time.sleep(0.1)
                self.assertEqual(received, [])

                # Secondary instance must detect existing mutex and forward URL
                secondary = SingleInstanceServer(ipc_path=ipc_path, mutex_name=mutex_name, preferred_port=0)
                self.assertFalse(secondary.acquire(forward_url="https://youtu.be/forwarded"))
                self.assertTrue(got_msg.wait(timeout=2.0))
                self.assertEqual(received, ["https://youtu.be/forwarded"])

                # Restart handoff: new instance waits briefly for primary to release mutex
                def release_soon() -> None:
                    time.sleep(0.25)
                    primary.close()

                threading.Thread(target=release_soon, daemon=True).start()
                restarted = SingleInstanceServer(ipc_path=ipc_path, mutex_name=mutex_name, preferred_port=0)
                self.assertTrue(restarted.acquire(wait_seconds=2.0))
                restarted.close()
            finally:
                primary.close()
                self.assertFalse(ipc_path.exists())


if __name__ == "__main__":
    unittest.main()
