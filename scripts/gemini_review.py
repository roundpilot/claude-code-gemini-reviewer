"""Run a read-only Gemini review through the Antigravity CLI and print its findings or one skip line."""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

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

QUOTA = re.compile(r"resource.?exhausted|429|quota|rate.?limit", re.IGNORECASE)
SIGN_IN = re.compile(r"sign(ed)? in|login|unauthenticated|auth", re.IGNORECASE)
RANGE = re.compile(r"^(?![-.])(\S+?)\.\.(?![-.])(\S+)$")  # A..B only; no leading "-" so it never becomes a git option

OPENING = ("You are a read-only reviewer. Use only file viewing and search tools: do not edit, create or delete files "
           "and do not run shell commands. Read only files in the current directory and in {pkg}; any other path is "
           "blocked and ends the review. First read the project's CLAUDE.md, AGENTS.md or GEMINI.md if present, for "
           "its conventions. Verify every claim against the files before reporting it.")
CLOSING = ("Report each finding on one line, as plain text without links: severity (Critical, Important or Minor), "
           "file:line with the path relative to the current directory, the problem. "
           "If there are none, reply \"No issues.\"")
FOCUS_WORDS = ("security", "performance", "tests", "simplicity", "correctness", "accessibility")
PR_NUMBER = re.compile(r"^[0-9]+$")
CACHE_TTL_S = 24 * 3600
ASK_CLOSING = "Answer in plain text without links. Cite file:line for each claim, and say plainly when you are unsure."
MIDDLES = {
    "design": ("Review the design document {pkg}/doc.md for this project. Find gaps, contradictions, unstated "
               "assumptions and claims about the codebase that are wrong."),
    "plan": ("Review the implementation plan {pkg}/doc.md against the spec its header names (if that file is not in "
             "the current directory, judge from the plan alone) and the codebase. Find missing work, wrong paths or "
             "signatures, steps that contradict each other, and tests that would not prove their task."),
    "ask": ("Answer the question in {pkg}/question.md about this repository, using {pkg}/doc.md as context if present. "
            "Read the code to answer it."),
    "code": ("Review the change in {pkg}/review.diff (commits in {pkg}/commits.txt) against the requirements in "
             "{pkg}/doc.md if present. The current directory is the code after the change. Find bugs, missing tests "
             "and requirement gaps."),
}


def skip(reason):
    return f"Gemini skipped: {reason}."


QUOTA_PAUSE_S = 5 * 3600  # Google refreshes the shared Gemini quota every five hours
RESETS_IN = re.compile(r"resets in ((?:\d+[hms])+)", re.IGNORECASE)


def _quota_file():
    return os.path.join(os.environ.get("GEMINI_REVIEWER_STATE_DIR") or os.path.expanduser("~/.cache/gemini-reviewer"), "quota.json")


def _quota_until():
    try:
        with open(_quota_file(), encoding="utf-8") as f:
            return float(json.load(f)["until"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _clear_quota_pause():
    try:
        os.remove(_quota_file())
    except OSError:
        pass


def _reset_seconds(text):
    m = RESETS_IN.search(text)
    if not m:
        return QUOTA_PAUSE_S
    units = {"h": 3600, "m": 60, "s": 1}
    return sum(int(n) * units[u] for n, u in re.findall(r"(\d+)([hms])", m.group(1).lower())) or QUOTA_PAUSE_S


def _quota_skip(until=None, text=""):
    if until is None:
        until = time.time() + _reset_seconds(text)
        try:
            os.makedirs(os.path.dirname(_quota_file()), exist_ok=True)
            with open(_quota_file(), "w", encoding="utf-8") as f:
                json.dump({"until": until}, f)
        except OSError:
            pass
    return skip(f"quota used up; trying again after {time.strftime('%H:%M', time.localtime(until))}")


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


DIFF_FLAGS = ("--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/")  # ignore the user's diff settings
NET_ENV = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}  # never wait for a credential prompt
NET_TIMEOUT_S = 120


def git_net(repo, *args):
    try:
        return subprocess.run(["git", "-C", repo, *args], capture_output=True, timeout=NET_TIMEOUT_S,
                              env={**os.environ, **NET_ENV}, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 1, b"", b"timed out")


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True)


def review(kind, repo, doc=None, rng=None, agy=None, timeout_s=None, uncommitted=False, pr=None,
           focus=None, question=None, fresh=False):
    try:
        return _review(kind, repo, doc, rng, agy, timeout_s or configured_timeout_s(), uncommitted, pr,
                       focus, question, fresh)
    except Exception:
        return skip("agy failed")


