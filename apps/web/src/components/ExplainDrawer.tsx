import { useEffect } from "react";

export interface Explanation {
  title: string;
  formula: string;
  inputs: string[];
  unit: string;
  source: string;
  provenance: string;
  methodology: string;
  rounding: string;
  warning?: string;
}

export function ExplainDrawer({
  explanation,
  onClose,
}: {
  explanation: Explanation | null;
  onClose: () => void;
}) {
  useEffect(() => {
    if (!explanation) return;
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [explanation, onClose]);
  if (!explanation) return null;
  return (
    <aside className="drawer" aria-label="Calculation explanation">
      <button className="drawer-close" onClick={onClose} aria-label="Close explanation">
        ×
      </button>
      <div className="eyebrow">Calculation provenance</div>
      <h2>{explanation.title}</h2>
      <dl>
        <dt>Formula</dt>
        <dd>
          <code>{explanation.formula}</code>
        </dd>
        <dt>Inputs</dt>
        <dd>{explanation.inputs.join(", ")}</dd>
        <dt>Units</dt>
        <dd>{explanation.unit}</dd>
        <dt>Source</dt>
        <dd>{explanation.source}</dd>
        <dt>Provenance</dt>
        <dd>{explanation.provenance}</dd>
        <dt>Methodology</dt>
        <dd>{explanation.methodology}</dd>
        <dt>Rounding</dt>
        <dd>{explanation.rounding}</dd>
      </dl>
      {explanation.warning && <div className="notice warning">{explanation.warning}</div>}
    </aside>
  );
}
