import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { ProjectWizard } from "../components/ProjectWizard";
import { StatusBadge } from "../components/StatusBadge";
import { WorkbenchShell } from "../workbench/WorkbenchShell";

export function Dashboard() {
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [showWizard, setShowWizard] = useState(false);
  const startCenter = (
    <main id="main-content" className="dashboard">
      <header className="hero">
        <div>
          <div className="eyebrow">Local engineering workstation · 0.2.0a2</div>
          <h1>Junction analysis, from evidence to timing plan</h1>
          <p>
            Configure a manual junction, inspect video-derived demand, or reopen an immutable
            assessment. Stage 7 output remains preliminary while Stage 8A validation is pending.
          </p>
        </div>
        <StatusBadge status="preliminary" label="SEAA3842 preliminary" />
      </header>
      <section className="action-grid" aria-label="Start">
        <button onClick={() => setShowWizard(true)}>
          <strong>New Manual Junction</strong>
          <span>Geometry, demand, lane groups and phases</span>
        </button>
        <button onClick={() => setShowWizard(true)}>
          <strong>Analyze MP4</strong>
          <span>Upload, extract frame and calibrate scene</span>
        </button>
        <button onClick={() => setShowWizard(true)}>
          <strong>Import Excel / CSV</strong>
          <span>Preview a versioned mapping before commit</span>
        </button>
        <button
          className="secondary"
          onClick={() => document.querySelector("#recent")?.scrollIntoView()}
        >
          <strong>Open Existing Project</strong>
          <span>Review immutable runs and scenarios</span>
        </button>
      </section>
      {showWizard && (
        <ProjectWizard
          onCreate={async (values) => {
            const created = await api.createProject({
              ...values,
              methodology: "seaa3842_pretimed",
            });
            await queryClient.invalidateQueries({ queryKey: ["projects"] });
            navigate(
              `/projects/${created.project.project_id}/${values.source_type === "video" ? "video" : "geometry"}`,
            );
          }}
        />
      )}
      <section id="recent" className="section-block">
        <div className="page-heading">
          <div>
            <div className="eyebrow">Filesystem-backed and local</div>
            <h2>Recent projects</h2>
          </div>
          <span>{projects.data?.length ?? 0} projects</span>
        </div>
        <div className="project-grid">
          {projects.data?.map((project) => (
            <Link
              className="project-card"
              key={project.project_id}
              to={`/projects/${project.project_id}/geometry`}
            >
              <div className="project-card-top">
                <StatusBadge
                  status={project.status === "validated" ? "validated" : "draft"}
                  label={project.status}
                />
                <time>{new Date(project.updated_at_utc).toLocaleDateString()}</time>
              </div>
              <h3>{project.project_name}</h3>
              <p>{project.junction_name}</p>
              <dl>
                <div>
                  <dt>Template</dt>
                  <dd>{project.junction_type}</dd>
                </div>
                <div>
                  <dt>Source</dt>
                  <dd>{project.source_type}</dd>
                </div>
                <div>
                  <dt>Latest stage</dt>
                  <dd>{project.latest_stage ?? "Not run"}</dd>
                </div>
                <div>
                  <dt>Warnings</dt>
                  <dd>{project.latest_warning_count}</dd>
                </div>
              </dl>
            </Link>
          ))}
          {!projects.isLoading && !projects.data?.length && (
            <div className="empty-state">No projects yet. Create a local workspace above.</div>
          )}
        </div>
      </section>
      <section className="dashboard-footer">
        <div>
          <span>Validation status</span>
          <strong>Stage 8A pending</strong>
        </div>
        <div>
          <span>Methodology</span>
          <strong>SEAA3842 pre-timed v1.0</strong>
        </div>
        <div>
          <span>Privacy</span>
          <strong>Local files only</strong>
        </div>
      </section>
    </main>
  );
  return (
    <WorkbenchShell
      projectId=""
      activeView="geometry"
      commandEnabled={{
        "file.saveProject": false,
        "file.duplicateScenario": false,
        "file.importVideo": false,
        "file.importExcel": false,
        "file.importCsv": false,
        "file.exportReport": false,
        "file.projectSettings": false,
        "file.closeProject": false,
        "analyze.validate": false,
        "analyze.runFull": false,
        "analyze.runScene": false,
        "analyze.runEvents": false,
        "analyze.runAggregation": false,
        "analyze.runEngineering": false,
        "analyze.cancel": false,
        "validation.promoteScene": false,
        "validation.promoteAssessment": false,
      }}
      onCommand={(actionId) => {
        if (actionId === "newProject") setShowWizard(true);
        if (actionId === "openProject") document.querySelector("#recent")?.scrollIntoView();
      }}
    >
      {startCenter}
    </WorkbenchShell>
  );
}
