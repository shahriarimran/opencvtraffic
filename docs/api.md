# Local API v1

The API is mounted under `/api/v1`; OpenAPI is available at `/openapi.json` and
interactive documentation at `/docs`. `traffic-junction api` binds to
`127.0.0.1` by default.

Route groups cover health/version, projects, safe source uploads, scenes,
immutable runs, background jobs, scenario demand, Stage 7 engineering,
scenarios, validation, and reports. The generated contract is checked in at
`apps/web/src/api/openapi.json`; `npm run generate:api` regenerates it and its
TypeScript types.

Errors use `code`, `title`, `message`, `field_path`, `severity`,
`remediation`, and `correlation_id`. Routes delegate to project services and
the existing orchestration/engineering core; they do not parse Parquet or
reimplement formulas.

Uploads are extension-, MIME-, and size-checked, renamed safely, checksummed,
and confined to the project. Video upload probes readability but never invokes
YOLO or ByteTrack. Long operations return a persisted local job with truthful
queued/running/succeeded/failed/cancelled status.

New runtime dependencies are FastAPI (HTTP/OpenAPI), Uvicorn (local ASGI
server), python-multipart (streamed form uploads), and openpyxl (versioned
`.xlsx` previews). `httpx` is development-only for API tests.
# GUI v1.1 API impact

The workbench redesign adds no backend routes and breaks no existing contract.
Current project, scene, demand, engineering, assessment, validation, scenario,
upload, frame-extraction, run, and report endpoints are reused. Large Parquet
event tables are not fetched; a future paginated summary endpoint is required
before exposing them in the table viewer.
