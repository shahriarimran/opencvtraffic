import { useState } from "react";
import type { AssessmentResponse } from "../types/domain";
import { ExplainDrawer, type Explanation } from "./ExplainDrawer";
import { StatusBadge } from "./StatusBadge";
import { TimingDiagram } from "./TimingDiagram";

export function ResultsWorkspace({ result }: { result: AssessmentResponse }) {
  const [explanation, setExplanation] = useState<Explanation | null>(null);
  const assessment = result.assessment;
  const explain = (title: string, formula: string, inputs: string[], unit = "dimensionless") =>
    setExplanation({
      title,
      formula,
      inputs,
      unit,
      source: "Canonical Python Stage 7 output",
      provenance: "calculated",
      methodology: "seaa3842_pretimed / engineering schema 2.0.0",
      rounding: "Backend-configured deterministic rounding",
    });
  const rows = [
    ["Total Y", assessment.sum_critical_flow_ratios, "Y = Σ phase-critical yi"],
    ["Lost time L", `${assessment.lost_time.total_lost_time_s} s`, "L = ΣRN + ΣlN"],
    [
      "Reserve capacity",
      assessment.reserve_capacity.reserve_capacity_percent === null
        ? "Unavailable"
        : `${assessment.reserve_capacity.reserve_capacity_percent.toFixed(1)} %`,
      "RC = (Yprac − Y) / Y × 100",
    ],
    [
      "Optimum cycle Co",
      assessment.cycle_selection.optimum_cycle.value_s === null
        ? "Unavailable"
        : `${assessment.cycle_selection.optimum_cycle.value_s} s`,
      "Co = (1.5L + 5) / (1 − Y)",
    ],
    [
      "Selected cycle C",
      `${assessment.cycle_selection.selected_cycle_s} s`,
      "Configured selection policy",
    ],
    ["Maximum degree of saturation", assessment.maximum_degree_of_saturation, "xi = qi / Qi"],
  ] as const;
  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">Course calculation order · backend authoritative</div>
          <h2>Engineering results</h2>
        </div>
        <StatusBadge
          status={assessment.status === "infeasible" ? "error" : "preliminary"}
          label={assessment.status}
        />
      </div>
      {result.out_of_date && (
        <div className="notice warning">
          Inputs changed after this run. Assessment is out of date.
        </div>
      )}
      <div className="notice warning">
        Preliminary — Stage 8A mathematical validation remains pending. This is not certified design
        approval.
      </div>
      <div className="result-grid">
        {rows.map(([label, value, formula]) => (
          <article className="result-card" key={label}>
            <span>{label}</span>
            <strong>{value}</strong>
            <button
              className="text-button"
              onClick={() => explain(label, formula, [String(value)])}
            >
              Explain
            </button>
          </article>
        ))}
      </div>
      <h3>gN, GN, KN and phase constraints</h3>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Phase</th>
              <th>gN effective (s)</th>
              <th>GN actual allocation (s)</th>
              <th>KN displayed (s)</th>
              <th>Amber (s)</th>
              <th>All-red (s)</th>
              <th>Kmin (s)</th>
              <th>Constraint</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            {assessment.phase_timings.map((timing) => (
              <tr key={timing.phase_id}>
                <th scope="row">{timing.phase_id}</th>
                <td>{timing.effective_green_s.toFixed(2)}</td>
                <td>{timing.actual_phase_allocation_s.toFixed(2)}</td>
                <td>{timing.displayed_green_s.toFixed(2)}</td>
                <td>{timing.amber_s.toFixed(2)}</td>
                <td>{timing.all_red_s.toFixed(2)}</td>
                <td>{timing.minimum_displayed_green_s.toFixed(2)}</td>
                <td>
                  <StatusBadge
                    status={timing.meets_minimum_displayed_green ? "valid" : "error"}
                    label={timing.meets_minimum_displayed_green ? "Pass" : "Deficit"}
                  />
                </td>
                <td>
                  <button
                    className="text-button"
                    onClick={() =>
                      explain(
                        `${timing.phase_id} timing`,
                        "GN = gN + lN + RN; KN = GN − aN − RN",
                        [
                          `gN=${timing.effective_green_s}s`,
                          `lN=${timing.startup_lost_time_s}s`,
                          `RN=${timing.all_red_s}s`,
                          `aN=${timing.amber_s}s`,
                        ],
                        "seconds",
                      )
                    }
                  >
                    Explain
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <TimingDiagram plan={assessment.timing_plan} />
      <h3>Lane-group capacity</h3>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Lane group</th>
              <th>Demand (PCU/h)</th>
              <th>Saturation flow (PCU/h)</th>
              <th>Capacity (PCU/h)</th>
              <th>x</th>
              <th>Control</th>
            </tr>
          </thead>
          <tbody>
            {assessment.capacities.map((row) => (
              <tr key={row.lane_group_id}>
                <th scope="row">{row.lane_group_id}</th>
                <td>{row.demand_pcu_h.toFixed(1)}</td>
                <td>{row.corrected_saturation_flow_pcu_h.toFixed(1)}</td>
                <td>{row.capacity_pcu_h.toFixed(1)}</td>
                <td>{row.degree_of_saturation.toFixed(3)}</td>
                <td>{row.controlling ? "Controlling" : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <section className="panel">
        <h3>Warnings and assumptions</h3>
        <ul>
          {assessment.warnings.map((item) => (
            <li key={item.code}>
              <strong>{item.code}:</strong> {item.message}
            </li>
          ))}
        </ul>
        <ul>
          {assessment.assumptions.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </section>
      <ExplainDrawer explanation={explanation} onClose={() => setExplanation(null)} />
    </section>
  );
}
