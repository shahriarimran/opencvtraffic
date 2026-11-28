import { useEffect, useState } from "react";
import { useWorkspace, type InspectorTab } from "../state/workspace";
import type { AssessmentResponse, ProjectMetadata } from "../types/domain";

const tabs: Array<[InspectorTab, string]> = [
  ["properties", "Properties"],
  ["selection", "Selection"],
  ["summary", "Summary"],
  ["warnings", "Warnings"],
  ["provenance", "Provenance"],
];

export function InspectorPanel({
  project,
  assessment,
  warnings,
}: {
  project?: ProjectMetadata;
  assessment?: AssessmentResponse | null;
  warnings: string[];
}) {
  const tab = useWorkspace((state) => state.inspectorTab);
  const setTab = useWorkspace((state) => state.setInspectorTab);
  const selected = useWorkspace((state) => state.selectedObjects[0]);
  const queuePatch = useWorkspace((state) => state.queueSelectionPatch);
  const addLog = useWorkspace((state) => state.addLog);
  const [label, setLabel] = useState("");
  const [approach, setApproach] = useState("");
  useEffect(() => {
    setLabel(selected?.label ?? "");
    setApproach(String(selected?.properties.approach_id ?? ""));
  }, [selected]);
  return (
    <div className="inspector-panel">
      <div className="panel-title">
        <strong>Inspector</strong>
        <button
          aria-label="Collapse Inspector"
          onClick={() => useWorkspace.getState().togglePanel("right")}
        >
          ›
        </button>
      </div>
      <div className="compact-tabs" role="tablist" aria-label="Inspector">
        {tabs.map(([id, name]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>
            {name}
          </button>
        ))}
      </div>
      <div className="inspector-body">
        {(tab === "properties" || tab === "selection") && selected && (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              queuePatch({ label, approach_id: approach || null });
              addLog({
                severity: "success",
                stage: "Model",
                message: `Updated ${selected.id}`,
                objectId: selected.id,
              });
            }}
          >
            <div className="property-heading">
              <span className={`tree-symbol kind-${selected.type}`} />
              <div>
                <strong>{selected.label}</strong>
                <small>{selected.type}</small>
              </div>
            </div>
            <label>
              ID
              <input value={selected.id} readOnly />
            </label>
            <label>
              Label
              <input value={label} onChange={(event) => setLabel(event.target.value)} />
            </label>
            <label>
              Approach reference
              <input
                value={approach}
                onChange={(event) => setApproach(event.target.value)}
                placeholder="Unassigned"
              />
            </label>
            {Object.entries(selected.properties)
              .filter(([key]) => key !== "approach_id")
              .map(([key, value]) => (
                <label key={key}>
                  {key.replaceAll("_", " ")}
                  <input value={String(value ?? "")} readOnly />
                </label>
              ))}
            <button type="submit">Apply properties</button>
          </form>
        )}
        {(tab === "properties" || tab === "selection") && !selected && (
          <div className="inspector-empty">
            <strong>No object selected</strong>
            <p>Select a tree node or an object in the viewport to edit its properties.</p>
          </div>
        )}
        {tab === "summary" && (
          <dl className="property-grid">
            <dt>Project</dt>
            <dd>{project?.project_name ?? "None"}</dd>
            <dt>Junction</dt>
            <dd>{project?.junction_name ?? "—"}</dd>
            <dt>Method</dt>
            <dd>{project?.methodology ?? "—"}</dd>
            <dt>Stage</dt>
            <dd>{project?.latest_stage ?? "Not run"}</dd>
            <dt>Run</dt>
            <dd>{assessment?.run_id ?? "Unavailable"}</dd>
            <dt>Design</dt>
            <dd>{assessment?.design_status ?? "Not assessed"}</dd>
            <dt>Math validation</dt>
            <dd>Stage 8A pending</dd>
          </dl>
        )}
        {tab === "warnings" &&
          (warnings.length ? (
            <ul className="warning-list">
              {warnings.map((item, index) => (
                <li key={`${index}-${item}`}>{item}</li>
              ))}
            </ul>
          ) : (
            <p>No current warnings.</p>
          ))}
        {tab === "provenance" && (
          <dl className="property-grid">
            <dt>Storage</dt>
            <dd>Local filesystem</dd>
            <dt>Calculation source</dt>
            <dd>Python engineering engine</dd>
            <dt>Configuration SHA</dt>
            <dd>{assessment?.configuration_sha256 ?? "Unavailable"}</dd>
            <dt>Certification</dt>
            <dd>Preliminary; not certified</dd>
          </dl>
        )}
      </div>
    </div>
  );
}
