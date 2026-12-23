import inspect
import json
import re
import time
import uuid
from pathlib import Path

import config
import llm
from agent import tools
from memory import pipeline

SYSTEM = """You are a software engineering agent working in a project workspace.
- Read the relevant code before editing, and make the smallest change that fixes the problem.
- After a change, run the tests. Never claim a fix works unless the tests passed.
- If an attempt fails, say so and say what you tried.
- When done, reply with a short plain-text summary: what was wrong, what you changed,
  and whether the tests passed.
- If the user is only stating a convention, decision, or rule with no code change requested, acknowledge it briefly without scanning files or calling tools.
If background from earlier sessions is included in the request, use what is relevant,
ignore what is not, and verify it against the actual code.
Only call the listed tools. Don't repeat a call unless you have edited a file since."""

_RULE_KEYWORDS = (
    "always",
    "never",
    "remember",
    "we use",
    "convention",
    "rule",
    "from now on",
    "prefer",
    "must ",
)

_QUESTION_STARTS = (
    "what ",
    "which ",
    "where ",
    "who ",
    "why ",
    "how ",
    "list ",
    "show ",
    "display ",
    "get ",
    "check ",
)


def _clip(text, n=500):
    text = str(text)
    if len(text) <= n:
        return text
    half = n // 2
    return text[:half] + " ... " + text[-half:]


def _should_record_memory(request, edited_file, ran_tests):
    """Skip extraction for pure questions or file listings unless a rule/fact is stated."""
    if edited_file or ran_tests:
        return True
    req = request.strip().lower()
    if any(kw in req for kw in _RULE_KEYWORDS):
        return True
    if req.endswith("?") or req.startswith(_QUESTION_STARTS):
        return False
    return True


def run_task(project_id, request, use_memory=False, workspace=None, max_steps=None, task_id=None):
    """Host agent for the memory layer. The memory layer is used only through
    pipeline.build_context() before the task and pipeline.record() after it."""
    t_total = time.perf_counter()
    task_id = task_id or str(uuid.uuid4())
    root = Path(workspace) if workspace else config.WORKSPACE_DIR
    max_steps = max_steps or config.MAX_AGENT_STEPS
    code_context = "Files in the workspace:\n" + tools.list_files(root)

    retrieval_details = []
    retrieval_ms = 0.0
    if use_memory:
        t_ret = time.perf_counter()
        if pipeline.build_context is pipeline._ORIGINAL_BUILD_CONTEXT:
            prompt, injected, retrieval_details = pipeline.build_context_with_details(
                project_id, request, code_context=code_context
            )
        else:
            prompt, injected = pipeline.build_context(
                project_id, request, code_context=code_context
            )
        retrieval_ms = round((time.perf_counter() - t_ret) * 1000, 2)
    else:
        prompt = f"## Current code context\n{code_context}\n\n## Developer request\n{request}"
        injected = []

    messages = [{"role": "user", "content": prompt}]
    trace = [f"User: {request}"]
    tool_events = []
    test_results = []
    seen = set()
    edited_file = False
    ran_tests = False
    consecutive_parse_errors = 0
    answer, steps = "", 0

    t_agent = time.perf_counter()
    for steps in range(1, max_steps + 1):
        resp = llm.chat(SYSTEM, messages, tools=tools.TOOLS)

        if resp.parse_error:
            consecutive_parse_errors += 1
            if consecutive_parse_errors > 2:
                answer = (
                    "Stopped: model output could not be parsed after 2 retries "
                    f"({resp.parse_error})."
                )
                break
            messages.append({
                "role": "user",
                "content": (
                    "Your last response could not be parsed. "
                    "Please reply again concisely with plain text or a valid tool call."
                ),
            })
            trace.append(
                f"Agent: (output parse failed, retry {consecutive_parse_errors}/2)"
            )
            continue

        consecutive_parse_errors = 0

        # Recover when the model attempts to call an invalid tool.
        if resp.tool_error:
            names = ", ".join(t["name"] for t in tools.TOOLS)
            messages.append({
                "role": "user",
                "content": (
                    f"Your last tool call was rejected ({resp.tool_error}). "
                    f"Use only these tools: {names}."
                )
            })
            trace.append("Agent: (invalid tool call, retrying)")
            continue

        messages.append(llm.assistant_message(resp))

        if not resp.tool_calls:
            answer = resp.text.strip() or "(no answer)"
            break

        for call in resp.tool_calls:
            if "_parse_error" in call.args:
                result = "Error: tool arguments were not valid JSON. Send a JSON object."
                skipped = False
            else:
                key = (call.name, json.dumps(call.args, sort_keys=True))
                if key in seen:
                    result = "Already done, use the earlier result."
                    skipped = True
                else:
                    result = tools.execute(root, call.name, call.args)
                    skipped = False
                    if call.name == "edit_file":
                        if not str(result).lower().startswith("error"):
                            seen.clear()
                            edited_file = True
                        else:
                            seen.add(key)
                    else:
                        seen.add(key)

            trace.append(f"Agent: {call.name}({_clip(json.dumps(call.args), 200)})")
            trace.append(f"Tool result: {_clip(result)}")

            tool_events.append({
                "step": steps,
                "tool": call.name,
                "arguments": call.args,
                "result": result,
            })

            if call.name == "run_tests" and not skipped:
                ran_tests = True
                exit_match = re.search(r"exit code (\d+)", result)
                summary_match = re.search(
                    r"=+\s*(.*?)\s+in\s+[\d.]+s\s*=+", result, re.DOTALL
                )
                test_results.append({
                    "target": call.args.get("target") or ".",
                    "exit_code": int(exit_match.group(1)) if exit_match else None,
                    "passed": int(match.group(1)) if (
                        match := re.search(r"(\d+) passed", result)
                    ) else 0,
                    "failed": int(match.group(1)) if (
                        match := re.search(r"(\d+) failed", result)
                    ) else 0,
                    "errors": int(match.group(1)) if (
                        match := re.search(r"(\d+) error", result)
                    ) else 0,
                    "summary": summary_match.group(1).strip() if summary_match else result,
                    "output": result,
                })

            messages.append(llm.tool_result_message(call.id, result))

    else:
        answer = f"Stopped after {max_steps} steps without a final answer."

    agent_ms = round((time.perf_counter() - t_agent) * 1000, 2)
    trace.append(f"Agent: {answer}")

    updates, memory_error = None, None
    memory_write_ms = 0.0
    if use_memory and _should_record_memory(request, edited_file, ran_tests):
        t_write = time.perf_counter()
        try:
            if "source_task_id" in inspect.signature(pipeline.record).parameters:
                updates = pipeline.record(
                    project_id, "\n".join(trace), source_task_id=task_id
                )
            else:
                updates = pipeline.record(project_id, "\n".join(trace))
        except Exception as e:
            memory_error = f"{type(e).__name__}: {e}"
        memory_write_ms = round((time.perf_counter() - t_write) * 1000, 2)

    timings_ms = {
        "retrieval_ms": retrieval_ms,
        "agent_ms": agent_ms,
        "memory_write_ms": memory_write_ms,
        "total_ms": round((time.perf_counter() - t_total) * 1000, 2),
    }

    return {
        "task_id": task_id,
        "answer": answer,
        "prompt": prompt,
        "injected": injected,
        "retrieval_details": retrieval_details,
        "timings_ms": timings_ms,
        "memory_updates": updates,
        "memory_error": memory_error,
        "steps": steps,
        "trace": trace,
        "tool_events": tool_events,
        "test_results": test_results,
    }