# Stage 6 traffic aggregation

Stage 6 is a deterministic transformation of accepted canonical Stage 5 event
rows. It does not inspect video, detections, tracks, raw gate states, or scene
geometry. The same `AggregationProcessor` is used by online `analyze` and
offline `aggregate-reprocess`.

## Source contract

Only `crossing_events.parquet` and `movement_events.parquet` contribute demand.
`zone_events.parquet` is schema- and row-count-validated during replay for
source integrity, but it is not independently counted. Crossing and movement
event IDs must be unique. Inputs are sorted by `(event_timestamp_s, event_id)`
before replay; the processor itself rejects timestamp regression.

Complete movements contribute configured movement demand. Unconfigured
movements remain a distinct scope when enabled. Prohibited and incomplete
movements are excluded from demand and produce diagnostics. No count is inferred
from track identity or gate-state proximity.

## Intervals and flow rates

Intervals are aligned to observation start and are half-open:

```text
[start + i × duration, start + (i + 1) × duration)
```

An event exactly on a boundary belongs to the later interval. Durations are
positive unique integers and default to 300, 900, and 3600 seconds. Final
partial intervals are retained by default. Equivalent hourly flow for a
complete interval is `count × 3600 / duration`. A partial interval has no flow
rate unless `extrapolate_partial_intervals` is explicitly enabled, in which
case actual covered seconds are the denominator and the row is marked
`partial_interval_extrapolated`.

Empty interval rows are optional and disabled by default. Coverage, partial
status, and flow-rate basis are recorded on each count or movement row.
For PHF only, an absent quarter inside a known complete one-hour observation
window is a covered zero-volume quarter, not missing coverage; disabling empty
output rows therefore does not disable valid PHF calculation.

## Counts and composition

Crossing counts include a total scope and configured combinations of gate,
approach, lane, crossing direction, and canonical vehicle class. Each row names
its `aggregation_level` and `dimension_scope`; nullable dimensions are never
silently relabelled. Class composition is the class count divided by the
matching non-class denominator for the same interval and spatial/directional
scope.

Movement demand remains keyed by declared movement definition, origin and
destination zones and approaches, movement type, vehicle class, and status
scope. `unknown` and `unconfigured` are explicit values, not inferred turns.

## Headway and travel time

Headway is the timestamp difference between consecutive accepted crossings in
the configured stream, defaulting to gate, crossing direction, and lane. The
first event has no headway row. Nonpositive, too-small, and too-large values are
retained as excluded observations with machine-readable reasons.

Travel time is taken only from canonical movement events. Complete movements
with finite values inside configured bounds are valid; other retained
observations are marked excluded. Stage 6 does not derive physical speed.

Descriptive statistics report sample, valid, and excluded counts plus mean,
median, minimum, maximum, range, population variance, population standard
deviation, inclusive quartiles, interquartile range, and coefficient of
variation when enabled and supported by the sample.

## PCU policy

PCU is a configurable demand conversion, not a universal physical truth.
Default urban project factors are car 1.0, motorcycle 0.75, bus 3.0, and truck
2.5. `other_vehicle` has no default factor and is excluded with a diagnostic.
Every PCU row retains canonical class count, factor, contribution, roadway
context, and methodology ID. The optional truck factor 3.0 is emitted as a
separate sensitivity contribution; it never replaces the primary result.

## Peaks and PHF

Peak intervals are selected by maximum value, then earliest interval start for
ties. PHF is available only when a complete 3600-second interval and its four
complete 900-second subintervals exist:

```text
PHF = hourly count / (4 × maximum 15-minute count)
```

Zero peak-quarter demand, missing durations, incomplete coverage, or missing
quarters produce an explicit unavailable reason. No signal, capacity,
saturation-flow, delay, queue, or level-of-service result is computed.

## Artifacts and replay

Successful online runs publish:

- `resolved_aggregation.yaml`
- `interval_counts.parquet`
- `movement_demand.parquet`
- `headway_observations.parquet`
- `travel_time_observations.parquet`
- `pcu_demand.parquet`
- `aggregate_statistics.parquet`
- `aggregation_diagnostics.parquet`
- `demand_summary.csv`

All Parquet schemas are version `1.0.0`, support exact-schema empty files, and
are validated before immutable publication. `manifest.json` is written last and
records row counts, input totals, class counts, PCU total, peaks, PHF or its
unavailable reason, partial intervals, missing factors, the resolved
configuration checksum, and artifact checksums.

Offline replay writes a new immutable directory with
`aggregation_manifest.json`, `aggregation_summary.json`, and
`source_run_reference.json`. It verifies recorded parent checksums when
available and records a warning for older Stage 5 manifests without checksum
maps.

```powershell
traffic-junction aggregate-reprocess `
  --run-dir artifacts/<stage5_run_id> `
  --aggregation-config configs/aggregation/default.yaml `
  --output artifacts/aggregation_reprocessing
```

Rows use the derived aggregation run ID while preserving the parent run and
artifact checksums in provenance. Frame memory is not retained; offline source
Parquet is read in bounded record batches, while accepted event rows and
aggregation keys remain in memory for deterministic finalization.

## Stage 7 consumer

Stage 7 reads only `movement_demand.parquet`, `pcu_demand.parquet`,
`interval_counts.parquet`, and the Stage 6 manifest. Complete configured demand
is normal input; complete unconfigured demand remains unresolved; partial,
incomplete, and prohibited demand is excluded. `engineering-reprocess` invokes
no aggregation or earlier processor and leaves its Stage 6 parent unchanged.
