# Configuration reference

Analysis requires scene, computer-vision, and engineering YAML documents. Each
is validated independently and the resolved values are persisted in
`resolved_config.yaml`. Unknown fields, coercive strings, booleans in numeric
fields, non-finite numbers, and empty IDs are rejected.

The examples under `configs/` are executable schema examples, not surveyed
geometry, approved weights, or an engineering recommendation.

## Scene configuration

CLI argument: `--scene`.

- `configs/scenes/example_scene.yaml` is illustrative normalized geometry only.
- `configs/scenes/scene_template.yaml` is the starting point for manual
  calibration.
- `configs/scenes/four_leg_normalized_template.yaml` is a theoretical
  `placeholder`; it is never real calibrated geometry.
- `configs/scenes/junction.yaml` is an empty `draft` initialized from the real
  `junction.mp4` metadata.
- `traffic-junction scene-init` and `scene-frame` create an empty scene draft
  and clean reference image.
- `traffic-junction scene-validate` reports schema validity, video compatibility,
  and analysis readiness separately.
- `traffic-junction scene-preview` renders one requested source frame with the
  configured geometry without running detection.

### Top-level fields

| Field | Type | Default / validation |
| --- | --- | --- |
| `scene_id` | non-empty string | required |
| `coordinate_system` | `pixel`, `normalized_image`, or `world` | required; `world` is rejected by Stage 4 processing |
| `reference_frame` | `{width_px, height_px}` or null | optional positive pixel authoring dimensions |
| `calibration` | mapping or null | optional maturity and source provenance |
| `approach_only_mode` | boolean | default false; readiness exception for polygonal approaches |
| `geometry` | mapping | optional; `boundary_tolerance_px: 1.0` |
| `trajectory` | mapping | optional; bounded-history policy below |
| `approaches` | list | default empty; required for analysis readiness |
| `lanes`, `gates` | lists | default empty |
| `zones` | list or null | optional |

Coordinates are finite `[x, y]` pairs. Normalized values must be within
`[0,1]`. Pixel values must be non-negative and, when `reference_frame` exists,
must lie within those dimensions. All supported processing rejects a configured
reference-frame/video mismatch. A legacy scene without reference dimensions is
interpreted against the video and produces a warning.

Polygons require at least three unique points, non-zero area, and no
self-intersection. Rings are open: do not repeat the first point at the end.
Shapely performs a second validity check after normalized coordinates are
converted to video pixels.

### `calibration`

| Field | Type | Meaning |
| --- | --- | --- |
| `status` | `placeholder`, `draft`, `calibrated`, or `validated` | explicit maturity |
| `source_video_name` | string or null | source filename |
| `source_video_sha256` | lowercase SHA-256 or null | optional exact video identity |
| `source_frame_index` | non-negative integer or null | reference frame |
| `reference_image` | string or null | exported clean-frame reference |
| `calibrated_by` | string or null | operator provenance |
| `calibrated_at_utc` | offset-aware timestamp or null | review time |
| `notes` | list of strings | calibration/validation evidence |
| `validation_summary_reference` | string or null | trajectory diagnostic reference |

`calibrated` and `validated` require a source frame index. `validated` also
requires notes or a validation-summary reference. Commands never promote
status implicitly. Missing calibration metadata preserves older scene-file
behavior but warns that maturity is unspecified.

### `approaches[]`

| Field | Type | Meaning |
| --- | --- | --- |
| `id` | non-empty string | unique approach ID |
| `entry_zone` | string or null | optional logical zone reference |
| `exit_zones` | list of strings | optional logical zone references |
| `polygon` | polygon or null | optional direct approach-assignment geometry |
| `priority` | integer | higher values win overlap selection; default 0 |
| `toward_junction_vector` | non-zero coordinate or null | image-axis vector pointing toward the junction |

Approach direction is used only to classify pixel trajectory direction as
`toward_junction`, `away_from_junction`, or `crosswise`. It is not a movement
or turning classification.

The legacy key `direction_vector` remains accepted; new/resolved files use
`toward_junction_vector`.

### `lanes[]`

| Field | Type | Meaning |
| --- | --- | --- |
| `id` | non-empty string | unique lane ID |
| `approach_id` | string | must identify an approach |
| `polygon` | polygon | boundary-inclusive lane geometry |
| `priority` | integer | overlap priority; default 0 |

When several polygons cover a representative point, selection is deterministic:
descending priority, smaller pixel area, then lexical ID. Overlap is still
reported as ambiguous. A selected lane can supply its approach when no direct
approach polygon matches; a direct/lane approach conflict is explicit
ambiguity.

