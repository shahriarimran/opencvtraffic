# GUI v1 to v1.1 migration

The migration retained the existing `/` and `/projects/:projectId/:section`
routes. Each project route now selects a viewport inside `WorkbenchShell`
instead of replacing the application frame.

1. Added session UI state and a shared command registry.
2. Added persistent shell regions and resizable split handles.
3. Embedded the existing React-Konva Geometry editor.
4. Mounted demand, lane-group, phase, results, timing, scenario, validation,
   report, video, and playback components as viewport views.
5. Added new Tracks, Events, Tables, and Results-display surfaces without
   inventing unavailable artifact data.
6. Removed the redundant legacy sidebar after every existing route had a
   workbench equivalent.

No backend route was removed or changed. The Python engine remains the sole
calculation source. Stage 8A is still `pending_stage_8a` in the actual
repository; the UI disables assessment promotion and reports that state rather
than presenting the prompt's conflicting “Complete” checkpoint.
