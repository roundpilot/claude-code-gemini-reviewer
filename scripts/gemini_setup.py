"""Setup helper: `check` reports what Gemini reviews need as JSON; `sample <dir>` makes a tiny repo with a planted bug."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

from gemini_review import _kill_tree, find_agy, model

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
    elif argv[:1] == ["sample"] and len(argv) == 2:
        print(sample(argv[1]))
    else:
        print("usage: gemini_setup.py check | sample <dir>")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
