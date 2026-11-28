export type SemanticStatus =
  | "valid"
  | "warning"
  | "error"
  | "unavailable"
  | "draft"
  | "calibrated"
  | "validated"
  | "preliminary";

export interface ProjectMetadata {
  project_id: string;
  project_name: string;
  junction_name: string;
  junction_type: string;
  driving_side: "left" | "right";
  active_scenario_id: string;
  status: string;
  source_type: string;
  updated_at_utc: string;
  methodology: string;
  latest_stage?: string | null;
  latest_warning_count: number;
}

export interface Scenario {
  scenario_id: string;
  scenario_name: string;
  description: string;
  assessment_run_id?: string | null;
  assessment_out_of_date: boolean;
  status: string;
}

export interface DemandRow {
  row_id: string;
  approach: string;
  lane_group?: string | null;
  movement: string;
  origin: string;
  destination: string;
  vehicle_class: string;
  vehicle_count: number;
  interval_index: number;
  interval_start_s: number;
  interval_duration_s: number;
  vehicles_per_h?: number | null;
  pcu_factor: number;
  pcu_per_h?: number | null;
  source: string;
  confidence?: number | null;
  correction_note: string;
  provenance: string;
}

export interface DemandDataset {
  demand_schema_version: string;
  scenario_id: string;
  revision: number;
  updated_at_utc: string;
  source_references: string[];
  rows: DemandRow[];
  warnings: string[];
}

export interface GeometryElement {
  element_id: string;
  kind: string;
  label: string;
  coordinate_system: "pixel" | "normalized_image";
  coordinates: number[][];
  properties: Record<string, string | number | boolean | null>;
}

export interface SceneDocument {
  scene_document_schema_version: string;
  scene_id: string;
  revision: number;
  status: string;
  reference_frame_source_id?: string | null;
  reference_frame_filename?: string | null;
  camera_geometry: GeometryElement[];
  engineering_geometry: Array<Record<string, unknown>>;
  validation_warnings: string[];
  updated_at_utc: string;
}

export interface PhaseTiming {
  phase_id: string;
  phase_order: number;
  effective_green_s: number;
  actual_phase_allocation_s: number;
  displayed_green_s: number;
  amber_s: number;
  all_red_s: number;
  startup_lost_time_s: number;
  intergreen_s: number;
  minimum_displayed_green_s: number;
  displayed_green_deficit_s: number;
  meets_minimum_displayed_green: boolean;
}

export interface AssessmentResponse {
  run_id: string;
  configuration_sha256: string;
  out_of_date: boolean;
  design_status: string;
  mathematical_validation_status: "pending_stage_8a";
  assessment: {
    status: string;
    design_status: string;
    sum_critical_flow_ratios: number;
    available_effective_green_s: number;
    maximum_degree_of_saturation: number;
    controlling_lane_group_id: string;
    warnings: Array<{ code: string; message: string; severity: string }>;
    assumptions: string[];
    lost_time: { total_lost_time_s: number };
    reserve_capacity: { reserve_capacity_percent: number | null };
    cycle_selection: {
      selected_cycle_s: number;
      optimum_cycle: { value_s: number | null };
      minimum_cycle: { value_s: number | null };
      practical_cycle: { value_s: number | null };
    };
    phase_timings: PhaseTiming[];
    timing_plan: {
      cycle_s: number;
      intervals: Array<{
        phase_id: string;
        signal_state: string;
        start_s: number;
        end_s: number;
        duration_s: number;
      }>;
      effective_green_sum_s: number;
      expected_effective_green_sum_s: number;
      effective_green_reconciled: boolean;
      controller_cycle_sum_s: number;
      controller_cycle_reconciled: boolean;
      minimum_displayed_greens_met: boolean;
      validation_status: string;
    };
    capacities: Array<{
      lane_group_id: string;
      demand_pcu_h: number;
      corrected_saturation_flow_pcu_h: number;
      capacity_pcu_h: number;
      degree_of_saturation: number;
      controlling: boolean;
    }>;
    demand: {
      total_demand_veh_h: number;
      total_demand_pcu_h: number;
      unresolved_demand_pcu_h: number;
      movements: Array<Record<string, unknown>>;
    };
    saturation_flows: Array<Record<string, unknown>>;
    flow_ratios: Array<Record<string, unknown>>;
    phase_critical_ratios: Array<Record<string, unknown>>;
  };
}
