# Data dictionary

Canonical Pydantic models contain only project-owned Python scalar and nested
model values. OpenCV images are passed separately and vendor tensors or result
objects never enter these contracts. Fields ending in `_s` are seconds and
fields ending in `_px` are pixels.

Stage 4.5 also defines `CalibrationStatus`, `CalibrationSummary`,
`CalibrationManifest`, and `SourceRunReference`. They describe scene maturity
and immutable track-reuse provenance; none is a crossing-event or count model.

## Enumerations

### `AnalysisStatus`

| Value | Meaning |
| --- | --- |
| `initialized` | Stage 0–1 inputs and metadata were initialized |
| `failed` | Processing failed after a durable run directory existed |
| `completed` | The invocation completed its current terminal stage |

### `CalibrationStatus`

| Value | Meaning |
| --- | --- |
| `placeholder` | theoretical geometry, blocked from full analysis |
| `draft` | editable geometry pending visual/analytical review |
| `calibrated` | manually aligned to a declared reference frame |
| `validated` | additionally reviewed against trajectory diagnostics |

Status is explicit user-owned metadata. It is never inferred from assignment
rates or promoted by a command.

### `VehicleClass`

The stable canonical taxonomy is `car`, `motorcycle`, `bus`, `truck`, and
`other_vehicle`. Detector source names enter this taxonomy only through the
configured `source_mapping`.

### `TrackingState`

| Value | Meaning |
| --- | --- |
| `active` | Associated with a canonical detection in the current frame |
| `lost` | Missing, but still within the configured recovery buffer |
| `terminated` | Buffer expired or end-of-video explicitly closed the track |

Lifecycle reasons are `created`, `missing_detection`, `recovered`,
`buffer_expired`, and `end_of_video`.

### Stage 4 enums

- `ZoneType`: `entry`, `exit`, `exclusion`, `general`.
- `AssignmentStatus`: `assigned`, `partial`, `ambiguous`, `excluded`,
  `unassigned`.
- `MotionState`: `moving`, `stationary`, `unknown`.
- `TravelDirection`: `toward_junction`, `away_from_junction`, `crosswise`,
  `stationary`, `unknown`.
- `GateSide`: `negative`, `on_line`, `positive`.

## Stage 0–4 models

### `AnalysisRun`

| Field | Type | Meaning |
| --- | --- | --- |
| `run_id` | string | Unique UTC-timestamp-plus-random-suffix run ID |
| `created_at_utc` | datetime | UTC creation instant |
| `status` | `AnalysisStatus` | Lifecycle state |
| `video_id` | string | Source video content identity |
| `video_path` | string | Local source path |
| `scene_config_id` | string | Validated scene configuration ID |
| `cv_config_id` | string | Validated CV configuration ID |
| `engineering_config_id` | string | Validated engineering configuration ID |
| `software_version` | string | Project version |
| `artifact_directory` | string | This run's artifact directory |

### `VideoMetadata`

| Field | Type | Unit / validation |
| --- | --- | --- |
| `video_id` | string | First 16 hexadecimal characters of SHA-256 |
| `source_path` | string | Input path |
| `checksum_sha256` | string | 64 lowercase hexadecimal characters |
| `width_px`, `height_px` | integer | Positive pixels |
| `fps` | float | Positive frames/second |
| `frame_count` | integer | Positive reported frame count |
| `duration_s` | float | `frame_count / fps` |
| `file_size_bytes` | integer | Non-negative bytes |

### `FrameContext`

| Field | Type | Meaning |
| --- | --- | --- |
| `run_id` | string | Owning analysis run |
| `frame_index` | integer | Zero-based source frame |
| `timestamp_s` | float | `frame_index / fps` |
| `width_px`, `height_px` | integer | Positive source-frame dimensions |

The timestamp is frame-index-derived for this MVP. It is deterministic but is
not a decoded container presentation timestamp, which matters for variable
frame-rate sources.

### `BoundingBox`

All boxes use pixel-space `xyxy`:

| Field | Type | Meaning |
| --- | --- | --- |
| `x1` | finite float | Left/top-left horizontal coordinate |
| `y1` | finite float | Top/top-left vertical coordinate |
| `x2` | finite float | Right/bottom-right horizontal coordinate; `x2 > x1` |
| `y2` | finite float | Bottom/bottom-right vertical coordinate; `y2 > y1` |

The YOLO adapter clips coordinates to `[0, width_px]` and `[0, height_px]`.
Clipping that yields a zero or inverted extent causes the detection to be
discarded. Tensors, arrays, normalized coordinates, `xywh`, and vendor box
objects are not part of this contract.

