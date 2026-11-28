# Scene calibration

Stage 4.5 provides a repeatable manual calibration loop for one fixed camera. It
does not infer lanes, segment roads, calibrate a camera, or promote a scene's
status automatically. The Pydantic `SceneConfiguration` remains the only scene
schema.

## Coordinate convention

`normalized_image` is recommended for reusable scene files:

- the origin `[0.0, 0.0]` is the top-left image corner;
- x increases rightward;
- y increases downward;
- `[1.0, 1.0]` is the bottom-right corner.

Every normalized coordinate must remain inside `[0, 1]`. Runtime conversion is
deterministic: x is multiplied by video width and y by video height. The
configured reference dimensions must still match the selected video. Pixel
scenes are never silently rescaled, and neither coordinate system implies a
physical distance or speed.

## Status and evidence

| Status | Meaning |
| --- | --- |
| `placeholder` | Generic theoretical geometry; blocked from full analysis |
| `draft` | Edited but not yet visually and analytically checked |
| `calibrated` | Manually aligned with a declared source frame |
| `validated` | Also reviewed against real trajectories and diagnostics |

`calibrated` and `validated` require a source frame index. `validated` also
requires validation notes or a summary reference. Commands never infer or
silently promote either status. Change status only as an explicit user edit
after the required review.

## Calibration loop

1. Export a clean frame:

   ```powershell
   traffic-junction scene-frame `
     --video data/raw/junction.mp4 `
     --frame-index 0 `
     --output artifacts/scene_previews/junction_frame_0.png
   ```

2. Initialize a scene YAML:

   ```powershell
   traffic-junction scene-init `
     --video data/raw/junction.mp4 `
     --output configs/scenes/junction.yaml `
     --coordinate-system normalized_image `
     --frame-index 0
   ```

3. Use the normalized image convention above.
4. Draw `junction_center` first so the central decision area is explicit.
5. Draw approach polygons around inbound road regions.
6. Draw entry zones upstream and exit zones downstream.
7. Draw inbound lane polygons within the appropriate approaches.
8. Draw each gate across the lane, perpendicular to traffic movement. The
   `p1 → p2` direction controls the reported geometric side.
9. Set each `toward_junction_vector` in image axes.
10. Validate:

    ```powershell
    traffic-junction scene-validate `
      --video data/raw/junction.mp4 `
      --scene configs/scenes/junction.yaml
    ```

11. Generate a preview, optionally selecting layers and vertex annotations:

    ```powershell
    traffic-junction scene-preview `
      --video data/raw/junction.mp4 `
      --scene configs/scenes/junction.yaml `
      --frame-index 0 `
      --show-vertices `
      --show-coordinates `
      --output artifacts/scene_previews/junction_preview.png
    ```

12. Reprocess existing canonical tracks:

    ```powershell
    traffic-junction scene-reprocess `
      --run-dir artifacts/<parent_run_id> `
      --scene configs/scenes/junction.yaml `
      --output artifacts/scene_calibration
    ```

13. Inspect assignment rates, unassigned and ambiguous observations, observed
    entry/exit zones, direction categories, and gate-state rows.
14. Adjust coordinates and repeat validation, preview, and reprocessing.
15. Change status to `calibrated` only after manual visual review.
16. Change status to `validated` only after trajectory diagnostics and, later,
    independent Stage 5 count validation.

Warnings are descriptive, not universal pass/fail thresholds. A high unassigned
rate can reveal poor geometry, but the acceptable rate is site- and
camera-specific.

## Empty editable draft

```yaml
scene_id: junction_001
coordinate_system: normalized_image
reference_frame:
  width_px: 640
  height_px: 360
calibration:
  status: draft
  source_video_name: junction.mp4
  source_video_sha256: null
  source_frame_index: 0
  reference_image: junction_frame_0.png
  calibrated_by: null
  calibrated_at_utc: null
  notes:
    - Populate geometry using the exported reference frame.
geometry:
  boundary_tolerance_px: 2.0
approaches: []
lanes: []
zones: []
gates: []
trajectory:
  history_length: 20
  direction_window: 7
  maximum_gap_frames: 10
  minimum_displacement_px: 4.0
  direction_cosine_threshold: 0.50
```

This file is schema-valid and suitable for editing and preview. It is not
analysis-ready.

## Representative objects

```yaml
approaches:
  - id: north_approach
    polygon:
      - [0.40, 0.00]
      - [0.50, 0.00]
      - [0.50, 0.35]
      - [0.40, 0.35]
    priority: 10
    toward_junction_vector: [0.0, 1.0]
lanes:
  - id: north_inbound_1
    approach_id: north_approach
    polygon:
      - [0.40, 0.00]
      - [0.50, 0.00]
      - [0.50, 0.35]
      - [0.40, 0.35]
    priority: 10
zones:
  - id: north_entry
    zone_type: entry
    approach_id: north_approach
    polygon:
      - [0.40, 0.00]
      - [0.50, 0.00]
      - [0.50, 0.16]
      - [0.40, 0.16]
    priority: 20
gates:
  - id: north_stopline
    approach_id: north_approach
    lane_ids: [north_inbound_1]
    p1: [0.40, 0.34]
    p2: [0.50, 0.34]
    proximity_buffer_px: 10.0
```

These coordinates are illustrative only.

## Derived artifact contract

```text
artifacts/scene_calibration/<derived_run_id>/
├── calibration_manifest.json
├── resolved_scene.yaml
├── calibration_summary.json
├── scene_assignments.parquet
├── trajectory_points.parquet
├── gate_states.parquet
├── scene_preview.png
└── source_run_reference.json
```

The original run remains unchanged. The derived run references checksummed
source perception artifacts and does not copy the video, detections, or tracks.
Its manifest is written last.

Conflict points are not configured. They are potential interactions between
movement paths, not desired collision locations. Stage 5—not the scene file—must
define confirmed crossing events and any later movement/count logic.
## Handoff to event extraction

Before a real Stage 5 run, confirm gate endpoint order, proximity buffers, entry
and exit zone meanings, junction coverage, gate direction policies, and every
movement definition. Promote calibration status only through manual review.
`event-reprocess` requires the exact Stage 4 scene and will not rerun
perception or geometry.
