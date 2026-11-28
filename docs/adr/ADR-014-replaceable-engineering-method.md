# ADR-014: Replaceable engineering-method boundary

Status: Accepted

## Decision

Stage 7 depends on a narrow `JunctionEngineeringMethod` protocol over
project-owned demand, geometry, signal-plan, assumption, and assessment models.
The SEAA3842 implementation is one replaceable method and has no video,
detector, tracker, OpenCV, or Shapely dependency.

## Consequence

Online analysis and immutable replay call the same calculation object. A later
validated methodology can be added without changing the Stage 6 boundary.
