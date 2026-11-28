import { useEffect, useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { useWorkspace, type WorkbenchView } from "../state/workspace";
import type { AssessmentResponse, ProjectMetadata, SceneDocument } from "../types/domain";
import { ContextToolbar } from "./ContextToolbar";
import { DefinitionDialog } from "./DefinitionDialog";
import { InspectorPanel } from "./InspectorPanel";
import { MainToolbar } from "./MainToolbar";
import { MenuBar } from "./MenuBar";
import { ModelExplorer } from "./ModelExplorer";
import { OutputPanel } from "./OutputPanel";
import { ResizeHandle } from "./ResizeHandle";
import { StatusBar } from "./StatusBar";
import { ViewportHost } from "./ViewportHost";
import { createCommands } from "./commands/commands";
import { CommandProvider } from "./commands/CommandContext";

export interface WorkbenchShellProps {
  projectId: string;
  project?: ProjectMetadata;
  activeView: WorkbenchView;
  scenarioName?: string;
  scene?: SceneDocument | null;
  scenarios?: Array<{
    scenario_id: string;
    scenario_name: string;
    assessment_out_of_date: boolean;
    status: string;
  }>;
  runs?: Array<{ run_id: string; stage: string; status: string }>;
  assessment?: AssessmentResponse | null;
  validation?: {
    scene_status: string;
    demand_status: string;
    engineering_status: string;
    mathematical_validation_status: string;
    warning_count: number;
    warnings: string[];
  } | null;
  commandEnabled?: Partial<Record<string, boolean>>;
  onCommand?: (actionId: string) => void;
  children: React.ReactNode;
}

export function WorkbenchShell({
  projectId,
  project,
  activeView,
  scenarioName = "",
  scene,
  scenarios = [],
  runs = [],
  assessment,
  validation,
  commandEnabled,
  onCommand,
  children,
}: WorkbenchShellProps) {
  const navigate = useNavigate();
  const leftWidth = useWorkspace((state) => state.leftWidth);
  const rightWidth = useWorkspace((state) => state.rightWidth);
  const outputHeight = useWorkspace((state) => state.outputHeight);
  const leftCollapsed = useWorkspace((state) => state.leftCollapsed);
  const rightCollapsed = useWorkspace((state) => state.rightCollapsed);
  const outputCollapsed = useWorkspace((state) => state.outputCollapsed);
  const setPanelSize = useWorkspace((state) => state.setPanelSize);
  const setActiveView = useWorkspace((state) => state.setActiveView);
  const setOpenDialog = useWorkspace((state) => state.setOpenDialog);
  const toggleLayer = useWorkspace((state) => state.toggleLayer);
  const clearSelection = useWorkspace((state) => state.clearObjectSelection);
  const setOutputTab = useWorkspace((state) => state.setOutputTab);
  const addLog = useWorkspace((state) => state.addLog);
  const setActiveTool = useWorkspace((state) => state.setActiveTool);
  const warnings = [
    ...(validation?.warnings ?? []),
    ...(assessment?.assessment.warnings.map((warning) => warning.message) ?? []),
  ];
  useEffect(() => setActiveView(activeView), [activeView, setActiveView]);
  const commands = useMemo(
    () =>
      createCommands(
        {
          navigate: (view) => {
            setActiveView(view);
            navigate(projectId ? `/projects/${projectId}/${view}` : "/");
          },
          dialog: setOpenDialog,
          toggleLayer,
          clearSelection,
          action: (actionId) => {
            const tools: Record<string, string> = {
              pointer: "select",
              windowSelect: "window",
              drawApproach: "approach_polygon",
              drawLane: "lane_polygon",
              drawEntry: "entry_zone",
              drawJunction: "junction_zone",
              drawExit: "exit_zone",
              drawExclusion: "exclusion_zone",
              drawGate: "gate",
              drawMovement: "movement_connector",
              pan: "pan",
            };
            if (tools[actionId]) {
              setActiveTool(tools[actionId]);
              if (projectId) navigate(`/projects/${projectId}/geometry`);
              return;
            }
            if (actionId === "showWarnings") {
              setOutputTab("warnings");
              return;
            }
            if (actionId === "save") {
              document.querySelector<HTMLButtonElement>("[data-workbench-save]")?.click();
              return;
            }
            if (
              [
                "fitModel",
                "zoomIn",
                "zoomOut",
                "previousFrame",
                "nextFrame",
                "play",
                "pause",
                "undo",
                "redo",
                "deleteSelection",
              ].includes(actionId)
            ) {
              window.dispatchEvent(
                new CustomEvent("workbench-viewport-command", { detail: actionId }),
              );
            }
            onCommand?.(actionId);
          },
        },
        commandEnabled,
      ),
    [
      commandEnabled,
      navigate,
      onCommand,
      projectId,
      setActiveTool,
      setActiveView,
      setOpenDialog,
      setOutputTab,
      toggleLayer,
      clearSelection,
    ],
  );
  useEffect(() => {
    const keydown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (target.matches("input, textarea, select, [contenteditable=true]")) return;
      const pressed = [
        event.ctrlKey ? "Ctrl" : "",
        event.shiftKey ? "Shift" : "",
        event.altKey ? "Alt" : "",
        event.key === " " ? "Space" : event.key.length === 1 ? event.key.toUpperCase() : event.key,
      ]
        .filter(Boolean)
        .join("+");
      const command = commands.find(
        (item) => item.shortcut?.toUpperCase() === pressed.toUpperCase(),
      );
      if (!command?.enabled) return;
      event.preventDefault();
      command.execute();
    };
    window.addEventListener("keydown", keydown);
    return () => window.removeEventListener("keydown", keydown);
  }, [commands]);
  useEffect(() => {
    addLog({
      severity: "info",
      stage: "View",
      message: `${activeView.replaceAll("-", " ")} view opened`,
    });
  }, [activeView, addLog]);
  const gridColumns = `${leftCollapsed ? 28 : leftWidth}px 5px minmax(420px, 1fr) 5px ${rightCollapsed ? 28 : rightWidth}px`;
  const gridRows = `minmax(260px, 1fr) 5px ${outputCollapsed ? 28 : outputHeight}px`;
  return (
    <CommandProvider value={commands}>
      <div className="engineering-workbench">
        <MenuBar />
        <MainToolbar />
        <ContextToolbar
          activeView={activeView}
          projectName={project?.project_name ?? "Start Center"}
          scenarioName={scenarioName || "No scenario"}
          projectId={projectId}
          scenarios={scenarios}
        />
        <div
          className="workbench-grid"
          style={{ gridTemplateColumns: gridColumns, gridTemplateRows: gridRows }}
        >
          <aside className={`dock-panel explorer-dock ${leftCollapsed ? "collapsed" : ""}`}>
            {leftCollapsed ? (
              <button
                className="collapsed-dock-button"
                onClick={() => useWorkspace.getState().togglePanel("left")}
                aria-label="Expand Model Explorer"
              >
                ›
              </button>
            ) : (
              <ModelExplorer
                project={project}
                projectId={projectId}
                scene={scene}
                scenarios={scenarios}
                runs={runs}
                activeView={activeView}
              />
            )}
          </aside>
          <ResizeHandle
            orientation="vertical"
            value={leftWidth}
            min={180}
            max={420}
            onChange={(value) => setPanelSize("left", value)}
            label="Resize Model Explorer"
          />
          <ViewportHost activeView={activeView} projectId={projectId}>
            {children}
          </ViewportHost>
          <ResizeHandle
            orientation="vertical"
            value={rightWidth}
            min={220}
            max={460}
            onChange={(value) => setPanelSize("right", value)}
            label="Resize Inspector"
            reverse
          />
          <aside className={`dock-panel inspector-dock ${rightCollapsed ? "collapsed" : ""}`}>
            {rightCollapsed ? (
              <button
                className="collapsed-dock-button"
                onClick={() => useWorkspace.getState().togglePanel("right")}
                aria-label="Expand Inspector"
              >
                ‹
              </button>
            ) : (
              <InspectorPanel project={project} assessment={assessment} warnings={warnings} />
            )}
          </aside>
          <ResizeHandle
            orientation="horizontal"
            value={outputHeight}
            min={96}
            max={360}
            onChange={(value) => setPanelSize("output", value)}
            label="Resize Output panel"
            reverse
          />
          <section className={`dock-panel output-dock ${outputCollapsed ? "collapsed" : ""}`}>
            {outputCollapsed ? (
              <button
                className="collapsed-output-button"
                onClick={() => useWorkspace.getState().togglePanel("output")}
                aria-label="Expand Output"
              >
                Output ▴
              </button>
            ) : (
              <OutputPanel warnings={warnings} validation={validation} runs={runs} />
            )}
          </section>
        </div>
        <StatusBar
          projectId={projectId}
          scenarioName={scenarioName}
          stage={project?.latest_stage}
          activeView={activeView}
          sceneStatus={validation?.scene_status ?? "unavailable"}
          assessmentStatus={assessment?.design_status ?? "unavailable"}
          warningCount={warnings.length}
          analysisReady={
            validation?.scene_status === "validated" && validation?.engineering_status === "valid"
          }
        />
      </div>
      <DefinitionDialog project={project} assessment={assessment} />
    </CommandProvider>
  );
}
