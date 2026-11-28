import type { AssessmentResponse } from "../types/domain";
import { TimingDiagram } from "../components/TimingDiagram";

export function ResultsViewport({ result }: { result: AssessmentResponse }) {
  const capacities = result.assessment.capacities;
  return (
    <section className="results-viewport" aria-labelledby="results-viewport-title">
      <div className="page-heading">
        <div>
          <div className="eyebrow">Python engine output · immutable run</div>
          <h2 id="results-viewport-title">Engineering results</h2>
        </div>
        <div className={`result-verdict status-${result.design_status}`}>
          {result.design_status.replaceAll("_", " ")}
        </div>
      </div>
      <div className="result-summary-strip">
        <div>
          <span>Cycle</span>
          <strong>{result.assessment.cycle_selection.selected_cycle_s.toFixed(1)} s</strong>
        </div>
        <div>
          <span>Maximum x</span>
          <strong>{result.assessment.maximum_degree_of_saturation.toFixed(3)}</strong>
        </div>
        <div>
          <span>Controlling</span>
          <strong>{result.assessment.controlling_lane_group_id}</strong>
        </div>
        <div>
          <span>Reserve capacity</span>
          <strong>
            {result.assessment.reserve_capacity.reserve_capacity_percent?.toFixed(1) ?? "N/A"}%
          </strong>
        </div>
      </div>
      <div
        className="capacity-diagram"
        role="img"
        aria-label="Lane-group demand and capacity comparison"
      >
        {capacities.map((row) => {
          const width = Math.max(2, Math.min(100, row.degree_of_saturation * 75));
          const state =
            row.degree_of_saturation >= 1
              ? "error"
              : row.degree_of_saturation >= 0.9
                ? "warning"
                : "valid";
          return (
            <div className="capacity-row" key={row.lane_group_id}>
              <strong>{row.lane_group_id}</strong>
              <div className="capacity-track">
                <span className={`capacity-fill status-${state}`} style={{ width: `${width}%` }} />
                <i style={{ left: "75%" }} title="x = 1.0" />
              </div>
              <span>
                q {row.demand_pcu_h.toFixed(1)} / Q {row.capacity_pcu_h.toFixed(1)}
              </span>
              <b className={`status-${state}`}>x {row.degree_of_saturation.toFixed(3)}</b>
            </div>
          );
        })}
      </div>
      <div className="data-grid-shell">
        <table className="data-grid">
          <thead>
            <tr>
              <th>Phase</th>
              <th>gN effective green (s)</th>
              <th>GN actual allocation (s)</th>
              <th>KN displayed green (s)</th>
              <th>Amber (s)</th>
              <th>All-red (s)</th>
            </tr>
          </thead>
          <tbody>
            {result.assessment.phase_timings.map((phase) => (
              <tr key={phase.phase_id}>
                <th scope="row">{phase.phase_id}</th>
                <td>{phase.effective_green_s.toFixed(3)}</td>
                <td>{phase.actual_phase_allocation_s.toFixed(3)}</td>
                <td>{phase.displayed_green_s.toFixed(3)}</td>
                <td>{phase.amber_s.toFixed(3)}</td>
                <td>{phase.all_red_s.toFixed(3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <TimingDiagram plan={result.assessment.timing_plan} />
      <p className="result-footnote">
        Bars are a visual encoding of engine-returned q, Q, and x values. No engineering calculation
        is performed in the browser.
      </p>
    </section>
  );
}
