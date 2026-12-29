import { useState } from "react";

export default function WelcomeScreen({
  recentWorkspaces,
  sampleWorkspace,
  opening,
  error,
  onRequestOpen,
}) {
  const [folderPath, setFolderPath] = useState("");

  function handleSubmit(event) {
    event.preventDefault();
    if (!folderPath.trim() || opening) return;
    onRequestOpen(folderPath.trim());
  }

  return (
    <div className="wb-welcome">
      <div className="wb-welcome-inner">
        <p className="panel-eyebrow">Context-Aware Dev Assistant</p>
        <h1 className="wb-welcome-title">Open a folder to get started</h1>
        <p className="wb-welcome-subtitle">
          Browse files, edit code, inspect persistent memories, and run the
          coding agent scoped to that folder.
        </p>

        <div className="wb-trust-banner" role="note">
          <strong>Security notice:</strong> The agent can read, modify, and
          execute code/tests inside the opened folder. Only open trusted
          folders.
        </div>

        <form className="wb-open-form" onSubmit={handleSubmit}>
          <label className="wb-open-label" htmlFor="wb-folder-input">
            Absolute folder path
          </label>
          <div className="wb-open-row">
            <input
              id="wb-folder-input"
              type="text"
              className="wb-open-input"
              value={folderPath}
              onChange={(event) => setFolderPath(event.target.value)}
              placeholder="C:\Users\you\projects\my-app"
              disabled={opening}
              autoComplete="off"
              spellCheck="false"
            />
            <button
              type="submit"
              className="wb-primary-btn"
              disabled={!folderPath.trim() || opening}
            >
              {opening ? "Opening…" : "Open Folder"}
            </button>
          </div>
          {error && (
            <p role="alert" className="wb-form-error">
              {error}
            </p>
          )}
        </form>

        {sampleWorkspace && (
          <section className="wb-welcome-section">
            <h2 className="wb-section-heading">Sample Workspace</h2>
            <button
              type="button"
              className="wb-folder-card is-sample"
              disabled={opening}
              onClick={() => onRequestOpen(sampleWorkspace.path)}
            >
              <span className="wb-folder-card-name">
                {sampleWorkspace.name}
                <span className="wb-sample-tag">Sample</span>
              </span>
              <code className="wb-folder-card-path">{sampleWorkspace.path}</code>
            </button>
          </section>
        )}

        {recentWorkspaces.length > 0 && (
          <section className="wb-welcome-section">
            <h2 className="wb-section-heading">Recent Folders</h2>
            <ul className="wb-recent-list">
              {recentWorkspaces.map((item) => (
                <li key={item.path}>
                  <button
                    type="button"
                    className="wb-folder-card"
                    disabled={opening}
                    onClick={() => onRequestOpen(item.path)}
                  >
                    <span className="wb-folder-card-name">{item.name}</span>
                    <code className="wb-folder-card-path">{item.path}</code>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
