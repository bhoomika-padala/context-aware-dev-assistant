import { useState } from "react";
import ReactMarkdown from "react-markdown";

const BOTTOM_TABS = [
  { id: "summary", label: "Summary" },
  { id: "tests", label: "Test Results" },
  { id: "trace", label: "Trace" },
];

const TIMING_FIELDS = [
  { key: "retrieval_ms", label: "Retrieval" },
  { key: "agent_ms", label: "Agent" },
  { key: "memory_write_ms", label: "Memory write" },
  { key: "total_ms", label: "Total" },
];

function TimingChips({ timings }) {
  if (!timings || typeof timings !== "object") return null;
  const items = TIMING_FIELDS.filter(
    ({ key }) => typeof timings[key] === "number" && Number.isFinite(timings[key]),
  );
  if (items.length === 0) return null;

  return (
    <div className="timing-chips" aria-label="Execution timings">
      {items.map(({ key, label }) => (
        <span
          key={key}
          className={`timing-chip${key === "total_ms" ? " is-total" : ""}`}
        >
          <span className="timing-label">{label}</span>
          <code className="timing-value">{timings[key].toFixed(2)} ms</code>
        </span>
      ))}
    </div>
  );
}

function TestsContent({ results }) {
  if (results == null) {
    return <p className="wb-bottom-empty">No test results for the latest run.</p>;
  }

  const entries = Array.isArray(results)
    ? results
    : Array.isArray(results.runs)
      ? results.runs
      : null;

  return (
    <div className="wb-bottom-scroll">
      {(results.passed != null || results.failed != null) && (
        <p className="wb-test-totals">
          <span className="is-pass">Passed: {results.passed ?? 0}</span>
          {" · "}
          <span className={results.failed ? "is-fail" : "is-muted"}>
            Failed: {results.failed ?? 0}
          </span>
          {" · "}
          <span className={results.errors ? "is-warn" : "is-muted"}>
            Errors: {results.errors ?? 0}
          </span>
          {results.total != null && ` · Total: ${results.total}`}
        </p>
      )}
      {entries ? (
        <ul className="wb-test-list">
          {entries.map((entry, idx) => {
            const ok =
              entry.status === "passed" ||
              entry.exit_code === 0 ||
              entry.passed === true;
            const bad =
              entry.status === "failed" ||
              (typeof entry.exit_code === "number" && entry.exit_code !== 0) ||
              entry.failed > 0 ||
              entry.errors > 0;
            return (
              <li key={`${entry.target ?? entry.name ?? "test"}-${idx}`}>
                <span className={ok ? "is-pass" : bad ? "is-fail" : "is-muted"}>
                  {ok ? "PASS" : bad ? "FAIL" : "INFO"}
                </span>{" "}
                <code>{entry.target ?? entry.name ?? "Test run"}</code>:{" "}
                {entry.summary ?? JSON.stringify(entry)}
              </li>
            );
          })}
        </ul>
      ) : (
        <pre className="wb-trace-pre">{JSON.stringify(results, null, 2)}</pre>
      )}
    </div>
  );
}

export default function BottomPanel({
  agent,
  collapsed,
  onToggleCollapse,
}) {
  const [activeTab, setActiveTab] = useState("summary");

  return (
    <section className="wb-bottom" aria-label="Agent output panel">
      <div className="wb-bottom-bar">
        <div className="wb-bottom-tabs" role="tablist" aria-label="Output views">
          {BOTTOM_TABS.map((tab) => {
            const selected = activeTab === tab.id;
            const count =
              tab.id === "trace" && agent.executionTrace.length > 0
                ? agent.executionTrace.length
                : null;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={selected}
                className={`wb-bottom-tab${selected ? " is-active" : ""}`}
                onClick={() => {
                  setActiveTab(tab.id);
                  if (collapsed) onToggleCollapse();
                }}
              >
                {tab.label}
                {count !== null && <span className="wb-tab-badge">{count}</span>}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          className="wb-bottom-toggle"
          onClick={onToggleCollapse}
          aria-expanded={!collapsed}
          title={collapsed ? "Expand panel" : "Collapse panel"}
        >
          {collapsed ? "▴" : "▾"}
        </button>
      </div>

      {!collapsed && (
        <div className="wb-bottom-body">
          {agent.state === "running" && (
            <p role="status" className="wb-bottom-empty">
              The agent is working on your task…
            </p>
          )}

          {agent.state === "error" && activeTab === "summary" && (
            <div role="alert" className="explorer-error">
              <p className="placeholder-text">
                {agent.error || "An unexpected error occurred."}
              </p>
            </div>
          )}

          {agent.state !== "running" && activeTab === "summary" && agent.state !== "error" && (
            <div className="wb-bottom-scroll">
              {agent.summaryReport ? (
                <div className="wb-summary-md">
                  <ReactMarkdown>{agent.summaryReport}</ReactMarkdown>
                </div>
              ) : (
                <p className="wb-bottom-empty">
                  Run a task to see its summary, test results, and execution trace here.
                </p>
              )}
              {agent.finalAnswer && (
                <p className="wb-final-answer">{agent.finalAnswer}</p>
              )}
              {agent.runId && (
                <p className="wb-run-id">
                  Run ID: <code>{agent.runId}</code>
                </p>
              )}
              <TimingChips timings={agent.timingsMs} />
              {agent.memoryError && (
                <p role="status" className="wb-mem-warn">
                  {agent.memoryError}
                </p>
              )}
            </div>
          )}

          {agent.state !== "running" && activeTab === "tests" && (
            <TestsContent results={agent.testResults} />
          )}

          {agent.state !== "running" && activeTab === "trace" && (
            <div className="wb-bottom-scroll">
              {agent.executionTrace.length === 0 ? (
                <p className="wb-bottom-empty">No trace recorded yet.</p>
              ) : (
                <pre className="wb-trace-pre">
                  {JSON.stringify(agent.executionTrace, null, 2)}
                </pre>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
