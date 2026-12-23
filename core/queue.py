from __future__ import annotations

import queue
import threading
import time
from collections import deque
from typing import Any, Optional

from .downloader import DownloadCanceled, DownloadError, download_job
from .log import get_logger
from .models import (
    DownloadJob,
    DownloadOption,
    JobStatus,
    QualityPreference,
    VideoInfo,
)
from .tagger import inject_tags


class DownloadManager:
    """Runs download jobs in worker threads and reports events on a queue.

    Event tuples: ("added", job), ("status", job), ("progress", job),
    ("removed", job_id).
    """

    def __init__(self, settings: Any):
        self.settings = settings
        self.events: "queue.Queue[tuple]" = queue.Queue()
        self._jobs: dict[int, DownloadJob] = {}
        self._order: list[int] = []
        self._pending: deque[int] = deque()
        self._active = 0
        self._next_id = 1
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._closing = False
        self._scheduler = threading.Thread(target=self._schedule_loop, daemon=True)
        self._scheduler.start()

    def get_job(self, job_id: int) -> Optional[DownloadJob]:
        with self._lock:
            return self._jobs.get(job_id)

    @property
    def job_ids(self) -> list[int]:
        with self._lock:
            return list(self._order)

    def submit(
        self,
        video: VideoInfo,
        container: str,
        file_path: str,
        quality_pref: QualityPreference | str = QualityPreference.HIGHEST,
        option: Optional[DownloadOption] = None,
    ) -> DownloadJob:
        if isinstance(quality_pref, str):
            try:
                quality_pref = QualityPreference(quality_pref)
            except ValueError:
                quality_pref = QualityPreference.HIGHEST
        with self._cond:
            job = DownloadJob(
                id=self._next_id,
                video=video,
                container=container,
                quality_pref=quality_pref,
                option=option,
                file_path=file_path,
            )
            self._next_id += 1
            self._jobs[job.id] = job
            self._order.append(job.id)
            self._pending.append(job.id)
            self._cond.notify_all()
        self.events.put(("added", job))
        return job

    def restore_job(
        self,
        video: VideoInfo,
        container: str,
        file_path: str,
        quality_pref: QualityPreference | str = QualityPreference.HIGHEST,
        option: Optional[DownloadOption] = None,
        status: JobStatus | str = JobStatus.ENQUEUED,
        progress: float = 0.0,
        error: Optional[str] = None,
    ) -> Optional[DownloadJob]:
        """Add a saved job back to the list. Enqueued jobs start again."""
        if isinstance(quality_pref, str):
            try:
                quality_pref = QualityPreference(quality_pref)
            except ValueError:
                quality_pref = QualityPreference.HIGHEST
        if isinstance(status, str):
            try:
                status = JobStatus(status)
            except ValueError:
                status = JobStatus.ENQUEUED
        with self._cond:
            job = DownloadJob(
                id=self._next_id,
                video=video,
                container=container,
                quality_pref=quality_pref,
                option=option,
                file_path=file_path,
                status=status,
                progress=progress,
                error=error,
            )
            self._next_id += 1
            self._jobs[job.id] = job
            self._order.append(job.id)
            if status == JobStatus.ENQUEUED:
                self._pending.append(job.id)
            self._cond.notify_all()
        self.events.put(("added", job))
        return job

    def cancel(self, job_id: int) -> None:
        with self._cond:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job.cancel_event.set()
            if job.status == JobStatus.ENQUEUED:
                job.status = JobStatus.CANCELED
                notify = True
            else:
                notify = job.status == JobStatus.STARTED
        if notify:
            self.events.put(("status", job))

    def restart(self, job_id: int) -> None:
        with self._cond:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job.status = JobStatus.ENQUEUED
            job.progress = 0.0
            job.error = None
            job.speed = None
            job.eta = None
            job.cancel_event = threading.Event()
            if job_id not in self._pending:
                self._pending.append(job_id)
            self._cond.notify_all()
        self.events.put(("status", job))

    def remove(self, job_id: int) -> None:
        self.cancel(job_id)
        with self._cond:
            job = self._jobs.pop(job_id, None)
            if job is not None:
                try:
                    self._order.remove(job_id)
                except ValueError:
                    pass
        if job is not None:
            self.events.put(("removed", job_id))

    def remove_many(self, job_ids: list[int]) -> None:
        for job_id in list(job_ids):
            self.remove(job_id)

    def cancel_all(self) -> None:
        for job_id in self.job_ids:
            self.cancel(job_id)

    def shutdown(self) -> None:
        self.cancel_all()
        with self._cond:
            self._closing = True
            self._cond.notify_all()
        self._scheduler.join(timeout=2.0)

    def _schedule_loop(self) -> None:
        while True:
            with self._cond:
                while not self._closing:
                    limit = max(1, int(getattr(self.settings, "parallel_limit", 2) or 2))
                    if self._pending and self._active < limit:
                        break
                    self._cond.wait(timeout=0.5)
                if self._closing:
                    return
                job_id = self._pending.popleft()
                job = self._jobs.get(job_id)
                if job is None or job.status != JobStatus.ENQUEUED:
                    continue
                self._active += 1
            threading.Thread(target=self._run_job, args=(job,), daemon=True).start()

    def _run_job(self, job: DownloadJob) -> None:
        log = get_logger()
        last_emit = 0.0

        def on_progress(fraction: float) -> None:
            nonlocal last_emit
            now = time.monotonic()
            if now - last_emit >= 0.1 or fraction >= 1.0:
                last_emit = now
                self.events.put(("progress", job))

        try:
            if job.cancel_event.is_set():
                raise DownloadCanceled()
            job.status = JobStatus.STARTED
            job.progress = 0.0
            job.speed = None
            job.eta = None
            log.info("Download start: id=%s title=%r path=%s", job.id, job.video.title, job.file_path)
            self.events.put(("status", job))

            download_job(job, self.settings, on_progress)

            if getattr(self.settings, "inject_tags", True):
                try:
                    inject_tags(job.file_path, job.video)
                except Exception:
                    pass

            job.status = JobStatus.COMPLETED
            job.progress = 1.0
            job.speed = None
            job.eta = None
            log.info("Download complete: id=%s path=%s", job.id, job.file_path)
            self.events.put(("status", job))
        except DownloadCanceled:
            job.status = JobStatus.CANCELED
            job.speed = None
            job.eta = None
            log.info("Download canceled: id=%s title=%r", job.id, job.video.title)
            self.events.put(("status", job))
        except Exception as exc:
            job.status = JobStatus.FAILED
            job.speed = None
            job.eta = None
            job.error = str(exc) if isinstance(exc, DownloadError) else str(exc)
            log.exception("Download failed: id=%s title=%r error=%s", job.id, job.video.title, job.error)
            self.events.put(("status", job))
        finally:
            with self._cond:
                self._active = max(0, self._active - 1)
                self._cond.notify_all()
