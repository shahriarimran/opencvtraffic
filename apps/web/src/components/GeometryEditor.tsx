import { useEffect, useMemo, useState } from "react";
import { Circle, Layer, Line, Stage, Text } from "react-konva";
import type { GeometryElement, SceneDocument } from "../types/domain";

const tools = [
  "select",
  "window",
  "pan",
  "approach_polygon",
  "lane_polygon",
  "entry_zone",
  "junction_zone",
  "exit_zone",
  "exclusion_zone",
  "gate",
  "movement_connector",
  "direction_vector",
] as const;

export function GeometryEditor({
  initial,
  onSave,
  onValidate,
  externalTool,
  externalSelectionId,
  pendingPatch,
  visibleLayers,
  onSelectionChange,
  onPatchConsumed,
  onDirty,
}: {
  initial: SceneDocument;
  onSave: (scene: SceneDocument) => Promise<void>;
  onValidate: () => Promise<{
    analysis_ready: boolean;
    errors: string[];
    warnings: string[];
  }>;
  externalTool?: string;
  externalSelectionId?: string | null;
  pendingPatch?: { nonce: number; values: Record<string, string | number | boolean | null> } | null;
  visibleLayers?: Record<string, boolean>;
  onSelectionChange?: (element: GeometryElement | null) => void;
  onPatchConsumed?: () => void;
  onDirty?: () => void;
}) {
  const [scene, setScene] = useState(initial);
  const [history, setHistory] = useState<GeometryElement[][]>([]);
  const [future, setFuture] = useState<GeometryElement[][]>([]);
  const [tool, setTool] = useState<(typeof tools)[number]>("select");
  const [selected, setSelected] = useState<string | null>(null);
  const [tab, setTab] = useState<"camera" | "engineering">("camera");
  const [zoom, setZoom] = useState(1);
  const [clean, setClean] = useState(false);
  const [validation, setValidation] = useState<{
    analysis_ready: boolean;
    errors: string[];
    warnings: string[];
  } | null>(null);
  const selectedElement = useMemo(
    () => scene.camera_geometry.find((item) => item.element_id === selected),
    [scene.camera_geometry, selected],
  );
  const selectedApproachId =
    typeof selectedElement?.properties.approach_id === "string"
      ? selectedElement.properties.approach_id
      : "";
  const approachIds = scene.camera_geometry
    .filter((item) => item.kind === "approach_polygon")
    .map((item) => item.element_id);
  useEffect(() => {
    if (externalTool && tools.includes(externalTool as (typeof tools)[number])) {
      setTool(externalTool as (typeof tools)[number]);
    }
  }, [externalTool]);
  useEffect(() => {
    if (externalSelectionId !== undefined) setSelected(externalSelectionId);
  }, [externalSelectionId]);
  useEffect(() => {
    if (!pendingPatch || !selected) return;
    setHistory((items) => [...items, scene.camera_geometry]);
    setScene((current) => ({
      ...current,
      camera_geometry: current.camera_geometry.map((item) =>
        item.element_id === selected
          ? {
              ...item,
              label:
                typeof pendingPatch.values.label === "string"
                  ? pendingPatch.values.label
                  : item.label,
              properties: {
                ...item.properties,
                ...(Object.hasOwn(pendingPatch.values, "approach_id")
                  ? { approach_id: pendingPatch.values.approach_id }
                  : {}),
              },
            }
          : item,
      ),
    }));
    onDirty?.();
    onPatchConsumed?.();
  }, [onDirty, onPatchConsumed, pendingPatch, scene.camera_geometry, selected]);
  useEffect(() => {
    const handleCommand = (event: Event) => {
      const action = (event as CustomEvent<string>).detail;
      if (action === "fitModel") setZoom(1);
      else if (action === "zoomIn") setZoom((value) => Math.min(2, value + 0.1));
      else if (action === "zoomOut") setZoom((value) => Math.max(0.5, value - 0.1));
      else if (action === "undo") {
        const previous = history.at(-1);
        if (!previous) return;
        setFuture((items) => [scene.camera_geometry, ...items]);
        setScene((current) => ({ ...current, camera_geometry: previous }));
        setHistory((items) => items.slice(0, -1));
      } else if (action === "redo") {
        const next = future[0];
        if (!next) return;
        setHistory((items) => [...items, scene.camera_geometry]);
        setScene((current) => ({ ...current, camera_geometry: next }));
        setFuture((items) => items.slice(1));
      } else if (action === "deleteSelection" && selectedElement) {
        if (!window.confirm(`Delete ${selectedElement.label}?`)) return;
        setHistory((items) => [...items, scene.camera_geometry]);
        setScene((current) => ({
          ...current,
          camera_geometry: current.camera_geometry.filter(
            (item) => item.element_id !== selectedElement.element_id,
          ),
        }));
        setSelected(null);
        onSelectionChange?.(null);
        onDirty?.();
      }
    };
    window.addEventListener("workbench-viewport-command", handleCommand);
    return () => window.removeEventListener("workbench-viewport-command", handleCommand);
  }, [future, history, onDirty, onSelectionChange, scene.camera_geometry, selectedElement]);
  const addElement = () => {
    if (tool === "select") return;
    const index = scene.camera_geometry.length + 1;
    const isLine = tool === "gate" || tool.includes("vector") || tool.includes("connector");
    const element: GeometryElement = {
      element_id: `${tool}-${index}`,
      kind: tool,
      label: `${tool.replaceAll("_", " ")} ${index}`,
      coordinate_system: "pixel",
      coordinates: isLine
        ? [
            [260, 220],
            [420, 220],
          ]
        : [
            [220, 160],
            [430, 160],
            [430, 320],
            [220, 320],
          ],
      properties: tool === "approach_polygon" ? {} : { approach_id: approachIds.at(-1) ?? null },
    };
    setHistory((items) => [...items, scene.camera_geometry]);
    setScene((current) => ({
      ...current,
      camera_geometry: [...current.camera_geometry, element],
    }));
    setFuture([]);
    setSelected(element.element_id);
    onSelectionChange?.(element);
    onDirty?.();
  };

  const updatePoints = (element: GeometryElement, dx: number, dy: number) => {
    setHistory((items) => [...items, scene.camera_geometry]);
    setScene((current) => ({
      ...current,
      camera_geometry: current.camera_geometry.map((item) =>
        item.element_id === element.element_id
          ? {
              ...item,
              coordinates: item.coordinates.map(([x = 0, y = 0]) => [x + dx, y + dy]),
            }
          : item,
      ),
    }));
    onDirty?.();
  };
  const updateVertex = (element: GeometryElement, index: number, x: number, y: number) => {
    setHistory((items) => [...items, scene.camera_geometry]);
    setScene((current) => ({
      ...current,
      camera_geometry: current.camera_geometry.map((item) =>
        item.element_id === element.element_id
          ? {
              ...item,
              coordinates: item.coordinates.map((point, pointIndex) =>
                pointIndex === index ? [x, y] : point,
              ),
            }
          : item,
      ),
    }));
    setFuture([]);
    onDirty?.();
  };
  const updateSelected = (patch: Partial<GeometryElement>) => {
    if (!selectedElement) return;
    setHistory((items) => [...items, scene.camera_geometry]);
    setScene((current) => ({
      ...current,
      camera_geometry: current.camera_geometry.map((item) =>
        item.element_id === selectedElement.element_id ? { ...item, ...patch } : item,
      ),
    }));
    setFuture([]);
    onDirty?.();
  };

  return (
    <section aria-labelledby="geometry-title">
      <div className="page-heading">
        <div>
          <div className="eyebrow">Separate coordinate domains</div>
          <h2 id="geometry-title">Geometry editor</h2>
        </div>
        <div className="button-row">
          <button data-workbench-save className="secondary" onClick={() => void onSave(scene)}>
            Save geometry
          </button>
          <button onClick={() => void onSave(scene).then(onValidate).then(setValidation)}>
            Validate &amp; mark validated
          </button>
        </div>
      </div>
      <div className="tab-list" role="tablist">
        <button aria-selected={tab === "camera"} onClick={() => setTab("camera")}>
          Camera geometry
        </button>
        <button aria-selected={tab === "engineering"} onClick={() => setTab("engineering")}>
          Engineering geometry
        </button>
      </div>
      {tab === "camera" ? (
        <div className="geometry-layout">
          <aside className="toolbar" aria-label="Geometry tools">
            {tools.map((item) => (
              <button
                key={item}
                className={tool === item ? "active" : ""}
                aria-pressed={tool === item}
                onClick={() => setTool(item)}
              >
                {item.replaceAll("_", " ")}
              </button>
            ))}
            <button
              onClick={addElement}
              disabled={tool === "select" || tool === "window" || tool === "pan"}
            >
              Add selected shape
            </button>
            <div className="button-row">
              <button
                className="secondary"
                disabled={!history.length}
                onClick={() => {
                  const previous = history.at(-1);
                  if (!previous) return;
                  setFuture((items) => [scene.camera_geometry, ...items]);
                  setScene((current) => ({ ...current, camera_geometry: previous }));
                  setHistory((items) => items.slice(0, -1));
                }}
              >
                Undo
              </button>
              <button
                className="secondary"
                disabled={!future.length}
                onClick={() => {
                  const next = future[0];
                  if (!next) return;
                  setHistory((items) => [...items, scene.camera_geometry]);
                  setScene((current) => ({ ...current, camera_geometry: next }));
                  setFuture((items) => items.slice(1));
                }}
              >
                Redo
              </button>
            </div>
            <label>
              Zoom
              <input
                type="range"
                min="0.5"
                max="2"
                step="0.1"
                value={zoom}
                onChange={(event) => setZoom(Number(event.target.value))}
              />
            </label>
            <label className="radio">
              <input type="checkbox" checked={clean} onChange={(e) => setClean(e.target.checked)} />
              Clean background
            </label>
            <button
              className="danger"
              disabled={!selectedElement}
              onClick={() => {
                setScene((current) => ({
                  ...current,
                  camera_geometry: current.camera_geometry.filter(
                    (item) => item.element_id !== selected,
                  ),
                }));
                setSelected(null);
                onSelectionChange?.(null);
                onDirty?.();
              }}
            >
              Delete selected
            </button>
            <button disabled title="Future capability">
              Propose geometry automatically — not implemented
            </button>
          </aside>
          <div className={`canvas-shell ${clean ? "clean" : ""}`}>
            <Stage
              width={760}
              height={510}
              scaleX={zoom}
              scaleY={zoom}
              draggable={tool === "select" || tool === "pan"}
            >
              <Layer>
                <Text
                  text="Pixel coordinates — metres are never inferred"
                  x={18}
                  y={18}
                  fill="#334155"
                />
                {visibleLayers?.grid &&
                  Array.from({ length: 15 }, (_, index) => (
                    <Line
                      key={`grid-v-${index}`}
                      points={[index * 50, 0, index * 50, 510]}
                      stroke="#dbe3ea"
                      strokeWidth={1}
                      listening={false}
                    />
                  ))}
                {visibleLayers?.grid &&
                  Array.from({ length: 11 }, (_, index) => (
                    <Line
                      key={`grid-h-${index}`}
                      points={[0, index * 50, 760, index * 50]}
                      stroke="#dbe3ea"
                      strokeWidth={1}
                      listening={false}
                    />
                  ))}
                {scene.camera_geometry
                  .filter((element) => {
                    if (element.kind.includes("zone") && visibleLayers?.zones === false)
                      return false;
                    if (element.kind === "gate" && visibleLayers?.gates === false) return false;
                    if (element.kind.includes("connector") && visibleLayers?.movements === false)
                      return false;
                    return true;
                  })
                  .map((element) => {
                    const points = element.coordinates.flatMap(([x = 0, y = 0]) => [x, y]);
                    return (
                      <Line
                        key={element.element_id}
                        points={points}
                        closed={element.coordinates.length > 2}
                        fill={element.coordinates.length > 2 ? "rgba(28,136,171,.22)" : undefined}
                        stroke={selected === element.element_id ? "#ffbf47" : "#58c6e5"}
                        strokeWidth={selected === element.element_id ? 4 : 2}
                        draggable
                        onClick={() => {
                          setSelected(element.element_id);
                          onSelectionChange?.(element);
                        }}
                        onDragEnd={(event) => {
                          updatePoints(element, event.target.x(), event.target.y());
                          event.target.position({ x: 0, y: 0 });
                        }}
                      />
                    );
                  })}
                {visibleLayers?.labels &&
                  scene.camera_geometry.map((element) => (
                    <Text
                      key={`label-${element.element_id}`}
                      text={element.label}
                      x={element.coordinates[0]?.[0] ?? 0}
                      y={(element.coordinates[0]?.[1] ?? 0) - 18}
                      fill="#334155"
                      fontSize={12}
                      listening={false}
                    />
                  ))}
                {selectedElement?.coordinates.map(([x = 0, y = 0], index) => (
                  <Circle
                    key={`${selectedElement.element_id}-${index}`}
                    x={x}
                    y={y}
                    radius={6}
                    fill="#ffbf47"
                    draggable
                    onDragEnd={(event) =>
                      updateVertex(selectedElement, index, event.target.x(), event.target.y())
                    }
                  />
                ))}
              </Layer>
            </Stage>
          </div>
          <aside className="inspector panel">
            <h3>Element inspector</h3>
            {selectedElement ? (
              <>
                <strong>{selectedElement.label}</strong>
                <p>{selectedElement.kind}</p>
                <p>{selectedElement.coordinates.length} points</p>
                <p>Coordinate system: {selectedElement.coordinate_system}</p>
                <label>
                  Label
                  <input
                    value={selectedElement.label}
                    onChange={(event) => updateSelected({ label: event.target.value })}
                  />
                </label>
                {selectedElement.kind !== "approach_polygon" && (
                  <label>
                    Referenced approach
                    <select
                      value={selectedApproachId}
                      onChange={(event) =>
                        updateSelected({
                          properties: {
                            ...selectedElement.properties,
                            approach_id: event.target.value || null,
                          },
                        })
                      }
                    >
                      <option value="">Unassigned</option>
                      {approachIds.map((approachId) => (
                        <option key={approachId}>{approachId}</option>
                      ))}
                    </select>
                  </label>
                )}
                <p>Drag a shape to move it; drag gold vertices to edit its boundary.</p>
              </>
            ) : (
              <p>Select an element to inspect coordinates and references.</p>
            )}
          </aside>
        </div>
      ) : (
        <div className="panel">
          <h3>Engineering geometry</h3>
          <p>
            Enter measured road widths, lane widths, lane counts, gradients, turning radii, physical
            segment lengths, speed inputs, and pedestrian crossings. These values are configured
            physical inputs and are not derived from camera pixels.
          </p>
          <button
            onClick={() =>
              setScene((current) => ({
                ...current,
                engineering_geometry: [
                  ...current.engineering_geometry,
                  {
                    approach_id: `approach-${current.engineering_geometry.length + 1}`,
                    road_width_m: 7,
                    lane_width_m: 3.5,
                    inbound_lanes: 2,
                    outbound_lanes: 2,
                    gradient_percent: 0,
                    median: false,
                    channelized_island: false,
                    lane_use: ["through", "left", "right"],
                    pedestrian_crossing: false,
                  },
                ],
              }))
            }
          >
            Add engineering approach
          </button>
          <pre>{JSON.stringify(scene.engineering_geometry, null, 2)}</pre>
        </div>
      )}
      {validation && (
        <div className={`notice ${validation.analysis_ready ? "info" : "error"}`}>
          <strong>
            {validation.analysis_ready
              ? "Scene explicitly marked validated."
              : "Scene is not analysis-ready."}
          </strong>
          <ul>
            {[...validation.errors, ...validation.warnings].map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
