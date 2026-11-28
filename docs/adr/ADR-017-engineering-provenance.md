# ADR-017: Separate engineering provenance categories

Status: Accepted

## Decision

Stage 7 distinguishes observed, manually entered, assumed, configured,
calculated, selected, recommended, and unavailable values. Canonical rows
record or trace to their category, method, design step, configuration checksum,
and Stage 6 source.

## Consequence

Manual geometry and factors cannot be mistaken for video observations, and a
selected operating cycle remains distinct from calculated optimum cycle.
