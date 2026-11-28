# ADR-027: Model explorer and inspector synchronization

Status: Accepted

## Decision

Keep transient selected-object descriptors in Zustand. Konva and tree
selections update this state; inspector edits are queued back to the geometry
editor and are persisted only by the existing scene save endpoint.

## Consequences

Explorer, viewport, inspector, and output agree on selection while the backend
continues to own saved geometry.
