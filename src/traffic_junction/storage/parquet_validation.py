"""Read-back validation for finalized Parquet artifact candidates."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from traffic_junction.domain.exceptions import ArtifactStorageError


def validate_parquet_candidate(
    path: str | Path,
    *,
    expected_schema: pa.Schema,
    expected_row_count: int,
    artifact_label: str,
) -> None:
    """Reopen a candidate and verify its exact schema and physical row count."""

    candidate = Path(path)
    try:
        parquet_file = pq.ParquetFile(candidate)
        actual_schema = parquet_file.schema_arrow
        actual_row_count = parquet_file.metadata.num_rows
    except Exception as exc:
        raise ArtifactStorageError(
            f"Could not reopen {artifact_label} candidate {candidate}: {exc}"
        ) from exc

    if not actual_schema.equals(expected_schema, check_metadata=True):
        raise ArtifactStorageError(
            f"{artifact_label.capitalize()} candidate schema does not match "
            f"versioned contract: {candidate}"
        )
    if actual_row_count != expected_row_count:
        raise ArtifactStorageError(
            f"{artifact_label.capitalize()} candidate row count mismatch for "
            f"{candidate}: expected {expected_row_count}, found {actual_row_count}."
        )


__all__ = ["validate_parquet_candidate"]
