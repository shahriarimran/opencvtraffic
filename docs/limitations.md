# Alpha limitations

This release performs vehicle detection, motion-based multi-object tracking,
deterministic scene assignment, bounded pixel-trajectory estimation, and
geometric gate-state extraction. None has been formally validated against
labelled traffic footage or accepted traffic-count/MOT metrics.

## Tracking limitations

- ByteTrack is motion/overlap based and has no appearance re-identification.
- IDs can switch when similar vehicles overlap, cross closely, accelerate
  abruptly, leave the view, or remain occluded beyond the recovery buffer.
- A recovered ID means the backend associated a detection; it does not prove
  physical identity.
- Newly spawned backend tracks require a subsequent association before a
  canonical active observation is emitted.
- Per-class backend isolation prevents cross-class reassignment, but a detector
  class change can end one track and create another.
- `lost` means temporarily unobserved, not physically stopped or departed.
- `terminated` records buffer expiry or video closure, not a verified scene exit.
- The annotated MP4 and manual ID-continuity inspection are diagnostic only.

Unique track IDs, lane assignments, and gate states must not be interpreted as
traffic counts. There is no duplicate-count prevention, crossing event, or
movement classification.

## Scene and trajectory limitations

- The repository example scene is placeholder geometry and is not calibrated
  to either repository MP4. Operators must define real polygons manually and
  inspect a scene preview.
- `configs/scenes/junction.yaml` is a truthful empty draft derived from video
  metadata, not calibrated geometry. The four-leg template remains theoretical
  even when it yields nonzero assignments.
- Calibration diagnostics describe how tracks intersect configured geometry;
  they do not prove physical correctness. No universal assignment-rate or
  ambiguity threshold is imposed.
- Scene reprocessing trusts finalized canonical Stage 3 observations after
  schema/checksum validation; it cannot correct detector or tracker errors.
- Polygon assignment uses a 2D representative point and cannot prove which
  physical lane a vehicle occupies under perspective, occlusion, or overlap.
- Boundary tolerance, priority, smaller-area, and lexical-ID rules make output
  reproducible; they do not make an ambiguous scene physically correct.
- Direction is relative to a manually configured image-space approach vector.
- Least-squares velocity, displacement, and heading are pixel diagnostics. They
  are not physical speed and are not perspective-corrected.
- A stationary classification means net pixel displacement stayed below the
  configured threshold over the estimator window.
- Gate side, distance, projection, extent, and proximity are instantaneous
  geometry. They do not establish a transition, crossing, valid count, or
  travel movement.
- `world` configuration is reserved and rejected by Stage 4 processing.

## Detection and video limitations

- Only configured Ultralytics YOLO detection and one local MP4 are supported.
- Model availability, licensing, calibration, and suitability remain the
  operator's responsibility.
- Codec support depends on the installed OpenCV build.
- Timestamps are `frame_index / fps`, not decoded presentation timestamps.
- Occlusion, perspective, weather, lighting, camera motion, small objects, and
  congestion can reduce both detection and tracking quality.

## Unsupported analysis

There is no queue estimation, physical speed estimation, saturation flow,
signal timing, delay, capacity assessment, level of service, model training,
live stream, database, certified design approval, or PDF report. Descriptive event
aggregation, project-configured PCU, peaks, and PHF availability are
implemented; they are not an engineering assessment.

Conflict/collision points are deliberately absent. Potential conflicts arise
from later inferred movement paths; they are not desired locations to encode in
a scene calibration file.

Engineering YAML remains provenance only. Stage 6 uses a separate aggregation
configuration and does not consume engineering assumptions.

## Operational limitations

- Runs are local and single-process.
- Lifecycle bookkeeping is O(unique tracks) so exact unique-ID reporting and
  terminated-ID reuse rejection remain possible on long runs.
- Scene trajectory memory is bounded per active/lost track and released on
  termination; the lifecycle manager still retains O(unique tracks) metadata.
- The effective tracker low-confidence bound cannot be lower than the detector
  confidence threshold.
- Final-file safeguards cannot prevent later manual filesystem edits.
- Footage, weights, privacy, retention, lawful collection, and access control
  remain the operator's responsibility.

Do not use alpha output for traffic control, safety decisions, regulatory
submissions, engineering certification, or measured-demand claims.
## Stage 5 limitations

Event accuracy depends on tracking continuity and manually calibrated gates and
zones. Pixel coordinates do not imply physical distance or speed. A crossing
may be conservatively rejected when evidence is sparse. Unconfigured movement
pairs remain unknown by design.

## Stage 6 limitations

Demand accuracy cannot exceed Stage 5 event accuracy or scene calibration
quality. Run-start intervals are not wall-clock intervals. PCU factors are
project assumptions, not universal equivalencies. Headway and travel time are
descriptive event-time measures, not physical speed. Partial extrapolation can
amplify short or unrepresentative coverage and is disabled by default. Stage 6
demand artifacts contain no capacity, signal, delay, queue, or recommendation.
Physical spacing is unavailable without world calibration; density in
vehicles/km is unavailable without physical segment length or valid physical
speed. Counts do not imply sight or braking distance. Non-car detector recall
remains uncertain, and PCU accuracy inherits classification errors. Short
clips do not support hourly measures or PHF. Headway depends on correct gate,
direction, and lane assignment; travel time depends on complete movement
trajectories.

## Stage 7 limitations

Stage 7 is preliminary and not certified. Geometry, lane use, phases, factors,
Cm, Cp, and controller assumptions are manual/configured, not observations.
Pedestrian demand is not measured; unavailable/not-assessed emits a warning,
does not mean zero, and makes no compliance claim. Stage 7 has no queue/delay
model, clearance calculation, conflict inference, adaptive control, simulation,
ML optimization, physical speed/density, alignment, pavement, drawings, or
approval. Synthetic smoke evidence is software integration evidence only;
real-junction engineering validation remains pending.
# GUI v1.1 limitations

- Stage 8A remains pending; assessment promotion is unavailable.
- The Window Selection tool does not yet implement directional
  enclosure/crossing geometry.
- Tracks and Events require an explicitly selected compatible saved run; the UI
  never triggers inference by opening those views.
- The table viewer uses saved summaries and has no direct Parquet browser.
- XLSX output is delegated to backend report export.
- Mobile operation and dark theme are not release requirements.
