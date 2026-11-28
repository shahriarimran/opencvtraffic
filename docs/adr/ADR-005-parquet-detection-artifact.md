# ADR-005: Persist canonical detections as Parquet

- Status: Accepted
- Date: 2026-07-25

## Context

Stage 2 can emit many detections for a long video. Keeping every record in
memory or writing one JSON file per frame would scale poorly and make schema
validation and downstream columnar analysis awkward. The artifact also needs
to represent a valid zero-row result.

## Decision

Persist canonical detections as `detections.parquet` with an explicit PyArrow
schema and schema-version metadata. Append one bounded frame batch at a time to
a unique temporary file, then publish the completed file without overwriting an
existing target.

The schema contains project-owned scalar fields only. It has no Ultralytics,
Torch, NumPy, or OpenCV objects.

## Consequences

- Long inputs do not require accumulating all detections in memory.
- Empty runs still produce a readable, typed artifact.
- Column order, types, nullability, and schema version are explicit.
- PyArrow becomes a runtime dependency and consumers must support Parquet.
- A future schema change requires a new schema version and an intentional
  compatibility decision.

CSV and per-frame JSON were rejected because they provide weaker type/schema
guarantees; an embedded database was rejected as unnecessary infrastructure for
the current single-run artifact boundary.
