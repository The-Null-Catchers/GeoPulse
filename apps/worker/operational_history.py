"""Rebuild closed historical intervals using recorded GPS order and proven boundaries."""

from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

from geopulse.db import many, one
from geospatial import state
from psycopg import sql

SAMPLE_LIMIT = 2048
FENCE_LIMIT = 32
CONTEXT = timedelta(days=1)


def historical_id(device, kind, key):
    return uuid5(NAMESPACE_URL, f"geopulse:{device}:{kind}:{key}")


def fence_transition(inside, entered_at, dwell_sent, covered, recorded_at, dwell_seconds):
    if covered and not inside:
        return "enter", recorded_at, False
    if inside and not covered:
        return "exit", None, False
    if covered and entered_at and not dwell_sent and (recorded_at - entered_at).total_seconds() >= dwell_seconds:
        return "dwell", entered_at, True
    return None, entered_at, dwell_sent


async def motion_history(conn, samples, successor, policy):
    """The first and last samples are separated from other runs by observed GPS gaps."""
    trips, stops = {}, {}
    previous, anchor, trip, stop = None, None, None, None
    for sample in samples:
        stamp, speed, coords = sample["recorded_at"], sample["speed"], sample["coordinates"]
        dt = (stamp - previous["recorded_at"]).total_seconds() if previous else 0
        delta = sample["distance_m"] if previous and sample["distance_m"] <= 150 * dt + sample["accuracy"] else 0
        anchor_distance = 0
        if anchor and coords != anchor["coordinates"]:
            anchor_distance = (await one(
                conn, "SELECT ST_Distance(%s::geography,%s::geography) AS meters", (coords, anchor["coordinates"]),
            ))["meters"]
        if anchor is None or speed > policy["moving_speed"] or anchor_distance > 30:
            anchor = sample
        stationary_since = anchor["recorded_at"]
        motion = state(speed, 0, (stamp - stationary_since).total_seconds(),
                       policy["offline_seconds"], policy["moving_speed"], policy["stop_seconds"])
        if trip is not None:
            trip[1] += delta
            trip[2 if motion == "moving" else 3] += dt
            trip[4] = max(trip[4], speed)
            if motion == "stopped":
                trip[0], trip = stamp, None
        elif motion == "moving":
            trip = [None, 0, 0, 0, speed]
            trips[stamp] = trip
        if motion == "stopped" and stop is None:
            stop = [None, anchor["coordinates"]]
            stops[stationary_since] = stop
        elif stop is not None and (motion == "moving" or anchor_distance > 30):
            stop[0], stop = stamp, None
        previous = sample
    if trip is not None:
        trip[0] = samples[-1]["recorded_at"]
    if stop is not None:
        stop[0] = successor
    return trips, stops


async def replace_motion(conn, scope, first, successor, projected, *, table, start, end, fields):
    table_id, start_id, end_id = map(sql.Identifier, (table, start, end))
    columns = sql.SQL(",").join(map(sql.Identifier, fields))
    # Preserve existing IDs at unchanged boundaries.
    existing = await many(
        conn,
        sql.SQL("""SELECT id,{start},{columns} FROM {table} WHERE workspace_id=%s AND device_id=%s
                   AND {start}<%s AND ({start}>=%s OR {end}>%s OR {end} IS NULL)""").format(
                       start=start_id, end=end_id, columns=columns, table=table_id),
        (*scope, successor, first, first),
    )
    if any(row[start] < first or row[end] is None or row[end] > successor for row in existing):
        return False  # A legacy row crosses a proven boundary. Leave that live/ambiguous history intact.
    remove, retained_ids = [], {}
    for row in existing:
        values = projected.get(row[start])
        if values is None or row[start] in retained_ids:
            remove.append(row["id"])
        else:
            retained_ids[row[start]] = row["id"]
            if all(row[field] == value for field, value in zip(fields, values, strict=True)):
                del projected[row[start]]
    if remove:
        await conn.execute(sql.SQL("DELETE FROM {} WHERE id=ANY(%s)").format(table_id), (remove,))
    if projected:
        params = []
        for stamp, values in projected.items():
            row_id = retained_ids.get(stamp) or historical_id(scope[1], table, stamp.isoformat())
            params.append((row_id, *scope, stamp, *values))
        placeholders = sql.SQL(",").join([sql.Placeholder()] * (4 + len(fields)))
        updates = sql.SQL(",").join(sql.SQL("{0}=excluded.{0}").format(sql.Identifier(field)) for field in fields)
        async with conn.cursor() as cursor:
            await cursor.executemany(
                sql.SQL("""INSERT INTO {}(id,workspace_id,device_id,{},{})
                           VALUES ({}) ON CONFLICT(id) DO UPDATE SET {}""").format(
                               table_id, start_id, columns, placeholders, updates),
                params,
            )
    return bool(remove or projected)


