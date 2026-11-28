# ADR-001: Use a modular monolith

- Status: Accepted
- Date: 2026-07-25

## Context

The project will contain video ingestion, detection, tracking, scene event
extraction, aggregation, engineering assessment, validation, reporting, and
artifact storage. These concerns need clear ownership, but the alpha has one
batch workflow, one local operator, and one artifact directory per run.

Splitting these concerns into deployed services would introduce network
contracts, service discovery, distributed failure modes, deployment tooling, and
operational state before there is evidence that independent scaling or release
cycles are needed.

## Decision

Build one installable Python package as a modular monolith. Maintain explicit
package boundaries for:

- domain;
- configuration and video I/O;
- detection, tracking, scene, and events;
- aggregation, engineering, validation, and reporting;
- storage and orchestration; and
- the CLI presentation layer.

Use canonical domain models at boundaries. Infrastructure-specific objects stay
inside their owning adapters. The orchestration module composes capabilities
without implementing them.

## Consequences

Positive consequences:

- local installation, testing, and debugging remain straightforward;
- functions and typed interfaces are sufficient for in-process composition;
- configuration, video, storage, and analytical code can evolve independently;
- transaction-like cleanup of a partially initialized local run is practical;
- no distributed infrastructure is required for the initial workflow.

Trade-offs:

- module boundaries rely on code review and tests rather than network isolation;
- compute-heavy stages share one process unless later execution adapters add
  controlled parallelism;
- an eventual requirement for independently scaled services may require
  extracting a proven boundary.

## Alternatives considered

### Microservices

Rejected for the alpha milestone. They add substantial operational cost and
do not improve the single-user batch initialization workflow.

### One undifferentiated package

Rejected because OpenCV, vendor model objects, engineering equations, and
filesystem behavior would become coupled and difficult to test or replace.

### Plugin framework from the outset

Deferred. Typed protocols at analytical boundaries provide the necessary
substitutability without committing to discovery, packaging, and lifecycle
semantics before concrete adapters exist.
