import { useCallback, useEffect, useState } from "react";

import { getFileTree } from "../api/client";

function TreeBranch({
  entries,
  depth,
  expanded,
  childrenMap,
  loadingDirs,
  selectedPath,
  onToggleDir,
  onSelectFile,
  onRequestRename,
  onRequestDelete,
}) {
  return (
    <ul className="wb-tree-list" role={depth === 0 ? "tree" : "group"}>
      {entries.map((entry) => {
        const isDir = entry.type === "dir";
        const isOpen = isDir && Boolean(expanded[entry.path]);
        const isLoading = isDir && Boolean(loadingDirs[entry.path]);
        const isSelected = !isDir && selectedPath === entry.path;
        const padLeft = 8 + depth * 14;

        return (
          <li key={entry.path} role="treeitem" aria-expanded={isDir ? isOpen : undefined}>
            <div className={`wb-tree-row${isSelected ? " is-selected" : ""}`}>
              <button
                type="button"
                className={`wb-tree-item${isDir ? " is-dir" : " is-file"}`}
                style={{ paddingLeft: padLeft }}
                title={entry.path}
                onClick={() => (isDir ? onToggleDir(entry.path) : onSelectFile(entry))}
              >
                <span className="wb-tree-caret" aria-hidden="true">
                  {isDir ? (isOpen ? "▾" : "▸") : "·"}
                </span>
                <span className="wb-tree-name">
                  {entry.name}
                  {isDir ? "/" : ""}
                </span>
              </button>

              <div className="wb-tree-row-actions">
                <button
                  type="button"
                  className="wb-row-action"
                  aria-label={`Rename ${entry.name}`}
                  title="Rename"
                  onClick={(e) => {
                    e.stopPropagation();
                    onRequestRename(entry);
                  }}
                >
                  ✎
                </button>
                <button
                  type="button"
                  className="wb-row-action is-danger"
                  aria-label={`Delete ${entry.name}`}
                  title="Delete"
                  onClick={(e) => {
                    e.stopPropagation();
                    onRequestDelete(entry);
                  }}
                >
                  ×
                </button>
              </div>
            </div>

            {isDir && isOpen && (
              <>
                {isLoading && (
                  <p className="wb-tree-note" style={{ paddingLeft: padLeft + 18 }}>
                    Loading…
                  </p>
                )}
                {!isLoading && (childrenMap[entry.path] || []).length === 0 && (
                  <p className="wb-tree-note" style={{ paddingLeft: padLeft + 18 }}>
                    (empty)
                  </p>
                )}
                {!isLoading && (childrenMap[entry.path] || []).length > 0 && (
                  <TreeBranch
                    entries={childrenMap[entry.path]}
                    depth={depth + 1}
                    expanded={expanded}
                    childrenMap={childrenMap}
                    loadingDirs={loadingDirs}
                    selectedPath={selectedPath}
                    onToggleDir={onToggleDir}
                    onSelectFile={onSelectFile}
                    onRequestRename={onRequestRename}
                    onRequestDelete={onRequestDelete}
                  />
                )}
              </>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export default function FileExplorer({
  workspace,
  selectedPath,
  onSelectFile,
  onCloseWorkspace,
  onOpenDifferent,
  onRequestCreate,
  onRequestRename,
  onRequestDelete,
  refreshKey = 0,
}) {
  const [rootEntries, setRootEntries] = useState([]);
  const [childrenMap, setChildrenMap] = useState({});
  const [expanded, setExpanded] = useState({});
  const [loadingDirs, setLoadingDirs] = useState({});
  const [loadingRoot, setLoadingRoot] = useState(false);
  const [error, setError] = useState("");

  const loadRoot = useCallback(async () => {
    if (!workspace) {
      setRootEntries([]);
      setChildrenMap({});
      setExpanded({});
      setError("");
      return;
    }
    setLoadingRoot(true);
    setError("");
    try {
      const items = await getFileTree("");
      setRootEntries(items);
      setChildrenMap({});
      setExpanded({});
    } catch (caughtError) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Could not load folder contents.",
      );
    } finally {
      setLoadingRoot(false);
    }
  }, [workspace]);

  useEffect(() => {
    loadRoot();
  }, [loadRoot, refreshKey]);

  async function handleToggleDir(dirPath) {
    const nextOpen = !expanded[dirPath];
    setExpanded((prev) => ({ ...prev, [dirPath]: nextOpen }));
    if (!nextOpen || Object.prototype.hasOwnProperty.call(childrenMap, dirPath)) {
      return;
    }

    setLoadingDirs((prev) => ({ ...prev, [dirPath]: true }));
    setError("");
    try {
      const items = await getFileTree(dirPath);
      setChildrenMap((prev) => ({ ...prev, [dirPath]: items }));
    } catch (caughtError) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Could not load subfolder.",
      );
      setExpanded((prev) => ({ ...prev, [dirPath]: false }));
    } finally {
      setLoadingDirs((prev) => ({ ...prev, [dirPath]: false }));
    }
  }

  return (
    <aside className="wb-sidebar" aria-label="Workspace file explorer">
      <div className="wb-sidebar-header">
        <div className="wb-sidebar-heading">
          <p className="panel-eyebrow">Explorer</p>
          <h2
            className="wb-sidebar-title"
            title={workspace ? workspace.path : "No folder open"}
          >
            {workspace ? workspace.name : "No folder open"}
          </h2>
        </div>
        {workspace && (
          <div className="wb-sidebar-actions">
            <button
              type="button"
              className="icon-button"
              onClick={() => onRequestCreate("file")}
              aria-label="New file"
              title="New file"
            >
              +F
            </button>
            <button
              type="button"
              className="icon-button"
              onClick={() => onRequestCreate("dir")}
              aria-label="New folder"
              title="New folder"
            >
              +D
            </button>
            <button
              type="button"
              className="icon-button"
              onClick={loadRoot}
              disabled={loadingRoot}
              aria-label="Refresh file tree"
              title="Refresh file tree"
            >
              ↻
            </button>
            <button
              type="button"
              className="icon-button"
              onClick={onCloseWorkspace}
              aria-label="Close folder"
              title="Close folder"
            >
              ×
            </button>
          </div>
        )}
      </div>

      <div className="wb-sidebar-body">
        {!workspace && (
          <div className="wb-sidebar-empty">
            <p className="placeholder-text">
              Open a folder from the Welcome screen to browse its files.
            </p>
            <button
              type="button"
              className="wb-secondary-btn"
              onClick={onOpenDifferent}
            >
              Open Folder
            </button>
          </div>
        )}

        {workspace && loadingRoot && (
          <p role="status" className="explorer-status">
            Loading files…
          </p>
        )}

        {workspace && !loadingRoot && error && (
          <div role="alert" className="explorer-error">
            <p className="placeholder-text">{error}</p>
            <button type="button" className="explorer-retry" onClick={loadRoot}>
              Retry
            </button>
          </div>
        )}

        {workspace && !loadingRoot && !error && rootEntries.length === 0 && (
          <p className="explorer-status">Folder is empty (or contains only ignored files).</p>
        )}

        {workspace && !loadingRoot && !error && rootEntries.length > 0 && (
          <TreeBranch
            entries={rootEntries}
            depth={0}
            expanded={expanded}
            childrenMap={childrenMap}
            loadingDirs={loadingDirs}
            selectedPath={selectedPath}
            onToggleDir={handleToggleDir}
            onSelectFile={onSelectFile}
            onRequestRename={onRequestRename}
            onRequestDelete={onRequestDelete}
          />
        )}
      </div>
    </aside>
  );
}
