from memory import retrieval, composer, links
from memory import database as db

def build_context_with_details(
    project_id, request, code_context="", categories=None, expand_links=True
):
    retrieved = retrieval.retrieve(project_id, request, categories)
    if expand_links:
        retrieved = links.expand(retrieved)
    prompt, used = composer.compose(request, retrieved, code_context)
    by_id = {h["id"]: h for hits in retrieved.values() for h in hits}
    details = []
    for mid in used:
        h = by_id.get(mid)
        if not h:
            continue
        details.append({
            "id": h["id"],
            "category": h.get("category"),
            "score": h.get("score"),
            "cosine": h.get("cosine"),
            "bm25": h.get("bm25"),
            "recency": h.get("recency"),
        })
    db.mark_used(used)
    return prompt, used, details

def build_context(project_id, request, code_context="", categories=None, expand_links=True):
    prompt, used, _ = build_context_with_details(
        project_id, request, code_context, categories, expand_links
    )
    return prompt, used

_ORIGINAL_BUILD_CONTEXT = build_context

def get_context(project_id, request, code_context="", categories=None, expand_links=True):
    return build_context(project_id, request, code_context, categories, expand_links)[0]

def record(project_id, trajectory, judge_fn=None, extractor=None, source_task_id=None):
    """Integration point 2: called by the agent after a task.
    Returns a log of what happened to each candidate (useful for review and evaluation)."""
    from memory import extract, judge, update
    extractor = extractor or extract.extract_candidates
    judge_fn = judge_fn or judge.judge
    log = []
    for cand in extractor(trajectory):
        res = update.consolidate(
            project_id, cand, judge=judge_fn, source_task_id=source_task_id
        )
        if cand["category"] == "task" and res["action"] == "EDIT":
            try:    # proposed transition; the developer confirms or overrides in the UI later
                db.set_task_state(res["id"], cand.get("task_state", "open"))
            except ValueError:
                pass
        if res["action"] != "NOOP":
            log.append({"candidate": cand, **res})
    return log