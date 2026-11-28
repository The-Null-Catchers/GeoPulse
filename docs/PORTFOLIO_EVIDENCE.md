# GeoPulse portfolio evidence

## Starting revision and implementation audit

Main started at `579d9ab8e73ba8f596eca11391477a66cf766569`. Its successful CI run reported 102 backend tests, seven Playwright scenarios, Flutter analysis and tests, and successful web, dependency, Docker and secret-scan jobs. The previous successful main revision was `61d4628ebba279863ce794f8db5bee0389de7bfc`. These runs establish the baseline. [Exact baseline CI](https://github.com/The-Null-Catchers/GeoPulse/actions/runs/44512013357) · [Previous main CI](https://github.com/The-Null-Catchers/GeoPulse/actions/runs/44443389105)

The audit covered the project documentation, migrations 001–006, API and SQL selectors, spatial and webhook workers, Redis gateway, simulator, Next.js and MapLibre sources, Flutter application, GitHub Actions and tests. The existing pipeline, keyset replay, outbox, signed delivery, foreground tracker, spatial filters and distance repair operated at baseline. Historical trip, stop and geofence rows stayed in arrival order. Fence editing, crossing alerts, a clean-start depot scenario and a verified road provider probe were missing. The mobile review identified a risk of reusing pending GPS after changing the tracker credentials or API host. The branch binds the queue to its original pairing.

High-priority debt includes incomplete historical configuration versioning, dense-history repair, one-worker throughput, lack of durable live client cursors, offline database encryption, physical-device lifecycle, richer assignment and route UI, and independent security review.

## Checks

The current PR head after the migration-boundary fix is `b6f0c27994855d14fedae8d934cd35b20dba3465`. The final-head CI for this revision is running; the previously completed seven-job run below belongs to the prior head. All seven required GitHub Actions jobs passed on that exact revision in [final-head CI run 46154065228](https://github.com/The-Null-Catchers/GeoPulse/actions/runs/46154065228); the backend log records 109 passed and one deprecation warning. The run also published a [browser-evidence artifact from the final head](https://github.com/The-Null-Catchers/GeoPulse/actions/runs/46154065228/artifacts/15267026449). The checked-in screenshot fixture records capture SHA `790b9a670699c066ffffc9223f3c063db1118fa3`; the completed benchmark JSONs record source SHA `e42eaf3959b70e5a52313d6503f63012c9bc6a8b`, and the interrupted workload records `790b9a670699c066ffffc9223f3c063db1118fa3`. The walkthrough recording also identifies its earlier backend SHA. These remain historical, provenance-labelled artifacts and are not represented as captures or benchmarks from the final PR head. [Pull request checks](https://github.com/The-Null-Catchers/GeoPulse/pull/19/checks)

| Area | Executed evidence |
|---|---|
| Backend | Clean migrations 001–009, Ruff, mypy, **109 passed** in Python 3.12 against PostgreSQL 18.6/PostGIS 3.6.4 and Valkey 9.1.2. One Starlette TestClient/httpx deprecation warning. |
| Browser | Node 22.23.5, locked npm dependencies, TypeScript and Next.js production build. **13 unit tests** and **7 Playwright scenarios** passed locally. The Compose Playwright job independently passed all seven. |
| Mobile | Flutter 3.47.6 in GitHub Actions. Analyzer, four tests and a debug Android APK build passed in the implementation CI. Physical Android/iOS tests and the unsigned iOS build remain open. |
| Infrastructure | `docker compose config --quiet` passed locally. Local Docker daemon access was unavailable. Both image builds and clean Compose startup passed in GitHub Actions. |
| Security | Existing tenant/RBAC, refresh reuse, device credential, API-key and real TLS webhook tests passed in the backend suite. The branch adds closed-range repair, queue ownership, retry and malformed outbox tests. |

Backend regression covers a corrected historical trip start/end, stop arrival/departure and geofence entry/dwell from late GPS, stable events on a duplicate retry and repeated backfill, unchanged position and alerts, rollback and retry after interruption, and history deletion. The browser checks actual WebSocket delivery with REST polling blocked and queries rendered MapLibre layer features. [Security and privacy](SECURITY.md) · [Webhook controls](WEBHOOKS.md)

## Synthetic database walkthrough

A disposable instance accepted eight depot fixes and recognized all eight duplicates. The companion simulator accepted 95 fixes with zero HTTP errors across 19 devices during a ten-second run. A PostGIS query verified 20 registered devices and exactly eight depot fixes. The depot data used `2026-11-27` in UTC.

| Projection | Stored time |
|---|---|
| Geofence entry | 12:00:10 |
| Geofence dwell | 12:00:40 |
| Geofence exit | 12:03:50 |
| Stop | 12:00:20–12:03:50 |
| Completed trip | 12:00:00–12:03:20 |
| Next trip | 12:03:50, open |

The regional routing probe separately returned 1,599.3 m, 178.1 estimated seconds and 196 geometry vertices using OSRM 5.27.1 and a SHA-256-verified Geofabrik extract. Reading the created route from GeoPulse confirmed the provider and stored metrics. [Regional OSRM verification](DEPLOYMENT.md#reproduce-the-verified-osrm-road-probe)

## Browser evidence

These five captures came from the synthetic Playwright fixture on the hosted-loopback production build with Chrome 158.0.8127.88 at a 1,440 × 1,000 CSS-pixel viewport. The fixture provisions four synthetic vehicles, persists five dated fixes for the replay vehicle and verifies that resending those fixes adds zero rows. Screenshots contain the real rendered UI and OpenStreetMap tiles. The workflow publishes the browser output. The checked-in fixture JSON records the browser version, timestamps and source SHA. The mobile UI has no hardware capture.

- [Live fleet](screenshots/portfolio/portfolio-live-fleet.png)
- [Device detail](screenshots/portfolio/portfolio-device.png)
- [Geofence configuration](screenshots/portfolio/portfolio-geofences.png)
- [Historical replay and stops](screenshots/portfolio/portfolio-historical-replay.png)
- [Operational alerts](screenshots/portfolio/portfolio-alerts.png)
- [Browser fixture provenance](screenshots/portfolio/browser-fixture.json)
- [74-second recorded walkthrough](screenshots/portfolio/geopulse-demo.mp4)

The recording used the same web build, backend commit `e42eaf3959b70e5a52313d6503f63012c9bc6a8b`, and fresh simulator data. It shows the 20-device fleet, an open exit alert and both recorded stop endpoints. Sign-in frames were trimmed.

## Performance

The workload provisions isolated synthetic workspaces, sends single or batch GPS requests, counts unique receipts for each authenticated subscriber and samples the durable outbox backlog. PostgreSQL timing probes measure a warm bounded PostGIS radius query and outbox creation-to-publication latency for GPS and fence events. HTTP probes measure nearby lookup and a bounded historical page. The JSON includes exact source, hardware, request counts, warmup, concurrency, percentiles, errors, subscriber receipts and named process statistics. Both completed workloads reported zero request errors and full delivery to three subscribers. The 100-device run accepted 500 measured points with WebSocket p95 of 8.286 seconds. The 1,000-device batch run accepted 2,000 measured points with WebSocket p95 of 51.014 seconds and 3,852 sampled peak pending rows. The worker drained the finite test, while the latency shows the current scaling limit. [Method and commands](LOAD_TESTING.md) · [100-device JSON](benchmarks/portfolio-100-single.json) · [1,000-device JSON](benchmarks/portfolio-1000-batch.json)

## Remaining validation

Open work includes independent security review and encrypted mobile location storage, physical Android and iOS lifecycle, iOS build evidence, wider historical configuration repair, delivery cursors, sustained load and horizontal worker scale. The native routing probe validates the graph and adapter. Optional OSRM container startup and larger road extracts need separate verification. No production instance was deployed.
