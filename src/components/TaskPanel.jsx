import { useState } from "react";

const panelStyle = {
  display: "flex",
  flexDirection: "column",
  gap: 16,
  padding: 24,
  height: "100%",
  boxSizing: "border-box",
};

const textAreaStyle = {
  width: "100%",
  minHeight: 180,
  resize: "vertical",
  boxSizing: "border-box",
  padding: 14,
  border: "1px solid #334155",
  borderRadius: 10,
  background: "#0f172a",
  color: "#e2e8f0",
  font: "inherit",
  lineHeight: 1.5,
};

export default function TaskPanel({ state, onRunTask, workspace = null }) {
  const [task, setTask] = useState("");
  const [useMemory, setUseMemory] = useState(true);
  const isRunning = state === "running";
  const hasWorkspace = Boolean(workspace);
  const canRun = hasWorkspace && task.trim().length > 0 && !isRunning;

  async function handleSubmit(event) {
    event.preventDefault();
    if (!canRun) return;
    await onRunTask(task, useMemory);
  }

  return (
    <form onSubmit={handleSubmit} style={panelStyle}>
      <div>
        <p
          style={{
            margin: "0 0 8px",
            color: "#38bdf8",
            fontSize: 12,
            fontWeight: 700,
            letterSpacing: "0.12em",
            textTransform: "uppercase",
          }}
        >
          Coding agent
        </p>
        <h2 style={{ margin: 0, color: "#f8fafc", fontSize: 18 }}>
          {hasWorkspace ? workspace.name : "No folder open"}
        </h2>
      </div>

      {!hasWorkspace && (
        <p
          role="status"
          style={{
            margin: 0,
            padding: "10px 12px",
            border: "1px solid #334155",
            borderRadius: 8,
            background: "#0f172a",
            color: "#94a3b8",
            fontSize: 12,
            lineHeight: 1.5,
          }}
        >
          Open a workspace folder first to enable the agent.
        </p>
      )}

      <label
        htmlFor="task-prompt"
        style={{ color: "#cbd5e1", fontSize: 13, fontWeight: 600 }}
      >
        Task description
      </label>
      <textarea
        id="task-prompt"
        value={task}
        onChange={(event) => setTask(event.target.value)}
        placeholder={
          hasWorkspace
            ? "Describe the change you want the agent to make..."
            : "Open a folder first..."
        }
        disabled={isRunning || !hasWorkspace}
        required
        style={{
          ...textAreaStyle,
          opacity: isRunning || !hasWorkspace ? 0.6 : 1,
        }}
      />
      <label
        htmlFor="use-memory"
        style={{
          display: "flex",
          alignItems: "center",
          gap: 10,
          color: "#cbd5e1",
          fontSize: 13,
          cursor: isRunning || !hasWorkspace ? "not-allowed" : "pointer",
        }}
      >
        <input
          id="use-memory"
          type="checkbox"
          checked={useMemory}
          onChange={(event) => setUseMemory(event.target.checked)}
          disabled={isRunning || !hasWorkspace}
          style={{ width: 16, height: 16, accentColor: "#0284c7" }}
        />
        Use persistent memory
      </label>

      <button
        type="submit"
        disabled={!canRun}
        title={!hasWorkspace ? "Open a folder first" : undefined}
        style={{
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          gap: 10,
          minHeight: 40,
          padding: "0 16px",
          border: 0,
          borderRadius: 10,
          background: canRun ? "#0284c7" : "#334155",
          color: canRun ? "#fff" : "#94a3b8",
          font: "inherit",
          fontWeight: 700,
          cursor: canRun ? "pointer" : "not-allowed",
        }}
      >
        {isRunning && (
          <span
            aria-hidden="true"
            className="agent-spinner"
            style={{
              width: 15,
              height: 15,
              border: "2px solid currentColor",
              borderRightColor: "transparent",
              borderRadius: "50%",
            }}
          />
        )}
        {isRunning ? "Running task..." : "Run Task"}
      </button>
      <p style={{ margin: 0, color: "#64748b", fontSize: 12 }}>
        {hasWorkspace
          ? "The agent will inspect this folder, make changes, and run tests."
          : "Run Task is disabled until a trusted folder is opened."}
      </p>
    </form>
  );
}
