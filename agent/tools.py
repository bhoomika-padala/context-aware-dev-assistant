import json
import os
import re
import subprocess
import sys
from pathlib import Path

import config
import workspace as ws

SKIP = ws.SKIP_DIRS

TOOLS = [
    {
        "name": "list_files",
        "description": "List all files in the project workspace.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "read_file",
        "description": "Read a text file from the workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative path",
                }
            },
            "required": ["path"],
        },
    },
    {
        "name": "search_files",
        "description": (
            "Search the workspace for a text string (case-insensitive). "
            "Returns matching lines as path:line: text."
        ),
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "edit_file",
        "description": (
            "Replace old_text with new_text in a file. "
            "old_text must match exactly once. "
            "To create a new file, use an empty old_text."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
            },
            "required": ["path", "old_text", "new_text"],
        },
    },
    {
        "name": "run_tests",
        "description": (
            "Run pytest in the workspace. "
            "Optional target is a test file or directory."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "target": {"type": "string"}
            },
            "required": [],
        },
    },
]


def _safe(root, rel):
    return ws.resolve_safe_path(root, rel, allow_root=True, check_blocked=True)


def _clip(text):
    text = str(text)
    n = config.TOOL_OUTPUT_MAX_CHARS
    return text if len(text) <= n else text[:n] + "\n...[truncated]"


def list_files(root):
    root = Path(root).resolve()
    found = []

    for dirpath, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in SKIP and d.lower() != ".git"]

        for filename in files:
            if ws.is_blocked_name(filename):
                continue

            file_path = Path(dirpath) / filename
            try:
                resolved = file_path.resolve(strict=True)
                resolved.relative_to(root)
                if any(ws.is_blocked_name(p) or p.lower() == ".git" for p in resolved.relative_to(root).parts):
                    continue
            except (OSError, RuntimeError, ValueError):
                continue

            found.append(file_path.relative_to(root).as_posix())

    return "\n".join(sorted(found)) or "(no files)"


def read_file(root, path):
    p = ws.resolve_safe_path(root, path, allow_root=False, check_blocked=True)

    if not p.is_file():
        raise ValueError(f"no such file: {path}")

    if p.stat().st_size > ws.MAX_FILE_BYTES:
        raise ValueError(f"file exceeds {ws.MAX_FILE_BYTES} byte limit")

    with open(p, "r", encoding="utf-8", errors="replace", newline="") as fh:
        return _clip(fh.read())


def edit_file(root, path, old_text, new_text):
    p = ws.resolve_safe_path(root, path, allow_root=False, check_blocked=True)

    if old_text == "":
        if p.exists() or p.is_symlink():
            raise ValueError("file exists; give the old_text you want to replace")

        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(new_text)
        return f"created {path}"

    if not p.is_file():
        raise ValueError(f"no such file: {path}")

    with open(p, "r", encoding="utf-8", newline="") as fh:
        content = fh.read()

    n = content.count(old_text)
    if n == 1:
        updated = content.replace(old_text, new_text, 1)
    elif n == 0 and "\r\n" in content and "\r\n" not in old_text and "\n" in old_text:
        old_crlf = old_text.replace("\n", "\r\n")
        n_crlf = content.count(old_crlf)
        if n_crlf == 0:
            raise ValueError(
                "old_text not found; read the file and copy the text exactly"
            )
        if n_crlf > 1:
            raise ValueError(
                f"old_text matches {n_crlf} places; include more surrounding lines"
            )
        new_crlf = new_text.replace("\r\n", "\n").replace("\n", "\r\n")
        updated = content.replace(old_crlf, new_crlf, 1)
    elif n == 0:
        raise ValueError(
            "old_text not found; read the file and copy the text exactly"
        )
    else:
        raise ValueError(
            f"old_text matches {n} places; include more surrounding lines"
        )

    with open(p, "w", encoding="utf-8", newline="") as fh:
        fh.write(updated)
    return f"edited {path}"


def run_tests(root, target=""):
    root = Path(root).resolve()

    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "--no-header",
        "-p",
        "no:cacheprovider",
    ]

    if target:
        cmd.append(str(_safe(root, target)))

    env = ws.sanitize_subprocess_env()

    try:
        p = subprocess.run(
            cmd,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=config.TEST_TIMEOUT,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return f"Error: tests timed out after {config.TEST_TIMEOUT}s"

    return _clip(
        f"exit code {p.returncode}\n{p.stdout}{p.stderr}"
    )


def search_files(root, query):
    root = Path(root).resolve()
    q = query.lower()
    hits = []

    for rel in list_files(root).splitlines():
        if rel == "(no files)" or rel.endswith((".png", ".jpg", ".zip", ".pyc")):
            continue
        try:
            p = ws.resolve_safe_path(root, rel, allow_root=False, check_blocked=True)
            if p.stat().st_size > ws.MAX_FILE_BYTES:
                continue
            text = p.read_text(encoding="utf-8")
        except (PermissionError, UnicodeDecodeError, OSError, ValueError):
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if q in line.lower():
                hits.append(f"{rel}:{i}: {line.strip()[:160]}")
        if len(hits) >= 50:
            break

    return _clip("\n".join(hits) or "(no matches)")


def execute(root, name, args):
    """Run one tool call. Never raises: errors go back to the model as text."""

    try:
        if name == "list_files":
            return list_files(root)

        if name == "read_file":
            return read_file(root, args["path"])

        if name == "search_files":
            return search_files(root, args["query"])

        if name == "edit_file":
            return edit_file(
                root,
                args["path"],
                args["old_text"],
                args["new_text"],
            )

        if name == "run_tests":
            return run_tests(root, args.get("target", ""))

        return f"Error: unknown tool {name}"

    except KeyError as e:
        return f"Error: missing argument {e}"

    except Exception as e:
        return f"Error: {type(e).__name__}: {e}"