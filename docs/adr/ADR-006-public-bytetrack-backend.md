# ADR-006: Use the public Roboflow trackers ByteTrack backend

- Status: Accepted
- Date: 2026-07-25

## Context

Stage 3 requires ByteTrack without bypassing the canonical
`Detector → Tracker` boundary. Ultralytics exposes tracking primarily through a
YOLO-oriented tracking pipeline, while Supervision's built-in ByteTrack API is
deprecated. The project must avoid private tracker modules and keep backend
replacement local to one adapter.

## Decision

Use `trackers==2.5.0.post0` and its public
`trackers.ByteTrackTracker.update()`/`reset()` API. Use
`supervision>=0.29.1,<0.30` for the documented `Detections` exchange object
required by that backend.

Every conversion to NumPy/Supervision values and every read of backend tracker
IDs occurs inside `ByteTrackAdapter`. One backend instance is maintained per
canonical `VehicleClass`, preventing cross-class association. Orchestration and
artifacts receive only canonical models.

Pin `trackers` exactly because the package is currently classified as beta and
its API has evolved rapidly. Add a contract test that exercises the installed
public backend without network or model inference.

## Consequences

- The project uses a maintained detector-neutral public ByteTrack API.
- It avoids Ultralytics `model.track()` and private module imports.
- The adapter can be replaced without changing canonical records or Parquet
  schemas.
- Supervision and SciPy arrive as runtime dependencies of the selected public
  API.
- Newly spawned backend tracks are not emitted canonically until the backend
  confirms them on a subsequent association.
- Motion-only association remains vulnerable to ID switches during overlap,
  long occlusion, abrupt motion, or inaccurate detections.
