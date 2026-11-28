# Stage 5 event extraction

Stage 5 converts canonical Stage 4 rows into deterministic crossing, zone, and
movement events. It does not aggregate counts or perform engineering analysis.
Online `analyze` and offline `event-reprocess` use the same `EventProcessor`.

## Processing order

For each frame, `TrackObservation`, `SceneAssignment`, `TrajectoryPoint`, and
all relevant `GateState` rows are joined by run, frame, and track. The first
ordered `zone_ids` value is the primary zone. Track termination then finalizes
incomplete movement state without inventing a zone exit.

## Crossing contract

A crossing requires a previously stable non-line side and a confirmed stable
opposite side. `on_line` observations never replace the stable side. The first
actual opposite-side sample is retained for interpolation even when later
samples are required for confirmation.

Candidates must satisfy the configured hysteresis, displacement, frame-gap,
finite-segment intersection, projection tolerance, proximity, and optional
travel-direction policy. Collinear travel along a gate and zero-length
trajectory segments are rejected. Event time and point are interpolated with
`alpha = d0 / (d0 - d1)`. Confidence is the minimum of the two bracketing
observations.

The duplicate key is `(run_id, track_id, gate_id, crossing_direction)`.
Opposite directions remain distinct. Rejected candidates are diagnostics;
routine same-side observations are not logged.

## Zone and movement contract

Primary-zone changes require stable confirmation. The event time and position
come from the first candidate sample; confirmation fields retain the later
sample. Short unassigned gaps are tolerated. Longer gaps emit an exit at the
first unassigned sample. Initial entry emission is configurable.

Movement sequencing consumes zone-entry events:

1. entry zone establishes the origin;
2. junction entry satisfies the optional junction requirement;
3. exit entry establishes the destination.

Only `movement_definitions` assigns left/through/right/U-turn meaning. Missing
mappings remain `unconfigured`; prohibited mappings remain `prohibited`.
Missing origins, destinations, junction transitions, and excessive duration
remain explicit statuses and diagnostics. Exclusion zones reset movement
state and never create a normal movement.

## Artifacts

Full analysis atomically publishes:

- `crossing_events.parquet`
- `zone_events.parquet`
- `movement_events.parquet`
- `event_diagnostics.parquet`

Each uses schema version `1.0.0`, supports an exact-schema zero-row file, and is
read back before publication. The run manifest contains the event summary.
`event-reprocess` additionally writes `event_summary.json`,
`event_manifest.json`, `source_run_reference.json`, and `resolved_scene.yaml`.
The event manifest is the completion marker and is written last.

## Replay

```powershell
traffic-junction event-reprocess `
  --run-dir artifacts/scene_calibration/<stage4-run> `
  --scene configs/scenes/junction.yaml `
  --output artifacts/event_reprocessing
```

Replay validates the parent manifest, schema versions, row counts, ordering,
checksums where recorded, and exact parent scene. It reads one frame group at a
time and never invokes detection, tracking, or Stage 4 geometry.

## Calibration guard

Event extraction can be developed and tested with synthetic fixtures, but a
real-video acceptance run requires a scene whose manual calibration is
explicitly `calibrated` or `validated`. The current `junction.yaml` remains
`draft`, and its movement mapping is intentionally empty.

## Stage 6 consumer

Stage 6 consumes accepted crossing and movement rows without returning to
tracks or geometry. It validates Stage 5 schemas, row counts, unique event IDs,
and recorded checksums. Incomplete and prohibited movements remain excluded
with aggregation diagnostics. See
[`traffic_aggregation.md`](traffic_aggregation.md).
