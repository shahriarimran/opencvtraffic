import { toolbarCommandGroups } from "./commands/commands";
import { useWorkbenchCommands } from "./commands/CommandContext";
import { useWorkspace } from "../state/workspace";

export function MainToolbar() {
  const commands = useWorkbenchCommands();
  const activeTool = useWorkspace((state) => state.activeTool);
  const visibleLayers = useWorkspace((state) => state.visibleLayers);
  const commandTools: Record<string, string> = {
    "selection.pointer": "select",
    "selection.window": "window",
    "display.pan": "pan",
    "draw.approach": "approach_polygon",
    "draw.lane": "lane_polygon",
    "draw.entry": "entry_zone",
    "draw.junction": "junction_zone",
    "draw.exit": "exit_zone",
    "draw.exclusion": "exclusion_zone",
    "draw.gate": "gate",
    "draw.movement": "movement_connector",
    "draw.stopLine": "gate",
  };
  return (
    <div className="workbench-toolbar" role="toolbar" aria-label="Main engineering toolbar">
      {toolbarCommandGroups.map((group) => (
        <div className="toolbar-group" key={group.label}>
          <div className="toolbar-buttons">
            {group.ids.map((id) => {
              const command = commands.find((candidate) => candidate.id === id);
              if (!command?.visible) return null;
              const active =
                activeTool === commandTools[id] ||
                (id === "display.showLabels" && visibleLayers.labels) ||
                (id === "display.toggleGrid" && visibleLayers.grid);
              return (
                <button
                  key={id}
                  type="button"
                  className={active ? "active" : ""}
                  disabled={!command.enabled}
                  aria-label={command.label}
                  aria-pressed={active}
                  title={`${command.label}${command.shortcut ? ` (${command.shortcut})` : ""} — ${command.description}`}
                  onClick={command.execute}
                >
                  <span aria-hidden="true">{command.icon}</span>
                </button>
              );
            })}
          </div>
          <span>{group.label}</span>
        </div>
      ))}
    </div>
  );
}
