# Changelog

## 0.2.0a2 — 2026-07-26

GUI v1.1 engineering-workbench redesign:

- replaced page-oriented navigation with a persistent desktop workbench shell,
  shared command registry, keyboard menus, compact toolbars, docked model
  explorer, viewport, inspector, output console, and status bar;
- added session-persistent resizable/collapsible panels, synchronized geometry
  selection and property editing, a reusable table viewer, result overlays,
  contextual views, definition/help dialogs, and responsive desktop layouts;
- embedded the existing geometry, video, demand, lane-group, phase, Stage 7,
  timing, playback, scenario, validation, and report workflows without changing
  backend calculation ownership or API contracts;
- retained preliminary/not-certified language and the truthful
  `pending_stage_8a` mathematical-validation status.

## 0.2.0a1 — 2026-07-26

Operational Backend API + GUI v1:

- corrected the Stage 7 course notation to store effective green `gN`, actual
  phase allocation `GN`, and controller/displayed green `KN` separately;
- enforced both timing reconciliations and explicit `KN >= Kmin,N`
  infeasibility without silently changing the selected cycle;
- added versioned FastAPI routes, structured errors, bounded persisted jobs,
  safe uploads, and atomic filesystem projects and scenarios;
- added CSV, versioned Excel, canonical Stage 6, manual, and corrected-demand
  workflows;
- added the React/TypeScript workstation, geometry editor, lane/phase editors,
  backend-sourced results, timing view, deterministic visualization, scenario
  comparison, validation/provenance, and reports;
- added OpenAPI-generated TypeScript contracts and Python, component, and
  Playwright coverage.

All engineering outputs remain preliminary and not certified. Formal Stage 8A
and real-video Stage 8B/C validation remain pending.

## 0.1.0a8 — 2026-07-26

Stage 7 preliminary SEAA3842/SAB3843 pre-timed junction assessment:

- added a replaceable engineering-method boundary and the twelve-step course
  implementation;
- added strict lane-group, phase, demand-period, cycle, reserve-capacity, and
  scenario configuration;
- added deterministic Stage 6 demand selection, saturation flow, Y/L, reserve
  capacity, Co and configured Cm/Cp, green, capacity, saturation, and timing;
- added immutable `engineering-reprocess`, exact-schema artifacts, checksums,
  timing CSV/PNG, and manifest-last publication;
- added optional full-analysis Stage 7 with a clean Stage 6 fallback;
- added hand-calculation, boundary, replay-integrity, and CLI tests.

All outputs remain preliminary and are not certified signal designs.

## 0.1.0a7 — 2026-07-26

Stage 6 deterministic traffic-demand aggregation:

- add strict standalone aggregation configuration with half-open run-start
  intervals, partial-coverage policy, grouping dimensions, and explicit PCU
  factors;
- derive counts, composition, movement demand, headways, travel times,
  descriptive statistics, peak intervals, PHF availability, and diagnostics
  only from accepted canonical Stage 5 events;
- atomically publish seven exact-schema Parquet artifacts, a compact CSV,
  resolved configuration, checksums, and manifest summaries;
- add immutable `aggregate-reprocess` for full and derived Stage 5 runs, with
  checksum verification and no perception, scene, or event recomputation;
- integrate the same aggregation processor into online `analyze`, advance the
  package to Stage 6, and keep signal/capacity assessment explicitly outside
  the release.

## 0.1.0a6 — 2026-07-26

Stage 5 deterministic traffic-event extraction:

- add strict, backward-compatible event policy and declarative movement models;
- infer stable-side finite-gate crossings with interpolation, rejection
  diagnostics, direction policy, and duplicate suppression;
- infer stable zone transitions and configured or explicitly incomplete
  movements, including termination and exclusion handling;
- atomically publish four versioned Stage 5 Parquet artifacts and manifest
  summaries, including exact-schema empty artifacts;
- extend annotated video with bounded crossing/zone/movement markers and no
  counts;
- add immutable `event-reprocess` with source checksums and manifest-last
  publication while reusing Stage 3 and Stage 4 artifacts;
- document the event contract and preserve aggregation, PCU conversion,
  statistics, signal analysis, and capacity work for Stage 6.

## 0.1.0a5 — 2026-07-26

Stage 4.5 real-scene calibration workflow:

- add explicit `placeholder`, `draft`, `calibrated`, and `validated`
  calibration metadata without breaking legacy scene files;
- distinguish schema validity, video compatibility, and analysis readiness;
- add `scene-init`, `scene-frame`, `scene-validate`, layered `scene-preview`,
  and immutable `scene-reprocess` commands;
- export clean reference frames and metadata-derived empty scene drafts without
  inventing road geometry;
- reuse canonical Stage 3 tracks to regenerate Stage 4 artifacts and descriptive
  assignment/direction/gate diagnostics without detector or tracker execution;
- add a clearly marked theoretical four-leg normalized template, a truthful
  `junction.mp4` draft, real smoke evidence, and calibration documentation;
- keep crossing events, traffic counts, movement classification, and all Stage 5
  concerns out of the release.

## 0.1.0a4 — 2026-07-26

Stage 4 scene and trajectory processing:

- validate pixel and normalized approach, lane, zone, exclusion, gate,
  reference-frame, priority, direction-vector, and bounded-history settings;
- compile configuration geometry to Shapely only inside the scene module;
- assign canonical bottom-centre points deterministically with boundary,
  exclusion, overlap, ambiguity, and approach/lane conflict policies;
- estimate bounded least-squares pixel velocity, displacement, motion state,
  heading, and approach-relative direction without claiming physical speed;
- emit geometric gate side, signed distance, projection, extent, and proximity
  state without crossing-event or counting semantics;
- atomically publish and read back `scene_assignments.parquet`,
  `trajectory_points.parquet`, and `gate_states.parquet`;
- add `scene-preview`, scene-aware annotated video, Stage 4 manifest summaries,
  dependency-order failure handling, and Python 3.14-compatible Shapely 2.1.2;
- add manual-calibration templates, methodology/validation guidance, ADRs, and
  deterministic Stage 4 regression coverage.

## 0.1.0a3 — 2026-07-25

Alpha integration audit and release hardening:

- atomically publish JSON, YAML, and the manifest from temporary candidates;
- reopen and verify Parquet schema metadata and row counts before publication;
- reopen and decode annotated-video candidates before publication;
- keep track labels within frame bounds and separate them from frame-index text;
- finalize artifacts in dependency order and make failed manifests artifact-backed;
- handle keyboard interruption without an uncontrolled CLI traceback;
- validate supported detector/tracker types and canonical class names earlier;
- add a generated geometric MP4 regression fixture with no downloads or weights;
- document path portability, bounded memory, error behavior, and exact alpha scope.

## 0.1.0a2 — 2026-07-25

Added Stage 3 canonical ByteTrack tracking, lifecycle transitions, tracking
Parquet artifacts, and track-ID video annotation.

## 0.1.0a1 — 2026-07-25

Added Stage 0–2 initialization, local MP4 ingestion, canonical YOLO detection,
detection Parquet output, and the batch CLI.
