# ADR-007: Finalize alpha artifacts in dependency order

- Status: Accepted
- Date: 2026-07-25

## Context

The Stage 0–4 pipeline publishes several related files. Independent context
manager finalization can expose downstream files before a foundational
Parquet writer closes, and direct final-name text writes can leave a partial
manifest after interruption. In-memory counters alone also do not prove that a
Parquet artifact can be reopened.

## Decision

Stage text and binary candidates beside their final target, then publish
without overwriting. Before publication:

- JSON and YAML text is fully serialized, flushed, and synchronized;
- each Parquet candidate is reopened and checked against its exact schema,
  schema metadata, and expected row count; and
- the annotated MP4 candidate must reopen and decode its first frame.

Arrange context entry so reverse exit finalizes in dependency order:
detections, track observations, lifecycle transitions, scene assignments,
trajectory points, gate states, then optional annotated video. Atomically
publish `manifest.json` only after all enabled artifacts finalize.

On failure, retain valid Stage 0–1 provenance. A failed manifest reports only
stages and summaries backed by finalized artifacts. Tracking requires
`detections.parquet`, `track_observations.parquet`, and
`track_lifecycle.parquet`. Stage 4 additionally requires
`scene_assignments.parquet`, `trajectory_points.parquet`, and
`gate_states.parquet`.

## Consequences

- A successful manifest describes readable, count-checked artifacts.
- A detection finalization failure aborts all higher-stage candidates.
- An annotation failure may retain valid tracking artifacts, but run status
  remains `failed`.
- Publication uses same-filesystem hard links for exclusive no-overwrite
  semantics, so the artifact root must support hard links.
- There is no cross-filesystem or database transaction; later manual mutation
  remains outside the guarantee.