def _focus_words(focus):
    wanted = {x.strip().lower() for x in (focus or "").split(",")}
    return [w for w in FOCUS_WORDS if w in wanted]


def _sha(root, rev):
    r = git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    return r.stdout.decode().strip() if r.returncode == 0 else None


def _pr_range(root, number):
    """base..head commit IDs for a GitHub pull request, without creating or moving any ref."""
    if not PR_NUMBER.match(str(number or "")):
        return None
    heads = git_net(root, "ls-remote", "origin", "HEAD", f"refs/pull/{number}/head", f"refs/pull/{number}/merge")
    if heads.returncode != 0:
        return None
    shas = {}
    for line in heads.stdout.decode("utf-8", "replace").splitlines():
        if "\t" in line:
            sha, ref = line.split("\t", 1)
            shas[ref] = sha
    head, base_tip, merge = shas.get(f"refs/pull/{number}/head"), shas.get("HEAD"), shas.get(f"refs/pull/{number}/merge")
    if not head or not base_tip:
        return None
    wanted = [head, base_tip] + ([merge] if merge else [])
    if git_net(root, "fetch", "--quiet", "--no-write-fetch-head", "origin", *wanted).returncode != 0:
        return None
    if merge:  # GitHub's merge preview: its first parent is the tip of the branch the PR targets
        target = git(root, "rev-parse", "--verify", "--quiet", f"{merge}^1")
        if target.returncode == 0:
            base_tip = target.stdout.decode().strip()
    base = git(root, "merge-base", base_tip, head)
    return f"{base.stdout.decode().strip()}..{head}" if base.returncode == 0 else None


def _uncommitted_diff(root):
    """Staged, unstaged and untracked (not ignored) changes against HEAD, as one binary-safe patch."""
    parts = [git(root, "diff", "--binary", *DIFF_FLAGS, "HEAD")]
    if parts[0].returncode != 0:
        return None
    files = git(root, "ls-files", "-z", "--others", "--exclude-standard")
    for name in filter(None, files.stdout.decode("utf-8", "surrogateescape").split("\0")):
        d = git(root, "diff", "--binary", *DIFF_FLAGS, "--no-index", "--", "/dev/null", name)
        if d.returncode not in (0, 1):  # --no-index exits 1 when the files differ
            return None
        parts.append(d)
    return b"".join(x.stdout for x in parts)


def _cache_file(key):
    return os.path.join(os.path.dirname(_quota_file()), "cache", key + ".txt")


def _cache_get(key):
    path = _cache_file(key)
    try:
        when = os.path.getmtime(path)
        if time.time() - when > CACHE_TTL_S:
            return None
        with open(path, encoding="utf-8") as f:
            first, _, rest = f.read().partition("\n")
    except (OSError, ValueError):
        return None
    if not first.startswith("Gemini ") or not rest.strip():
        return None
    return f"{first} (cached from {time.strftime('%H:%M', time.localtime(when))})\n{rest}"


def _cache_put(key, text):
    folder = os.path.dirname(_cache_file(key))
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        if os.name != "nt":
            os.chmod(folder, 0o700)  # cached reviews quote private code
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if time.time() - os.path.getmtime(path) > CACHE_TTL_S:
                os.remove(path)
        tmp = _cache_file(key) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, _cache_file(key))
    except OSError:
        pass


