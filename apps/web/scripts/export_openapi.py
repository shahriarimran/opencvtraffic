"""Export the local FastAPI contract for TypeScript generation."""

from __future__ import annotations

import json
from pathlib import Path

from traffic_junction.api.app import create_app

target = Path(__file__).parents[1] / "src" / "api" / "openapi.json"
target.write_text(
    json.dumps(create_app(frontend_directory=Path("__missing__")).openapi(), indent=2)
    + "\n",
    encoding="utf-8",
)
