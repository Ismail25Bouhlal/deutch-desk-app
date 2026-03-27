"""Auto-apply state machine placeholder."""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass

from appdesk.schemas import ApplicationRecord


@dataclass(slots=True)
class AutoApplyEvent:
    job_id: str
    status: str
    message: str | None = None


class AutoApplyEngine:
    """Threaded job processor emitting status updates."""

    def __init__(self) -> None:
        self._queue: "queue.Queue[ApplicationRecord]" = queue.Queue()
        self._listeners: list["queue.Queue[AutoApplyEvent]"] = []
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None

    def start(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()

    def shutdown(self) -> None:
        self._stop.set()
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=0.5)

    def enqueue(self, record: ApplicationRecord) -> None:
        self._queue.put(record)
        self._emit(record.job_id, "queued")

    def listen(self) -> "queue.Queue[AutoApplyEvent]":
        listener: "queue.Queue[AutoApplyEvent]" = queue.Queue()
        self._listeners.append(listener)
        return listener

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                record = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue

            try:
                self._emit(record.job_id, "in_progress")
                self._process(record)
                self._emit(record.job_id, "submitted")
            except Exception as exc:  # pragma: no cover
                self._emit(record.job_id, "failed", str(exc))
            finally:
                self._queue.task_done()

    def _process(self, record: ApplicationRecord) -> None:
        # TODO: integrate Playwright workflow per connector.
        time.sleep(0.2)

    def _emit(self, job_id: str, status: str, message: str | None = None) -> None:
        event = AutoApplyEvent(job_id=job_id, status=status, message=message)
        for listener in self._listeners:
            listener.put(event)
