"""Atomic publication helpers for user-selected standalone files."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

from traffic_junction.domain.exceptions import ArtifactStorageError


def publish_text(
    output_path: str | Path,
    text: str,
    *,
    force: bool = False,
) -> Path:
    """Publish UTF-8 text atomically, refusing replacement unless requested."""

    output = Path(output_path)
    if not output.parent.is_dir():
        raise ArtifactStorageError(
            f"Output directory does not exist: {output.parent}"
        )
    if output.exists() and not force:
        raise ArtifactStorageError(
            f"Output already exists and will not be overwritten: {output}"
        )

    temporary = output.with_name(f".{output.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        if force:
            os.replace(temporary, output)
        else:
            os.link(temporary, output)
            temporary.unlink()
    except FileExistsError as exc:
        temporary.unlink(missing_ok=True)
        raise ArtifactStorageError(
            f"Output already exists and will not be overwritten: {output}"
        ) from exc
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise ArtifactStorageError(f"Could not publish output {output}: {exc}") from exc
    except KeyboardInterrupt:
        temporary.unlink(missing_ok=True)
        raise
    return output


__all__ = ["publish_text"]
