"""Project-owned exception hierarchy."""


class TrafficJunctionError(Exception):
    """Base class for expected project errors."""


class ConfigurationError(TrafficJunctionError):
    """Raised when a configuration file cannot be loaded or validated."""


class VideoIngestionError(TrafficJunctionError):
    """Raised when a video cannot be validated, hashed, or probed."""


class ArtifactStorageError(TrafficJunctionError):
    """Raised when run artifacts cannot be created or written safely."""


class DetectionError(TrafficJunctionError):
    """Raised when a detector cannot load or infer canonical detections."""


class TrackingError(TrafficJunctionError):
    """Raised when canonical multi-object tracking cannot proceed safely."""


class SceneConfigurationError(ConfigurationError):
    """Raised when scene geometry cannot be interpreted for a video frame."""


class SceneProcessingError(TrafficJunctionError):
    """Raised when canonical Stage 4 scene processing cannot proceed safely."""


class EventProcessingError(TrafficJunctionError):
    """Raised when canonical Stage 5 event processing cannot proceed safely."""


class EventReprocessingError(EventProcessingError):
    """Raised when immutable Stage 5 source validation or replay fails."""


class EngineeringAssessmentError(TrafficJunctionError):
    """Raised when preliminary Stage 7 assessment cannot proceed safely."""


class ReportingError(TrafficJunctionError):
    """Raised when an optional rendered artifact cannot be produced safely."""
