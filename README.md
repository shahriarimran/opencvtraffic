# Computer-Vision-Based Traffic Flow Analysis

This alpha Python project performs reproducible, batch-first vehicle
detection, multi-object tracking, and scene-relative trajectory processing on a
local fixed-camera traffic MP4. It is a modular monolith with project-owned
domain records and immutable per-run artifacts.

Current package version: `0.2.0a2`.

GUI v1.1 provides a persistent menu/toolbar workbench with a model explorer,
docked inspector and output console, status bar, geometry/video/definition
views, backend-sourced result overlays, and a reusable table viewer. See the
[workbench guide](docs/workbench_ui.md) and
[keyboard shortcuts](docs/keyboard_shortcuts.md).

This release adds an operational, localhost-only FastAPI + React desktop-style
engineering workbench while preserving the Stage 0–7 CLI and Python calculation engine. To
run the production GUI:

```powershell
cd apps/web
npm install
npm run build
cd ../..
traffic-junction gui
```

For development, run `traffic-junction api --reload` and, in `apps/web`,
`npm run dev`. See [the GUI guide](docs/gui.md) and
[API reference](docs/api.md).

The implemented pipeline now reaches optional Stage 7 preliminary junction
engineering assessment. Full
analysis turns accepted canonical Stage 5 events into interval counts, movement
demand, headway and travel-time observations, PCU demand, descriptive
statistics, peaks, and PHF availability diagnostics. See
[`docs/traffic_aggregation.md`](docs/traffic_aggregation.md).
Stage 7 then consumes only accepted Stage 6 demand artifacts and applies the
documented SEAA3842/SAB3843 pre-timed workflow. See
[`docs/seaa3842_signal_design.md`](docs/seaa3842_signal_design.md).

Stage 5 can also be replayed without perception or scene recomputation:

```powershell
traffic-junction event-reprocess --run-dir <stage4-run> --scene <scene.yaml>
```

Stage 6 can be replayed from either a full Stage 5+ run or a derived event run:

```powershell
traffic-junction aggregate-reprocess `
  --run-dir <stage5-run> `
  --aggregation-config configs/aggregation/default.yaml
```

Stage 7 can be replayed without video or upstream processing:

```powershell
traffic-junction engineering-reprocess `
  --run-dir <stage6-run> `
  --engineering-config configs/engineering/seaa3842_pretimed.yaml `
  --output artifacts/engineering
```

## Implemented scope: Stages 0–7

The `analyze` workflow:

1. validates scene, computer-vision, and engineering YAML;
2. probes and identifies a local MP4;
3. streams one frame at a time;
4. converts YOLO output into canonical `Detection` records;
5. passes canonical detections into an isolated ByteTrack adapter;
6. records active `TrackObservation` rows and separate lifecycle transitions;
7. assigns bottom-centre representative points to configured approaches, lanes,
   zones, and exclusion regions;
8. estimates bounded-history pixel motion and direction relative to configured
   approach vectors;
9. records signed distance, finite-segment projection, side, and proximity for
   relevant gates;
10. confirms deterministic gate crossings and stable primary-zone transitions;
11. sequences declared or explicitly incomplete movement events;
12. aggregates half-open, run-start-aligned intervals from accepted events;
13. computes movement demand, headway, travel-time, configurable PCU,
    descriptive statistics, peaks, and PHF availability;
14. optionally applies a configured 2–4 phase preliminary engineering
    assessment and validates its timing plan;
15. writes versioned canonical artifacts and compact CSV summaries; and
16. optionally writes an annotated MP4 with bounded scene, track, trajectory,
    and event overlays.

Physical speed without calibration, queue/delay estimation, certified design,
level of service, adaptive control, microscopic simulation, ML optimization,
and live streams are not implemented. The GUI and API expose preliminary
engineering work without changing those boundaries.
A geometric gate state is not a crossing event, and a unique track is not a
counted traffic event.

See the [scene calibration guide](docs/scene_calibration.md),
[architecture](docs/architecture.md), the
[configuration reference](docs/configuration.md), the
[data dictionary](docs/data_dictionary.md), and
[limitations](docs/limitations.md). Release history is in
[CHANGELOG.md](CHANGELOG.md), and accepted architectural decisions are indexed
under [docs/adr](docs/adr/README.md).

## Install

Python 3.11 or newer is required.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Runtime integrations are Ultralytics for YOLO, PyArrow for Parquet, Shapely for
scene geometry, and the pinned public `trackers` ByteTrack implementation.
Supervision supplies the backend's documented detector-neutral exchange type,
but that type remains inside `ByteTrackAdapter`. Shapely objects remain inside
the `scene` module.

## Configure

The CV YAML is the single source for detector and tracker settings:

```yaml
detector:
  type: yolo
  model: yolo11n.pt
  confidence_threshold: 0.35
  iou_threshold: 0.45
  device: cpu