### `Detection`

| Field | Type | Meaning |
| --- | --- | --- |
| `run_id` | string | Owning run |
| `frame_index` | integer | Zero-based source frame |
| `timestamp_s` | float | Derived frame timestamp |
| `detection_id` | string | Deterministic `<run_id>:<frame_index>:<source ordinal>` |
| `source_class_id` | integer | Non-negative model class ID provenance |
| `source_class_name` | string | Model class-name provenance |
| `vehicle_class` | `VehicleClass` | Configured canonical class |
| `confidence` | float | Finite ratio from 0 through 1 |
| `bbox` | `BoundingBox` | Clipped pixel box |

The source ordinal in `detection_id` remains tied to the vendor result ordering,
including entries later filtered as malformed or unmapped, so retained IDs are
deterministic for the same run and inference output.

### `DetectionRunSummary`

Embedded as `manifest.detection`:

| Field | Meaning |
| --- | --- |
| `detector_type`, `model_identifier`, `device` | Detector provenance |
| `confidence_threshold`, `iou_threshold` | Configured inference thresholds |
| `processed_frame_count` | Frames successfully processed |
| `detection_row_count` | Canonical rows emitted |
| `detection_schema_version` | Version of the table contract |
| `annotated_video_generated` | Whether final annotated MP4 exists |
| `class_counts` | Counts for the five canonical vehicle classes |
| `package_versions` | Available project/runtime package versions |

### `RunManifest`

`manifest.json` contains `analysis_run`, input/configuration paths,
`generated_artifacts`, `warnings`, `pipeline_stage_reached`, `created_at_utc`,
and optional `detection`, `tracking`, and `scene_processing` summaries. A
successful Stage 4 manifest has status `completed` and stage
`scene_and_trajectory_processing`. A failure has status `failed`, diagnostic
warnings, and reports the last stage backed by finalized artifacts. A summary
is omitted when its complete artifact set was aborted.

`generated_artifacts` values are simple filenames relative to the run
directory. They remain portable when the complete run directory moves.
`input_files`, `configuration_files`, `analysis_run.video_path`, and
`analysis_run.artifact_directory` echo local invocation paths and can be
relative or absolute; they are local provenance, not portable identifiers.

## `detections.parquet` schema

Schema version: `1.0.0`.

All fields are required/non-null:

| Column | Parquet logical type |
| --- | --- |
| `run_id` | string |
| `frame_index` | int64 |
| `timestamp_s` | float64 |
| `detection_id` | string |
| `source_class_id` | int64 |
| `source_class_name` | string |
| `vehicle_class` | string |
| `confidence` | float64 |
| `x1`, `y1`, `x2`, `y2` | float64 |

File metadata records `traffic_junction_schema=detections` and
`traffic_junction_schema_version=1.0.0`. A no-detection run writes the same
schema with zero rows.

### `TrackObservation`

An active row exists only when a backend track is associated with a current
canonical detection:

| Field | Type | Meaning |
| --- | --- | --- |
| `run_id` | string | Owning run |
| `frame_index`, `timestamp_s` | integer, float | Current source frame and derived time |
| `track_id` | string | Class-qualified stable backend ID, for example `car:0` |
| `vehicle_class` | `VehicleClass` | Canonical class |
| `confidence` | float | Current detection confidence |
| `bbox` | `BoundingBox` | Current detection-associated pixel box |
| `representative_x` | float | `(x1 + x2) / 2` |
| `representative_y` | float | `y2` |
| `tracking_state` | `TrackingState` | Always `active` for this row type |
| `source_detection_id` | string | Current canonical detection provenance |

Lost or terminated states cannot be serialized as `TrackObservation`, avoiding
fabricated geometry.

### `TrackLifecycleEvent`

| Field | Type | Meaning |
| --- | --- | --- |
| `run_id`, `track_id` | string | Run and track identity |
| `event_frame_index` | integer | Frame where the transition occurred |
| `event_timestamp_s` | float | Derived event time |
| `previous_state` | `TrackingState` or null | Null only for creation |
| `new_state` | `TrackingState` | Transition destination |
| `reason` | lifecycle reason enum | Why the transition occurred |

### `TrackingRunSummary`

`manifest.tracking` records tracker type/backend/version, all configured
thresholds, buffer length, observation and lifecycle row counts, unique tracks,
active observations, lost transitions, terminated tracks, and both schema
versions.

## `track_observations.parquet` schema

Schema version `1.0.0`; every column is non-null:

