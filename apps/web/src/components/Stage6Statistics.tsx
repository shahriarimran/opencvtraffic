import { useMemo, useState } from "react";

type StatisticRow = Record<string, string | number | boolean | null>;

export function Stage6Statistics({
  runs,
  onLoad,
}: {
  runs: Array<{ run_id: string; stage: string }>;
  onLoad: (runId: string) => Promise<StatisticRow[]>;
}) {
  const stage6Runs = runs.filter((run) => run.stage === "traffic_aggregation");
  const [runId, setRunId] = useState(stage6Runs[0]?.run_id ?? "");
  const [rows, setRows] = useState<StatisticRow[]>([]);
  const [metric, setMetric] = useState("all");
  const [busy, setBusy] = useState(false);
  const metrics = useMemo(
    () => [...new Set(rows.map((row) => String(row.metric_name)))].sort(),
    [rows],
  );
  const filtered = rows.filter((row) => metric === "all" || row.metric_name === metric);
  const chartRows = filtered.slice(0, 12);
  const largestMean = Math.max(1, ...chartRows.map((row) => Math.abs(Number(row.mean ?? 0))));
  return (
    <details className="panel">
      <summary>Stage 6 statistics dashboard</summary>
      <p>
        Canonical backend summaries only. Physical-speed metrics remain unavailable without
        calibration.
      </p>
      <div className="table-tools">
        <label>
          Aggregation run
          <select value={runId} onChange={(event) => setRunId(event.target.value)}>
            <option value="">Select a Stage 6 run</option>
            {stage6Runs.map((run) => (
              <option key={run.run_id}>{run.run_id}</option>
            ))}
          </select>
        </label>
        <button
          className="secondary"
          disabled={!runId || busy}
          onClick={() => {
            setBusy(true);
            void onLoad(runId)
              .then(setRows)
              .finally(() => setBusy(false));
          }}
        >
          Load statistics
        </button>
        <label>
          Metric filter
          <select value={metric} onChange={(event) => setMetric(event.target.value)}>
            <option value="all">All metrics</option>
            {metrics.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
      </div>
      {!stage6Runs.length && (
        <div className="empty-state">
          No Stage 6 aggregation run is available. Run or import video aggregation first.
        </div>
      )}
      {chartRows.length > 0 && (
        <div className="statistics-bars" aria-label="Stage 6 mean-value chart">
          {chartRows.map((row, index) => (
            <div className="statistics-bar-row" key={`${String(row.metric_name)}-${index}`}>
              <span>{String(row.grouping_id ?? row.metric_name)}</span>
              <i
                aria-hidden="true"
                style={{ width: `${(Math.abs(Number(row.mean ?? 0)) / largestMean) * 100}%` }}
              />
              <strong>{row.mean == null ? "Unavailable" : Number(row.mean).toFixed(2)}</strong>
            </div>
          ))}
        </div>
      )}
      {filtered.length > 0 && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Metric</th>
                <th>Group</th>
                <th>Class</th>
                <th>n</th>
                <th>Mean</th>
                <th>Median</th>
                <th>Min</th>
                <th>Max</th>
                <th>SD</th>
                <th>IQR</th>
                <th>Unit</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((row, index) => (
                <tr key={`${String(row.metric_name)}-${String(row.grouping_id)}-${index}`}>
                  <th scope="row">{String(row.metric_name)}</th>
                  <td>{String(row.grouping_id ?? row.grouping_type ?? "all")}</td>
                  <td>{String(row.vehicle_class ?? "all")}</td>
                  <td>{String(row.sample_count)}</td>
                  <td>{String(row.mean ?? "Unavailable")}</td>
                  <td>{String(row.median ?? "Unavailable")}</td>
                  <td>{String(row.minimum ?? "Unavailable")}</td>
                  <td>{String(row.maximum ?? "Unavailable")}</td>
                  <td>{String(row.standard_deviation ?? "Unavailable")}</td>
                  <td>{String(row.interquartile_range ?? "Unavailable")}</td>
                  <td>{String(row.unit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  );
}
