import { useCallback, useEffect, useState } from "react";

import { listRuns } from "../api/client";

const LIMIT_OPTIONS = [10, 20, 50];

const TIMING_FIELDS = [
  { key: "retrieval_ms", label: "Retrieval" },
  { key: "agent_ms", label: "Agent" },
  { key: "memory_write_ms", label: "Memory write" },
  { key: "total_ms", label: "Total" },
];

function formatMetric(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return value.toFixed(3);
}

function formatMs(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return `${value.toFixed(2)} ms`;
}

function formatTimestamp(ts) {
  if (!ts) return "—";
  const normalized = ts.includes("T") ? ts : `${ts.replace(" ", "T")}Z`;
  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) return ts;
  return parsed.toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

function shortId(value) {
  if (!value) return "—";
  return value.length > 12 ? `${value.slice(0, 8)}…${value.slice(-4)}` : value;
}

function statusClass(status) {
  if (status === "completed") return "is-completed";
  if (status === "failed") return "is-failed";
  return "is-neutral";
}

function actionClass(action) {
  const normalized = String(action || "").toUpperCase();
  if (normalized === "ADD") return "is-add";
  if (normalized === "EDIT") return "is-edit";
  if (normalized === "DEPRECATE") return "is-deprecate";
  return "is-neutral";
}

function TimingChips({ timings }) {
  if (!timings || typeof timings !== "object") return null;
  const items = TIMING_FIELDS.map(({ key, label }) => ({
    key,
    label,
    formatted: formatMs(timings[key]),
  })).filter((item) => item.formatted !== null);

  if (items.length === 0) return null;

  return (
    <div className="rh-timings" aria-label="Phase timings">
      {items.map(({ key, label, formatted }) => (
        <span
          key={key}
          className={`rh-timing-chip${key === "total_ms" ? " is-total" : ""}`}
        >
          <span className="rh-timing-label">{label}</span>
          <code className="rh-timing-value">{formatted}</code>
        </span>
      ))}
    </div>
  );
}

