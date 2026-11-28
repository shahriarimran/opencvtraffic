import { useState } from "react";
import type { DemandDataset } from "../types/domain";
import { StatusBadge } from "./StatusBadge";

interface LaneGroupConfig {
  id: string;
  approach_id: string;
  scene_lane_ids: string[];
  movement_allocations: Array<{ movement_definition_id: string; fraction: number }>;
  width_m: number;
  gradient_percent: number;
  lane_use: "mixed" | "through_only" | "exclusive_left" | "exclusive_right";
  base_saturation_flow_source: "course_width_table";
  width_table_policy: "exact";
  manual_base_saturation_flow_pcu_h: null;
  right_turn_factor: number;
  left_turn_factor: number;
  gradient_factor: number;
  turning_radius_factor: null;
  factor_source: string;
  allow_multiple_phases: boolean;
}

interface PhaseConfig {
  id: string;
  order: number;
  lane_group_ids: string[];
  amber_s: number;
  all_red_s: number;
  startup_lost_time_s: number;
  minimum_effective_green_s: number;
  minimum_displayed_green_s: number;
}

interface EngineeringConfig {
  schema_version: number;
  methodology: Record<string, string>;
  design_period: Record<string, string | number | boolean | null>;
  junction: {
    junction_id: string;
    junction_type: string;
    driving_side: "left" | "right";
    pedestrian_assessment_status: string;
    scene_references: {
      approach_ids: string[];
      lane_ids: string[];
      movement_definition_ids: string[];
    };
  };
  lane_groups: LaneGroupConfig[];
  phases: PhaseConfig[];
  cycle_selection: Record<string, string | number | boolean | null>;
  reserve_capacity: Record<string, number>;
  movement_checks: Record<string, string | number | boolean | null>;
  scenario: { scenario_id: string; description: string; demand_multiplier: number };
}

function explicitTwoPhaseDraft(
  demand: DemandDataset,
  scenarioId: string,
  drivingSide: "left" | "right",
): EngineeringConfig {
  const approaches = [...new Set(demand.rows.map((row) => row.approach))];
  const movements = [...new Set(demand.rows.map((row) => row.movement))];
  const laneGroups = approaches.map((approach): LaneGroupConfig => ({
    id: `${approach}_lane_group`,
    approach_id: approach,
    scene_lane_ids: [`${approach}_lane_1`],
    movement_allocations: movements
      .filter((movement) =>
        demand.rows.some((row) => row.approach === approach && row.movement === movement),
      )
      .map((movement) => ({ movement_definition_id: movement, fraction: 1 })),
    width_m: 3.5,
    gradient_percent: 0,
    lane_use: "mixed",
    base_saturation_flow_source: "course_width_table",
    width_table_policy: "exact",
    manual_base_saturation_flow_pcu_h: null,
    right_turn_factor: 1,
    left_turn_factor: 1,
    gradient_factor: 1,
    turning_radius_factor: null,
    factor_source: "configured_by_gui_user",
    allow_multiple_phases: false,
  }));
  return {
    schema_version: 1,
    methodology: {
      id: "seaa3842_pretimed",
      version: "1.0",
      course: "SEAA3842/SAB3843 Traffic Signal Control System",
      design_type: "pre_timed_signal",
      design_status: "preliminary",
    },
    design_period: {
      source_interval_duration_s: demand.rows[0]?.interval_duration_s ?? 900,
      selection_method: "peak_complete_interval",
      selected_interval_start_s: null,
      allow_partial_interval: false,
      demand_rate_basis: "equivalent_pcu_h",
    },
    junction: {
      junction_id: "manual_junction",
      junction_type: "four_leg_signalized",
      driving_side: drivingSide,
      pedestrian_assessment_status: "not_assessed",
      scene_references: {
        approach_ids: approaches,
        lane_ids: approaches.map((item) => `${item}_lane_1`),
        movement_definition_ids: movements,
      },
    },
    lane_groups: laneGroups,
    phases: [
      {
        id: "phase_1",
        order: 1,
        lane_group_ids: laneGroups.filter((_, index) => index % 2 === 0).map((item) => item.id),
        amber_s: 3,
        all_red_s: 2,
        startup_lost_time_s: 2,
        minimum_effective_green_s: 5,
        minimum_displayed_green_s: 4,
      },
      {
        id: "phase_2",
        order: 2,
        lane_group_ids: laneGroups.filter((_, index) => index % 2 === 1).map((item) => item.id),
        amber_s: 3,
        all_red_s: 2,
        startup_lost_time_s: 2,
        minimum_effective_green_s: 5,
        minimum_displayed_green_s: 4,
      },
    ],
    cycle_selection: {
      optimum_cycle_method: "webster_course_formula",
      minimum_cycle_s: null,
      practical_cycle_s: 60,
      maximum_cycle_s: 120,
      selected_cycle_s: 60,
      selection_policy: "explicitly_selected",
      rounding_increment_s: 5,
      green_rounding_increment_s: 0.1,
    },
    reserve_capacity: {
      practical_maximum_cycle_s: 120,
      practical_capacity_factor: 0.9,
      minimum_acceptable_reserve_capacity_percent: 0,
    },
    movement_checks: {
      require_all_demand_assigned_to_lane_group: true,
      require_all_lane_groups_assigned_to_phase: true,
      require_turning_demand_provision: true,
      substantial_turning_demand_fraction: 0.1,
      pedestrian_policy: "warn_if_not_assessed",
    },
    scenario: {
      scenario_id: scenarioId,
      description: "GUI configured manual scenario",
      demand_multiplier: 1,
    },
  };
}

