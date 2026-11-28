const steps = [
  "Project",
  "Geometry",
  "Demand",
  "Lane Groups",
  "Phases",
  "Analyze",
  "Review",
  "Compare",
  "Export",
];

export function WorkflowStepper({ current }: { current: string }) {
  const active = Math.max(
    0,
    steps.findIndex((step) => step.toLowerCase() === current.toLowerCase()),
  );
  return (
    <ol className="workflow" aria-label="Analysis workflow">
      {steps.map((step, index) => (
        <li
          key={step}
          className={index <= active ? "complete" : ""}
          aria-current={index === active}
        >
          <span>{index + 1}</span>
          {step}
        </li>
      ))}
    </ol>
  );
}
