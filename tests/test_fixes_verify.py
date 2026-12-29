import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

import config
import db as task_db
import llm
import main
from agent import loop
from memory import database as memory_db
from memory import pipeline, retrieval, update


def test_memory_database_respects_config_database_path(tmp_path):
    custom_db = tmp_path / "custom_memory.db"
    env = {**os.environ, "DATABASE_PATH": str(custom_db)}
    code = (
        "import config; from memory import database as db; "
        "assert db.DATABASE_PATH == config.DATABASE_PATH, (db.DATABASE_PATH, config.DATABASE_PATH); "
        "print(db.DATABASE_PATH)"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=config.PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert Path(proc.stdout.strip()) == custom_db


def test_llm_handles_output_parse_failed(monkeypatch):
    class FakeBadRequest(Exception):
        status_code = 400
        body = {
            "error": {
                "code": "output_parse_failed",
                "message": "Parsing failed.",
            }
        }

    class FakeCompletions:
        def create(self, **_kwargs):
            raise FakeBadRequest("400 output_parse_failed")

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        chat = FakeChat()

    monkeypatch.setattr(llm, "_get_client", lambda: FakeClient())
    resp = llm.chat("sys", [{"role": "user", "content": "hi"}], tools=[{"name": "list_files", "description": "d", "parameters": {"type": "object", "properties": {}}}])
    assert resp.text == ""
    assert resp.tool_calls == []
    assert resp.tool_error == ""
    assert resp.parse_error == "Parsing failed."

    # Calls without tools must NOT silently return empty text.
    import pytest
    with pytest.raises(FakeBadRequest):
        llm.chat("sys", [{"role": "user", "content": "hi"}])


def test_llm_handles_tool_use_failed_separately(monkeypatch):
    class FakeToolError(Exception):
        status_code = 400
        body = {
            "error": {
                "code": "tool_use_failed",
                "message": "Unknown tool.",
            }
        }

    class FakeCompletions:
        def create(self, **_kwargs):
            raise FakeToolError("400 tool_use_failed")

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        chat = FakeChat()

    monkeypatch.setattr(llm, "_get_client", lambda: FakeClient())
    resp = llm.chat("sys", [{"role": "user", "content": "hi"}], tools=[{"name": "list_files", "description": "d", "parameters": {"type": "object", "properties": {}}}])
    assert resp.tool_error == "Unknown tool."
    assert resp.parse_error == ""


def test_update_noop_for_duplicate_task_without_task_state():
    tid = memory_db.add_memory("p1", "task", "Add password reset", "Token generation pending.")
    retrieval.index_memory(tid)

    res = update.consolidate(
        "p1",
        {
            "category": "task",
            "description": "Add password reset",
            "experience": "Token generation pending.",
        },
    )
    assert res["action"] == "NOOP"
    assert res["id"] == tid
    assert len(memory_db.list_memories("p1", category="task")) == 1


def test_update_respects_unrelated_judge_above_theta_dup():
    old_id = memory_db.add_memory(
        "p1",
        "development_experience",
        "Intermittent 401 errors after login",
        "JWT expiry was not validated before authorizing requests.",
    )
    retrieval.index_memory(old_id)

    cand = {
        "category": "development_experience",
        "description": "Intermittent 401 errors after login",
        "experience": "JWT expiry was not validated before authorising requests.",
    }
    res = update.consolidate("p1", cand, judge=lambda _c, _e: "unrelated")
    assert res["similarity"] >= config.THETA_DUP
    assert res["action"] == "ADD"
    assert res["id"] != old_id
    assert len(memory_db.list_memories("p1", category="development_experience")) == 2


def test_pipeline_filters_noop_updates():
    cand = {
        "category": "convention",
        "description": "Docstrings",
        "experience": "Use docstrings on public functions.",
    }
    first = pipeline.record("p1", "t1", extractor=lambda _t: [cand])
    second = pipeline.record("p1", "t2", extractor=lambda _t: [cand])
    assert len(first) == 1 and first[0]["action"] == "ADD"
    assert second == []


def test_api_execution_filters_noop_updates(tmp_path, monkeypatch):
    task_db_path = tmp_path / "task-runs.db"
    monkeypatch.setattr(task_db, "DATABASE_PATH", task_db_path)
    task_db.initialize_database()

    def fake_run_task(*_args, **_kwargs):
        return {
            "answer": "Done.",
            "steps": 1,
            "trace": ["User: test", "Agent: Done."],
            "tool_events": [],
            "test_results": [],
            "injected": [],
            "memory_updates": [
                {
                    "action": "NOOP",
                    "id": 1,
                    "candidate": {
                        "category": "convention",
                        "description": "Dup rule",
                        "experience": "Already saved.",
                    },
                },
                {
                    "action": "ADD",
                    "id": 2,
                    "candidate": {
                        "category": "convention",
                        "description": "New rule",
                        "experience": "Keep this one.",
                    },
                },
            ],
            "memory_error": None,
        }

    monkeypatch.setattr(loop, "run_task", fake_run_task)
    monkeypatch.setattr(retrieval, "preload", lambda: None)
    import workspace as ws
    ws.manager.open(str(config.WORKSPACE_DIR))

    with TestClient(main.app) as client:
        resp = client.post("/api/execute", json={"task": "Verify noop filtering"})

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert len(data["memory_updates"]) == 1
    assert data["memory_updates"][0]["action"] == "ADD"
    assert "recorded 1 memory updates." in data["summary_report"]

    with closing(sqlite3.connect(task_db_path)) as con:
        stored = con.execute(
            "SELECT memory_updates FROM task_runs WHERE id = ?",
            (data["run_id"],),
        ).fetchone()[0]
    parsed = json.loads(stored)
    assert len(parsed) == 1
    assert parsed[0]["action"] == "ADD"
