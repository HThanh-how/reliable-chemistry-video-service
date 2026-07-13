import asyncio
import hashlib
import logging
import random
import time
import uuid

from opentelemetry import propagate, trace

from .content import LESSONS
from .domain import JobStatus
from .generator import DeterministicVideoGenerator
from .repository import SqliteJobRepository

logger = logging.getLogger(__name__)


class JobProcessor:
    def __init__(
        self,
        repository: SqliteJobRepository,
        generator: DeterministicVideoGenerator,
        concurrency: int,
        max_attempts: int,
    ):
        self.repository = repository
        self.generator = generator
        self.max_attempts = max_attempts
        self.wakeup = asyncio.Event()
        self.workers: list[asyncio.Task] = []
        self.concurrency = concurrency
        self.completed_total = 0
        self.failed_total = 0
        self.retry_total = 0
        self.generation_seconds_total = 0.0

    async def start(self) -> None:
        self.repository.recover_interrupted()
        self.workers = [
            asyncio.create_task(self._worker(), name=f"video-worker-{i}")
            for i in range(self.concurrency)
        ]
        self.wakeup.set()

    async def stop(self) -> None:
        for worker in self.workers:
            worker.cancel()
        await asyncio.gather(*self.workers, return_exceptions=True)
        self.workers.clear()

    @property
    def is_healthy(self) -> bool:
        return len(self.workers) == self.concurrency and all(
            not worker.done() for worker in self.workers
        )

    async def enqueue(self, job_id: str) -> None:
        del job_id
        self.wakeup.set()

    async def _worker(self) -> None:
        while True:
            try:
                job = await asyncio.to_thread(self.repository.claim_next)
                if job:
                    await self._process(job.id)
                    continue
                self.wakeup.clear()
                try:
                    await asyncio.wait_for(self.wakeup.wait(), timeout=1.0)
                except TimeoutError:
                    pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("worker_loop_failed", extra={"error": str(exc)})
                await asyncio.sleep(0.5)

    async def _process(self, job_id: str) -> None:
        job = await asyncio.to_thread(self.repository.get, job_id)
        if not job or job.status == JobStatus.COMPLETED:
            return
        context = propagate.extract({"traceparent": job.traceparent} if job.traceparent else {})
        with trace.get_tracer(__name__).start_as_current_span(
            "video.generate",
            context=context,
            attributes={"job.id": job_id, "job.topic": job.topic},
        ):
            await self._process_attempts(job)

    async def _process_attempts(self, job) -> None:
        job_id = job.id
        started = time.monotonic()
        for attempt in range(job.attempts, self.max_attempts):
            try:
                await asyncio.to_thread(
                    self.repository.update,
                    job_id,
                    JobStatus.PROCESSING,
                    15,
                    increment_attempts=True,
                )
                output = await asyncio.to_thread(
                    self.generator.generate, job_id, LESSONS[job.topic]
                )
                checksum = await asyncio.to_thread(self._sha256, output)
                await asyncio.to_thread(
                    self.repository.update,
                    job_id,
                    JobStatus.COMPLETED,
                    100,
                    artifact_path=str(output),
                    artifact_sha256=checksum,
                    artifact_size_bytes=output.stat().st_size,
                )
                logger.info("job_completed", extra={"job_id": job_id, "topic": job.topic})
                self.completed_total += 1
                self.generation_seconds_total += time.monotonic() - started
                return
            except Exception as exc:
                logger.warning(
                    "generation_attempt_failed",
                    extra={"job_id": job_id, "attempt": attempt + 1, "error": str(exc)},
                    exc_info=True,
                )
                if attempt + 1 < self.max_attempts:
                    self.retry_total += 1
                    await asyncio.sleep((2**attempt) + random.random())
        await asyncio.to_thread(
            self.repository.update,
            job_id,
            JobStatus.FAILED,
            100,
            error_code="GENERATION_FAILED",
            error_message="Video generation failed after all retry attempts",
        )
        self.failed_total += 1
        self.generation_seconds_total += time.monotonic() - started

    @staticmethod
    def _sha256(path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()


def new_job_id() -> str:
    return "vid_" + uuid.uuid4().hex


def new_request_id() -> str:
    return "req_" + uuid.uuid4().hex
