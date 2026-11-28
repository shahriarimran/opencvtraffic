import type { AssessmentResponse } from "../types/domain";
import { StatusBadge } from "./StatusBadge";

const stateLabels: Record<string, string> = {
  displayed_green: "Displayed green KN",
  amber: "Amber",
  all_red: "All-red",
};

export function TimingDiagram({ plan }: { plan: AssessmentResponse["assessment"]["timing_plan"] }) {
  const phases = [...new Set(plan.intervals.map((item) => item.phase_id))];
  return (
    <section className="panel timing-panel" aria-labelledby="timing-title">
      <div className="page-heading">
        <div>
          <div className="eyebrow">Canonical backend timing plan</div>
          <h3 id="timing-title">Signal timing diagram · C = {plan.cycle_s.toFixed(1)} s</h3>
        </div>
        <StatusBadge
          status={plan.validation_status === "valid" ? "valid" : "error"}
          label={plan.validation_status}
        />
      </div>
      <div className="timing-chart" aria-hidden="true">
        {phases.map((phase) => (
          <div className="timing-row" key={phase}>
            <strong>{phase}</strong>
            <div className="timing-track">
              {plan.intervals
                .filter((item) => item.phase_id === phase)
                .map((item) => (
                  <div
                    key={`${phase}-${item.start_s}`}
                    className={`timing-segment state-${item.signal_state}`}
                    style={{ width: `${(item.duration_s / plan.cycle_s) * 100}%` }}
                    title={`${stateLabels[item.signal_state] ?? item.signal_state}: ${item.duration_s.toFixed(2)} s`}
                  />
                ))}
            </div>
          </div>
        ))}
      </div>
      <div className="reconciliation-grid">
        <div>
          <strong>ΣgN = C − L</strong>
          <span>
            {plan.effective_green_sum_s.toFixed(3)} ={" "}
            {plan.expected_effective_green_sum_s.toFixed(3)} s
          </span>
          <StatusBadge status={plan.effective_green_reconciled ? "valid" : "error"} />
        </div>
        <div>
          <strong>Σ(KN + aN + RN) = C</strong>
          <span>
            {plan.controller_cycle_sum_s.toFixed(3)} = {plan.cycle_s.toFixed(3)} s
          </span>
          <StatusBadge status={plan.controller_cycle_reconciled ? "valid" : "error"} />
        </div>
        <div>
          <strong>KN ≥ Kmin,N</strong>
          <span>
            {plan.minimum_displayed_greens_met ? "All phases pass" : "One or more phases fail"}
          </span>
          <StatusBadge status={plan.minimum_displayed_greens_met ? "valid" : "error"} />
        </div>
      </div>
      <details>
        <summary>Accessible timing table</summary>
        <table>
          <thead>
            <tr>
              <th>Phase</th>
              <th>State</th>
              <th>Start (s)</th>
              <th>End (s)</th>
              <th>Duration (s)</th>
            </tr>
          </thead>
          <tbody>
            {plan.intervals.map((item) => (
              <tr key={`${item.phase_id}-${item.start_s}`}>
                <th scope="row">{item.phase_id}</th>
                <td>{stateLabels[item.signal_state] ?? item.signal_state}</td>
                <td>{item.start_s.toFixed(2)}</td>
                <td>{item.end_s.toFixed(2)}</td>
                <td>{item.duration_s.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}
