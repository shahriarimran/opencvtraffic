import { useEffect, useRef, useState } from "react";
import { menuCommandIds } from "./commands/commands";
import { useWorkbenchCommands } from "./commands/CommandContext";

const menuNames = Object.keys(menuCommandIds);

export function MenuBar() {
  const commands = useWorkbenchCommands();
  const [openMenu, setOpenMenu] = useState<string | null>(null);
  const buttons = useRef<Array<HTMLButtonElement | null>>([]);
  const menu = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!openMenu) return;
    menu.current?.querySelector<HTMLButtonElement>('[role="menuitem"]:not(:disabled)')?.focus();
  }, [openMenu]);
  useEffect(() => {
    const close = (event: PointerEvent) => {
      if (!(event.target as Element).closest(".workbench-menubar")) setOpenMenu(null);
    };
    window.addEventListener("pointerdown", close);
    return () => window.removeEventListener("pointerdown", close);
  }, []);

  const moveMenu = (direction: number) => {
    const current = Math.max(0, menuNames.indexOf(openMenu ?? ""));
    const next = (current + direction + menuNames.length) % menuNames.length;
    setOpenMenu(menuNames[next] ?? null);
    buttons.current[next]?.focus();
  };

  return (
    <div className="workbench-menubar" role="menubar" aria-label="Application menu">
      <div className="workbench-wordmark" aria-label="Traffic Junction Workbench">
        <span>TJ</span>
        <strong>Traffic Junction Workbench</strong>
      </div>
      {menuNames.map((name, index) => {
        const items = commands.filter((command) => menuCommandIds[name]?.includes(command.id));
        const open = openMenu === name;
        return (
          <div className="menu-root" key={name}>
            <button
              ref={(element) => {
                buttons.current[index] = element;
              }}
              role="menuitem"
              aria-haspopup="menu"
              aria-expanded={open}
              className={open ? "active" : ""}
              onClick={() => setOpenMenu(open ? null : name)}
              onPointerEnter={() => {
                if (openMenu) setOpenMenu(name);
              }}
              onKeyDown={(event) => {
                if (event.key === "ArrowRight") moveMenu(1);
                if (event.key === "ArrowLeft") moveMenu(-1);
                if (event.key === "ArrowDown" || event.key === "Enter") setOpenMenu(name);
                if (event.key === "Escape") setOpenMenu(null);
              }}
            >
              {name}
            </button>
            {open && (
              <div
                ref={menu}
                className="menu-popup"
                role="menu"
                aria-label={`${name} menu`}
                onKeyDown={(event) => {
                  const itemsInMenu = [
                    ...event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="menuitem"]'),
                  ].filter((item) => !item.disabled);
                  const active = itemsInMenu.indexOf(document.activeElement as HTMLButtonElement);
                  if (event.key === "ArrowDown") {
                    event.preventDefault();
                    itemsInMenu[(active + 1) % itemsInMenu.length]?.focus();
                  } else if (event.key === "ArrowUp") {
                    event.preventDefault();
                    itemsInMenu[(active - 1 + itemsInMenu.length) % itemsInMenu.length]?.focus();
                  } else if (event.key === "ArrowRight") moveMenu(1);
                  else if (event.key === "ArrowLeft") moveMenu(-1);
                  else if (event.key === "Escape") {
                    setOpenMenu(null);
                    buttons.current[index]?.focus();
                  }
                }}
              >
                {items.map((command) => (
                  <button
                    key={command.id}
                    role="menuitem"
                    disabled={!command.enabled}
                    title={command.description}
                    onClick={() => {
                      command.execute();
                      setOpenMenu(null);
                    }}
                  >
                    <span className="menu-icon" aria-hidden="true">
                      {command.icon}
                    </span>
                    <span>{command.label}</span>
                    <kbd>{command.shortcut ?? ""}</kbd>
                  </button>
                ))}
              </div>
            )}
          </div>
        );
      })}
      <div className="menu-spacer" onClick={() => setOpenMenu(null)} aria-hidden="true" />
    </div>
  );
}
