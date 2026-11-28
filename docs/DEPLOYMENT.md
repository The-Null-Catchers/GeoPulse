# Deployment

## Local demonstration

1. Install Docker/Compose v2, then run `python3 scripts/init-env.py`.
2. Run `docker compose up -d --build --wait`. A one-shot migration service applies versioned SQL before API/worker start.
3. Run `docker compose run --rm simulator` to register the demo and stream real updates.
4. Visit `http://localhost`; use generated simulator credentials from `.env`.
5. Inspect `docker compose logs -f api worker simulator` without publishing them unredacted.

Ports: Caddy 80/443, API 8000 and web 3000 on host loopback only. PostGIS and Redis are internal. App health endpoints `/health` and `/ready` separate liveness from database/Redis availability. Worker heartbeat healthcheck detects a stalled or disconnected loop. PostGIS, Redis and Caddy use named persistent volumes.

## HTTPS environment

Set `SITE_ADDRESS=geo.example.org`, point its DNS at your host, set `CORS_ORIGINS=https://geo.example.org`, and `COOKIE_SECURE=true`. Caddy manages HTTPS. Replace generated demo credentials or omit simulator variables for a production deployment. Keep `.env` outside git, mode 0600, and source deployment secrets through your host's secret manager where available. `JWT_SECRET` must be at least 32 characters; generated value is longer.

Configure resource limits and host firewalls, automated database backups, tested restore, alerting and tile-provider terms before serving real operational data. Restrict access to the internal API/metrics network. Monitor outbox age, not only API HTTP health. Migration rollback is not automated; test migrations on a restored staging backup before deployment. Remote CI built both application images and started the Compose stack. A production host deployment and backup/restore drill remain unverified.

## Basemap configuration

The browser defaults to OpenStreetMap raster tiles for a small interactive demo. Use `NEXT_PUBLIC_TILE_URL` and `NEXT_PUBLIC_TILE_ATTRIBUTION` to configure a self-hosted or licensed XYZ service, then rebuild the web image. These are public browser build settings, not secret credentials. CSP permits that tile origin. Dark mode mutes the raster layer; it does not rely on an unconfigured CARTO API key. Keep visible attribution and comply with the [OSMF tile policy](https://operations.osmfoundation.org/policies/tiles/): no bulk/offline download, normal browser caching and an origin Referer. OSM has no availability SLA and should not be treated as a production fleet basemap contract. Mobile provider configuration remains a follow-up.

## Webhooks

The environment generator creates `WEBHOOK_ENCRYPTION_KEY`. Keep it stable across replicas, backups and restarts; losing it prevents existing hooks from signing. Set `WEBHOOK_ALLOWED_HOSTS` to a comma-separated exact list of approved public receiver hosts. An empty list disables destination provisioning. The dedicated `webhook-worker` handles delivery without blocking spatial processing. See [WEBHOOKS.md](WEBHOOKS.md) for retries and receiver validation.

## Routing data

`routing` is optional and off by default. Obtain an appropriate `.osm.pbf` regional extract under your license and prepare a version-compatible OSRM MLD dataset in `routing-data`:

```sh
mkdir -p routing-data
# Place your region.osm.pbf here first.
docker run --rm -v "$PWD/routing-data:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 \
  osrm-extract -p /opt/car.lua /data/region.osm.pbf
docker run --rm -v "$PWD/routing-data:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 \
  osrm-partition /data/region.osrm
docker run --rm -v "$PWD/routing-data:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 \
  osrm-customize /data/region.osrm
```

Set `ROUTING_URL=http://routing:5000`, then run `docker compose --profile routing up -d`. The required full dataset consists of multiple `.osrm*` files; do not mount only the main file. Route API returns 503 when engine is absent/unavailable and 422 for no usable road route. The dated regional probe below verifies dataset preparation and the adapter with the official native binaries.

## Monitoring

`docker compose --profile monitoring up -d` starts Prometheus on loopback 9090. Metrics include pending outbox count/age, worker heartbeat age and approximate connected WebSockets. Grafana dashboards, system exporters, request-duration histograms and error-reporting integration are pending. Prometheus is not a substitute for PostgreSQL backup/restore monitoring.

## Mobile

Follow `apps/mobile/README.md`, generate platform folders, run `python3 scripts/mobile-bootstrap.py`, then analyze/test and verify consent, GPS, loss/reconnect and stop controls on physical Android/iOS devices. Do not publish the Flutter application as background-capable until platform services and lifecycle tests are implemented.

## Reproduce the verified OSRM road probe

The checked road extract is Geofabrik's `monaco-261126.osm.pbf` from November 26, 2026. It contains public road topology. The two probe waypoints are arbitrary and contain no tracked vehicle history. [Geofabrik Monaco download](https://download.geofabrik.de/europe/monaco/)

```sh
mkdir -p routing-data
curl --fail --location \
  https://download.geofabrik.de/europe/monaco-261126.osm.pbf \
  --output routing-data/region.osm.pbf
printf '%s  %s\n' \
  067dec5ead9030f4554f49b3b138e9f2357ffef3327c9a808b3426c45b551b3a \
  routing-data/region.osm.pbf | sha256sum -c -
```

Run the three preparation commands above, then start the routing profile with `ROUTING_URL=http://routing:5000`. With a dispatcher token and synthetic workspace, send this body to `POST /api/v1/routes`.

```json
{"name":"Synthetic OSRM probe","waypoints":[[7.42068,43.7326],[7.4257,43.7412]]}
```

Read back the route from `GET /api/v1/routes`. The pinned OSRM 5.27.1 car profile returned 1,599.3 m of road distance, 178.1 seconds of estimated travel time and 196 geometry vertices. GeoPulse persisted the same values with provider `osrm`. The Haversine distance between these waypoints is 1,037.85 m. The OSRM profile estimates travel time from the graph and has no traffic feed. The measurement used the official Linux release binaries and tagged car profile on loopback. The optional Docker routing image had no independent local run. [OSRM release](https://github.com/Project-OSRM/osrm-backend/releases/tag/v5.27.1)
