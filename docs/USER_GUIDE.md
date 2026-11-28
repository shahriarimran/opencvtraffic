# User Guide

## 1. Introduction

Traffic Junction Workbench is a local desktop-style React workbench backed by FastAPI and a Python calculation engine. It stores project definitions and immutable analysis runs locally.

## 2. What it does

It supports manual project configuration, local MP4 detection/tracking, image-relative scene processing, event extraction, demand aggregation, project-configured PCU factors, descriptive statistics, scenario management, preliminary Stage 7 engineering assessment, deterministic playback, validation, and report exports.

## 3. What it does not do

It does not provide certified design, physical speed without calibration, queue/delay estimation, adaptive control, microscopic simulation, live streams, model training, automatic road extraction, or regulatory approval. Stage 8A remains pending.

## 4. Terminology

**Project** is the persistent container. **Scenario** is a versioned demand/engineering alternative. **Scene** is camera-relative geometry. **Run** is an immutable processing result. **Stage 4** assigns tracks to scene geometry. **Stage 5** extracts events. **Stage 6** aggregates demand. **Stage 7** produces a preliminary engineering assessment.

## 5. Interface overview

The persistent shell contains the Menu Bar, Main Toolbar, Model Explorer, main Viewport, Inspector, Output panel, and Status Bar. The shell remains mounted while the active view changes.

The Model Explorer contains Sources, Geometry, Traffic Data, Signal Model, Gates & movements, Scenarios, Runs & reports, and Validation & Reports. The Viewport provides Geometry, Video, Tracks, Events, Demand, Phase Plan, Signal Timing, Playback, Results, Tables, Scenarios, Validation, and Reports.

**NEXT STEP:** Create or open a project from the Start Center.

## 6. Start Center and project creation

Choose **Create Project** or **Open Existing Project**. A project needs a project name and an active scenario before editors are useful. Save creates backend-owned project records; it does not run analysis.

## 7. Geometry and camera scene

Open **Geometry** from the Model Explorer or Viewport. Use the geometry editor to select and edit approaches, lanes, zones, gates, and movement definitions. Camera geometry is image-relative; engineering values are entered explicitly.

**REQUIRED:** Save with **Save geometry**, then run explicit validation. Saving does not promote a draft scene.

Use **scene-frame**, **scene-init**, and **scene-preview** when preparing a video scene outside the workbench. A placeholder or incomplete scene cannot support a full analysis.

## 8. Video import and reference frames

Add a local MP4 through the project Sources workflow. The backend records the source and stores it under the project sources area. Extract or select a reference frame, then configure the Camera Scene against that frame. Codec support depends on OpenCV.

## 9. Approaches, lanes, zones, gates, and movements

Approaches define image-space direction and membership. Lanes and zones use polygons. Gates are directed geometric references. Movement definitions connect approach/lane/gate/zone records for Stage 5. Use stable IDs and avoid overlapping polygons unless the configured priority rules are intentional.

## 10. Traffic demand

Open **Demand** to enter intervals and movement rows, or import CSV/Excel data through the available import controls. Vehicle classes and PCU factors are project/versioned demand data, not universal facts.

**VALID:** required identifiers, intervals, movements, and numeric values pass backend validation and reference existing records. **WARNING:** imported demand can be previewed before commit. Saving demand marks a previous assessment stale.

## 11. Lane groups and phases

Open **Lane Groups**, complete lane use, widths, factors, and movement allocations, then choose **Save engineering configuration**. Open **Phases**, assign lane groups to phases, enter timing constraints, and choose **Save phase plan**.

**REQUIRED:** every referenced lane group and movement must exist, and each phase must have valid assignments and timing values. The saved configuration is the input to Stage 7.

## 12. Engineering assumptions and validation

Engineering assumptions are explicit configuration and provenance. They are not inferred from video. Open **Validation** to review schema, references, readiness, and warnings. Resolve blocking errors before running Stage 7.

## 13. Running analysis

For video, use the CLI pipeline or a saved-run workflow. The CLI command is:

```powershell
traffic-junction analyze --video <local.mp4> --scene <scene.yaml> --cv-config <cv.yaml> --engineering-config <engineering.yaml> --aggregation-config configs/aggregation/default.yaml --output artifacts
```

Add `--stage7-engineering-config` for optional Stage 7. Without it, a valid run can stop at Stage 6. Use `--max-frames` for a smoke test and `--no-annotated-video` to skip video output.

## 14. Stages 4-7, results, timing, and tables

Stage 4 produces assignments, trajectories, and gate states. Stage 5 produces accepted movement events. Stage 6 produces interval counts, movement demand, headway, travel-time, PCU demand, statistics, peaks, and PHF diagnostics. Stage 7 consumes saved Stage 6 demand and produces a preliminary assessment and timing plan.

Open **Results**, **Signal Timing**, and **Tables** only after selecting a compatible saved run. Results are backend-sourced; the browser does not calculate engineering outputs.

## 15. Deterministic playback

Open **Playback** and select a saved compatible run. Playback visualizes saved evidence and does not trigger inference. Tracks and events are diagnostic and must not be treated as certified counts.

## 16. Scenarios

Open **Scenarios** to select or duplicate a scenario and compare alternatives. A scenario comparison requires at least two scenario IDs. Changing upstream data makes affected assessments stale.

## 17. Reports and exports

Open **Reports**, select the scenario/run, and request the available backend export formats. Close open spreadsheet files if an export is locked. PDF output is not promised by the current repository.

## 18. Project persistence

Project definitions are backend-owned and written to project directories. Scenes, sources, demand, engineering configuration, scenarios, runs, and reports are separate records. Analysis runs are immutable; replay commands create derived runs instead of modifying parents.

## 19. Keyboard shortcuts

Use the shortcuts listed in [keyboard_shortcuts.md](keyboard_shortcuts.md). The workbench supports menu navigation, selection synchronization, pan/zoom/fit, undo/redo, visibility, and delete where enabled. Direction-sensitive Window Selection is present only as a future/bounded interaction and should not be documented as implemented.

## 20. Common workflows

For manual demand, follow `Project -> Geometry -> Demand -> Lane Groups -> Phases -> Validation -> Stage 7 -> Results -> Report`.

For video, follow `Video -> Reference Frame -> Camera Scene -> Detection -> Tracking -> Stage 4 -> Stage 5 -> Stage 6 -> Demand -> Stage 7 -> Results -> Validation -> Report`.

## 21. Limitations

See [limitations.md](limitations.md). In particular, image pixels are not physical distance, unique track IDs are not traffic counts, short clips do not support hourly claims, and preliminary Stage 7 results are not certified engineering decisions.

## 22. Glossary

**PCU:** passenger-car-unit factor configured by the project. **PHF:** peak-hour-factor availability diagnostic. **Gate state:** instantaneous geometry, not a crossing event. **Accepted event:** an event that passes the configured Stage 5 evidence rules. **Immutable run:** published artifacts that are not edited in place. **Stale:** an assessment whose upstream inputs changed.

