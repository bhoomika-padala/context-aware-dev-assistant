from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

import config
from agent import tools
from memory import database as memory_database
from memory import links
from memory import retrieval
from memory.pipeline import build_context


router = APIRouter()


class ContextRequest(BaseModel):
    project_id: str = Field(min_length=1, max_length=200)
    query: str = Field(min_length=1, max_length=20_000)


class MemoryRequest(BaseModel):
    project_id: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1)
    description: str = Field(min_length=1, max_length=300)
    experience: str = Field(min_length=1, max_length=600)
    task_state: str | None = None


class MemoryEditRequest(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    experience: str = Field(min_length=1, max_length=600)
    task_state: str | None = None


def _serialize_memory(row):
    item = dict(row)
    item.pop("embedding", None)
    return item


def _resolve_workspace_file(path: str) -> tuple[Path, str]:
    if not path or not path.strip():
        raise HTTPException(status_code=403, detail="Invalid workspace path")
    root = Path(config.WORKSPACE_DIR).resolve()
    requested = Path(path)
    candidate = requested if requested.is_absolute() else root / requested
    try:
        resolved = candidate.resolve(strict=False)
        rel = resolved.relative_to(root)
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(
            status_code=403,
            detail="Path must remain inside workspace",
        ) from exc
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return resolved, rel.as_posix()


@router.get("/health")
@router.get("/api/health")
def health():
    return {"status": "ok"}


@router.get("/api/files")
def list_workspace_files():
    listing = tools.list_files(config.WORKSPACE_DIR)
    files = [] if listing == "(no files)" else listing.splitlines()
    return {"files": files}


@router.get("/api/files/content")
def read_workspace_file(path: str = Query(min_length=1)):
    resolved, rel = _resolve_workspace_file(path)
    return {
        "path": rel,
        "content": resolved.read_text(encoding="utf-8", errors="replace"),
    }


@router.post("/context")
def get_project_context(payload: ContextRequest):
    try:
        context, memory_ids = build_context(
            payload.project_id,
            payload.query,
        )
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"context": context, "retrieved_memory_ids": memory_ids}


@router.get("/memories")
def list_memories(
    project_id: str | None = None,
    category: str | None = None,
    include_deprecated: bool = False,
):
    pid = project_id or config.PROJECT_ROOT.name
    try:
        rows = memory_database.list_memories(
            pid,
            category=category,
            include_deprecated=include_deprecated,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    rows.sort(key=lambda m: (m["updated_at"], m["id"]), reverse=True)
    return {"memories": [_serialize_memory(r) for r in rows]}


@router.post("/memories", status_code=201)
def create_memory(payload: MemoryRequest):
    try:
        memory_id = memory_database.add_memory(
            payload.project_id,
            payload.category,
            payload.description,
            payload.experience,
            task_state=payload.task_state,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    retrieval.index_memory(memory_id)
    links.create_links(payload.project_id, memory_id)
    return {"memory_id": memory_id}


@router.patch("/memories/{memory_id}")
def edit_memory(memory_id: int, payload: MemoryEditRequest):
    existing = memory_database.get_memory(memory_id)
    if existing is None or existing["status"] != "active":
        raise HTTPException(status_code=404, detail="Active memory not found")
    state_change = (
        payload.task_state is not None
        and payload.task_state != existing.get("task_state")
    )
    if state_change:
        if existing["category"] != "task":
            raise HTTPException(status_code=422, detail="Not a task entry")
        if payload.task_state not in memory_database._TRANSITIONS.get(
            existing["task_state"], set()
        ):
            raise HTTPException(
                status_code=422,
                detail=f"Invalid transition {existing['task_state']} -> {payload.task_state}",
            )
    updated = memory_database.edit_memory(
        memory_id,
        payload.description,
        payload.experience,
        embedding=existing.get("embedding"),
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Active memory not found")
    if state_change:
        memory_database.set_task_state(memory_id, payload.task_state)
    retrieval.index_memory(memory_id)
    memory_database.clear_links(memory_id)
    links.create_links(existing["project_id"], memory_id)
    return {"memory": _serialize_memory(memory_database.get_memory(memory_id))}


@router.post("/memories/{memory_id}/deprecate")
def deprecate_memory(memory_id: int):
    if not memory_database.deprecate_memory(memory_id):
        raise HTTPException(status_code=404, detail="Active memory not found")
    return {"memory_id": memory_id, "status": "deprecated"}
