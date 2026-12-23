import { useCallback, useEffect, useMemo, useState } from "react";

import {
  createMemory,
  deprecateMemory,
  listMemories,
  updateMemory,
} from "../api/client";

const CATEGORIES = [
  "convention",
  "architecture_note",
  "decision",
  "development_experience",
  "task",
];

const PROJECT_ID = (
  typeof import.meta.env.VITE_PROJECT_ID === "string"
  && import.meta.env.VITE_PROJECT_ID.trim()
)
  ? import.meta.env.VITE_PROJECT_ID.trim()
  : "context-aware-dev-assistant";

const STATUS_BADGE_STYLE = {
  active: { color: "#4ade80", border: "#166534" },
  deprecated: { color: "#fbbf24", border: "#78350f" },
};

function statusBadge(status) {
  const style = STATUS_BADGE_STYLE[status] ?? STATUS_BADGE_STYLE.active;
  return {
    display: "inline-flex",
    alignItems: "center",
    gap: "6px",
    padding: "2px 8px",
    border: `1px solid ${style.border}`,
    borderRadius: 9999,
    background: style.border === "#166534" ? "#064e3b" : "#451a03",
    color: style.color,
    fontSize: "11px",
    fontWeight: 700,
    textTransform: "uppercase",
    letterSpacing: "0.05em",
  };
}

function short(value, length = 60) {
  if (!value) return "";
  return value.length > length ? `${value.slice(0, length)}…` : value;
}

function formatRelative(updatedAt) {
  if (!updatedAt) return "";
  try {
    const date = new Date(updatedAt);
    const now = new Date();
    const seconds = Math.floor((now - date) / 1000);
    if (seconds < 60) return "just now";
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes} min ago`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours}h ago`;
    const days = Math.floor(hours / 24);
    return `${days}d ago`;
  } catch (error) {
    return updatedAt;
  }
}

