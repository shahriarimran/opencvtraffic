import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { DemandEditor } from "../components/DemandEditor";
import { ExplainDrawer } from "../components/ExplainDrawer";
import { GeometryEditor } from "../components/GeometryEditor";
import { JobProgress } from "../components/JobProgress";
import { LaneGroupEditor, PhaseEditor } from "../components/EngineeringEditors";
import { ProjectWizard } from "../components/ProjectWizard";
import { ReportsPanel } from "../components/ReportsPanel";
import { ScenarioComparison } from "../components/ScenarioComparison";
import { StatusBadge } from "../components/StatusBadge";
import { Stage6Statistics } from "../components/Stage6Statistics";
import { TimingDiagram } from "../components/TimingDiagram";
import { ValidationPanel } from "../components/ValidationPanel";
import type { DemandDataset, SceneDocument } from "../types/domain";

vi.mock("react-konva", () => ({
  Stage: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="konva-stage">{children}</div>
  ),
  Layer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  Line: () => <div data-testid="konva-line" />,
  Circle: () => <div />,
  Text: ({ text }: { text: string }) => <span>{text}</span>,
}));

const emptyDemand: DemandDataset = {
  demand_schema_version: "1.0.0",
  scenario_id: "scenario",
  revision: 1,
  updated_at_utc: "2026-07-26T00:00:00Z",
  source_references: [],
  rows: [],
  warnings: [],
};

const emptyScene: SceneDocument = {
  scene_document_schema_version: "1.0.0",
  scene_id: "scene",
  revision: 1,
  status: "draft",
  camera_geometry: [],
  engineering_geometry: [],
  validation_warnings: [],
  updated_at_utc: "2026-07-26T00:00:00Z",
};

test("project wizard exposes labelled staged fields", async () => {
  const user = userEvent.setup();
  render(<ProjectWizard onCreate={vi.fn()} />);
  expect(screen.getByLabelText("Project name")).toBeVisible();
  await user.type(screen.getByLabelText("Project name"), "Test");
  await user.type(screen.getByLabelText("Junction name"), "Junction");
  await user.click(screen.getByRole("button", { name: "Continue" }));
  expect(screen.getByRole("group", { name: "Input mode" })).toBeVisible();
});

