# Installation Guide

Traffic Junction Workbench is a local Windows application. It uses Python for the API and analysis engine and React/Vite for the development frontend.

## Requirements

- Windows with PowerShell.
- Python 3.11 or newer (`pyproject.toml` requires `>=3.11`).
- Node.js and npm for frontend development or for building the production frontend.
- A local MP4 for video analysis.
- A YOLO model file available to the configured CV YAML. The repository includes `yolo11n.pt`, but model suitability remains the operator's responsibility.

The application is localhost-only by default. It does not require a database, cloud service, GPU, or live stream.

## Known-good clean installation

From PowerShell:

```powershell
cd C:\DDrive\Imran\Projects\traffic
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
cd apps\web
npm install
npm run build
cd ..\..
traffic-junction gui
```

If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, or invoke the interpreter directly as `.venv\Scripts\python.exe`.

## Development mode

Build and install the Python package first, then use two terminals.

Terminal 1:

```powershell
cd C:\DDrive\Imran\Projects\traffic
.venv\Scripts\Activate.ps1
traffic-junction api --reload
```

Terminal 2:

```powershell
cd C:\DDrive\Imran\Projects\traffic\apps\web
npm run dev
```

Open the Vite URL, normally `http://localhost:5173`. The API documentation is at `http://127.0.0.1:8000/api/v1/docs`.

## Production-style GUI

After `npm run build`, from the repository root run:

```powershell
traffic-junction gui
```

This starts FastAPI, serves `apps/web/dist`, and opens the browser. Use `--no-browser` to suppress opening it, or `--port 8010` if port 8000 is occupied.

## Verify the installation

```powershell
traffic-junction --help
python -m pip check
cd apps\web
npm run typecheck
npm test
```

## Updating and cleanup

Pull or copy the updated repository, then repeat `python -m pip install -e ".[dev]"`, `npm install`, and `npm run build`. To remove development dependencies, delete the repository's `.venv` and `apps/web/node_modules` directories after confirming they contain no user data. Project data is stored separately from the Python environment.

## PowerShell and Windows issues

- If `traffic-junction` is not found, activate `.venv` or call `.venv\Scripts\traffic-junction.exe`.
- If `npm.ps1` is blocked, use `cmd /c npm install` or adjust the process execution policy.
- If a build reports `EPERM`, stop running Vite/Node processes and retry from a writable local directory.
- If a port is in use, pass a different `--port` to `api` or `gui`. The Vite port can be changed with the normal Vite configuration.

## Data locations and network behavior

Repository project data is stored under the project store configured by the backend; uploaded sources are kept under a project's `sources` directory, scenes under `scenes`, and derived run artifacts under the selected artifacts root. The CLI defaults to `artifacts` for analysis output. The application is designed for local/offline operation, but YOLO weights, Python packages, and npm packages must already be available when installing or running a model for the first time.