tracker:
  type: bytetrack
  track_high_threshold: 0.50
  track_low_threshold: 0.10
  match_threshold: 0.80
  track_buffer_frames: 30
classes:
  source_mapping:
    car: car
    motorcycle: motorcycle
    bus: bus
    truck: truck
```

`track_low_threshold` must be lower than `track_high_threshold`. Detections
below the low threshold are excluded; the interval up to the high threshold is
available for ByteTrack recovery association. `match_threshold` retains the
existing ByteTrack cost convention and is translated to minimum IoU as
`1 - match_threshold`. The recovery buffer is measured in processed frames.

Separate ByteTrack instances are used per canonical class, preventing a car
track from being reassigned to a truck detection.

The repository includes an explicit Stage 4.5 workflow. It does not invent road
geometry:

```powershell
traffic-junction scene-frame `
  --video data/raw/junction.mp4 `
  --frame-index 0 `
  --output artifacts/scene_previews/junction_frame_0.png

traffic-junction scene-init `
  --video data/raw/junction.mp4 `
  --output configs/scenes/junction.yaml `
  --coordinate-system normalized_image `
  --frame-index 0

traffic-junction scene-validate `
  --video data/raw/junction.mp4 `
  --scene configs/scenes/junction.yaml

traffic-junction scene-preview `
  --video data/raw/junction.mp4 `
  --scene configs/scenes/junction.yaml `
  --frame-index 0 `
  --show-vertices `
  --show-coordinates `
  --output artifacts/scene_previews/junction_preview.png
```

`configs/scenes/junction.yaml` contains analysis-ready geometry but remains a
manually unvalidated `draft`; its real movement mapping is intentionally
empty. `example_scene.yaml`,
`scene_template.yaml`, and `four_leg_normalized_template.yaml` are
`placeholder` geometry. A placeholder or incomplete calibration-aware scene is
blocked from full `analyze`; populate and review the real draft first.

After an existing Stage 3 run is available, iterate on geometry without
rerunning YOLO or ByteTrack:

```powershell
traffic-junction scene-reprocess `
  --run-dir artifacts/<parent_run_id> `
  --scene configs/scenes/junction.yaml `
  --output artifacts/scene_calibration
```

This produces assignments, trajectories, geometric gate states, a preview, and
descriptive calibration diagnostics in a new immutable derived run. Follow it
with `event-reprocess`, then `aggregate-reprocess`, to regenerate downstream
evidence without rerunning perception or geometry.

## Run

```powershell
traffic-junction analyze `
  --video data/raw/junction.mp4 `
  --scene path/to/manually_calibrated_scene.yaml `
  --cv-config configs/cv/example_cv.yaml `
  --engineering-config configs/engineering/example_engineering.yaml `
  --aggregation-config configs/aggregation/default.yaml `
  --stage7-engineering-config configs/engineering/seaa3842_pretimed.yaml `
  --output artifacts
```

- `--max-frames N` processes only the first positive number of frames.
- `--no-annotated-video` skips `annotated_video.mp4`.

With an analysis-ready optional Stage 7 configuration, success output includes
`Stage reached: junction_engineering_assessment`. Without it—or if its
engineering inputs are incomplete—the valid run stops truthfully at Stage 6
and preserves all Stage 0–6 artifacts.

Each successful run contains:

