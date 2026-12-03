"""Stand-in for agy in tests: logs how it was called, then answers per FAKE_AGY_MODE."""
import json
import os
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
argv = sys.argv[1:]
if argv[:1] == ["usage"]:  # handled before any log access
    from datetime import datetime, timedelta, timezone
    if os.environ.get("FAKE_AGY_USAGE") == "missing":
        print("unknown command: usage", file=sys.stderr)
        sys.exit(2)
    now = datetime.now(timezone.utc)
    iso = lambda d: (now + d).strftime("%Y-%m-%dT%H:%M:%SZ")
    group = lambda name, a, b: {"name": name, "buckets": [
        {"id": "w", "window": "weekly", "remaining_fraction": a[0], "reset_time": a[1]},
        {"id": "f", "window": "5h", "remaining_fraction": b[0], "reset_time": b[1]}]}
    data = {"groups": [
        group("Claude and GPT models", (1, "1970-01-01T00:00:00Z"), (1, "1970-01-01T00:00:00Z")),
        group("Gemini Models", (0.3647, iso(timedelta(days=5, minutes=1))), (0.9751, iso(timedelta(hours=4, minutes=47, seconds=30))))]}
    print(json.dumps({"status": "SUCCESS", "response": "", "command": {"name": "usage", "data": data}}))
    sys.exit(0)
if argv[:1] == ["models"]:  # handled before any log access
    models = os.environ.get("FAKE_AGY_MODELS", "ready")
    if models == "hang_child":  # a lingering child holding stdout, then a hang
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
        time.sleep(30)
    if models == "signedout":
        print("not signed in", file=sys.stderr)
        sys.exit(1)
    if models == "ready":
        print("gemini-4-neon-high	Gemini 4 Neon (High)")
    print("gemini-4-hydrogen-high	Gemini 4 Hydrogen (High)")
    sys.exit(0)
mode = os.environ.get("FAKE_AGY_MODE", "ok")
child = None
if mode == "hang_child":  # a grandchild that inherits stdout, like an agy daemon; started before the log line
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])

pkg = argv[argv.index("--add-dir") + 1] if "--add-dir" in argv else None
head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
diff_path = os.path.join(pkg, "review.diff") if pkg else None
entry = {
    "argv": argv,
    "cwd": os.getcwd(),
    "head": head.stdout.strip() if head.returncode == 0 else None,
    "diff": open(diff_path, encoding="utf-8").read() if diff_path and os.path.exists(diff_path) else None,
    "pkg": sorted(os.listdir(pkg)) if pkg else None,
    "child_pid": child.pid if child else None,
    "files": sorted(os.listdir(".")),
    "greet": open("greet.py", encoding="utf-8").read() if os.path.exists("greet.py") else None,
    "question": open(os.path.join(pkg, "question.md"), encoding="utf-8").read() if pkg and os.path.exists(os.path.join(pkg, "question.md")) else None,
}
with open(os.environ["FAKE_AGY_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(entry) + "\n")

ok = {"status": "SUCCESS", "response": "Critical greet.py:5 wrong case ✓"}
if mode == "write":
    open("AGY_WAS_HERE.txt", "w").close()
    mode = "ok"
if mode == "ok":
    print(json.dumps(ok, ensure_ascii=False))
elif mode == "empty":
    print(json.dumps({"status": "SUCCESS", "response": ""}))
elif mode == "error":
    print(json.dumps({"status": "ERROR"}))
    sys.exit(1)
elif mode == "error0":
    print(json.dumps({"status": "ERROR"}))
elif mode == "badjson":
    print("not json")
elif mode == "blocked":
    print(json.dumps({"status": "SUCCESS", "response": "",
                      "denied_actions": [{"action": "read_file", "display_name": "ReadFile"}]}))
elif mode == "quota":  # quota used up: the exact shape agy 1.5.18 printed on 2026-12-02
    msg = "Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 2h3m44s."
    print(json.dumps({"status": "ERROR", "response": "", "error": msg}))
    print("error: " + msg, file=sys.stderr)
    print('AGY_ERROR: {"short_error":"RESOURCE_EXHAUSTED (code 429): ' + msg + '","status":"RESOURCE_EXHAUSTED","error_code":429}', file=sys.stderr)
    sys.exit(3)
elif mode == "quota_noreset":  # the same with no reset time given
    print('AGY_ERROR: {"status": "RESOURCE_EXHAUSTED", "error_code": 429}', file=sys.stderr)
    sys.exit(3)
elif mode == "quota_json":  # the same, reported in the JSON result instead
    print(json.dumps({"status": "ERROR", "error": "Rate limit reached for Gemini models; try again later"}))
elif mode == "signedout":
    print("Not signed in. Run agy to sign in.", file=sys.stderr)
    sys.exit(1)
elif mode in ("hang", "hang_child"):
    time.sleep(30)
