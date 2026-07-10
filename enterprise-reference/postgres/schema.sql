BEGIN;

CREATE TYPE video_job_status AS ENUM ('queued', 'processing', 'completed', 'failed', 'cancelled');

CREATE TABLE video_jobs (
    id text PRIMARY KEY CHECK (id ~ '^vid_[0-9a-f]{32}$'),
    tenant_id uuid NOT NULL,
    idempotency_key text,
    learner_query text NOT NULL CHECK (char_length(learner_query) BETWEEN 5 AND 200),
    topic text NOT NULL,
    classifier_version text NOT NULL,
    classification_confidence numeric(4,3) NOT NULL CHECK (classification_confidence BETWEEN 0 AND 1),
    classification_reason text NOT NULL,
    status video_job_status NOT NULL DEFAULT 'queued',
    progress smallint NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    traceparent text,
    attempts smallint NOT NULL DEFAULT 0,
    error_code text,
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    version integer NOT NULL DEFAULT 1,
    UNIQUE (tenant_id, idempotency_key)
);

CREATE INDEX video_jobs_tenant_created_idx ON video_jobs (tenant_id, created_at DESC);
CREATE INDEX video_jobs_claim_idx ON video_jobs (created_at) WHERE status = 'queued';

CREATE TABLE generation_attempts (
    id bigserial PRIMARY KEY,
    job_id text NOT NULL REFERENCES video_jobs(id) ON DELETE CASCADE,
    attempt_number smallint NOT NULL,
    provider text NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    outcome text,
    cost_usd numeric(12,6) NOT NULL DEFAULT 0,
    UNIQUE (job_id, attempt_number)
);

CREATE TABLE video_artifacts (
    job_id text PRIMARY KEY REFERENCES video_jobs(id) ON DELETE CASCADE,
    object_key text NOT NULL UNIQUE,
    sha256 char(64) NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    duration_seconds numeric(8,3) NOT NULL,
    content_type text NOT NULL DEFAULT 'video/mp4',
    generator_version text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE outbox_events (
    id uuid PRIMARY KEY,
    aggregate_id text NOT NULL REFERENCES video_jobs(id) ON DELETE CASCADE,
    event_type text NOT NULL,
    event_version smallint NOT NULL,
    payload jsonb NOT NULL,
    traceparent text,
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz
);

CREATE INDEX outbox_unpublished_idx ON outbox_events (created_at) WHERE published_at IS NULL;
COMMIT;

