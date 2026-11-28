import { Link } from "react-router-dom";
import { useState } from "react";
import { useWorkspace, type WorkbenchSelection, type WorkbenchView } from "../state/workspace";
import type { ProjectMetadata, SceneDocument } from "../types/domain";

const viewLinks: Array<[WorkbenchView, string]> = [
  ["geometry", "Geometry"],
  ["video", "Video"],
  ["tracks", "Tracks"],
  ["events", "Events"],
  ["demand", "Demand"],
  ["lane-groups", "Lane Groups"],
  ["phases", "Phases"],
  ["analysis", "Analysis"],
  ["timing", "Signal Timing"],
  ["playback", "Playback"],
  ["tables", "Tables"],
  ["scenarios", "Scenarios"],
  ["validation", "Validation"],
  ["reports", "Reports"],
];

function TreeGroup({
  label,
  count,
  children,
  defaultOpen = true,
}: {
  label: string;
  count?: number;
  children: React.ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <li role="treeitem" aria-expanded={open}>
      <button className="tree-row tree-group" onClick={() => setOpen((value) => !value)}>
        <span aria-hidden="true">{open ? "▾" : "▸"}</span>
        <strong>{label}</strong>
        {count !== undefined && <span className="tree-count">{count}</span>}
      </button>
      {open && (
        <ul role="group" className="tree-children">
          {children}
        </ul>
      )}
    </li>
  );
}

function ObjectRow({ object, projectId }: { object: WorkbenchSelection; projectId: string }) {
  const selected = useWorkspace((state) =>
    state.selectedObjects.some((item) => item.id === object.id),
  );
  const setObjectSelection = useWorkspace((state) => state.setObjectSelection);
  return (
    <li role="treeitem" aria-selected={selected}>
      <Link
        className={`tree-row ${selected ? "selected" : ""}`}
        to={`/projects/${projectId}/geometry`}
        onClick={() => setObjectSelection([object])}
        title={`${object.type}: ${object.label}`}
      >
        <span className={`tree-symbol kind-${object.type}`} aria-hidden="true" />
        <span>{object.label}</span>
      </Link>
    </li>
  );
}

