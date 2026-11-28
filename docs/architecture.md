# Architecture

## Backend API + GUI v1 boundary

FastAPI routes delegate to `WorkbenchService`, confined project storage,
existing orchestrators, and the replaceable engineering method. React consumes
the generated OpenAPI contract. Atomic mutable project configuration surrounds
immutable run and assessment directories. Camera and engineering geometry are
separate coordinate domains. See ADR-018 through ADR-024.

Traffic Junction Analysis is a batch-first, configuration-driven modular
monolith. One local process streams an analysis and writes one immutable run
directory. Project-owned Pydantic models are the contracts between modules.

The rationale is recorded in the [ADR index](adr/README.md), including the
alpha artifact-transaction decision in
[ADR-007](adr/ADR-007-alpha-artifact-finalization.md), the Stage 4 evidence
boundary in [ADR-008](adr/ADR-008-stage-4-scene-processing.md), and the Shapely
isolation decision in [ADR-009](adr/ADR-009-shapely-scene-boundary.md).

## Ownership boundaries

| Module | Owned integration |
| --- | --- |
| `video_io` | OpenCV video probing and frame reading |
| `detection` | Ultralytics model loading, inference, and result translation |
| `tracking` | ByteTrack/Supervision translation and project lifecycle state |
| `scene` | Shapely conversion, assignment, trajectory estimation, and gate geometry |
| `storage` | Parquet, JSON, and YAML serialization and publication |
| `reporting` | OpenCV scene preview/video rendering and read-back validation |
| `orchestration` | Canonical coordination only |
| `domain` | Dependency-neutral validated records |

The domain has no OpenCV, Torch, Ultralytics, tracker-backend, HTTP, or database
objects. Orchestration does not parse vendor output.

## Stage 0–4 flow

```mermaid
flowchart LR
    A["CLI analyze"] --> B["Validate YAML and probe MP4"]
    B --> C["FrameStream"]
    C --> D["YoloDetector"]
    D --> E["YoloResultAdapter"]
    E --> F["Canonical Detection"]
    F --> G["ByteTrackAdapter"]
    G --> H["Canonical active TrackObservation"]
    H --> I["TrackLifecycleManager"]
    H --> S["SceneProcessor"]
    S --> SA["SceneAssignment"]
    S --> TP["TrajectoryPoint"]
    S --> GS["GateState"]
    F --> J["detections.parquet"]
    H --> K["track_observations.parquet"]
    I --> L["track_lifecycle.parquet"]
    SA --> SP["scene_assignments.parquet"]
    TP --> TPP["trajectory_points.parquet"]
    GS --> GSP["gate_states.parquet"]
    H --> M["scene-aware annotated MP4"]
    J --> N["manifest.json last"]
    K --> N
    L --> N
    SP --> N
    TPP --> N
    GSP --> N
    M --> N
```

Only `YoloResultAdapter` understands Ultralytics results. Only
`ByteTrackAdapter` understands Supervision detections or the selected tracker
backend. Orchestration, storage, reporting, events, and engineering receive
canonical models.

Only the `scene` implementation converts validated coordinate records to
Shapely objects. Those objects do not enter the domain, orchestration, storage,
or reporting contracts. Reporting receives compiled pixel coordinate
sequences and owns OpenCV drawing.

## Scene and trajectory semantics

The Stage 4 representative point is the Stage 3 bottom centre; it is checked
again at the scene boundary. Polygon membership includes boundaries and a
configured pixel tolerance. Candidate selection uses descending priority,
smaller pixel area, and lexical ID. Exclusion zones take precedence, and
overlaps or approach/lane conflicts remain explicitly ambiguous even though the
selected identifiers are deterministic.

Each track has a bounded deque. Direction uses least-squares slopes over the
configured recent window, net displacement for stationary classification, and
cosine alignment with an approach's toward-junction vector. Non-increasing
timestamps and gaps beyond the configured frame limit reset history. Lost
tracks retain history; terminated tracks release it.

Gate state is point-to-directed-segment geometry: signed line distance,
projection fraction, side, finite extent, and proximity. Lane-scoped gates are
preferred, then approach-scoped gates, then unscoped gates. No state transition
is interpreted as a crossing in Stage 4.

## Tracker boundary

The existing narrow protocol remains:

```python
tracker.update(
    detections: Sequence[Detection],
    frame_context: FrameContext,
) -> list[TrackObservation]
```

It also exposes `reset()` so state cannot cross run boundaries. The public
`trackers.ByteTrackTracker` backend is instantiated once per canonical vehicle
class. This provides class-aware association without adding class identity to a
vendor-specific array contract. Canonical IDs are serialization-safe strings
such as `car:0`, preserving the stable backend ID with a class namespace.

Configured threshold translation is isolated in the adapter:

