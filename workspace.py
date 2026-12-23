"""Workspace management, project_id derivation, and filesystem safety helpers."""

from __future__ import annotations

import hashlib
import os
import re
import threading
from pathlib import Path

import config

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

MAX_FILE_BYTES = 512 * 1024  # 512 KB

_BLOCKED_EXTENSIONS = (
    ".db",
    ".sqlite",
    ".sqlite3",
    ".bak",
    ".db-wal",
    ".db-shm",
    ".db-journal",
)

_SAFE_SUBPROCESS_ENV_KEYS = {
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "HOME",
    "HOMEDRIVE",
    "HOMEPATH",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "COMMONPROGRAMFILES",
    "COMMONPROGRAMFILES(X86)",
    "OS",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
    "PROCESSOR_IDENTIFIER",
    "VIRTUAL_ENV",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TERM",
    "PYTHONIOENCODING",
    "PYTHONUTF8",
}


class WorkspaceNotOpenError(RuntimeError):
    """Raised when an operation requires an open workspace folder."""


class FileConflictError(RuntimeError):
    """Raised when a file changed on disk since the caller opened it."""

    def __init__(self, message: str, current_version: str):
        super().__init__(message)
        self.current_version = current_version


def is_blocked_name(name: str) -> bool:
    """Return True for sensitive or database filenames that must never be exposed."""
    low = name.lower()
    if low == ".env" or low.startswith(".env."):
        return True
    return low.endswith(_BLOCKED_EXTENSIONS)


def _is_git_or_blocked(name: str) -> bool:
    return name.lower() == ".git" or is_blocked_name(name)


def derive_project_id(path: Path) -> str:
    """Derive a stable, unique project_id from an absolute directory path.

    Preserves the legacy project_id for the sample toy_project folder so
    existing memories remain accessible without migrating memory.db.
    """
    resolved = Path(path).resolve(strict=True)
    sample_root = config.WORKSPACE_DIR.resolve(strict=False)
    if resolved == sample_root:
        return config.PROJECT_ROOT.name

    norm = str(resolved).lower() if os.name == "nt" else str(resolved)
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:10]
    slug = re.sub(r"[^a-z0-9]+", "-", resolved.name.lower()).strip("-")[:32]
    if not slug:
        slug = "project"
    return f"{slug}-{digest}"


