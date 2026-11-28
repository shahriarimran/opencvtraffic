"""One-frame-at-a-time OpenCV reading for Stage 2 detection."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Protocol

import cv2

from traffic_junction.domain.exceptions import VideoIngestionError
from traffic_junction.domain.models import FrameContext
from traffic_junction.video_io.probe import validate_video_path


class CaptureLike(Protocol):
    """Minimal OpenCV capture surface used by the stream."""

    def isOpened(self) -> bool:  # noqa: N802
        """Return whether the capture opened."""

    def get(self, property_id: int) -> float:
        """Return one numeric video property."""

    def read(self) -> tuple[bool, object]:
        """Read the next frame."""

    def release(self) -> None:
        """Release native capture resources."""


CaptureFactory = Callable[[str], CaptureLike]


class FrameStream:
    """Context-managed iterator that yields image frames with canonical context."""

    def __init__(
        self,
        video_path: str | Path,
        run_id: str,
        *,
        max_frames: int | None = None,
        capture_factory: CaptureFactory = cv2.VideoCapture,
    ) -> None:
        """Configure a stream without opening the video yet."""

        if not run_id.strip():
            raise VideoIngestionError("Frame stream run_id must be non-empty.")
        if max_frames is not None and (
            isinstance(max_frames, bool) or not isinstance(max_frames, int) or max_frames <= 0
        ):
            raise VideoIngestionError("max_frames must be a positive integer.")
        self.video_path = Path(video_path)
        self.run_id = run_id
        self.max_frames = max_frames
        self._capture_factory = capture_factory
        self._capture: CaptureLike | None = None
        self._width_px: int | None = None
        self._height_px: int | None = None
        self._fps: float | None = None
        self._frame_count: int | None = None

    @property
    def width_px(self) -> int:
        """Return the reported frame width after the stream is opened."""

        return self._require_metadata(self._width_px, "width")

    @property
    def height_px(self) -> int:
        """Return the reported frame height after the stream is opened."""

        return self._require_metadata(self._height_px, "height")

    @property
    def fps(self) -> float:
        """Return the reported frames per second after the stream is opened."""

        if self._fps is None:
            raise VideoIngestionError("Frame stream is not open; FPS is unavailable.")
        return self._fps

    @property
    def frame_count(self) -> int:
        """Return the reported source frame count after the stream is opened."""

        return self._require_metadata(self._frame_count, "frame count")

    def __enter__(self) -> FrameStream:
        """Validate and open the source MP4."""

        path = validate_video_path(self.video_path)
        capture: CaptureLike | None = None
        try:
            capture = self._capture_factory(str(path))
            if not capture.isOpened():
                raise VideoIngestionError(f"OpenCV could not open the MP4 video: {path}")
            self._width_px = _positive_integer(
                capture.get(cv2.CAP_PROP_FRAME_WIDTH),
                "width",
                path,
            )
            self._height_px = _positive_integer(
                capture.get(cv2.CAP_PROP_FRAME_HEIGHT),
                "height",
                path,
            )
            fps = float(capture.get(cv2.CAP_PROP_FPS))
            if not math.isfinite(fps) or fps <= 0:
                raise VideoIngestionError(f"Video has zero or invalid FPS ({fps!r}): {path}")
            self._fps = fps
            self._frame_count = _positive_integer(
                capture.get(cv2.CAP_PROP_FRAME_COUNT),
                "frame count",
                path,
            )
            self._capture = capture
            return self
        except VideoIngestionError:
            if capture is not None:
                capture.release()
            raise
        except Exception as exc:
            if capture is not None:
                capture.release()
            raise VideoIngestionError(f"Could not open frame stream for {path}: {exc}") from exc

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        """Release the capture on normal and exceptional context exit."""

        self.close()

    def __iter__(self) -> Iterator[tuple[object, FrameContext]]:
        """Yield one frame and its index-derived context at a time."""

        capture = self._capture
        if capture is None:
            raise VideoIngestionError("Frame stream must be opened as a context manager.")

        expected_frames = self.frame_count
        limit = (
            expected_frames
            if self.max_frames is None
            else min(expected_frames, self.max_frames)
        )
        try:
            for frame_index in range(limit):
                try:
                    success, frame = capture.read()
                except Exception as exc:
                    raise VideoIngestionError(
                        f"Failed to read frame {frame_index} from {self.video_path}: {exc}"
                    ) from exc
                if not success or frame is None:
                    raise VideoIngestionError(
                        "Unexpected frame-read failure at frame "
                        f"{frame_index} before reported final frame {expected_frames - 1}: "
                        f"{self.video_path}"
                    )
                yield frame, FrameContext(
                    run_id=self.run_id,
                    frame_index=frame_index,
                    timestamp_s=frame_index / self.fps,
                    width_px=self.width_px,
                    height_px=self.height_px,
                )
        finally:
            self.close()

    def close(self) -> None:
        """Release the capture if it is currently open."""

        if self._capture is not None:
            self._capture.release()
            self._capture = None

    @staticmethod
    def _require_metadata(value: int | None, label: str) -> int:
        if value is None:
            raise VideoIngestionError(f"Frame stream is not open; {label} is unavailable.")
        return value


VideoFrameReader = FrameStream


def _positive_integer(value: float, label: str, path: Path) -> int:
    numeric = float(value)
    if not math.isfinite(numeric) or numeric <= 0:
        raise VideoIngestionError(f"Video has zero or invalid {label} ({numeric!r}): {path}")
    converted = int(numeric)
    if converted <= 0:
        raise VideoIngestionError(f"Video has zero or invalid {label} ({numeric!r}): {path}")
    return converted


__all__ = ["CaptureFactory", "CaptureLike", "FrameStream", "VideoFrameReader"]
