"""OpenCV-backed probing for local MP4 files."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Protocol, runtime_checkable

import cv2

from traffic_junction.domain.exceptions import VideoIngestionError
from traffic_junction.domain.models import VideoMetadata
from traffic_junction.video_io.checksum import calculate_sha256

SUPPORTED_EXTENSION = ".mp4"


@runtime_checkable
class VideoProbe(Protocol):
    """Interface used by orchestration to inspect a video."""

    def probe(
        self,
        video_path: str | Path,
        checksum_sha256: str | None = None,
    ) -> VideoMetadata:
        """Inspect *video_path* and return serializable metadata."""


class OpenCVVideoProbe:
    """Probe MP4 metadata through OpenCV without decoding the full video."""

    def probe(
        self,
        video_path: str | Path,
        checksum_sha256: str | None = None,
    ) -> VideoMetadata:
        """Validate and inspect a local MP4 file.

        The capture handle is always released before this method returns or
        raises.
        """

        path = validate_video_path(video_path)
        capture = None
        try:
            capture = cv2.VideoCapture(str(path))
            if not capture.isOpened():
                raise VideoIngestionError(
                    f"OpenCV could not open the MP4 video: {path}"
                )

            width_raw = float(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
            height_raw = float(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = float(capture.get(cv2.CAP_PROP_FPS))
            frame_count_raw = float(capture.get(cv2.CAP_PROP_FRAME_COUNT))

            width_px = _positive_integer_metadata(
                width_raw,
                field_name="width",
                video_path=path,
            )
            height_px = _positive_integer_metadata(
                height_raw,
                field_name="height",
                video_path=path,
            )
            if not math.isfinite(fps) or fps <= 0:
                raise VideoIngestionError(
                    f"Video has zero or invalid FPS ({fps!r}): {path}"
                )
            frame_count = _positive_integer_metadata(
                frame_count_raw,
                field_name="frame count",
                video_path=path,
            )
        except VideoIngestionError:
            raise
        except Exception as exc:
            raise VideoIngestionError(
                f"Could not read video metadata from {path}: {exc}"
            ) from exc
        finally:
            if capture is not None:
                capture.release()

        checksum = checksum_sha256 or calculate_sha256(path)
        try:
            file_size_bytes = path.stat().st_size
        except OSError as exc:
            raise VideoIngestionError(
                f"Could not determine the video file size for {path}: {exc}"
            ) from exc

        return VideoMetadata(
            video_id=checksum[:16],
            source_path=str(path),
            checksum_sha256=checksum,
            width_px=width_px,
            height_px=height_px,
            fps=fps,
            frame_count=frame_count,
            duration_s=frame_count / fps,
            file_size_bytes=file_size_bytes,
        )


def probe_video(
    video_path: str | Path,
    checksum_sha256: str | None = None,
) -> VideoMetadata:
    """Probe one MP4 using the default OpenCV implementation."""

    return OpenCVVideoProbe().probe(video_path, checksum_sha256)


def validate_video_path(video_path: str | Path) -> Path:
    """Return a validated video path or raise a project-owned error."""

    path = Path(video_path)
    if not path.exists():
        raise VideoIngestionError(f"Video file does not exist: {path}")
    if not path.is_file():
        raise VideoIngestionError(f"Video path is not a file: {path}")
    if path.suffix.lower() != SUPPORTED_EXTENSION:
        extension = path.suffix or "<none>"
        raise VideoIngestionError(
            f"Unsupported video extension {extension!r}: {path}. "
            "Only MP4 files are supported."
        )
    return path


def _positive_integer_metadata(
    value: float,
    *,
    field_name: str,
    video_path: Path,
) -> int:
    """Validate an OpenCV numeric property and convert it to an integer."""

    if not math.isfinite(value) or value <= 0:
        raise VideoIngestionError(
            f"Video has zero or invalid {field_name} ({value!r}): {video_path}"
        )
    converted = int(value)
    if converted <= 0:
        raise VideoIngestionError(
            f"Video has zero or invalid {field_name} ({value!r}): {video_path}"
        )
    return converted


__all__ = [
    "OpenCVVideoProbe",
    "SUPPORTED_EXTENSION",
    "VideoProbe",
    "probe_video",
    "validate_video_path",
]