async def reconcile_motion(conn, scope, samples, affected_start, affected_end, policy):
    changed = False
    run_start = None
    for index in range(1, len(samples)):
        successor = samples[index]["recorded_at"]
        if (successor - samples[index - 1]["recorded_at"]).total_seconds() <= policy["offline_seconds"]:
            continue
        first = samples[run_start]["recorded_at"] if run_start is not None else None
        if (run_start is not None and successor >= affected_start and first <= affected_end
                and (policy["motion_policy_since"] is None or first >= policy["motion_policy_since"])):
            trips, stops = await motion_history(conn, samples[run_start:index], successor, policy)
            changed |= await replace_motion(conn, scope, first, successor, trips, table="trips",
                                            start="started_at", end="ended_at",
                                            fields=("ended_at", "distance_m", "moving_seconds", "idle_seconds", "max_speed"))
            changed |= await replace_motion(conn, scope, first, successor, stops, table="stops",
                                            start="arrived_at", end="departed_at", fields=("departed_at", "coordinates"))
        run_start = index
    return changed


async def reconcile_fence(conn, scope, samples, fence, affected_start, affected_end):
    covers = await many(
        conn,
        """SELECT e.id,ST_Covers(g.geometry,e.coordinates::geometry) covered
           FROM geofences g JOIN location_events e ON e.workspace_id=g.workspace_id
           WHERE g.workspace_id=%s AND g.id=%s AND e.device_id=%s AND e.id=ANY(%s)""",
        (scope[0], fence["id"], scope[1], [sample["id"] for sample in samples]),
    )
    inside = {row["id"] for row in covers if row["covered"]}
    left, right = None, None
    for index, sample in enumerate(samples):
        stamp = sample["recorded_at"]
        if (fence["history_since"] and stamp < fence["history_since"]) or sample["id"] in inside:
            continue
        if stamp < affected_start or (left is None and stamp <= affected_end):
            left = index
        elif left is not None:
            right = index
            if stamp > affected_end:
                break
    if left is None or right is None:
        return False
    existing = await many(
        conn,
        """SELECT id,location_id,event_type FROM geofence_events
           WHERE workspace_id=%s AND device_id=%s AND geofence_id=%s AND recorded_at>%s AND recorded_at<=%s""",
        (*scope, fence["id"], samples[left]["recorded_at"], samples[right]["recorded_at"]),
    )
    if any(row["location_id"] is None for row in existing):
        return False
    events = {(row["location_id"], row["event_type"]): row["id"] for row in existing}
    entered_at, dwell_sent = None, False
    additions = []
    for sample in samples[left + 1:right + 1]:
        stamp = sample["recorded_at"]
        kind, entered_at, dwell_sent = fence_transition(
            entered_at is not None, entered_at, dwell_sent, sample["id"] in inside, stamp, fence["dwell_seconds"],
        )
        if kind and events.pop((sample["id"], kind), None) is None:
            event_id = historical_id(scope[1], f"fence:{fence['id']}:{kind}", sample["id"])
            additions.append((event_id, *scope, fence["id"], kind, stamp, sample["coordinates"], sample["id"]))
    if events:
        await conn.execute("DELETE FROM geofence_events WHERE id=ANY(%s)", (list(events.values()),))
    if additions:
        async with conn.cursor() as cursor:
            await cursor.executemany(
                """INSERT INTO geofence_events(id,workspace_id,device_id,geofence_id,event_type,recorded_at,
                    coordinates,location_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(location_id,geofence_id,event_type) DO NOTHING""",
                additions,
            )
    return bool(events or additions)


async def reconcile_history(conn, job, policy, retention_cutoff):
    scope = (job["workspace_id"], job["device_id"])
    affected_start = max(job["history_start"], retention_cutoff)
    affected_end = job["history_end"]
    samples = await many(
        conn,
        """WITH bounded AS MATERIALIZED (
               SELECT id,event_id,recorded_at,coordinates,speed,accuracy FROM location_events
               WHERE workspace_id=%s AND device_id=%s AND recorded_at BETWEEN %s AND %s
               ORDER BY recorded_at,event_id LIMIT %s
           ), canonical AS (
               SELECT DISTINCT ON (recorded_at) * FROM bounded ORDER BY recorded_at,event_id
           )
           SELECT *,ST_Distance(coordinates,lag(coordinates) OVER (ORDER BY recorded_at)) distance_m,
             (SELECT count(*) FROM bounded) raw_count FROM canonical ORDER BY recorded_at""",
        (*scope, max(retention_cutoff, affected_start - CONTEXT), affected_end + CONTEXT, SAMPLE_LIMIT + 1),
    )
    if not samples or samples[0]["raw_count"] > SAMPLE_LIMIT:
        return False
    changed = await reconcile_motion(conn, scope, samples, affected_start, affected_end, policy)
    fences = await many(
        conn, """SELECT id,dwell_seconds,history_since FROM geofences WHERE workspace_id=%s AND enabled
                 ORDER BY id LIMIT %s""", (scope[0], FENCE_LIMIT + 1),
    )
    if len(fences) <= FENCE_LIMIT:
        for fence in fences:
            changed |= await reconcile_fence(conn, scope, samples, fence, affected_start, affected_end)
    return changed
