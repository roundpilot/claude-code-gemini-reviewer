import json
import os
import subprocess
import sys
import unittest
from unittest import mock as _mock


def _isolate_env(test):  # never read the user's own settings or state
    env = _mock.patch.dict("os.environ")
    env.start()
    test.addCleanup(env.stop)
    import os as _os, tempfile as _tempfile
    for name in ("GEMINI_REVIEWER_MODEL", "GEMINI_REVIEWER_TIMEOUT", "GEMINI_REVIEWER_AUTO"):
        _os.environ.pop(name, None)
    _os.environ["GEMINI_REVIEWER_STATE_DIR"] = _tempfile.mkdtemp()

from gemini_reminder import reminder

HOOK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "gemini_reminder.py")
ROOT = r"C:\p"
CMD = 'sh "C:/p/bin/gemini-py" "C:/p/scripts/gemini_review.py"'
FINAL = "You are a Senior Code Reviewer ...\n## Git Range to Review\n\n**Base:** `abc1234`\n**Head:** def5678 (main)\n"


def W(p, cwd="C:/r"):
    return {"tool_name": "Write", "cwd": cwd, "tool_input": {"file_path": p}}


def A(prompt, name="Agent"):
    return {"tool_name": name, "cwd": "C:/my repo", "tool_input": {"prompt": prompt, "subagent_type": "general-purpose"}}


def run_hook(data: bytes):
    p = subprocess.run([sys.executable, HOOK, ROOT], input=data, capture_output=True)
    return p.returncode, p.stdout, p.stderr


class ReminderTests(unittest.TestCase):
    def setUp(self):
        _isolate_env(self)

    def test_design_doc_write(self):
        t = reminder(W(r"C:\My Repo\docs\superpowers\specs\2026-12-01-x-design.md"))
        for s in ("run in the background", "--kind design", '--repo "C:/My Repo"',
                  '--doc "C:/My Repo/docs/superpowers/specs/2026-12-01-x-design.md"'):
            self.assertIn(s, t)

    def test_plan_write_any_case(self):
        t = reminder(W("c:/r/Docs/Superpowers/Plans/2026-12-01-x.md"))
        self.assertIn("--kind plan", t)
        self.assertIn('--repo "c:/r"', t)

    def test_relative_write_path(self):  # resolved against the event cwd
        self.assertIn('--doc "C:/r/docs/superpowers/plans/x.md"', reminder(W("docs/superpowers/plans/x.md")))

    def test_final_review(self):
        for name in ("Agent", "Task"):
            t = reminder(A(FINAL, name))
            self.assertIn("--kind code", t)
            self.assertIn("--range abc1234..def5678", t)
            self.assertIn('--repo "C:/my repo"', t)

    def test_backslash_cwd(self):
        e = A(FINAL)
        e["cwd"] = r"C:\my repo"
        self.assertIn('--repo "C:/my repo"', reminder(e))

    def test_final_review_without_shas(self):  # unfilled template, and a later hex token must not be picked up
        for old in ("abc1234", "def5678 (main)"):
            t = reminder(A(FINAL.replace(old, "[SHA]") + "\nsee commit 0123456789abc"))
            self.assertIn("--kind code", t)
            self.assertNotIn("--range", t)

    def test_review_skill_reminds(self):  # any workflow: Claude Code's own review skills trigger it too
        for name in ("code-review", "security-review", "superpowers:requesting-code-review", "ponytail:ponytail-review", "acme:quick-review"):
            t = reminder({"tool_name": "Skill", "cwd": "C:/my repo", "tool_input": {"skill": name}}, root=ROOT)
            self.assertIn(CMD + ' --kind code --repo "C:/my repo"', t, name)

    def test_excluded_skills_are_silent(self):
        for name in ("gemini-reviewer:review", "gemini-reviewer:setup", "some-plugin:brainstorm"):
            self.assertIsNone(reminder({"tool_name": "Skill", "cwd": "C:/r", "tool_input": {"skill": name}}), name)

    def test_auto_off_silences_every_trigger(self):
        events = [W("C:/r/docs/superpowers/plans/x.md"), A(FINAL),
                  {"tool_name": "Skill", "cwd": "C:/r", "tool_input": {"skill": "code-review"}}]
        for value in ("off", "OFF", " Off "):
            os.environ["GEMINI_REVIEWER_AUTO"] = value
            for e in events:
                self.assertIsNone(reminder(e, root=ROOT), (value, e))
        os.environ["GEMINI_REVIEWER_AUTO"] = "on"
        self.assertIsNotNone(reminder(events[0], root=ROOT))

    def test_task_reviewer_is_silent(self):
        self.assertIsNone(reminder(A("You are reviewing one task's implementation: first whether it matches")))

    def test_other_write_is_silent(self):
        self.assertIsNone(reminder(W("C:/r/docs/notes.md")))

    def test_bad_stdin_is_silent(self):
        self.assertEqual(run_hook(b"not json"), (0, b"", b""))

    def test_empty_stdin_is_silent(self):
        self.assertEqual(run_hook(b""), (0, b"", b""))

    def test_silent_event_prints_nothing(self):
        self.assertEqual(run_hook(json.dumps(W("C:/r/a.md")).encode()), (0, b"", b""))

    def test_reminder_gives_command(self):
        t = reminder(W("C:/r/docs/superpowers/plans/x.md"), root=ROOT)
        self.assertIn(CMD + " --kind plan", t)
        self.assertIn(CMD + " --kind code", reminder(A(FINAL), root=ROOT))

    def test_script_output_shape(self):
        rc, out, err = run_hook(json.dumps(W("C:/r/docs/superpowers/plans/x.md")).encode("utf-8"))
        h = json.loads(out)["hookSpecificOutput"]
        self.assertEqual((rc, err, h["hookEventName"]), (0, b"", "PostToolUse"))
        self.assertIn(CMD + " --kind plan", h["additionalContext"])


if __name__ == "__main__":
    unittest.main()