function RetrievalDetailsTable({ details, legacyIds }) {
  if (!Array.isArray(details) || details.length === 0) {
    const legacyCount = Array.isArray(legacyIds) ? legacyIds.length : 0;
    return (
      <p className="rh-empty-details">
        {legacyCount > 0
          ? `No per-hit retrieval scores recorded for this legacy run (${legacyCount} injected IDs: ${legacyIds.join(", ")}).`
          : "No retrieval details recorded for this run."}
      </p>
    );
  }

  return (
    <div className="rh-table-wrap">
      <table className="rh-table">
        <thead>
          <tr>
            <th scope="col">ID</th>
            <th scope="col">Category</th>
            <th scope="col" className="is-num">Score</th>
            <th scope="col" className="is-num">Cosine</th>
            <th scope="col" className="is-num">BM25</th>
            <th scope="col" className="is-num">Recency</th>
          </tr>
        </thead>
        <tbody>
          {details.map((hit, idx) => (
            <tr key={`${hit?.id ?? "row"}-${idx}`}>
              <td>
                <code className="rh-code">#{hit?.id ?? "—"}</code>
              </td>
              <td>
                <span className="rh-category-tag">{hit?.category || "—"}</span>
              </td>
              <td className="is-num">{formatMetric(hit?.score)}</td>
              <td className="is-num">{formatMetric(hit?.cosine)}</td>
              <td className="is-num">{formatMetric(hit?.bm25)}</td>
              <td className="is-num">{formatMetric(hit?.recency)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function RunHistory() {
  const [limit, setLimit] = useState(20);
  const [runs, setRuns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [expandedIds, setExpandedIds] = useState({});

  const loadRuns = useCallback(async (selectedLimit) => {
    setLoading(true);
    setError("");
    try {
      const items = await listRuns(selectedLimit);
      setRuns(items);
    } catch (caughtError) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Could not load run history.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRuns(limit);
  }, [limit, loadRuns]);

  function toggleExpanded(runId) {
    setExpandedIds((prev) => ({ ...prev, [runId]: !prev[runId] }));
  }

  return (
    <div className="rh-view">
      <header className="rh-header">
        <div>
          <p className="rh-eyebrow">Observability</p>
          <h1 className="rh-title">Run History</h1>
          <p className="rh-subtitle">
            Inspect recent agent runs, recorded memory updates, phase timings,
            and retrieval breakdown.
          </p>
        </div>

        <div className="rh-controls">
          {!loading && !error && (
            <span className="rh-count-pill">
              {runs.length} {runs.length === 1 ? "run" : "runs"}
            </span>
          )}
          <label className="rh-limit-label" htmlFor="rh-limit-select">
            Limit
            <select
              id="rh-limit-select"
              className="rh-select"
              value={limit}
              disabled={loading}
              onChange={(event) => setLimit(Number(event.target.value))}
            >
              {LIMIT_OPTIONS.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="rh-refresh-btn"
            onClick={() => loadRuns(limit)}
            disabled={loading}
          >
            {loading ? "Loading…" : "Refresh"}
          </button>
        </div>
      </header>

      {loading && (
        <p role="status" className="rh-status-msg">
          Loading recent runs…
        </p>
      )}

      {!loading && error && (
        <div role="alert" className="rh-error-card">
          <p>{error}</p>
          <button
            type="button"
            className="rh-retry-btn"
            onClick={() => loadRuns(limit)}
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !error && runs.length === 0 && (
        <div className="rh-empty-card">
          <p className="rh-empty-title">No runs recorded yet</p>
          <p className="rh-empty-text">
            Execute a task in the Workspace / Agent tab to record execution
            timings and retrieval details here.
          </p>
        </div>
      )}

      {!loading && !error && runs.length > 0 && (
        <ul className="rh-list" aria-label="Recent agent runs">
          {runs.map((run) => {
            const displayId = run.task_id || run.id;
            const idLabel = run.task_id ? "Task" : "Run";
            const details = Array.isArray(run.retrieval_details)
              ? run.retrieval_details
              : [];
            const updates = Array.isArray(run.memory_updates)
              ? run.memory_updates.filter(
                  (u) => u && String(u.action || "").toUpperCase() !== "NOOP",
                )
              : [];
            const isExpanded = Boolean(expandedIds[run.id]);
            const stepCount = Number.isFinite(run.step_count)
              ? run.step_count
              : 0;

            return (
              <li key={run.id} className="rh-card">
                <div className="rh-card-top">
                  <div className="rh-card-badges">
                    <span className={`rh-status-badge ${statusClass(run.status)}`}>
                      {run.status || "unknown"}
                    </span>
                    <span className="rh-meta-pill">
                      {stepCount} {stepCount === 1 ? "step" : "steps"}
                    </span>
                    <span className="rh-id-pill" title={`${idLabel} ID: ${displayId}`}>
                      {idLabel} <code>{shortId(displayId)}</code>
                    </span>
                  </div>
                  <time className="rh-timestamp" dateTime={run.timestamp || undefined}>
                    {formatTimestamp(run.timestamp)}
                  </time>
                </div>

                <p className="rh-request" title={run.request || ""}>
                  {run.request || "(no request text)"}
                </p>

                <TimingChips timings={run.timings_ms} />

                {updates.length > 0 && (
                  <div className="rh-updates" aria-label="Recorded memory updates">
                    <span className="rh-section-label">Memory updates</span>
                    <ul className="rh-update-list">
                      {updates.map((u, idx) => (
                        <li
                          key={`${u.id ?? "upd"}-${u.action ?? ""}-${idx}`}
                          className="rh-update-item"
                        >
                          <span className={`rh-action-badge ${actionClass(u.action)}`}>
                            {u.action || "UPDATE"}
                          </span>
                          {u.id != null && (
                            <code className="rh-code">#{u.id}</code>
                          )}
                          {u.category && (
                            <span className="rh-category-tag">{u.category}</span>
                          )}
                          {u.description && (
                            <span className="rh-update-desc">{u.description}</span>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="rh-card-footer">
                  <button
                    type="button"
                    className="rh-expand-btn"
                    aria-expanded={isExpanded}
                    aria-controls={`rh-details-${run.id}`}
                    onClick={() => toggleExpanded(run.id)}
                  >
                    <span aria-hidden="true">{isExpanded ? "▾" : "▸"}</span>
                    Retrieval Details
                    <span className="rh-expand-count">
                      {details.length > 0
                        ? details.length
                        : Array.isArray(run.retrieved_memory_ids)
                          ? run.retrieved_memory_ids.length
                          : 0}
                    </span>
                  </button>
                </div>

                {isExpanded && (
                  <div id={`rh-details-${run.id}`} className="rh-details-panel">
                    <RetrievalDetailsTable
                      details={details}
                      legacyIds={run.retrieved_memory_ids}
                    />
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
