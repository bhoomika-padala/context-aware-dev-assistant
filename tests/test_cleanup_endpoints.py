import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

import config
import db as task_db
import main
from memory import database as memory_db
from memory import retrieval


def test_initialize_database_migrates_legacy_memories_table(tmp_path, monkeypatch):
    legacy = tmp_path / "legacy.db"
    with closing(sqlite3.connect(legacy)) as con:
        con.executescript(
            """
            CREATE TABLE memories (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              project_id TEXT NOT NULL,
              category TEXT NOT NULL,
              description TEXT NOT NULL,
              experience TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'active',
              task_state TEXT,
              embedding BLOB,
              created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
              updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
              last_used_at TEXT
            );
            INSERT INTO memories (project_id, category, description, experience)
            VALUES ('p1', 'convention', 'Docstrings', 'Use docstrings.');
            """
        )
        con.commit()

    monkeypatch.setattr(memory_db, "DATABASE_PATH", legacy)
    memory_db.initialize_database()
    memory_db.initialize_database()  # idempotent

    row = memory_db.get_memory(1)
    assert row["source_task_id"] is None
    assert row["use_count"] == 0

    memory_db.mark_used([1])
    memory_db.mark_used([1])
    assert memory_db.get_memory(1)["use_count"] == 2
    assert memory_db.get_memory(1)["last_used_at"] is not None


def test_file_endpoints_are_workspace_safe(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")

    monkeypatch.setattr(config, "WORKSPACE_DIR", ws)
    monkeypatch.setattr(retrieval, "preload", lambda: None)

    with TestClient(main.app) as client:
        listed = client.get("/api/files")
        assert listed.status_code == 200
        assert listed.json() == {"files": ["hello.py"]}

        read_ok = client.get("/api/files/content", params={"path": "hello.py"})
        assert read_ok.status_code == 200
        assert read_ok.json() == {"path": "hello.py", "content": "print('hi')\n"}

        traversal = client.get("/api/files/content", params={"path": "../secret.txt"})
        assert traversal.status_code == 403

        missing = client.get("/api/files/content", params={"path": "nope.py"})
        assert missing.status_code == 404


def test_memory_crud_endpoints(monkeypatch):
    monkeypatch.setattr(retrieval, "preload", lambda: None)
    monkeypatch.setattr(retrieval, "index_memory", lambda _mid: None)

    with TestClient(main.app) as client:
        created = client.post(
            "/memories",
            json={
                "project_id": "p1",
                "category": "task",
                "description": "Add docs",
                "experience": "Document public helpers.",
            },
        )
        assert created.status_code == 201
        mid = created.json()["memory_id"]

        listed = client.get("/memories", params={"project_id": "p1", "category": "task"})
        assert listed.status_code == 200
        items = listed.json()["memories"]
        assert len(items) == 1
        assert "embedding" not in items[0]
        assert items[0]["use_count"] == 0

        edited = client.patch(
            f"/memories/{mid}",
            json={
                "description": "Add API docs",
                "experience": "Document public endpoints.",
                "task_state": "in_progress",
            },
        )
        assert edited.status_code == 200
        assert edited.json()["memory"]["description"] == "Add API docs"
        assert edited.json()["memory"]["task_state"] == "in_progress"

        bad_state = client.patch(
            f"/memories/{mid}",
            json={
                "description": "Should not save",
                "experience": "Should not save",
                "task_state": "bogus",
            },
        )
        assert bad_state.status_code == 422
        assert memory_db.get_memory(mid)["description"] == "Add API docs"

        dep = client.post(f"/memories/{mid}/deprecate")
        assert dep.status_code == 200
        assert dep.json() == {"memory_id": mid, "status": "deprecated"}

        dep_again = client.post(f"/memories/{mid}/deprecate")
        assert dep_again.status_code == 404

        active_only = client.get("/memories", params={"project_id": "p1"})
        assert active_only.json()["memories"] == []
        with_dep = client.get(
            "/memories",
            params={"project_id": "p1", "include_deprecated": True},
        )
        assert len(with_dep.json()["memories"]) == 1
        assert with_dep.json()["memories"][0]["status"] == "deprecated"


def test_list_runs_endpoint_filters_noop(tmp_path, monkeypatch):
    runs_db = tmp_path / "task-runs.db"
    monkeypatch.setattr(task_db, "DATABASE_PATH", runs_db)
    monkeypatch.setattr(retrieval, "preload", lambda: None)
    task_db.initialize_database()

    run_id = task_db.save_task_run(
        request="Test run",
        status="completed",
        final_answer="Done.",
        step_count=3,
        execution_trace=[{"step": 1, "event": "User: Test run"}],
        test_results=None,
        retrieved_memory_ids=[2, 5],
        memory_updates=[
            {"action": "NOOP", "id": 2},
            {"action": "ADD", "id": 9, "category": "convention"},
        ],
        summary_report="ok",
    )

    with TestClient(main.app) as client:
        resp = client.get("/api/runs", params={"limit": 5})

    assert resp.status_code == 200
    runs = resp.json()["runs"]
    assert len(runs) == 1
    assert runs[0]["id"] == run_id
    assert runs[0]["step_count"] == 3
    assert runs[0]["retrieved_memory_ids"] == [2, 5]
    assert runs[0]["memory_updates"] == [
        {"action": "ADD", "id": 9, "category": "convention"}
    ]
