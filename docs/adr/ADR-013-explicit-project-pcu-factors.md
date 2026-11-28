# ADR-013: Explicit project PCU factors and sensitivity output

- Status: Accepted
- Date: 2026-07-26

## Context

Passenger-car-unit factors vary by roadway context, vehicle fleet, and adopted
method. Treating one factor table as universal would make demand results
non-auditable. The project also needs to compare truck factors without
overwriting its primary demand series.

## Decision

PCU factors live in the standalone resolved aggregation configuration. Every
canonical vehicle class must be present with either a finite nonnegative factor
or `null`. A null factor is excluded or rejected according to explicit policy.
Output rows retain the class count, factor, contribution, roadway context, and
methodology ID. Truck sensitivity is a separate contribution field and never
mutates the primary PCU result.

## Consequences

PCU totals can be reproduced from artifact rows and their checksummed
configuration. Unknown-class treatment and missing factors are visible in
diagnostics. Changing a factor creates a new derived aggregation run rather
than silently revising an existing artifact.

