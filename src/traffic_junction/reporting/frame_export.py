"""Clean single-frame decoding and collision-safe PNG export."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import cv2

from traffic_junction.domain.exceptions import ReportingError
from traffic_junction.video_io.probe import probe_video


@dataclass(frozen=True, slots=True)
class DecodedFrame:
    """One requested source frame and its stable metadata."""

    image: object
    frame_index: int
    timestamp_s: float
    width_px: int
    height_px: int


@dataclass(frozen=True, slots=True)
class FrameExportResult:
    """Facts from one successfully published clean frame."""

    output_path: Path
    frame_index: int
    timestamp_s: float
    width_px: int
    height_px: int


def read_requested_frame(
    video_path: str | Path,
    frame_index: int,
) -> DecodedFrame:
    """Decode only a requested frame after validating its exact range."""

    if isinstance(frame_index, bool) or not isinstance(frame_index, int) or frame_index < 0:
        raise ReportingError("Frame index must be a non-negative integer.")
    video = Path(video_path)
    metadata = probe_video(video)
    if frame_index >= metadata.frame_count:
        raise ReportingError(
            f"Frame {frame_index} is outside video range 0..{metadata.frame_count - 1}."
        )

    capture = cv2.VideoCapture(str(video))
    try:
        if not capture.isOpened():
            raise ReportingError(f"OpenCV could not open video: {video}")
        if frame_index and not capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index):
            raise ReportingError(
                f"OpenCV could not seek to frame {frame_index} in {video}."
            )
        success, frame = capture.read()
        if not success or frame is None:
            raise ReportingError(
                f"OpenCV could not decode frame {frame_index} from {video}."
            )
    except ReportingError:
        raise
    except Exception as exc:
        raise ReportingError(f"Could not read frame {frame_index}: {exc}") from exc
    finally:
        capture.release()

    height_px, width_px = int(frame.shape[0]), int(frame.shape[1])
    if (width_px, height_px) != (metadata.width_px, metadata.height_px):
        raise ReportingError(
            "Decoded frame dimensions do not match probed video dimensions."
        )
    return DecodedFrame(
        image=frame,
        frame_index=frame_index,
        timestamp_s=frame_index / metadata.fps,
        width_px=width_px,
        height_px=height_px,
    )


def export_scene_frame(
    video_path: str | Path,
    output_path: str | Path,
    *,
    frame_index: int = 0,
    force: bool = False,
) -> FrameExportResult:
    """Export a clean PNG with no geometry, labels, detections, or tracks."""

    decoded = read_requested_frame(video_path, frame_index)
    output = _validate_png_output(output_path, force=force)
    _publish_png(output, decoded.image, force=force)
    return FrameExportResult(
        output_path=output,
        frame_index=decoded.frame_index,
        timestamp_s=decoded.timestamp_s,
        width_px=decoded.width_px,
        height_px=decoded.height_px,
    )


def publish_png(
    output_path: str | Path,
    image: object,
    *,
    force: bool = False,
) -> Path:
    """Validate and atomically publish an already-rendered PNG."""

    output = _validate_png_output(output_path, force=force)
    _publish_png(output, image, force=force)
    return output


def _validate_png_output(output_path: str | Path, *, force: bool) -> Path:
    output = Path(output_path)
    if output.suffix.lower() != ".png":
        raise ReportingError("Frame output must use the .png extension.")
    if not output.parent.is_dir():
        raise ReportingError(f"Frame output directory does not exist: {output.parent}")
    if output.exists() and not force:
        raise ReportingError(
            f"Frame output already exists and will not be overwritten: {output}"
        )
    return output


def _publish_png(output: Path, image: object, *, force: bool) -> None:
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}.tmp.png")
    try:
        if not cv2.imwrite(str(temporary), image):
            raise ReportingError(f"OpenCV could not encode PNG output: {output}")
        if cv2.imread(str(temporary)) is None:
            raise ReportingError(f"OpenCV could not reopen PNG candidate: {temporary}")
        if force:
            os.replace(temporary, output)
        else:
            os.link(temporary, output)
            temporary.unlink()
    except ReportingError:
        temporary.unlink(missing_ok=True)
        raise
    except FileExistsError as exc:
        temporary.unlink(missing_ok=True)
        raise ReportingError(
            f"Frame output already exists and will not be overwritten: {output}"
        ) from exc
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise ReportingError(f"Could not publish PNG output {output}: {exc}") from exc
    except KeyboardInterrupt:
        temporary.unlink(missing_ok=True)
        raise
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        raise ReportingError(f"Could not create PNG output {output}: {exc}") from exc


__all__ = [
    "DecodedFrame",
    "FrameExportResult",
    "export_scene_frame",
    "publish_png",
    "read_requested_frame",
]