- below `track_low_threshold`: excluded from tracking;
- `track_high_threshold`: backend activation and high/low split;
- `match_threshold`: existing cost convention translated to minimum IoU
  `1 - match_threshold`;
- `track_buffer_frames`: exact processed-frame buffer, with backend FPS fixed at
  30 to disable its time-scaling behavior.

## Lifecycle semantics

`TrackObservation` is an active, detection-associated trajectory row. It always
has a current source detection, box, confidence, class, and bottom-centre
representative point.

The project-owned lifecycle manager keeps first/last seen frames, observed and
missing frame counts, current state, and termination frame. It emits transition
events separately:

- `active`: associated with a current detection;
- `lost`: missed at least once but missing frames have not exceeded the buffer;
- `terminated`: missing frames exceeded the buffer, or end of video closed the
  track.

Repeated lost rows are not written. This avoids presenting a last-known or
predicted box as observed trajectory evidence. Recovery and termination reasons
are explicit.

## Artifact and failure boundary

JSON, YAML, six Parquet artifacts, and optional video writers use unique
same-directory temporary paths and never overwrite final files.
Parquet candidates are reopened to verify exact schema metadata and physical
row count before publication. The rendered-video candidate must reopen and
decode its first frame.

Writer contexts are entered so reverse context exit publishes in dependency
order:

```text
frame stream release
→ detections.parquet
→ track_observations.parquet
→ track_lifecycle.parquet
→ scene_assignments.parquet
→ trajectory_points.parquet
→ gate_states.parquet
→ annotated_video.mp4
→ manifest.json
```

A foundational close failure propagates to the remaining contexts, which abort
their candidates. A completed manifest is atomically published only after all
enabled artifacts finalize and reports `scene_and_trajectory_processing`.

If processing fails after Stage 0–1 metadata exists, that metadata is retained
with a failed manifest and diagnostic warning. The manifest stage is derived
from finalized files: tracking requires its three Parquet artifacts; Stage 4
requires tracking plus all three scene artifacts. Failed summaries are omitted
unless their complete artifact set exists. A
`KeyboardInterrupt` follows the same cleanup and failed-manifest path before
the CLI returns status 130.

## Streaming and memory

Frames, detections, observations, lifecycle transitions, scene rows, and
encoded frames are handled one frame at a time. Parquet writes are bounded by
the current frame. Scene trajectory deques and renderer tails are independently
bounded by configuration. The detector model, compiled scene, and class-aware
tracker backends are initialized once per run.

Lifecycle state is intentionally O(unique tracks): the manager retains track
IDs to report an exact unique count and reject reuse of terminated IDs.
No frame, image, detection, observation, gate-state, or full trajectory history
grows with video duration. Termination releases scene history. The track
artifact writer does not retain a second unique-ID set.

## Remaining roadmap

Stage 7 preliminary engineering plus Backend API + GUI v1 are the current
boundary. Uncalibrated physical speed, queues, delay, level of service,
certified signal timing, and live-stream logic remain unimplemented.
## Stage 5 event boundary

Stage 5 consumes only canonical Stage 3/4 models and is dependency-neutral.
`EventProcessor` owns bounded per-track/per-gate state, stable-zone state, and
run-local duplicate registries. The online and replay orchestrators share this
processor. Stage 5 writers finalize after their Stage 4 dependencies and before
the annotated video; the manifest remains the final completion marker.

## Stage 6 aggregation boundary

`AggregationProcessor` consumes only accepted canonical crossing and movement
events and is shared by online analysis and immutable replay. Run-start-aligned
half-open intervals prevent boundary double-counting. Seven independent
Parquet writers publish exact versioned schemas, followed by a compact CSV and
manifest-last provenance.

Replay verifies Stage 5 schemas, row counts, unique event IDs, and recorded
checksums and never invokes perception, scene, or event processors. Frame
memory remains bounded. Accepted event rows and aggregation key state grow with
events, not frames; offline Parquet input is decoded in bounded record batches.

## Stage 7 engineering boundary

Stage 7 optionally consumes stable Stage 6 movement, PCU, and interval demand.
`JunctionEngineeringMethod` separates orchestration from the project-owned
`SEAA3842PreTimedSignalMethod`; the method imports no detector, tracker, video,
OpenCV, or Shapely scene objects.

Online analysis publishes Stage 7 before the full-run manifest. Invalid or
incomplete engineering inputs leave a truthful Stage 6 result. Offline replay
validates schemas, counts, checksums, and grouping keys, creates an immutable
derived directory, and writes `engineering_manifest.json` last. See
[the course method](seaa3842_signal_design.md).
# GUI v1.1 boundary

`WorkbenchShell` is a presentation composition root above route-selected
views. It does not replace the FastAPI service or Python domain modules. The
command registry coordinates UI actions, Zustand owns transient layout and
selection state, and React Query refetches authoritative backend records.
Result components only render and format engine-returned values.