export function ModelExplorer({
  project,
  projectId,
  scene,
  scenarios,
  runs,
  activeView,
}: {
  project?: ProjectMetadata;
  projectId: string;
  scene?: SceneDocument | null;
  scenarios: Array<{
    scenario_id: string;
    scenario_name: string;
    assessment_out_of_date: boolean;
    status: string;
  }>;
  runs: Array<{ run_id: string; stage: string; status: string }>;
  activeView: WorkbenchView;
}) {
  const objects: WorkbenchSelection[] =
    scene?.camera_geometry.map((item) => ({
      id: item.element_id,
      type: item.kind,
      label: item.label,
      properties: item.properties,
    })) ?? [];
  const byKind = (pattern: RegExp) => objects.filter((item) => pattern.test(item.type));
  return (
    <div className="model-explorer">
      <div className="panel-title">
        <strong>Model Explorer</strong>
        <button
          aria-label="Collapse Model Explorer"
          onClick={() => useWorkspace.getState().togglePanel("left")}
        >
          ‹
        </button>
      </div>
      <div className="explorer-filter">
        <input aria-label="Filter model tree" placeholder="Filter model…" />
      </div>
      <nav aria-label="Project workspace" className="explorer-views">
        {viewLinks.map(([view, label]) => (
          <Link
            key={view}
            className={activeView === view ? "active" : ""}
            aria-current={activeView === view ? "page" : undefined}
            to={projectId ? `/projects/${projectId}/${view}` : "/"}
          >
            {label}
          </Link>
        ))}
      </nav>
      <ul className="model-tree" role="tree" aria-label="Project model">
        <TreeGroup label={project?.project_name ?? "No active project"}>
          <TreeGroup label="Sources" defaultOpen={false}>
            <li role="treeitem">
              <Link className="tree-row" to={projectId ? `/projects/${projectId}/video` : "/"}>
                Videos &amp; reference frames
              </Link>
            </li>
            <li role="treeitem">
              <Link className="tree-row" to={projectId ? `/projects/${projectId}/demand` : "/"}>
                Spreadsheets &amp; CSV files
              </Link>
            </li>
          </TreeGroup>
          <TreeGroup label="Geometry" count={objects.length}>
            {objects.map((item) => (
              <ObjectRow key={item.id} object={item} projectId={projectId} />
            ))}
            {!objects.length && <li className="tree-empty">No geometry objects</li>}
          </TreeGroup>
          <TreeGroup label="Approaches" count={byKind(/approach/).length}>
            {byKind(/approach/).map((item) => (
              <ObjectRow key={item.id} object={item} projectId={projectId} />
            ))}
          </TreeGroup>
          <TreeGroup
            label="Lanes &amp; zones"
            count={byKind(/lane|zone/).length}
            defaultOpen={false}
          >
            {byKind(/lane|zone/).map((item) => (
              <ObjectRow key={item.id} object={item} projectId={projectId} />
            ))}
          </TreeGroup>
          <TreeGroup label="Traffic Data" defaultOpen={false}>
            <li role="treeitem">
              <Link className="tree-row" to={projectId ? `/projects/${projectId}/demand` : "/"}>
                Vehicle classes &amp; PCU factors
              </Link>
            </li>
            <li role="treeitem">
              <Link className="tree-row" to={projectId ? `/projects/${projectId}/demand` : "/"}>
                Demand intervals &amp; corrections
              </Link>
            </li>
          </TreeGroup>
          <TreeGroup label="Signal Model" defaultOpen={false}>
            <li role="treeitem">
              <Link
                className="tree-row"
                to={projectId ? `/projects/${projectId}/lane-groups` : "/"}
              >
                Lane groups
              </Link>
            </li>
            <li role="treeitem">
              <Link className="tree-row" to={projectId ? `/projects/${projectId}/phases` : "/"}>
                Phases &amp; timing constraints
              </Link>
            </li>
          </TreeGroup>
          <TreeGroup
            label="Gates &amp; movements"
            count={byKind(/gate|connector/).length}
            defaultOpen={false}
          >
            {byKind(/gate|connector/).map((item) => (
              <ObjectRow key={item.id} object={item} projectId={projectId} />
            ))}
          </TreeGroup>
          <TreeGroup label="Scenarios" count={scenarios.length}>
            {scenarios.map((scenario) => (
              <li role="treeitem" key={scenario.scenario_id}>
                <Link className="tree-row" to={`/projects/${projectId}/scenarios`}>
                  <span className={`status-dot status-${scenario.status}`} />
                  <span>{scenario.scenario_name}</span>
                  {scenario.assessment_out_of_date && (
                    <span title="Assessment is out of date">↻</span>
                  )}
                </Link>
              </li>
            ))}
          </TreeGroup>
          <TreeGroup label="Runs &amp; reports" count={runs.length} defaultOpen={false}>
            {runs.slice(0, 20).map((run) => (
              <li role="treeitem" key={run.run_id}>
                <span className="tree-row">
                  <span className={`status-dot status-${run.status}`} />
                  <span>
                    {run.stage} · {run.run_id.slice(0, 8)}
                  </span>
                </span>
              </li>
            ))}
          </TreeGroup>
          <TreeGroup label="Validation &amp; Reports" defaultOpen={false}>
            <li role="treeitem">
              <Link className="tree-row" to={projectId ? `/projects/${projectId}/validation` : "/"}>
                Validation status
              </Link>
            </li>
            <li role="treeitem">
              <Link className="tree-row" to={projectId ? `/projects/${projectId}/reports` : "/"}>
                Report exports
              </Link>
            </li>
          </TreeGroup>
        </TreeGroup>
      </ul>
    </div>
  );
}
