const PLANNED_SECTIONS = [
  {
    title: "Execution summary",
    detail: "Task status, step counts, final answer, and linked task IDs.",
  },
  {
    title: "Phase timings",
    detail: "retrieval_ms, agent_ms, memory_write_ms, and total_ms breakdown.",
  },
  {
    title: "Retrieval breakdown",
    detail: "Injected memory IDs with cosine, BM25, recency, and hybrid scores.",
  },
];

export default function RunHistory() {
  return (
    <div className="placeholder-view">
      <div className="placeholder-header">
        <div>
          <p className="panel-eyebrow">Observability</p>
          <h1 className="view-title">Run History</h1>
          <p className="view-subtitle">
            Inspect recent agent runs, recorded memory updates, and timing metrics.
          </p>
        </div>
        <span className="status-pill">Part 4 · Placeholder</span>
      </div>

      <div className="placeholder-grid">
        {PLANNED_SECTIONS.map((section) => (
          <div key={section.title} className="placeholder-card">
            <h2 className="placeholder-title">{section.title}</h2>
            <p className="placeholder-text">{section.detail}</p>
          </div>
        ))}
      </div>

      <div className="placeholder-card">
        <p className="placeholder-text">
          Ready to wire to <code>GET /api/runs</code> with non-<code>NOOP</code>{" "}
          memory updates and decoded retrieval metrics.
        </p>
      </div>
    </div>
  );
}
