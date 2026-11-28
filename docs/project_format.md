# Project workspace format

Projects live below the configured projects root (default `projects/`):

```text
<project-id>/
  project.yaml
  sources/{videos,frames,spreadsheets,csv}/
  scenes/scene.yaml
  scenarios/<scenario-id>/{scenario.yaml,demand.yaml,engineering.yaml}
  runs/<immutable-run-id>/
  exports/<export-id>/
```

Metadata and scenario records carry schema versions. Identifiers use a
restricted safe alphabet; resolved paths must remain below the project root.
Writes use same-directory temporary candidates and atomic replacement.
Collisions are refused. Deletion moves a project to the root `.trash`
directory for recoverability. Scenario changes mark prior assessments out of
date; reruns create immutable assessment directories rather than overwriting.

Future schema migrations enter through the project storage boundary. Unknown
newer versions must not be silently rewritten by an older application.
# Workbench UI state

Pane dimensions, collapse state, active view, and layer visibility are
session-only browser preferences and are not written to the project directory.
Saved project, scenario, geometry, engineering, demand, run, and report records
retain their existing atomic filesystem formats.
