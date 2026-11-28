# Troubleshooting

## `traffic-junction` command not found

**Symptoms:** PowerShell cannot find the command. **Cause:** `.venv` is not active or the package is not installed editable. **Diagnostic:** `Get-Command traffic-junction` and `.venv\Scripts\python.exe -m pip show traffic-junction-analysis`. **Resolution:** activate `.venv` and run `python -m pip install -e ".[dev]"`; alternatively call `.venv\Scripts\traffic-junction.exe`. **File a bug when:** the executable exists and still fails to start.

## Wrong interpreter or missing dependencies

**Symptoms:** imports fail, or a command uses a different Python. **Diagnostic:** `python -c "import sys; print(sys.executable)"` and `.venv\Scripts\python.exe -m pip check`. **Resolution:** use the `.venv` interpreter and reinstall editable dependencies.

## Frontend build failure or `EPERM`

**Symptoms:** `npm run build` fails with permission or locked-file errors. **Cause:** another Node process owns a file, or the directory is not writable. **Diagnostic:** `Get-Process node -ErrorAction SilentlyContinue`. **Resolution:** stop the project dev server, retry, and rebuild; use `cmd /c npm run build` if PowerShell blocks `npm.ps1`. **File a bug when:** the failure reproduces with a clean `node_modules` and writable checkout.

## Port already in use / API not responding

**Symptoms:** startup fails or the browser cannot reach the API. **Diagnostic:** `Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue`. **Resolution:** stop the owning process or run `traffic-junction api --port 8010`; update the frontend API base if using a custom development port. The default API is `http://127.0.0.1:8000`.

## Project cannot open

**Symptoms:** the project is absent, malformed, or returns a structured API error. **Cause:** wrong project directory, incomplete files, or manually edited invalid YAML/JSON. **Diagnostic:** inspect the project location and review the Output panel correlation ID. **Resolution:** reopen the correct project and restore the required project files from backup. Do not hand-edit derived run artifacts.

## Video cannot be decoded or codec unsupported

**Symptoms:** probe, frame export, or analysis fails. **Diagnostic:** `traffic-junction scene-frame --video C:\path\clip.mp4 --frame-index 0 --output artifacts\frame.png`. **Resolution:** use a local MP4 readable by the installed OpenCV build and verify the file is complete. **File a bug when:** a small, known-good MP4 fails consistently.

## Model unavailable

**Symptoms:** detection cannot start. **Cause:** the model path in the CV YAML is missing or inaccessible. **Diagnostic:** inspect `configs/cv/*.yaml` and test the referenced path. **Resolution:** provide the model file and correct the YAML. Model licensing and suitability remain the operator's responsibility.

## Scene not validated

**Symptoms:** Stage 4 or full analysis is blocked. **Cause:** placeholder/draft geometry, incomplete movement mapping, incompatible video, or invalid IDs. **Diagnostic:** `traffic-junction scene-validate --video ... --scene ...`. **Resolution:** configure real image-relative geometry, review a `scene-preview`, then validate again.

## Demand, lane groups, or phases incomplete

**Symptoms:** Stage 7 is unavailable or validation reports missing references. **Resolution:** save Demand, save the Lane-group configuration, assign movements to phases, and resolve all blocking Validation messages. A saved form is not necessarily a valid engineering configuration.

## Stage 7 infeasible or assessment unavailable

**Symptoms:** no result, an infeasible timing plan, or a warning. **Cause:** invalid assumptions, inadequate demand/configuration, or a method constraint. **Resolution:** inspect the Output and Validation panels, correct the referenced inputs, and rerun. Stage 7 is preliminary and is not a certification.

## Stale analysis

**Symptoms:** a scenario is marked stale after editing. **Cause:** an upstream geometry, demand, lane-group, or phase revision changed. **Resolution:** rerun the applicable analysis stage. Saved runs remain immutable.

## Missing physical calibration

**Symptoms:** speed, distance, density, or physical spacing is unavailable. **Cause:** the scene uses image-relative geometry; pixels are not metres. **Resolution:** treat trajectories and timing observations as diagnostics only. This release does not silently infer physical calibration.

## Report export failure

**Symptoms:** Reports cannot be generated. **Cause:** no compatible saved run, invalid output path, or export dependency/file-lock issue. **Resolution:** select a completed run, close the target spreadsheet if open, retry, and inspect Output. The repository currently supports backend report export; it does not promise a PDF report.

