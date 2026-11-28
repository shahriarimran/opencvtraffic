import { useMemo, useState } from "react";
import type { AssessmentResponse, DemandDataset } from "../types/domain";

type Cell = string | number | boolean | null | undefined;
type Row = Record<string, Cell>;

function csvCell(value: Cell) {
  const text = String(value ?? "");
  return `"${text.replaceAll('"', '""')}"`;
}

export function TableViewer({
  demand,
  assessment,
}: {
  demand?: DemandDataset | null;
  assessment?: AssessmentResponse | null;
}) {
  const tables = useMemo<Record<string, Row[]>>(
    () => ({
      "Vehicle counts":
        demand?.rows.map((row) => ({
          row_id: row.row_id,
          approach: row.approach,
          movement: row.movement,
          class: row.vehicle_class,
          vehicles: row.vehicle_count,
          interval: row.interval_index,
          source: row.source,
        })) ?? [],
      "PCU demand":
        demand?.rows.map((row) => ({
          row_id: row.row_id,
          approach: row.approach,
          movement: row.movement,
          vehicles_per_h: row.vehicles_per_h,
          pcu_factor: row.pcu_factor,
          pcu_per_h: row.pcu_per_h,
          provenance: row.provenance,
        })) ?? [],
      "Lane capacities":
        assessment?.assessment.capacities.map((row) => ({
          lane_group: row.lane_group_id,
          demand_pcu_h: row.demand_pcu_h,
          saturation_flow_pcu_h: row.corrected_saturation_flow_pcu_h,
          capacity_pcu_h: row.capacity_pcu_h,
          degree_of_saturation: row.degree_of_saturation,
          controlling: row.controlling,
        })) ?? [],
      "Phase results":
        assessment?.assessment.phase_timings.map((row) => ({
          phase: row.phase_id,
          order: row.phase_order,
          effective_green_s: row.effective_green_s,
          displayed_green_s: row.displayed_green_s,
          amber_s: row.amber_s,
          all_red_s: row.all_red_s,
          minimum_green_met: row.meets_minimum_displayed_green,
        })) ?? [],
    }),
    [assessment, demand],
  );
  const [table, setTable] = useState("Vehicle counts");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<{ key: string; direction: 1 | -1 } | null>(null);
  const [page, setPage] = useState(0);
  const [hidden, setHidden] = useState<string[]>([]);
  const raw = tables[table] ?? [];
  const columns = Object.keys(raw[0] ?? {});
  const visibleColumns = columns.filter((column) => !hidden.includes(column));
  const rows = [...raw]
    .filter(
      (row) =>
        !search ||
        Object.values(row).some((value) =>
          String(value ?? "")
            .toLowerCase()
            .includes(search.toLowerCase()),
        ),
    )
    .sort((a, b) => {
      if (!sort) return 0;
      return (
        String(a[sort.key] ?? "").localeCompare(String(b[sort.key] ?? ""), undefined, {
          numeric: true,
        }) * sort.direction
      );
    });
  const pageSize = 50;
  const pageRows = rows.slice(page * pageSize, (page + 1) * pageSize);
  const csv = [
    visibleColumns.map(csvCell).join(","),
    ...rows.map((row) => visibleColumns.map((column) => csvCell(row[column])).join(",")),
  ].join("\n");
  return (
    <section className="table-viewer" aria-labelledby="table-viewer-title">
      <div className="page-heading">
        <div>
          <div className="eyebrow">Saved definitions and engine output</div>
          <h2 id="table-viewer-title">Table Viewer</h2>
        </div>
        <div className="button-row">
          <button className="secondary" onClick={() => void navigator.clipboard?.writeText(csv)}>
            Copy table
          </button>
          <button
            onClick={() => {
              const anchor = document.createElement("a");
              anchor.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
              anchor.download = `${table.toLowerCase().replaceAll(" ", "-")}.csv`;
              anchor.click();
              URL.revokeObjectURL(anchor.href);
            }}
          >
            Export CSV
          </button>
        </div>
      </div>
      <div className="table-controls">
        <label>
          Table
          <select
            value={table}
            onChange={(event) => {
              setTable(event.target.value);
              setPage(0);
            }}
          >
            {Object.keys(tables).map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <label>
          Search
          <input
            type="search"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(0);
            }}
          />
        </label>
        <details>
          <summary>Columns</summary>
          <div className="column-picker">
            {columns.map((column) => (
              <label key={column}>
                <input
                  type="checkbox"
                  checked={!hidden.includes(column)}
                  onChange={() =>
                    setHidden((items) =>
                      items.includes(column)
                        ? items.filter((item) => item !== column)
                        : [...items, column],
                    )
                  }
                />
                {column.replaceAll("_", " ")}
              </label>
            ))}
          </div>
        </details>
      </div>
      <div className="table-workspace">
        <aside className="table-categories" aria-label="Table categories">
          <strong>Categories</strong>
          {[
            "Input Definitions",
            "Traffic Demand",
            "Video Events",
            "Traffic Statistics",
            "Signal Design",
            "Validation Results",
            "Scenario Comparison",
          ].map((category) => (
            <button
              key={category}
              className={
                category ===
                (table.includes("capacity") || table.includes("Phase")
                  ? "Signal Design"
                  : "Traffic Demand")
                  ? "active"
                  : ""
              }
            >
              {category}
            </button>
          ))}
        </aside>
        <div className="data-grid-shell">
          <table className="data-grid">
            <thead>
              <tr>
                {visibleColumns.map((column) => (
                  <th key={column}>
                    <button
                      onClick={() =>
                        setSort((current) =>
                          current?.key === column
                            ? { key: column, direction: current.direction === 1 ? -1 : 1 }
                            : { key: column, direction: 1 },
                        )
                      }
                    >
                      {column.replaceAll("_", " ")}{" "}
                      {sort?.key === column ? (sort.direction === 1 ? "▲" : "▼") : ""}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {pageRows.map((row, index) => (
                <tr key={String(row.row_id ?? row.lane_group ?? row.phase ?? index)}>
                  {visibleColumns.map((column) => (
                    <td key={column}>{String(row[column] ?? "")}</td>
                  ))}
                </tr>
              ))}
              {!pageRows.length && (
                <tr>
                  <td colSpan={Math.max(1, visibleColumns.length)}>
                    No rows available for this table.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
      <div className="pagination">
        <span>
          {rows.length} rows · page {page + 1} of {Math.max(1, Math.ceil(rows.length / pageSize))}
        </span>
        <button
          className="secondary"
          disabled={page === 0}
          onClick={() => setPage((value) => value - 1)}
        >
          Previous
        </button>
        <button
          className="secondary"
          disabled={(page + 1) * pageSize >= rows.length}
          onClick={() => setPage((value) => value + 1)}
        >
          Next
        </button>
      </div>
    </section>
  );
}
