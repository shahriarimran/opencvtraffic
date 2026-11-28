import { useNavigate } from "react-router-dom";
import type { WorkbenchView } from "../state/workspace";

const primaryTabs: Array<[WorkbenchView, string]> = [
  ["geometry", "Geometry"],
  ["video", "Video"],
  ["demand", "Demand"],
  ["phases", "Phase Design"],
  ["analysis", "Results"],
  ["timing", "Timing"],
  ["tables", "Tables"],
];

export function ViewportHost({
  activeView,
  projectId,
  children,
}: {
  activeView: WorkbenchView;
  projectId: string;
  children: React.ReactNode;
}) {
  const navigate = useNavigate();
  const tabs = primaryTabs.some(([id]) => id === activeView)
    ? primaryTabs
    : [...primaryTabs, [activeView, activeView.replaceAll("-", " ")] as [WorkbenchView, string]];
  return (
    <section className="viewport-host" aria-label="Engineering viewport">
      <div className="viewport-tabs" role="tablist" aria-label="Open views">
        {tabs.map(([id, name]) => (
          <button
            key={id}
            role="tab"
            aria-selected={activeView === id}
            onClick={() => navigate(projectId ? `/projects/${projectId}/${id}` : "/")}
          >
            <span className={`view-tab-icon view-${id}`} aria-hidden="true" />
            {name}
          </button>
        ))}
      </div>
      <div className="viewport-content" data-active-view={activeView}>
        {children}
      </div>
    </section>
  );
}
