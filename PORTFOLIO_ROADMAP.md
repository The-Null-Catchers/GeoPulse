# GeoPulse portfolio roadmap

The audit baseline is main commit `579d9ab8e73ba8f596eca11391477a66cf766569`. All seven jobs passed on that exact commit. Earlier successful main and browser fixture runs remain useful as historical reference. [Baseline CI](https://github.com/The-Null-Catchers/GeoPulse/actions/runs/44512013357) · [Earlier browser evidence](https://github.com/The-Null-Catchers/GeoPulse/actions/runs/44442264670)

| Priority | Verified progress | Remaining work |
|---|---|---|
| Historical correction | UTC distance and closed trip/stop/fence projection, retry and rollback, workspace erasure | Versioned historical configuration, open or oversized intervals, heavy-history chunking and repair reporting |
| Geofences | Polygon, multipolygon and circle, boundary alerts and editable settings, deterministic depot scenario | Rich alert policies and high-density geofence processing |
| Fleet console | Workspace totals, scoped registry, native layers, replay UTC range, fleet/device/alerts/geofence evidence | Complete in-app assignment and route management, team health and richer analytics |
| Mobile | Foreground consent and stop, original-pairing queue guard, secure operator session restore and workspace switching | Physical consent/reconnect/background lifecycle, encrypted SQLite and broader operator tools |
| Reliability | Durable outbox, bounded WebSocket writes, Redis re-subscribe refresh, malformed reference quarantine | Durable client replay, poison row handling beyond known malformed references, scale-out and sustained recovery drills |
| Routing | Checksum-verified road graph and real OSRM adapter probe | Expand regional fixtures and validate traffic or advanced ETA separately |
| Verification | Backend, browser, fixture, database, mobile CI and benchmark methodology documented | License and attribution decision, independent security review, production capacity and deployment validation |

The [portfolio evidence](docs/PORTFOLIO_EVIDENCE.md) ties results to source revisions and reports gaps. The [demo](docs/PORTFOLIO_DEMO.md) describes the clean-start path, exact expected UTC events and recording script.
