import { useEffect, useMemo } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { ApiClientError, api } from "../api/client";
import { DemandEditor } from "../components/DemandEditor";
import { DeterministicPlayback } from "../components/DeterministicPlayback";
import { LaneGroupEditor, PhaseEditor } from "../components/EngineeringEditors";
import { GeometryEditor } from "../components/GeometryEditor";
import { ReportsPanel } from "../components/ReportsPanel";
import { ScenarioComparison } from "../components/ScenarioComparison";
import { Stage6Statistics } from "../components/Stage6Statistics";
import { TimingDiagram } from "../components/TimingDiagram";
import { ValidationPanel } from "../components/ValidationPanel";
import { VideoWorkflow } from "../components/VideoWorkflow";
import { useWorkspace, type WorkbenchView } from "../state/workspace";
import type { DemandDataset, GeometryElement, SceneDocument } from "../types/domain";
import { ResultsViewport } from "../workbench/ResultsViewport";
import { TableViewer } from "../workbench/TableViewer";
import { WorkbenchShell } from "../workbench/WorkbenchShell";

function EmptyAnalysis({ onRun, pending }: { onRun: () => void; pending: boolean }) {
  return (
    <div className="empty-state panel">
      <h2>Run preliminary Stage 7 assessment</h2>
      <p>
        The Python engine is the only calculation source. Save demand, lane groups, and phases
        before analysis.
      </p>
      <button disabled={pending} onClick={onRun}>
        {pending ? "Running…" : "Run Stage 7"}
      </button>
    </div>
  );
}

