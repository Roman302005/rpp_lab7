CREATE TABLE counters (
    name  VARCHAR(50) PRIMARY KEY,
    value BIGINT NOT NULL DEFAULT 0
);
INSERT INTO counters (name, value) VALUES ('visits', 0);

CREATE TABLE job_runs (
    id          SERIAL PRIMARY KEY,
    slot        TIMESTAMPTZ NOT NULL UNIQUE,
    instance_id VARCHAR(50) NOT NULL,
    started_at  TIMESTAMPTZ NOT NULL
);
