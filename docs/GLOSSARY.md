# GeoPulse Glossary

Project terminology for the GeoPulse API, worker, web dashboard, mobile tracker, and operational documentation.

## A

- **API key** — A workspace-scoped, expiring credential with explicit read/write scopes. It is distinct from a device token and a user session.
- **At-least-once publication** — The outbox delivery guarantee: a committed event remains eligible for publication until acknowledged. A crash after publish but before acknowledgement can cause the same event ID to be published again; consumers should deduplicate it.

## C

- **Canonical GPS sample** — The deterministic sample selected when multiple accepted fixes share the same `recorded_at` timestamp. Historical repair uses the smallest event UUID to choose consistently.
- **Current device snapshot** — The latest accepted live position and status for a device. Its timestamp and coordinates are monotonic and are not moved backwards by late GPS fixes.

## D

- **Device pairing** — The process of associating a tracker with a GeoPulse device identity and its device credential. Offline samples remain bound to the original server and pairing.
- **Device token** — A device-specific credential that permits GPS ingestion and heartbeat operations for that device; it does not grant access to operator APIs or other devices.
- **Dwell event** — A geofence event recorded when a device remains inside a fence for at least the configured dwell duration, based on recorded GPS samples.

## G

- **Geofence** — A workspace-owned geographic area, stored as a PostGIS multipolygon, used to detect recorded entry, dwell, and exit transitions.
- **GPS event** — An accepted location sample with a stable event UUID, device identity, coordinates, and timestamps. `recorded_at` is when the tracker says the fix occurred; `received_at` is when GeoPulse accepted it.

## H

- **Historical reconciliation** — A bounded, retryable worker operation that repairs derived metrics and closed operational intervals using retained GPS history, without rewinding the current device snapshot or rewriting past alert/webhook delivery history.
- **Haversine distance** — A spherical great-circle distance calculation used by GeoPulse's stop-ordering heuristics. It is not road distance and should not be presented as such.
- **History cutoff** — A timestamp such as `motion_policy_since` or `history_since` that prevents a current motion policy or geofence configuration from being projected onto GPS recorded before that configuration became effective.

## K

- **Keyset pagination** — Historical paging that advances using stable ordering keys (such as recorded timestamp and event ID) rather than an offset that can shift as new rows arrive.

## O

- **OSRM** — Open Source Routing Machine, used by the optional road-routing integration to return road-network distance and estimated duration from a prepared routing graph.
- **Outbox / transactional outbox** — A PostgreSQL table written in the same transaction as the domain change. A worker later publishes its committed event to Redis and downstream consumers, avoiding a database/Redis dual-write gap.

## P

- **PostGIS** — The PostgreSQL spatial extension used for geographic storage, GiST indexes, distance calculations, and geofence geometry predicates.
- **Pending reconciliation job** — A workspace/device/UTC-day job that coalesces late GPS repair requests and stores the affected historical interval for bounded processing.

## R

- **Recorded time** — The tracker-provided UTC event time (`recorded_at`). It is used for chronological replay and historical calculations; it is not the same as server receipt time.
- **Received time** — The server acceptance time (`received_at`), useful for ingestion latency and operational diagnostics.
- **Retention window** — The workspace-configured period during which raw GPS and derived history remain eligible for normal queries and repair.

## U

- **UTC day** — A calendar day evaluated in Coordinated Universal Time. Daily GPS distance aggregates and reconciliation jobs use UTC boundaries, independent of a user's local timezone.

## W

- **WebSocket ticket** — A short-lived, single-use credential issued after workspace authorization for a browser realtime connection. It is not a reusable access JWT.
- **Workspace** — The tenant boundary represented by an organization. Operational records, devices, geofences, API keys, and queries are scoped to a workspace; composite foreign keys reinforce ownership at the database layer.
