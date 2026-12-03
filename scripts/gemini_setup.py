"""Setup helper: `check` reports what Gemini reviews need as JSON; `sample <dir>` makes a tiny repo with a planted bug."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

from gemini_review import CACHE_TTL_S, _kill_tree, _quota_file, _quota_until, configured_timeout_s, find_agy, model
from gemini_reminder import auto_on
import time

IDENTITY = ["-c", "user.name=gemini-reviewer", "-c", "user.email=gemini-reviewer@example.invalid", "-c", "commit.gpgsign=false"]


def _models(agy, timeout_s=60):
    cmd = ([sys.executable, agy] if agy.endswith(".py") else [agy]) + ["models"]
    try:
        with tempfile.TemporaryFile() as out:  # a file, not a pipe: a lingering agy child can't block the wait
            p = subprocess.Popen(cmd, stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                 start_new_session=(os.name != "nt"))
            try:
                p.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                _kill_tree(p)
                return False, ""
            out.seek(0)
            return p.returncode == 0, out.read().decode("utf-8", "replace")
    except OSError:
        return False, ""


def check():
    result = {"platform": "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux", "git": shutil.which("git") is not None,
              "agy": None, "signed_in": False, "model": model(), "model_ok": False, "models": []}
    try:
        result["agy"] = find_agy()
        if result["agy"]:
            result["signed_in"], out = _models(result["agy"])
            ids = [line.split()[0] for line in out.splitlines() if line.strip() and not line.startswith("Fetching")]
            result["models"] = [i for i in ids if i.startswith("gemini-")]
            result["model_ok"] = result["model"] in ids
    except Exception:
        pass
    return result


def _resets_in(seconds):
    if seconds <= 0:
        return "now"
    if seconds < 3600:
        return f"{max(1, -(-int(seconds) // 60))}m"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h {int(seconds % 3600 // 60)}m"
    return f"{int(seconds // 86400)}d {int(seconds % 86400 // 3600)}h"


def _quota(agy):
    """The Gemini group's 5-hour and weekly quota from `agy usage --json`, or (None, None)."""
    from datetime import datetime
    cmd = ([sys.executable, agy] if agy.endswith(".py") else [agy]) + ["usage", "--json"]
    try:
        with tempfile.TemporaryFile() as out:
            p = subprocess.Popen(cmd, stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                 start_new_session=(os.name != "nt"))
            try:
                p.wait(timeout=60)
            except subprocess.TimeoutExpired:
                _kill_tree(p)
                return None, None
            out.seek(0)
            data = json.loads(out.read().decode("utf-8", "replace"))["command"]["data"]
        group = next(g for g in data["groups"] if g["name"].lower().startswith("gemini"))
        found = {}
        for b in group["buckets"]:
            reset = datetime.fromisoformat(b["reset_time"].replace("Z", "+00:00")).timestamp()
            left = reset - time.time()
            found[b["window"]] = {
                "remaining_percent": round(float(b["remaining_fraction"]) * 100),
                "resets_in": _resets_in(left),
                "resets_at": time.strftime("%H:%M" if b["window"] == "5h" else "%a %d %b %H:%M", time.localtime(reset)),
            }
        return found.get("5h"), found.get("weekly")
    except Exception:
        return None, None


def status():
    result = check()
    until = _quota_until()
    cache = os.path.join(os.path.dirname(_quota_file()), "cache")
    try:
        fresh = [n for n in os.listdir(cache) if time.time() - os.path.getmtime(os.path.join(cache, n)) <= CACHE_TTL_S]
    except OSError:
        fresh = []
    five, weekly = _quota(result["agy"]) if result["agy"] and result["signed_in"] else (None, None)
    result.update({
        "quota_5h": five,
        "quota_weekly": weekly,
        "timeout_minutes": round(configured_timeout_s() / 60),
        "auto": "on" if auto_on() else "off",
        "quota_paused_until": time.strftime("%H:%M", time.localtime(until)) if until and until > time.time() else None,
        "cached_results": len(fresh),
    })
    return result


def _git(repo, *args):
    return subprocess.run(["git", *IDENTITY, "-C", repo, *args], capture_output=True, text=True, check=True).stdout.strip()


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def sample(repo):
    os.makedirs(repo, exist_ok=True)
    _git(repo, "init", "-q")
    _write(os.path.join(repo, "greet.py"), "def greet(name):\n    return f'Hello, {name}!'\n")
    _git(repo, "add", "greet.py")
    _git(repo, "commit", "-q", "-m", "add greet")
    base = _git(repo, "rev-parse", "HEAD")
    _write(os.path.join(repo, "greet.py"),
           "def greet(name):\n    return f'Hello, {name}!'\n\n\ndef shout(name):\n    return greet(name).lower()\n")
    _git(repo, "commit", "-q", "-am", "add shout: greet(name) in upper case")
    return f"{base}..{_git(repo, 'rev-parse', 'HEAD')}"


def main(argv):
    if argv[:1] == ["check"]:
        print(json.dumps(check()))
    elif argv[:1] == ["status"]:
        print(json.dumps(status()))
    elif argv[:1] == ["sample"] and len(argv) == 2:
        print(sample(argv[1]))
    else:
        print("usage: gemini_setup.py check | status | sample <dir>")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