def compute_version(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()


def detect_line_ending(text: str) -> str:
    has_crlf = "\r\n" in text
    has_lf = "\n" in text.replace("\r\n", "")
    if has_crlf and has_lf:
        return "MIXED"
    if has_crlf:
        return "CRLF"
    if has_lf:
        return "LF"
    return "NONE"


def sanitize_subprocess_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Return a minimal subprocess environment with secrets and API keys stripped."""
    src = os.environ if base_env is None else base_env
    clean: dict[str, str] = {}
    for key, value in src.items():
        if key.upper() in _SAFE_SUBPROCESS_ENV_KEYS:
            clean[key] = value
    clean["PYTHONDONTWRITEBYTECODE"] = "1"
    return clean


def _check_not_blocked_parts(parts: tuple[str, ...]) -> None:
    for part in parts:
        if part in ("", "."):
            continue
        if _is_git_or_blocked(part):
            raise PermissionError(f"Access to '{part}' is not allowed")


def resolve_safe_path(
    root: Path | str,
    rel_path: str,
    *,
    allow_root: bool = False,
    check_blocked: bool = True,
) -> Path:
    """Resolve rel_path strictly inside root, blocking symlink escapes and sensitive files."""
    if not isinstance(rel_path, str) or "\x00" in rel_path:
        raise ValueError("Invalid path")

    root_resolved = Path(root).resolve(strict=True)
    cleaned = rel_path.strip()
    if cleaned in ("", "."):
        if allow_root:
            return root_resolved
        raise PermissionError("Operation is not allowed on the workspace root")

    req = Path(cleaned)
    candidate = req if req.is_absolute() else root_resolved / req

    # Verify the candidate resolves inside root (also catches symlink targets escaping root).
    try:
        resolved = candidate.resolve(strict=False)
        rel_resolved = resolved.relative_to(root_resolved)
    except (OSError, RuntimeError, ValueError) as exc:
        raise PermissionError("Path is outside the workspace") from exc

    # Also verify no existing intermediate component resolves outside root.
    if not req.is_absolute():
        probe = root_resolved
        for part in req.parts:
            if part in ("", "."):
                continue
            probe = probe / part
            if probe.exists() or probe.is_symlink():
                try:
                    probe.resolve(strict=False).relative_to(root_resolved)
                except (OSError, RuntimeError, ValueError) as exc:
                    raise PermissionError("Path escapes the workspace via symlink") from exc

    if resolved == root_resolved:
        if allow_root:
            return root_resolved
        raise PermissionError("Operation is not allowed on the workspace root")

    if check_blocked:
        if not req.is_absolute():
            _check_not_blocked_parts(req.parts)
        _check_not_blocked_parts(rel_resolved.parts)

    return resolved


def dir_contains_blocked_or_git(folder: Path) -> bool:
    """Return True if folder (recursively) contains .git or any blocked file."""
    for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
        for name in dirnames:
            if _is_git_or_blocked(name):
                return True
        for name in filenames:
            if _is_git_or_blocked(name):
                return True
    return False


def read_file_exact(path: Path, max_bytes: int = MAX_FILE_BYTES) -> dict:
    """Read a UTF-8 text file preserving exact bytes/line endings and rejecting binaries."""
    if not path.is_file():
        raise FileNotFoundError(f"No such file: {path.name}")
    size = path.stat().st_size
    if size > max_bytes:
        raise ValueError(f"File exceeds {max_bytes} byte limit ({size} bytes)")
    raw = path.read_bytes()
    if len(raw) > max_bytes:
        raise ValueError(f"File exceeds {max_bytes} byte limit ({len(raw)} bytes)")
    if b"\x00" in raw[:8192]:
        raise ValueError("Binary files cannot be opened in the editor")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("File is not valid UTF-8 text") from exc
    return {
        "content": text,
        "version": compute_version(raw),
        "size": len(raw),
        "line_ending": detect_line_ending(text),
    }


def write_file_exact(
    path: Path,
    content: str,
    *,
    expected_version: str | None = None,
    create_only: bool = False,
    max_bytes: int = MAX_FILE_BYTES,
) -> dict:
    """Write UTF-8 content verbatim (no newline translation) with optional conflict check."""
    raw = content.encode("utf-8")
    if len(raw) > max_bytes:
        raise ValueError(f"File exceeds {max_bytes} byte limit ({len(raw)} bytes)")

    if create_only:
        if path.exists() or path.is_symlink():
            raise FileExistsError("File already exists")
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        if not path.is_file():
            raise FileNotFoundError("File not found")
        if expected_version is not None:
            current_raw = path.read_bytes()
            current_version = compute_version(current_raw)
            if current_version != expected_version:
                raise FileConflictError(
                    "File has changed on disk since it was opened",
                    current_version=current_version,
                )

    path.write_bytes(raw)
    return {
        "version": compute_version(raw),
        "size": len(raw),
        "line_ending": detect_line_ending(content),
    }


def list_tree_level(root: Path, rel_dir: str = "") -> list[dict]:
    """List one directory level lazily, skipping internal/blocked entries."""
    root_resolved = Path(root).resolve(strict=True)
    target = resolve_safe_path(root_resolved, rel_dir, allow_root=True, check_blocked=True)
    if not target.is_dir():
        raise NotADirectoryError("Directory not found")

    entries: list[dict] = []
    with os.scandir(target) as it:
        for entry in it:
            name = entry.name
            if name in SKIP_DIRS or _is_git_or_blocked(name):
                continue
            entry_path = Path(entry.path)
            try:
                resolved = entry_path.resolve(strict=True)
                resolved.relative_to(root_resolved)
                rel_parts = resolved.relative_to(root_resolved).parts
                if any(_is_git_or_blocked(p) for p in rel_parts):
                    continue
            except (OSError, RuntimeError, ValueError):
                continue

            rel_posix = entry_path.relative_to(root_resolved).as_posix()
            try:
                is_dir = entry.is_dir(follow_symlinks=True)
            except OSError:
                continue

            size = None
            has_children = False
            if is_dir:
                try:
                    with os.scandir(entry_path) as sub:
                        has_children = any(
                            s.name not in SKIP_DIRS and not _is_git_or_blocked(s.name)
                            for s in sub
                        )
                except OSError:
                    has_children = False
            else:
                try:
                    size = entry.stat(follow_symlinks=True).st_size
                except OSError:
                    continue

            entries.append({
                "name": name,
                "path": rel_posix,
                "type": "dir" if is_dir else "file",
                "size": size,
                "has_children": has_children,
            })

    entries.sort(key=lambda e: (0 if e["type"] == "dir" else 1, e["name"].lower()))
    return entries


class WorkspaceManager:
    """Tracks the currently open folder (starts empty on every server startup)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current: dict | None = None

    def get(self) -> dict | None:
        with self._lock:
            return dict(self._current) if self._current else None

    def open(self, abs_path: str) -> dict:
        if not isinstance(abs_path, str) or not abs_path.strip():
            raise ValueError("Path must be a non-empty absolute directory path")
        if "\x00" in abs_path:
            raise ValueError("Invalid path")
        raw_path = Path(abs_path.strip())
        if not raw_path.is_absolute():
            raise ValueError("Path must be an absolute directory path")
        try:
            resolved = raw_path.resolve(strict=True)
        except FileNotFoundError as exc:
            raise FileNotFoundError("Folder does not exist") from exc
        if not resolved.is_dir():
            raise NotADirectoryError("Path is not a directory")

        sample_root = config.WORKSPACE_DIR.resolve(strict=False)
        info = {
            "path": str(resolved),
            "name": resolved.name or str(resolved),
            "project_id": derive_project_id(resolved),
            "is_sample": resolved == sample_root,
        }
        with self._lock:
            self._current = info
        return dict(info)

    def close(self) -> None:
        with self._lock:
            self._current = None

    def require(self) -> dict:
        current = self.get()
        if current is None:
            raise WorkspaceNotOpenError("No workspace folder is open")
        return current


manager = WorkspaceManager()
