# Engineering workbench UI

GUI v1.1 uses one persistent desktop shell. The menu bar and toolbar call a
shared command registry; the model explorer, viewport, inspector, output panel,
and status bar remain mounted while routes change the active engineering view.

## Layout

- **Model Explorer:** project sources, geometry, traffic data, signal model,
  scenarios, runs, validation, and reports.
- **Viewport:** Geometry, Video, Tracks, Events, Demand, Phase Plan, Signal
  Timing, Playback, Results, Tables, Scenarios, Validation, and Reports.
- **Inspector:** properties, selection, summary, warnings, and provenance.
- **Output:** timestamped log, warnings, errors, jobs, validation, and selection.
- **Status:** project, scenario, stage, view, scene, assessment, selection, units,
  autosave, API state, and version.

Pane sizes and collapse state use `sessionStorage`. Backend project, scenario,
and result records remain authoritative. The browser does not calculate traffic
engineering results. Geometry changes are unsaved until an explicit save.

The primary target is 1024 px and wider. At 1366 px toolbar density and local
geometry layout are reduced; mobile operation is not a release goal.

## Selection

Clicking a Konva object updates the model explorer, inspector, and Output /
Selection tab. Selecting an object in the explorer opens Geometry and updates
the inspector. Inspector changes are queued to the embedded geometry editor and
become authoritative only after Save geometry.

Basic pointer, pan, zoom, fit, undo, redo, layer visibility, and delete commands
are available. Direction-sensitive crossing/window selection is intentionally
not claimed in v1.1; the Window tool is present as a bounded future interaction.
