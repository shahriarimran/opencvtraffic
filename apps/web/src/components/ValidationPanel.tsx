import { StatusBadge } from "./StatusBadge";

export function ValidationPanel({
  validation,
}: {
  validation: {
    scene_status: string;
    demand_status: string;
    engineering_status: string;
    mathematical_validation_status: string;
    manual_validation_status: string;
    warning_count: number;
    warnings: string[];
  };
}) {
  const rows = [
    ["Scene geometry", validation.scene_status],
    ["Movement demand", validation.demand_status],
    ["Engineering assessment", validation.engineering_status],
    ["Equation validation", validation.mathematical_validation_status],
    ["Manual validation", validation.manual_validation_status],
    ["Physical speed", "unavailable"],
  ];
  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">Validation is multidimensional</div>
          <h2>Validation and confidence</h2>
        </div>
        <StatusBadge
          status={validation.warning_count ? "warning" : "valid"}
          label={`${validation.warning_count} warnings`}
        />
      </div>
      <div className="validation-grid">
        {rows.map(([label, value]) => (
          <div className="panel" key={label}>
            <strong>{label}</strong>
            <StatusBadge
              status={
                value === "validated" || value === "configured"
                  ? "valid"
                  : value === "unavailable"
                    ? "unavailable"
                    : "warning"
              }
              label={value}
            />
            {label === "Physical speed" && (
              <p>World-coordinate calibration or physical length is required.</p>
            )}
          </div>
        ))}
      </div>
      <h3>Warnings</h3>
      <ul>
        {validation.warnings.map((warning) => (
          <li key={warning}>{warning}</li>
        ))}
      </ul>
      <div className="notice info">
        Detector/classification limitations, accepted crossings, rejected candidates, duplicates,
        incomplete movements, partial intervals, and PHF eligibility remain run-specific evidence;
        no single misleading “accuracy percentage” is produced.
      </div>
    </section>
  );
}
