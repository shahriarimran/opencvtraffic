# Stage 4 methodology

This document defines the implemented computational policy. It is not an
engineering standard, calibration certificate, or traffic-count methodology.

## Coordinate interpretation

Stage 3 supplies a pixel-space bottom-centre representative point:

```text
x = (bbox.x1 + bbox.x2) / 2
y = bbox.y2
```

Stage 4 verifies that invariant. Pixel scene coordinates are used directly.
Normalized coordinates are scaled as `x * video_width` and
`y * video_height`. `world` processing is rejected because no camera
calibration exists.

Only the `scene` module creates Shapely geometry. Polygon membership uses
boundary-inclusive `covers`; a point whose polygon distance is no more than
`boundary_tolerance_px` also matches.

## Assignment policy

For each active observation:

1. find all matching approach, lane, and zone polygons;
2. order each candidate set by descending priority, smaller pixel area, then
   lexical ID;
3. if any exclusion zone matches, emit `excluded` and no approach/lane;
4. otherwise choose the first direct approach and lane;
5. infer an approach from the lane only when direct approach geometry did not
   match;
6. report ambiguity for multiple approach/lane matches or a direct/lane
   approach conflict;
7. emit `assigned` when both approach and lane are available, `partial` when
   only some context is available, and `unassigned` when none is available.

The selected IDs remain deterministic even when status is ambiguous. Zone IDs
retain all matches in the same deterministic order.

## Bounded trajectory estimation

Each track owns a deque bounded by `history_length`. The estimator uses at most
`direction_window` recent samples. Gaps greater than `max_gap_frames` and
non-increasing timestamps reset that deque. Lost lifecycle events retain it;
terminated events release it.

For timestamps `tᵢ` and coordinates `xᵢ`, `yᵢ`, velocity components are
independent least-squares slopes:

```text
vx = Σ((tᵢ - mean(t)) (xᵢ - mean(x))) / Σ((tᵢ - mean(t))²)
vy = Σ((tᵢ - mean(t)) (yᵢ - mean(y))) / Σ((tᵢ - mean(t))²)
```

Fewer than two samples, non-positive elapsed time, or zero time variance
produces `unknown`. Net first-to-last displacement below
`minimum_displacement_px` produces `stationary`; otherwise it produces
`moving`.

Heading is `atan2(vy, vx)` in image axes, normalized to `[0,360)`: zero points
right and 90 points down.

For a moving trajectory and configured toward-junction approach vector, cosine
alignment determines direction:

- cosine at least the configured positive threshold: `toward_junction`;
- cosine at most the negative threshold: `away_from_junction`;
- otherwise: `crosswise`.

Missing approach geometry/vector yields an explicit invalid `unknown`
direction. These are pixel diagnostics, not physical speed.

## Gate geometry

For directed gate `p1=(x1,y1)` to `p2=(x2,y2)` and point `p=(x,y)`:

```text
dx = x2 - x1
dy = y2 - y1
signed_distance = (dx*(y-y1) - dy*(x-x1)) / hypot(dx,dy)
projection_fraction = ((x-x1)*dx + (y-y1)*dy) / (dx²+dy²)
```

Projection from 0 through 1 lies within the segment extent. Proximity requires
both finite extent and absolute signed distance no greater than the configured
pixel buffer. Side is negative, on-line, or positive after boundary tolerance.

Relevant gates are selected in order: assigned-lane gates, otherwise assigned-
approach gates, otherwise unscoped gates. Each output is instantaneous
geometry. Stage 4 performs no temporal crossing detection or traffic counting.

## Stage 4.5 calibration method

Calibration separates three questions:

1. Does YAML parse into the project-owned scene schema?
2. Is the scene compatible with the selected video's dimensions, checksum,
   coordinate support, and source frame?
3. Is enough geometry present for analysis?

An empty draft can answer yes to the first two and no to the third. The
calibration loop uses a clean reference frame for visual alignment, a layered
preview for geometry inspection, then the immutable reuse of canonical Stage 3
observations for assignment, trajectory-direction, and gate-state diagnostics.

The reprocessor streams track observations in frame order and reuses the same
`SceneProcessor` and Stage 4 writers as full analysis. It neither imports nor
invokes detector/tracker adapters. The derived manifest stores the parent run
ID, exact scene checksum/status, source artifact checksums, and
`perception_artifacts_reused: true`; the parent run is never modified.

Diagnostic rates and warnings guide iteration but do not promote calibration
status or establish a universal pass/fail threshold. A geometric gate state
still is not a temporal crossing event. Conflict points remain out of the scene
schema because they are potential interactions between later inferred movement
paths, not desired collision locations.
## Event inference methodology

Stage 5 is a deterministic evidence transformation, not a counting or traffic
engineering method. Crossing evidence is constrained to the finite gate
segment and interpolated from signed distances. Zone evidence is debounced.
Movement semantics come only from declared origin/destination mappings.
Rejected or incomplete evidence remains inspectable in diagnostics.

## Demand aggregation methodology

Stage 6 applies half-open run-start intervals to accepted event timestamps.
Counts remain traceable to gate, approach, lane, crossing direction, class, or
declared movement dimensions. Composition uses the matching non-class count as
its denominator. Complete-interval hourly flow is arithmetic normalization;
partial intervals are not extrapolated unless explicitly configured.

Headway uses successive accepted crossing timestamps within a configured
stream. Travel time comes from complete canonical movement events. Statistics
operate on validity-marked samples. PCU uses the resolved project factor table
and reports null-factor exclusion and truck sensitivity separately. Peak ties
select the earliest interval. PHF requires one complete hour and its four
complete quarters. See `traffic_aggregation.md` for full rules.

## Stage 7 preliminary signal method

Stage 7 selects complete movement-level PCU demand, applies explicit lane-group
fractions, the course width table/equation, and configured factors, then
calculates `yi`, phase maxima, `Y`, and
`L=sum(all-red)+sum(startup lost)`. Reserve uses `Ymax=1-L/Cmax`,
`Yprac=factor×Ymax`, and `RC=(Yprac-Y)/Y×100`. Optimum cycle is
`Co=(1.5L+5)/(1-Y)` for `0<Y<1`; `Cm` and `Cp` remain configured. Effective
greens sum exactly to `C-L`; capacity is `Si×g/C`. See
[seaa3842_signal_design.md](seaa3842_signal_design.md).
## API and GUI methodology boundary

Backend API + GUI v1 is a project-management and presentation layer over the
accepted Stage 0–7 methodology. Engineering calculations remain exclusively in
the Python method. TypeScript performs no PCU, saturation-flow, cycle, green,
capacity, or degree-of-saturation calculation. Deterministic playback renders
configured schedules and canonical timing and is not behavioral evidence.
