# ADR-028: Backend-authoritative result display

Status: Accepted

## Decision

Result overlays and tables render values returned by the Python API. TypeScript
may format and visually encode values but must not reproduce engineering
formulas.

## Consequences

Run ID and configuration checksum remain visible and replayable. Frontend views
cannot become an alternate signal-design engine.
