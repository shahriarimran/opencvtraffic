"""Structured preliminary engineering report exports for GUI v1."""

from __future__ import annotations

import csv
import html
import json
from collections.abc import Iterable
from pathlib import Path
from uuid import uuid4

import yaml
from openpyxl import Workbook

from traffic_junction.engineering.models import JunctionAssessment
from traffic_junction.projects.models import (
    ProjectMetadata,
    ScenarioMetadata,
    SceneDocument,
)
from traffic_junction.reporting.timing_diagram import write_timing_diagram
from traffic_junction.storage.file_output import publish_text

SUPPORTED_REPORT_FORMATS = frozenset({"html", "json", "yaml", "csv", "xlsx", "png"})


class EngineeringReportExporter:
    """Render backend-owned results without recalculating engineering values."""

    def export(
        self,
        root: Path,
        project: ProjectMetadata,
        scenario: ScenarioMetadata,
        assessment: JunctionAssessment,
        formats: Iterable[str],
        scene: SceneDocument | None = None,
    ) -> tuple[str, list[Path]]:
        requested = tuple(dict.fromkeys(item.lower() for item in formats))
        unsupported = set(requested) - SUPPORTED_REPORT_FORMATS
        if unsupported:
            raise ValueError(
                f"Unsupported report formats: {sorted(unsupported)}. "
                "PDF is unavailable because no PDF renderer is configured."
            )
        export_id = f"export-{uuid4().hex[:12]}"
        directory = root / export_id
        directory.mkdir(parents=True)
        payload = {
            "report_status": "preliminary_not_certified",
            "project": project.model_dump(mode="json"),
            "scenario": scenario.model_dump(mode="json"),
            "scene": scene.model_dump(mode="json") if scene else None,
            "assessment": assessment.model_dump(mode="json"),
            "limitations": [
                "Stage 8A mathematical validation evidence is pending.",
                "This report is preliminary and is not certified design approval.",
                "Deterministic playback is visualization, not microscopic simulation.",
            ],
        }
        outputs: list[Path] = []
        for report_format in requested:
            if report_format == "json":
                outputs.append(
                    publish_text(
                        directory / "engineering_report.json",
                        json.dumps(payload, indent=2, allow_nan=False) + "\n",
                    )
                )
            elif report_format == "yaml":
                outputs.append(
                    publish_text(
                        directory / "engineering_report.yaml",
                        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
                    )
                )
            elif report_format == "html":
                outputs.append(
                    publish_text(
                        directory / "engineering_report.html",
                        self._html(project, scenario, assessment, scene),
                    )
                )
            elif report_format == "csv":
                outputs.append(self._csv(directory, assessment))
            elif report_format == "xlsx":
                outputs.append(self._xlsx(directory, project, scenario, assessment))
            elif report_format == "png":
                _, png_path = write_timing_diagram(directory, assessment.timing_plan)
                outputs.append(png_path)
        return export_id, outputs

    @staticmethod
    def _html(
        project: ProjectMetadata,
        scenario: ScenarioMetadata,
        assessment: JunctionAssessment,
        scene: SceneDocument | None,
    ) -> str:
        def esc(value: object) -> str:
            return html.escape(str(value))

        timing_rows = "".join(
            "<tr>"
            f"<td>{esc(item.phase_id)}</td>"
            f"<td>{item.effective_green_s:.3f}</td>"
            f"<td>{item.actual_phase_allocation_s:.3f}</td>"
            f"<td>{item.displayed_green_s:.3f}</td>"
            f"<td>{item.amber_s:.3f}</td>"
            f"<td>{item.all_red_s:.3f}</td>"
            f"<td>{'Yes' if item.meets_minimum_displayed_green else 'No'}</td>"
            "</tr>"
            for item in assessment.phase_timings
        )
        demand_rows = "".join(
            "<tr>"
            f"<td>{esc(item.movement_definition_id)}</td>"
            f"<td>{item.demand_veh_h:.3f}</td>"
            f"<td>{item.demand_rate_pcu_h:.3f}</td>"
            f"<td>{esc(item.provenance.value)}</td>"
            "</tr>"
            for item in assessment.demand.movements
        )
        capacity_rows = "".join(
            "<tr>"
            f"<td>{esc(item.lane_group_id)}</td>"
            f"<td>{item.capacity_pcu_h:.3f}</td>"
            f"<td>{item.degree_of_saturation:.4f}</td>"
            f"<td>{'Yes' if item.controlling else 'No'}</td>"
            "</tr>"
            for item in assessment.capacities
        )
        warnings = "".join(
            f"<li><strong>{esc(item.code)}</strong>: {esc(item.message)}</li>"
            for item in assessment.warnings
        ) or "<li>None</li>"
        scene_summary = (
            f"{len(scene.camera_geometry)} camera elements; "
            f"{len(scene.engineering_geometry)} engineering approaches"
            if scene
            else "No project scene document"
        )
        return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>{esc(project.project_name)} — preliminary engineering report</title>
