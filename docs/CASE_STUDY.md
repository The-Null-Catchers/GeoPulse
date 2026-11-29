# GeoPulse case study

A dispatcher needs the last known position of a fleet, the time a vehicle entered a depot, and a history that survives a tracker losing its connection. A location fix can arrive minutes or hours after another fix from the same tracker. GeoPulse preserves when the fix was recorded and when it was received, then uses those timestamps for different decisions.

## Geospatial model

PostgreSQL stores GPS samples as WGS84 geography points. A tenant-scoped device/time index serves keyset replay, while GiST indexes serve spatial searches. PostGIS computes spheroidal GPS segment distance in meters and tests polygon coverage with `ST_Covers`, which includes boundary points. A circular geofence is stored as a buffered multipolygon. Trips and stops are projections of timestamped fixes and workspace settings. Replay loads point and event pages independently and splits trails at GPS gaps.

OSRM computes distance and estimated travel time on a configured road graph. The separate nearest-neighbor and 2-opt algorithms order stops by Haversine distance. The route ETA currently scales the provider's initial duration by the remaining route fraction and has no traffic model. [Geospatial engine](GEO_ENGINE.md)

## Ingestion and live delivery

GPS admission writes an event and an outbox row in one PostgreSQL transaction. Publishing directly to Redis from the request could leave either a committed GPS fix without processing or a live update for a rolled-back fix. The separate worker commits derived state and webhook scheduling before publishing a stable outbox ID to Redis. A Redis outage leaves the row queued. Publication can repeat after a crash between publication and its database acknowledgement, so the browser deduplicates IDs and resynchronizes its REST snapshot on reconnect.

Short-lived, one-use WebSocket tickets enforce workspace membership and origin. The API closes slow sockets so clients can reconnect. PostgreSQL remains the source of truth for replay and webhook delivery. One ordered worker is supported. Durable client cursors and sharded processing remain open work. [Realtime guarantees](REALTIME.md)

## Late samples and failure recovery

Device event UUIDs deduplicate retries. A late fix can schedule a distance update and a bounded operational repair while the live coordinates and timestamp continue forward. The repair uses the smallest event UUID at an equal timestamp, replays closed motion runs with observed gaps and closed fence visits with exterior samples, and preserves IDs for unchanged events. Its writes, notification and job removal succeed together. An interrupted transaction leaves the job available for retry. Erasure shares the device lock and clears pending jobs. Historical repairs leave past alerts and webhook delivery records as an audit of what operators received. [Repair scope and limits](DISTANCE_RECONCILIATION.md)

## Privacy and operating limits

REST scopes every operational query by workspace and role. Composite foreign keys enforce tenant ownership for relationships. Device credentials can write only their own GPS messages. The Flutter tracker asks for OS permission and explicit consent and binds buffered locations to the original HTTPS server and device token. Collection stops when the app leaves the foreground. Platform-specific continuous tracking would require visible controls, Android service lifecycle work, iOS authorization and power measurements on physical hardware.

The portfolio fixture uses synthetic coordinates and repeatable event offsets. Local load measurements describe a short workload. Independent security review, encrypted mobile queue storage, hardware tests, broad historical repair coverage and production capacity validation remain open. [Security findings](SECURITY.md) · [Verification evidence](PORTFOLIO_EVIDENCE.md)
