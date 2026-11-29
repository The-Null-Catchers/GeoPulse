ALTER TABLE distance_reconciliation_jobs
 ADD COLUMN attempts int NOT NULL DEFAULT 0,
 ADD COLUMN available_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX distance_jobs_available ON distance_reconciliation_jobs(available_at,requested_at);