### `zones[]`

| Field | Type | Meaning |
| --- | --- | --- |
| `id` | non-empty string | unique zone ID |
| `polygon` | polygon | boundary-inclusive geometry |
| `zone_type` | `entry`, `junction`, `exit`, `exclusion`, `other`, or legacy `general` | default `general` |
| `approach_id` | string or null | optional existing approach |
| `priority` | integer | deterministic ordering; default 0 |

A matching exclusion zone takes precedence and produces an `excluded`
assignment. It does not delete the canonical track observation.

### `gates[]`

| Field | Type | Unit / meaning |
| --- | --- | --- |
| `id` | non-empty string | unique gate ID |
| `approach_id` | string or null | optional existing approach scope |
| `lane_ids` | list of strings | optional existing lane scopes |
| `p1`, `p2` | distinct coordinates | directed segment in the selected coordinate system |
| `allowed_direction` | string or null | descriptive only in Stage 4 |
| `proximity_buffer_px` | non-negative number | signed-line-distance buffer in pixels; default 8 |

Legacy YAML keys `start` and `end` are accepted as aliases for `p1` and `p2`.
Resolved configuration serializes `p1`/`p2`. The `p1 → p2` orientation defines
positive and negative gate sides. Stage 4 emits geometry state only—never a
crossing event.

### `trajectory`

| Field | Default | Validation / behavior |
| --- | --- | --- |
| `history_length` | 30 | integer at least 2; per-track deque bound |
| `direction_window` | 8 | 2 through `history_length`; least-squares sample window |
| `maximum_gap_frames` | 30 | integer at least 1; larger gaps reset history |
| `minimum_displacement_px` | 3.0 | non-negative stationary threshold |
| `direction_cosine_threshold` | 0.5 | ratio from 0 through 1 |

Duplicate or non-increasing timestamps reset the affected history. Lost tracks
retain bounded history for possible recovery; termination releases it.
Displacement, velocity, and heading are image-pixel diagnostics. They are not
physical speed.

The legacy key `max_gap_frames` remains accepted; new/resolved files use
`maximum_gap_frames`.

### Analysis readiness

An editable draft may use empty geometry arrays and still pass schema
validation. Full analysis for a calibration-aware file additionally requires
at least one approach; at least one lane unless explicit polygonal
`approach_only_mode` is enabled; at least one `entry`, one `junction`, and one
`exit` zone; at least one gate; compatible video provenance; and a status other
than `placeholder`. A complete `draft` is accepted with a warning.

### Minimal Stage 4 scene

```yaml
scene_id: fixed_camera_a
coordinate_system: pixel
reference_frame: {width_px: 1920, height_px: 1080}
geometry: {boundary_tolerance_px: 1.0}
trajectory:
  history_length: 30
  direction_window: 8
  maximum_gap_frames: 30
  minimum_displacement_px: 3.0
  direction_cosine_threshold: 0.5
approaches:
  - id: north
    entry_zone: north_entry
    polygon: [[80, 0], [220, 0], [220, 400], [80, 400]]
    toward_junction_vector: [0, 1]
lanes:
  - id: north_lane
    approach_id: north
    polygon: [[100, 0], [200, 0], [200, 400], [100, 400]]
gates:
  - id: north_gate
    approach_id: north
    lane_ids: [north_lane]
    p1: [100, 300]
    p2: [200, 300]
    proximity_buffer_px: 8
zones:
  - id: north_entry
    zone_type: entry
    approach_id: north
    polygon: [[100, 0], [200, 0], [200, 100], [100, 100]]
```

## Computer-vision configuration

CLI argument: `--cv-config`. Example:
`configs/cv/example_cv.yaml`.

```yaml
cv_config_id: local_cv_v1
detector:
  type: yolo
  model: local_weights.pt
  confidence_threshold: 0.4
  iou_threshold: 0.5
  device: cpu
tracker:
  type: bytetrack
  track_high_threshold: 0.5
  track_low_threshold: 0.1
  match_threshold: 0.8
  track_buffer_frames: 30
classes:
  source_mapping:
    car: car
    motorcycle: motorcycle
    bus: bus
    truck: truck
```

Stage 2 supports `yolo`; Stage 3 supports `bytetrack`.
Confidence/IoU/association thresholds are finite ratios within `[0,1]`, and
`track_low_threshold` must be below `track_high_threshold`.
`match_threshold` retains the existing cost convention and is translated to
minimum IoU as `1 - match_threshold`. The missing-track buffer is measured in
processed frames.

