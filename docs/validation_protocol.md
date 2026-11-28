# Stage 4 validation protocol

The automated suite verifies implementation contracts. Real-video inspection
is diagnostic and must not be reported as accuracy validation.

## Automated acceptance

Run:

```powershell
python -m pytest --cov=traffic_junction --cov-report=term-missing
python -m ruff check .
python -m mypy src
python -m compileall -q src tests
python -m pip check
traffic-junction --help
traffic-junction analyze --help
traffic-junction scene-init --help
traffic-junction scene-frame --help
traffic-junction scene-validate --help
traffic-junction scene-preview --help
traffic-junction scene-reprocess --help
```

Acceptance requires:

- exact passing test and quality-gate results;
- explicit schema metadata and read-back row counts for all ten Parquet files;
- valid zero-row Stage 4 files;
- no final artifact after collision, interrupted processing, write, or
  read-back failure;
- manifest stage/summary derived only from complete finalized artifact sets;
- representative-point, coordinate range, polygon validity, overlap,
  exclusion, conflict, direction, gap, timestamp, lifecycle cleanup, and gate
  geometry tests;
- no Stage 5 event or count fields in Stage 4 schemas.

## Scene calibration review

For each fixed camera:

1. export a clean reference image with `scene-frame`;
2. initialize an empty video-derived draft with `scene-init`;
3. populate coordinates manually and run `scene-validate`;
4. render frame 0 and at least one later representative frame with layered
   `scene-preview`;
5. confirm video/reference dimensions and checksum;
6. inspect every approach, lane, zone, exclusion, direction arrow, and directed
   gate;
7. reprocess canonical tracks and inspect assignment/gate diagnostics;
8. revise geometry manually and repeat until labels align with the image and
   diagnostics are meaningful;
9. archive the reviewed configuration and previews with site/camera identity;
10. record who reviewed it, when, and which video checksum was used.

The repository `example_scene.yaml` is a placeholder and cannot pass this
site-specific review without manual adaptation.

## Synthetic integration review

The test suite generates a small original geometric MP4, injects canonical
detections and stable tracks, and exercises real frame streaming, Stage 4
processing, all Parquet writers, scene-aware video rendering, artifact
read-back, lifecycle recovery, manifest finalization, and failure paths. It
requires no download, model, or third-party footage.

## Real-video diagnostic

For a bounded smoke run:

```powershell
traffic-junction analyze `
  --video data/raw/junction.mp4 `
  --scene path/to/manually_calibrated_scene.yaml `
  --cv-config configs/cv/example_cv.yaml `
  --engineering-config configs/engineering/example_engineering.yaml `
  --output artifacts/smoke `
  --max-frames 300
```

Reopen all Parquet files and the annotated MP4. Sample tracks near boundaries,
overlaps, gaps, and gates. Compare artifact row counts with manifest values and
check that assignment/direction labels agree with the reviewed geometry.

Existing repository smoke evidence shows weak/non-representative detection for
non-car classes. Do not treat zero or sparse motorcycle, bus, truck, or
other-vehicle output as evidence of absence. Do not report scene assignment,
direction, or gate-state accuracy until labelled ground truth and acceptance
metrics are defined.

### Current repository diagnostic evidence

On 2026-07-26, a 60-frame run of `data/raw/junction.mp4` completed Stage 4 in
`artifacts/stage4_real_smoke/20260725T222513Z_8c146e03`:

- 102 detections, all classified as car;
- 52 active track observations across 4 unique tracks;
- 52 scene assignments and 52 trajectory rows;
- 0 gate-state rows and 0 direction-valid rows;
- all 52 assignments were `unassigned`;
- all six Parquet row counts matched the completed manifest, and the
  scene-aware annotated MP4 reopened successfully.

This is integration evidence, not analytical validation. The result confirms
that `example_scene.yaml` does not fit the real camera. The rendered first-frame
diagnostic is
`artifacts/scene_previews/junction_example_placeholder_frame_0.png`; real
approach/lane/zone/gate polygons must be defined manually.

### Stage 4.5 real workflow evidence

On 2026-07-26, Stage 4.5:

