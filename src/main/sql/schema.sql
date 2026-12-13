BEGIN;

CREATE TABLE IF NOT EXISTS runs (
    id uuid PRIMARY KEY,
    started_at timestamptz NOT NULL DEFAULT now(),
    parameters jsonb NOT NULL,
    statistics jsonb
);

CREATE TABLE IF NOT EXISTS solutions (
    run_id uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    position bigint NOT NULL CHECK (position > 0),
    payload jsonb NOT NULL,
    PRIMARY KEY (run_id, position)
);

COMMIT;
