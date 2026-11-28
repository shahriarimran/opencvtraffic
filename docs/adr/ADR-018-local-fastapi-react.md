# ADR-018: Local FastAPI + React workbench

Status: Accepted

Use FastAPI in the existing Python package and a Vite-built React client,
served together for production on localhost. This preserves direct domain
service calls and requires no cloud service, Electron shell, or database.
