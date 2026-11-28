# GeoPulse portfolio demo

The demo workspace contains synthetic GPS, a depot geofence, a depot vehicle and 19 companion vehicles. The depot vehicle follows a fixed sequence of recorded coordinates and UTC offsets. The companion fleet uses the simulator's synthetic loop.

## Clean checkout

Install Git, Python 3 and Docker Engine with Compose. Run these from the repository root on a disposable local environment.

```sh
git clone --branch portfolio/geopulse-completion https://github.com/The-Null-Catchers/GeoPulse.git
cd GeoPulse
python3 scripts/init-env.py
docker compose up -d --build --wait
docker compose run --rm simulator python -m simulator.main --seed --scenario depot --interval 5s
```

Open **http://localhost** and sign in using `SIMULATOR_EMAIL` and `SIMULATOR_PASSWORD` from the generated `.env`. The depot command prints its synthetic vehicle name and replay date. It submits each fix through the authenticated GPS API and resends the same eight UUIDs to exercise deduplication.

In a separate terminal, run the moving companion fleet for two minutes after the depot command has created the account.

```sh
docker compose run --rm simulator python -m simulator.main \
  --devices 19 --interval 2s --seconds 120 --noise 0
```

Run once per clean demo if you want exactly 20 devices. Each repeat adds independently named devices or fences to the workspace. Keep normal terminal logging and leave credentials and device tokens off-screen.

## Expected depot history

The route starts at 12:00 UTC on the previous UTC day. The table assumes the default workspace thresholds of 120 seconds offline and 180 seconds stopped.

| GPS time UTC | Persisted result |
|---|---|
| 12:00:00 | Moving sample outside the depot and trip start |
| 12:00:10 | Entry and opt-in entry alert |
| 12:00:20 | First stationary fix and eventual stop arrival |
| 12:00:40 | Dwell and dwell alert |
| 12:03:20 | Stop detected and first trip completed |
| 12:03:50 | Exit, exit alert, stop departure and new trip |

The Alerts page shows recorded event time. The worker keeps processing time for outbox and audit records. Synthetic fixes retain their original timestamps when retried.

## Browser walkthrough

1. Open **Live Map**, choose **Fit fleet**, and select the depot vehicle. Check its battery, location and recorded time in the device panel.
2. Open **Geofences**, locate the synthetic depot, and review its circle, 30-second dwell threshold, and entry and exit alert setting. The event list shows the persisted entry, dwell and exit.
3. Open **Alerts** and review the exit alert. Acknowledge it if you want to show the operator workflow.
4. Open **Replay**, select the depot vehicle and set the UTC date printed by the simulator. Load 12:00 through 12:04, play or scrub the timeline, and select stop or geofence events to inspect the map markers. A gap above 120 seconds splits the displayed trail.
5. Open **Trips** and export CSV. Open **Analytics** and select the UTC date and vehicle to inspect measured GPS distance.
6. Register a separate synthetic workspace in another browser profile. Its fleet and geofence list should be empty. The API isolation checks also exercise foreign device IDs and read-key scopes.
7. For signed webhook proof, use the deterministic TLS receiver regression. Provisioning a demonstration receiver requires an approved public HTTPS host. [Webhook walkthrough](DEVELOPER_EXAMPLES.md)

## Mobile walkthrough

Bootstrap the application with Flutter 3.47.6 and point it at an isolated HTTPS GeoPulse instance with a certificate trusted by the test device. Use synthetic mock GPS. The app can show the same fleet and recent alerts. In Tracker, provision a separate test device, paste its token, approve consent and grant foreground permission. Turn network access off, generate mock positions, and check the pending count. Restore the network while tracking is enabled and check the acknowledgement count. Stop tracking, change pairing with pending events, and verify the app requires keeping the original pairing or deleting the buffered data. [Platform validation steps](../apps/mobile/README.md)

## Capture and recording script

The 74-second walkthrough uses a running synthetic fleet, persisted depot events, replay, Trips and Analytics. Use this 105-second script with a clean workspace, a prepared browser and the companion simulator running. Start the paced depot command at second 12. Screen-record only the dashboard or simulator output after credentials have been entered. [Recorded walkthrough](screenshots/portfolio/geopulse-demo.mp4)

| Time | View and narration |
|---|---|
| 0–12 s | Fit the fleet map and select a vehicle. “The markers move from authenticated synthetic GPS.” |
| 12–30 s | Start the depot scenario with a 5-second interval. Open its geofence and show its stored entry and dwell notifications as the fixes arrive. |
| 30–48 s | Open the selected vehicle, then show stop detection and the exit alert when the last fixture point arrives. |
| 48–72 s | Load the previous UTC day's 12:00–12:04 replay. Seek to a stop and then the exit event. |
| 72–86 s | Show Trips and CSV export, then open daily distance analytics. |
| 86–96 s | Show a second synthetic workspace with an empty fleet; compare it to the first workspace. |
| 96–105 s | Show the passing signed-webhook delivery test or a delivery log from an approved test receiver. |

The browser fixture saves five genuine captures under Playwright's `apps/web/test-results` directory. Re-run it against the clean stack with Node 22.

```sh
cd apps/web
npm ci
npx playwright install chromium
E2E_WEB_URL=http://localhost E2E_API_URL=http://localhost:8000 npm run test:e2e
```

If services take time to start, check `docker compose ps`, `curl -fsS http://localhost:8000/ready`, and the worker service logs. If replay is empty, use the printed date in UTC and check that the device and fence are in the current workspace. If basemap tiles are unavailable, inspect the configured tile URL and connectivity. Keep attribution visible. [Capture provenance](PORTFOLIO_EVIDENCE.md)