| Column | Type |
| --- | --- |
| `run_id`, `track_id`, `source_detection_id`, `vehicle_class`, `tracking_state` | string |
| `frame_index` | int64 |
| `timestamp_s`, `confidence` | float64 |
| `x1`, `y1`, `x2`, `y2` | float64 |
| `representative_x`, `representative_y` | float64 |

## `track_lifecycle.parquet` schema

Schema version `1.0.0`:

| Column | Type / nullability |
| --- | --- |
| `run_id`, `track_id`, `new_state`, `reason` | non-null string |
| `event_frame_index` | non-null int64 |
| `event_timestamp_s` | non-null float64 |
| `previous_state` | nullable string |

Both tracking artifacts remain valid zero-row Parquet files.

## Stage 4 canonical records

### `SceneAssignment`

One row is emitted for every active `TrackObservation`.

| Field | Type | Meaning |
| --- | --- | --- |
| `run_id`, `track_id` | string | Run and stable track identity |
| `frame_index`, `timestamp_s` | int, float | Source-frame identity |
| `representative_x`, `representative_y` | float | Canonical pixel bottom centre |
| `coordinate_system` | `CoordinateSystem` | Source scene geometry system; representative values remain pixels |
| `assignment_status` | `AssignmentStatus` | Assignment quality |
| `approach_id`, `lane_id` | nullable string | Deterministically selected context |
| `zone_ids` | list of strings | All matching zones in deterministic order |
| `ambiguity_reason` | nullable string | Stable diagnostic for overlaps/conflicts |

### `TrajectoryPoint`

| Field | Type | Meaning |
| --- | --- | --- |
| identity/frame/representative fields | scalar | Same active observation and pixel point |
| `approach_id`, `lane_id` | nullable string | Assignment context used for direction |
| `sample_count` | int | Samples in the current estimation window |
| `elapsed_s` | float | First-to-last window time |
| `displacement_px` | float | Net pixel displacement |
| `velocity_x_px_per_s`, `velocity_y_px_per_s` | nullable float | Least-squares image-axis slopes |
| `heading_degrees` | nullable float | Image-axis heading: 0 right, 90 down |
| `motion_state` | `MotionState` | Moving, stationary, or unknown |
| `travel_direction` | `TravelDirection` | Approach-relative classification |
| `direction_valid` | bool | Whether a moving approach-relative classification was available |
| `direction_reason` | string | Explicit estimator/classifier rationale |

These are pixel-motion diagnostics. They are not calibrated physical speed.

### `GateState`

| Field | Type | Meaning |
| --- | --- | --- |
| `run_id`, `track_id`, `gate_id` | string | Run, track, and relevant gate |
| `frame_index`, `timestamp_s` | int, float | Source-frame identity |
| `signed_distance_px` | float | Directed infinite-line distance |
| `projection_fraction` | float | Projection along segment: 0 at `p1`, 1 at `p2` |
| `within_segment_extent` | bool | Projection lies within the finite segment |
| `within_proximity_buffer` | bool | Within extent and configured line-distance buffer |
| `side` | `GateSide` | Sign after boundary tolerance |
| `relevance_scope` | string | `lane`, `approach`, or `unscoped` |

This row does not state that a gate was crossed.

### `SceneRunSummary`

`manifest.scene_processing` records the source coordinate system, video
reference dimensions, row counts for all three artifacts, counts by assignment
status, direction-valid count, three schema versions, preview/overlay flags,
and scene warnings.

## Stage 4 Parquet schemas

All three schema versions are `1.0.0` and support valid zero-row files.

### `scene_assignments.parquet`

| Columns | Type / nullability |
| --- | --- |
| `run_id`, `track_id`, `coordinate_system`, `assignment_status` | non-null string |
| `frame_index` | non-null int64 |
| `timestamp_s`, `representative_x`, `representative_y` | non-null float64 |
| `approach_id`, `lane_id`, `ambiguity_reason` | nullable string |
| `zone_ids` | non-null list of nullable string elements |

### `trajectory_points.parquet`

| Columns | Type / nullability |
| --- | --- |
| `run_id`, `track_id`, `motion_state`, `travel_direction`, `direction_reason` | non-null string |
| `approach_id`, `lane_id` | nullable string |
| `frame_index`, `sample_count` | non-null int64 |
| `timestamp_s`, representative fields, `elapsed_s`, `displacement_px` | non-null float64 |
| velocity components, `heading_degrees` | nullable float64 |
| `direction_valid` | non-null boolean |

### `gate_states.parquet`

