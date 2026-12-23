import json
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

import config
import db as task_db
import llm
import main
from memory import database as memory_db
from memory import pipeline, retrieval, update


def test_source_task_id_saved_on_add_and_updated_on_edit():
    cand_add = {
        "category": "development_experience",
        "description": "Token expiry check missing",
        "experience": "Validate JWT expiry before authorizing requests.",
    }
    res_add = update.consolidate("p1", cand_add, source_task_id="task-1")
    assert res_add["action"] == "ADD"
    assert memory_db.get_memory(res_add["id"])["source_task_id"] == "task-1"

    cand_edit = {
        "category": "development_experience",
        "description": "Token expiry check missing",
        "experience": "Validate JWT expiry before authorizing requests and refresh stale tokens.",
    }
    res_edit = update.consolidate("p1", cand_edit, source_task_id="task-2")
    assert res_edit["action"] == "EDIT"
    assert res_edit["id"] == res_add["id"]
    assert memory_db.get_memory(res_edit["id"])["source_task_id"] == "task-2"

    # Omitting source_task_id preserves existing value and never breaks callers
    cand_edit_no_id = {
        "category": "development_experience",
        "description": "Token expiry check missing",
        "experience": "Validate JWT expiry before authorizing requests, refresh stale tokens, and log.",
    }
    res_keep = update.consolidate("p1", cand_edit_no_id)
    assert res_keep["action"] == "EDIT"
    assert memory_db.get_memory(res_keep["id"])["source_task_id"] == "task-2"

    # Omitting source_task_id on ADD defaults to None
    res_none = update.consolidate(
        "p1",
        {
            "category": "decision",
            "description": "Cache backend",
            "experience": "Use Redis for shared session caching.",
        },
    )
    assert memory_db.get_memory(res_none["id"])["source_task_id"] is None


def test_build_context_with_details_returns_scoring_fields():
    mid = memory_db.add_memory(
        "p1",
        "development_experience",
        "Login fails with 401",
        "Check JWT expiry before authorizing.",
    )
    retrieval.index_memory(mid)
    _prompt, used, details = pipeline.build_context_with_details(
        "p1", "401 login JWT expiry", expand_links=False
    )
    assert mid in used
    hit = next(d for d in details if d["id"] == mid)
    for key in ("id", "category", "score", "cosine", "bm25", "recency"):
        assert key in hit
    assert hit["category"] == "development_experience"
    assert hit["score"] is not None
    assert hit["cosine"] is not None
    assert hit["bm25"] is not None
    assert hit["recency"] is not None


def test_task_runs_migration_and_observability_round_trip(tmp_path, monkeypatch):
    legacy = tmp_path / "task-runs.db"
    with closing(sqlite3.connect(legacy)) as con:
        con.execute(
            """
            CREATE TABLE task_runs (
                id TEXT PRIMARY KEY,
                request TEXT NOT NULL,
                timestamp DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                status TEXT NOT NULL,
                final_answer TEXT,
                step_count INTEGER NOT NULL DEFAULT 0,
                execution_trace JSON NOT NULL DEFAULT '[]',
                test_results JSON NOT NULL DEFAULT '{}',
                retrieved_memory_ids JSON NOT NULL DEFAULT '[]',
                memory_updates JSON NOT NULL DEFAULT '[]',
                summary_report TEXT
            )
            """
        )
        con.commit()

    monkeypatch.setattr(task_db, "DATABASE_PATH", legacy)
    task_db.initialize_database()
    task_db.initialize_database()  # idempotent

    cols = {
        r[1]
        for r in sqlite3.connect(legacy).execute("PRAGMA table_info(task_runs)").fetchall()
    }
    assert {"task_id", "retrieval_details", "timings_ms"}.issubset(cols)

    mid = memory_db.add_memory(
        config.PROJECT_ROOT.name,
        "decision",
        "Testing convention",
        "Run pytest for verification.",
    )
    retrieval.index_memory(mid)
    monkeypatch.setattr(retrieval, "preload", lambda: None)

    def fake_chat(_system, _messages, tools=None, **_kwargs):
        if tools is None:
            return llm.LLMResponse(
                text=json.dumps({
                    "candidates": [{
                        "category": "convention",
                        "description": "Docstrings rule",
                        "experience": "Add docstrings to public functions.",
                    }]
                })
            )
        return llm.LLMResponse(text="Acknowledged.")

    monkeypatch.setattr(llm, "chat", fake_chat)
    import workspace as ws
    ws.manager.open(str(config.WORKSPACE_DIR))

    with TestClient(main.app) as client:
        exec_resp = client.post(
            "/api/execute",
            json={"task": "Always follow the testing convention."},
        )
        runs_resp = client.get("/api/runs", params={"limit": 5})

    assert exec_resp.status_code == 200, exec_resp.text
    assert runs_resp.status_code == 200
    run = runs_resp.json()["runs"][0]
    assert run["task_id"] == exec_resp.json()["task_id"]
    assert isinstance(run["retrieval_details"], list)
    assert any(d["id"] == mid and d["score"] is not None for d in run["retrieval_details"])
    for key in ("retrieval_ms", "agent_ms", "memory_write_ms", "total_ms"):
        assert key in run["timings_ms"]
        assert isinstance(run["timings_ms"][key], (int, float))
    assert len(run["memory_updates"]) == 1
    created_id = run["memory_updates"][0]["id"]
    assert memory_db.get_memory(created_id)["source_task_id"] == run["task_id"]
