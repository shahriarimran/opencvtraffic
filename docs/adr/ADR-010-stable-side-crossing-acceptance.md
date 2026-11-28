# ADR-010: Stable-side finite-segment crossing acceptance

Status: Accepted

## Context

Line contact, detector jitter, long observation gaps, and infinite-line
extensions can all resemble crossings while lacking sufficient evidence.

## Decision

Accept a gate crossing only after stable non-line sides on both sides of a
transition, with explicit hysteresis, displacement, frame-gap, proximity,
finite-segment intersection, segment-projection, and optional travel-direction
checks. Preserve the first opposite-side sample for signed-distance
interpolation. Reject collinear and zero-length cases.

## Consequences

The rules are reproducible, configurable, and testable without video. Some
genuine but poorly observed crossings remain rejected with an explicit
diagnostic rather than silently accepted.
