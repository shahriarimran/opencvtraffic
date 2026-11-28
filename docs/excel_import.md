# CSV and Excel demand import

CSV uses a canonical header adapter. Excel GUI v1 uses the versioned
`seaa3842-header-v1` adapter and reads `.xlsx` with `openpyxl`.

Every import is two-step: upload, then preview; commit is explicit. Preview
returns the adapter ID, checksum, sheet, source range, detected headers, field
mapping, canonical rows, warnings, and formula-cell addresses. Formula cells
are reported because cached values can be absent or stale; the application
does not evaluate spreadsheet formulas.

Required demand meaning includes approach, movement, vehicle class, count, and
interval duration. Counts remain distinct from PCU. `veh/h` and `PCU/h` are
derived by the Python backend on commit. Unsupported workbook layouts fail
with remediation instead of guessed column mappings.