export default function MemoryInspector() {
  const [memories, setMemories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [includeDeprecated, setIncludeDeprecated] = useState(false);

  const [addOpen, setAddOpen] = useState(false);
  const [addForm, setAddForm] = useState({
    project_id: PROJECT_ID,
    category: "development_experience",
    description: "",
    experience: "",
    task_state: "",
  });
  const [addLoading, setAddLoading] = useState(false);
  const [addError, setAddError] = useState("");

  const [editId, setEditId] = useState(null);
  const [editForm, setEditForm] = useState({
    description: "",
    experience: "",
    task_state: "",
  });
  const [editLoading, setEditLoading] = useState(false);
  const [editError, setEditError] = useState("");

  const [deprecateTarget, setDeprecateTarget] = useState(null);

  const loadMemories = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const items = await listMemories({
        category: categoryFilter || undefined,
        includeDeprecated,
        projectId: PROJECT_ID,
      });
      setMemories(items);
    } catch (caughtError) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Could not load memories.",
      );
    } finally {
      setLoading(false);
    }
  }, [categoryFilter, includeDeprecated]);

  useEffect(() => {
    loadMemories();
  }, [loadMemories]);

  const visibleMemories = useMemo(() => memories, [memories]);

  async function handleAddSubmit(event) {
    event.preventDefault();
    setAddError("");
    setAddLoading(true);
    try {
      const payload = {
        project_id: addForm.project_id.trim(),
        category: addForm.category,
        description: addForm.description.trim(),
        experience: addForm.experience.trim(),
        task_state: addForm.task_state || undefined,
      };
      await createMemory(payload);
      setAddOpen(false);
      setAddForm({
        project_id: PROJECT_ID,
        category: "development_experience",
        description: "",
        experience: "",
        task_state: "",
      });
      await loadMemories();
    } catch (caughtError) {
      setAddError(
        caughtError instanceof Error
          ? caughtError.message
          : "Failed to create memory.",
      );
    } finally {
      setAddLoading(false);
    }
  }

  async function handleEditSubmit(id, event) {
    event.preventDefault();
    setEditError("");
    setEditLoading(true);
    try {
      await updateMemory(id, {
        description: editForm.description.trim(),
        experience: editForm.experience.trim(),
        task_state: editForm.task_state || undefined,
      });
      setEditId(null);
      setEditForm({ description: "", experience: "", task_state: "" });
      await loadMemories();
    } catch (caughtError) {
      setEditError(
        caughtError instanceof Error
          ? caughtError.message
          : "Failed to update memory.",
      );
    } finally {
      setEditLoading(false);
    }
  }

  async function handleDeprecate(id) {
    setDeprecateTarget(null);
    try {
      await deprecateMemory(id);
      await loadMemories();
    } catch (caughtError) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Failed to deprecate memory.",
      );
    }
  }

  function openEdit(memory) {
    setEditId(memory.id);
    setEditForm({
      description: memory.description ?? "",
      experience: memory.experience ?? "",
      task_state: memory.task_state ?? "",
    });
    setEditError("");
  }

  return (
    <div className="memory-inspector">
      <div className="placeholder-header">
        <div>
          <p className="panel-eyebrow">Persistent Memory</p>
          <h1 className="view-title">Memory Inspector</h1>
          <p className="view-subtitle">
            Browse, filter, add, edit, and soft-deprecate project memories.
          </p>
        </div>
        <span className="status-pill">Part 3 · Inspector</span>
      </div>

      {error && (
        <div role="alert" className="explorer-error">
          <p className="placeholder-text">{error}</p>
          <button type="button" className="explorer-retry" onClick={loadMemories}>
            Retry
          </button>
        </div>
      )}

      <div className="memory-filters">
        <label style={{ display: "flex", alignItems: "center", gap: 8, color: "#cbd5e1", fontSize: 13 }}>
          <select
            value={categoryFilter}
            onChange={(event) => setCategoryFilter(event.target.value)}
            disabled={loading}
            style={{
              padding: "4px 8px",
              border: "1px solid #334155",
              borderRadius: 6,
              background: "#0f172a",
              color: "#e2e8f0",
              fontSize: 12,
            }}
          >
            <option value="">All categories</option>
            {CATEGORIES.map((category) => (
              <option key={category} value={category}>{category}</option>
            ))}
          </select>
        </label>

        <label style={{ display: "flex", alignItems: "center", gap: 8, color: "#cbd5e1", fontSize: 13 }}>
          <input
            type="checkbox"
            checked={includeDeprecated}
            onChange={(event) => setIncludeDeprecated(event.target.checked)}
            disabled={loading}
            style={{ width: 16, height: 16, accentColor: "#0284c7" }}
          />
          Include deprecated
        </label>

        <button
          type="button"
          className="icon-button"
          onClick={loadMemories}
          disabled={loading}
          aria-label="Refresh memory list"
        >
          ↻
        </button>
      </div>

      {loading && (
        <p role="status" className="explorer-status">Loading memories…</p>
      )}

      {!loading && visibleMemories.length === 0 && (
        <div className="placeholder-card is-compact">
          <p className="placeholder-title">No memories</p>
          <p className="placeholder-text">
            This project has no memories matching the current filters.
          </p>
        </div>
      )}

      {!loading && visibleMemories.length > 0 && (
        <div className="memory-list">
          {visibleMemories.map((memory) => {
            const isTask = memory.category === "task";
            const isEditing = editId === memory.id;
            const isActive = memory.status === "active";

            return (
              <div key={memory.id} className="memory-card">
                <header className="memory-card-header">
                  <div style={{ display: "flex", alignItems: "baseline", gap: 10, flexWrap: "wrap" }}>
                    <span style={{ fontWeight: 700, color: "#f8fafc", fontSize: 13, minWidth: 20 }}>{memory.id}</span>
                    <span style={{ color: "#94a3b8", fontSize: 11, textTransform: "uppercase", letterSpacing: "0.05em" }}>{memory.category}</span>
                    <span style={statusBadge(memory.status)}>{memory.status}</span>
                  </div>
                </header>

                <div className="memory-card-body">
                  <p style={{ margin: "0 0 10px", color: "#e2e8f0", fontSize: 13, whiteSpace: "pre-wrap", lineHeight: 1.5 }}>
                    {memory.description}
                  </p>
                  <p style={{ margin: "0 0 12px", color: "#cbd5e1", fontSize: 12, whiteSpace: "pre-wrap", lineHeight: 1.4 }}>
                    {memory.experience}
                  </p>

                  <div className="memory-meta">
                    {memory.use_count != null && (
                      <span className="meta-chip">uses: {memory.use_count}</span>
                    )}
                    {memory.source_task_id && (
                      <span className="meta-chip" title={memory.source_task_id}>task: {short(memory.source_task_id)}</span>
                    )}
                    {isTask && memory.task_state && (
                      <span className="meta-chip">state: {memory.task_state}</span>
                    )}
                    <span className="meta-chip" title={memory.updated_at}>{formatRelative(memory.updated_at)}</span>
                  </div>
                </div>

                <footer className="memory-card-footer">
                  {!isEditing ? (
                    <>
                      <button
                        type="button"
                        disabled={!isActive || loading}
                        onClick={() => openEdit(memory)}
                        style={{
                          padding: "4px 10px",
                          border: "1px solid #334155",
                          borderRadius: 6,
                          background: "#0f172a",
                          color: "#cbd5e1",
                          fontSize: 12,
                          cursor: isActive ? "pointer" : "not-allowed",
                          opacity: isActive ? 1 : 0.6,
                        }}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        disabled={!isActive || loading}
                        onClick={() => setDeprecateTarget(memory.id)}
                        style={{
                          padding: "4px 10px",
                          border: "1px solid #78350f",
                          borderRadius: 6,
                          background: "#451a03",
                          color: "#fbbf24",
                          fontSize: 12,
                          fontWeight: 600,
                          cursor: isActive ? "pointer" : "not-allowed",
                          opacity: isActive ? 1 : 0.6,
                        }}
                      >
                        Deprecate
                      </button>
                    </>
                  ) : (
                    <form onSubmit={(event) => handleEditSubmit(memory.id, event)} style={{ display: "flex", flexDirection: "column", gap: 8, width: "100%" }}>
                      <label style={{ display: "flex", flexDirection: "column", gap: 4, color: "#cbd5e1", fontSize: 12, fontWeight: 600 }}>
                        Description
                        <textarea
                          value={editForm.description}
                          onChange={(event) => setEditForm({ ...editForm, description: event.target.value })}
                          rows={2}
                          disabled={editLoading}
                          style={{
                            padding: "6px 8px",
                            border: "1px solid #334155",
                            borderRadius: 6,
                            background: "#020617",
                            color: "#e2e8f0",
                            fontSize: 12,
                            resize: "vertical",
                          }}
                        />
                      </label>
                      <label style={{ display: "flex", flexDirection: "column", gap: 4, color: "#cbd5e1", fontSize: 12, fontWeight: 600 }}>
                        Experience
                        <textarea
                          value={editForm.experience}
                          onChange={(event) => setEditForm({ ...editForm, experience: event.target.value })}
                          rows={2}
                          disabled={editLoading}
                          style={{
                            padding: "6px 8px",
                            border: "1px solid #334155",
                            borderRadius: 6,
                            background: "#020617",
                            color: "#e2e8f0",
                            fontSize: 12,
                            resize: "vertical",
                          }}
                        />
                      </label>
                      {isTask && (
                        <label style={{ display: "flex", flexDirection: "column", gap: 4, color: "#cbd5e1", fontSize: 12, fontWeight: 600 }}>
                          Task state
                          <select
                            value={editForm.task_state}
                            onChange={(event) => setEditForm({ ...editForm, task_state: event.target.value })}
                            disabled={editLoading}
                            style={{
                              padding: "4px 8px",
                              border: "1px solid #334155",
                              borderRadius: 6,
                              background: "#0f172a",
                              color: "#e2e8f0",
                              fontSize: 12,
                            }}
                          >
                            <option value="">(unchanged)</option>
                            <option value="open">open</option>
                            <option value="in_progress">in_progress</option>
                            <option value="resolved">resolved</option>
                          </select>
                        </label>
                      )}
                      {editError && (
                        <p style={{ margin: 0, color: "#f87171", fontSize: 12 }}>{editError}</p>
                      )}
                      <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 4 }}>
                        <button
                          type="button"
                          disabled={editLoading}
                          onClick={() => { setEditId(null); setEditError(""); }}
                          style={{ padding: "4px 10px", border: "1px solid #334155", borderRadius: 6, background: "#0f172a", color: "#94a3b8", fontSize: 12 }}
                        >
                          Cancel
                        </button>
                        <button
                          type="submit"
                          disabled={editLoading}
                          style={{ padding: "4px 10px", border: 0, borderRadius: 6, background: "#0284c7", color: "#fff", fontSize: 12, fontWeight: 700 }}
                        >
                          Save
                        </button>
                      </div>
                    </form>
                  )}
                </footer>
              </div>
            );
          })}
        </div>
      )}

      <div className="memory-actions">
        <button
          type="button"
          onClick={() => { setAddOpen(true); setAddError(""); }}
          disabled={loading}
          style={{
            padding: "6px 14px",
            border: "1px solid #075985",
            borderRadius: 8,
            background: "#0f253a",
            color: "#7dd3fc",
            fontSize: 13,
            fontWeight: 600,
            cursor: loading ? "not-allowed" : "pointer",
          }}
        >
          Add memory
        </button>
      </div>

      {deprecateTarget && (
        <div className="memory-inspector-backdrop" onClick={(event) => { if (event.target === event.currentTarget) setDeprecateTarget(null); }}>
          <div className="memory-inspector-modal" style={{ width: 420 }}>
            <header className="memory-inspector-header">
              <h3 style={{ margin: 0, color: "#f8fafc", fontSize: 16 }}>Deprecate memory</h3>
              <button type="button" onClick={() => setDeprecateTarget(null)} style={{ background: 0, border: 0, color: "#94a3b8", cursor: "pointer", padding: 4 }}>×</button>
            </header>
            <p style={{ color: "#cbd5e1", fontSize: 13, margin: "0 0 14px", lineHeight: 1.5 }}>
              Soft-deprecating this memory marks it as deprecated. It will no longer be retrieved, but its history is kept. This action cannot be undone from this panel.
            </p>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button
                type="button"
                onClick={() => setDeprecateTarget(null)}
                style={{ padding: "6px 14px", border: "1px solid #334155", borderRadius: 6, background: "#0f172a", color: "#94a3b8", fontSize: 13 }}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => handleDeprecate(deprecateTarget)}
                style={{ padding: "6px 14px", border: 0, borderRadius: 6, background: "#78350f", color: "#fecaca", fontSize: 13, fontWeight: 700 }}
              >
                Confirm deprecate
              </button>
            </div>
          </div>
        </div>
      )}

      {addOpen && (
        <div className="memory-inspector-backdrop" onClick={(event) => { if (event.target === event.currentTarget) setAddOpen(false); }}>
          <div className="memory-inspector-modal" style={{ width: 520 }}>
            <header className="memory-inspector-header">
              <h3 style={{ margin: 0, color: "#f8fafc", fontSize: 16 }}>Add memory</h3>
              <button type="button" onClick={() => setAddOpen(false)} style={{ background: 0, border: 0, color: "#94a3b8", cursor: "pointer", padding: 4 }}>×</button>
            </header>
            <form onSubmit={handleAddSubmit} style={{ display: "flex", flexDirection: "column", gap: 10, padding: "0 20px 16px" }}>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <label style={{ display: "flex", flexDirection: "column", gap: 4, color: "#cbd5e1", fontSize: 12, fontWeight: 600 }}>
                  Project
                  <input
                    value={addForm.project_id}
                    onChange={(event) => setAddForm({ ...addForm, project_id: event.target.value })}
                    disabled={addLoading}
                    style={{ padding: "6px 8px", border: "1px solid #334155", borderRadius: 6, background: "#020617", color: "#e2e8f0", fontSize: 12 }}
                  />
                </label>
                <label style={{ display: "flex", flexDirection: "column", gap: 4, color: "#cbd5e1", fontSize: 12, fontWeight: 600 }}>
                  Category
                  <select
                    value={addForm.category}
                    onChange={(event) => {
                      const nextCategory = event.target.value;
                      setAddForm({
                        ...addForm,
                        category: nextCategory,
                        task_state: nextCategory === "task" ? addForm.task_state : "",
                      });
                    }}
                    disabled={addLoading}
                    style={{ padding: "6px 8px", border: "1px solid #334155", borderRadius: 6, background: "#0f172a", color: "#e2e8f0", fontSize: 12 }}
                  >
                    {CATEGORIES.map((category) => (
                      <option key={category} value={category}>{category}</option>
                    ))}
                  </select>
                </label>
              </div>
              <label style={{ display: "flex", flexDirection: "column", gap: 4, color: "#cbd5e1", fontSize: 12, fontWeight: 600 }}>
                Description (max 300 chars)
                <textarea
                  value={addForm.description}
                  onChange={(event) => setAddForm({ ...addForm, description: event.target.value })}
                  rows={2}
                  disabled={addLoading}
                  style={{ padding: "6px 8px", border: "1px solid #334155", borderRadius: 6, background: "#020617", color: "#e2e8f0", fontSize: 12, resize: "vertical" }}
                />
              </label>
              <label style={{ display: "flex", flexDirection: "column", gap: 4, color: "#cbd5e1", fontSize: 12, fontWeight: 600 }}>
                Experience (max 600 chars)
                <textarea
                  value={addForm.experience}
                  onChange={(event) => setAddForm({ ...addForm, experience: event.target.value })}
                  rows={3}
                  disabled={addLoading}
                  style={{ padding: "6px 8px", border: "1px solid #334155", borderRadius: 6, background: "#020617", color: "#e2e8f0", fontSize: 12, resize: "vertical" }}
                />
              </label>
              {addForm.category === "task" && (
                <label style={{ display: "flex", flexDirection: "column", gap: 4, color: "#cbd5e1", fontSize: 12, fontWeight: 600 }}>
                  Task state (optional)
                  <select
                    value={addForm.task_state}
                    onChange={(event) => setAddForm({ ...addForm, task_state: event.target.value })}
                    disabled={addLoading}
                    style={{ padding: "6px 8px", border: "1px solid #334155", borderRadius: 6, background: "#0f172a", color: "#e2e8f0", fontSize: 12 }}
                  >
                    <option value="">(none)</option>
                    <option value="open">open</option>
                    <option value="in_progress">in_progress</option>
                    <option value="resolved">resolved</option>
                  </select>
                </label>
              )}
              {addError && <p style={{ margin: 0, color: "#f87171", fontSize: 12 }}>{addError}</p>}
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
                <button
                  type="button"
                  disabled={addLoading}
                  onClick={() => setAddOpen(false)}
                  style={{ padding: "6px 14px", border: "1px solid #334155", borderRadius: 6, background: "#0f172a", color: "#94a3b8", fontSize: 13 }}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={addLoading}
                  style={{ padding: "6px 14px", border: 0, borderRadius: 6, background: "#0284c7", color: "#fff", fontSize: 13, fontWeight: 700 }}
                >
                  Create
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
