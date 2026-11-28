# ADR-002: Make processing batch-first

- Status: Accepted
- Date: 2026-07-25

## Context

The primary input is a fixed-camera traffic video. It is finite, potentially
large, and should be analysed reproducibly with known scene, CV, and engineering
configuration. Results need a durable relationship to the exact source bytes,
configuration snapshot, software version, and pipeline stage.

Live-camera and request/response designs would introduce timing, buffering,
reconnection, retention, and partial-result semantics that are not required to
initialize or analyse a local MP4.

## Decision

Treat one CLI invocation as one bounded batch run:

1. accept one local MP4 and three YAML configuration paths;
2. validate all inputs before analytical work;
3. probe and checksum the source without loading it entirely into memory;
4. create a unique, non-overwriting artifact directory;
5. write resolved configuration and video metadata;
6. stream detection, tracking, lifecycle, scene processing, and optional
   annotation;
7. finalize versioned artifacts in dependency order; and
8. publish the run manifest last.

The current alpha endpoint is `scene_and_trajectory_processing`. Frame
processing and artifact writes are streaming or otherwise memory-bounded, even
though the overall job remains a batch.

## Consequences

Positive consequences:

- a run has explicit start inputs and a finite completion boundary;
- provenance is easy to capture and compare;
- failures can be reported with a non-zero process status;
- local runs can be automated by existing schedulers without a server;
- later analytical stages can checkpoint versioned artifacts.

Trade-offs:

- results are not available as a continuously updated live feed;
- latency is bounded by full-run processing rather than an interactive request;
- resumption and checkpoint policy will need a separate decision before long
  analytical jobs are implemented.

## Alternatives considered

### Live stream first

Rejected. It would require webcam or RTSP support, clock and reconnection policy,
and indefinite artifact semantics outside the project scope.

### Interactive notebook as the primary workflow

Rejected as the production contract because notebook state is difficult to
reproduce. Notebooks may later consume canonical artifacts for exploration.

### Web upload job

Rejected. Upload, authentication, server storage, and API lifecycle concerns are
not necessary to establish the analytical architecture.
