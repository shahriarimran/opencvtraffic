import { StatusBadge } from "./StatusBadge";

export function JobProgress({
  status,
  progress,
  message,
  onCancel,
}: {
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  progress: number;
  message: string;
  onCancel: () => void;
}) {
  return (
    <div className="job-progress" aria-live="polite">
      <StatusBadge
        status={
          status === "succeeded"
            ? "valid"
            : status === "failed"
              ? "error"
              : status === "cancelled"
                ? "warning"
                : "draft"
        }
        label={status}
      />
      <progress max="1" value={progress}>
        {Math.round(progress * 100)}%
      </progress>
      <span>{message}</span>
      {(status === "queued" || status === "running") && (
        <button className="secondary" onClick={onCancel}>
          Cancel
        </button>
      )}
    </div>
  );
}
