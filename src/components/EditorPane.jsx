import { useEffect, useRef } from "react";
import Editor from "@monaco-editor/react";

const EXT_LANG = {
  py: "python",
  js: "javascript",
  mjs: "javascript",
  cjs: "javascript",
  jsx: "javascript",
  ts: "typescript",
  tsx: "typescript",
  json: "json",
  md: "markdown",
  css: "css",
  html: "html",
  htm: "html",
  xml: "xml",
  yml: "yaml",
  yaml: "yaml",
  toml: "ini",
  ini: "ini",
  sql: "sql",
  sh: "shell",
  bash: "shell",
  ps1: "powershell",
  txt: "plaintext",
};

function detectLanguage(filePath) {
  if (!filePath) return "plaintext";
  const name = filePath.split("/").pop() || "";
  const dot = name.lastIndexOf(".");
  if (dot === -1) return "plaintext";
  const ext = name.slice(dot + 1).toLowerCase();
  return EXT_LANG[ext] || "plaintext";
}

export default function EditorPane({
  tabs,
  activeTabPath,
  savingPath,
  conflict,
  saveError,
  onSelectTab,
  onCloseTab,
  onChangeContent,
  onSaveTab,
  onReloadTab,
  onOverwriteConflict,
  onDismissConflict,
}) {
  const activeTab = tabs.find((t) => t.path === activeTabPath) || null;
  const saveHandlerRef = useRef(onSaveTab);
  const activePathRef = useRef(activeTabPath);
  const editorRef = useRef(null);
  const monacoRef = useRef(null);

  useEffect(() => {
    saveHandlerRef.current = onSaveTab;
  }, [onSaveTab]);

  useEffect(() => {
    activePathRef.current = activeTabPath;
  }, [activeTabPath]);

  // Keep Monaco model EOL synced with the file's original line endings.
  useEffect(() => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    if (!editor || !monaco || !activeTab) return;
    const model = editor.getModel();
    if (!model) return;
    const desired =
      activeTab.lineEnding === "CRLF"
        ? monaco.editor.EndOfLineSequence.CRLF
        : monaco.editor.EndOfLineSequence.LF;
    if (model.getEndOfLineSequence() !== desired) {
      model.setEOL(desired);
    }
  }, [activeTab?.path, activeTab?.lineEnding]);

  function handleEditorMount(editor, monaco) {
    editorRef.current = editor;
    monacoRef.current = monaco;
    editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => {
      const path = activePathRef.current;
      if (path) saveHandlerRef.current(path);
    });
  }

  if (tabs.length === 0) {
    return (
      <div className="wb-editor-placeholder">
        <p className="panel-eyebrow">Editor</p>
        <h2 className="wb-editor-file">No file open</h2>
        <p className="placeholder-text">
          Select a file from the Explorer tree, or create a new file.
        </p>
      </div>
    );
  }

  const isDirty = activeTab && activeTab.content !== activeTab.savedContent;
  const isSaving = activeTab && savingPath === activeTab.path;
  const activeConflict =
    conflict && activeTab && conflict.path === activeTab.path ? conflict : null;

  return (
    <div className="wb-editor-pane">
      <div className="wb-tab-bar">
        <div className="wb-tab-list" role="tablist" aria-label="Open files">
          {tabs.map((tab) => {
            const selected = tab.path === activeTabPath;
            const dirty = tab.content !== tab.savedContent;
            return (
              <div
                key={tab.path}
                className={`wb-editor-tab${selected ? " is-active" : ""}`}
                role="tab"
                aria-selected={selected}
                title={tab.path}
              >
                <button
                  type="button"
                  className="wb-editor-tab-btn"
                  onClick={() => onSelectTab(tab.path)}
                >
                  {dirty && (
                    <span
                      className="wb-dirty-dot"
                      aria-label="Unsaved changes"
                      title="Unsaved changes"
                    >
                      ●
                    </span>
                  )}
                  <span className="wb-editor-tab-name">{tab.name}</span>
                </button>
                <button
                  type="button"
                  className="wb-editor-tab-close"
                  aria-label={`Close ${tab.name}`}
                  title={`Close ${tab.name}`}
                  onClick={() => onCloseTab(tab.path)}
                >
                  ×
                </button>
              </div>
            );
          })}
        </div>

        {activeTab && !activeTab.loading && !activeTab.error && (
          <div className="wb-tab-actions">
            {activeTab.lineEnding && activeTab.lineEnding !== "NONE" && (
              <span className="wb-eol-badge" title="File line endings">
                {activeTab.lineEnding}
              </span>
            )}
            <button
              type="button"
              className="wb-save-btn"
              disabled={!isDirty || isSaving}
              onClick={() => onSaveTab(activeTab.path)}
              title="Save (Ctrl+S)"
            >
              {isSaving ? "Saving…" : "Save"}
            </button>
          </div>
        )}
      </div>

      {activeConflict && (
        <div className="wb-conflict-banner" role="alert">
          <span>
            <strong>Save conflict:</strong>{" "}
            <code>{activeConflict.path}</code> changed on disk since you opened it.
          </span>
          <div className="wb-conflict-actions">
            <button
              type="button"
              className="wb-secondary-btn"
              onClick={() => onReloadTab(activeConflict.path)}
            >
              Reload from Disk
            </button>
            <button
              type="button"
              className="wb-danger-btn"
              onClick={() => onOverwriteConflict(activeConflict.path, activeConflict.currentVersion)}
            >
              Overwrite Disk
            </button>
            <button
              type="button"
              className="wb-top-btn"
              onClick={onDismissConflict}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {saveError && !activeConflict && (
        <div className="wb-save-error" role="alert">
          {saveError}
        </div>
      )}

      <div className="wb-editor-canvas">
        {!activeTab && (
          <p className="explorer-status" style={{ padding: 16 }}>
            Select an open tab.
          </p>
        )}

        {activeTab && activeTab.loading && (
          <p role="status" className="explorer-status" style={{ padding: 16 }}>
            Loading <code>{activeTab.path}</code>…
          </p>
        )}

        {activeTab && !activeTab.loading && activeTab.error && (
          <div role="alert" className="explorer-error" style={{ margin: 16 }}>
            <p className="placeholder-text">{activeTab.error}</p>
          </div>
        )}

        {activeTab && !activeTab.loading && !activeTab.error && (
          <Editor
            path={activeTab.path}
            language={detectLanguage(activeTab.path)}
            value={activeTab.content}
            theme="vs-dark"
            onMount={handleEditorMount}
            onChange={(nextValue) => onChangeContent(activeTab.path, nextValue ?? "")}
            options={{
              automaticLayout: true,
              fontSize: 13,
              minimap: { enabled: false },
              scrollBeyondLastLine: false,
              tabSize: 4,
              wordWrap: "off",
            }}
          />
        )}
      </div>
    </div>
  );
}
