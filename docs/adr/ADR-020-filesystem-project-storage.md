# ADR-020: Filesystem-backed project storage

Status: Accepted

GUI v1 stores versioned project YAML/JSON and source files below one confined
root. Same-directory atomic writes, safe identifiers, checksums, collision
refusal, immutable runs, and recoverable deletion provide local durability
without introducing a database.