```text
artifacts/
└── <run_id>/
    ├── manifest.json
    ├── resolved_config.yaml
    ├── resolved_aggregation.yaml
    ├── video_metadata.json
    ├── detections.parquet
    ├── track_observations.parquet
    ├── track_lifecycle.parquet
    ├── scene_assignments.parquet
    ├── trajectory_points.parquet
    ├── gate_states.parquet
    ├── crossing_events.parquet
    ├── zone_events.parquet
    ├── movement_events.parquet
    ├── event_diagnostics.parquet
    ├── interval_counts.parquet
    ├── movement_demand.parquet
    ├── headway_observations.parquet
    ├── travel_time_observations.parquet
    ├── pcu_demand.parquet
    ├── aggregate_statistics.parquet
    ├── aggregation_diagnostics.parquet
    ├── demand_summary.csv
    └── annotated_video.mp4  # omitted with --no-annotated-video
```

`track_observations.parquet` contains detection-associated active rows only.
Lost and terminated transitions have no fabricated coordinates and are stored
in `track_lifecycle.parquet`. At end of video, every remaining track receives an
explicit terminated event with reason `end_of_video`.

The representative point is the bottom centre of the box:

```text
representative_x = (x1 + x2) / 2
representative_y = y2
```

It remains in image pixels. Frame timestamps remain MVP estimates derived as
`frame_index / fps`.

Scene assignment uses Shapely boundary-inclusive membership. Overlaps are
resolved reproducibly by descending configured priority, smaller polygon area,
then lexical ID, while ambiguous matches remain explicitly marked. Exclusion
zones take precedence. Trajectory velocity and displacement are pixel-space
diagnostics only; no camera calibration or physical-speed claim is made.

Gate-state rows contain geometry only: signed line distance, projection
fraction, side, segment extent, and proximity. They do not say that a vehicle
crossed a gate and are not inputs to any count in this release.

`generated_artifacts` entries in the manifest are run-directory-relative
filenames and are portable with the run directory. Source, configuration, and
`artifact_directory` paths echo the local invocation; they may be relative or
absolute and are not portable provenance identifiers.

## Development checks

```powershell
python -m pytest --cov=traffic_junction --cov-report=term-missing
python -m ruff check .
python -m mypy src
python -m compileall -q src tests
python -m pip check
```

Tests use injected predictors, captures, trackers, and writers. A contract test
also exercises the pinned public ByteTrack API without a model, network, or
GPU. The integration suite generates a tiny geometric MP4 at test time and
exercises real OpenCV probing, frame streaming, annotation, Parquet read-back,
manifest counts, stable synthetic IDs, and lifecycle recovery. No fixture
footage or model weights are downloaded.

Optional user-managed real-MP4 smoke test:

```powershell
traffic-junction analyze `
  --video C:\path\to\short-traffic.mp4 `
  --scene path/to/manually_calibrated_scene.yaml `
  --cv-config configs/cv/example_cv.yaml `
  --engineering-config configs/engineering/example_engineering.yaml `
  --output artifacts\smoke `
  --max-frames 300
```

Reopen both tracking Parquet files, play the annotated output, and visually
inspect several vehicles for ID continuity. Visual inspection is qualitative;
it is not formal multiple-object-tracking validation.

## Operational guarantees

- Processing and artifact writes are bounded per frame.
- Ultralytics and tracker backend objects do not cross their adapters.
- Track state is reset before each run and terminated IDs cannot be reused
  within a run.
- Trajectory tails and stale-tail retention are bounded.
- Lifecycle metadata is O(unique tracks), which is retained to count unique IDs
  and reject reuse of terminated IDs; Stage 4 history is a configured bounded
  deque per currently active/lost track and is released on termination.
- Text and binary artifacts use same-directory temporary paths, collision
  refusal, and exclusive publication.
- Every Parquet candidate is reopened and its exact schema and row count are
  checked before publication; annotated video must reopen and decode.
- Foundational artifacts finalize in order: detections, track observations,
  lifecycle, scene assignments, trajectories, gate states, then optional
  annotation.
- The manifest is atomically published last. Failed manifests only include
  summaries backed by finalized artifacts.

## License

MIT. See [LICENSE](LICENSE).
