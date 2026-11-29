"""Measure a synthetic fleet against a disposable GeoPulse stack."""

import argparse
import asyncio
import json
import math
import os
import platform
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import websockets


def summary(values):
    ordered = sorted(values)
    return {
        "samples": len(ordered),
        **{
            f"p{percent}": round(ordered[math.ceil(len(ordered) * percent / 100) - 1], 3) if ordered else None
            for percent in (50, 95, 99)
        },
    }


def host():
    fields = Path("/proc/cpuinfo").read_text().splitlines() if Path("/proc/cpuinfo").exists() else []
    model = next((line.split(":", 1)[1].strip() for line in fields if line.startswith("model name")), None)
    return {"os": platform.platform(), "cpu": model or platform.machine(), "logical_cpus": os.cpu_count(),
            "ram_mib": round(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**20)}


def process_sample(processes):
    result = {}
    for label, pid in processes.items():
        try:
            stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            cpu = (int(stat[11]) + int(stat[12])) / os.sysconf("SC_CLK_TCK")
            peak = next(line for line in Path(f"/proc/{pid}/status").read_text().splitlines() if line.startswith("VmHWM:"))
            result[label] = (cpu, round(int(peak.split()[1]) / 1024, 2))
        except (FileNotFoundError, PermissionError, StopIteration):
            continue
    return result


async def sql_evidence(database, workspace, samples, started):
    if not database:
        return None
    async with await psycopg.AsyncConnection.connect(database) as conn:
        versions = await (await conn.execute("SELECT current_setting('server_version'), postgis_version()")).fetchone()
        latencies = []
        for index in range(samples + 1):
            before = time.perf_counter()
            await (await conn.execute(
                """SELECT device_id FROM device_status WHERE workspace_id=%s
                   AND ST_DWithin(coordinates,ST_SetSRID(ST_MakePoint(34.46,31.51),4326)::geography,2500)
                   ORDER BY device_id LIMIT 100""", (workspace,),
            )).fetchall()
            if index:
                latencies.append((time.perf_counter() - before) * 1000)
        rows = await (await conn.execute(
            """SELECT topic,extract(epoch FROM published_at-created_at)*1000
               FROM outbox WHERE workspace_id=%s AND created_at>=%s AND published_at IS NOT NULL
                 AND topic IN ('location.updated','geofence.enter','geofence.exit','geofence.dwell')""",
            (workspace, started),
        )).fetchall()
        return {
            "postgres": versions[0], "postgis": versions[1],
            "warm_radius_query_ms": summary(latencies),
            "location_outbox_create_to_publish_ms": summary([float(ms) for topic, ms in rows if topic == "location.updated"]),
            "geofence_outbox_create_to_publish_ms": summary([float(ms) for topic, ms in rows if topic != "location.updated"]),
        }


