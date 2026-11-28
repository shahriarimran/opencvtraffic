# ADR-009: Isolate Shapely inside the scene module

- Status: Accepted
- Date: 2026-07-26

## Context

Polygon validity, boundary-inclusive membership, distance, and overlap behavior
benefit from a mature geometry library. Leaking library geometry objects into
domain or orchestration would couple canonical contracts to that dependency.

## Decision

Use `shapely>=2.1.2,<3`. Version 2.1.2 supports the project's Python 3.14
environment with published wheels. Convert validated coordinate records to
Shapely points/polygons only in `traffic_junction.scene`.

Domain models, orchestration, storage, and reporting exchange project-owned
records and ordinary pixel coordinate sequences. Reporting owns all OpenCV
drawing.

## Consequences

- Robust polygon validity and membership behavior are available without custom
  production computational geometry.
- The dependency and its GEOS runtime are explicit.
- Vendor geometry objects cannot enter Parquet or manifest contracts.
- A future geometry backend can be replaced behind the scene boundary.
