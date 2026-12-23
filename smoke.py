import time
import config
from agent.loop import run_task
from memory import retrieval

PROJECT = config.PROJECT_ROOT.name

# 1. Preload check
t0 = time.time()
retrieval.preload()
print(f"[PRELOAD] {time.time() - t0:.2f}s")

# 2. Read-only listing -> should NOT record memory
t0 = time.time()
res1 = run_task(PROJECT, "list what the project folder contains", use_memory=True)
print(f"\n[TEST 1: list files] {time.time() - t0:.2f}s | steps={res1['steps']}")
print("  injected:", len(res1["injected"]))
print("  memory_updates:", res1["memory_updates"])  # Expect: None
print("  memory_error:", res1["memory_error"])

# 3. Same convention twice -> second run should NOOP (or EDIT), NOT ADD a duplicate
rule = "Always use docstrings for public functions in math modules."
res2 = run_task(PROJECT, rule, use_memory=True)
print(f"\n[TEST 2a: convention 1st] steps={res2['steps']} | updates={res2['memory_updates']}")

res3 = run_task(PROJECT, rule, use_memory=True)
print(f"[TEST 2b: convention 2nd] steps={res3['steps']} | updates={res3['memory_updates']}")

# 4. Bug fix / edit -> should clear `seen` after edit_file and re-run tests
res4 = run_task(
    PROJECT,
    "Check the math files and ensure compound_interest.py raises ValueError if years < 0. Run tests.",
    use_memory=True,
)
print(f"\n[TEST 3: edit + retest] steps={res4['steps']} | tests_run={len(res4['test_results'])}")
print("  answer:", res4["answer"][:200])