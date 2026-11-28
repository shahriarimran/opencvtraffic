import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

export type WorkbenchView =
  | "geometry"
  | "video"
  | "tracks"
  | "events"
  | "demand"
  | "lane-groups"
  | "phases"
  | "analysis"
  | "timing"
  | "playback"
  | "tables"
  | "scenarios"
  | "validation"
  | "reports";

export type OutputTab = "log" | "warnings" | "errors" | "jobs" | "validation" | "selection";
export type InspectorTab = "properties" | "selection" | "summary" | "warnings" | "provenance";

export interface WorkbenchSelection {
  id: string;
  type: string;
  label: string;
  properties: Record<string, string | number | boolean | null>;
}

export interface WorkbenchLogEntry {
  id: string;
  timestamp: string;
  severity: "info" | "warning" | "error" | "success";
  stage: string;
  message: string;
  objectId?: string;
  runId?: string;
}

interface WorkspaceState {
  projectId: string | null;
  scenarioId: string | null;
  activeView: WorkbenchView;
  activeTool: string;
  dirty: boolean;
  autosave: "saved" | "saving" | "unsaved" | "error";
  leftWidth: number;
  rightWidth: number;
  outputHeight: number;
  leftCollapsed: boolean;
  rightCollapsed: boolean;
  outputCollapsed: boolean;
  outputTab: OutputTab;
  inspectorTab: InspectorTab;
  selectedObjects: WorkbenchSelection[];
  pendingSelectionPatch: Record<string, string | number | boolean | null> | null;
  selectionPatchNonce: number;
  visibleLayers: Record<string, boolean>;
  logs: WorkbenchLogEntry[];
  openDialog: string | null;
  setSelection: (projectId: string, scenarioId: string) => void;
  setActiveView: (view: WorkbenchView) => void;
  setActiveTool: (tool: string) => void;
  setDirty: (dirty: boolean) => void;
  setAutosave: (autosave: WorkspaceState["autosave"]) => void;
  setPanelSize: (panel: "left" | "right" | "output", size: number) => void;
  togglePanel: (panel: "left" | "right" | "output") => void;
  setOutputTab: (tab: OutputTab) => void;
  setInspectorTab: (tab: InspectorTab) => void;
  setObjectSelection: (objects: WorkbenchSelection[]) => void;
  clearObjectSelection: () => void;
  queueSelectionPatch: (patch: Record<string, string | number | boolean | null>) => void;
  consumeSelectionPatch: () => void;
  toggleLayer: (layer: string) => void;
  addLog: (entry: Omit<WorkbenchLogEntry, "id" | "timestamp">) => void;
  clearLogs: () => void;
  setOpenDialog: (dialog: string | null) => void;
}

const sessionStorageAdapter = createJSONStorage(() => sessionStorage);

export const useWorkspace = create<WorkspaceState>()(
  persist(
    (set) => ({
      projectId: null,
      scenarioId: null,
      activeView: "geometry",
      activeTool: "select",
      dirty: false,
      autosave: "saved",
      leftWidth: 238,
      rightWidth: 284,
      outputHeight: 168,
      leftCollapsed: false,
      rightCollapsed: false,
      outputCollapsed: false,
      outputTab: "log",
      inspectorTab: "properties",
      selectedObjects: [],
      pendingSelectionPatch: null,
      selectionPatchNonce: 0,
      visibleLayers: {
        labels: true,
        grid: false,
        zones: true,
        gates: true,
        tracks: true,
        events: true,
        dimensions: false,
      },
      logs: [],
      openDialog: null,
      setSelection: (projectId, scenarioId) => set({ projectId, scenarioId }),
      setActiveView: (activeView) => set({ activeView }),
      setActiveTool: (activeTool) => set({ activeTool }),
      setDirty: (dirty) => set({ dirty, autosave: dirty ? "unsaved" : "saved" }),
      setAutosave: (autosave) => set({ autosave }),
      setPanelSize: (panel, size) =>
        set(
          panel === "left"
            ? { leftWidth: Math.max(180, Math.min(420, size)) }
            : panel === "right"
              ? { rightWidth: Math.max(220, Math.min(460, size)) }
              : { outputHeight: Math.max(96, Math.min(360, size)) },
        ),
      togglePanel: (panel) =>
        set((state) =>
          panel === "left"
            ? { leftCollapsed: !state.leftCollapsed }
            : panel === "right"
              ? { rightCollapsed: !state.rightCollapsed }
              : { outputCollapsed: !state.outputCollapsed },
        ),
      setOutputTab: (outputTab) => set({ outputTab, outputCollapsed: false }),
      setInspectorTab: (inspectorTab) => set({ inspectorTab, rightCollapsed: false }),
      setObjectSelection: (selectedObjects) => set({ selectedObjects }),
      clearObjectSelection: () => set({ selectedObjects: [] }),
      queueSelectionPatch: (pendingSelectionPatch) =>
        set((state) => ({
          pendingSelectionPatch,
          selectionPatchNonce: state.selectionPatchNonce + 1,
        })),
      consumeSelectionPatch: () => set({ pendingSelectionPatch: null }),
      toggleLayer: (layer) =>
        set((state) => ({
          visibleLayers: {
            ...state.visibleLayers,
            [layer]: !(state.visibleLayers[layer] ?? false),
          },
        })),
      addLog: (entry) =>
        set((state) => ({
          logs: [
            ...state.logs.slice(-199),
            {
              ...entry,
              id: `${Date.now()}-${Math.random().toString(16).slice(2)}`,
              timestamp: new Date().toLocaleTimeString([], { hour12: false }),
            },
          ],
        })),
      clearLogs: () => set({ logs: [] }),
      setOpenDialog: (openDialog) => set({ openDialog }),
    }),
    {
      name: "traffic-junction-workbench-session",
      storage: sessionStorageAdapter,
      partialize: (state) => ({
        activeView: state.activeView,
        leftWidth: state.leftWidth,
        rightWidth: state.rightWidth,
        outputHeight: state.outputHeight,
        leftCollapsed: state.leftCollapsed,
        rightCollapsed: state.rightCollapsed,
        outputCollapsed: state.outputCollapsed,
        visibleLayers: state.visibleLayers,
      }),
    },
  ),
);
