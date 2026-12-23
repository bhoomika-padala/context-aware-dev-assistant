import os
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import config
import db as task_db
import main
import workspace as ws
from agent import tools
from memory import retrieval


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    runs_db = tmp_path / "task-runs.db"
    monkeypatch.setattr(task_db, "DATABASE_PATH", runs_db)
    task_db.initialize_database()
    monkeypatch.setattr(retrieval, "preload", lambda: None)
    return runs_db


def test_workspace_starts_closed_and_derives_project_ids(isolated_env, tmp_path):
    folder_a = tmp_path / "my_project"
    folder_b = tmp_path / "sub" / "my_project"
    folder_a.mkdir(parents=True)
    folder_b.mkdir(parents=True)

    with TestClient(main.app) as client:
        assert client.get("/api/workspace").json() == {"workspace": None}
        assert client.get("/api/files/tree").status_code == 409

        # Relative path rejected
        assert client.post("/api/workspace/open", json={"path": "relative/path"}).status_code == 400
        # Non-existent path rejected
        assert client.post("/api/workspace/open", json={"path": str(tmp_path / "missing")}).status_code == 404

        r_a = client.post("/api/workspace/open", json={"path": str(folder_a)})
        r_b = client.post("/api/workspace/open", json={"path": str(folder_b)})
        assert r_a.status_code == 200 and r_b.status_code == 200
        id_a = r_a.json()["workspace"]["project_id"]
        id_b = r_b.json()["workspace"]["project_id"]
        assert id_a != id_b

        # Sample toy_project keeps legacy project_id
        r_sample = client.post("/api/workspace/open", json={"path": str(config.WORKSPACE_DIR)})
        assert r_sample.status_code == 200
        assert r_sample.json()["workspace"]["project_id"] == config.PROJECT_ROOT.name
        assert r_sample.json()["workspace"]["is_sample"] is True

        recent = client.get("/api/workspace/recent").json()
        assert len(recent["workspaces"]) == 3
        assert recent["sample"]["project_id"] == config.PROJECT_ROOT.name

        assert client.post("/api/workspace/close").json() == {"workspace": None}


def test_lazy_tree_skips_internal_and_blocked_files(isolated_env, tmp_path):
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("git", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "pkg.js").write_text("js", encoding="utf-8")
    (root / ".venv").mkdir()
    (root / ".venv" / "pyvenv.cfg").write_text("v", encoding="utf-8")
    (root / ".env").write_text("SECRET=1", encoding="utf-8")
    (root / ".env.local").write_text("SECRET=2", encoding="utf-8")
    (root / "data.db").write_text("db", encoding="utf-8")
    (root / "old.bak").write_text("bak", encoding="utf-8")

    with TestClient(main.app) as client:
        client.post("/api/workspace/open", json={"path": str(root)})
        top = client.get("/api/files/tree").json()["entries"]
        names = [e["name"] for e in top]
        assert names == ["src"]
        assert top[0]["type"] == "dir" and top[0]["has_children"] is True

        sub = client.get("/api/files/tree", params={"path": "src"}).json()["entries"]
        assert [e["name"] for e in sub] == ["app.py"]

        # Blocked files cannot be read directly either
        for blocked in (".env", ".env.local", "data.db", "old.bak", ".git/config"):
            assert client.get("/api/files/content", params={"path": blocked}).status_code == 403

        # Agent list_files also skips node_modules and blocked files
        assert tools.list_files(root) == "src/app.py"