<style>
body{{font:15px/1.45 system-ui;margin:2rem;color:#172234;max-width:1100px}}
h1,h2{{color:#0b3558}} table{{border-collapse:collapse;width:100%;margin:1rem 0}}
th,td{{border:1px solid #bac5d1;padding:.45rem;text-align:left}} th{{background:#eaf0f5}}
.notice{{border-left:5px solid #c47a00;background:#fff4d9;padding:1rem}}
</style></head><body>
<h1>Junction engineering assessment</h1>
<p class="notice"><strong>Preliminary — not certified design approval.</strong>
Stage 8A mathematical validation remains pending.</p>
<h2>Project metadata</h2>
<p>Project: {esc(project.project_name)}<br>Junction: {esc(project.junction_name)}
<br>Scenario: {esc(scenario.scenario_name)}<br>Analyst: {esc(project.analyst)}
<br>Methodology: {esc(assessment.methodology_id)} {esc(assessment.methodology_version)}
<br>Software: {esc(project.software_version)}</p>
<h2>Junction diagram and scene</h2><p>{esc(scene_summary)}</p>
<h2>Classified flow and PCU demand</h2>
<table><thead><tr><th>Movement</th><th>veh/h</th><th>PCU/h</th><th>Provenance</th>
</tr></thead><tbody>{demand_rows}</tbody></table>
<h2>Course calculation summary</h2>
<p>Y = {assessment.sum_critical_flow_ratios:.6f}<br>
L = {assessment.lost_time.total_lost_time_s:.3f} s<br>
Reserve capacity = {esc(assessment.reserve_capacity.reserve_capacity_percent)} %<br>
Co = {esc(assessment.cycle_selection.optimum_cycle.value_s)} s<br>
Selected C = {assessment.cycle_selection.selected_cycle_s:.3f} s</p>
<h2>gN, GN and KN timing plan</h2>
<table><thead><tr><th>Phase</th><th>gN effective (s)</th>
<th>GN actual allocation (s)</th><th>KN displayed (s)</th><th>Amber (s)</th>
<th>All-red (s)</th><th>KN ≥ Kmin</th></tr></thead><tbody>{timing_rows}</tbody></table>
<p>ΣgN = {assessment.timing_plan.effective_green_sum_s:.3f} s;
C − L = {assessment.timing_plan.expected_effective_green_sum_s:.3f} s;
check = {assessment.timing_plan.effective_green_reconciled}.<br>
Σ(KN + aN + RN) = {assessment.timing_plan.controller_cycle_sum_s:.3f} s;
C = {assessment.timing_plan.cycle_s:.3f} s;
check = {assessment.timing_plan.controller_cycle_reconciled}.</p>
<h2>Capacity and degree of saturation</h2>
<table><thead><tr><th>Lane group</th><th>Capacity PCU/h</th><th>x</th>
<th>Controlling</th></tr></thead><tbody>{capacity_rows}</tbody></table>
<h2>Warnings, assumptions, and limitations</h2><ul>{warnings}</ul>
<p>Stage 8A mathematical validation evidence is pending. World-coordinate
calibration is required for physical speed, density, spacing, and queue length.</p>
</body></html>
"""

    @staticmethod
    def _csv(directory: Path, assessment: JunctionAssessment) -> Path:
        path = directory / "engineering_report.csv"
        with path.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=[
                    "phase_id",
                    "effective_green_s",
                    "actual_phase_allocation_s",
                    "displayed_green_s",
                    "amber_s",
                    "all_red_s",
                    "startup_lost_time_s",
                    "minimum_displayed_green_s",
                    "meets_minimum_displayed_green",
                    "cycle_s",
                ],
            )
            writer.writeheader()
            for item in assessment.phase_timings:
                writer.writerow(
                    {
                        "phase_id": item.phase_id,
                        "effective_green_s": item.effective_green_s,
                        "actual_phase_allocation_s": item.actual_phase_allocation_s,
                        "displayed_green_s": item.displayed_green_s,
                        "amber_s": item.amber_s,
                        "all_red_s": item.all_red_s,
                        "startup_lost_time_s": item.startup_lost_time_s,
                        "minimum_displayed_green_s": item.minimum_displayed_green_s,
                        "meets_minimum_displayed_green": (
                            item.meets_minimum_displayed_green
                        ),
                        "cycle_s": assessment.timing_plan.cycle_s,
                    }
                )
        return path

    @staticmethod
    def _xlsx(
        directory: Path,
        project: ProjectMetadata,
        scenario: ScenarioMetadata,
        assessment: JunctionAssessment,
    ) -> Path:
        path = directory / "engineering_report.xlsx"
        workbook = Workbook()
        summary = workbook.active
        assert summary is not None
        summary.title = "Summary"
        summary.append(["Field", "Value", "Provenance"])
        summary.append(["Project", project.project_name, "configured"])
        summary.append(["Scenario", scenario.scenario_name, "configured"])
        summary.append(["Y", assessment.sum_critical_flow_ratios, "calculated"])
        summary.append(["L (s)", assessment.lost_time.total_lost_time_s, "calculated"])
        summary.append(
            ["Co (s)", assessment.cycle_selection.optimum_cycle.value_s, "calculated"]
        )
        summary.append(
            ["C (s)", assessment.cycle_selection.selected_cycle_s, "selected"]
        )
        timing = workbook.create_sheet("Timing gN GN KN")
        timing.append(
            [
                "Phase",
                "gN effective (s)",
                "GN actual allocation (s)",
                "KN displayed (s)",
                "Amber (s)",
                "All-red (s)",
                "Startup lost (s)",
                "Kmin (s)",
                "Pass",
            ]
        )
        for item in assessment.phase_timings:
            timing.append(
                [
                    item.phase_id,
                    item.effective_green_s,
                    item.actual_phase_allocation_s,
                    item.displayed_green_s,
                    item.amber_s,
                    item.all_red_s,
                    item.startup_lost_time_s,
                    item.minimum_displayed_green_s,
                    item.meets_minimum_displayed_green,
                ]
            )
        demand = workbook.create_sheet("Demand")
        demand.append(["Movement", "Vehicle count", "veh/h", "PCU/h", "Source"])
        for demand_item in assessment.demand.movements:
            demand.append(
                [
                    demand_item.movement_definition_id,
                    demand_item.vehicle_count,
                    demand_item.demand_veh_h,
                    demand_item.demand_rate_pcu_h,
                    demand_item.provenance.value,
                ]
            )
        workbook.save(path)
        workbook.close()
        return path


__all__ = ["EngineeringReportExporter", "SUPPORTED_REPORT_FORMATS"]