export function Workspace() {
  const { projectId = "", section = "geometry" } = useParams();
  const activeView = section as WorkbenchView;
  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.project(projectId),
  });
  const scenarioId =
    useWorkspace((state) => state.scenarioId) ??
    projectQuery.data?.project.active_scenario_id ??
    "";
  const setSelection = useWorkspace((state) => state.setSelection);
  const dirty = useWorkspace((state) => state.dirty);
  const setDirty = useWorkspace((state) => state.setDirty);
  const setAutosave = useWorkspace((state) => state.setAutosave);
  const activeTool = useWorkspace((state) => state.activeTool);
  const selectedObjects = useWorkspace((state) => state.selectedObjects);
  const setObjectSelection = useWorkspace((state) => state.setObjectSelection);
  const pendingSelectionPatch = useWorkspace((state) => state.pendingSelectionPatch);
  const selectionPatchNonce = useWorkspace((state) => state.selectionPatchNonce);
  const consumeSelectionPatch = useWorkspace((state) => state.consumeSelectionPatch);
  const visibleLayers = useWorkspace((state) => state.visibleLayers);
  const addLog = useWorkspace((state) => state.addLog);
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  useEffect(() => {
    if (projectQuery.data?.project.active_scenario_id) {
      setSelection(projectId, projectQuery.data.project.active_scenario_id);
    }
  }, [projectId, projectQuery.data?.project.active_scenario_id, setSelection]);
  useEffect(() => {
    const beforeUnload = (event: BeforeUnloadEvent) => {
      if (!dirty) return;
      event.preventDefault();
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => window.removeEventListener("beforeunload", beforeUnload);
  }, [dirty]);

  const demand = useQuery({
    queryKey: ["demand", projectId, scenarioId],
    queryFn: () => api.demand(projectId, scenarioId),
    enabled: Boolean(scenarioId),
  });
  const engineering = useQuery({
    queryKey: ["engineering", projectId, scenarioId],
    queryFn: () => api.engineering(projectId, scenarioId),
    enabled: Boolean(scenarioId),
    retry: false,
  });
  const scene = useQuery({
    queryKey: ["scene", projectId],
    queryFn: () => api.scene(projectId),
    retry: false,
  });
  const assessment = useQuery({
    queryKey: ["assessment", projectId, scenarioId],
    queryFn: () => api.assessment(projectId, scenarioId),
    enabled: Boolean(scenarioId),
    retry: false,
  });
  const validation = useQuery({
    queryKey: ["validation", projectId],
    queryFn: () => api.validation(projectId),
  });
  const runs = useQuery({
    queryKey: ["runs", projectId],
    queryFn: () => api.runs(projectId),
  });
  const saveDemand = useMutation({
    mutationFn: (dataset: DemandDataset) => api.saveDemand(projectId, scenarioId, dataset),
    onMutate: () => setAutosave("saving"),
    onSuccess: async () => {
      setDirty(false);
      setAutosave("saved");
      addLog({
        severity: "success",
        stage: "Demand",
        message: "Demand saved; prior assessment is now out of date.",
      });
      await queryClient.invalidateQueries({ queryKey: ["demand", projectId, scenarioId] });
      await queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    },
    onError: () => setAutosave("error"),
  });
  const saveEngineering = useMutation({
    mutationFn: (configuration: Record<string, unknown>) =>
      api.saveEngineering(projectId, scenarioId, configuration),
    onSuccess: async () => {
      setDirty(false);
      addLog({
        severity: "success",
        stage: "Definitions",
        message: "Engineering configuration saved; prior assessment may be stale.",
      });
      await queryClient.invalidateQueries({ queryKey: ["engineering", projectId, scenarioId] });
      await queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    },
  });
  const runAssessment = useMutation({
    mutationFn: () => api.assess(projectId, scenarioId),
    onMutate: () =>
      addLog({
        severity: "info",
        stage: "Stage 7",
        message: "Engineering assessment started.",
      }),
    onSuccess: async () => {
      addLog({
        severity: "success",
        stage: "Stage 7",
        message: "Engineering assessment completed.",
      });
      await queryClient.invalidateQueries({ queryKey: ["assessment", projectId, scenarioId] });
      await queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      navigate(`/projects/${projectId}/analysis`);
    },
    onError: (error) =>
      addLog({
        severity: "error",
        stage: "Stage 7",
        message: error instanceof Error ? error.message : "Engineering assessment failed.",
      }),
  });
  const emptyScene: SceneDocument = useMemo(
    () => ({
      scene_document_schema_version: "1.0.0",
      scene_id: `scene-${projectId}`,
      revision: 1,
      status: "draft",
      reference_frame_source_id: null,
      reference_frame_filename: null,
      camera_geometry: [],
      engineering_geometry: [],
      validation_warnings: [],
      updated_at_utc: new Date().toISOString(),
    }),
    [projectId],
  );
  const project = projectQuery.data?.project;
  const scenarios = projectQuery.data?.scenarios ?? [];
  const renderContent = () => {
    if (!project || !scenarioId) return <div className="loading">Loading project…</div>;
    if (section === "geometry")
      return (
        <GeometryEditor
          key={scene.data?.revision ?? "empty"}
          initial={scene.data ?? emptyScene}
          externalTool={activeTool}
          externalSelectionId={selectedObjects[0]?.id ?? null}
          pendingPatch={
            pendingSelectionPatch
              ? { nonce: selectionPatchNonce, values: pendingSelectionPatch }
              : null
          }
          visibleLayers={visibleLayers}
          onSelectionChange={(element: GeometryElement | null) =>
            setObjectSelection(
              element
                ? [
                    {
                      id: element.element_id,
                      type: element.kind,
                      label: element.label,
                      properties: element.properties,
                    },
                  ]
                : [],
            )
          }
          onPatchConsumed={consumeSelectionPatch}
          onDirty={() => setDirty(true)}
          onSave={async (document) => {
            setAutosave("saving");
            await api.saveScene(projectId, document);
            setDirty(false);
            setAutosave("saved");
            addLog({
              severity: "success",
              stage: "Scene",
              message: `Geometry revision ${document.revision} saved`,
            });
            await queryClient.invalidateQueries({ queryKey: ["scene", projectId] });
            await queryClient.invalidateQueries({ queryKey: ["validation", projectId] });
          }}
          onValidate={async () => {
            const result = await api.validateScene(projectId, true);
            await queryClient.invalidateQueries({ queryKey: ["scene", projectId] });
            await queryClient.invalidateQueries({ queryKey: ["validation", projectId] });
            return result;
          }}
        />
      );
    if (section === "video")
      return (
        <VideoWorkflow
          onUpload={(file) => api.upload(projectId, "videos", file)}
          onExtract={(sourceId, frameIndex) => api.extractFrame(projectId, sourceId, frameIndex)}
          onFrameReady={async (sourceId) => {
            await api.saveScene(projectId, {
              ...(scene.data ?? emptyScene),
              reference_frame_source_id: sourceId,
            });
            addLog({ severity: "success", stage: "Scene", message: "Reference frame selected" });
            await queryClient.invalidateQueries({ queryKey: ["scene", projectId] });
          }}
          contentUrl={(sourceId) => `/api/v1/projects/${projectId}/sources/${sourceId}/content`}
          visibleLayers={visibleLayers}
        />
      );
    if (section === "tracks" || section === "events")
      return (
        <div className="artifact-inspector panel">
          <div className="eyebrow">Saved run artifacts only</div>
          <h2>{section === "tracks" ? "Track inspection" : "Event inspection"}</h2>
          <p>
            Select a completed Stage 4/5 run in Model Explorer. Automatic inference is never started
            merely by opening this view.
          </p>
          <div className="notice info">
            No compatible artifact selected. Run the relevant pipeline stage explicitly from
            Analyze.
          </div>
        </div>
      );
    if (section === "demand")
      return demand.data ? (
        <>
          <DemandEditor
            key={demand.data.revision}
            initial={demand.data}
            onSave={async (dataset) => {
              setDirty(true);
              await saveDemand.mutateAsync(dataset);
            }}
            onUploadImport={(kind, file) =>
              api.upload(projectId, kind === "csv" ? "csv" : "spreadsheets", file)
            }
            onPreviewImport={(kind, sourceId, commit) =>
              api.previewDemandImport(projectId, scenarioId, kind, sourceId, commit)
            }
            onImportStage6={(runId) => api.importStage6(projectId, scenarioId, runId)}
            onRefresh={async () => {
              await queryClient.invalidateQueries({
                queryKey: ["demand", projectId, scenarioId],
              });
              await queryClient.invalidateQueries({ queryKey: ["project", projectId] });
            }}
          />
          <Stage6Statistics
            runs={runs.data ?? []}
            onLoad={(runId) => api.stage6Statistics(projectId, runId)}
          />
        </>
      ) : (
        <div className="loading">Loading demand…</div>
      );
    if (section === "lane-groups")
      return demand.data ? (
        <LaneGroupEditor
          demand={demand.data}
          scenarioId={scenarioId}
          initial={engineering.data ?? null}
          drivingSide={project.driving_side}
          onSave={(configuration) =>
            saveEngineering.mutateAsync(configuration).then(() => undefined)
          }
        />
      ) : null;
    if (section === "phases")
      return (
        <PhaseEditor
          initial={engineering.data ?? null}
          onSelectPhase={(phase) =>
            setObjectSelection([
              {
                id: phase.id,
                type: "signal_phase",
                label: phase.id,
                properties: {
                  order: phase.order,
                  served_lane_groups: phase.lane_group_ids.join(", "),
                  amber_s: phase.amber_s,
                  all_red_s: phase.all_red_s,
                  startup_lost_time_s: phase.startup_lost_time_s,
                  minimum_effective_green_s: phase.minimum_effective_green_s,
                  minimum_displayed_green_s: phase.minimum_displayed_green_s,
                },
              },
            ])
          }
          onSave={(configuration) =>
            saveEngineering.mutateAsync(configuration).then(() => undefined)
          }
        />
      );
    if (section === "analysis")
      return assessment.data ? (
        <>
          <div className="button-row analysis-run">
            <button disabled={runAssessment.isPending} onClick={() => runAssessment.mutate()}>
              Rerun Stage 7
            </button>
            <span>Run ID: {assessment.data.run_id}</span>
            <span>Config SHA: {assessment.data.configuration_sha256.slice(0, 12)}…</span>
          </div>
          <ResultsViewport result={assessment.data} />
        </>
      ) : (
        <EmptyAnalysis pending={runAssessment.isPending} onRun={() => runAssessment.mutate()} />
      );
    if (section === "timing")
      return assessment.data ? (
        <TimingDiagram plan={assessment.data.assessment.timing_plan} />
      ) : (
        <div className="empty-state panel">
          <h2>Signal timing unavailable</h2>
          <p>Run Stage 7 to generate a deterministic timing plan.</p>
        </div>
      );
    if (section === "playback")
      return (
        <DeterministicPlayback assessment={assessment.data ?? null} scene={scene.data ?? null} />
      );
    if (section === "scenarios")
      return (
        <ScenarioComparison
          scenarios={scenarios.map((item) => ({ ...item, description: "" }))}
          onDuplicate={async (id, name) => {
            await api.duplicateScenario(projectId, id, name);
            await queryClient.invalidateQueries({ queryKey: ["project", projectId] });
          }}
          onCompare={(ids) => api.compare(projectId, ids)}
        />
      );
    if (section === "validation")
      return validation.data ? (
        <ValidationPanel validation={validation.data} />
      ) : validation.error ? (
        <div className="empty-state panel">
          <h2>Validation unavailable</h2>
          <p>Complete demand, lane groups, phases, and engineering assumptions.</p>
          <details>
            <summary>Technical detail</summary>
            <p>{validation.error instanceof Error ? validation.error.message : "Unavailable"}</p>
          </details>
        </div>
      ) : (
        <div className="loading">Loading validation…</div>
      );
    if (section === "reports")
      return <ReportsPanel onGenerate={(formats) => api.reports(projectId, scenarioId, formats)} />;
    if (section === "tables")
      return <TableViewer demand={demand.data} assessment={assessment.data} />;
    return null;
  };
  const queryError = [
    projectQuery.error,
    demand.error,
    runAssessment.error,
    saveDemand.error,
    saveEngineering.error,
  ].find(Boolean);
  const activeScenario = scenarios.find((item) => item.scenario_id === scenarioId);
  return (
    <WorkbenchShell
      projectId={projectId}
      project={project}
      activeView={activeView}
      scenarioName={activeScenario?.scenario_name ?? ""}
      scene={scene.data}
      scenarios={scenarios}
      runs={runs.data ?? []}
      assessment={assessment.data}
      validation={validation.data}
      commandEnabled={{
        "analyze.cancel": false,
        "validation.promoteAssessment": false,
        "analyze.runScene": false,
        "analyze.runEvents": false,
        "analyze.runAggregation": false,
      }}
      onCommand={(actionId) => {
        if (actionId === "newProject" || actionId === "openProject") navigate("/");
        else if (actionId === "runEngineering" || actionId === "runFull") runAssessment.mutate();
        else if (actionId === "promoteScene") {
          void api.validateScene(projectId, true).then(async (result) => {
            addLog({
              severity: result.analysis_ready ? "success" : "warning",
              stage: "Validation",
              message: result.analysis_ready ? "Scene promoted" : "Scene promotion blocked",
            });
            await queryClient.invalidateQueries({ queryKey: ["validation", projectId] });
            await queryClient.invalidateQueries({ queryKey: ["scene", projectId] });
          });
        }
      }}
    >
      <main id="main-content">
        {queryError &&
          !(queryError instanceof ApiClientError && queryError.code === "resource_not_found") && (
            <div className="notice error" role="alert">
              <strong>Could not complete the request.</strong>
              <p>{queryError instanceof Error ? queryError.message : "Unknown error"}</p>
              {queryError instanceof ApiClientError && (
                <details>
                  <summary>Technical details</summary>
                  <p>
                    {queryError.code} · correlation {queryError.correlationId}
                  </p>
                  <p>{queryError.remediation}</p>
                </details>
              )}
            </div>
          )}
        {renderContent()}
      </main>
    </WorkbenchShell>
  );
}
