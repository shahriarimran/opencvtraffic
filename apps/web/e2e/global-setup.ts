import { execFileSync } from "node:child_process";
import path from "node:path";

export default function globalSetup(): void {
  const projectRoot = path.resolve(import.meta.dirname, "../../..");
  execFileSync(
    path.join(projectRoot, ".venv", "Scripts", "python.exe"),
    [path.join(import.meta.dirname, "create_video_fixture.py")],
    { stdio: "inherit" },
  );
}
