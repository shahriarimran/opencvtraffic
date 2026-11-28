import { useWorkspace, type OutputTab, type WorkbenchLogEntry } from "../state/workspace";

const tabs: Array<[OutputTab, string]> = [
  ["log", "Log"],
  ["warnings", "Warnings"],
  ["errors", "Errors"],
  ["jobs", "Jobs"],
  ["validation", "Validation"],
  ["selection", "Selection"],
];

export function OutputPanel({
  warnings,
  validation,
  runs,
}: {
  warnings: string[];
  validation?: {
    scene_status: string;
    demand_status: string;
    engineering_status: string;
    mathematical_validation_status: string;
  } | null;
  runs: Array<{ run_id: string; stage: string; status: string }>;
}) {
  const tab = useWorkspace((state) => state.outputTab);
  const setTab = useWorkspace((state) => state.setOutputTab);
  const logs = useWorkspace((state) => state.logs);
  const clear = useWorkspace((state) => state.clearLogs);
  const selected = useWorkspace((state) => state.selectedObjects);
  const setObjectSelection = useWorkspace((state) => state.setObjectSelection);
  const rows: WorkbenchLogEntry[] =
    tab === "warnings"
      ? [
          ...warnings.map((message, index) => ({
            id: `validation-warning-${index}`,
            timestamp: "—",
            severity: "warning" as const,
            stage: "Validation",
            message,
          })),
          ...logs.filter((item) => item.severity === "warning"),
        ]
      : tab === "errors"
        ? logs.filter((item) => item.severity === "error")
        : logs;
  return (
    <div className="output-panel">
      <div className="output-tabs" role="tablist" aria-label="Output">
        {tabs.map(([id, name]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>
            {name}
            {id === "warnings" && warnings.length > 0 && <span>{warnings.length}</span>}
          </button>
        ))}
        <span />
        <button className="text-button" onClick={clear}>
          Clear log
        </button>
        <button
          className="text-button"
          aria-label="Collapse Output"
          onClick={() => useWorkspace.getState().togglePanel("output")}
        >
          ▾
        </button>
      </div>
      <div className="output-body" role="tabpanel">
        {(tab === "log" || tab === "warnings" || tab === "errors") && (
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>Level</th>
                <th>Stage</th>
                <th>Message</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((entry) => (
                <tr
                  key={entry.id}
                  className={`severity-${entry.severity}`}
                  tabIndex={0}
                  title={entry.objectId ? "Double-click to focus related object" : undefined}
                  onDoubleClick={() => {
                    const related = selected.find((item) => item.id === entry.objectId);
                    if (related) setObjectSelection([related]);
                  }}
                >
                  <td>{entry.timestamp}</td>
                  <td>{entry.severity}</td>
                  <td>{entry.stage}</td>
                  <td>{entry.message}</td>
                </tr>
              ))}
              {!rows.length && (
                <tr>
                  <td colSpan={4}>No output messages.</td>
                </tr>
              )}
            </tbody>
          </table>
        )}
        {tab === "jobs" && (
          <table>
            <thead>
              <tr>
                <th>Run ID</th>
                <th>Stage</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.run_id}>
                  <td>{run.run_id}</td>
                  <td>{run.stage}</td>
                  <td>{run.status}</td>
                </tr>
              ))}
              {!runs.length && (
                <tr>
                  <td colSpan={3}>No runs for this project.</td>
                </tr>
              )}
            </tbody>
          </table>
        )}
        {tab === "validation" &&
          (validation ? (
            <dl className="output-validation">
              <dt>Scene</dt>
              <dd>{validation.scene_status}</dd>
              <dt>Demand</dt>
              <dd>{validation.demand_status}</dd>
              <dt>Engineering</dt>
              <dd>{validation.engineering_status}</dd>
              <dt>Mathematics</dt>
              <dd>{validation.mathematical_validation_status}</dd>
            </dl>
          ) : (
            <p>Validation has not loaded.</p>
          ))}
        {tab === "selection" &&
          (selected.length ? (
            <pre>{JSON.stringify(selected, null, 2)}</pre>
          ) : (
            <p>No selected model objects.</p>
          ))}
      </div>
    </div>
  );
}
