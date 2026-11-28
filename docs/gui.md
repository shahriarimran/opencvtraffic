# GUI v1

`traffic-junction gui` serves the production React build and API on localhost,
then opens the browser. Build once with `cd apps/web; npm run build`. Use
`--no-browser`, `--host`, or `--port` when required; non-loopback binding is
never the default.

The workstation provides Dashboard, Geometry, Demand, Lane Groups, Phases,
Analysis, Playback, Scenarios, Validation, and Reports. The backend owns saved
state and all calculations. The browser holds only form edits, selection, canvas
state, and preferences.

Camera geometry is image-relative. Engineering geometry contains explicitly
entered physical values; pixels are never converted to metres implicitly.
Scene validation is an explicit action and promotion never happens on save.

The Stage 7 result is preliminary and not certified. Stage 8A formal
mathematical validation and real-junction validation are pending.

Practical v1 limits: desktop/tablet layouts, modest demand tables and playback,
one local process, in-process jobs, no collaborative editing, no database,
automatic road extraction, live video, ML inference during editing, adaptive
control, or microscopic simulation.
# GUI v1.1 workbench

The visible application is now a persistent engineering workbench rather than
a page dashboard. Existing routes select central views while menus, toolbars,
Model Explorer, Inspector, Output, and Status remain available. See
`workbench_ui.md`, `keyboard_shortcuts.md`, and `table_viewer.md`.

Stage 8A mathematical validation remains pending in this repository; assessment
promotion is disabled and the preliminary/not-certified language is retained.
