"""Canonical multi-object tracking boundaries and implementation."""

from traffic_junction.tracking.bytetrack_tracker import (
    ByteTrackAdapter,
    ByteTrackTracker,
)
from traffic_junction.tracking.geometry import bottom_center
from traffic_junction.tracking.interfaces import Tracker
from traffic_junction.tracking.lifecycle import (
    TrackLifecycle,
    TrackLifecycleManager,
)

__all__ = [
    "ByteTrackAdapter",
    "ByteTrackTracker",
    "TrackLifecycle",
    "TrackLifecycleManager",
    "Tracker",
    "bottom_center",
]
