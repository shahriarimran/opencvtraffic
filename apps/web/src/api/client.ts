import type {
  AssessmentResponse,
  DemandDataset,
  ProjectMetadata,
  SceneDocument,
} from "../types/domain";

export class ApiClientError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly correlationId: string,
    readonly remediation?: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    headers:
      init?.body instanceof FormData
        ? init.headers
        : { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as {
      error?: {
        code?: string;
        message?: string;
        correlation_id?: string;
        remediation?: string;
      };
    };
    throw new ApiClientError(
      payload.error?.message ?? `Request failed (${response.status})`,
      payload.error?.code ?? "request_failed",
      payload.error?.correlation_id ?? response.headers.get("X-Correlation-ID") ?? "unknown",
      payload.error?.remediation,
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  projects: () => request<{ items: ProjectMetadata[] }>("/projects").then((data) => data.items),
  runs: (projectId: string) =>
    request<Array<{ run_id: string; stage: string; status: string }>>(
      `/projects/${projectId}/runs`,
    ),
  stage6Statistics: (projectId: string, runId: string) =>
    request<Array<Record<string, string | number | boolean | null>>>(
      `/projects/${projectId}/runs/${runId}/statistics`,
    ),
  createProject: (payload: Record<string, unknown>) =>
    request<{ project: ProjectMetadata; scenarios: Array<{ scenario_id: string }> }>("/projects", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  project: (id: string) =>
    request<{
      project: ProjectMetadata;
      scenarios: Array<{
        scenario_id: string;
        scenario_name: string;
        assessment_out_of_date: boolean;
        status: string;
      }>;
    }>(`/projects/${id}`),
  demand: (projectId: string, scenarioId: string) =>
    request<DemandDataset>(`/projects/${projectId}/scenarios/${scenarioId}/demand`),
  saveDemand: (projectId: string, scenarioId: string, payload: DemandDataset) =>
    request<DemandDataset>(`/projects/${projectId}/scenarios/${scenarioId}/demand`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  importStage6: (projectId: string, scenarioId: string, runId: string) =>
    request<DemandDataset>(`/projects/${projectId}/scenarios/${scenarioId}/demand/import-stage6`, {
      method: "POST",
      body: JSON.stringify({ run_id: runId }),
    }),
  previewDemandImport: (
    projectId: string,
    scenarioId: string,
    kind: "csv" | "excel",
    sourceId: string,
    commit: boolean,
  ) =>
    request<{
      adapter_id: string;
      source_sha256: string;
      source_range: string;
      detected_headers: string[];
      mapping: Record<string, string>;
      rows: DemandDataset["rows"];
      warnings: string[];
      formula_cells: string[];
      committed: boolean;
    }>(`/projects/${projectId}/scenarios/${scenarioId}/demand/import-${kind}`, {
      method: "POST",
      body: JSON.stringify({ source_id: sourceId, commit }),
    }),
  scene: (projectId: string) => request<SceneDocument>(`/projects/${projectId}/scene`),
  saveScene: (projectId: string, payload: SceneDocument) =>
    request<SceneDocument>(`/projects/${projectId}/scene`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  validateScene: (projectId: string, promote = false) =>
    request<{
      analysis_ready: boolean;
      errors: string[];
      warnings: string[];
    }>(`/projects/${projectId}/scene/validate?promote=${promote}`, { method: "POST" }),
  engineering: (projectId: string, scenarioId: string) =>
    request<Record<string, unknown>>(`/projects/${projectId}/scenarios/${scenarioId}/engineering`),
  saveEngineering: (projectId: string, scenarioId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/projects/${projectId}/scenarios/${scenarioId}/engineering`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  assess: (projectId: string, scenarioId: string) =>
    request<AssessmentResponse>(`/projects/${projectId}/scenarios/${scenarioId}/assess`, {
      method: "POST",
    }),
  assessment: (projectId: string, scenarioId: string) =>
    request<AssessmentResponse>(`/projects/${projectId}/scenarios/${scenarioId}/assessment`),
  duplicateScenario: (projectId: string, scenarioId: string, scenarioName: string) =>
    request(`/projects/${projectId}/scenarios/${scenarioId}/duplicate`, {
      method: "POST",
      body: JSON.stringify({ scenario_name: scenarioName }),
    }),
  compare: (projectId: string, scenarioIds: string[]) =>
    request<{
      scenarios: Array<Record<string, string | number | null>>;
      differences_from_baseline: Record<string, Record<string, number | null>>;
    }>(`/projects/${projectId}/scenarios/compare`, {
      method: "POST",
      body: JSON.stringify({ scenario_ids: scenarioIds }),
    }),
  validation: (projectId: string) =>
    request<{
      scene_status: string;
      demand_status: string;
      engineering_status: string;
      mathematical_validation_status: string;
      manual_validation_status: string;
      warning_count: number;
      warnings: string[];
    }>(`/projects/${projectId}/validation`),
  reports: (projectId: string, scenarioId: string, formats: string[]) =>
    request<{ export_id: string; files: string[] }>(
      `/projects/${projectId}/scenarios/${scenarioId}/reports`,
      { method: "POST", body: JSON.stringify({ formats }) },
    ),
  upload: async (projectId: string, kind: "videos" | "csv" | "spreadsheets", file: File) => {
    const form = new FormData();
    form.set("file", file);
    return request<{ source_id: string; original_filename: string }>(
      `/projects/${projectId}/${kind}`,
      { method: "POST", body: form },
    );
  },
  extractFrame: (projectId: string, sourceId: string, frameIndex: number) =>
    request<{ source_id: string }>(`/projects/${projectId}/scene/frame`, {
      method: "POST",
      body: JSON.stringify({ source_id: sourceId, frame_index: frameIndex }),
    }),
  reportFile: (path: string) => path,
};
