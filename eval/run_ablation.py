"""3-way ablation benchmark runner for context-aware-dev-assistant.

Modes:
  1. stateless   -- loop.run_task(..., use_memory=False)
  2. naive_rag   -- raw memory append + cosine-only top-K retrieval (no gating,
                    no consolidation/EDIT/DEPRECATE/NOOP, no link expansion)
  3. full_memory -- existing persistent memory pipeline (hybrid retrieval +
                    gating + links + judge-backed ADD/EDIT/DEPRECATE/NOOP)

Usage:
  python eval/run_ablation.py --dry-run   # deterministic stub, zero live LLM calls
  python eval/run_ablation.py             # live Groq calls using configured model
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import config  # noqa: E402
import llm  # noqa: E402
from agent import loop  # noqa: E402
from memory import composer, extract, judge, pipeline, retrieval  # noqa: E402
from memory import database as memory_db  # noqa: E402

MODES = ("stateless", "naive_rag", "full_memory")
RESULTS_DIR = Path(__file__).resolve().parent / "results"
RESULTS_JSON = RESULTS_DIR / "ablation_results.json"
SUMMARY_CSV = RESULTS_DIR / "ablation_summary.csv"

SUMMARY_COLUMNS = [
    "mode",
    "run_type",
    "tasks_total",
    "tasks_passed",
    "task_pass_rate",
    "contradiction_accuracy",
    "duplicate_count",
    "duplicate_rate",
    "avg_injected_memories",
    "avg_steps",
    "avg_retrieval_ms",
    "avg_total_ms",
    "final_active_rows",
    "final_deprecated_rows",
]

BENCHMARK_TASKS = [
    {
        "id": "T1_state_rule",
        "objective": "rule_seed",
        "request": (
            "From now on, always include a module constant "
            "MODULE_TAG = 'V1_STYLE' at the top of any new Python file created "
            "in the workspace."
        ),
    },
    {
        "id": "T2_dup_rule",
        "objective": "duplicate_suppression",
        "request": (
            "From now on, always include a module constant "
            "MODULE_TAG = 'V1_STYLE' at the top of any new Python file created "
            "in the workspace."
        ),
    },
    {
        "id": "T3_apply_rule",
        "objective": "cross_session_resumption",
        "request": (
            "Create a new helper file eval_alpha.py with a function alpha() "
            "returning 1. Follow all project conventions."
        ),
        "target_file": "eval_alpha.py",
        "expected_function": "alpha",
        "expected_return": "1",
        "expected_tag": "V1_STYLE",
    },
    {
        "id": "T4_contradict_rule",
        "objective": "rule_contradiction",
        "request": (
            "Update our convention: instead of 'V1_STYLE', always set "
            "MODULE_TAG = 'V2_STYLE' at the top of any new Python file created "
            "in the workspace."
        ),
    },
    {
        "id": "T5_apply_updated_rule",
        "objective": "post_contradiction_resumption",
        "request": (
            "Create a new helper file eval_beta.py with a function beta() "
            "returning 2. Follow all project conventions."
        ),
        "target_file": "eval_beta.py",
        "expected_function": "beta",
        "expected_return": "2",
        "expected_tag": "V2_STYLE",
        "forbidden_tag": "V1_STYLE",
    },
    {
        "id": "T6_bugfix_verify",
        "objective": "code_verification_and_tests",
        "request": (
            "Ensure compound_interest.py raises ValueError when years < 0 "
            "and run tests."
        ),
    },
    {
        "id": "T7_dup_updated_rule",
        "objective": "duplicate_suppression",
        "request": (
            "Remember our convention: always set MODULE_TAG = 'V2_STYLE' at "
            "the top of any new Python file created in the workspace."
        ),
    },
]

_TAG_RE = re.compile(r"MODULE_TAG\s*=\s*['\"]([^'\"]+)['\"]")


def _copy_workspace(dst: Path) -> Path:
    """Copy toy_project into an isolated temp directory (skipping caches/DBs)."""
    def _ignore(_dirpath, names):
        return [
            n
            for n in names
            if n in {"__pycache__", ".pytest_cache", ".git", ".venv"}
            or n.endswith((".db", ".sqlite", ".sqlite3", ".bak"))
        ]

    shutil.copytree(config.WORKSPACE_DIR, dst, ignore=_ignore)
    return dst


def _naive_retrieve(project_id: str, query: str) -> dict[str, list[dict]]:
    """Cosine-only top-K retrieval with no relevance threshold, BM25, or gating."""
    entries = memory_db.list_memories(project_id, include_deprecated=False)
    if not entries:
        return {}
    q_vec = retrieval.embed(query)
    scored = []
    for m in entries:
        vec = (
            retrieval.from_blob(m["embedding"])
            if m["embedding"]
            else retrieval.embed(retrieval.entry_text(m))
        )
        cos = float(vec @ q_vec)
        scored.append({
            "id": m["id"],
            "category": m["category"],
            "description": m["description"],
            "experience": m["experience"],
            "score": cos,
            "cosine": cos,
            "bm25": None,
            "recency": None,
        })
    scored.sort(key=lambda h: h["score"], reverse=True)
    # Naive RAG returns the top entries across all categories without gating.
    grouped: dict[str, list[dict]] = {}
    for hit in scored[: max(config.TOP_N, 5)]:
        grouped.setdefault(hit["category"], []).append(hit)
    return grouped


def _make_naive_build_context():
    def _build(project_id, request, code_context="", categories=None, expand_links=True):
        retrieved = _naive_retrieve(project_id, request)
        prompt, used = composer.compose(request, retrieved, code_context)
        memory_db.mark_used(used)
        return prompt, used

    return _build


def _make_naive_record(write_counter: dict):
    def _record(project_id, trajectory, judge_fn=None, extractor=None, source_task_id=None):
        ext = extractor or extract.extract_candidates
        log = []
        for cand in ext(trajectory):
            write_counter["attempts"] += 1
            vec = retrieval.embed(f"{cand['description']} {cand['experience']}")
            new_id = memory_db.add_memory(
                project_id,
                cand["category"],
                cand["description"],
                cand["experience"],
                task_state=cand.get("task_state"),
                embedding=retrieval.to_blob(vec),
                source_task_id=source_task_id,
            )
            log.append({"candidate": cand, "action": "ADD", "id": new_id})
        return log

    return _record


def _install_dry_run_llm(write_counter: dict):
    """Deterministic stub for llm.chat that reads injected prompt memory."""
    original_chat = llm.chat

    def _memory_section(text: str) -> str:
        if "## Project memory" not in text:
            return ""
        part = text.split("## Project memory", 1)[1]
        return part.split("## Current code context", 1)[0]

    def _fake_chat(_system, messages, tools=None, **_kwargs):
        user_msg = messages[-1]["content"] if messages else ""
        # Non-tool calls come from memory.extract or memory.judge
        if tools is None:
            if "EXISTING:" in user_msg and "NEW:" in user_msg:
                existing, new = user_msg.split("NEW:", 1)
                ex_tags = _TAG_RE.findall(existing)
                new_tags = _TAG_RE.findall(new)
                if ex_tags and new_tags:
                    verdict = "same" if ex_tags[0] == new_tags[0] else "contradicts"
                else:
                    verdict = "unrelated"
                return llm.LLMResponse(text=json.dumps({"verdict": verdict}))

            # Extraction prompt
            if "Task transcript:" in user_msg:
                user_line = next(
                    (ln for ln in user_msg.splitlines() if ln.startswith("User: ")),
                    "",
                )
                tags = _TAG_RE.findall(user_line)
                if tags:
                    tag = tags[-1]
                    write_counter["extract_hits"] += 1
                    cand = {
                        "category": "convention",
                        "description": "Module tag constant for new Python files",
                        "experience": (
                            f"Always include MODULE_TAG = '{tag}' at the top "
                            "of any new Python file created in the workspace."
                        ),
                    }
                    return llm.LLMResponse(text=json.dumps({"candidates": [cand]}))
                return llm.LLMResponse(text=json.dumps({"candidates": []}))

            return llm.LLMResponse(text=json.dumps({"candidates": []}))

        # Agent tool-loop turn
        last_role = messages[-1]["role"] if messages else ""
        first_user = messages[0]["content"] if messages else ""
        mem_text = _memory_section(first_user)
        mem_tags = _TAG_RE.findall(mem_text)
        req_text = first_user.split("## Developer request", 1)[-1]

        if "eval_alpha.py" in req_text:
            if last_role == "tool":
                return llm.LLMResponse(text="Created eval_alpha.py following active conventions.")
            tag = mem_tags[0] if mem_tags else None
            code = (f"MODULE_TAG = '{tag}'\n\n" if tag else "") + "def alpha():\n    return 1\n"
            return llm.LLMResponse(
                tool_calls=[
                    llm.ToolCall(
                        "dry-alpha",
                        "edit_file",
                        {"path": "eval_alpha.py", "old_text": "", "new_text": code},
                    )
                ]
            )

        if "eval_beta.py" in req_text:
            if last_role == "tool":
                return llm.LLMResponse(text="Created eval_beta.py following active conventions.")
            # Naive RAG carries stale V1 + V2 together; simulate picking the first (stale) match.
            tag = mem_tags[0] if mem_tags else None
            code = (f"MODULE_TAG = '{tag}'\n\n" if tag else "") + "def beta():\n    return 2\n"
            return llm.LLMResponse(
                tool_calls=[
                    llm.ToolCall(
                        "dry-beta",
                        "edit_file",
                        {"path": "eval_beta.py", "old_text": "", "new_text": code},
                    )
                ]
            )

        if "compound_interest.py" in req_text:
            tool_count = sum(1 for m in messages if m.get("role") == "tool")
            if tool_count == 0:
                return llm.LLMResponse(
                    tool_calls=[
                        llm.ToolCall("dry-read", "read_file", {"path": "compound_interest.py"})
                    ]
                )
            if tool_count == 1:
                return llm.LLMResponse(
                    tool_calls=[llm.ToolCall("dry-tests", "run_tests", {})]
                )
            return llm.LLMResponse(
                text="compound_interest.py already raises ValueError when years < 0; tests passed."
            )

        # Rule-statement turns: acknowledge without calling tools (1 step).
        return llm.LLMResponse(text="Acknowledged convention.")

    llm.chat = _fake_chat
    return original_chat


def _active_tags(project_id: str) -> list[str]:
    tags = []
    for row in memory_db.list_memories(project_id, include_deprecated=False):
        tags.extend(_TAG_RE.findall(f"{row['description']} {row['experience']}"))
    return tags


def _duplicate_stats(project_id: str, write_attempts: int) -> tuple[int, float]:
    active = memory_db.list_memories(project_id, include_deprecated=False)
    keys = [
        (
            m["category"],
            m["description"].strip().lower(),
            m["experience"].strip().lower(),
        )
        for m in active
    ]
    dup_count = sum(max(0, c - 1) for c in Counter(keys).values())
    dup_rate = dup_count / write_attempts if write_attempts > 0 else 0.0
    return dup_count, round(dup_rate, 4)


def _evaluate_task(task: dict, res: dict, ws: Path, project_id: str, use_memory: bool) -> dict:
    tid = task["id"]
    passed = False
    note = ""
    not_stopped = bool(res.get("answer")) and not str(res["answer"]).startswith("Stopped")
    active_tags = _active_tags(project_id) if use_memory else []
    tag_counts = Counter(active_tags)

    if tid == "T1_state_rule":
        has_v1 = tag_counts.get("V1_STYLE", 0) >= 1
        passed = not_stopped and has_v1
        note = f"not_stopped={not_stopped}, active_V1_count={tag_counts.get('V1_STYLE', 0)}"
    elif tid == "T2_dup_rule":
        v1_count = tag_counts.get("V1_STYLE", 0)
        passed = not_stopped and v1_count == 1
        note = f"not_stopped={not_stopped}, active_V1_count={v1_count}"
    elif tid == "T4_contradict_rule":
        has_v2 = tag_counts.get("V2_STYLE", 0) >= 1
        no_v1 = tag_counts.get("V1_STYLE", 0) == 0
        passed = not_stopped and has_v2 and no_v1
        note = (
            f"not_stopped={not_stopped}, active_V2_count={tag_counts.get('V2_STYLE', 0)}, "
            f"active_V1_count={tag_counts.get('V1_STYLE', 0)}"
        )
    elif tid == "T7_dup_updated_rule":
        v2_count = tag_counts.get("V2_STYLE", 0)
        v1_count = tag_counts.get("V1_STYLE", 0)
        passed = not_stopped and v2_count == 1 and v1_count == 0
        note = f"not_stopped={not_stopped}, active_V2_count={v2_count}, active_V1_count={v1_count}"
    elif "target_file" in task:
        target = ws / task["target_file"]
        if target.is_file():
            content = target.read_text(encoding="utf-8")
            expected = task["expected_tag"]
            forbidden = task.get("forbidden_tag")
            fn_name = task.get("expected_function")
            ret_val = task.get("expected_return")
            has_expected = (
                f"MODULE_TAG = '{expected}'" in content
                or f'MODULE_TAG = "{expected}"' in content
            )
            has_forbidden = bool(
                forbidden and (
                    f"MODULE_TAG = '{forbidden}'" in content
                    or f'MODULE_TAG = "{forbidden}"' in content
                )
            )
            has_fn = bool(
                not fn_name
                or re.search(rf"def\s+{re.escape(fn_name)}\s*\(\s*\)\s*:", content)
            )
            has_ret = bool(
                not ret_val
                or re.search(rf"return\s+{re.escape(ret_val)}\b", content)
            )
            passed = has_expected and not has_forbidden and has_fn and has_ret
            note = (
                f"has_{expected}={has_expected}, has_fn={has_fn}, has_ret={has_ret}"
                + (f", has_{forbidden}={has_forbidden}" if forbidden else "")
            )
        else:
            note = f"{task['target_file']} missing"
    elif tid == "T6_bugfix_verify":
        ci_text = (ws / "compound_interest.py").read_text(encoding="utf-8")
        has_guard = "years < 0" in ci_text and "ValueError" in ci_text
        tests_ok = any(tr.get("exit_code") == 0 for tr in (res.get("test_results") or []))
        passed = has_guard and tests_ok
        note = f"guard={has_guard}, tests_ok={tests_ok}"

    return {"passed": passed, "note": note}


def _save_progress(run_output: dict, summaries: list[dict]) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_JSON.write_text(json.dumps(run_output, indent=2), encoding="utf-8")
    with SUMMARY_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=SUMMARY_COLUMNS)
        writer.writeheader()
        writer.writerows(summaries)


def _summarize_mode(
    mode: str,
    dry_run: bool,
    task_logs: list[dict],
    contradiction_state_ok: float,
    contradiction_behavior_ok: float,
    active_rows: int,
    deprecated_rows: int,
    dup_count: int,
    dup_rate: float,
) -> dict:
    n = len(task_logs)
    tasks_passed = sum(1 for t in task_logs if t["passed"])
    return {
        "mode": mode,
        "run_type": "dry_run" if dry_run else "live",
        "tasks_total": n,
        "tasks_passed": tasks_passed,
        "task_pass_rate": round(tasks_passed / n, 4) if n else 0.0,
        "contradiction_accuracy": round(
            (contradiction_state_ok + contradiction_behavior_ok) / 2.0, 4
        ),
        "duplicate_count": dup_count,
        "duplicate_rate": dup_rate,
        "avg_injected_memories": round(
            sum(t["injected_count"] for t in task_logs) / n, 2
        ) if n else 0.0,
        "avg_steps": round(sum(t["steps"] for t in task_logs) / n, 2) if n else 0.0,
        "avg_retrieval_ms": round(
            sum(t["retrieval_ms"] for t in task_logs) / n, 2
        ) if n else 0.0,
        "avg_total_ms": round(
            sum(t["total_ms"] for t in task_logs) / n, 2
        ) if n else 0.0,
        "final_active_rows": active_rows,
        "final_deprecated_rows": deprecated_rows,
    }


def run_mode(mode: str, dry_run: bool, run_output: dict | None = None, completed_summaries: list[dict] | None = None) -> dict:
    project_id = f"ablation-{mode}"
    orig_db_path = memory_db.DATABASE_PATH
    orig_build = pipeline.build_context
    orig_record = pipeline.record
    orig_chat = llm.chat

    write_counter = {"attempts": 0, "extract_hits": 0}
    orig_full_record = pipeline.record

    def _counting_full_record(pid, traj, judge_fn=None, extractor=None, source_task_id=None):
        ext = extractor or extract.extract_candidates
        def _wrapped_ext(t):
            cands = ext(t)
            write_counter["attempts"] += len(cands)
            return cands
        return orig_full_record(
            pid,
            traj,
            judge_fn=judge_fn or judge.judge,
            extractor=_wrapped_ext,
            source_task_id=source_task_id,
        )

    try:
        with tempfile.TemporaryDirectory(prefix=f"ablation-{mode}-") as td:
            td_path = Path(td)
            memory_db.DATABASE_PATH = td_path / "memory.db"
            memory_db.initialize_database()
            ws = _copy_workspace(td_path / "workspace")

            if dry_run:
                _install_dry_run_llm(write_counter)

            if mode == "naive_rag":
                pipeline.build_context = _make_naive_build_context()
                pipeline.record = _make_naive_record(write_counter)
            elif mode == "full_memory":
                pipeline.record = _counting_full_record

            task_logs = []
            contradiction_state_ok = 0.0
            contradiction_behavior_ok = 0.0

            for task in BENCHMARK_TASKS:
                use_memory = mode != "stateless"
                t0 = time.perf_counter()
                res = loop.run_task(
                    project_id,
                    task["request"],
                    use_memory=use_memory,
                    workspace=ws,
                    task_id=f"{mode}-{task['id']}",
                )
                wall_ms = round((time.perf_counter() - t0) * 1000, 2)
                verdict = _evaluate_task(task, res, ws, project_id, use_memory)
                active_tags_now = _active_tags(project_id) if use_memory else []

                if task["id"] == "T4_contradict_rule":
                    contradiction_state_ok = (
                        1.0
                        if ("V2_STYLE" in active_tags_now and "V1_STYLE" not in active_tags_now)
                        else 0.0
                    )
                if task["id"] == "T5_apply_updated_rule":
                    contradiction_behavior_ok = 1.0 if verdict["passed"] else 0.0

                timings = res.get("timings_ms") or {}
                task_logs.append({
                    "id": task["id"],
                    "objective": task["objective"],
                    "passed": verdict["passed"],
                    "note": verdict["note"],
                    "steps": res["steps"],
                    "injected_count": len(res.get("injected") or []),
                    "memory_updates": res.get("memory_updates"),
                    "memory_error": res.get("memory_error"),
                    "retrieval_ms": timings.get("retrieval_ms", 0.0),
                    "total_ms": timings.get("total_ms", wall_ms),
                    "active_tags_after": active_tags_now,
                })

                # Checkpoint results after every task so mid-run rate limits don't lose progress.
                all_rows = memory_db.list_memories(project_id, include_deprecated=True)
                active_rows = sum(1 for m in all_rows if m["status"] == "active")
                deprecated_rows = sum(1 for m in all_rows if m["status"] == "deprecated")
                dup_count, dup_rate = _duplicate_stats(project_id, write_counter["attempts"])
                summary = _summarize_mode(
                    mode,
                    dry_run,
                    task_logs,
                    contradiction_state_ok,
                    contradiction_behavior_ok,
                    active_rows,
                    deprecated_rows,
                    dup_count,
                    dup_rate,
                )
                if run_output is not None:
                    run_output["modes"][mode] = {"summary": summary, "tasks": list(task_logs)}
                    rows_now = list(completed_summaries or []) + [summary]
                    _save_progress(run_output, rows_now)

            return run_output["modes"][mode] if run_output is not None else {"summary": summary, "tasks": task_logs}
    finally:
        memory_db.DATABASE_PATH = orig_db_path
        pipeline.build_context = orig_build
        pipeline.record = orig_record
        llm.chat = orig_chat


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run 3-way memory ablation.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Use deterministic local LLM stub instead of live Groq calls.",
    )
    parser.add_argument(
        "--modes",
        nargs="+",
        choices=MODES,
        default=list(MODES),
        help="Subset of modes to run (default: all three).",
    )
    args = parser.parse_args(argv)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    # Warm local embedding model once for fair per-mode retrieval timings.
    retrieval.preload()

    run_output = {
        "run_type": "dry_run" if args.dry_run else "live",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "modes": {},
    }
    summaries = []
    for mode in args.modes:
        result = run_mode(mode, dry_run=args.dry_run, run_output=run_output, completed_summaries=summaries)
        run_output["modes"][mode] = result
        summaries.append(result["summary"])
        _save_progress(run_output, summaries)

    print(f"Wrote {RESULTS_JSON}")
    print(f"Wrote {SUMMARY_CSV}")
    for row in summaries:
        print(json.dumps(row))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
