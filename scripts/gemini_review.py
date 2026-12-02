"""Run a read-only Gemini review through the Antigravity CLI and print its findings or one skip line."""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile

DEFAULT_MODEL = "gemini-4-neon-high"


DEFAULT_TIMEOUT_S = 1800


def configured_timeout_s():
    try:
        minutes = float((os.environ.get("GEMINI_REVIEWER_TIMEOUT") or "").strip())
    except ValueError:
        return DEFAULT_TIMEOUT_S
    return round(minutes * 60) if minutes > 0 else DEFAULT_TIMEOUT_S


def model():
    return (os.environ.get("GEMINI_REVIEWER_MODEL") or "").strip() or DEFAULT_MODEL

SIGN_IN = re.compile(r"sign(ed)? in|login|unauthenticated|auth", re.IGNORECASE)
RANGE = re.compile(r"^(?![-.])(\S+?)\.\.(?![-.])(\S+)$")  # A..B only; no leading "-" so it never becomes a git option

OPENING = ("You are a read-only reviewer. Use only file viewing and search tools: do not edit, create or delete files "
           "and do not run shell commands. Read only files in the current directory and in {pkg}; any other path is "
           "blocked and ends the review. First read the project's CLAUDE.md, AGENTS.md or GEMINI.md if present, for "
           "its conventions. Verify every claim against the files before reporting it.")
CLOSING = ("Report each finding on one line, as plain text without links: severity (Critical, Important or Minor), "
           "file:line with the path relative to the current directory, the problem. "
           "If there are none, reply \"No issues.\"")
MIDDLES = {
    "design": ("Review the design document {pkg}/doc.md for this project. Find gaps, contradictions, unstated "
               "assumptions and claims about the codebase that are wrong."),
    "plan": ("Review the implementation plan {pkg}/doc.md against the spec its header names (if that file is not in "
             "the current directory, judge from the plan alone) and the codebase. Find missing work, wrong paths or "
             "signatures, steps that contradict each other, and tests that would not prove their task."),
    "code": ("Review the change in {pkg}/review.diff (commits in {pkg}/commits.txt) against the requirements in "
             "{pkg}/doc.md if present. The current directory is the code after the change. Find bugs, missing tests "
             "and requirement gaps."),
}


def skip(reason):
    return f"Gemini skipped: {reason}."


def find_agy():
    override = os.environ.get("GEMINI_REVIEWER_AGY")
    if override:
        return override if os.path.isfile(override) else None
    if os.name == "nt":
        candidates = [shutil.which("agy.exe")]
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidates += [os.path.join(local, "agy", "bin", "agy.exe"),
                           os.path.join(local, "Packages", "Claude_pzs8sxrjxfjjc", "LocalCache", "Local", "agy", "bin", "agy.exe")]
    else:  # macOS and Linux; never a .exe: WSL puts the Windows PATH on its own
        candidates = [shutil.which("agy"), os.path.expanduser("~/.local/bin/agy")]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True)


def review(kind, repo, doc=None, rng=None, agy=None, timeout_s=None):
    try:
        return _review(kind, repo, doc, rng, agy, timeout_s or configured_timeout_s())
    except Exception:
        return skip("agy failed")


def _review(kind, repo, doc, rng, agy, timeout_s):
    agy = agy or find_agy()
    if not agy or not os.path.isfile(agy):
        return skip("agy not found")
    top = git(repo, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        return skip("not a git repo")
    root = top.stdout.decode("utf-8", "replace").strip()
    if doc and not os.path.isabs(doc):
        doc = os.path.join(root, doc)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        pkg = os.path.realpath(tmp)
        if kind == "code":
            m = RANGE.match(rng or "") if "..." not in (rng or "") else None
            if not m or git(root, "rev-parse", "--verify", "--quiet", f"{m.group(2)}^{{commit}}").returncode != 0:
                return skip("couldn't read the diff")
            diff, log = git(root, "diff", "--end-of-options", rng), git(root, "log", "--oneline", "--end-of-options", rng)
            if diff.returncode != 0 or log.returncode != 0:
                return skip("couldn't read the diff")
            with open(os.path.join(pkg, "review.diff"), "wb") as f:
                f.write(diff.stdout)
            with open(os.path.join(pkg, "commits.txt"), "wb") as f:
                f.write(log.stdout)
            rev = m.group(2)
        elif kind in ("design", "plan") and doc:
            rev = "HEAD" if git(root, "rev-parse", "--verify", "--quiet", "HEAD").returncode == 0 else None
        else:
            return skip("agy failed")
        if doc:
            shutil.copyfile(doc, os.path.join(pkg, "doc.md"))
        wt = os.path.join(pkg, "wt")
        if rev and git(root, "worktree", "add", "--detach", wt, rev).returncode != 0:
            return skip("agy failed")
        try:
            return _run(agy, kind, pkg, wt if rev else pkg, timeout_s)
        finally:
            if rev:
                for args in (("worktree", "remove", "--force", wt), ("worktree", "prune")):
                    try:
                        git(root, *args)
                    except Exception:
                        pass


def _run(agy, kind, pkg, cwd, timeout_s):
    prompt = "\n\n".join(p.format(pkg=pkg) for p in (OPENING, MIDDLES[kind], CLOSING))
    cmd = ([sys.executable, agy] if agy.endswith(".py") else [agy]) + [
        "-p", prompt, "--model", model(), "--mode", "plan", "--add-dir", pkg, "--output-format", "json"]
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:  # files, not pipes: a lingering agy child can't block the wait
        p = subprocess.Popen(cmd, cwd=cwd, stdout=stdout, stderr=stderr, stdin=subprocess.DEVNULL,
                             start_new_session=(os.name != "nt"))
        try:
            p.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            _kill_tree(p)
            return skip("timed out")
        stdout.seek(0)
        stderr.seek(0)
        raw, err = stdout.read(), stderr.read().decode("utf-8", "replace")
    if p.returncode != 0 and SIGN_IN.search(err):
        return skip("not signed in")
    try:
        out = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return skip("agy failed")
    if p.returncode != 0 or not isinstance(out, dict) or out.get("status") != "SUCCESS":
        return skip("agy failed")
    response = out.get("response")
    if not isinstance(response, str) or not response.strip():
        denied = out.get("denied_actions") or []
        if any(isinstance(d, dict) and d.get("action") == "read_file" for d in denied):
            return skip("a file read was blocked")
        return skip("empty reply")
    return f"Gemini review ({model()}):\n{response.strip()}"


def _kill_tree(p):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    p.wait()


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv):
    try:
        p = _Parser(add_help=False)
        p.add_argument("--kind", required=True, choices=sorted(MIDDLES))
        p.add_argument("--repo", required=True)
        p.add_argument("--doc")
        p.add_argument("--range", dest="rng")
        a = p.parse_args(argv)
        print(review(a.kind, a.repo, doc=a.doc, rng=a.rng))
    except (Exception, SystemExit):
        print(skip("agy failed"))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
