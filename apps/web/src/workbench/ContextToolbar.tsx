import type { WorkbenchView } from "../state/workspace";
import { useWorkspace } from "../state/workspace";

const titles: Record<WorkbenchView, string> = {
  geometry: "Geometry / Object Definition",
  video: "Video / Reference Frame",
  tracks: "Track Inspection",
  events: "Event Inspection",
  demand: "Traffic Demand Definitions",
  "lane-groups": "Lane-Group Definitions",
  phases: "Signal Phase Design",
  analysis: "Engineering Results",
  timing: "Signal Timing Diagram",
  playback: "Deterministic Scenario Visualization",
  tables: "Model and Result Tables",
  scenarios: "Scenario Manager",
  validation: "Validation and Confidence",
  reports: "Engineering Reports",
};

export function ContextToolbar({
  activeView,
  projectName,
  scenarioName,
  projectId,
  scenarios,
}: {
  activeView: WorkbenchView;
  projectName: string;
  scenarioName: string;
  projectId: string;
  scenarios: Array<{ scenario_id: string; scenario_name: string }>;
}) {
  const scenarioId = useWorkspace((state) => state.scenarioId) ?? "";
  const setSelection = useWorkspace((state) => state.setSelection);
  return (
    <div className="context-toolbar">
      <strong>{titles[activeView]}</strong>
      <span>{projectName}</span>
      <span aria-hidden="true">›</span>
      {scenarios.length ? (
        <label>
          Scenario
          <select
            aria-label="Active scenario"
            value={scenarioId}
            onChange={(event) => setSelection(projectId, event.target.value)}
          >
            {scenarios.map((scenario) => (
              <option key={scenario.scenario_id} value={scenario.scenario_id}>
                {scenario.scenario_name}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <span>{scenarioName}</span>
      )}
      <span className="context-spacer" />
      <label>
        Units
        <select aria-label="Unit system" value="SI" onChange={() => undefined}>
          <option>SI</option>
        </select>
      </label>
    </div>
  );
}
