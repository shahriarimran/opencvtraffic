# Table viewer

The workbench Table Viewer exposes compact summaries of saved demand and
backend-returned Stage 7 results. It provides category navigation, a table
selector, search, sorting, sticky headers, a frozen identifier column, column
visibility, pagination, clipboard copy, and CSV export.

Current tables are Vehicle counts, PCU demand, Lane capacities, and Phase
results. XLSX remains available through backend report export rather than a
browser-side workbook generator. Large Parquet artifacts are not loaded into
the browser. Future event tables require a paginated backend summary endpoint.

The viewer formats values only. It does not derive PCU, capacity, saturation
flow, flow ratios, green times, or timing reconciliation.
