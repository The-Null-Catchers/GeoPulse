# GeoPulse

GeoPulse is a self-hosted fleet operations console. It receives authenticated GPS, stores timestamped positions in PostGIS, and uses Redis and WebSockets to update a MapLibre dashboard. Dispatchers can inspect a vehicle, see its geofence crossings and replay its history.

![GeoPulse dashboard with four synthetic vehicles and native MapLibre rendering](docs/screenshots/portfolio/portfolio-live-fleet.png)

[Watch the walkthrough](docs/screenshots/portfolio/geopulse-demo.mp4) · [Run the demo](docs/PORTFOLIO_DEMO.md) · [Read the case study](docs/CASE_STUDY.md) · [Review verification evidence](docs/PORTFOLIO_EVIDENCE.md)

## Run locally

Requires Docker Engine and Compose. From a clean checkout:

```sh
python3 scripts/init-env.py
docker compose up -d --build --wait
docker compose run --rm simulator python -m simulator.main --seed --scenario depot --interval 5s
```

Open **http://localhost** and sign in using the generated `SIMULATOR_EMAIL` and `SIMULATOR_PASSWORD` in `.env`. The depot simulator emits eight GPS fixes, reports the UTC replay date and retries the same UUIDs. In another terminal, start the optional moving fleet.

```sh
docker compose run --rm simulator python -m simulator.main \
  --devices 19 --interval 2s --seconds 120 --noise 0
```

## Feature status

| Area | Available | Scope |
|---|---|---|
| Fleet | Workspace totals, clustered live map, follow and fit, team/status/type/activation filters, device registry, tracking control and token rotation | Live map loads up to 1,000 devices. Registry search and overview counts cover the workspace. |
| Geofences | Circle, Polygon and MultiPolygon, editor and enable/disable controls, entry/exit/dwell history and optional crossing alerts | Enabled fences are drawn on the map. Retrospective repair requires qualifying recorded bounds. |
| History | UTC replay windows, recorded-time playback, paged GPS and operational events, stops, trips and CSV | GPS trails break across gaps. Late points repair UTC distance and bounded closed history. |
| Realtime | Transactional outbox, stable IDs, authenticated one-use WebSocket tickets, reconnect and REST resync | One ordered worker and best-effort live clients. Client replay cursors remain open. |
| Routing | OSRM road routes, assignment, deviation and baseline ETA. Haversine stop ordering with nearest-neighbor and 2-opt | Run the optional OSRM profile with a prepared road graph. [Verified regional probe](docs/DEPLOYMENT.md#reproduce-the-verified-osrm-road-probe) |
| Developers | OpenAPI, scoped and revocable keys, audit, saved views, signed HTTPS webhooks and persisted delivery attempts | Webhooks require an approved public host and exact destination checks. |
| Mobile | HTTPS session recovery and workspace switching, polling operator map, foreground consent, SQLite retries and pairing locks | Physical-device verification, encrypted queue storage and background collection remain open. |

## Architecture

```mermaid
flowchart LR
  S["Tracker / Flutter / simulator"] --> A["FastAPI"]
  A --> P["PostgreSQL + PostGIS"]
  P --> W["Spatial worker"]
  W --> P
  W --> R["Redis Pub/Sub"]
  R --> G["WebSocket gateway"]
  G --> U["Next.js + MapLibre"]
  U --> A
  P --> H["Webhook dispatcher"]
  H --> E["Approved HTTPS receiver"]
```

The API commits GPS and outbox rows together. The worker processes ordered rows, persists spatial state and schedules webhook deliveries before publishing. PostgreSQL serves historical replay and stays authoritative when Redis is unavailable. Device credentials admit GPS; user sessions and scoped API keys grant workspace reads. [Architecture](docs/ARCHITECTURE.md) · [Late GPS](docs/DISTANCE_RECONCILIATION.md) · [Realtime](docs/REALTIME.md) · [Security](docs/SECURITY.md)

## API and verification

Open the API reference at **http://localhost:8000/docs**. [Developer examples and Python SDK](docs/DEVELOPER_EXAMPLES.md) cover device creation, single and batch ingestion, nearby search, history paging and signed delivery verification.

```sh
curl -fsS 'http://localhost:8000/api/v1/devices/nearby?lng=34.46&lat=31.51&radius=500' \
  -H "Authorization: Bearer $ACCESS" -H "X-Workspace-ID: $WORKSPACE"
```

```sh
export PYTHONPATH=apps/api:apps:packages
python -m geopulse.migrate
RUN_INTEGRATION=1 pytest -q
ruff check apps packages scripts
mypy apps/api/geopulse packages/geospatial apps/worker apps/simulator --explicit-package-bases
cd apps/web
npm ci
npm run typecheck && npm test && npm run build
```

Run integration tests against disposable PostGIS and Redis services. [Deployment and optional services](docs/DEPLOYMENT.md) · [Flutter setup](apps/mobile/README.md) · [Benchmarks](docs/LOAD_TESTING.md) · [Roadmap](PORTFOLIO_ROADMAP.md)