The detector filters first, so the effective low-confidence tracking bound is
`max(detector.confidence_threshold, tracker.track_low_threshold)`. One backend
instance is used per canonical class. Valid destination classes are `car`,
`motorcycle`, `bus`, `truck`, and `other_vehicle`; unmapped source classes are
excluded.

## Engineering configuration

CLI argument: `--engineering-config`. Example:
`configs/engineering/example_engineering.yaml`.

```yaml
engineering_config_id: local_engineering_v1
methodology:
  name: local_preliminary_method
  version: draft-1
junction:
  signalized: true
  lost_time_per_cycle_s: 12.0
  existing_cycle_s: 90.0
approaches:
  north:
    lane_count: 1
    lane_width_m: 3.5
    grade_percent: 0.0
assumptions:
  pedestrian_phase_included: true
  parking_interference: false
  local_calibration_available: false
```

These are validated provenance values only. Stage 4 performs no capacity,
signal-timing, queue, or engineering calculation. Naming a methodology does
not establish conformance with it.

## Resolved configuration and failures

The validated three-document snapshot is written as `resolved_config.yaml`.
That snapshot—not later edits to source YAML—is the configuration associated
with a run.

Common failures include malformed YAML, unknown fields, duplicate IDs,
invalid/self-intersecting polygons, out-of-range coordinates, degenerate gates,
unknown references, zero approach vectors, incompatible trajectory windows,
pixel reference mismatch, unsupported `world` processing, invalid CV
thresholds/types, and invalid class mappings.

Expected failures return a non-zero CLI result. If Stage 0–1 metadata already
exists, a failed manifest records the diagnostic and only stages/summaries
backed by finalized artifacts.
## Event configuration

Every scene receives backward-compatible `events.schema_version: 1` defaults.
`events.crossing` defines hysteresis, displacement, transition-gap,
stable-side, finite-segment, projection, and proximity rules. `events.zones`
defines stable-zone confirmation, unassigned-gap tolerance, and initial-entry
emission. `events.movements` defines required entry/exit/junction evidence,
maximum duration, and whether a track can complete multiple movements.

Each gate may set `event_policy.enabled` and
`event_policy.allowed_travel_directions`. If directions are explicit,
`unknown` is not allowed. `movement_definitions` maps an entry-zone/exit-zone
pair to a unique ID, movement type, and permitted flag. Extra keys and invalid
zone types/references are rejected. See the theoretical four-leg template for
illustrative mappings; real mappings must be manually validated.

## Aggregation configuration

Stage 6 uses a separate strict document, normally
`configs/aggregation/default.yaml`. It is not part of scene, CV, or engineering
YAML. `intervals` defines durations, run-start alignment, empty/partial policy,
and optional partial extrapolation. `crossing_counts` selects dimensions.
`movement_counts` controls unknown/unconfigured scopes. `headway` and
`travel_time` define grouping and finite bounds. `pcu` explicitly covers every
canonical class with a nonnegative factor or null, an unknown-class policy,
methodology ID, roadway context, and separate truck sensitivity. `statistics`
controls sample threshold and descriptive measures.

Unknown keys, nonfinite values, missing PCU classes, invalid bounds, duplicate
durations, and unsupported alignment are rejected. The resolved document and
its canonical SHA-256 are recorded with every Stage 6 result.

## Stage 7 engineering assessment

`configs/engineering/seaa3842_pretimed.yaml` is the strict standalone Stage 7
document, distinct from the legacy Stage 0 provenance configuration. It
declares the complete-interval selector, authoritative scene-reference IDs,
lane groups and movement fractions, contiguous two-to-four-phase plan, widths,
factors, lost-time terms, cycle policy, reserve assumptions, provision checks,
pedestrian status, and scenario multiplier. Unknown keys are rejected.

`Cm` and `Cp` are nullable configured values and are never derived. Exact
course-table lookup is default; interpolation is explicit. Full analysis uses
`--stage7-engineering-config`; replay uses `--engineering-config`.

## GUI v1 project configuration

The browser persists configuration through the API. `project.yaml` records
driving side, roadway context, source mode, methodology, and active scenario;
scenario engineering continues to use the strict Stage 7 model. Each phase can
set `minimum_displayed_green_s`. An infeasible value is reported and never
silently changes the selected cycle.

`TRAFFIC_JUNCTION_PROJECTS_ROOT` selects the project root; the default is
repository-local `projects/`. API and GUI hosts remain loopback unless an
operator explicitly supplies another host.
