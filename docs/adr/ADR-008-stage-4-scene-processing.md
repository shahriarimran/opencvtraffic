# ADR-008: Keep Stage 4 geometric evidence separate from events

- Status: Accepted
- Date: 2026-07-26

## Context

Canonical active tracks need scene context and bounded motion diagnostics before
later event extraction. Treating point proximity or gate-side state as a
crossing would collapse geometry, temporal policy, duplicate suppression, and
counting into one untestable step.

## Decision

Stage 4 emits three separate canonical records:

- `SceneAssignment` for deterministic approach/lane/zone context;
- `TrajectoryPoint` for bounded pixel-motion and approach-relative direction;
- `GateState` for signed distance, projection, finite extent, proximity, and
  side relative to relevant directed gates.

Use the Stage 3 bottom centre as the sole representative point. Make overlaps
and approach/lane conflicts explicit while retaining deterministic selection.
Retain bounded history across lost states and release it on termination.

Do not emit crossing events, counts, duplicate-count decisions, or movement
classification in Stage 4.

## Consequences

- Stage 4 artifacts are inspectable evidence for a later temporal event policy.
- A gate-state row cannot be mistaken for a traffic count.
- Direction and velocity remain image-space diagnostics.
- Stage 5 must define transition, debounce, identity, and counting rules
  explicitly.
