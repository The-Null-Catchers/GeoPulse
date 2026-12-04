# Architecture Decision Records

This directory records significant GeoPulse architecture decisions and their lifecycle.

| ADR | Decision | Status | Date |
|---|---|---|---|
| [0001](0001-bounded-historical-gps-reconciliation.md) | Use bounded, transactional historical GPS reconciliation while preserving monotonic live state | Accepted | 2026-11-29 |

## Status definitions

- **Proposed** — Under discussion; not yet the implemented project decision.
- **Accepted** — Adopted and reflected in the implementation.
- **Deprecated** — No longer recommended, but retained as historical context.
- **Superseded** — Replaced by a later ADR. The original record remains unchanged.

When an accepted decision changes, add a new sequential ADR and mark the earlier record as Superseded rather than rewriting its decision history.
