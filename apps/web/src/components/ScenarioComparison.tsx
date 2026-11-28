import { useState } from "react";
import type { Scenario } from "../types/domain";

export function ScenarioComparison({
  scenarios,
  onDuplicate,
  onCompare,
}: {
  scenarios: Scenario[];
  onDuplicate: (scenarioId: string, name: string) => Promise<void>;
  onCompare: (scenarioIds: string[]) => Promise<{
    scenarios: Array<Record<string, string | number | null>>;
    differences_from_baseline: Record<string, Record<string, number | null>>;
  }>;
}) {
  const [selected, setSelected] = useState<string[]>(
    scenarios.map((item) => item.scenario_id).slice(0, 2),
  );
  const [comparison, setComparison] = useState<Awaited<ReturnType<typeof onCompare>> | null>(null);
  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">No automatic optimum declaration</div>
          <h2>Scenario comparison</h2>
        </div>
        <button
          disabled={selected.length < 2}
          onClick={() => void onCompare(selected).then(setComparison)}
        >
          Compare selected
        </button>
      </div>
      <div className="scenario-grid">
        {scenarios.map((scenario) => (
          <article className="panel" key={scenario.scenario_id}>
            <label className="radio">
              <input
                type="checkbox"
                checked={selected.includes(scenario.scenario_id)}
                onChange={(event) =>
                  setSelected((current) =>
                    event.target.checked
                      ? [...current, scenario.scenario_id]
                      : current.filter((item) => item !== scenario.scenario_id),
                  )
                }
              />
              <strong>{scenario.scenario_name}</strong>
            </label>
            <p>{scenario.status}</p>
            <button
              className="secondary"
              onClick={() =>
                void onDuplicate(scenario.scenario_id, `${scenario.scenario_name} alternative`)
              }
            >
              Duplicate scenario
            </button>
          </article>
        ))}
      </div>
      {comparison && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Scenario</th>
                <th>PCU demand</th>
                <th>Y</th>
                <th>L (s)</th>
                <th>Reserve (%)</th>
                <th>Co (s)</th>
                <th>C (s)</th>
                <th>Max x</th>
                <th>Warnings</th>
              </tr>
            </thead>
            <tbody>
              {comparison.scenarios.map((item) => (
                <tr key={String(item.scenario_id)}>
                  <th scope="row">{item.scenario_name}</th>
                  <td>{item.pcu_demand}</td>
                  <td>{item.sum_critical_flow_ratios}</td>
                  <td>{item.total_lost_time_s}</td>
                  <td>{item.reserve_capacity_percent ?? "Unavailable"}</td>
                  <td>{item.optimum_cycle_s ?? "Unavailable"}</td>
                  <td>{item.selected_cycle_s}</td>
                  <td>{item.maximum_degree_of_saturation}</td>
                  <td>{item.warning_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
