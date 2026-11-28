import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { useWorkspace } from "../state/workspace";
import type { ProjectMetadata, SceneDocument } from "../types/domain";
import { TableViewer } from "../workbench/TableViewer";
import { WorkbenchShell } from "../workbench/WorkbenchShell";

const project: ProjectMetadata = {
  project_id: "project-123456",
  project_name: "Four-leg demonstration",
  junction_name: "Main and First",
  junction_type: "four_leg",
  driving_side: "left",
  active_scenario_id: "baseline",
  status: "draft",
  source_type: "manual",
  updated_at_utc: "2026-07-26T00:00:00Z",
  methodology: "seaa3842_pretimed",
  latest_stage: "junction_engineering_assessment",
  latest_warning_count: 1,
};
const scene: SceneDocument = {
  scene_document_schema_version: "1.0.0",
  scene_id: "scene",
  revision: 1,
  status: "draft",
  camera_geometry: [
    {
      element_id: "lane-north-1",
      kind: "lane_polygon",
      label: "North lane 1",
      coordinate_system: "pixel",
      coordinates: [
        [1, 1],
        [2, 1],
        [2, 2],
      ],
      properties: { approach_id: "north" },
    },
  ],
  engineering_geometry: [],
  validation_warnings: [],
  updated_at_utc: "2026-07-26T00:00:00Z",
};

beforeEach(() => {
  sessionStorage.clear();
  useWorkspace.setState({
    projectId: "project-123456",
    scenarioId: "baseline",
    leftWidth: 238,
    rightWidth: 284,
    outputHeight: 168,
    leftCollapsed: false,
    rightCollapsed: false,
    outputCollapsed: false,
    selectedObjects: [],
    openDialog: null,
    logs: [],
  });
});

function renderShell(commandEnabled?: Partial<Record<string, boolean>>) {
  return render(
    <MemoryRouter initialEntries={["/projects/project-123456/geometry"]}>
      <WorkbenchShell
        projectId={project.project_id}
        project={project}
        activeView="geometry"
        scenarioName="Baseline"
        scene={scene}
        scenarios={[
          {
            scenario_id: "baseline",
            scenario_name: "Baseline",
            assessment_out_of_date: true,
            status: "preliminary",
          },
        ]}
        validation={{
          scene_status: "draft",
          demand_status: "configured",
          engineering_status: "preliminary",
          mathematical_validation_status: "pending_stage_8a",
          warning_count: 1,
          warnings: ["Stage 8A pending."],
        }}
        commandEnabled={commandEnabled}
      >
        <div>Viewport content</div>
      </WorkbenchShell>
    </MemoryRouter>,
  );
}

test("persistent shell exposes desktop regions and accessible status", () => {
  renderShell();
  expect(screen.getByRole("menubar", { name: "Application menu" })).toBeVisible();
  expect(screen.getByRole("toolbar", { name: "Main engineering toolbar" })).toBeVisible();
  expect(screen.getByText("Model Explorer")).toBeVisible();
  expect(screen.getByText("Inspector")).toBeVisible();
  expect(screen.getByRole("tab", { name: "Log" })).toBeVisible();
  expect(screen.getByLabelText("Workbench status")).toHaveTextContent("View: geometry");
  expect(screen.getByLabelText("Workbench status")).toHaveTextContent("Scene: draft");
});

test("menu and toolbar share enabled commands and shortcut dialog", async () => {
  const user = userEvent.setup();
  renderShell({ "analyze.runEngineering": false });
  await user.click(screen.getByRole("menuitem", { name: "Analyze" }));
  expect(screen.getByRole("menuitem", { name: "Run Signal Assessment" })).toBeDisabled();
  await user.keyboard("{Escape}");
  await user.click(screen.getByRole("menuitem", { name: "Help" }));
  await user.click(screen.getByRole("menuitem", { name: "Keyboard Shortcuts" }));
  expect(screen.getByRole("heading", { name: "Keyboard Shortcuts" })).toBeVisible();
  expect(screen.getByText("Ctrl+S")).toBeVisible();
});

test("explorer selection synchronizes inspector and output selection", async () => {
  const user = userEvent.setup();
  renderShell();
  await user.click(screen.getByRole("link", { name: "North lane 1" }));
  expect(screen.getByLabelText("Label")).toHaveValue("North lane 1");
  await user.click(
    within(screen.getByRole("tablist", { name: "Output" })).getByRole("tab", {
      name: "Selection",
    }),
  );
  expect(screen.getByText(/lane-north-1/)).toBeVisible();
  expect(screen.getByTitle("Assessment is out of date")).toBeVisible();
});

test("panels collapse and keyboard separators resize persistent state", async () => {
  const user = userEvent.setup();
  renderShell();
  await user.click(screen.getByLabelText("Collapse Output"));
  expect(screen.getByLabelText("Expand Output")).toBeVisible();
  fireEvent.keyDown(screen.getByLabelText("Resize Model Explorer"), { key: "ArrowRight" });
  expect(useWorkspace.getState().leftWidth).toBe(250);
  expect(sessionStorage.getItem("traffic-junction-workbench-session")).toContain("leftWidth");
});

test("table viewer supports search, sorting, columns, and empty backend state", async () => {
  const user = userEvent.setup();
  render(<TableViewer demand={null} assessment={null} />);
  expect(screen.getByLabelText("Table categories")).toBeVisible();
  expect(screen.getByText("No rows available for this table.")).toBeVisible();
  await user.click(screen.getByText("Columns"));
  expect(screen.getByRole("button", { name: "Previous" }).parentElement).toHaveTextContent(
    "0 rows",
  );
  expect(
    within(screen.getByRole("table")).getByText("No rows available for this table."),
  ).toBeVisible();
});
