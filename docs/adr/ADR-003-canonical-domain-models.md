# ADR-003: Use canonical domain models

- Status: Accepted
- Date: 2026-07-25

## Context

Video, detection, tracking, engineering, and persistence libraries use different
object models. Allowing those objects to cross module boundaries would couple
the pipeline to particular vendors and make artifact schemas incidental rather
than designed.

Run configuration and artifacts also require predictable validation and
serialization. Plain unvalidated mappings would move schema errors deeper into
the pipeline.

## Decision

Define small, typed Pydantic models for configuration, manifests, metadata, and
externally serialized analytical records. Use enums where they constrain a
closed vocabulary.

Canonical models:

- contain Python scalars, datetimes, lists, mappings, enums, and nested canonical
  models;
- remain independent of OpenCV, Ultralytics, NumPy, database, and HTTP objects;
- validate structural and basic numeric invariants;
- carry no unnecessary analytical behavior; and
- form the input and output types of detector and tracker boundaries, plus
  reserved future event, aggregation, capacity, and validation boundaries.

Adapters are responsible for translation. `YoloResultAdapter` converts vendor
output into `Detection`; `ByteTrackAdapter` accepts those detections and returns
`TrackObservation`.

## Consequences

Positive consequences:

- artifacts have explicit, reviewable schemas;
- vendor libraries can be upgraded or replaced behind adapters;
- tests can use canonical records without importing heavy infrastructure;
- validation fails near the boundary where malformed data enters;
- downstream modules are insulated from incidental library representations.

Trade-offs:

- translation code is required at every external boundary;
- schema evolution needs versioning and migration policy once analytical
  artifacts become durable;
- Pydantic validation adds small runtime overhead.

## Alternatives considered

### Pass vendor objects end to end

Rejected because it couples every downstream module and serialized artifact to a
specific detector, tracker, or media library.

### Use dictionaries without models

Rejected because field names, types, units, and validation would be implicit and
errors would surface late.

### Use database entities as domain records

Rejected. There is no alpha database, and persistence concerns should not
define the analytical contracts.
