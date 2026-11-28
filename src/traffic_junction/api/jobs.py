"""Bounded local background jobs with restart-truthful metadata."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from uuid import uuid4

from traffic_junction.api.schemas import JobResponse
from traffic_junction.projects.models import utc_now

JobFunction = Callable[[], dict[str, object]]


class LocalJobManager:
    def __init__(self, metadata_root: Path, max_workers: int = 2) -> None:
        self._root = metadata_root.resolve()
        self._root.mkdir(parents=True, exist_ok=True)
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="traffic-job"
        )
        self._lock = Lock()
        self._futures: dict[str, Future[dict[str, object]]] = {}
        self._recover_interrupted()

    def _path(self, job_id: str) -> Path:
        return self._root / f"{job_id}.json"

    def _write(self, job: JobResponse) -> None:
        target = self._path(job.job_id)
        temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(job.model_dump(mode="json"), stream, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)

    def _read(self, job_id: str) -> JobResponse:
        path = self._path(job_id)
        if not path.is_file():
            raise FileNotFoundError(job_id)
        with path.open(encoding="utf-8") as stream:
            return JobResponse.model_validate(json.load(stream))

    def _recover_interrupted(self) -> None:
        for path in self._root.glob("*.json"):
            with path.open(encoding="utf-8") as stream:
                job = JobResponse.model_validate(json.load(stream))
            if job.status in {"queued", "running"}:
                recovered = job.model_copy(
                    update={
                        "status": "failed",
                        "updated_at_utc": utc_now(),
                        "message": "Interrupted by application restart.",
                        "error": "application_restarted",
                    }
                )
                self._write(recovered)

    def submit(
        self,
        operation: str,
        function: JobFunction,
        project_id: str | None = None,
    ) -> JobResponse:
        job_id = f"job-{uuid4().hex[:16]}"
        now = utc_now()
        job = JobResponse(
            job_id=job_id,
            operation=operation,
            status="queued",
            project_id=project_id,
            created_at_utc=now,
            updated_at_utc=now,
            progress=0.0,
            message="Queued.",
        )
        self._write(job)
        future = self._executor.submit(self._run, job_id, function)
        with self._lock:
            self._futures[job_id] = future
        return job

    def _run(self, job_id: str, function: JobFunction) -> dict[str, object]:
        queued = self._read(job_id)
        if queued.status == "cancelled":
            return {}
        self._write(
            queued.model_copy(
                update={
                    "status": "running",
                    "progress": 0.05,
                    "message": "Running.",
                    "updated_at_utc": utc_now(),
                }
            )
        )
        try:
            result = function()
            current = self._read(job_id)
            if current.status == "cancelled":
                return {}
            self._write(
                current.model_copy(
                    update={
                        "status": "succeeded",
                        "progress": 1.0,
                        "message": "Succeeded.",
                        "result": result,
                        "updated_at_utc": utc_now(),
                    }
                )
            )
            return result
        except Exception as exc:
            current = self._read(job_id)
            self._write(
                current.model_copy(
                    update={
                        "status": "failed",
                        "message": "Failed.",
                        "error": str(exc),
                        "updated_at_utc": utc_now(),
                    }
                )
            )
            return {}

    def get(self, job_id: str) -> JobResponse:
        return self._read(job_id)

    def cancel(self, job_id: str) -> JobResponse:
        job = self._read(job_id)
        if job.status in {"succeeded", "failed", "cancelled"}:
            return job
        with self._lock:
            future = self._futures.get(job_id)
            if future is not None:
                future.cancel()
        cancelled = job.model_copy(
            update={
                "status": "cancelled",
                "message": "Cancellation requested.",
                "updated_at_utc": utc_now(),
            }
        )
        self._write(cancelled)
        return cancelled

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)


__all__ = ["JobFunction", "LocalJobManager"]
