# ADR-012: Half-open run-start aggregation intervals

- Status: Accepted
- Date: 2026-07-26

## Context

Traffic events require deterministic membership at exact time boundaries,
including replay from floating-point Parquet timestamps. Wall-clock alignment
would require timezone and capture-start semantics that canonical video runs do
not currently possess.

## Decision

Stage 6 aligns every configured interval duration to the observation-window
start and uses half-open intervals `[start, end)`. Membership is calculated by
decimal floor division of the canonical timestamp offset. Exact boundary events
therefore enter the later interval without an epsilon. Complete and partial
coverage and the basis of any equivalent hourly flow are stored explicitly.

## Consequences

Online and offline processing produce the same interval membership independent
of local timezone. Results from runs with different observation starts are not
implicitly wall-clock comparable. Wall-clock alignment may be added later only
with an explicit capture-time contract and a new methodology version.

