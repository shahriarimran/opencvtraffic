import type { SemanticStatus } from "../types/domain";

export function StatusBadge({ status, label }: { status: SemanticStatus; label?: string }) {
  return (
    <span className={`status status-${status}`} role="status">
      <span aria-hidden="true">{status === "valid" || status === "validated" ? "✓" : "●"}</span>
      {label ?? status}
    </span>
  );
}
