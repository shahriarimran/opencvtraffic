import { useEffect, useMemo, useState } from "react";
import type { AssessmentResponse, SceneDocument } from "../types/domain";

const speeds = [0.5, 1, 2, 5];

export function DeterministicPlayback({
  assessment,
  scene,
}: {
  assessment: AssessmentResponse | null;
  scene: SceneDocument | null;
}) {
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [showLabels, setShowLabels] = useState(true);
  const [showRoutes, setShowRoutes] = useState(true);
  const cycle = assessment?.assessment.timing_plan.cycle_s ?? 60;
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    let previous = performance.now();
    const animate = (now: number) => {
      const delta = ((now - previous) / 1000) * speed;
      previous = now;
      setTime((value) => (value + delta) % cycle);
      frame = requestAnimationFrame(animate);
    };
    frame = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(frame);
  }, [playing, speed, cycle]);
  const active = assessment?.assessment.timing_plan.intervals.find(
    (item) => time >= item.start_s && time < item.end_s,
  );
  const routes = useMemo(
    () => scene?.camera_geometry.filter((item) => item.kind === "movement_connector") ?? [],
    [scene],
  );
  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">Visualization, not a traffic model</div>
          <h2>Deterministic scenario visualization</h2>
        </div>
        <div className="phase-readout">
          {active ? `${active.phase_id} · ${active.signal_state}` : "No canonical timing plan"}
        </div>
      </div>
      <div className="notice warning">
        No validated car-following, lane-changing, queue discharge, stochastic arrivals, delay,
        emissions, or gap acceptance is claimed.
      </div>
      <div className="playback-stage">
        <svg viewBox="0 0 800 480" role="img" aria-label="Deterministic vehicle playback">
          <rect width="800" height="480" fill="#14263a" />
          <path
            d="M0 210 H800 M0 270 H800 M370 0 V480 M430 0 V480"
            stroke="#8192a3"
            strokeWidth="3"
          />
          {showRoutes &&
            routes.map((route) => (
              <polyline
                key={route.element_id}
                points={route.coordinates.map((point) => point.join(",")).join(" ")}
                fill="none"
                stroke="#59c6e5"
                strokeDasharray="8 6"
                strokeWidth="3"
              />
            ))}
          {[0, 1, 2, 3, 4, 5].map((vehicle) => {
            const progress = ((time + vehicle * 8) % cycle) / cycle;
            const x = 40 + progress * 720;
            const stopped = active?.signal_state !== "displayed_green" && x > 330 && x < 430;
            return (
              <g
                key={vehicle}
                transform={`translate(${stopped ? 330 : x} ${220 + (vehicle % 2) * 38})`}
              >
                <rect
                  width="24"
                  height="13"
                  rx="3"
                  fill={vehicle % 3 === 0 ? "#ffbf47" : "#f4f7fa"}
                />
                {showLabels && (
                  <text y="-5" fill="#fff" fontSize="11">
                    V{vehicle + 1}
                  </text>
                )}
              </g>
            );
          })}
          <line x1="350" y1="190" x2="350" y2="290" stroke="#fff" strokeWidth="5" />
        </svg>
      </div>
      <div className="playback-controls">
        <button onClick={() => setPlaying(true)}>Play</button>
        <button className="secondary" onClick={() => setPlaying(false)}>
          Pause
        </button>
        <button
          className="secondary"
          onClick={() => {
            setPlaying(false);
            setTime(0);
          }}
        >
          Reset
        </button>
        {speeds.map((item) => (
          <button
            className={speed === item ? "" : "secondary"}
            key={item}
            onClick={() => setSpeed(item)}
          >
            {item}×
          </button>
        ))}
        <label className="radio">
          <input
            type="checkbox"
            checked={showLabels}
            onChange={(e) => setShowLabels(e.target.checked)}
          />
          Vehicle labels
        </label>
        <label className="radio">
          <input
            type="checkbox"
            checked={showRoutes}
            onChange={(e) => setShowRoutes(e.target.checked)}
          />
          Routes
        </label>
      </div>
      <label>
        Simulation time: {time.toFixed(1)} s
        <input
          type="range"
          min="0"
          max={cycle}
          step="0.1"
          value={time}
          onChange={(event) => setTime(Number(event.target.value))}
        />
      </label>
    </section>
  );
}
