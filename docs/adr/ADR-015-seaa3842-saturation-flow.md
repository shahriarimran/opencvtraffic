# ADR-015: Preserve the SEAA3842 saturation-flow method

Status: Accepted

## Decision

Use the supplied course table exactly for 3.00–5.25 m and `S=525W` at and above
5.50 m. Exact lookup is default; interpolation is explicit and bounded. Manual
values retain manual provenance. Turning and gradient factors are configured,
retained, and never invented.

## Consequence

Unsupported widths fail clearly rather than being silently extrapolated or
replaced by another standard.