export function LaneGroupEditor({
  demand,
  scenarioId,
  initial,
  drivingSide,
  onSave,
}: {
  demand: DemandDataset;
  scenarioId: string;
  initial: Record<string, unknown> | null;
  drivingSide: "left" | "right";
  onSave: (configuration: Record<string, unknown>) => Promise<void>;
}) {
  const [config, setConfig] = useState<EngineeringConfig | null>(
    initial as EngineeringConfig | null,
  );
  if (!config) {
    return (
      <div className="panel empty-state">
        <h2>Lane groups</h2>
        <p>
          No lane-group configuration exists. The system will not infer phases or lane use. Review
          demand, then explicitly create and edit a two-phase draft.
        </p>
        <button
          disabled={!demand.rows.length}
          onClick={() => setConfig(explicitTwoPhaseDraft(demand, scenarioId, drivingSide))}
        >
          Create explicit two-phase draft
        </button>
      </div>
    );
  }
  const updateLane = (id: string, key: keyof LaneGroupConfig, value: string | number) =>
    setConfig({
      ...config,
      lane_groups: config.lane_groups.map((lane) =>
        lane.id === id ? ({ ...lane, [key]: value } as LaneGroupConfig) : lane,
      ),
    });
  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">Explicit demand allocation</div>
          <h2>Lane-group editor</h2>
        </div>
        <button onClick={() => void onSave(config as unknown as Record<string, unknown>)}>
          Save engineering configuration
        </button>
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Lane group</th>
              <th>Approach</th>
              <th>Movements and fractions</th>
              <th>Width (m)</th>
              <th>Lane use</th>
              <th>FR</th>
              <th>FL</th>
              <th>FG</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {config.lane_groups.map((lane) => (
              <tr key={lane.id}>
                <td>{lane.id}</td>
                <td>{lane.approach_id}</td>
                <td>
                  {lane.movement_allocations.map((item) => (
                    <div key={item.movement_definition_id}>
                      {item.movement_definition_id}: {item.fraction.toFixed(2)}
                    </div>
                  ))}
                </td>
                <td>
                  <input
                    aria-label={`Width ${lane.id}`}
                    type="number"
                    min="3"
                    max="5.25"
                    step="0.25"
                    value={lane.width_m}
                    onChange={(event) => updateLane(lane.id, "width_m", Number(event.target.value))}
                  />
                </td>
                <td>
                  <select
                    value={lane.lane_use}
                    onChange={(event) => updateLane(lane.id, "lane_use", event.target.value)}
                  >
                    <option value="mixed">Mixed</option>
                    <option value="through_only">Through only</option>
                    <option value="exclusive_left">Exclusive left</option>
                    <option value="exclusive_right">Exclusive right</option>
                  </select>
                </td>
                <td>
                  <input
                    type="number"
                    step="0.01"
                    value={lane.right_turn_factor}
                    onChange={(event) =>
                      updateLane(lane.id, "right_turn_factor", Number(event.target.value))
                    }
                  />
                </td>
                <td>
                  <input
                    type="number"
                    step="0.01"
                    value={lane.left_turn_factor}
                    onChange={(event) =>
                      updateLane(lane.id, "left_turn_factor", Number(event.target.value))
                    }
                  />
                </td>
                <td>
                  <input
                    type="number"
                    step="0.01"
                    value={lane.gradient_factor}
                    onChange={(event) =>
                      updateLane(lane.id, "gradient_factor", Number(event.target.value))
                    }
                  />
                </td>
                <td>
                  <StatusBadge
                    status={lane.movement_allocations.length ? "valid" : "error"}
                    label={lane.movement_allocations.length ? "Assigned" : "Empty"}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function PhaseEditor({
  initial,
  onSave,
  onSelectPhase,
}: {
  initial: Record<string, unknown> | null;
  onSave: (configuration: Record<string, unknown>) => Promise<void>;
  onSelectPhase?: (phase: {
    id: string;
    order: number;
    lane_group_ids: string[];
    amber_s: number;
    all_red_s: number;
    startup_lost_time_s: number;
    minimum_effective_green_s: number;
    minimum_displayed_green_s: number;
  }) => void;
}) {
  const [config, setConfig] = useState<EngineeringConfig | null>(
    initial as EngineeringConfig | null,
  );
  const [active, setActive] = useState(0);
  if (!config) return <div className="empty-state">Configure lane groups before phases.</div>;
  const activePhase = config.phases[active];
  if (!activePhase) return null;
  const toggle = (laneGroupId: string) => {
    setConfig({
      ...config,
      phases: config.phases.map((phase, index) =>
        index === active
          ? {
              ...phase,
              lane_group_ids: phase.lane_group_ids.includes(laneGroupId)
                ? phase.lane_group_ids.filter((item) => item !== laneGroupId)
                : [...phase.lane_group_ids, laneGroupId],
            }
          : {
              ...phase,
              lane_group_ids: phase.lane_group_ids.filter((item) => item !== laneGroupId),
            },
      ),
    });
  };
  const updatePhase = (key: keyof PhaseConfig, value: number | string[]) =>
    setConfig({
      ...config,
      phases: config.phases.map((phase, index) =>
        index === active ? ({ ...phase, [key]: value } as PhaseConfig) : phase,
      ),
    });
  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">Two to four pre-timed phases</div>
          <h2>Phase designer</h2>
        </div>
        <button onClick={() => void onSave(config as unknown as Record<string, unknown>)}>
          Save phase plan
        </button>
      </div>
      <div className="phase-tabs" role="tablist">
        {config.phases.map((phase, index) => (
          <button
            key={phase.id}
            aria-selected={index === active}
            onClick={() => {
              setActive(index);
              onSelectPhase?.(phase);
            }}
          >
            {phase.order}. {phase.id}
          </button>
        ))}
        <button
          disabled={config.phases.length >= 4}
          onClick={() =>
            setConfig({
              ...config,
              phases: [
                ...config.phases,
                {
                  id: `phase_${config.phases.length + 1}`,
                  order: config.phases.length + 1,
                  lane_group_ids: [],
                  amber_s: 3,
                  all_red_s: 2,
                  startup_lost_time_s: 2,
                  minimum_effective_green_s: 5,
                  minimum_displayed_green_s: 4,
                },
              ],
            })
          }
        >
          Add phase
        </button>
      </div>
      <div className="phase-canvas panel">
        <h3>Assign lane-group movements to {activePhase.id}</h3>
        <p>Click a movement group to assign or remove it from the active phase.</p>
        <div className="movement-grid">
          {config.lane_groups.map((lane, index) => {
            const assigned = activePhase.lane_group_ids.includes(lane.id);
            return (
              <button
                key={lane.id}
                className={`movement-arrow phase-color-${active + 1}`}
                aria-pressed={assigned}
                onClick={() => toggle(lane.id)}
              >
                <span aria-hidden="true">
                  {index % 3 === 0 ? "↰" : index % 3 === 1 ? "↑" : "↱"}
                </span>
                {lane.id}
              </button>
            );
          })}
        </div>
        {!activePhase.lane_group_ids.length && (
          <div className="notice error">Empty phase — assign at least one lane group.</div>
        )}
        <div className="form-grid">
          {[
            ["amber_s", "Amber", 0],
            ["all_red_s", "All-red", 0],
            ["startup_lost_time_s", "Startup lost", 0],
            ["minimum_effective_green_s", "Minimum gN", 0.1],
            ["minimum_displayed_green_s", "Minimum KN", 0],
          ].map(([key, label, min]) => (
            <label key={key}>
              {label} (s)
              <input
                type="number"
                min={min}
                step="0.1"
                value={Number(activePhase[key as keyof PhaseConfig])}
                onChange={(event) =>
                  updatePhase(key as keyof PhaseConfig, Number(event.target.value))
                }
              />
            </label>
          ))}
          <label>
            Selected cycle C (s)
            <input
              type="number"
              min="1"
              value={Number(config.cycle_selection.selected_cycle_s)}
              onChange={(event) =>
                setConfig({
                  ...config,
                  cycle_selection: {
                    ...config.cycle_selection,
                    selected_cycle_s: Number(event.target.value),
                  },
                })
              }
            />
          </label>
        </div>
      </div>
      <div className="notice warning">
        Pedestrian assessment: {config.junction.pedestrian_assessment_status}. The engine returns an
        explicit warning; it does not infer clearance.
      </div>
    </section>
  );
}
