# ADR-016: Configure rather than invent Cm and Cp

Status: Accepted

## Decision

Calculate `Co` only from the documented course formula. Treat minimum cycle
`Cm` and practical cycle `Cp` as nullable configured inputs with configured
provenance.

## Consequence

Cycle selection can use Cm/Cp when supplied, but an unavailable value remains
unavailable and is never presented as a calculated result.
