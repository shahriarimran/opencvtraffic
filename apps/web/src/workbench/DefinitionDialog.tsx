import { useEffect, useRef } from "react";
import { useWorkspace } from "../state/workspace";
import type { AssessmentResponse, ProjectMetadata } from "../types/domain";
import { useWorkbenchCommands } from "./commands/CommandContext";

const copy: Record<string, { title: string; body: string }> = {
  "project-settings": {
    title: "Project Settings",
    body: "Project metadata and storage are managed by the local project record. Definition edits remain explicit and auditable.",
  },
  "vehicle-classes": {
    title: "Vehicle Classes",
    body: "Canonical vehicle classes and PCU factors are defined in versioned demand records. Open Traffic Demand to edit row-level factors.",
  },
  "engineering-assumptions": {
    title: "Engineering Assumptions",
    body: "All assessment assumptions are returned by the Python engine and retained with the immutable run output.",
  },
  "world-calibration": {
    title: "World Calibration",
    body: "Pixel geometry and physical engineering dimensions are separate domains. No physical measurement is inferred from image pixels.",
  },
  "analysis-options": {
    title: "Analysis Options",
    body: "Stage 7 uses the saved active scenario. Save demand, lane groups, phases, and timing constraints before running.",
  },
  methodology: {
    title: "Methodology",
    body: "SEAA3842 pre-timed preliminary assessment. The workbench does not claim certification or field implementation readiness.",
  },
  dictionary: {
    title: "Data Dictionary",
    body: "Definitions are stored in versioned JSON schemas. API/OpenAPI contracts remain the source for field names and types.",
  },
  "data-dictionary": {
    title: "Data Dictionary",
    body: "Definitions are stored in versioned JSON schemas. API/OpenAPI contracts remain the source for field names and types.",
  },
  limitations: {
    title: "Known Limitations",
    body: "Stage 8A mathematical validation is pending. Automatic video inference and assessment promotion are unavailable until their evidence gates exist.",
  },
  about: {
    title: "About Traffic Junction Workbench",
    body: "Local-first engineering analysis workbench, version 0.2.0a2.",
  },
};

export function DefinitionDialog({
  project,
  assessment,
}: {
  project?: ProjectMetadata;
  assessment?: AssessmentResponse | null;
}) {
  const id = useWorkspace((state) => state.openDialog);
  const close = useWorkspace((state) => state.setOpenDialog);
  const commands = useWorkbenchCommands();
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (id && !ref.current?.open) ref.current?.showModal();
    if (!id && ref.current?.open) ref.current.close();
  }, [id]);
  if (!id) return null;
  const content =
    id === "shortcuts"
      ? { title: "Keyboard Shortcuts", body: "" }
      : (copy[id] ?? {
          title: "Definition",
          body: "This definition is not available in the current project state.",
        });
  return (
    <dialog
      ref={ref}
      className="definition-dialog"
      aria-labelledby="definition-dialog-title"
      onCancel={() => close(null)}
      onClose={() => close(null)}
    >
      <div className="dialog-titlebar">
        <h2 id="definition-dialog-title">{content.title}</h2>
        <button aria-label="Close dialog" onClick={() => close(null)}>
          ×
        </button>
      </div>
      {content.body && <p>{content.body}</p>}
      {id === "project-settings" && (
        <form className="dialog-form">
          <label>
            Project name
            <input value={project?.project_name ?? ""} readOnly />
          </label>
          <label>
            Junction name
            <input value={project?.junction_name ?? ""} readOnly />
          </label>
          <label>
            Driving side
            <input value={project?.driving_side ?? ""} readOnly />
          </label>
          <label>
            Methodology
            <input value={project?.methodology ?? ""} readOnly />
          </label>
          <p>
            Project metadata is read-only in GUI v1.1 because the current API has no metadata-update
            contract.
          </p>
        </form>
      )}
      {id === "vehicle-classes" && (
        <table>
          <thead>
            <tr>
              <th>Canonical class</th>
              <th>Definition source</th>
            </tr>
          </thead>
          <tbody>
            {["car", "motorcycle", "bus", "truck"].map((name) => (
              <tr key={name}>
                <td>{name}</td>
                <td>Versioned demand configuration</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {id === "engineering-assumptions" &&
        (assessment ? (
          <ul>
            {assessment.assessment.assumptions.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        ) : (
          <p>No assessment assumptions are available. Run Stage 7 after completing definitions.</p>
        ))}
      {id === "shortcuts" && (
        <table>
          <thead>
            <tr>
              <th>Command</th>
              <th>Shortcut</th>
            </tr>
          </thead>
          <tbody>
            {commands
              .filter((command) => command.shortcut)
              .map((command) => (
                <tr key={command.id}>
                  <td>{command.label}</td>
                  <td>
                    <kbd>{command.shortcut}</kbd>
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      )}
      <div className="dialog-actions">
        <button className="secondary" onClick={() => close(null)}>
          Cancel
        </button>
        <button onClick={() => close(null)}>OK</button>
      </div>
    </dialog>
  );
}
