# Synthetic load testing

Use an isolated GeoPulse stack with empty or disposable data. The benchmark creates its own synthetic tenant and trackers. It obeys registration and device provisioning limits, including waiting for `Retry-After` during a 1,000-device provision. It prints a JSON report and exits with an error when an ingestion request fails or any subscriber misses accepted points at the drain deadline.

From a checkout with the API's Python test dependencies and the local stack running:

```sh
PYTHONPATH=apps/api:apps:packages python scripts/load-test.py \
  --url http://localhost:8000 --ws ws://localhost:8000/api/v1/realtime --origin http://localhost \
  --devices 100 --concurrency 32 --ticks 5 --interval 2 --clients 3 --output benchmark-100.json

PYTHONPATH=apps/api:apps:packages python scripts/load-test.py \
  --url http://localhost:8000 --ws ws://localhost:8000/api/v1/realtime --origin http://localhost \
  --devices 1000 --concurrency 32 --ticks 1 --interval 4 --clients 3 --batch-size 2 \
  --drain-timeout 165 --output benchmark-1000.json
```

Set `BENCHMARK_DATABASE_URL` to a disposable instance only if the client can reach PostgreSQL. The database probe uses a bounded warm spatial query against the new tenant and measures server outbox creation-to-publication for processed GPS and fence events. For a local Linux deployment, pass `--process api=PID --process worker=PID --process valkey=PID` to measure each process's CPU delta and lifetime peak RSS. These counters omit PostgreSQL child CPU, GPU, Compose overhead and processes that were not named.

HTTP latency starts once the client acquires a concurrency slot. WebSocket time starts when the HTTP request is sent and ends on a subscribed client's receipt. Warm query probes omit their first request. Batch events have distinct recorded timestamps. Backlog depth and oldest age are sampled approximately four times per second when the connection pool and API are available. Schedule cadence describes how often ticks were requested; a saturated system can run a tick longer than that interval. One warmup tick precedes the measurement and may leave queued work. Histograms report p50/p95/p99 with the number of samples.

The [original 100-device report](load-test-result.json) is preserved as earlier evidence. Short local results describe the specific workload and host. Production capacity, sustained overload, storage growth, multiple regional deployments and worker sharding require separate tests.

## Portfolio measurements

Both completed runs used code `e42eaf3959b70e5a52313d6503f63012c9bc6a8b` on an Intel i5-1035G1 with eight logical CPUs and 15,763 MiB RAM, a single API and worker, PostgreSQL 18.6/PostGIS 3.6.4 and Valkey 9.1.2. Three WebSocket clients received every accepted fix. The database stored 600 baseline fixes and 4,000 batch fixes including warmup. Both runs used HTTP concurrency 32.

| Workload | Requests / accepted GPS fixes | HTTP p95 | WebSocket end-to-end p95 | Sampled peak outbox |
|---|---:|---:|---:|---:|
| 100 devices, single fix | 500 / 500 | 1.798 s | 8.286 s | 372 |
| 1,000 devices, two fixes per batch | 1,000 / 2,000 | 1.665 s | 51.014 s | 3,852 |

The longer delivery latency at 1,000 devices exposes the backlog of the single ordered worker. The tested run drained in 74.515 seconds from the first measured tick. This is finite-workload evidence. An earlier 1,000-device attempt lost its loopback service when the shell ended and preserved an incomplete report with zero subscriber receipts. The completed workloads used independently managed services and a fresh database.

[100-device report](benchmarks/portfolio-100-single.json) · [1,000-device report](benchmarks/portfolio-1000-batch.json) · [Interrupted attempt](benchmarks/portfolio-1000-interrupted.json)
