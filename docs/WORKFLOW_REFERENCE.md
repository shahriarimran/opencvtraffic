# Workflow Reference

## Manual workflow

`Project -> Engineering Geometry -> Demand -> Lane Groups -> Phases -> Validation -> Stage 7 -> Results -> Report`

| Transition | Required input | Result | Downstream effect |
|---|---|---|---|
| Project -> Geometry | Project and active scenario | Versioned scene/geometry document | Geometry edits make dependent assessment stale after save. |
| Geometry -> Demand | Approaches/movements used by demand | Demand dataset | Demand changes stale the assessment. |
| Demand -> Lane Groups | Saved demand and lane references | Engineering configuration | Lane-group changes stale the assessment. |
| Lane Groups -> Phases | Saved lane groups | Phase/timing configuration | Phase changes stale the assessment. |
| Phases -> Validation | Complete saved configuration | Validation result | Blocking errors prevent assessment. |
| Validation -> Stage 7 | Valid demand, lane groups, phases, assumptions | Immutable engineering run | A new run preserves provenance. |
| Stage 7 -> Results | Completed run | Preliminary metrics and timing plan | Results are read from saved artifacts. |
| Results -> Report | Selected run | CSV/XLSX/backend report exports | Export failure does not change the run. |

## Video workflow

`Video -> Reference Frame -> Camera Scene -> Detection -> Tracking -> Stage 4 -> Stage 5 -> Stage 6 -> Demand -> Stage 7 -> Results -> Validation -> Report`

| Transition | Required artifact | Result | Rerun behavior |
|---|---|---|---|
| Video -> Frame | Local MP4 | PNG reference frame and video metadata | New source/frame can require scene review. |
| Frame -> Scene | Scene YAML with image-relative geometry | Validated camera scene | Scene changes require Stage 4 or `scene-reprocess`. |
| Scene -> Detection/Tracking | Video, CV config, model | Detection and tracking Parquet | Rerunning perception creates a new immutable run. |
| Tracking -> Stage 4 | Canonical track observations and scene | Assignments, trajectories, gate states | `scene-reprocess` avoids detector rerun. |
| Stage 4 -> Stage 5 | Gate/zone geometry and track artifacts | Accepted movement events | `event-reprocess` avoids perception rerun. |
| Stage 5 -> Stage 6 | Accepted events and aggregation config | Counts, demand, headway, travel-time, PCU, statistics | `aggregate-reprocess` avoids upstream rerun. |
| Stage 6 -> Stage 7 | Stage 6 demand and Stage 7 YAML | Preliminary engineering assessment | `engineering-reprocess` avoids video rerun. |
| Stage 7 -> Results | Engineering run | Results, timing, diagnostics | Results are immutable and provenance-linked. |
| Results -> Report | Saved run | Exported report files | Export can be repeated without recalculation. |

## CLI replay commands

`scene-reprocess`, `event-reprocess`, `aggregate-reprocess`, and `engineering-reprocess` create derived runs. They do not modify the parent run.

## Status meanings

| Status | Meaning |
|---|---|
| `draft` | Created but not fully configured or validated. |
| `placeholder` | Example/template geometry; not analysis-ready. |
| `configured` | Required records exist but validation may remain. |
| `calibrated` | Scene geometry has been reviewed/configured for the source video; it is not physical certification. |
| `validated` | The applicable schema/readiness checks pass. |
| `preliminary` | Stage 7 result exists but is not certified. |
| `stale` | An upstream saved input changed after the result was produced. |
| `unavailable` | A view or result has no compatible saved artifact. |
| `failed` | The operation did not complete. |

Stage 8A mathematical validation remains pending in this repository. Stage 8B/C must not be described as complete without repository evidence.

