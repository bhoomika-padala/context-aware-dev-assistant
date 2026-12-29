import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

import config

DATABASE_PATH = Path(__file__).resolve().parent / "task_runs.db"


def initialize_database():
    """Create the task-run database and tables when they do not yet exist."""
    with closing(sqlite3.connect(DATABASE_PATH)) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS task_runs (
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
                summary_report TEXT,
                task_id TEXT,
                retrieval_details TEXT,
                timings_ms TEXT,
                project_id TEXT
            )
            """
        )
        cols = {
            row[1]
            for row in connection.execute("PRAGMA table_info(task_runs)").fetchall()
        }
        for name in ("task_id", "retrieval_details", "timings_ms", "project_id"):
            if name not in cols:
                connection.execute(f"ALTER TABLE task_runs ADD COLUMN {name} TEXT")
        # Keep legacy runs visible under the sample toy_project ID.
        connection.execute(
            "UPDATE task_runs SET project_id = ? WHERE project_id IS NULL",
            (config.PROJECT_ROOT.name,),
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS recent_workspaces (
                path TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                project_id TEXT NOT NULL,
                last_opened_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.commit()


def record_recent_workspace(path, name, project_id):
    with closing(sqlite3.connect(DATABASE_PATH)) as connection:
        connection.execute(
            """
            INSERT INTO recent_workspaces (path, name, project_id, last_opened_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(path) DO UPDATE SET
                name = excluded.name,
                project_id = excluded.project_id,
                last_opened_at = CURRENT_TIMESTAMP
            """,
            (path, name, project_id),
        )
        connection.commit()


def list_recent_workspaces(limit=10):
    limit = max(1, min(int(limit), 50))
    with closing(sqlite3.connect(DATABASE_PATH)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT path, name, project_id, last_opened_at
            FROM recent_workspaces
            ORDER BY last_opened_at DESC, rowid DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def save_task_run(
    *,
    request,
    status,
    final_answer,
    step_count,
    execution_trace,
    test_results,
    retrieved_memory_ids=None,
    memory_updates=None,
    summary_report=None,
    task_id=None,
    retrieval_details=None,
    timings_ms=None,
    project_id=None,
):
    """Persist a completed or failed task run and return its UUID."""
    run_id = str(uuid.uuid4())
    with closing(sqlite3.connect(DATABASE_PATH)) as connection:
        connection.execute(
            """
            INSERT INTO task_runs (
                id, request, status, final_answer, step_count,
                execution_trace, test_results, retrieved_memory_ids,
                memory_updates, summary_report,
                task_id, retrieval_details, timings_ms, project_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                request,
                status,
                final_answer,
                step_count,
                json.dumps(execution_trace),
                json.dumps(test_results),
                json.dumps(retrieved_memory_ids or []),
                json.dumps(memory_updates or []),
                summary_report,
                task_id,
                json.dumps(retrieval_details if retrieval_details is not None else []),
                json.dumps(timings_ms) if timings_ms is not None else None,
                project_id,
            ),
        )
        connection.commit()
    return run_id


def list_task_runs(limit=20, project_id=None):
    """Return recent task runs with decoded JSON fields and NOOP updates removed."""
    limit = max(1, min(int(limit), 100))
    query = """
        SELECT id, request, timestamp, status, final_answer, step_count,
               execution_trace, test_results, retrieved_memory_ids,
               memory_updates, summary_report,
               task_id, retrieval_details, timings_ms, project_id
        FROM task_runs
    """
    params = []
    if project_id:
        query += " WHERE project_id = ?"
        params.append(project_id)
    query += " ORDER BY timestamp DESC, rowid DESC LIMIT ?"
    params.append(limit)

    with closing(sqlite3.connect(DATABASE_PATH)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(query, params).fetchall()

    runs = []
    for row in rows:
        item = dict(row)
        for key, default in (
            ("execution_trace", []),
            ("test_results", None),
            ("retrieved_memory_ids", []),
            ("memory_updates", []),
            ("retrieval_details", []),
            ("timings_ms", None),
        ):
            raw = item.get(key)
            if isinstance(raw, str):
                try:
                    item[key] = json.loads(raw)
                except json.JSONDecodeError:
                    item[key] = default
            elif raw is None:
                item[key] = default
        if isinstance(item["memory_updates"], list):
            item["memory_updates"] = [
                u for u in item["memory_updates"]
                if not isinstance(u, dict) or u.get("action") != "NOOP"
            ]
        runs.append(item)
    return runs
