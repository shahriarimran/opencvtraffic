# ADR-030: Deterministic playback inside the viewport

Status: Accepted

## Decision

Host deterministic playback in the central workbench viewport and route
contextual playback commands through the command layer.

## Consequences

Playback remains a visualization of canonical timing and routes. It is not a
microscopic, calibrated queue, or delay simulation.
