import { useState } from "react";

import FileExplorer from "./FileExplorer";
import MemoryInspector from "./MemoryInspector";
import RunHistory from "./RunHistory";
import Workspace from "./Workspace";

const TABS = [
  { id: "workspace", label: "Workspace / Agent" },
  { id: "memories", label: "Memory Inspector" },
  { id: "runs", label: "Run History" },
];

export default function AppShell() {
  const [activeTab, setActiveTab] = useState("workspace");
  const [explorerOpen, setExplorerOpen] = useState(true);

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-brand">
          <button
            type="button"
            className="sidebar-toggle"
            aria-expanded={explorerOpen}
            aria-controls="file-explorer-sidebar"
            onClick={() => setExplorerOpen((open) => !open)}
            title={explorerOpen ? "Hide file explorer" : "Show file explorer"}
          >
            <span aria-hidden="true">{explorerOpen ? "◧" : "◫"}</span>
            <span>Files</span>
          </button>
          <div className="brand-copy">
            <span className="brand-eyebrow">Context-Aware</span>
            <span className="brand-title">Dev Assistant</span>
          </div>
        </div>

        <nav className="tab-nav" aria-label="Primary views" role="tablist">
          {TABS.map((tab) => {
            const selected = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                id={`tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                aria-controls={`panel-${tab.id}`}
                className={`tab-button${selected ? " is-active" : ""}`}
                onClick={() => setActiveTab(tab.id)}
              >
                {tab.label}
              </button>
            );
          })}
        </nav>
      </header>

      <div className={`shell-body${explorerOpen ? "" : " is-sidebar-closed"}`}>
        {explorerOpen && (
          <FileExplorer onClose={() => setExplorerOpen(false)} />
        )}

        <main className="shell-main">
          <section
            id="panel-workspace"
            role="tabpanel"
            aria-labelledby="tab-workspace"
            hidden={activeTab !== "workspace"}
            className="tab-panel"
          >
            <Workspace />
          </section>

          <section
            id="panel-memories"
            role="tabpanel"
            aria-labelledby="tab-memories"
            hidden={activeTab !== "memories"}
            className="tab-panel"
          >
            <MemoryInspector />
          </section>

          <section
            id="panel-runs"
            role="tabpanel"
            aria-labelledby="tab-runs"
            hidden={activeTab !== "runs"}
            className="tab-panel"
          >
            <RunHistory />
          </section>
        </main>
      </div>
    </div>
  );
}
