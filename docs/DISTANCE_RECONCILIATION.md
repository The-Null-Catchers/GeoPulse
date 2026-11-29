# Late GPS reconciliation

Offline batches preserve original GPS timestamps. The live processor ignores older and equal-time samples for current position, presence, live fence state and route checks. The same transaction queues daily distance repair for two UTC days and records the affected timestamp range in the first day's job. Repeated requests coalesce by workspace, device and day. Migrations 007 and 009 extend the existing queue without rewriting earlier migrations.

## Calculation and delivery

The worker repairs one device-day per transaction, after that device's unprocessed location outbox has drained. It also checks jobs during idle loops and every maintenance cycle. PostgreSQL device locks serialize repairs against ingestion and history erasure; the processor's advisory lock prevents concurrent incremental metric writes. A second job check after obtaining the device lock prevents an erased job from recreating history.

PostGIS calculates spheroidal `ST_Distance` in meters between timestamp-ordered samples. Equal timestamps use the smallest event UUID as a deterministic canonical sample. Segments must have a positive duration no greater than the workspace's `offline_seconds`; jumps exceeding `150 * seconds + accuracy` meters are excluded, matching the live distance guard. The incoming segment belongs to its ending sample's UTC day. A lookback of `offline_seconds` includes the preceding sample at midnight. The configuration caps this threshold at 86,400 seconds, so a late point can change only its own day and the following day.

The worker replaces each daily metric rather than adding it, and changes only the distance field of a matching current device snapshot. Position, timestamp, operational state and alerts never rewind. Updating metrics, removing the job and emitting `metrics.updated` into the transactional outbox commit together. Database/publication failures roll back and retain the job for retry. Redis delivery uses the existing at-least-once outbox. The dashboard refreshes metrics on that event and every 30 seconds.

## REST and dashboard

- `GET /api/v1/analytics/distance?start=2026-10-01&end=2026-10-07&device_id=<uuid>` returns up to 90 inclusive UTC days, including zero-activity days. Omit `device_id` for workspace totals. Each row includes `date`, `distance_m` and `pending_devices`.
- `POST /api/v1/analytics/distance/recalculate?start=2026-10-01&end=2026-10-07&device_id=<uuid>` queues an administrative backfill of retained data, including a successor day. It requires Admin/Owner authorization, audits the requested range and scope, rejects future dates and returns 202 only after jobs persist. Add `include_history=true` to request bounded trip, stop and geofence repair in the selected dates.
- Both endpoints validate tenant ownership. Read-scoped API keys can fetch aggregates but cannot request a rebuild.
- Analytics shows daily distance, relative activity meters, a device/date filter and pending recalculation. Device options currently use the dashboard's first 1,000 loaded devices; entire-workspace aggregate queries have no such fleet limit.
- Overview's distance total now uses daily metrics instead of trip distances; device lists show zero for yesterday's cached total.

## Closed operational intervals

- Trip and stop repair requires a recorded GPS gap larger than `offline_seconds` on both sides of a continuous run. It reuses the worker's motion thresholds and PostGIS distance checks. Rows crossing an ambiguous legacy boundary remain in place.
- Geofence repair runs between known exterior samples under the current version of an enabled fence. Entry, dwell and exit use actual stored fixes, including boundary points. Changing the geometry, dwell threshold or enabled state resets live state and prevents using the changed configuration to project older history. Motion policy edits similarly fence off earlier runs.
- Migration 007 backfills `motion_policy_since` for existing workspaces and `history_since` for existing fences at rollout time, then makes both columns non-null with defaults for new rows. This prevents the current configuration from being applied to GPS recorded before the migration. Later motion-policy or fence changes advance the corresponding cutoff.
- A job reads at most 2,049 raw fixes from its affected range plus one day of context in each direction. When the number exceeds 2,048, operational repair skips the oversized window and daily distance can still be fixed. Geofence repair runs in workspaces with up to 32 enabled fences. Repair uses the smallest event UUID at any shared timestamp. The live snapshot keeps the first processed point at that timestamp.
- Changed rows and a workspace-scoped `history.reconciled` event commit together. Unchanged geofence events and motion boundaries keep their IDs. Repairs leave current motion and fence state in place. Past alert records, webhook payloads and route assignments keep their original operational history.

## Privacy, scale and limits

Device deletion cascades jobs; explicit history erasure removes them under the same device lock as raw/derived history. Repairs discard dates outside retention and exclude expired GPS samples even before chunked retention cleanup removes them. Queries read one device-day plus a bounded lookback using the existing workspace/device/time index, run with a ten-second statement timeout and keep data inside PostgreSQL. This bounds calendar work, not the number of points in an unusually dense device-day. Sustained ingestion can postpone repairs until the device queue drains; pending counters disclose this. Prometheus exposes `geopulse_distance_reconciliation_pending` and `geopulse_distance_reconciliation_oldest_age_seconds`. Chunked aggregation, fairness for repeated timeouts and a large-dataset soak remain future scale work.

The worker gives each repair ten seconds. A timeout rolls back the job's writes and defers it by 15 seconds, increasing up to five minutes on repeat failures. Other eligible device-days can run while the job waits. Prometheus exposes pending distance repair count and age. Continuous spans without observed boundaries, open visits, disabled or older fence configurations, oversized windows and older motion settings remain outside this repair path. A later administrative backfill can revisit retained intervals once the needed closing fixes exist. GPS distance is sampled movement. Odometer distance and matched road distance have separate meanings.

## Validation

Real-PostGIS tests cover a late detour, duplicate retry, replacement backfill, UTC midnight, continuity gaps, impossible jumps, pending-location deferral, history erasure, tenant isolation, read-key permission, range validation and rollback/retry. Tests also cover transaction interruption during operational repair, retry deferral, matching geofence and stop timestamps, and exact repeat backfills. Playwright uploads actual out-of-order GPS, observes the corrected daily total in the dashboard and checks that the live position stays at the latest sample. Local checks skip integration tests when PostGIS/Redis are unavailable; remote CI evidence is recorded on the PR.
