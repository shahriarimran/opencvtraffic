# Deterministic scenario visualization

Playback is a two-dimensional explanatory visualization built from configured
routes, deterministic arrivals, vehicle classes, and the canonical Stage 7
timing plan. It supports play, pause, reset, time scrub, display speed, phase
state, labels, routes, and stop-line overlays.

It is not a microscopic simulator. It does not validate car following, lane
changing, stochastic arrival, queue discharge, delay, emissions, or gap
acceptance. It never modifies or feeds values back into engineering results.
Identical inputs and schedule ID produce identical display behavior.