async def run(args):
    source_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()  # noqa: S603, S607
    async with httpx.AsyncClient(trust_env=False, base_url=args.url, timeout=30,
                                 limits=httpx.Limits(max_connections=args.concurrency)) as client:
        uid = uuid4().hex[:12]
        registration = await client.post("/api/v1/auth/register", json={
            "email": uid + "@load.test", "name": "Load test", "organization": "Synthetic load " + uid,
            "password": uuid4().hex,
        })
        registration.raise_for_status()
        auth = registration.json()
        workspace = auth["workspace_id"]
        headers = {"Authorization": "Bearer " + auth["access_token"], "X-Workspace-ID": workspace}
        devices = []
        for i in range(args.devices):
            while True:
                response = await client.post("/api/v1/devices", headers=headers, json={"name": f"Load device {i}"})
                if response.status_code != 429:
                    break
                await asyncio.sleep(int(response.headers.get("Retry-After", 60)))
            response.raise_for_status()
            devices.append(response.json())
        fence = await client.post("/api/v1/geofences", headers=headers, json={
            "name": "Synthetic load fence", "center": [34.46, 31.51], "radius_m": 160, "dwell_seconds": 1,
        })
        fence.raise_for_status()

        sent_at, delivery, http_latencies, errors = {}, [], [], []
        received = [set() for _ in range(args.clients)]
        backlog_samples = []
        ready = [asyncio.Event() for _ in range(args.clients)]
        semaphore = asyncio.Semaphore(args.concurrency)
        accepted = 0
        measured_start = datetime.now(timezone.utc)

        async def listen(index):
            ticket = await client.post("/api/v1/realtime/ticket", headers=headers)
            ticket.raise_for_status()
            async with websockets.connect(args.ws + "?ticket=" + ticket.json()["ticket"], origin=args.origin) as socket:
                await socket.recv()
                ready[index].set()
                async for raw in socket:
                    event = json.loads(raw)
                    if event["type"] != "location.updated":
                        continue
                    data = event["data"]
                    key = (data["device_id"], datetime.fromisoformat(data["recorded_at"]))
                    if key in sent_at and key not in received[index]:
                        received[index].add(key)
                        delivery.append((time.perf_counter() - sent_at[key]) * 1000)

        async def sample_outbox():
            while True:
                try:
                    response = await client.get("/metrics")
                    response.raise_for_status()
                    metrics = dict(line.split() for line in response.text.splitlines()
                                   if line.startswith("geopulse_outbox_"))
                    backlog_samples.append(tuple(float(metrics[key]) for key in (
                        "geopulse_outbox_pending", "geopulse_outbox_oldest_age_seconds",
                    )))
                except (httpx.HTTPError, ValueError, KeyError):
                    pass
                await asyncio.sleep(.25)

        async def send(i, tick, measure):
            nonlocal accepted
            device = devices[i]
            now = datetime.now(timezone.utc)
            points = [{
                "event_id": str(uuid4()),
                "recorded_at": (now - timedelta(milliseconds=20 * (args.batch_size - 1 - n))).isoformat(),
                "lng": 34.46 + i * .00001 + tick * .00003,
                "lat": 31.51, "speed": 8, "bearing": 90, "accuracy": 5, "source": "simulator",
            } for n in range(args.batch_size)]
            async with semaphore:
                before = time.perf_counter()
                if measure:
                    for point in points:
                        sent_at[(device["id"], datetime.fromisoformat(point["recorded_at"]))] = before
                try:
                    body = points[0] if args.batch_size == 1 else {"points": points}
                    path = "/api/v1/locations" if args.batch_size == 1 else "/api/v1/locations/batch"
                    response = await client.post(path, headers={"Authorization": "Bearer " + device["token"]}, json=body)
                    response.raise_for_status()
                    inserted = response.json()["inserted"]
                    if measure:
                        accepted += inserted
                        http_latencies.append((time.perf_counter() - before) * 1000)
                    if inserted != len(points):
                        errors.append("unexpected_acknowledgement")
                except httpx.HTTPStatusError as error:
                    errors.append(str(error.response.status_code))
                except httpx.RequestError as error:
                    errors.append(type(error).__name__)

        async def tick(number, measure):
            before = time.perf_counter()
            await asyncio.gather(*(send(i, number, measure) for i in range(len(devices))))
            await asyncio.sleep(max(0, args.interval - (time.perf_counter() - before)))

        subscribers = [asyncio.create_task(listen(i)) for i in range(args.clients)]
        sampler = None
        processes = dict(item.split("=", 1) for item in args.process)
        try:
            await asyncio.wait_for(asyncio.gather(*(event.wait() for event in ready)), timeout=30)
            for n in range(args.warmup):
                await tick(n, False)
            measured_start = datetime.now(timezone.utc)
            resources_before = process_sample(processes)
            sampler = asyncio.create_task(sample_outbox())
            started = time.perf_counter()
            for n in range(args.ticks):
                await tick(n + args.warmup, True)
            admission_seconds = time.perf_counter() - started
            until = time.monotonic() + args.drain_timeout
            while min(map(len, received), default=accepted) < accepted and time.monotonic() < until:
                await asyncio.sleep(0.1)
        finally:
            for task in subscribers + ([sampler] if sampler else []):
                task.cancel()
            await asyncio.gather(*subscribers, *([sampler] if sampler else []), return_exceptions=True)

        elapsed = time.perf_counter() - started
        resources = {
            label: {"cpu_seconds_during_run": round(after[0] - resources_before[label][0], 3),
                    "lifetime_peak_rss_mib": after[1]}
            for label, after in process_sample(processes).items() if label in resources_before
        }
        probes, probe_errors = {}, {}
        for label, path, params in [
            ("nearby_http", "/api/v1/devices/nearby", {"lng": 34.46, "lat": 31.51, "radius": 2500}),
            ("history_page_http", f"/api/v1/devices/{devices[0]['id']}/replay/points", {
                "start": (measured_start - timedelta(minutes=1)).isoformat(),
                "end": datetime.now(timezone.utc).isoformat(), "limit": 10,
            }),
        ]:
            samples = []
            failed = 0
            for index in range(args.probes + 1):
                before = time.perf_counter()
                try:
                    response = await client.get(path, headers=headers, params=params)
                    response.raise_for_status()
                except httpx.HTTPError:
                    failed += 1
                    continue
                if index:
                    samples.append((time.perf_counter() - before) * 1000)
            probes[label] = summary(samples)
            probe_errors[label] = failed
        try:
            database = await sql_evidence(os.getenv("BENCHMARK_DATABASE_URL"), workspace, args.probes, measured_start)
        except psycopg.Error as error:
            database = None
            probe_errors["database"] = type(error).__name__
        report = {
            "source_sha": source_sha,
            "host": host(), "devices": args.devices, "websocket_clients": args.clients,
            "ticks": args.ticks, "warmup_ticks": args.warmup, "interval_s": args.interval,
            "batch_size": args.batch_size, "concurrency": args.concurrency, "warm_probe_count": args.probes,
            "requests": args.ticks * args.devices, "accepted_points": accepted, "errors": errors,
            "received_per_client": list(map(len, received)),
            "elapsed_s_with_drain": round(elapsed, 3), "points_per_second_during_admission": round(accepted / admission_seconds, 3),
            "ingest_http_ms": summary(http_latencies), "websocket_end_to_end_ms": summary(delivery),
            "outbox_samples": len(backlog_samples), "outbox_max_pending": max((n for n, _ in backlog_samples), default=None),
            "outbox_max_age_seconds": max((age for _, age in backlog_samples), default=None),
            "processes": resources, "query_http_ms": probes, "probe_errors": probe_errors, "database": database,
        }
        print(json.dumps(report, indent=2))
        if args.output:
            Path(args.output).write_text(json.dumps(report, indent=2) + "\n")
        if errors or any(len(count) != accepted for count in received):
            raise SystemExit("Load test delivery/count assertion failed")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--ws", default="ws://localhost:8000/api/v1/realtime")
    p.add_argument("--origin", default="http://localhost:3000")
    p.add_argument("--devices", type=int, default=100)
    p.add_argument("--clients", type=int, default=3)
    p.add_argument("--ticks", type=int, default=10)
    p.add_argument("--warmup", type=int, default=1)
    p.add_argument("--interval", type=float, default=2)
    p.add_argument("--batch-size", type=int, default=1)
    p.add_argument("--concurrency", type=int, default=100)
    p.add_argument("--probes", type=int, default=20)
    p.add_argument("--drain-timeout", type=int, default=60)
    p.add_argument("--process", action="append", default=[], metavar="LABEL=PID")
    p.add_argument("--output")
    options = p.parse_args()
    if not (1 <= options.devices <= 1000 and 1 <= options.batch_size <= 500 and options.interval >= .5
            and options.concurrency > 0 and options.clients >= 0 and options.ticks > 0 and options.warmup >= 0
            and options.probes > 0 and options.drain_timeout > 0
            and all("=" in process and process.split("=", 1)[1].isdigit() for process in options.process)):
        p.error("Set positive workload parameters, 1–1,000 devices, 1–500 batch points and interval >= .5s.")
    if (options.batch_size - 1) * .02 >= options.interval:
        p.error("Batch timestamps must fit within a single update interval.")
    asyncio.run(run(options))
