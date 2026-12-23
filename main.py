from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.execution import router as execution_router
from api.main import router as memory_router
from api.workspace import router as workspace_router
from db import initialize_database
from memory import retrieval
from memory.database import initialize_database as initialize_memory_database

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
ALLOWED_ORIGINS = {
    "http://localhost:5173",
    "http://127.0.0.1:5173",
}


def _host_without_port(host_header: str) -> str:
    raw = (host_header or "").strip().lower()
    if raw.startswith("["):
        end = raw.find("]")
        return raw[: end + 1] if end != -1 else raw
    return raw.rsplit(":", 1)[0]


@asynccontextmanager
async def lifespan(app):
    initialize_database()
    initialize_memory_database()
    retrieval.preload()
    yield


app = FastAPI(title="Coding Agent API", lifespan=lifespan)


@app.middleware("http")
async def enforce_local_host_and_origin(request, call_next):
    host = _host_without_port(request.headers.get("host", ""))
    if host not in ALLOWED_HOSTS:
        return JSONResponse(status_code=403, content={"detail": "Forbidden host"})

    origin = request.headers.get("origin")
    if origin is not None and origin not in ALLOWED_ORIGINS:
        return JSONResponse(status_code=403, content={"detail": "Forbidden origin"})

    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(ALLOWED_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(workspace_router)
app.include_router(execution_router)
app.include_router(memory_router)