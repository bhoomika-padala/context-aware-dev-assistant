import { useAgent } from "../hooks/useAgent";
import ExecutionResults from "./ExecutionResults";
import TaskPanel from "./TaskPanel";

export default function Workspace() {
  const agent = useAgent();

  return (
    <div className="agent-workspace">
      <aside className="agent-task-pane">
        <TaskPanel state={agent.state} onRunTask={agent.runTask} />
      </aside>

      <section
        aria-label="Task results"
        className="agent-results-pane"
      >
        <div style={{ width: "100%", maxWidth: 1000, margin: "0 auto" }}>
          <ExecutionResults
            state={agent.state}
            executionTrace={agent.executionTrace}
            testResults={agent.testResults}
            summaryReport={agent.summaryReport}
            finalAnswer={agent.finalAnswer}
            runId={agent.runId}
            timingsMs={agent.timingsMs}
            memoryError={agent.memoryError}
            error={agent.error}
          />
        </div>
      </section>
    </div>
  );
}
