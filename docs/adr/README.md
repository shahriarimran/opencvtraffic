# Architecture decision record index

| ADR | Status | Decision |
| --- | --- | --- |
| [ADR-001](ADR-001-modular-monolith.md) | Accepted | Modular monolith |
| [ADR-002](ADR-002-batch-first-processing.md) | Accepted, amended for Stage 4 | Batch-first processing |
| [ADR-003](ADR-003-canonical-domain-models.md) | Accepted | Canonical domain models |
| [ADR-004](ADR-004-cli-before-api.md) | Accepted | CLI before API |
| [ADR-005](ADR-005-parquet-detection-artifact.md) | Accepted | Versioned detection Parquet |
| [ADR-006](ADR-006-public-bytetrack-backend.md) | Accepted | Public ByteTrack backend |
| [ADR-007](ADR-007-alpha-artifact-finalization.md) | Accepted | Alpha artifact finalization |
| [ADR-008](ADR-008-stage-4-scene-processing.md) | Accepted | Separate scene/trajectory/gate evidence from events |
| [ADR-009](ADR-009-shapely-scene-boundary.md) | Accepted | Isolate Shapely inside scene processing |
| [ADR-010](ADR-010-stable-side-crossing-acceptance.md) | Accepted | Stable-side finite-segment crossing acceptance |
| [ADR-011](ADR-011-event-duplicate-identity.md) | Accepted | Directional event identity and duplicate suppression |
| [ADR-012](ADR-012-half-open-run-start-intervals.md) | Accepted | Half-open run-start aggregation intervals |
| [ADR-013](ADR-013-explicit-project-pcu-factors.md) | Accepted | Explicit project PCU factors and sensitivity output |
| [ADR-014](ADR-014-replaceable-engineering-method.md) | Accepted | Replaceable engineering-method boundary |
| [ADR-015](ADR-015-seaa3842-saturation-flow.md) | Accepted | Preserve the course saturation-flow method |
| [ADR-016](ADR-016-configured-cm-cp.md) | Accepted | Configure rather than invent Cm and Cp |
| [ADR-017](ADR-017-engineering-provenance.md) | Accepted | Separate observed, assumed, and selected provenance |
| [ADR-018](ADR-018-local-fastapi-react.md) | Accepted | Local FastAPI + React workbench |
| [ADR-019](ADR-019-backend-calculation-truth.md) | Accepted | Python backend is calculation truth |
| [ADR-020](ADR-020-filesystem-project-storage.md) | Accepted | Versioned filesystem project storage |
| [ADR-021](ADR-021-deterministic-playback.md) | Accepted | Visualization, not microscopic simulation |
| [ADR-022](ADR-022-separate-geometry-domains.md) | Accepted | Separate camera and engineering geometry |
| [ADR-023](ADR-023-versioned-excel-adapters.md) | Accepted | Versioned Excel import adapters |
| [ADR-024](ADR-024-green-time-notation.md) | Accepted | Correct course green-time notation |
| [ADR-025](ADR-025-persistent-workbench-shell.md) | Accepted | Persistent engineering-workbench shell |
| [ADR-026](ADR-026-command-registry.md) | Accepted | Command-based menus and toolbars |
| [ADR-027](ADR-027-selection-synchronization.md) | Accepted | Explorer and inspector selection synchronization |
| [ADR-028](ADR-028-backend-authoritative-results.md) | Accepted | Backend-authoritative result display |
| [ADR-029](ADR-029-geometry-domain-views.md) | Accepted | Separate camera and engineering geometry views |
| [ADR-030](ADR-030-playback-viewport.md) | Accepted | Deterministic playback in the viewport |

ADRs describe implemented architectural boundaries only. Event extraction,
demand aggregation, and preliminary junction engineering are implemented;
certified design, formal Stage 8 validation, and microscopic simulation remain
out of scope. Backend API + GUI v1.1 are implemented in `0.2.0a2`.
