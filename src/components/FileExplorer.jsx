import { useCallback, useEffect, useMemo, useState } from "react";

import { getFileContent, listFiles } from "../api/client";

function groupFilesByFolder(files) {
  const rootFiles = [];
  const folders = new Map();

  for (const fullPath of files) {
    const idx = fullPath.indexOf("/");
    if (idx === -1) {
      rootFiles.push({ path: fullPath, name: fullPath });
    } else {
      const folder = fullPath.slice(0, idx);
      const name = fullPath.slice(idx + 1);
      if (!folders.has(folder)) folders.set(folder, []);
      folders.get(folder).push({ path: fullPath, name });
    }
  }

  return {
    rootFiles,
    folders: Array.from(folders.entries()).sort(([a], [b]) =>
      a.localeCompare(b),
    ),
  };
}

export default function FileExplorer({ onClose }) {
  const [files, setFiles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [collapsedFolders, setCollapsedFolders] = useState({});

  const [viewerOpen, setViewerOpen] = useState(false);
  const [selectedPath, setSelectedPath] = useState("");
  const [fileContent, setFileContent] = useState("");
  const [fileLoading, setFileLoading] = useState(false);
  const [fileError, setFileError] = useState("");

  const loadFiles = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const items = await listFiles();
      setFiles(items);
    } catch (caughtError) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Could not load workspace files.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadFiles();
  }, [loadFiles]);

  useEffect(() => {
    if (!viewerOpen) return;
    function onKeyDown(event) {
      if (event.key === "Escape") {
        setViewerOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [viewerOpen]);

  const grouped = useMemo(() => groupFilesByFolder(files), [files]);

  async function handleSelectFile(path) {
    setSelectedPath(path);
    setViewerOpen(true);
    setFileLoading(true);
    setFileError("");
    setFileContent("");
    try {
      const data = await getFileContent(path);
      setFileContent(typeof data.content === "string" ? data.content : "");
    } catch (caughtError) {
      setFileError(
        caughtError instanceof Error
          ? caughtError.message
          : "Could not load file contents.",
      );
    } finally {
      setFileLoading(false);
    }
  }

  function toggleFolder(folder) {
    setCollapsedFolders((prev) => ({ ...prev, [folder]: !prev[folder] }));
  }

  const lineCount =
    fileContent === "" ? 0 : fileContent.split(/\r?\n/).length;

  return (
    <>
      <aside
        id="file-explorer-sidebar"
        aria-label="Workspace file explorer"
        className="file-explorer"
      >
        <div className="file-explorer-header">
          <div>
            <p className="panel-eyebrow">Workspace</p>
            <h2 className="file-explorer-title">File Explorer</h2>
          </div>
          <div className="file-explorer-actions">
            <button
              type="button"
              className="icon-button"
              onClick={loadFiles}
              disabled={loading}
              aria-label="Refresh file list"
              title="Refresh file list"
            >
              ↻
            </button>
            <button
              type="button"
              className="icon-button"
              onClick={onClose}
              aria-label="Collapse file explorer"
              title="Collapse file explorer"
            >
              ×
            </button>
          </div>
        </div>

        <div className="file-explorer-body">
          {loading && (
            <p role="status" className="explorer-status">
              Loading workspace files...
            </p>
          )}

          {!loading && error && (
            <div role="alert" className="explorer-error">
              <p className="placeholder-text">{error}</p>
              <button
                type="button"
                className="explorer-retry"
                onClick={loadFiles}
              >
                Retry
              </button>
            </div>
          )}

          {!loading && !error && files.length === 0 && (
            <div className="placeholder-card is-compact">
              <p className="placeholder-title">No workspace files</p>
              <p className="placeholder-text">
                The workspace folder is currently empty.
              </p>
            </div>
          )}

          {!loading && !error && files.length > 0 && (
            <nav aria-label="Project files" className="file-tree">
              {grouped.folders.map(([folder, entries]) => {
                const isCollapsed = Boolean(collapsedFolders[folder]);
                return (
                  <div key={folder} className="file-folder">
                    <button
                      type="button"
                      className="folder-toggle"
                      aria-expanded={!isCollapsed}
                      onClick={() => toggleFolder(folder)}
                    >
                      <span aria-hidden="true" className="folder-caret">
                        {isCollapsed ? "▸" : "▾"}
                      </span>
                      <span className="folder-name">{folder}/</span>
                      <span className="folder-count">{entries.length}</span>
                    </button>
                    {!isCollapsed && (
                      <ul className="file-list is-nested">
                        {entries.map((file) => (
                          <li key={file.path}>
                            <button
                              type="button"
                              className={`file-item${
                                viewerOpen && selectedPath === file.path
                                  ? " is-selected"
                                  : ""
                              }`}
                              title={file.path}
                              onClick={() => handleSelectFile(file.path)}
                            >
                              {file.name}
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                );
              })}

              {grouped.rootFiles.length > 0 && (
                <ul className="file-list">
                  {grouped.rootFiles.map((file) => (
                    <li key={file.path}>
                      <button
                        type="button"
                        className={`file-item${
                          viewerOpen && selectedPath === file.path
                            ? " is-selected"
                            : ""
                        }`}
                        title={file.path}
                        onClick={() => handleSelectFile(file.path)}
                      >
                        {file.name}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </nav>
          )}
        </div>
      </aside>

      {viewerOpen && (
        <div
          className="file-viewer-backdrop"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              setViewerOpen(false);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`File preview: ${selectedPath}`}
            className="file-viewer-modal"
          >
            <header className="file-viewer-header">
              <div className="file-viewer-meta">
                <p className="panel-eyebrow">Read-only preview</p>
                <code className="file-viewer-path">{selectedPath}</code>
                {!fileLoading && !fileError && (
                  <span className="file-viewer-lines">
                    {lineCount} {lineCount === 1 ? "line" : "lines"}
                  </span>
                )}
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setViewerOpen(false)}
                aria-label="Close file viewer"
                title="Close file viewer"
              >
                ×
              </button>
            </header>

            <div className="file-viewer-body">
              {fileLoading && (
                <p role="status" className="explorer-status">
                  Loading file contents...
                </p>
              )}
              {!fileLoading && fileError && (
                <div role="alert" className="explorer-error">
                  <p className="placeholder-text">{fileError}</p>
                </div>
              )}
              {!fileLoading && !fileError && (
                <pre className="file-viewer-code">
                  <code>{fileContent || "(empty file)"}</code>
                </pre>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
