const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/$/, "");

function responseError(payload, status) {
  if (typeof payload?.detail === "string") return payload.detail;
  if (Array.isArray(payload?.detail)) {
    return payload.detail
      .map((issue) => issue.msg)
      .filter((message) => typeof message === "string")
      .join("; ");
  }
  if (typeof payload?.error === "string") return payload.error;
  return `Task execution failed with status ${status}.`;
}

async function requestJson(path, options, fallbackMessage) {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, options);
  } catch (error) {
    throw new Error("Could not connect to the coding agent API.", {
      cause: error,
    });
  }

  let payload;
  try {
    payload = await response.json();
  } catch (error) {
    throw new Error("The coding agent API returned an invalid response.", {
      cause: error,
    });
  }

  if (!response.ok) {
    const err = new Error(responseError(payload, response.status) || fallbackMessage);
    err.status = response.status;
    err.detail = payload?.detail;
    throw err;
  }

  if (!payload || typeof payload !== "object") {
    throw new Error("The coding agent API returned an invalid response.");
  }

  return payload;
}

export async function executeTask(taskStr, useMemory = true) {
  if (typeof taskStr !== "string" || !taskStr.trim()) {
    throw new TypeError("Task must be a non-empty string.");
  }

  return requestJson(
    "/api/execute",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        task: taskStr.trim(),
        use_memory: useMemory,
      }),
    },
    "Task execution failed.",
  );
}

export async function listFiles() {
  const payload = await requestJson(
    "/api/files",
    { method: "GET" },
    "Could not load workspace files.",
  );
  return Array.isArray(payload.files) ? payload.files : [];
}

export async function getFileContent(path) {
  if (typeof path !== "string" || !path.trim()) {
    throw new TypeError("File path must be a non-empty string.");
  }

  return requestJson(
    `/api/files/content?path=${encodeURIComponent(path)}`,
    { method: "GET" },
    "Could not load file contents.",
  );
}

function buildMemoryQueryString(options) {
  const params = new URLSearchParams();
  if (options.category !== undefined && options.category !== "") {
    params.set("category", options.category);
  }
  if (options.includeDeprecated !== undefined) {
    params.set("include_deprecated", options.includeDeprecated ? "true" : "false");
  }
  if (options.projectId !== undefined && options.projectId !== "") {
    params.set("project_id", options.projectId);
  }
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

export async function listMemories(options = {}) {
  const payload = await requestJson(
    `/memories${buildMemoryQueryString(options)}`,
    { method: "GET" },
    "Could not load memories.",
  );
  return Array.isArray(payload.memories) ? payload.memories : [];
}

export async function createMemory(payload) {
  return requestJson(
    "/memories",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: payload.project_id,
        category: payload.category,
        description: payload.description,
        experience: payload.experience,
        task_state: payload.task_state,
      }),
    },
    "Failed to create memory.",
  );
}

export async function updateMemory(id, payload) {
  return requestJson(
    `/memories/${id}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        description: payload.description,
        experience: payload.experience,
        task_state: payload.task_state,
      }),
    },
    "Failed to update memory.",
  );
}

export async function deprecateMemory(id) {
  return requestJson(
    `/memories/${id}/deprecate`,
    { method: "POST", headers: { "Content-Type": "application/json" } },
    "Failed to deprecate memory.",
  );
}

export async function listRuns(limit = 20, projectId) {
  const safeLimit = Math.max(1, Math.min(100, Number(limit) || 20));
  const params = new URLSearchParams({ limit: String(safeLimit) });
  if (typeof projectId === "string" && projectId.trim()) {
    params.set("project_id", projectId.trim());
  }
  const payload = await requestJson(
    `/api/runs?${params.toString()}`,
    { method: "GET" },
    "Could not load run history.",
  );
  return Array.isArray(payload.runs) ? payload.runs : [];
}

export async function getWorkspace() {
  const payload = await requestJson(
    "/api/workspace",
    { method: "GET" },
    "Could not read workspace status.",
  );
  return payload.workspace ?? null;
}

export async function getRecentWorkspaces(limit = 10) {
  const payload = await requestJson(
    `/api/workspace/recent?limit=${encodeURIComponent(limit)}`,
    { method: "GET" },
    "Could not load recent folders.",
  );
  return {
    workspaces: Array.isArray(payload.workspaces) ? payload.workspaces : [],
    sample: payload.sample ?? null,
  };
}

export async function openWorkspace(path) {
  if (typeof path !== "string" || !path.trim()) {
    throw new TypeError("Folder path must be a non-empty absolute path.");
  }
  const payload = await requestJson(
    "/api/workspace/open",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: path.trim() }),
    },
    "Could not open folder.",
  );
  return payload.workspace;
}

export async function closeWorkspace() {
  await requestJson(
    "/api/workspace/close",
    { method: "POST" },
    "Could not close folder.",
  );
  return null;
}

export async function getFileTree(path = "") {
  const qs = path ? `?path=${encodeURIComponent(path)}` : "";
  const payload = await requestJson(
    `/api/files/tree${qs}`,
    { method: "GET" },
    "Could not load folder contents.",
  );
  return Array.isArray(payload.entries) ? payload.entries : [];
}

export async function saveFileContent(path, content, version) {
  return requestJson(
    "/api/files/content",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, content, version }),
    },
    "Could not save file.",
  );
}

export async function createFileEntry(path, type = "file", content = "") {
  return requestJson(
    "/api/files",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, type, content }),
    },
    `Could not create ${type === "dir" ? "folder" : "file"}.`,
  );
}

export async function renameFileEntry(oldPath, newPath) {
  return requestJson(
    "/api/files/rename",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ old_path: oldPath, new_path: newPath }),
    },
    "Could not rename item.",
  );
}

export async function deleteFileEntry(path) {
  return requestJson(
    `/api/files?path=${encodeURIComponent(path)}`,
    { method: "DELETE" },
    "Could not delete item.",
  );
}