"""Workspace selection and safe editor file-operation endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

import config
import db
import workspace as ws
from agent import tools

router = APIRouter()


class OpenWorkspaceRequest(BaseModel):
    path: str = Field(min_length=1, max_length=4096)


class SaveFileRequest(BaseModel):
    path: str = Field(min_length=1, max_length=4096)
    content: str = Field(max_length=ws.MAX_FILE_BYTES)
    version: str = Field(min_length=1, max_length=128)


class CreateFileRequest(BaseModel):
    path: str = Field(min_length=1, max_length=4096)
    type: Literal["file", "dir"] = "file"
    content: str = Field(default="", max_length=ws.MAX_FILE_BYTES)


class RenameFileRequest(BaseModel):
    old_path: str = Field(min_length=1, max_length=4096)
    new_path: str = Field(min_length=1, max_length=4096)


def _require_root() -> Path:
    try:
        active = ws.manager.require()
    except ws.WorkspaceNotOpenError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return Path(active["path"])


def _safe_link_or_http(root: Path, rel_path: str) -> Path:
    try:
        return ws.resolve_link_safe_path(root, rel_path, check_blocked=True)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/workspace")
def get_workspace():
    return {"workspace": ws.manager.get()}


@router.get("/api/workspace/recent")
def get_recent_workspaces(limit: int = Query(default=10, ge=1, le=50)):
    sample_root = config.WORKSPACE_DIR.resolve(strict=False)
    sample = None
    if sample_root.is_dir():
        sample = {
            "path": str(sample_root),
            "name": sample_root.name,
            "project_id": config.PROJECT_ROOT.name,
            "is_sample": True,
        }
    return {
        "workspaces": db.list_recent_workspaces(limit=limit),
        "sample": sample,
    }


@router.post("/api/workspace/open")
def open_workspace(payload: OpenWorkspaceRequest):
    try:
        info = ws.manager.open(payload.path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except NotADirectoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.record_recent_workspace(info["path"], info["name"], info["project_id"])
    return {"workspace": info}


@router.post("/api/workspace/close")
def close_workspace():
    ws.manager.close()
    return {"workspace": None}


@router.get("/api/files")
def list_workspace_files():
    root = _require_root()
    listing = tools.list_files(root)
    files = [] if listing == "(no files)" else listing.splitlines()
    return {"files": files}


@router.get("/api/files/tree")
def get_file_tree(path: str = Query(default="")):
    root = _require_root()
    try:
        entries = ws.list_tree_level(root, path)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except NotADirectoryError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"path": path, "entries": entries}


@router.get("/api/files/content")
def read_workspace_file(path: str = Query(min_length=1)):
    root = _require_root()
    resolved = _safe_or_http(root, path)
    try:
        data = ws.read_file_exact(resolved)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="File not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=413 if "byte limit" in str(exc) else 415, detail=str(exc)) from exc
    rel = resolved.relative_to(root.resolve()).as_posix()
    return {"path": rel, **data}


@router.put("/api/files/content")
def save_workspace_file(payload: SaveFileRequest):
    root = _require_root()
    resolved = _safe_or_http(root, payload.path)
    try:
        meta = ws.write_file_exact(
            resolved,
            payload.content,
            expected_version=payload.version,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="File not found") from exc
    except ws.FileConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "file_conflict",
                "message": str(exc),
                "current_version": exc.current_version,
            },
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    rel = resolved.relative_to(root.resolve()).as_posix()
    return {"path": rel, **meta}


@router.post("/api/files", status_code=201)
def create_workspace_entry(payload: CreateFileRequest):
    root = _require_root()
    resolved = _safe_or_http(root, payload.path)
    rel = resolved.relative_to(root.resolve()).as_posix()
    if payload.type == "dir":
        if resolved.exists() or resolved.is_symlink():
            raise HTTPException(status_code=409, detail="Path already exists")
        resolved.mkdir(parents=True, exist_ok=False)
        return {"path": rel, "type": "dir"}

    try:
        meta = ws.write_file_exact(resolved, payload.content, create_only=True)
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail="File already exists") from exc
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    return {"path": rel, "type": "file", **meta}


def _safe_or_http(root: Path, rel_path: str, *, allow_root: bool = False) -> Path:
    try:
        return ws.resolve_safe_path(
            root, rel_path, allow_root=allow_root, check_blocked=True
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/files/rename")
def rename_workspace_entry(payload: RenameFileRequest):
    root = _require_root()
    src = _safe_link_or_http(root, payload.old_path)
    dst = _safe_link_or_http(root, payload.new_path)

    src_is_link = ws.is_reparse_or_symlink(src)
    if not src_is_link and not src.exists():
        raise HTTPException(status_code=404, detail="Source path not found")
    if not src_is_link and src.is_dir() and ws.dir_contains_blocked_or_git(src):
        raise HTTPException(
            status_code=403,
            detail="Cannot rename a folder containing .git or blocked files",
        )
    if ws.is_reparse_or_symlink(dst) or dst.exists():
        raise HTTPException(status_code=409, detail="Destination path already exists")

    dst.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dst)
    root_resolved = root.resolve()
    return {
        "old_path": src.relative_to(root_resolved).as_posix(),
        "new_path": dst.relative_to(root_resolved).as_posix(),
    }


@router.delete("/api/files")
def delete_workspace_entry(path: str = Query(min_length=1)):
    root = _require_root()
    target = _safe_link_or_http(root, path)
    target_is_link = ws.is_reparse_or_symlink(target)
    if not target_is_link and not target.exists():
        raise HTTPException(status_code=404, detail="Path not found")

    if target_is_link:
        ws.remove_link_entry(target)
    elif target.is_dir():
        if ws.dir_contains_blocked_or_git(target):
            raise HTTPException(
                status_code=403,
                detail="Cannot delete a folder containing .git or blocked files",
            )
        ws.safe_rmtree(target)
    else:
        target.unlink()

    return {
        "path": target.relative_to(root.resolve()).as_posix(),
        "deleted": True,
    }
