"""Retry-safe daily distance and closed operational history repair."""

import asyncio
from datetime import datetime, time, timedelta, timezone

from psycopg.errors import QueryCanceled

from geopulse.db import pool, one
from geopulse.main import emit
from worker.operational_history import reconcile_history


async def schedule_distance(conn, event):
    # A new sample changes its incoming segment and its successor's incoming segment.
    # Valid segments span at most offline_seconds (at most one day), hence two UTC days suffice.
    day = event["recorded_at"].astimezone(timezone.utc).date()
    await conn.execute(
        """INSERT INTO distance_reconciliation_jobs(workspace_id,device_id,date,history_start,history_end)
           VALUES (%s,%s,%s,%s,%s), (%s,%s,%s,NULL,NULL)
           ON CONFLICT (workspace_id,device_id,date) DO UPDATE SET
             history_start=least(distance_reconciliation_jobs.history_start,excluded.history_start),
             history_end=greatest(distance_reconciliation_jobs.history_end,excluded.history_end)""",
        (event["workspace_id"], event["device_id"], day, event["recorded_at"], event["recorded_at"],
         event["workspace_id"], event["device_id"], day + timedelta(days=1)),
    )


async def apply_job(conn, job, dev, retention_cutoff):
    day = job["date"]
    start = datetime.combine(day, time.min, timezone.utc)
    end = start + timedelta(days=1)
    await conn.execute("SET LOCAL statement_timeout='10s'")
    result = await one(
        conn,
        """WITH samples AS (
             SELECT DISTINCT ON (recorded_at) recorded_at,coordinates,accuracy
             FROM location_events WHERE workspace_id=%s AND device_id=%s
               AND recorded_at >= %s AND recorded_at < %s
             ORDER BY recorded_at,event_id
           ), segments AS (
             SELECT *,lag(coordinates) OVER w previous_coordinates,
               extract(epoch FROM recorded_at-lag(recorded_at) OVER w) dt
             FROM samples WINDOW w AS (ORDER BY recorded_at)
           ), distances AS (
             SELECT *,ST_Distance(coordinates,previous_coordinates) distance_m FROM segments
           ) SELECT coalesce(sum(CASE WHEN dt>0 AND dt<=%s
               AND distance_m<=150*dt+accuracy THEN distance_m ELSE 0 END),0) distance_m
             FROM distances WHERE recorded_at >= %s""",
        (
            job["workspace_id"], job["device_id"],
            max(start - timedelta(seconds=dev["offline_seconds"]), retention_cutoff), end,
            dev["offline_seconds"], start,
        ),
    )
    distance = result["distance_m"]
    await conn.execute(
        """INSERT INTO historical_metrics(workspace_id,device_id,date,distance_m)
           VALUES (%s,%s,%s,%s) ON CONFLICT(workspace_id,device_id,date)
           DO UPDATE SET distance_m=excluded.distance_m""",
        (job["workspace_id"], job["device_id"], day, distance),
    )
    await conn.execute(
        """UPDATE device_status SET distance_today_m=%s
           WHERE workspace_id=%s AND device_id=%s AND metric_date=%s""",
        (distance, job["workspace_id"], job["device_id"], day),
    )
    await emit(conn, job["workspace_id"], "metrics.updated", {
        "device_id": job["device_id"], "date": day, "distance_m": distance,
    })
    if job["history_start"] is not None and job["history_end"] >= retention_cutoff:
        if await reconcile_history(conn, job, dev, retention_cutoff):
            await emit(conn, job["workspace_id"], "history.reconciled", {"device_id": job["device_id"]})


async def reconcile_once():
    async with pool.connection() as conn:
        # Match the processor lock order: advisory lock, device, then job. Ingestion also locks the device.
        await conn.execute("SELECT pg_advisory_xact_lock(824132)")
        job = await one(
            conn,
            """SELECT j.* FROM distance_reconciliation_jobs j
               WHERE j.available_at<=now() AND NOT EXISTS (SELECT 1 FROM outbox o WHERE o.workspace_id=j.workspace_id
                 AND o.topic='location.received' AND o.processed_at IS NULL
                 AND o.payload->>'device_id'=j.device_id::text)
               ORDER BY j.requested_at,j.device_id,j.date LIMIT 1""",
        )
        if not job:
            return False
        dev = await one(
            conn,
            """SELECT d.id,o.offline_seconds,o.retention_days,o.stop_seconds,o.moving_speed,o.motion_policy_since
               FROM devices d
               JOIN organizations o ON o.id=d.workspace_id
               WHERE d.id=%s AND d.workspace_id=%s FOR UPDATE OF d""",
            (job["device_id"], job["workspace_id"]),
        )
        if not dev:
            return False  # Concurrent device erasure cascades the job.
        job = await one(
            conn,
            "SELECT * FROM distance_reconciliation_jobs WHERE workspace_id=%s AND device_id=%s AND date=%s FOR UPDATE",
            (job["workspace_id"], job["device_id"], job["date"]),
        )
        if not job:
            return False  # History erasure may have removed this job while the device lock was held.
        # Admission may have queued more points while we waited for the device lock.
        if await one(
            conn,
            """SELECT id FROM outbox WHERE workspace_id=%s AND topic='location.received'
               AND processed_at IS NULL AND payload->>'device_id'=%s LIMIT 1""",
            (job["workspace_id"], str(job["device_id"])),
        ):
            return False
        day = job["date"]
        cutoff = datetime.now(timezone.utc) - timedelta(days=dev["retention_days"])
        if day >= cutoff.date():
            try:
                async with conn.transaction():
                    async with asyncio.timeout(10):
                        await apply_job(conn, job, dev, cutoff)
            except (TimeoutError, QueryCanceled):
                # Roll back the savepoint before advancing the durable retry timer.
                retry_seconds = min(300, 15 * 2 ** min(job["attempts"], 5))
                await conn.execute(
                    """UPDATE distance_reconciliation_jobs SET attempts=attempts+1,
                         available_at=clock_timestamp()+make_interval(secs=>%s)
                       WHERE workspace_id=%s AND device_id=%s AND date=%s""",
                    (retry_seconds, job["workspace_id"], job["device_id"], day),
                )
                return True
        await conn.execute(
            "DELETE FROM distance_reconciliation_jobs WHERE workspace_id=%s AND device_id=%s AND date=%s",
            (job["workspace_id"], job["device_id"], day),
        )
    return True