- exported frame 0 of `junction.mp4` at 640×360 to
  `artifacts/scene_previews/junction_frame_0.png`;
- initialized `configs/scenes/junction.yaml` as an empty `draft` with checksum
  `a7c31b01e1244febc9faf2e64cc86218f375cbea7fca6125ddd61e911c3c3bc0`;
- reported it schema-valid and video-compatible but not analysis-ready;
- rendered `four_leg_normalized_template.yaml` separately with an explicit
  `PLACEHOLDER` watermark;
- reused 449 canonical observations from parent run
  `20260725T212842Z_08e4d990` in derived calibration run
  `20260725T232644Z_ce3c6aca`;
- produced 449 assignment and trajectory rows, 5 geometric gate-state rows,
  1.11% approach/lane assignment rates, and 63.25% fully unassigned;
- retained warnings that the scene is theoretical `placeholder` geometry.

No crossing-event or traffic-count artifact was produced. The result is
workflow/integrity evidence only, not evidence that the theoretical geometry
matches the camera.

## Release interpretation

A passing Stage 4 release demonstrates deterministic software behavior and
artifact integrity. It does not validate detector/tracker accuracy, physical
lane truth, physical speed, gate crossings, traffic counts, movements, capacity,
or signal timing.
## Stage 5 validation

Validate pure intersection and interpolation edge cases; stable-side,
hysteresis, displacement, gap, proximity, direction, and duplicate rules;
zone flicker and unassigned gaps; movement completion/incompleteness,
prohibition, exclusion, and termination; pixel/normalized coordinates; empty
and non-empty schemas; online/replay equivalence; corruption and collision
failure paths; manifest-last publication; and bounded state.

A real-video Stage 5 acceptance run additionally requires a video-compatible,
analysis-ready scene with calibration explicitly marked `calibrated` or
`validated`. Draft status is a blocker, not a warning to waive.

## Stage 6 validation

Test values below, on, and above interval boundaries; multiple durations; empty
and partial windows; extrapolation policy; totals and configured dimensions;
composition denominators; movement statuses; headway streams; travel-time
bounds; PCU null/error policy and truck sensitivity; descriptive statistics;
peak ties; PHF coverage and zero demand; duplicate IDs; ordering; exact empty
and non-empty schemas; collisions; source corruption/checksum mismatch;
online/replay semantic equivalence; and manifest-last publication.

A real Stage 6 acceptance result additionally requires an eligible real Stage 5
run produced from a manually calibrated or validated scene. Synthetic tests
demonstrate software behavior only. If no eligible run exists, record the smoke
test as unavailable rather than using draft or theoretical geometry.

## Stage 7 validation

Unit validation covers each course-table width, the 5.50 m equation boundary,
interpolation/manual/rejection policies, correction factors, deterministic
interval selection, strict references and phase counts, zero Y, infeasible
minimum greens, and timing integrity. The independent worked fixture uses four
3.50 m groups and 400/350/300/250 pcu/h; expected equations are written
directly in the test and floating comparisons use documented tolerances.

Replay integration builds exact Stage 6 schemas, verifies parent immutability,
artifact completeness, warning rows, collision refusal, and absence of
upstream processor imports. The smoke uses accepted deterministic synthetic
Stage 6 demand and is never a real-junction recommendation.
## GUI v1 validation states

Saving is not validation. Camera-scene promotion requires the explicit
validation action and succeeds only after schema, reference, geometry, and
video-compatibility checks. Demand, engineering, manual review, and Stage 8A
mathematical validation remain separate statuses.

Stage 7 checks both timing identities and every displayed-green minimum.
Failure identifies the phase, deficit, and remedy. The existing independent
hand-calculation regression is not formal Stage 8A evidence. Until Stage 8A and
real-junction testing are complete, the GUI and reports say preliminary and not
certified.
# Workbench validation presentation

GUI v1.1 presents scene, demand, engineering, mathematical, and manual evidence
as separate text statuses. Missing prerequisites are shown as unavailable or
pending states rather than certification. Warnings are repeated in Inspector
and Output without exposing uncontrolled backend stack traces.
