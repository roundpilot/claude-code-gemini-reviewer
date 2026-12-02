import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from gemini_review import configured_timeout_s, find_agy, review

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "fake_agy.py")
SCRIPT = os.path.join(os.path.dirname(HERE), "scripts", "gemini_review.py")
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True,
                          env={**os.environ, **GIT_ENV}).stdout


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def norm(p):
    return os.path.normcase(os.path.abspath(p))


def pid_alive(pid):  # never os.kill(pid, 0): on Windows that sends CTRL_C_EVENT
    for _ in range(20):
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
            alive = str(pid) in out
        elif os.path.isdir("/proc"):
            try:
                with open(f"/proc/{pid}/stat") as f:
                    alive = f.read().split(")")[-1].split()[0] != "Z"
            except OSError:
                alive = False
        else:  # macOS has no /proc
            stat = subprocess.run(["ps", "-p", str(pid), "-o", "stat="], capture_output=True, text=True).stdout.strip()
            alive = bool(stat) and not stat.startswith("Z")
        if not alive:
            return False
        time.sleep(0.1)
    return True


class ReviewTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ)  # isolate from the user's own GEMINI_REVIEWER_MODEL
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GEMINI_REVIEWER_MODEL", None)
        os.environ.pop("GEMINI_REVIEWER_TIMEOUT", None)
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = tmp.name
        os.environ["GEMINI_REVIEWER_STATE_DIR"] = os.path.join(root, "state")  # never the user's real quota pause
        self.repo = os.path.join(root, "with space", "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        write(os.path.join(self.repo, "greet.py"), "def greet(name):\n    return f'Hello, {name}!'\n")
        write(os.path.join(self.repo, "docs/plans/p.md"), "# Plan\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD").strip()
        write(os.path.join(self.repo, "greet.py"),
              "def greet(name):\n    return f'Hello, {name}!'\n\n\ndef shout(name):\n    return greet(name).lower()\n")
        git(self.repo, "commit", "-q", "-am", "shout")
        self.head = git(self.repo, "rev-parse", "HEAD").strip()
        write(os.path.join(self.repo, "big.txt"), "".join(f"line {i}\n" for i in range(5000)))
        git(self.repo, "add", "big.txt")
        git(self.repo, "commit", "-q", "-m", "big")
        self.head2 = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "checkout", "-q", self.head)
        self.rng = f"{self.base}..{self.head}"
        self.empty_repo = os.path.join(root, "empty")
        os.makedirs(self.empty_repo)
        git(self.empty_repo, "init", "-q")
        self.plain_dir = os.path.join(root, "plain")
        os.makedirs(self.plain_dir)
        self.outside_doc = os.path.join(root, "outside", "design.md")
        write(self.outside_doc, "# Design\n")
        self.log = os.path.join(root, "agy.log")
        os.environ["FAKE_AGY_LOG"] = self.log
        self.env_with_fake = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
        self.env_with_fake.update(GEMINI_REVIEWER_AGY=FAKE, FAKE_AGY_MODE="ok")

    def code(self, mode="ok", rng=None, doc=None, timeout_s=None, **kw):
        os.environ["FAKE_AGY_MODE"] = mode
        if not kw.get("uncommitted") and not kw.get("pr"):
            rng = rng or self.rng
        return review("code", self.repo, doc=doc, rng=rng, agy=FAKE, timeout_s=timeout_s, **kw)

    def calls(self):
        if not os.path.exists(self.log):
            return 0
        with open(self.log, encoding="utf-8") as f:
            return len(f.read().splitlines())

    # --- 1.1.0: uncommitted changes (manual) ---
    def test_uncommitted_review(self):
        before = git(self.repo, "status", "--porcelain")
        write(os.path.join(self.repo, "greet.py"), "def greet(name):\n    return f'Hi, {name}!'\n")
        write(os.path.join(self.repo, "notes.txt"), "new file\n")
        status = git(self.repo, "status", "--porcelain")
        out = self.code(uncommitted=True)
        self.assertTrue(out.startswith("Gemini review"), out)
        c = self.last()
        self.assertIn("Hi, {name}", c["diff"])
        self.assertIn("notes.txt", c["diff"])
        self.assertIn("Hi, {name}", c["greet"])
        self.assertIn("notes.txt", c["files"])
        self.assertEqual(git(self.repo, "status", "--porcelain"), status)
        self.assertNotEqual(before, status)

    def test_uncommitted_includes_untracked_and_binary(self):
        with open(os.path.join(self.repo, "blob.bin"), "wb") as f:
            f.write(bytes(range(256)))
        self.assertTrue(self.code(uncommitted=True).startswith("Gemini review"))
        self.assertIn("blob.bin", self.last()["files"])

    def test_uncommitted_nothing_to_review(self):
        self.assertEqual(self.code(uncommitted=True), "Gemini skipped: no changes to review.")

    # --- 1.1.0: pull requests (manual) ---
    def add_origin_with_pr(self, number=7):
        origin = os.path.join(os.path.dirname(self.repo), "origin.git")
        subprocess.run(["git", "init", "-q", "--bare", origin], check=True, capture_output=True)
        git(self.repo, "push", "-q", origin, f"{self.base}:refs/heads/main", f"{self.head}:refs/pull/{number}/head")
        git(origin, "symbolic-ref", "HEAD", "refs/heads/main")
        git(self.repo, "remote", "add", "origin", origin)
        git(self.repo, "fetch", "-q", "origin")
        git(self.repo, "remote", "set-head", "origin", "main")

    def test_pr_review(self):
        self.add_origin_with_pr(7)
        out = self.code(pr="7")
        self.assertTrue(out.startswith("Gemini review"), out)
        self.assertIn("shout", self.last()["diff"])
        self.assertEqual(self.last()["head"], self.head)

    def test_pr_missing_skips(self):
        self.assertEqual(self.code(pr="7"), "Gemini skipped: couldn't fetch that pull request.")
        self.add_origin_with_pr(7)
        self.assertEqual(self.code(pr="99"), "Gemini skipped: couldn't fetch that pull request.")

    def test_pr_rejects_non_digits(self):
        for bad in ("7; rm -rf /", "-1", "abc", ""):
            self.assertEqual(self.code(pr=bad or "x"), "Gemini skipped: couldn't fetch that pull request.", bad)

    # --- 1.1.0: focus and ask ---
    def test_focus_in_prompt(self):
        self.code(focus="security, tests,bogus")
        p = self.prompt()
        self.assertIn("Pay particular attention to: security, tests.", p)
        self.assertNotIn("bogus", p)

    def test_ask_question_text(self):
        os.environ["FAKE_AGY_MODE"] = "ok"
        q = 'Why does "greet" say Hello?\nAnd where is it used?'
        out = review("ask", self.repo, question=q, agy=FAKE)
        self.assertTrue(out.startswith("Gemini answer (gemini-4-neon-high):"), out)
        self.assertIn("question.md", self.prompt())
        self.assertIn("question.md", self.last()["pkg"])

    def test_ask_needs_question(self):
        self.assertEqual(review("ask", self.repo, agy=FAKE), "Gemini skipped: no question.")

    # --- 1.1.0: reuse an unchanged result ---
    def test_cache_hit(self):
        first = self.code()
        n = self.calls()
        second = self.code()
        self.assertEqual(self.calls(), n)
        self.assertRegex(second.splitlines()[0], r"^Gemini review \(gemini-4-neon-high\): \(cached from \d\d:\d\d\)$")
        self.assertEqual(second.splitlines()[1:], first.splitlines()[1:])

    def test_cache_key_changes(self):
        self.code()
        n = self.calls()
        self.code(focus="security")
        os.environ["GEMINI_REVIEWER_MODEL"] = "gemini-9-other-high"
        self.code()
        os.environ.pop("GEMINI_REVIEWER_MODEL")
        self.code(rng=f"{self.base}..{self.head2}")
        self.assertEqual(self.calls(), n + 3)

    def test_cache_expires(self):
        self.code()
        cache = os.path.join(os.environ["GEMINI_REVIEWER_STATE_DIR"], "cache")
        for name in os.listdir(cache):
            path = os.path.join(cache, name)
            old = time.time() - 25 * 3600
            os.utime(path, (old, old))
        n = self.calls()
        self.code()
        self.assertEqual(self.calls(), n + 1)

    def test_fresh_bypasses_cache(self):
        self.code()
        n = self.calls()
        self.code(fresh=True)
        self.assertEqual(self.calls(), n + 1)

    def test_cache_key_uses_commit_question_and_kind(self):
        os.environ["FAKE_AGY_MODE"] = "ok"
        review("ask", self.repo, question="What does greet do?", agy=FAKE)
        n = self.calls()
        review("ask", self.repo, question="What does shout do?", agy=FAKE)
        self.assertEqual(self.calls(), n + 1)
        write(os.path.join(self.repo, "extra.py"), "x = 1\n")
        git(self.repo, "add", "extra.py")
        git(self.repo, "commit", "-q", "-m", "extra")
        review("ask", self.repo, question="What does shout do?", agy=FAKE)
        self.assertEqual(self.calls(), n + 2)
        review("plan", self.repo, doc="docs/plans/p.md", agy=FAKE)
        review("design", self.repo, doc="docs/plans/p.md", agy=FAKE)
        self.assertEqual(self.calls(), n + 4)

    def test_cache_served_during_quota_pause(self):
        first = self.code()
        os.makedirs(os.environ["GEMINI_REVIEWER_STATE_DIR"], exist_ok=True)
        with open(os.path.join(os.environ["GEMINI_REVIEWER_STATE_DIR"], "quota.json"), "w") as f:
            json.dump({"until": time.time() + 3600}, f)
        self.assertIn("(cached from", self.code().splitlines()[0])
        self.assertTrue(self.code(focus="security").startswith("Gemini skipped: quota used up"))
        self.assertTrue(first.startswith("Gemini review"))

    def test_uncommitted_skips_ignored_files_and_handles_renames(self):
        write(os.path.join(self.repo, ".gitignore"), "secret.env\n")
        write(os.path.join(self.repo, "secret.env"), "TOKEN=nope\n")
        git(self.repo, "mv", "greet.py", "hello.py")
        self.assertTrue(self.code(uncommitted=True).startswith("Gemini review"))
        c = self.last()
        self.assertNotIn("TOKEN=nope", c["diff"])
        self.assertNotIn("secret.env", c["files"])
        self.assertIn("hello.py", c["files"])
        self.assertNotIn("greet.py", c["files"])

    # --- 1.1.0 final-review fixes ---
    def test_uncommitted_ignores_user_diff_settings(self):  # noprefix, forced colour, external diff tool
        for key, value in (("diff.noprefix", "true"), ("color.ui", "always"), ("diff.external", "false")):
            git(self.repo, "config", key, value)
        write(os.path.join(self.repo, "greet.py"), "def greet(name):\n    return f'Hey, {name}!'\n")
        self.assertTrue(self.code(uncommitted=True).startswith("Gemini review"))
        self.assertIn("Hey, {name}", self.last()["greet"])
        self.assertTrue(self.code(rng=f"{self.base}..{self.head2}").startswith("Gemini review"))
        self.assertNotIn("\x1b[", self.last()["diff"])

    def test_question_file_reaches_gemini_intact(self):  # via the CLI, as Claude runs it
        q = 'Why does "greet" fail?\n`foo` is $(undefined)\n/api/login returns 500\n-x flag'
        path = os.path.join(os.path.dirname(self.log), "question.txt")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(q)
        p = subprocess.run([sys.executable, SCRIPT, "--kind", "ask", "--repo", self.repo, "--question-file", path],
                           env=self.env_with_fake, capture_output=True)
        self.assertTrue(p.stdout.decode("utf-8").startswith("Gemini answer"), p.stdout)
        self.assertEqual(self.last()["question"], q)

    def test_ask_sees_uncommitted_edits(self):
        os.environ["FAKE_AGY_MODE"] = "ok"
        write(os.path.join(self.repo, "greet.py"), "def greet(name):\n    return f'Yo, {name}!'\n")
        self.assertTrue(review("ask", self.repo, question="why?", uncommitted=True, agy=FAKE).startswith("Gemini answer"))
        self.assertIn("Yo, {name}", self.last()["greet"])

    def test_pr_base_is_target_branch_and_no_refs_change(self):  # a PR into a release branch, head only on origin
        origin = os.path.join(os.path.dirname(self.repo), "origin2.git")
        subprocess.run(["git", "init", "-q", "--bare", origin], check=True, capture_output=True)
        git(self.repo, "push", "-q", origin, f"{self.head2}:refs/heads/main", f"{self.base}:refs/heads/release")
        git(origin, "symbolic-ref", "HEAD", "refs/heads/main")
        other = os.path.join(os.path.dirname(self.repo), "other")
        subprocess.run(["git", "clone", "-q", origin, other], check=True, capture_output=True)
        git(other, "checkout", "-q", "release")
        write(os.path.join(other, "release.txt"), "release only\n")
        git(other, "add", "release.txt")
        git(other, "commit", "-q", "-m", "release only")
        release_tip = git(other, "rev-parse", "HEAD").strip()
        git(other, "push", "-q", "origin", "HEAD:refs/heads/release")
        write(os.path.join(other, "pr.txt"), "pr change\n")
        git(other, "add", "pr.txt")
        git(other, "commit", "-q", "-m", "pr")
        pr_head = git(other, "rev-parse", "HEAD").strip()
        git(other, "push", "-q", "origin", "HEAD:refs/pull/5/head")
        merge = git(other, "commit-tree", f"{pr_head}^{{tree}}", "-p", release_tip, "-p", pr_head, "-m", "merge").strip()
        git(other, "push", "-q", "origin", f"{merge}:refs/pull/5/merge")
        git(self.repo, "remote", "add", "origin", origin)
        refs_before = git(self.repo, "for-each-ref")
        self.assertTrue(self.code(pr="5").startswith("Gemini review"))
        diff = self.last()["diff"]
        self.assertIn("pr.txt", diff)
        self.assertNotIn("big.txt", diff)
        self.assertNotIn("release.txt", diff)  # only the PR's own commit, measured from the branch it targets
        self.assertEqual(git(self.repo, "for-each-ref"), refs_before)

    def test_git_network_calls_cannot_hang(self):
        import gemini_review
        real = gemini_review.subprocess.run

        def slow(cmd, *a, **kw):
            if "ls-remote" in cmd:
                self.assertEqual(kw.get("env", {}).get("GIT_TERMINAL_PROMPT"), "0")
                self.assertTrue(kw.get("timeout"))
                raise subprocess.TimeoutExpired(cmd, kw["timeout"])
            return real(cmd, *a, **kw)
        self.add_origin_with_pr(7)
        with mock.patch.object(gemini_review.subprocess, "run", side_effect=slow):
            self.assertEqual(self.code(pr="7"), "Gemini skipped: couldn't fetch that pull request.")

    def test_corrupt_cache_is_a_miss(self):
        self.code()
        cache = os.path.join(os.environ["GEMINI_REVIEWER_STATE_DIR"], "cache")
        for content in (b"", b"\xff\xfe\x00bad"):
            for name in os.listdir(cache):
                with open(os.path.join(cache, name), "wb") as f:
                    f.write(content)
            n = self.calls()
            self.assertTrue(self.code().startswith("Gemini review ("), content)
            self.assertEqual(self.calls(), n + 1)

    def test_cache_folder_private_and_pruned(self):
        cache = os.path.join(os.environ["GEMINI_REVIEWER_STATE_DIR"], "cache")
        os.makedirs(cache)
        old = os.path.join(cache, "old.txt")
        with open(old, "w") as f:
            f.write("Gemini review (x):\nold\n")
        os.utime(old, (time.time() - 25 * 3600,) * 2)
        self.code()
        self.assertFalse(os.path.exists(old))
        if os.name != "nt":
            self.assertEqual(os.stat(cache).st_mode & 0o777, 0o700)

    def test_doc_change_is_a_cache_miss(self):
        os.environ["FAKE_AGY_MODE"] = "ok"
        review("plan", self.repo, doc=self.outside_doc, agy=FAKE)
        n = self.calls()
        write(self.outside_doc, "# Design v2\n")
        review("plan", self.repo, doc=self.outside_doc, agy=FAKE)
        self.assertEqual(self.calls(), n + 1)

    def test_commands_work_with_auto_off(self):
        env = dict(self.env_with_fake, GEMINI_REVIEWER_AUTO="off")
        p = subprocess.run([sys.executable, SCRIPT, "--kind", "code", "--repo", self.repo, "--range", self.rng],
                           env=env, capture_output=True)
        self.assertTrue(p.stdout.decode("utf-8").startswith("Gemini review"))

    def test_skips_not_cached(self):
        self.code(mode="empty")
        n = self.calls()
        self.assertTrue(self.code().startswith("Gemini review"))
        self.assertEqual(self.calls(), n + 1)

    def last(self):
        with open(self.log, encoding="utf-8") as f:
            return json.loads(f.read().splitlines()[-1])

    def prompt(self):
        a = self.last()["argv"]
        return a[a.index("-p") + 1]

    def test_ok_returns_findings(self):
        self.assertEqual(self.code(), "Gemini review (gemini-4-neon-high):\nCritical greet.py:5 wrong case ✓")

    def test_model_setting(self):  # GEMINI_REVIEWER_MODEL picks the model; the header names it
        os.environ["GEMINI_REVIEWER_MODEL"] = " gemini-9-test-high "
        self.assertTrue(self.code().startswith("Gemini review (gemini-9-test-high):"))
        a = self.last()["argv"]
        self.assertEqual(a[a.index("--model") + 1], "gemini-9-test-high")

    def test_default_model(self):
        os.environ["GEMINI_REVIEWER_MODEL"] = "  "
        self.code()
        a = self.last()["argv"]
        self.assertEqual(a[a.index("--model") + 1], "gemini-4-neon-high")

    def test_agy_args(self):
        self.code()
        a = self.last()["argv"]
        for x in ["--model", "gemini-4-neon-high", "--mode", "plan", "--output-format", "json"]:
            self.assertIn(x, a)
        self.assertNotIn("--print-timeout", a)

    def test_runs_in_worktree_at_head(self):  # paths compared as strings: the worktree is gone by now
        self.code()
        c = self.last()
        self.assertNotEqual(norm(c["cwd"]), norm(self.repo))
        self.assertEqual(c["head"], self.head)

    def test_writes_stay_in_worktree(self):
        self.assertTrue(self.code(mode="write").startswith("Gemini review"))
        self.assertFalse(os.path.exists(os.path.join(self.repo, "AGY_WAS_HERE.txt")))
        self.assertEqual(git(self.repo, "worktree", "list").count("\n"), 1)  # worktree removed

    def test_no_commits_repo(self):  # design doc before the first commit
        os.environ["FAKE_AGY_MODE"] = "ok"
        out = review("design", self.empty_repo, doc=self.outside_doc, agy=FAKE)
        self.assertTrue(out.startswith("Gemini review"))
        self.assertIn("doc.md", self.last()["pkg"])

    def test_big_diff_goes_to_file(self):
        self.code(rng=f"{self.base}..{self.head2}")
        self.assertIn("review.diff", self.prompt())
        self.assertGreater(self.last()["diff"].count("\n"), 5000)
        self.assertLess(len(self.prompt()), 4000)

    def test_code_package_contents(self):
        self.code(doc="docs/plans/p.md")
        self.assertEqual(sorted(self.last()["pkg"]), ["commits.txt", "doc.md", "review.diff", "wt"])

    def test_doc_kinds(self):
        os.environ["FAKE_AGY_MODE"] = "ok"
        for kind in ("design", "plan"):
            out = review(kind, self.repo, doc="docs/plans/p.md", agy=FAKE)
            self.assertTrue(out.startswith("Gemini review"))
            self.assertIn("doc.md", self.prompt())

    def test_relative_doc(self):  # resolved against repo, not the caller's cwd
        os.environ["FAKE_AGY_MODE"] = "ok"
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tempfile.gettempdir())
        self.assertTrue(review("plan", self.repo, doc="docs/plans/p.md", agy=FAKE).startswith("Gemini review"))

    def test_doc_outside_repo(self):  # copied into the package
        os.environ["FAKE_AGY_MODE"] = "ok"
        self.assertTrue(review("plan", self.repo, doc=self.outside_doc, agy=FAKE).startswith("Gemini review"))
        self.assertIn("doc.md", self.last()["pkg"])

    def test_repo_path_with_spaces(self):
        self.assertIn(" ", self.repo)
        self.assertTrue(self.code().startswith("Gemini review"))

    def test_empty_reply_skips(self):
        self.assertEqual(self.code(mode="empty"), "Gemini skipped: empty reply.")

    def test_error_status_skips(self):
        for m in ("error", "error0", "badjson"):
            self.assertEqual(self.code(mode=m), "Gemini skipped: agy failed.", m)

    def test_blocked_read_skips(self):
        self.assertEqual(self.code(mode="blocked"), "Gemini skipped: a file read was blocked.")

    def test_bad_range_forms_skip(self):  # only A..B with both ends
        for r in ("a...b", f"{self.base}..", "HEAD~1"):
            self.assertEqual(self.code(rng=r), "Gemini skipped: couldn't read the diff.", r)

    def test_default_timeout_is_30_minutes(self):
        self.assertEqual(configured_timeout_s(), 1800)

    def test_timeout_setting_in_minutes(self):
        for value, expected in (("45", 2700), ("0.5", 30), (" 10 ", 600), ("abc", 1800), ("0", 1800), ("-5", 1800), ("", 1800)):
            os.environ["GEMINI_REVIEWER_TIMEOUT"] = value
            self.assertEqual(configured_timeout_s(), expected, value)

    def test_review_uses_timeout_setting(self):  # no explicit limit: the setting decides
        os.environ["GEMINI_REVIEWER_TIMEOUT"] = "0.05"  # 3 seconds
        start = time.monotonic()
        self.assertEqual(self.code(mode="hang"), "Gemini skipped: timed out.")
        self.assertLess(time.monotonic() - start, 15)

    def test_timeout_skips(self):
        self.assertEqual(self.code(mode="hang", timeout_s=3), "Gemini skipped: timed out.")

    def test_timeout_kills_grandchildren(self):  # final review: the limit must hold when agy leaves a child
        start = time.monotonic()
        self.assertEqual(self.code(mode="hang_child", timeout_s=3), "Gemini skipped: timed out.")
        self.assertLess(time.monotonic() - start, 12)
        self.assertEqual(git(self.repo, "worktree", "list").count("\n"), 1)
        self.assertFalse(pid_alive(self.last()["child_pid"]))

    def test_three_dot_range_skips(self):  # final review: a...b must not be read as "a." and "b"
        self.assertEqual(self.code(rng=f"{self.base}...{self.head}"), "Gemini skipped: couldn't read the diff.")

    def test_option_like_range_skips(self):  # final review: a range must never become a git option
        for r in (f"--output=injected..{self.head}", f"-p..{self.head}", f"{self.base}..-p"):
            self.assertEqual(self.code(rng=r), "Gemini skipped: couldn't read the diff.", r)
        self.assertFalse(any(n.startswith("injected") for n in os.listdir(self.repo)))

    def test_dotted_refs(self):  # tags like v7.0.2.1
        git(self.repo, "tag", "v1.0", self.base)
        self.assertTrue(self.code(rng=f"v1.0..{self.head}").startswith("Gemini review"))

    def test_missing_agy_skips(self):
        self.assertEqual(review("code", self.repo, rng=self.rng, agy="C:/nope/agy.exe"), "Gemini skipped: agy not found.")

    def test_not_git_skips(self):
        self.assertEqual(review("plan", self.plain_dir, doc=self.outside_doc, agy=FAKE), "Gemini skipped: not a git repo.")

    def test_bad_range_skips(self):
        self.assertEqual(self.code(rng="zzz..yyy"), "Gemini skipped: couldn't read the diff.")

    def test_missing_args_skip(self):  # code without range, plan without doc, CLI with junk
        self.assertEqual(review("code", self.repo, agy=FAKE), "Gemini skipped: couldn't read the diff.")
        self.assertEqual(review("plan", self.repo, agy=FAKE), "Gemini skipped: agy failed.")
        for args in (["--bogus"], ["--help"], []):
            p = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, env=self.env_with_fake)
            self.assertEqual((p.returncode, p.stdout.strip(), p.stderr), (0, b"Gemini skipped: agy failed.", b""), args)

    def test_quota_skips(self):
        for mode in ("quota", "quota_json", "quota_noreset"):
            os.environ["GEMINI_REVIEWER_STATE_DIR"] = os.path.join(os.path.dirname(self.log), "state-" + mode)
            self.assertRegex(self.code(mode=mode), r"^Gemini skipped: quota used up; trying again after \d\d:\d\d\.$", mode)

    def test_quota_pause_uses_reported_reset(self):  # "Resets in 2h3m44s" -> pause exactly that long
        before = time.time()
        self.code(mode="quota")
        with open(os.path.join(os.environ["GEMINI_REVIEWER_STATE_DIR"], "quota.json")) as f:
            until = json.load(f)["until"]
        self.assertAlmostEqual(until - before, 2 * 3600 + 3 * 60 + 44, delta=15)

    def test_quota_pause_defaults_to_five_hours(self):
        before = time.time()
        self.code(mode="quota_noreset")
        with open(os.path.join(os.environ["GEMINI_REVIEWER_STATE_DIR"], "quota.json")) as f:
            until = json.load(f)["until"]
        self.assertAlmostEqual(until - before, 5 * 3600, delta=15)

    def test_quota_pauses_next_reviews(self):  # no agy call until the pause ends
        first = self.code(mode="quota")
        calls = len(open(self.log, encoding="utf-8").read().splitlines())
        self.assertEqual(self.code(mode="ok"), first)
        self.assertEqual(len(open(self.log, encoding="utf-8").read().splitlines()), calls)

    def test_quota_pause_expires(self):  # once the pause is over, reviews run again and the pause is cleared
        os.makedirs(os.environ["GEMINI_REVIEWER_STATE_DIR"], exist_ok=True)
        state = os.path.join(os.environ["GEMINI_REVIEWER_STATE_DIR"], "quota.json")
        with open(state, "w") as f:
            json.dump({"until": time.time() - 1}, f)
        self.assertTrue(self.code(mode="ok").startswith("Gemini review"))
        self.assertFalse(os.path.exists(state))

    def test_signed_out_skips(self):
        self.assertEqual(self.code(mode="signedout"), "Gemini skipped: not signed in.")

    def test_find_agy_linux_default(self):
        local = os.path.join(os.path.dirname(self.log), "agy")
        open(local, "w").close()
        with mock.patch("os.name", "posix"), mock.patch("shutil.which", return_value=None),                 mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": ""}), mock.patch("os.path.expanduser", return_value=local):
            self.assertEqual(find_agy(), local)

    def test_find_agy_never_exe_off_windows(self):
        with mock.patch("os.name", "posix"), mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": ""}),                 mock.patch("shutil.which", side_effect=lambda n: FAKE if n == "agy.exe" else None),                 mock.patch("os.path.expanduser", return_value="/nope/agy"):
            self.assertIsNone(find_agy())

    def test_agy_env_replaces_search(self):
        with mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": "/nope/agy"}):
            self.assertIsNone(find_agy())
        with mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": FAKE}):
            self.assertEqual(find_agy(), FAKE)

    def test_cli_prints_utf8(self):
        p = subprocess.run([sys.executable, SCRIPT, "--kind", "code", "--repo", self.repo, "--range", self.rng],
                           env=self.env_with_fake, capture_output=True)
        self.assertEqual(p.returncode, 0)
        self.assertIn("✓", p.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
