ALTER TABLE distance_reconciliation_jobs
 ADD COLUMN history_start timestamptz,
 ADD COLUMN history_end timestamptz,
 ADD CHECK ((history_start IS NULL AND history_end IS NULL)
          OR (history_start IS NOT NULL AND history_end IS NOT NULL AND history_start <= history_end));

ALTER TABLE organizations ADD COLUMN motion_policy_since timestamptz;
ALTER TABLE geofences ADD COLUMN history_since timestamptz;
ALTER TABLE geofences ALTER COLUMN history_since SET DEFAULT now();
ALTER TABLE geofences ADD COLUMN alert_on_transition boolean NOT NULL DEFAULT false;
CREATE INDEX geofence_state_fence ON geofence_state(workspace_id,geofence_id);
CREATE INDEX trip_repair_time ON trips(workspace_id,device_id,started_at);
