"""Deterministic machine-readable and visual signal timing diagram."""

from __future__ import annotations

import csv
import os
import struct
import zlib
from pathlib import Path
from uuid import uuid4

from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.engineering.models import TimingPlan

TIMING_CSV_FILENAME = "timing_diagram.csv"
TIMING_PNG_FILENAME = "timing_diagram.png"


def write_timing_diagram(directory: Path, plan: TimingPlan) -> tuple[Path, Path]:
    csv_path = _write_csv(directory, plan)
    try:
        png_path = _write_png(directory, plan)
    except (Exception, KeyboardInterrupt):
        csv_path.unlink(missing_ok=True)
        raise
    return csv_path, png_path


def _publish(temporary: Path, target: Path) -> Path:
    try:
        os.link(temporary, target)
        temporary.unlink()
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        if isinstance(exc, FileExistsError):
            raise ArtifactStorageError(
                f"Timing artifact exists and will not be overwritten: {target}"
            ) from exc
        raise ArtifactStorageError(
            f"Could not publish timing artifact {target}: {exc}"
        ) from exc
    return target


def _write_csv(directory: Path, plan: TimingPlan) -> Path:
    target = directory / TIMING_CSV_FILENAME
    temporary = directory / f".{target.name}.{uuid4().hex}.tmp"
    try:
        with temporary.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=[
                    "scenario_id",
                    "phase_id",
                    "sequence_index",
                    "signal_state",
                    "start_s",
                    "end_s",
                    "duration_s",
                    "cycle_s",
                    "effective_green_s",
                    "actual_phase_allocation_s",
                    "displayed_green_s",
                    "amber_s",
                    "all_red_s",
                    "startup_lost_time_s",
                    "intergreen_s",
                    "minimum_displayed_green_s",
                    "meets_minimum_displayed_green",
                ],
            )
            writer.writeheader()
            timing_by_phase = {
                timing.phase_id: timing for timing in plan.phase_timings
            }
            for interval in plan.intervals:
                timing = timing_by_phase[interval.phase_id]
                writer.writerow(
                    {
                        **interval.model_dump(mode="json"),
                        "effective_green_s": timing.effective_green_s,
                        "actual_phase_allocation_s": (
                            timing.actual_phase_allocation_s
                        ),
                        "displayed_green_s": timing.displayed_green_s,
                        "amber_s": timing.amber_s,
                        "all_red_s": timing.all_red_s,
                        "startup_lost_time_s": timing.startup_lost_time_s,
                        "intergreen_s": timing.intergreen_s,
                        "minimum_displayed_green_s": (
                            timing.minimum_displayed_green_s
                        ),
                        "meets_minimum_displayed_green": (
                            timing.meets_minimum_displayed_green
                        ),
                    }
                )
            stream.flush()
            os.fsync(stream.fileno())
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        raise ArtifactStorageError(
            f"Could not write timing CSV {target}: {exc}"
        ) from exc
    return _publish(temporary, target)


def _write_png(directory: Path, plan: TimingPlan) -> Path:
    target = directory / TIMING_PNG_FILENAME
    temporary = directory / f".{target.name}.{uuid4().hex}.tmp.png"
    phases = sorted({interval.phase_id for interval in plan.intervals})
    height = 70 + 48 * len(phases)
    width = 1100
    pixels = bytearray([255] * (height * width * 3))
    colors = {
        "displayed_green": (50, 170, 70),
        "amber": (240, 190, 0),
        "all_red": (210, 50, 50),
    }
    left, right = 150, width - 30
    for row_index, phase_id in enumerate(phases):
        y = 52 + row_index * 48
        for interval in plan.intervals:
            if interval.phase_id != phase_id:
                continue
            x1 = left + round((right - left) * interval.start_s / plan.cycle_s)
            x2 = left + round((right - left) * interval.end_s / plan.cycle_s)
            color = colors.get(interval.signal_state, (140, 140, 140))
            for pixel_y in range(y, min(y + 28, height)):
                for pixel_x in range(x1, min(max(x1 + 1, x2), width)):
                    offset = (pixel_y * width + pixel_x) * 3
                    pixels[offset : offset + 3] = bytes(color)
    rows = b"".join(
        b"\x00" + bytes(pixels[index * width * 3 : (index + 1) * width * 3])
        for index in range(height)
    )
    signature = b"\x89PNG\r\n\x1a\n"

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return (
            struct.pack(">I", len(data))
            + body
            + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
        )

    png = (
        signature
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"tEXt", b"Title\x00Preliminary SEAA3842 timing plan")
        + chunk(b"IDAT", zlib.compress(rows, level=9))
        + chunk(b"IEND", b"")
    )
    try:
        with temporary.open("xb") as stream:
            stream.write(png)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise ArtifactStorageError(
            f"Could not encode timing PNG {target}: {exc}"
        ) from exc
    return _publish(temporary, target)


__all__ = [
    "TIMING_CSV_FILENAME",
    "TIMING_PNG_FILENAME",
    "write_timing_diagram",
]
