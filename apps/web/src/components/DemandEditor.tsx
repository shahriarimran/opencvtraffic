import { useMemo, useState } from "react";
import type { DemandDataset, DemandRow } from "../types/domain";
import { StatusBadge } from "./StatusBadge";

const classes = ["car", "motorcycle", "bus", "truck", "other_vehicle"];

export function DemandEditor({
  initial,
  onSave,
  onUploadImport,
  onPreviewImport,
  onImportStage6,
  onRefresh,
}: {
  initial: DemandDataset;
  onSave: (dataset: DemandDataset) => Promise<void>;
  onUploadImport: (
    kind: "csv" | "excel",
    file: File,
  ) => Promise<{ source_id: string; original_filename: string }>;
  onPreviewImport: (
    kind: "csv" | "excel",
    sourceId: string,
    commit: boolean,
  ) => Promise<{
    adapter_id: string;
    source_range: string;
    detected_headers: string[];
    rows: DemandRow[];
    warnings: string[];
    formula_cells: string[];
    committed: boolean;
  }>;
  onImportStage6: (runId: string) => Promise<DemandDataset>;
  onRefresh: () => Promise<void>;
}) {
  const [dataset, setDataset] = useState(initial);
  const [growth, setGrowth] = useState(1);
  const [importSource, setImportSource] = useState<{
    kind: "csv" | "excel";
    sourceId: string;
    filename: string;
  } | null>(null);
  const [preview, setPreview] = useState<{
    adapter_id: string;
    source_range: string;
    detected_headers: string[];
    rows: DemandRow[];
    warnings: string[];
    formula_cells: string[];
    committed: boolean;
  } | null>(null);
  const [stage6RunId, setStage6RunId] = useState("");
  const [importBusy, setImportBusy] = useState(false);
  const totalVehicles = useMemo(
    () => dataset.rows.reduce((sum, row) => sum + row.vehicle_count, 0),
    [dataset.rows],
  );
  const update = (id: string, key: keyof DemandRow, value: string | number) =>
    setDataset((current) => ({
      ...current,
      rows: current.rows.map((row) => (row.row_id === id ? { ...row, [key]: value } : row)),
    }));
  const add = () => {
    const index = dataset.rows.length + 1;
    setDataset((current) => ({
      ...current,
      rows: [
        ...current.rows,
        {
          row_id: `manual-${Date.now()}-${index}`,
          approach: "north",
          lane_group: null,
          movement: "north_through",
          origin: "north",
          destination: "south",
          vehicle_class: "car",
          vehicle_count: 0,
          interval_index: 0,
          interval_start_s: 0,
          interval_duration_s: 900,
          vehicles_per_h: null,
          pcu_factor: 1,
          pcu_per_h: null,
          source: "manual",
          confidence: null,
          correction_note: "",
          provenance: "manually_entered",
        },
      ],
    }));
  };
  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">Counts remain distinct from PCU</div>
          <h2>Traffic demand</h2>
        </div>
        <div className="button-row">
          <button className="secondary" onClick={add}>
            Add row
          </button>
          <button onClick={() => void onSave(dataset)}>Save demand</button>
        </div>
      </div>
      <div className="metric-strip">
        <div>
          <span>Rows</span>
          <strong>{dataset.rows.length}</strong>
        </div>
        <div>
          <span>Vehicle count</span>
          <strong>{totalVehicles.toFixed(0)}</strong>
        </div>
        <div>
          <span>Source state</span>
          <StatusBadge status={dataset.rows.length ? "draft" : "unavailable"} />
        </div>
      </div>
      <details className="panel import-panel">
        <summary>Import CSV, Excel, or canonical Stage 6 demand</summary>
        <p>
          Imports are previewed before commit. Header mappings, source range, formulas, and warnings
          remain visible as provenance.
        </p>
        <div className="form-grid">
          <label>
            CSV or Excel source
            <input
              aria-label="Demand import file"
              type="file"
              accept=".csv,.xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (!file) return;
                const kind = file.name.toLowerCase().endsWith(".csv") ? "csv" : "excel";
                setImportBusy(true);
                void onUploadImport(kind, file)
                  .then((uploaded) => {
                    setImportSource({
                      kind,
                      sourceId: uploaded.source_id,
                      filename: uploaded.original_filename,
                    });
                    return onPreviewImport(kind, uploaded.source_id, false);
                  })
                  .then(setPreview)
                  .finally(() => setImportBusy(false));
              }}
            />
          </label>
          <label>
            Existing Stage 6 run ID
            <input
              value={stage6RunId}
              placeholder="stage6-…"
              onChange={(event) => setStage6RunId(event.target.value)}
            />
          </label>
        </div>
        <div className="button-row">
          <button
            className="secondary"
            disabled={!stage6RunId || importBusy}
            onClick={() => {
              setImportBusy(true);
              void onImportStage6(stage6RunId)
                .then((imported) => setDataset(imported))
                .then(onRefresh)
                .finally(() => setImportBusy(false));
            }}
          >
            Import canonical Stage 6
          </button>
          <button
            disabled={!importSource || !preview || importBusy}
            onClick={() => {
              if (!importSource) return;
              setImportBusy(true);
              void onPreviewImport(importSource.kind, importSource.sourceId, true)
                .then(setPreview)
                .then(onRefresh)
                .finally(() => setImportBusy(false));
            }}
          >
            Commit preview
          </button>
        </div>
        {importBusy && <p role="status">Reading import…</p>}
        {preview && (
          <div className="import-preview">
            <strong>
              {importSource?.filename} · {preview.adapter_id} · {preview.rows.length} rows
            </strong>
            <p>
              Range {preview.source_range}; headers: {preview.detected_headers.join(", ")}
            </p>
            {preview.formula_cells.length > 0 && (
              <p>Formula cells detected: {preview.formula_cells.join(", ")}</p>
            )}
            {[...preview.warnings].map((warning) => (
              <p className="notice warning" key={warning}>
                {warning}
              </p>
            ))}
            {preview.committed && <StatusBadge status="valid" label="Import committed" />}
          </div>
        )}
      </details>
      <div className="table-tools">
        <label>
          Growth factor
          <input
            type="number"
            min="0.01"
            step="0.01"
            value={growth}
            onChange={(event) => setGrowth(Number(event.target.value))}
          />
        </label>
        <button
          className="secondary"
          onClick={() =>
            setDataset((current) => ({
              ...current,
              rows: current.rows.map((row) => ({
                ...row,
                vehicle_count: row.vehicle_count * growth,
                vehicles_per_h: row.vehicles_per_h ? row.vehicles_per_h * growth : null,
                pcu_per_h: row.pcu_per_h ? row.pcu_per_h * growth : null,
                correction_note: `${row.correction_note} Growth factor ${growth}.`.trim(),
              })),
            }))
          }
        >
          Apply configured growth
        </button>
        <button className="secondary">Bulk paste</button>
        <button className="secondary">Copy interval</button>
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Approach</th>
              <th>Lane group</th>
              <th>Movement</th>
              <th>Vehicle class</th>
              <th>Count</th>
              <th>Duration (s)</th>
              <th>PCU factor</th>
              <th>veh/h</th>
              <th>PCU/h</th>
              <th>Source</th>
              <th>Correction note</th>
            </tr>
          </thead>
          <tbody>
            {dataset.rows.map((row) => (
              <tr key={row.row_id}>
                <td>
                  <input
                    value={row.approach}
                    onChange={(e) => update(row.row_id, "approach", e.target.value)}
                  />
                </td>
                <td>
                  <input
                    value={row.lane_group ?? ""}
                    onChange={(e) => update(row.row_id, "lane_group", e.target.value)}
                  />
                </td>
                <td>
                  <input
                    value={row.movement}
                    onChange={(e) => update(row.row_id, "movement", e.target.value)}
                  />
                </td>
                <td>
                  <select
                    value={row.vehicle_class}
                    onChange={(e) => update(row.row_id, "vehicle_class", e.target.value)}
                  >
                    {classes.map((item) => (
                      <option key={item}>{item}</option>
                    ))}
                  </select>
                </td>
                <td>
                  <input
                    aria-label={`Vehicle count ${row.row_id}`}
                    type="number"
                    min="0"
                    value={row.vehicle_count}
                    onChange={(e) => update(row.row_id, "vehicle_count", Number(e.target.value))}
                  />
                </td>
                <td>
                  <input
                    type="number"
                    min="1"
                    value={row.interval_duration_s}
                    onChange={(e) =>
                      update(row.row_id, "interval_duration_s", Number(e.target.value))
                    }
                  />
                </td>
                <td>
                  <input
                    type="number"
                    min="0.01"
                    step="0.05"
                    value={row.pcu_factor}
                    onChange={(e) => update(row.row_id, "pcu_factor", Number(e.target.value))}
                  />
                </td>
                <td>{row.vehicles_per_h ?? "Backend derives on save"}</td>
                <td>{row.pcu_per_h ?? "Backend derives on save"}</td>
                <td>{row.source}</td>
                <td>
                  <input
                    value={row.correction_note}
                    onChange={(e) => update(row.row_id, "correction_note", e.target.value)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!dataset.rows.length && (
        <div className="empty-state">Add rows, upload CSV/Excel, or import Stage 6 demand.</div>
      )}
    </section>
  );
}
