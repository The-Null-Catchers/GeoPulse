# GeoPulse developer examples

Use a local synthetic workspace and the OpenAPI schema at `http://localhost:8000/docs`. Replace the workspace ID with your synthetic workspace UUID. Keep credentials in local shell variables and leave shell tracing off.

```sh
API=http://localhost:8000/api/v1
read -r -s -p 'User access token: ' ACCESS; printf '\n'
read -r -p 'Workspace UUID: ' WORKSPACE
DEVICE=$(curl -fsS "$API/devices" -H "Authorization: Bearer $ACCESS" \
  -H "X-Workspace-ID: $WORKSPACE" -H 'Content-Type: application/json' \
  --data '{"name":"Synthetic API tracker"}')
DEVICE_ID=$(jq -r .id <<<"$DEVICE")
DEVICE_TOKEN=$(jq -r .token <<<"$DEVICE")
unset DEVICE
```

Create one synthetic fix with a stable UUID. Retain the generated JSON locally if retrying the same event.

```sh
POINT=$(python3 - <<'PY'
from datetime import datetime, timezone
from uuid import uuid4
import json
print(json.dumps({"event_id": str(uuid4()), "recorded_at": datetime.now(timezone.utc).isoformat(),
                  "lng": 34.46, "lat": 31.51, "speed": 6, "accuracy": 5, "source": "simulator"}))
PY
)
curl -fsS "$API/locations" -H "Authorization: Bearer $DEVICE_TOKEN" \
  -H 'Content-Type: application/json' --data "$POINT"
jq -nc --argjson point "$POINT" '{points:[$point]}' |
  curl -fsS "$API/locations/batch" -H "Authorization: Bearer $DEVICE_TOKEN" \
    -H 'Content-Type: application/json' --data-binary @-
```

The first request accepts one event. The batch returns one duplicate. Wait for the spatial worker before querying the current location.

```sh
curl -fsS "$API/devices/nearby?lng=34.46&lat=31.51&radius=500" \
  -H "Authorization: Bearer $ACCESS" -H "X-Workspace-ID: $WORKSPACE"
curl -fsSG "$API/devices/$DEVICE_ID/replay/points" \
  -H "Authorization: Bearer $ACCESS" -H "X-Workspace-ID: $WORKSPACE" \
  --data-urlencode "start=$(date -u -d '1 hour ago' +%FT%TZ)" \
  --data-urlencode "end=$(date -u +%FT%TZ)" --data-urlencode limit=100
```

Follow the `next_cursor` in subsequent requests with `after_time` and `after_id`. The history range is limited to seven days. A read-scoped workspace key can replace the user token on read endpoints. The device credential only admits GPS or heartbeats.

## Python SDK

Install the API requirements or `httpx` in your application environment and use the included SDK module via `PYTHONPATH=packages`. Reuse the same event IDs and timestamps across retries. The caller owns its durable queue.

```python
import asyncio
from datetime import datetime, timezone
from os import environ
from uuid import uuid4
from sdk.geopulse import DeviceClient

async def main():
    tracker = DeviceClient("http://localhost:8000", environ["DEVICE_TOKEN"])
    point = {
        "event_id": str(uuid4()), "recorded_at": datetime.now(timezone.utc).isoformat(),
        "lng": 34.46, "lat": 31.51, "accuracy": 5, "source": "simulator",
    }
    try:
        result = await tracker.upload([point])
        print({key: result[key] for key in ("inserted", "duplicates", "filtered")})
    finally:
        await tracker.close()

asyncio.run(main())
```

## Signed geofence event

Configure `WEBHOOK_ALLOWED_HOSTS` with the exact name of an approved public HTTPS receiver. As an admin, add the receiver under **Developers → Webhooks** and retain the once-issued signing secret securely. Verify the time window and HMAC over the exact body bytes before parsing JSON, then deduplicate the delivery ID in the durable receiver store. The same delivery ID appears on every retry. [Receiver details and network restrictions](WEBHOOKS.md)

```python
import hashlib
import hmac
import time

def verify_delivery(headers, raw_body, signing_secret):
    stamp = headers["X-GeoPulse-Timestamp"]
    delivery_id = headers["X-GeoPulse-Delivery"]
    if abs(time.time() - int(stamp)) > 300:
        raise ValueError("Stale delivery")
    signed = stamp.encode() + b"." + delivery_id.encode() + b"." + raw_body
    expected = "v1=" + hmac.new(signing_secret.encode(), signed, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, headers["X-GeoPulse-Signature"]):
        raise ValueError("Invalid signature")
    return delivery_id
```

Map missing or invalid headers to an HTTP rejection. Persist a valid delivery ID and enqueue its body in one receiver transaction before returning 2xx.

The repository includes a TLS receiver that verifies real signatures and exercises a 503 → 204 retry. Run it using the backend integration environment with PostGIS and Redis.

```sh
PYTHONPATH=apps/api:apps:packages RUN_INTEGRATION=1 pytest -q apps/api/tests/test_webhooks.py
```
