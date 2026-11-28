# Quick Start

## WHAT DO YOU WANT TO DO?

**A. Analyze a junction from manual traffic counts**

1. Open the app with `traffic-junction gui`.
2. Choose **Create Project** from the Start Center.
3. Open **Geometry** and define engineering geometry, approaches, lanes, zones, gates, and movements as required.
4. Open **Demand** and enter or import demand.
5. Open **Lane Groups** and save the lane-group configuration.
6. Open **Phases** and save the phase plan and timing constraints.
7. Open **Validation** and resolve blocking issues.
8. Run **Stage 7** from the Analysis view.
9. Review **Results**, **Signal Timing**, **Tables**, and **Reports**.

The result is a preliminary SEAA3842-style assessment, not a certified design. The exact controls are available only after a project and scenario exist.

**B. Analyze a recorded traffic video**

1. Add the local MP4 in the project **Sources** area.
2. Create or import a reference frame.
3. Configure the **Camera Scene**: approaches, lanes, zones, gates, and movement mappings.
4. Validate the scene and correct any readiness errors.
5. Run the CLI `analyze` pipeline with the video, scene YAML, CV YAML, aggregation YAML, and optional Stage 7 engineering YAML, or use the corresponding saved-run workflow in the GUI.
6. Review Stage 4 scene processing, Stage 5 events, Stage 6 demand, and optional Stage 7 assessment.
7. Generate reports from the saved results.

Video inference is batch-first. Opening Tracks or Events does not start inference; select a compatible saved run first.

**C. Open an existing project**: choose **Open Existing Project** from the Start Center, then select the project and scenario.

**D. Compare scenarios**: open **Scenarios**, duplicate or select at least two scenarios, and review the comparison view.

**E. Review an existing analysis**: select a saved run under **Runs & reports**, then open Playback, Results, Tables, Validation, or Reports.

