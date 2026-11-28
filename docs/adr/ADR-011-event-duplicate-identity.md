# ADR-011: Directional event identity and duplicate suppression

Status: Accepted

## Context

Oscillation around a gate can repeatedly confirm the same logical crossing.
Artifact replay must emit the same identities as online processing.

## Decision

Use `(run_id, track_id, gate_id, crossing_direction)` as the crossing event
key and derive the event ID deterministically from it. Maintain a run-local
accepted-key registry. A repeated same-direction key becomes a
`duplicate_crossing` diagnostic; the opposite direction is a distinct key.
Reset clears both state and registries.

## Consequences

Online and replayed output is stable, while valid return travel remains
representable. A single track cannot emit two accepted same-direction
crossings at one gate within one run.
