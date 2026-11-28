# Stage 7 — SEAA3842/SAB3843 pre-timed signal assessment

Stage 7 is a reproducible preliminary engineering assessment. It is not a
certified signal design and does not infer physical geometry, signal phases,
pedestrian demand, or correction factors from video.

## Twelve-step workflow

1. Select complete Stage 6 movement and PCU demand.
2. Load manually entered lane-group geometry.
3. Load the configured two-to-four-phase pre-timed plan.
4. Check turning allocation and record pedestrian availability.
5. Calculate base and corrected saturation flow.
6. Calculate lane-group `yi`, phase-critical maxima, `Y`, and lost time `L`.
7. Calculate practical flow ratios and reserve capacity.
8. Calculate Webster course optimum `Co`; retain configured `Cm` and `Cp`.
9. Select the distinct operating cycle `C` by configured policy.
10. Allocate effective green and calculate capacity and degree of saturation.
11. Reconcile effective, actual, displayed, amber, all-red, and effective red.
12. Generate and validate contiguous timing intervals whose end equals `C`.

Each canonical record identifies its design step, method/equation identifier,
and provenance as observed, manually entered, assumed, configured, calculated,
selected, recommended, or unavailable.

## Demand selection and lane groups

`peak_complete_interval` filters to the configured duration, excludes partial
intervals, totals movement-level PCU rates, chooses the largest total, and
breaks ties by earliest start. `explicitly_selected_interval` requires an exact
complete start time. Stage 7 never reads detections, tracks, gates, rejected
events, or incomplete/prohibited movements.

Movement-to-lane-group allocation is explicit. Fractions for a movement must
sum to one, preventing duplicated demand. Complete unconfigured movement is
retained as unresolved and follows the configured warning/error policy.
Scenario demand multipliers produce separate immutable assessments.

## Saturation flow

| Width (m) | Base saturation (pcu/h) |
|---:|---:|
| 3.00 | 1845 |
| 3.25 | 1860 |
| 3.50 | 1885 |
| 3.75 | 1915 |
| 4.00 | 1965 |
| 4.25 | 2075 |
| 4.50 | 2210 |
| 4.75 | 2375 |
| 5.00 | 2560 |
| 5.25 | 2760 |

For `W >= 5.5 m`, `S_base = 525 W`. Exact lookup is the default. Linear
interpolation from 3.00 through 5.25 m requires explicit configuration; there
is no extrapolation below 3.00 m or across the 5.25–5.50 m gap. A positive
manual value is supported and remains labelled manually entered.

Mixed lanes use
`S = S_base × right factor × left factor × gradient factor`. Exclusive
turning lanes use
`S = S_base × turning-radius factor × gradient factor`. Factors are mandatory
configured assumptions; a value of 1.0 is retained rather than omitted.

## Y, L, reserve capacity, and cycles

For lane group `i`, `yi = qi / Si`. The critical value for a phase is the
maximum `yi` among its simultaneously served competing lane groups; lexical
lane-group ID breaks a numerical tie. `Y` is the sum of phase-critical values.
The standard optimum calculation requires `0 < Y < 1`.

`I = amber + all-red` and the implemented course notation is:

`L = sum(I - amber) + sum(startup lost) = sum(all-red) + sum(startup lost)`.

Amber is therefore not double-counted. For configured practical maximum cycle
`Cmax`, `Ymax = 1 - L/Cmax`; `Yprac = practical factor × Ymax`; and for
positive Y, `RC = ((Yprac - Y)/Y) × 100`. Negative reserve is not clipped.

`Co = (1.5L + 5)/(1-Y)`. `Cm` and `Cp` have no course formula in the supplied
material, so Stage 7 only records configured values and never invents them.
Cycle policies support explicit C, configured practical C, minimum feasible C,
rounded Co, and rounded Co within configured bounds.

## Greens, capacity, and timing

Available effective green is `C-L`. Phase shares are proportional to
phase-critical `yi`, then constrained by minimum effective greens. Decimal
rounding is deterministic and the residual is assigned in phase order so the
rounded values sum exactly to `C-L`.

Lane-group capacity is `Si × g/C`; degree of saturation and volume/capacity are
`qi/capacity` and are not capped at one. The controlling lane group is the
maximum degree of saturation with lexical ID as tie-break.

The corrected course notation is:

```text
GN = gN + lN + RN
KN = GN - aN - RN = gN + lN - aN
```

`gN` is `effective_green_s`, `GN` is
`actual_phase_allocation_s`, and `KN` is `displayed_green_s`. The plan verifies
`sum(gN) = C - L`, `sum(KN + aN + RN) = C`, and
`KN >= minimum_displayed_green_s`. A minimum-green deficit is explicit
infeasibility; the engine reports phase, shortfall, and remedy without changing
`C`. JSON is canonical; CSV is machine-readable; PNG is deterministic.

## Pedestrians, scenarios, and limitations

Computer vision does not measure pedestrian demand. `not_assessed` and
`unavailable` issue a warning, never mean zero demand, do not calculate
clearance, and do not claim pedestrian compliance. Turning thresholds are not
invented; any substantial-turn threshold must be configured.

Separate configurations support bounded deterministic sensitivities such as a
demand-growth multiplier, alternative factors, cycle, phase plan, geometry, or
upstream PCU scenario. Outputs must not be mixed with the primary assessment.

Stage 7 provides no delay/queue model, microscopic simulation, adaptive
control, ML optimization, phase discovery, physical speed/density, alignment,
pavement design, construction drawings, or certified approval.

## Replay and artifacts

`engineering-reprocess` validates the Stage 6 manifest, exact schemas, row
counts, checksums, and grouping-key uniqueness. It loads only interval,
movement-demand, and PCU-demand artifacts. The parent stays unchanged. A new
derived directory is created exclusively; Parquet candidates are reopened and
validated; the engineering manifest is written last.

The artifacts are resolved configuration, design and lane-group demand,
saturation, flow and phase results, capacities, cycle and reserve JSON, timing
JSON/CSV/PNG, warnings, summary, source reference, and manifest.
