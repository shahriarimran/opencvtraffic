# ADR-024: Correct course green-time notation

Status: Accepted

Stage 7 stores `gN` effective green, `GN = gN + lN + RN` actual phase
allocation, and `KN = GN - aN - RN = gN + lN - aN` controller/displayed green.
It verifies `sum(gN) = C - L`, `sum(KN + aN + RN) = C`, and `KN >= Kmin,N`.
An infeasible minimum produces a phase-specific deficit and remedy without
silently changing the selected cycle. Legacy `actual_green_s` is accepted only
as a deserialization alias.
