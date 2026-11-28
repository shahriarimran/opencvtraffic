import { useState } from "react";

interface WizardValues {
  project_name: string;
  junction_name: string;
  description: string;
  analyst: string;
  driving_side: "left" | "right";
  roadway_context: "urban" | "rural";
  source_type: "manual" | "video" | "csv" | "excel" | "existing_artifacts";
  junction_type: string;
  initial_scenario_name: string;
}

export function ProjectWizard({ onCreate }: { onCreate: (values: WizardValues) => Promise<void> }) {
  const [step, setStep] = useState(1);
  const [values, setValues] = useState<WizardValues>({
    project_name: "",
    junction_name: "",
    description: "",
    analyst: "",
    driving_side: "left",
    roadway_context: "urban",
    source_type: "manual",
    junction_type: "four_leg_signalized",
    initial_scenario_name: "Base scenario",
  });
  const update = (key: keyof WizardValues, value: string) =>
    setValues((current) => ({ ...current, [key]: value }));
  return (
    <form
      className="wizard panel"
      onSubmit={(event) => {
        event.preventDefault();
        if (step < 7) setStep(step + 1);
        else void onCreate(values);
      }}
    >
      <div className="eyebrow">New project · step {step} of 7</div>
      {step === 1 && (
        <>
          <label>
            Project name
            <input
              required
              value={values.project_name}
              onChange={(event) => update("project_name", event.target.value)}
            />
          </label>
          <label>
            Junction name
            <input
              required
              value={values.junction_name}
              onChange={(event) => update("junction_name", event.target.value)}
            />
          </label>
          <label>
            Analyst
            <input
              value={values.analyst}
              onChange={(event) => update("analyst", event.target.value)}
            />
          </label>
        </>
      )}
      {step === 2 && (
        <fieldset>
          <legend>Input mode</legend>
          {(
            [
              ["manual", "Manual junction"],
              ["video", "Video-assisted MP4"],
              ["csv", "CSV"],
              ["excel", "Excel"],
              ["existing_artifacts", "Existing artifacts"],
            ] as const
          ).map(([value, label]) => (
            <label className="radio" key={value}>
              <input
                type="radio"
                name="source"
                value={value}
                checked={values.source_type === value}
                onChange={() => update("source_type", value)}
              />
              {label}
            </label>
          ))}
        </fieldset>
      )}
      {step === 3 && (
        <label>
          Driving side
          <select
            value={values.driving_side}
            onChange={(e) => update("driving_side", e.target.value)}
          >
            <option value="left">Left-hand traffic</option>
            <option value="right">Right-hand traffic</option>
          </select>
        </label>
      )}
      {step === 4 && (
        <label>
          Roadway context
          <select
            value={values.roadway_context}
            onChange={(e) => update("roadway_context", e.target.value)}
          >
            <option value="urban">Urban</option>
            <option value="rural">Rural</option>
          </select>
        </label>
      )}
      {step === 5 && (
        <label>
          Junction template
          <select
            value={values.junction_type}
            onChange={(e) => update("junction_type", e.target.value)}
          >
            <option value="four_leg_signalized">Four-leg signalized junction</option>
            <option value="three_leg_t">Three-leg T-junction</option>
            <option value="custom">Custom junction</option>
          </select>
        </label>
      )}
      {step === 6 && (
        <div className="notice info">
          <strong>Methodology</strong>
          <p>SEAA3842/SAB3843 pre-timed preliminary assessment.</p>
          <p>Roundabout assessment is unavailable in GUI v1.</p>
        </div>
      )}
      {step === 7 && (
        <label>
          Initial scenario name
          <input
            required
            value={values.initial_scenario_name}
            onChange={(e) => update("initial_scenario_name", e.target.value)}
          />
        </label>
      )}
      <div className="button-row">
        {step > 1 && (
          <button type="button" className="secondary" onClick={() => setStep(step - 1)}>
            Back
          </button>
        )}
        <button type="submit">{step === 7 ? "Create project" : "Continue"}</button>
      </div>
    </form>
  );
}
