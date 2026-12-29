import { useCallback, useEffect, useRef, useState } from "react";

import {
  closeWorkspace,
  createFileEntry,
  deleteFileEntry,
  getFileContent,
  getRecentWorkspaces,
  getWorkspace,
  openWorkspace,
  renameFileEntry,
  saveFileContent,
} from "../api/client";
import { useAgent } from "../hooks/useAgent";
import BottomPanel from "./BottomPanel";
import EditorPane from "./EditorPane";
import FileExplorer from "./FileExplorer";
import MemoryInspector from "./MemoryInspector";
import RunHistory from "./RunHistory";
import TaskPanel from "./TaskPanel";
import WelcomeScreen from "./WelcomeScreen";

const ACTIVITY_ITEMS = [
  { id: "explorer", label: "Explorer", icon: "▤" },
  { id: "memories", label: "Memory", icon: "◈" },
  { id: "runs", label: "Run History", icon: "◷" },
];

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

function baseName(relPath) {
  return relPath.split("/").pop() || relPath;
}

export default function AppShell() {
  const agent = useAgent();
  const [activeView, setActiveView] = useState("explorer");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [bottomCollapsed, setBottomCollapsed] = useState(false);

  const [sidebarWidth, setSidebarWidth] = useState(260);
  const [rightWidth, setRightWidth] = useState(310);
  const [bottomHeight, setBottomHeight] = useState(210);

  const [workspace, setWorkspace] = useState(null);
  const [recentWorkspaces, setRecentWorkspaces] = useState([]);
  const [sampleWorkspace, setSampleWorkspace] = useState(null);
  const [treeRefreshKey, setTreeRefreshKey] = useState(0);

  // Open folder trust confirmation
  const [pendingOpenPath, setPendingOpenPath] = useState(null);
  const [opening, setOpening] = useState(false);
  const [openError, setOpenError] = useState("");

  // Editor tab state
  const [tabs, setTabs] = useState([]);
  const [activeTabPath, setActiveTabPath] = useState(null);
  const [savingPath, setSavingPath] = useState(null);
  const [saveError, setSaveError] = useState("");
  const [conflict, setConflict] = useState(null);
  const [pendingCloseTab, setPendingCloseTab] = useState(null);

  // File operation modals: create / rename / delete
  const [fileModal, setFileModal] = useState(null);
  const [fileModalInput, setFileModalInput] = useState("");
  const [fileModalBusy, setFileModalBusy] = useState(false);
  const [fileModalError, setFileModalError] = useState("");

  const dragRef = useRef(null);

  const refreshWorkspaceMeta = useCallback(async () => {
    try {
      const [current, recent] = await Promise.all([
        getWorkspace(),
        getRecentWorkspaces(),
      ]);
      setWorkspace(current);
      setRecentWorkspaces(recent.workspaces);
      setSampleWorkspace(recent.sample);
    } catch (caughtError) {
      setOpenError(
        caughtError instanceof Error
          ? caughtError.message
          : "Could not reach backend API.",
      );
    }
  }, []);

  useEffect(() => {
    refreshWorkspaceMeta();
  }, [refreshWorkspaceMeta]);

  useEffect(() => {
    function onPointerMove(event) {
      const drag = dragRef.current;
      if (!drag) return;
      if (drag.type === "sidebar") {
        setSidebarWidth(clamp(drag.startSize + (event.clientX - drag.startPos), 180, 520));
      } else if (drag.type === "right") {
        setRightWidth(clamp(drag.startSize - (event.clientX - drag.startPos), 250, 520));
      } else if (drag.type === "bottom") {
        setBottomHeight(clamp(drag.startSize - (event.clientY - drag.startPos), 110, 480));
      }
    }
    function onPointerUp() {
      dragRef.current = null;
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
    }
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    return () => {
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
    };
  }, []);

  const openFileInTab = useCallback(async (relPath) => {
    setActiveView("explorer");
    setActiveTabPath(relPath);
    setSaveError("");

    let alreadyOpen = false;
    setTabs((prev) => {
      if (prev.some((t) => t.path === relPath)) {
        alreadyOpen = true;
        return prev;
      }
      return [
        ...prev,
        {
          path: relPath,
          name: baseName(relPath),
          content: "",
          savedContent: "",
          version: null,
          lineEnding: "LF",
          loading: true,
          error: "",
        },
      ];
    });
    if (alreadyOpen) return;

    try {
      const data = await getFileContent(relPath);
      setTabs((prev) =>
        prev.map((t) =>
          t.path === relPath
            ? {
                ...t,
                content: data.content ?? "",
                savedContent: data.content ?? "",
                version: data.version ?? null,
                lineEnding: data.line_ending ?? "LF",
                loading: false,
                error: "",
              }
            : t,
        ),
      );
    } catch (caughtError) {
      setTabs((prev) =>
        prev.map((t) =>
          t.path === relPath
            ? {
                ...t,
                loading: false,
                error:
                  caughtError instanceof Error
                    ? caughtError.message
                    : "Could not load file.",
              }
            : t,
        ),
      );
    }
  }, []);

  const reloadTabFromDisk = useCallback(async (relPath) => {
    setConflict((prev) => (prev && prev.path === relPath ? null : prev));
    setSaveError("");
    setTabs((prev) =>
      prev.map((t) => (t.path === relPath ? { ...t, loading: true, error: "" } : t)),
    );
    try {
      const data = await getFileContent(relPath);
      setTabs((prev) =>
        prev.map((t) =>
          t.path === relPath
            ? {
                ...t,
                content: data.content ?? "",
                savedContent: data.content ?? "",
                version: data.version ?? null,
                lineEnding: data.line_ending ?? "LF",
                loading: false,
                error: "",
              }
            : t,
        ),
      );
    } catch (caughtError) {
      setTabs((prev) =>
        prev.map((t) =>
          t.path === relPath
            ? {
                ...t,
                loading: false,
                error:
                  caughtError instanceof Error
                    ? caughtError.message
                    : "Could not reload file.",
              }
            : t,
        ),
      );
    }
  }, []);

  const saveTab = useCallback(
    async (relPath, overrideVersion = null) => {
      const target = tabs.find((t) => t.path === relPath);
      if (!target || target.loading || target.error) return;
      const versionToSend = overrideVersion ?? target.version;
      if (!versionToSend) return;

      setSavingPath(relPath);
      setSaveError("");
      try {
        const res = await saveFileContent(relPath, target.content, versionToSend);
        setConflict((prev) => (prev && prev.path === relPath ? null : prev));
        setTabs((prev) =>
          prev.map((t) =>
            t.path === relPath
              ? {
                  ...t,
                  savedContent: target.content,
                  version: res.version,
                  lineEnding: res.line_ending ?? t.lineEnding,
                }
              : t,
          ),
        );
      } catch (caughtError) {
        if (
          caughtError?.status === 409 &&
          caughtError?.detail?.code === "file_conflict"
        ) {
          setConflict({
            path: relPath,
            currentVersion: caughtError.detail.current_version,
          });
        } else {
          setSaveError(
            caughtError instanceof Error
              ? caughtError.message
              : "Could not save file.",
          );
        }
      } finally {
        setSavingPath(null);
      }
    },
    [tabs],
  );

  // Global Ctrl+S fallback when focus is outside Monaco (e.g. tab bar).
  useEffect(() => {
    function onKeyDown(event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
        if (activeView === "explorer" && activeTabPath) {
          event.preventDefault();
          saveTab(activeTabPath);
        }
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeView, activeTabPath, saveTab]);

  function startResize(type, startPos, startSize, cursor) {
    dragRef.current = { type, startPos, startSize };
    document.body.style.userSelect = "none";
    document.body.style.cursor = cursor;
  }

  function actuallyCloseTab(relPath) {
    setTabs((prev) => {
      const idx = prev.findIndex((t) => t.path === relPath);
      const next = prev.filter((t) => t.path !== relPath);
      if (activeTabPath === relPath) {
        const replacement = next[Math.min(idx, next.length - 1)] || null;
        setActiveTabPath(replacement ? replacement.path : null);
      }
      return next;
    });
    setConflict((prev) => (prev && prev.path === relPath ? null : prev));
    setPendingCloseTab(null);
  }

  function handleCloseTabRequest(relPath) {
    const tab = tabs.find((t) => t.path === relPath);
    if (tab && tab.content !== tab.savedContent) {
      setPendingCloseTab(relPath);
      return;
    }
    actuallyCloseTab(relPath);
  }

  async function confirmOpenFolder() {
    if (!pendingOpenPath) return;
    const targetPath = pendingOpenPath;
    setPendingOpenPath(null);
    setOpening(true);
    setOpenError("");
    try {
      const opened = await openWorkspace(targetPath);
      setWorkspace(opened);
      setTabs([]);
      setActiveTabPath(null);
      setConflict(null);
      setSaveError("");
      setTreeRefreshKey((k) => k + 1);
      setActiveView("explorer");
      setSidebarOpen(true);
      const recent = await getRecentWorkspaces();
      setRecentWorkspaces(recent.workspaces);
      setSampleWorkspace(recent.sample);
    } catch (caughtError) {
      setOpenError(
        caughtError instanceof Error
          ? caughtError.message
          : "Could not open folder.",
      );
    } finally {
      setOpening(false);
    }
  }

  async function handleCloseFolder() {
    try {
      await closeWorkspace();
      setWorkspace(null);
      setTabs([]);
      setActiveTabPath(null);
      setConflict(null);
      setSaveError("");
      setOpenError("");
    } catch (caughtError) {
      setOpenError(
        caughtError instanceof Error
          ? caughtError.message
          : "Could not close folder.",
      );
    }
  }

  function handleActivityClick(id) {
    if (id === "explorer" && activeView === "explorer") {
      setSidebarOpen((open) => !open);
      return;
    }
    setActiveView(id);
    if (id === "explorer") {
      setSidebarOpen(true);
    }
  }

  function openCreateModal(entryType) {
    setFileModal({ mode: "create", type: entryType });
    setFileModalInput("");
    setFileModalError("");
  }

  function openRenameModal(entry) {
    setFileModal({ mode: "rename", entry });
    setFileModalInput(entry.path);
    setFileModalError("");
  }

  function openDeleteModal(entry) {
    setFileModal({ mode: "delete", entry });
    setFileModalInput("");
    setFileModalError("");
  }

  async function submitFileModal(event) {
    event.preventDefault();
    if (!fileModal || fileModalBusy) return;
    setFileModalBusy(true);
    setFileModalError("");

    try {
      if (fileModal.mode === "create") {
        const path = fileModalInput.trim();
        if (!path) throw new Error("Enter a relative path.");
        await createFileEntry(path, fileModal.type, "");
        setTreeRefreshKey((k) => k + 1);
        setFileModal(null);
        if (fileModal.type === "file") {
          await openFileInTab(path);
        }
      } else if (fileModal.mode === "rename") {
        const oldPath = fileModal.entry.path;
        const newPath = fileModalInput.trim();
        if (!newPath) throw new Error("Enter a new relative path.");
        await renameFileEntry(oldPath, newPath);
        setTabs((prev) =>
          prev.map((t) => {
            if (t.path === oldPath) {
              return { ...t, path: newPath, name: baseName(newPath) };
            }
            if (t.path.startsWith(`${oldPath}/`)) {
              const updatedPath = `${newPath}${t.path.slice(oldPath.length)}`;
              return { ...t, path: updatedPath, name: baseName(updatedPath) };
            }
            return t;
          }),
        );
        setActiveTabPath((prev) => {
          if (prev === oldPath) return newPath;
          if (prev && prev.startsWith(`${oldPath}/`)) {
            return `${newPath}${prev.slice(oldPath.length)}`;
          }
          return prev;
        });
        setTreeRefreshKey((k) => k + 1);
        setFileModal(null);
      } else if (fileModal.mode === "delete") {
        const targetPath = fileModal.entry.path;
        await deleteFileEntry(targetPath);
        setTabs((prev) =>
          prev.filter(
            (t) => t.path !== targetPath && !t.path.startsWith(`${targetPath}/`),
          ),
        );
        setActiveTabPath((prev) =>
          prev && (prev === targetPath || prev.startsWith(`${targetPath}/`))
            ? null
            : prev,
        );
        setConflict((prev) =>
          prev && (prev.path === targetPath || prev.path.startsWith(`${targetPath}/`))
            ? null
            : prev,
        );
        setTreeRefreshKey((k) => k + 1);
        setFileModal(null);
      }
    } catch (caughtError) {
      setFileModalError(
        caughtError instanceof Error
          ? caughtError.message
          : "File operation failed.",
      );
    } finally {
      setFileModalBusy(false);
    }
  }

  return (
    <div className="wb-shell">
      <header className="wb-topbar">
        <div className="wb-topbar-left">
          <span className="wb-brand">Context-Aware Dev Assistant</span>
          <span
            className={`wb-ws-pill${workspace ? " is-open" : ""}`}
            title={workspace ? `${workspace.path} (${workspace.project_id})` : "No folder open"}
          >
            {workspace ? workspace.name : "No folder open"}
          </span>
        </div>

        <div className="wb-topbar-right">
          {workspace && (
            <button
              type="button"
              className="wb-top-btn"
              onClick={handleCloseFolder}
            >
              Close Folder
            </button>
          )}
          <button
            type="button"
            className="wb-top-btn"
            onClick={() => setBottomCollapsed((c) => !c)}
          >
            {bottomCollapsed ? "Show Panel" : "Hide Panel"}
          </button>
        </div>
      </header>

      <div className="wb-middle">
        <nav className="wb-activity" aria-label="Activity bar">
          {ACTIVITY_ITEMS.map((item) => {
            const active = activeView === item.id;
            return (
              <button
                key={item.id}
                type="button"
                className={`wb-activity-btn${active ? " is-active" : ""}`}
                aria-pressed={active}
                title={item.label}
                aria-label={item.label}
                onClick={() => handleActivityClick(item.id)}
              >
                <span aria-hidden="true" className="wb-activity-icon">
                  {item.icon}
                </span>
                <span className="wb-activity-label">{item.label}</span>
              </button>
            );
          })}
        </nav>

        {activeView === "explorer" && sidebarOpen && (
          <>
            <div style={{ width: sidebarWidth, flexShrink: 0, minHeight: 0, display: "flex" }}>
              <FileExplorer
                workspace={workspace}
                selectedPath={activeTabPath ?? ""}
                onSelectFile={(entry) => openFileInTab(entry.path)}
                onCloseWorkspace={handleCloseFolder}
                onOpenDifferent={() => setActiveView("explorer")}
                onRequestCreate={openCreateModal}
                onRequestRename={openRenameModal}
                onRequestDelete={openDeleteModal}
                refreshKey={treeRefreshKey}
              />
            </div>
            <div
              className="wb-resizer-v"
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize file explorer"
              onPointerDown={(e) => startResize("sidebar", e.clientX, sidebarWidth, "col-resize")}
            />
          </>
        )}

        <main className="wb-centre">
          <div className="wb-centre-content">
            {activeView === "memories" && (
              <div className="wb-view-scroll">
                <MemoryInspector />
              </div>
            )}

            {activeView === "runs" && (
              <div className="wb-view-scroll">
                <RunHistory />
              </div>
            )}

            {activeView === "explorer" && !workspace && (
              <WelcomeScreen
                recentWorkspaces={recentWorkspaces}
                sampleWorkspace={sampleWorkspace}
                opening={opening}
                error={openError}
                onRequestOpen={(absPath) => {
                  setOpenError("");
                  setPendingOpenPath(absPath);
                }}
              />
            )}

            {activeView === "explorer" && workspace && (
              <EditorPane
                tabs={tabs}
                activeTabPath={activeTabPath}
                savingPath={savingPath}
                conflict={conflict}
                saveError={saveError}
                onSelectTab={(path) => {
                  setActiveTabPath(path);
                  setSaveError("");
                }}
                onCloseTab={handleCloseTabRequest}
                onChangeContent={(path, nextContent) => {
                  setTabs((prev) =>
                    prev.map((t) =>
                      t.path === path ? { ...t, content: nextContent } : t,
                    ),
                  );
                }}
                onSaveTab={(path) => saveTab(path)}
                onReloadTab={reloadTabFromDisk}
                onOverwriteConflict={(path, currentVersion) =>
                  saveTab(path, currentVersion)
                }
                onDismissConflict={() => setConflict(null)}
              />
            )}
          </div>

          {!bottomCollapsed && (
            <div
              className="wb-resizer-h"
              role="separator"
              aria-orientation="horizontal"
              aria-label="Resize bottom panel"
              onPointerDown={(e) => startResize("bottom", e.clientY, bottomHeight, "row-resize")}
            />
          )}

          <div
            style={{
              height: bottomCollapsed ? "auto" : bottomHeight,
              flexShrink: 0,
              minHeight: 0,
              display: "flex",
            }}
          >
            <BottomPanel
              agent={agent}
              collapsed={bottomCollapsed}
              onToggleCollapse={() => setBottomCollapsed((c) => !c)}
            />
          </div>
        </main>

        <div
          className="wb-resizer-v"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize agent panel"
          onPointerDown={(e) => startResize("right", e.clientX, rightWidth, "col-resize")}
        />

        <aside
          className="wb-right"
          aria-label="Agent task panel"
          style={{ width: rightWidth, flexShrink: 0 }}
        >
          <TaskPanel
            state={agent.state}
            onRunTask={agent.runTask}
            workspace={workspace}
          />
        </aside>
      </div>

      {pendingOpenPath && (
        <div
          className="wb-modal-backdrop"
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget) setPendingOpenPath(null);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="trust-dialog-title"
            className="wb-modal"
          >
            <h2 id="trust-dialog-title" className="wb-modal-title">
              Trust this folder?
            </h2>
            <p className="wb-modal-text">
              The coding agent can read files, edit files, and run code/tests
              inside this folder. Only open folders you trust.
            </p>
            <code className="wb-modal-path">{pendingOpenPath}</code>
            <div className="wb-modal-actions">
              <button
                type="button"
                className="wb-secondary-btn"
                onClick={() => setPendingOpenPath(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="wb-primary-btn"
                onClick={confirmOpenFolder}
              >
                I Trust This Folder, Open
              </button>
            </div>
          </div>
        </div>
      )}

      {pendingCloseTab && (
        <div
          className="wb-modal-backdrop"
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget) setPendingCloseTab(null);
          }}
        >
          <div role="dialog" aria-modal="true" className="wb-modal">
            <h2 className="wb-modal-title">Unsaved changes</h2>
            <p className="wb-modal-text">
              <code>{pendingCloseTab}</code> has unsaved edits. Closing this tab
              will discard them.
            </p>
            <div className="wb-modal-actions">
              <button
                type="button"
                className="wb-secondary-btn"
                onClick={() => setPendingCloseTab(null)}
              >
                Keep Editing
              </button>
              <button
                type="button"
                className="wb-danger-btn"
                onClick={() => actuallyCloseTab(pendingCloseTab)}
              >
                Discard &amp; Close
              </button>
            </div>
          </div>
        </div>
      )}

      {fileModal && (
        <div
          className="wb-modal-backdrop"
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget && !fileModalBusy) setFileModal(null);
          }}
        >
          <form
            role="dialog"
            aria-modal="true"
            className="wb-modal is-neutral"
            onSubmit={submitFileModal}
          >
            <h2 className="wb-modal-title is-neutral">
              {fileModal.mode === "create"
                ? fileModal.type === "dir"
                  ? "New Folder"
                  : "New File"
                : fileModal.mode === "rename"
                  ? "Rename Item"
                  : "Confirm Delete"}
            </h2>

            {fileModal.mode === "delete" ? (
              <p className="wb-modal-text">
                Delete <code>{fileModal.entry.path}</code>?
                {fileModal.entry.type === "dir" &&
                  " Symlinks and junctions inside are unlinked without touching their targets."}
              </p>
            ) : (
              <input
                type="text"
                className="wb-open-input"
                autoFocus
                value={fileModalInput}
                onChange={(e) => setFileModalInput(e.target.value)}
                placeholder={
                  fileModal.mode === "create"
                    ? fileModal.type === "dir"
                      ? "src/helpers"
                      : "src/helper.py"
                    : "new/path.py"
                }
                disabled={fileModalBusy}
              />
            )}

            {fileModalError && (
              <p role="alert" className="wb-form-error">
                {fileModalError}
              </p>
            )}

            <div className="wb-modal-actions">
              <button
                type="button"
                className="wb-secondary-btn"
                disabled={fileModalBusy}
                onClick={() => setFileModal(null)}
              >
                Cancel
              </button>
              <button
                type="submit"
                className={fileModal.mode === "delete" ? "wb-danger-btn" : "wb-primary-btn"}
                disabled={fileModalBusy}
              >
                {fileModalBusy
                  ? "Working…"
                  : fileModal.mode === "create"
                    ? "Create"
                    : fileModal.mode === "rename"
                      ? "Rename"
                      : "Delete"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
