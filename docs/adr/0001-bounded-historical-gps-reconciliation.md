# ADR 0001: Bounded Historical GPS Reconciliation

- **Date:** 2026-11-29
- **Status:** Accepted
- **Related implementation:** GeoPulse PR [#19](https://github.com/The-Null-Catchers/GeoPulse/pull/19)
- **Related documentation:** [Late GPS reconciliation](../DISTANCE_RECONCILIATION.md), [Realtime delivery](../REALTIME.md), [Case study](../CASE_STUDY.md)

## Context

GPS fixes can arrive late or out of order when a tracker is offline and later uploads a buffered batch. GeoPulse needs to preserve the actual recorded timeline for daily distance, closed trips/stops, and eligible geofence visits.

At the same time, the current device snapshot is used by the live map and operational controls. Replacing that snapshot with an older fix would move a vehicle backwards and could corrupt presence, live geofence state, and route checks. Recomputing all history synchronously on each late point would also create unbounded request latency and long-running database work.

Historical calculations depend on the motion thresholds and geofence configuration that were effective when the GPS was recorded. Applying a newly edited policy or fence geometry to older history can create events that were never observed under that configuration.

## Decision

Use an asynchronous, bounded historical reconciliation path while keeping live state monotonic.

1. Accept and deduplicate GPS samples by device/event UUID. Preserve both tracker `recorded_at` and server `received_at`.
2. Keep the current device snapshot monotonic: older or equal-time samples do not rewind live position, presence, or live operational state.
3. Coalesce repair requests into workspace/device/UTC-day jobs and retain the affected historical interval.
4. Process repairs in the worker after the device's pending location outbox has drained. Serialize repair with ingestion and history erasure using PostgreSQL device-scoped locking; keep derived writes, reconciliation notification, and job completion in the same transaction.
5. Recalculate daily distance by replacement, not additive increments, using deterministic timestamp ordering, UTC-day boundaries, continuity limits, and the existing implausible-jump guard.
6. Repair only closed motion runs and fence visits with observed boundaries. Bound the history sample count, fence count, and statement time; defer failed or timed-out jobs for retry instead of blocking unrelated work indefinitely.
7. Use deterministic event identities and preserve IDs for unchanged derived events. Do not rewrite past alerts, webhook payloads, or delivery attempts as a side effect of repairing history.
8. Persist configuration cutoffs. Migration 007 backfills `motion_policy_since` and `history_since` for existing records and makes them non-null; later policy or fence changes advance the relevant cutoff. Current configuration must not be projected onto GPS recorded before its cutoff.
9. Keep explicit history erasure coordinated with pending jobs so deleted GPS cannot be recreated by a later retry.

PostgreSQL/PostGIS remains the durable source of truth. Redis/WebSockets deliver live notifications and are not the authoritative history store.

## Rationale

This design separates two different needs:

- **Live operational state** favors a monotonic, promptly updated snapshot.
- **Historical truth** favors recorded-time ordering and repair after late samples arrive.

A durable job queue makes repair observable and retryable without extending the GPS ingestion request. Per-device/day work and hard bounds limit lock duration and database resource use. Configuration cutoffs prevent retrospective reinterpretation after an operator changes a fence or motion policy.

The transactional outbox keeps GPS acceptance and event publication intent atomic. Transactional repair keeps derived records and the reconciliation notification consistent.

## Alternatives considered

### Rewind live state whenever an older GPS fix arrives

Rejected because a delayed sample could move the live map and operational state backwards, re-open or close the wrong live interval, and make current status dependent on upload order.

### Recompute all retained history synchronously during GPS ingestion

Rejected because cost grows with device history and request latency becomes unpredictable. It also makes ingestion vulnerable to long locks and database timeouts.

### Ignore late samples for all derived data

Rejected because daily distance and closed operational history would permanently omit valid recorded movement and transitions.

### Rebuild history using only the latest configuration

Rejected because changed motion thresholds or fence geometry would be incorrectly applied to earlier GPS. Configuration cutoffs provide an explicit boundary instead.

## Consequences, trade-offs, and risks

### Positive consequences

- Live device position remains monotonic.
- Late GPS can repair eligible daily distance and closed historical intervals.
- Retry and rollback are transactional and observable.
- Repeated samples and repeated backfills are deterministic.
- Workspace isolation and history erasure are preserved.
- Past alert and webhook delivery history remains an audit of what operators were actually notified about.

### Trade-offs and known limits

- Repair is intentionally incomplete when a historical interval lacks observed closing boundaries.
- Dense windows above the configured sample bound and workspaces above the enabled-fence bound are skipped by operational repair; daily distance has a separate repair path.
- The current implementation supports one ordered worker. Benchmark evidence shows that a large pending outbox can increase WebSocket delivery latency.
- There is no durable per-client WebSocket replay cursor; reconnecting clients refresh a REST snapshot.
- Old or changed configuration periods are not retroactively reinterpreted. A future explicit administrative backfill would need versioned configuration history and its own review.
- Physical-device tracking, encrypted mobile queue storage, representative production load, and independent security review remain separate validation requirements.

## References

- [PR #19 — historical reconciliation and portfolio walkthrough](https://github.com/The-Null-Catchers/GeoPulse/pull/19)
- [Migration 007 — operational history cutoffs](../../apps/api/migrations/007_operational_history.sql)
- [Worker reconciliation implementation](../../apps/worker/operational_history.py)
- [Reconciliation job implementation](../../apps/worker/reconciliation.py)
- [Late GPS reconciliation documentation](../DISTANCE_RECONCILIATION.md)
- [Realtime delivery guarantees](../REALTIME.md)
