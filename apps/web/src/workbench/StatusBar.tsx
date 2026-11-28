import { useWorkspace } from "../state/workspace";

export function StatusBar({
  projectId,
  scenarioName,
  stage,
  activeView,
  sceneStatus,
  assessmentStatus,
  warningCount,
  analysisReady,
}: {
  projectId: string;
  scenarioName: string;
  stage?: string | null;
  activeView: string;
  sceneStatus: string;
  assessmentStatus: string;
  warningCount: number;
  analysisReady: boolean;
}) {
  const autosave = useWorkspace((state) => state.autosave);
  const selected = useWorkspace((state) => state.selectedObjects);
  return (
    <footer className="workbench-statusbar" aria-label="Workbench status">
      <span title={projectId}>Project: {projectId ? projectId.slice(0, 8) : "None"}</span>
      <span>Scenario: {scenarioName || "None"}</span>
      <span>Stage: {stage ?? "Not run"}</span>
      <span>View: {activeView.replaceAll("-", " ")}</span>
      <span>Scene: {sceneStatus}</span>
      <span>Assessment: {assessmentStatus}</span>
      <span className={analysisReady ? "status-ok" : "status-pending"}>
        {analysisReady ? "Analysis ready" : "Not analysis-ready"}
      </span>
      <span>
        {warningCount} warning{warningCount === 1 ? "" : "s"}
      </span>
      <span>{selected.length} selected</span>
      <span>SI units</span>
      <span className={`autosave autosave-${autosave}`}>● {autosave}</span>
      <span>Local API</span>
      <span>v0.2.0a2</span>
    </footer>
  );
}
