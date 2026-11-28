# ADR-004: Deliver a CLI before an API

- Status: Accepted
- Date: 2026-07-25

## Context

The required user journey is local and batch-oriented: select one MP4 and three
configuration files, initialize a run, inspect its artifact directory, and
receive a meaningful process exit status.

An HTTP API would require decisions about authentication, upload size,
asynchronous jobs, cancellation, persistence, multi-user isolation, and
deployment. None is needed to validate the core run contract.

## Decision

Expose the first supported interface as:

```text
traffic-junction analyze
```

The CLI owns argument parsing and human-readable presentation. It delegates all
work to the orchestration service and translates expected project exceptions
into concise messages and non-zero exit codes.

Library modules do not print. They remain callable independently so an API or
other adapter can later invoke the same orchestrator without copying business
logic.

## Consequences

Positive consequences:

- installation and local automation require no running service;
- exit codes integrate with scripts and continuous integration;
- the core workflow can mature before a remote contract is stabilized;
- CLI and library tests can exercise the same orchestration path.

Trade-offs:

- there is no remote multi-user access;
- callers that need structured inter-process responses must inspect artifacts or
  use the Python API;
- backward compatibility of CLI arguments and output still requires care.

## Alternatives considered

### REST API first

Rejected for the alpha. It would broaden scope to a server, job management,
security, and storage without advancing video ingestion or analytical validity.

### GUI first

Rejected. A GUI would duplicate validation and presentation concerns before the
underlying workflow is stable.

### Library only

Rejected because a minimal CLI provides a testable end-to-end user workflow and
clear operational exit status with little additional surface area.
