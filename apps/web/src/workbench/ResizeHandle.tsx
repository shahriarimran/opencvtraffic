import type { KeyboardEvent, PointerEvent } from "react";

export function ResizeHandle({
  orientation,
  value,
  min,
  max,
  onChange,
  label,
  reverse = false,
}: {
  orientation: "horizontal" | "vertical";
  value: number;
  min: number;
  max: number;
  onChange: (value: number) => void;
  label: string;
  reverse?: boolean;
}) {
  const start = (event: PointerEvent<HTMLDivElement>) => {
    event.currentTarget.setPointerCapture(event.pointerId);
    const origin = orientation === "vertical" ? event.clientX : event.clientY;
    const initial = value;
    const move = (next: globalThis.PointerEvent) => {
      const position = orientation === "vertical" ? next.clientX : next.clientY;
      const delta = (position - origin) * (reverse ? -1 : 1);
      onChange(Math.max(min, Math.min(max, initial + delta)));
    };
    const finish = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", finish);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", finish);
  };
  const key = (event: KeyboardEvent<HTMLDivElement>) => {
    const decrement =
      (orientation === "vertical" && event.key === "ArrowLeft") ||
      (orientation === "horizontal" && event.key === "ArrowUp");
    const increment =
      (orientation === "vertical" && event.key === "ArrowRight") ||
      (orientation === "horizontal" && event.key === "ArrowDown");
    if (!decrement && !increment) return;
    event.preventDefault();
    const delta = (increment ? 12 : -12) * (reverse ? -1 : 1);
    onChange(Math.max(min, Math.min(max, value + delta)));
  };
  return (
    <div
      className={`resize-handle resize-${orientation}`}
      role="separator"
      aria-label={label}
      aria-orientation={orientation}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={Math.round(value)}
      tabIndex={0}
      onPointerDown={start}
      onKeyDown={key}
    />
  );
}