def test_file_crud_line_endings_and_conflict_check(isolated_env, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    crlf_path = root / "win.py"
    crlf_path.write_bytes(b"a = 1\r\nb = 2\r\n")

    with TestClient(main.app) as client:
        client.post("/api/workspace/open", json={"path": str(root)})

        opened = client.get("/api/files/content", params={"path": "win.py"}).json()
        assert opened["line_ending"] == "CRLF"
        assert opened["content"] == "a = 1\r\nb = 2\r\n"

        # Save preserves CRLF verbatim
        saved = client.put(
            "/api/files/content",
            json={"path": "win.py", "content": "a = 1\r\nb = 9\r\n", "version": opened["version"]},
        )
        assert saved.status_code == 200
        assert crlf_path.read_bytes() == b"a = 1\r\nb = 9\r\n"

        # External modification causes 409 conflict
        crlf_path.write_bytes(b"a = 99\r\nb = 9\r\n")
        conflict = client.put(
            "/api/files/content",
            json={"path": "win.py", "content": "stale", "version": saved.json()["version"]},
        )
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["code"] == "file_conflict"
        assert crlf_path.read_bytes() == b"a = 99\r\nb = 9\r\n"

        # Create file & dir, rename, delete
        assert client.post("/api/files", json={"path": "sub", "type": "dir"}).status_code == 201
        created = client.post(
            "/api/files",
            json={"path": "sub/new.py", "type": "file", "content": "x = 1\n"},
        )
        assert created.status_code == 201
        assert (root / "sub" / "new.py").read_bytes() == b"x = 1\n"

        renamed = client.post(
            "/api/files/rename",
            json={"old_path": "sub/new.py", "new_path": "sub/moved.py"},
        )
        assert renamed.status_code == 200
        assert not (root / "sub" / "new.py").exists()
        assert (root / "sub" / "moved.py").exists()

        # Refuse deleting workspace root
        assert client.delete("/api/files", params={"path": "."}).status_code == 403

        # Delete file & folder
        assert client.delete("/api/files", params={"path": "sub/moved.py"}).status_code == 200
        assert client.delete("/api/files", params={"path": "sub"}).status_code == 200
        assert not (root / "sub").exists()


def test_folder_delete_and_rename_refuse_blocked_or_git(isolated_env, tmp_path):
    root = tmp_path / "proj"
    (root / "has_env").mkdir(parents=True)
    (root / "has_env" / ".env").write_text("SECRET=1", encoding="utf-8")
    (root / "has_git" / ".git").mkdir(parents=True)
    (root / "has_db").mkdir(parents=True)
    (root / "has_db" / "local.sqlite3").write_text("db", encoding="utf-8")

    with TestClient(main.app) as client:
        client.post("/api/workspace/open", json={"path": str(root)})
        for name in ("has_env", "has_git", "has_db"):
            assert client.delete("/api/files", params={"path": name}).status_code == 403
            assert client.post(
                "/api/files/rename",
                json={"old_path": name, "new_path": f"{name}_renamed"},
            ).status_code == 403
            assert (root / name).exists()


def test_size_cap_and_binary_rejection(isolated_env, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "big.txt").write_bytes(b"a" * (ws.MAX_FILE_BYTES + 1))
    (root / "bin.dat").write_bytes(b"\x00\x01\x02\x03")

    with TestClient(main.app) as client:
        client.post("/api/workspace/open", json={"path": str(root)})
        assert client.get("/api/files/content", params={"path": "big.txt"}).status_code == 413
        assert client.get("/api/files/content", params={"path": "bin.dat"}).status_code == 415


def test_symlink_escape_rejected(isolated_env, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("top secret", encoding="utf-8")
    link = root / "escape.txt"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("OS does not permit creating symlinks in this environment")

    with TestClient(main.app) as client:
        client.post("/api/workspace/open", json={"path": str(root)})
        assert client.get("/api/files/content", params={"path": "escape.txt"}).status_code == 403
        assert "escape.txt" not in tools.list_files(root)


def _create_dir_link(link: Path, target: Path) -> None:
    import subprocess
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            check=True,
            capture_output=True,
            text=True,
        )
    else:
        os.symlink(target, link)


def test_junction_delete_and_rename_preserve_target(isolated_env, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    outside_dir = tmp_path / "real_target"
    outside_dir.mkdir()
    target_file = outside_dir / "keep_me.txt"
    target_file.write_bytes(b"important data\n")

    junc = root / "linked_dir"
    _create_dir_link(junc, outside_dir)
    assert ws.is_reparse_or_symlink(junc)

    with TestClient(main.app) as client:
        client.post("/api/workspace/open", json={"path": str(root)})
        # Reading through the junction must be blocked
        assert client.get("/api/files/content", params={"path": "linked_dir/keep_me.txt"}).status_code == 403
        # Tree and agent list_files must not expose the escaping junction
        assert client.get("/api/files/tree").json()["entries"] == []
        assert tools.list_files(root) == "(no files)"

        # Rename acts on the link itself; target survives untouched
        r_ren = client.post(
            "/api/files/rename",
            json={"old_path": "linked_dir", "new_path": "renamed_link"},
        )
        assert r_ren.status_code == 200, r_ren.text
        assert not os.path.lexists(junc)
        assert ws.is_reparse_or_symlink(root / "renamed_link")
        assert target_file.exists() and target_file.read_bytes() == b"important data\n"

        # Delete removes only the link; target survives untouched
        r_del = client.delete("/api/files", params={"path": "renamed_link"})
        assert r_del.status_code == 200, r_del.text
        assert not os.path.lexists(root / "renamed_link")
        assert target_file.exists() and target_file.read_bytes() == b"important data\n"

        # Deleting a real parent folder that contains a junction must NOT wipe the target
        nested_parent = root / "parent"
        nested_parent.mkdir()
        (nested_parent / "child.txt").write_bytes(b"ok\n")
        _create_dir_link(nested_parent / "inner_junc", outside_dir)
        r_del_parent = client.delete("/api/files", params={"path": "parent"})
        assert r_del_parent.status_code == 200, r_del_parent.text
        assert not nested_parent.exists()
        assert target_file.exists() and target_file.read_bytes() == b"important data\n"


def test_windows_env_name_variants_blocked(isolated_env, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    env_file = root / ".env"
    env_file.write_bytes(b"GROQ_API_KEY=real-secret\n")

    variants = (".env.", ".env ", ".env::$DATA", ".env. .", ".env:stream")
    with TestClient(main.app) as client:
        client.post("/api/workspace/open", json={"path": str(root)})
        for name in variants:
            assert client.get("/api/files/content", params={"path": name}).status_code == 403, name
            assert client.put(
                "/api/files/content",
                json={"path": name, "content": "OVERWRITTEN", "version": "deadbeef"},
            ).status_code == 403, name
            assert client.post(
                "/api/files",
                json={"path": name, "type": "file", "content": "CREATED"},
            ).status_code == 403, name
    assert env_file.read_bytes() == b"GROQ_API_KEY=real-secret\n"


def test_agent_edit_preserves_crlf_and_run_tests_strips_secrets(tmp_path, monkeypatch):
    f = tmp_path / "mod.py"
    f.write_bytes(b"x = 1\r\ny = 2\r\n")
    out = tools.execute(tmp_path, "edit_file", {"path": "mod.py", "old_text": "y = 2", "new_text": "y = 3"})
    assert out == "edited mod.py"
    assert f.read_bytes() == b"x = 1\r\ny = 3\r\n"

    monkeypatch.setenv("GROQ_API_KEY", "super-secret-value")
    monkeypatch.setenv("CUSTOM_APP_SECRET", "hidden-token")
    (tmp_path / "test_env.py").write_text(
        "import os\n"
        "def test_no_secrets():\n"
        "    assert 'GROQ_API_KEY' not in os.environ\n"
        "    assert 'CUSTOM_APP_SECRET' not in os.environ\n",
        encoding="utf-8",
    )
    res = tools.execute(tmp_path, "run_tests", {})
    assert "exit code 0" in res, res


def test_host_and_origin_headers_enforced(monkeypatch):
    # Restore strict production host allowlist (override conftest testserver entry)
    monkeypatch.setattr(main, "ALLOWED_HOSTS", {"127.0.0.1", "localhost", "[::1]", "::1"})
    with TestClient(main.app, base_url="http://127.0.0.1:8000") as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 403
        assert client.get("/api/health", headers={"Origin": "http://evil.example"}).status_code == 403
        assert client.get("/api/health", headers={"Origin": "http://localhost:5173"}).status_code == 200


def test_running_task_keeps_initial_workspace_snapshot_and_filters_runs(isolated_env, tmp_path, monkeypatch):
    dir_a = tmp_path / "proj_a"
    dir_b = tmp_path / "proj_b"
    dir_a.mkdir()
    dir_b.mkdir()
    captured = {}
    entered = threading.Event()
    proceed = threading.Event()

    from agent import loop
    def fake_run(project_id, request, use_memory=False, workspace=None, task_id=None):
        captured["project_id"] = project_id
        captured["workspace"] = workspace
        entered.set()
        assert proceed.wait(timeout=5)
        return {
            "task_id": task_id,
            "answer": "ok",
            "steps": 1,
            "trace": ["User: t", "Agent: ok"],
            "tool_events": [],
            "test_results": [],
            "injected": [],
            "retrieval_details": [],
            "timings_ms": {"retrieval_ms": 0, "agent_ms": 1, "memory_write_ms": 0, "total_ms": 1},
            "memory_updates": [],
            "memory_error": None,
        }

    monkeypatch.setattr(loop, "run_task", fake_run)

    with TestClient(main.app) as client:
        info_a = client.post("/api/workspace/open", json={"path": str(dir_a)}).json()["workspace"]
        info_b = client.post("/api/workspace/open", json={"path": str(dir_b)}).json()["workspace"]
        client.post("/api/workspace/open", json={"path": str(dir_a)})

        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(client.post, "/api/execute", json={"task": "run in A"})
            assert entered.wait(timeout=5)
            # Switch active workspace mid-run
            client.post("/api/workspace/open", json={"path": str(dir_b)})
            proceed.set()
            resp = fut.result(timeout=5)

        assert resp.status_code == 200
        assert captured["project_id"] == info_a["project_id"]
        assert captured["workspace"] == info_a["path"]

        runs_a = client.get("/api/runs", params={"project_id": info_a["project_id"]}).json()["runs"]
        runs_b = client.get("/api/runs", params={"project_id": info_b["project_id"]}).json()["runs"]
        assert len(runs_a) == 1 and runs_a[0]["project_id"] == info_a["project_id"]
        assert runs_b == []


def test_task_runs_migration_backfills_legacy_project_id(tmp_path, monkeypatch):
    legacy = tmp_path / "legacy-runs.db"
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
        con.execute(
            "INSERT INTO task_runs (id, request, status) VALUES ('old-1', 'legacy task', 'completed')"
        )
        con.commit()

    monkeypatch.setattr(task_db, "DATABASE_PATH", legacy)
    task_db.initialize_database()
    runs = task_db.list_task_runs(project_id=config.PROJECT_ROOT.name)
    assert len(runs) == 1 and runs[0]["id"] == "old-1"
