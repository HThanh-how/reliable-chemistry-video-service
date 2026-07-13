from concurrent.futures import ThreadPoolExecutor

import pytest

from chemistry_video.domain import JobStatus
from chemistry_video.repository import IdempotencyConflictError, SqliteJobRepository


def make_repository(tmp_path):
    repository = SqliteJobRepository(tmp_path / "jobs.db")
    repository.initialize()
    return repository


def test_claim_is_atomic_across_workers(tmp_path):
    repository = make_repository(tmp_path)
    for index in range(20):
        repository.create(f"job-{index}", "query", "ph-scale", None)

    with ThreadPoolExecutor(max_workers=8) as pool:
        claimed = list(pool.map(lambda _: repository.claim_next(), range(20)))

    ids = [job.id for job in claimed if job]
    assert len(ids) == 20
    assert len(set(ids)) == 20
    assert repository.queue_depth() == 0


def test_recovery_requeues_interrupted_processing(tmp_path):
    repository = make_repository(tmp_path)
    repository.create("job-1", "query", "ph-scale", None)
    assert repository.claim_next().status == JobStatus.PROCESSING
    assert repository.recover_interrupted() == ["job-1"]
    assert repository.get("job-1").status == JobStatus.QUEUED


def test_status_counts_include_more_than_one_page(tmp_path):
    repository = make_repository(tmp_path)
    for index in range(125):
        repository.create(f"job-{index}", "query", "ph-scale", None)
    counts = repository.count_by_status()
    assert counts[JobStatus.QUEUED] == 125


def test_idempotency_key_is_bound_to_request_fingerprint(tmp_path):
    repository = make_repository(tmp_path)
    original, created = repository.create(
        "job-1", "How does the pH scale work?", "ph-scale", "learner-request"
    )
    replay, replay_created = repository.create(
        "job-2", "How does the pH scale work?", "ph-scale", "learner-request"
    )

    assert created is True
    assert replay_created is False
    assert replay.id == original.id
    with pytest.raises(IdempotencyConflictError):
        repository.create(
            "job-3",
            "Why do atoms form covalent bonds?",
            "covalent-bonds",
            "learner-request",
        )


def test_idempotent_create_handles_independent_repository_race(tmp_path):
    path = tmp_path / "jobs.db"
    repository = SqliteJobRepository(path)
    repository.initialize()

    def create(index):
        independent_repository = SqliteJobRepository(path)
        return independent_repository.create(
            f"job-{index}", "How does the pH scale work?", "ph-scale", "shared-key"
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(create, range(20)))

    assert sum(created for _, created in results) == 1
    assert len({job.id for job, _ in results}) == 1
