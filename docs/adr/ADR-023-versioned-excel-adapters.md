# ADR-023: Versioned Excel import adapters

Status: Accepted

Workbook ingestion uses named, versioned header adapters and a preview-before-
commit workflow. Mapping, range, checksums, formulas, and warnings are retained
so imported engineering demand is reproducible and guessed layouts are refused.
