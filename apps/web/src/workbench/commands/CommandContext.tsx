/* eslint-disable react-refresh/only-export-components */
import { createContext, useContext } from "react";
import type { WorkbenchCommand } from "./commands";

const CommandContext = createContext<WorkbenchCommand[]>([]);

export const CommandProvider = CommandContext.Provider;

export function useWorkbenchCommands(): WorkbenchCommand[] {
  return useContext(CommandContext);
}

export function useWorkbenchCommand(id: string): WorkbenchCommand | undefined {
  return useWorkbenchCommands().find((command) => command.id === id);
}
