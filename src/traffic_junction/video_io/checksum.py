"""Streamed checksum calculation for video inputs."""

from __future__ import annotations

import hashlib
from pathlib import Path

from traffic_junction.domain.exceptions import VideoIngestionError

DEFAULT_CHUNK_SIZE = 1024 * 1024


def calculate_sha256(
    path: str | Path,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> str:
    """Return the SHA-256 digest of *path* without loading it into memory.

    Args:
        path: File whose content should be hashed.
        chunk_size: Number of bytes read per iteration.

    Raises:
        ValueError: If ``chunk_size`` is not positive.
        VideoIngestionError: If the file is missing, is not a regular file, or
            cannot be read completely.
    """

    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero.")

    file_path = Path(path)
    if not file_path.exists():
        raise VideoIngestionError(f"Video file does not exist: {file_path}")
    if not file_path.is_file():
        raise VideoIngestionError(f"Video path is not a file: {file_path}")

    digest = hashlib.sha256()
    try:
        with file_path.open("rb") as stream:
            while chunk := stream.read(chunk_size):
                digest.update(chunk)
    except OSError as exc:
        raise VideoIngestionError(
            f"Could not calculate the video checksum for {file_path}: {exc}"
        ) from exc

    return digest.hexdigest()


# A descriptive alias retained for callers that prefer an explicit file name.
calculate_file_sha256 = calculate_sha256

__all__ = ["DEFAULT_CHUNK_SIZE", "calculate_file_sha256", "calculate_sha256"]