| Columns | Type / nullability |
| --- | --- |
| `run_id`, `track_id`, `gate_id`, `side`, `relevance_scope` | non-null string |
| `frame_index` | non-null int64 |
| `timestamp_s`, `signed_distance_px`, `projection_fraction` | non-null float64 |
| `within_segment_extent`, `within_proximity_buffer` | non-null boolean |

Before any Parquet filename becomes final, storage reopens its temporary
candidate and verifies the exact schema (including version metadata) and
physical row count. Successful manifest counts therefore describe readable
final files rather than only in-memory counters.

## Calibration diagnostics

`calibration_summary.json` records source/derived run IDs, scene ID,
calibration status, active observations, approach/lane/zone assignment counts,
fully unassigned, ambiguous and excluded counts, gate-state rows, and
toward/away/crosswise/stationary/unknown direction rows. Its rates use active
observations as the denominator and safely return zero for a zero-observation
source.

Warnings such as all-unassigned, no gate states, unobserved entry/exit zones,
high ambiguity, one dominant polygon, and draft/placeholder status are
diagnostic rather than universal acceptance thresholds.

`source_run_reference.json` contains checksums and paths for the parent
manifest, video metadata, canonical tracks, optional lifecycle artifact, and
source video. `calibration_manifest.json` records `parent_run_id`, scene
checksum/status, schema versions, `perception_artifacts_reused: true`,
generated filenames, and warnings. It is written last.

## Stage 6 canonical rows

- `CrossingIntervalCount`: interval/coverage, explicit dimension scope, count,
  composition, hourly-flow value, and basis.
- `MovementDemand`: movement scope, coverage, class count/composition, and flow.
- `HeadwayObservation`: consecutive accepted events in one configured stream.
- `TravelTimeObservation`: retained valid or excluded movement travel time.
- `PcuDemand`: class count, factor/contribution, separate truck sensitivity,
  exclusion, context, and methodology.
- `AggregateStatistic`: sample/valid/excluded counts and descriptive measures.
- `AggregationDiagnostic`: stable reason, severity, event/interval context,
  and canonical JSON details.

All seven Parquet schemas are version `1.0.0`. Peaks and PHF availability are
summary models. `CapacityResult` and `ValidationResult` remain future
boundaries; no Stage 6 row is a capacity or signal-performance claim.
## Stage 5 canonical rows

- `CrossingEvent`: deterministic identity/key, gate and directional context,
  interpolated frame time/coordinate, bracketing signed distances, projection,
  class, confidence, approach, and lane.
- `ZoneEvent`: stable entry/exit, primary zone/type, adjacent zone IDs, first
  candidate time/position, confirmation time, class, and confidence.
- `MovementEvent`: origin/destination/junction links, configured type,
  completion status, travel time, confidence, and explicit uncertainty.
- `EventDiagnostic`: track/time, stable reason code, optional gate/zone/
  movement context, candidate key, severity, and deterministic details.

The corresponding Parquet schemas are independently versioned `1.0.0`.

## Stage 7 canonical rows

- `DesignDemand` records the selected complete interval, movement, vehicle/PCU
  rates, Stage 6 grouping keys, source, method, step, and provenance.
- `LaneGroupDemand` records explicit allocations, directional shares, and
  unresolved demand.
- `SaturationFlowResult` retains width method/table row, base and corrected
  flow, every factor, lane use, source, and assumption status.
- Flow, phase, green, timing, and capacity rows retain `qi`, `Si`, `yi`,
  phase-critical choice, timing terms, capacity, saturation, and control.
- Warning, summary, manifest, and source-reference models preserve diagnostics
  and immutable provenance.

Stage 7 Parquet schemas are version `1.0.0`; list values use named JSON-string
columns where a flat table is required.
## GUI v1 contract additions

- `project_schema_version`: filesystem project contract version.
- `demand_schema_version`: editable/imported scenario-demand contract.
- `scene_document_schema_version`: separate camera/engineering geometry.
- `effective_green_s` (`gN`): usable effective phase green.
- `actual_phase_allocation_s` (`GN`): `gN + lN + RN`.
- `displayed_green_s` (`KN`): controller indication, `GN - aN - RN`.
- `minimum_displayed_green_s` (`Kmin,N`): configured controller constraint.
- `displayed_green_deficit_s`: positive shortfall below `Kmin,N`.
- `effective_green_reconciled`: `sum(gN) = C - L`.
- `controller_cycle_reconciled`: `sum(KN + aN + RN) = C`.

Legacy `actual_green_s` is an input-only compatibility alias and is never
emitted by new serialization.
