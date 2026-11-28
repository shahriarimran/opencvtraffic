# ADR-025: Persistent engineering-workbench shell

Status: Accepted

## Decision

Mount menus, toolbars, explorer, viewport, inspector, output, and status regions
once. Route changes select viewport content within the shell. Session-only pane
layout is stored in browser session storage.

## Consequences

Engineering context remains visible across workflows. Existing deep links are
preserved. The desktop-first shell requires a 1024 px practical minimum.