test("geometry toolbar adds explicit geometry and supports save", async () => {
  const save = vi.fn().mockResolvedValue(undefined);
  const user = userEvent.setup();
  render(
    <GeometryEditor
      initial={emptyScene}
      onSave={save}
      onValidate={vi.fn().mockResolvedValue({
        analysis_ready: false,
        errors: [],
        warnings: [],
      })}
    />,
  );
  await user.click(screen.getByRole("button", { name: "entry zone" }));
  await user.click(screen.getByRole("button", { name: "Add selected shape" }));
  expect(screen.getByText("entry zone 1")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Save geometry" }));
  expect(save).toHaveBeenCalled();
});

test("demand table adds a row while keeping count and PCU separate", async () => {
  const user = userEvent.setup();
  render(
    <DemandEditor
      initial={emptyDemand}
      onSave={vi.fn()}
      onUploadImport={vi.fn()}
      onPreviewImport={vi.fn()}
      onImportStage6={vi.fn()}
      onRefresh={vi.fn()}
    />,
  );
  await user.click(screen.getByRole("button", { name: "Add row" }));
  expect(screen.getByRole("columnheader", { name: "Count" })).toBeVisible();
  expect(screen.getByRole("columnheader", { name: "PCU factor" })).toBeVisible();
  expect(screen.getAllByText("Backend derives on save")).toHaveLength(2);
});

test("phase editor shows unavailable state without lane groups", () => {
  render(<PhaseEditor initial={null} onSave={vi.fn()} />);
  expect(screen.getByText("Configure lane groups before phases.")).toBeVisible();
});

test("lane-group editor requires an explicit draft action", async () => {
  const user = userEvent.setup();
  const demand: DemandDataset = {
    ...emptyDemand,
    rows: [
      {
        row_id: "north",
        approach: "north",
        lane_group: null,
        movement: "north_through",
        origin: "north",
        destination: "south",
        vehicle_class: "car",
        vehicle_count: 100,
        interval_index: 0,
        interval_start_s: 0,
        interval_duration_s: 900,
        vehicles_per_h: 400,
        pcu_factor: 1,
        pcu_per_h: 400,
        source: "manual",
        confidence: null,
        correction_note: "",
        provenance: "manually_entered",
      },
    ],
  };
  render(
    <LaneGroupEditor
      demand={demand}
      scenarioId="base"
      initial={null}
      drivingSide="left"
      onSave={vi.fn()}
    />,
  );
  await user.click(screen.getByRole("button", { name: "Create explicit two-phase draft" }));
  expect(screen.getByRole("columnheader", { name: "Width (m)" })).toBeVisible();
  expect(screen.getByText("Assigned")).toBeVisible();
});

test("scenario comparison renders backend metrics without choosing an optimum", async () => {
  const user = userEvent.setup();
  render(
    <ScenarioComparison
      scenarios={[
        {
          scenario_id: "base",
          scenario_name: "Base",
          description: "",
          assessment_out_of_date: false,
          status: "preliminary",
        },
        {
          scenario_id: "alternative",
          scenario_name: "Alternative",
          description: "",
          assessment_out_of_date: false,
          status: "preliminary",
        },
      ]}
      onDuplicate={vi.fn()}
      onCompare={vi.fn().mockResolvedValue({
        scenarios: [
          {
            scenario_id: "base",
            scenario_name: "Base",
            pcu_demand: 400,
            sum_critical_flow_ratios: 0.3,
            total_lost_time_s: 8,
            reserve_capacity_percent: null,
            optimum_cycle_s: null,
            selected_cycle_s: 60,
            maximum_degree_of_saturation: 0.5,
            warning_count: 1,
          },
        ],
        differences_from_baseline: {},
      })}
    />,
  );
  expect(screen.getByText("No automatic optimum declaration")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Compare selected" }));
  expect(await screen.findByRole("columnheader", { name: "PCU demand" })).toBeVisible();
  expect(screen.getAllByText("Unavailable")).toHaveLength(2);
});

test("unavailable status is textually distinguishable", () => {
  render(<StatusBadge status="unavailable" />);
  expect(screen.getByText("unavailable")).toBeVisible();
});

test("Stage 6 statistics explains the unavailable-run state", async () => {
  const user = userEvent.setup();
  render(<Stage6Statistics runs={[]} onLoad={vi.fn()} />);
  await user.click(screen.getByText("Stage 6 statistics dashboard"));
  expect(screen.getByText(/No Stage 6 aggregation run is available/)).toBeVisible();
  expect(screen.getByText(/Physical-speed metrics remain unavailable/)).toBeVisible();
});

test("validation banner presents unavailable physical speed with a reason", () => {
  render(
    <ValidationPanel
      validation={{
        scene_status: "draft",
        demand_status: "configured",
        engineering_status: "preliminary",
        mathematical_validation_status: "pending_stage_8a",
        manual_validation_status: "not_validated",
        warning_count: 1,
        warnings: ["Manual validation pending."],
      }}
    />,
  );
  expect(
    screen.getByText("World-coordinate calibration or physical length is required."),
  ).toBeVisible();
});

test("calculation explanation drawer exposes provenance fields", () => {
  render(
    <ExplainDrawer
      explanation={{
        title: "Total Y",
        formula: "Y = ΣyN",
        inputs: ["y1", "y2"],
        unit: "dimensionless",
        source: "Python",
        provenance: "calculated",
        methodology: "SEAA3842",
        rounding: "backend",
      }}
      onClose={vi.fn()}
    />,
  );
  expect(screen.getByText("Y = ΣyN")).toBeVisible();
  expect(screen.getByText("calculated")).toBeVisible();
});

test("timing diagram has reconciliation and tabular alternative", () => {
  render(
    <TimingDiagram
      plan={{
        cycle_s: 30,
        intervals: [
          {
            phase_id: "phase_1",
            signal_state: "displayed_green",
            start_s: 0,
            end_s: 12,
            duration_s: 12,
          },
          { phase_id: "phase_1", signal_state: "amber", start_s: 12, end_s: 15, duration_s: 3 },
          {
            phase_id: "phase_2",
            signal_state: "displayed_green",
            start_s: 15,
            end_s: 27,
            duration_s: 12,
          },
          { phase_id: "phase_2", signal_state: "amber", start_s: 27, end_s: 30, duration_s: 3 },
        ],
        effective_green_sum_s: 22,
        expected_effective_green_sum_s: 22,
        effective_green_reconciled: true,
        controller_cycle_sum_s: 30,
        controller_cycle_reconciled: true,
        minimum_displayed_greens_met: true,
        validation_status: "valid",
      }}
    />,
  );
  expect(screen.getByText("ΣgN = C − L")).toBeVisible();
  fireEvent.click(screen.getByText("Accessible timing table"));
  expect(screen.getByRole("columnheader", { name: "Duration (s)" })).toBeVisible();
});

test("report and job controls expose progress and formats", () => {
  const cancel = vi.fn();
  const { rerender } = render(
    <JobProgress status="running" progress={0.4} message="Running." onCancel={cancel} />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(cancel).toHaveBeenCalled();
  rerender(<ReportsPanel onGenerate={vi.fn()} />);
  expect(screen.getByLabelText("HTML")).toBeChecked();
  expect(screen.getByText(/PDF is unavailable/)).toBeVisible();
});