def _review(kind, repo, doc, rng, agy, timeout_s, uncommitted, pr, focus, question, fresh):
    agy = agy or find_agy()
    if not agy or not os.path.isfile(agy):
        return skip("agy not found")
    top = git(repo, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        return skip("not a git repo")
    root = top.stdout.decode("utf-8", "replace").strip()
    if doc and not os.path.isabs(doc):
        doc = os.path.join(root, doc)
    words = _focus_words(focus)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        pkg = os.path.realpath(tmp)
        patch = None
        if uncommitted and kind in ("code", "ask"):
            if rng or pr:
                return skip("couldn't read the diff")
            rev = _sha(root, "HEAD")
            patch = _uncommitted_diff(root) if rev else None
            if patch is None:
                return skip("couldn't read the diff")
            if not patch.strip() and kind == "code":
                return skip("no changes to review")
        if kind == "code" and uncommitted:
            log = git(root, "log", "-1", "--oneline", "HEAD").stdout
            with open(os.path.join(pkg, "review.diff"), "wb") as f:
                f.write(patch)
            with open(os.path.join(pkg, "commits.txt"), "wb") as f:
                f.write(b"Uncommitted changes on top of " + log)
        elif kind == "code":
            if pr is not None:
                if rng:
                    return skip("couldn't read the diff")
                rng = _pr_range(root, pr)
                if not rng:
                    return skip("couldn't fetch that pull request")
            m = RANGE.match(rng or "") if "..." not in (rng or "") else None
            if not m or not _sha(root, m.group(2)):
                return skip("couldn't read the diff")
            diff = git(root, "diff", "--no-color", "--no-ext-diff", "--end-of-options", rng)
            log = git(root, "log", "--oneline", "--no-color", "--end-of-options", rng)
            if diff.returncode != 0 or log.returncode != 0:
                return skip("couldn't read the diff")
            with open(os.path.join(pkg, "review.diff"), "wb") as f:
                f.write(diff.stdout)
            with open(os.path.join(pkg, "commits.txt"), "wb") as f:
                f.write(log.stdout)
            rev = _sha(root, m.group(2))
        elif kind == "ask":
            if not (question or "").strip():
                return skip("no question")
            with open(os.path.join(pkg, "question.md"), "w", encoding="utf-8") as f:
                f.write(question)
            rev = _sha(root, "HEAD")
            if patch:
                with open(os.path.join(pkg, "review.diff"), "wb") as f:
                    f.write(patch)
        elif kind in ("design", "plan") and doc:
            rev = _sha(root, "HEAD")
        else:
            return skip("agy failed")
        if doc:
            shutil.copyfile(doc, os.path.join(pkg, "doc.md"))
        h = hashlib.sha256()
        for part in (kind, model(), ",".join(words), question or "", rev or ""):
            h.update(part.encode("utf-8") + b"\0")
        for name in ("review.diff", "doc.md"):
            path = os.path.join(pkg, name)
            if os.path.exists(path):
                with open(path, "rb") as f:
                    h.update(f.read())
            h.update(b"\0")
        key = h.hexdigest()
        if not fresh:
            cached = _cache_get(key)
            if cached:
                return cached
        until = _quota_until()
        if until is not None:
            if time.time() < until:
                return _quota_skip(until)
            _clear_quota_pause()
        wt = os.path.join(pkg, "wt")
        if rev and git(root, "worktree", "add", "--detach", wt, rev).returncode != 0:
            return skip("agy failed")
        try:
            if patch and patch.strip() and git(wt, "apply", "--binary", "--whitespace=nowarn", os.path.join(pkg, "review.diff")).returncode != 0:
                return skip("couldn't read the diff")
            result = _run(agy, kind, pkg, wt if rev else pkg, timeout_s, words)
            if not result.startswith("Gemini skipped"):
                _cache_put(key, result)
            return result
        finally:
            if rev:
                for args in (("worktree", "remove", "--force", wt), ("worktree", "prune")):
                    try:
                        git(root, *args)
                    except Exception:
                        pass


def _run(agy, kind, pkg, cwd, timeout_s, focus=()):
    parts = [OPENING.format(pkg=pkg), MIDDLES[kind].format(pkg=pkg)]
    if focus:
        parts.append(f"Pay particular attention to: {', '.join(focus)}.")
    parts.append(ASK_CLOSING if kind == "ask" else CLOSING)
    prompt = "\n\n".join(parts)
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
    failed = p.returncode != 0
    text = raw.decode("utf-8", "replace")
    if failed and QUOTA.search(err):
        return _quota_skip(text=err + text)
    if failed and SIGN_IN.search(err):
        return skip("not signed in")
    try:
        out = json.loads(text)
    except ValueError:
        return skip("agy failed")
    if failed or not isinstance(out, dict) or out.get("status") != "SUCCESS":
        return _quota_skip(text=text) if QUOTA.search(text) else skip("agy failed")
    response = out.get("response")
    if not isinstance(response, str) or not response.strip():
        denied = out.get("denied_actions") or []
        if any(isinstance(d, dict) and d.get("action") == "read_file" for d in denied):
            return skip("a file read was blocked")
        return skip("empty reply")
    return f"Gemini {'answer' if kind == 'ask' else 'review'} ({model()}):\n{response.strip()}"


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
        p.add_argument("--uncommitted", action="store_true")
        p.add_argument("--pr")
        p.add_argument("--focus")
        p.add_argument("--question")
        p.add_argument("--question-file")
        p.add_argument("--fresh", action="store_true")
        a = p.parse_args(argv)
        if a.question_file:
            with open(a.question_file, encoding="utf-8") as f:
                a.question = f.read()
        print(review(a.kind, a.repo, doc=a.doc, rng=a.rng, uncommitted=a.uncommitted, pr=a.pr, focus=a.focus,
                     question=a.question, fresh=a.fresh))
    except (Exception, SystemExit):
        print(skip("agy failed"))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
