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

HOOK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "gemini_context.py")


class ContextTests(unittest.TestCase):
    def setUp(self):
        _isolate_env(self)

    def context(self, auto=None):
        env = dict(os.environ)
        if auto is not None:
            env["GEMINI_REVIEWER_AUTO"] = auto
        p = subprocess.run([sys.executable, HOOK, r"C:\p"], capture_output=True, env=env)
        return json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_context_on_mentions_ask_and_fresh_not_prs(self):
        c = self.context()
        for s in ("--kind ask --question", "two fix attempts", "--fresh"):
            self.assertIn(s, c)
        self.assertNotIn("pull-request", c)

    def test_context_auto_off(self):
        c = self.context("off")
        self.assertNotIn("Keep starting Gemini reviews", c)
        self.assertIn("--question-file", c)
        self.assertIn("only when the user asks", c)
        self.assertNotIn("In any workflow", c)
        self.assertNotIn("two fix attempts", c)
        self.assertIn('sh "C:/p/bin/gemini-py"', c)

    def test_context_shape(self):
        p = subprocess.run([sys.executable, HOOK, r"C:\p"], capture_output=True)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        h = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(h["hookEventName"], "SessionStart")
        for s in ("run_in_background", 'sh "C:/p/bin/gemini-py" "C:/p/scripts/gemini_review.py"',
                  "[Claude], [Gemini] or [both]", "any workflow", "/gemini-reviewer:setup", "GEMINI_REVIEWER_TIMEOUT", "quota used up", "/usage"):
            self.assertIn(s, h["additionalContext"])
        self.assertNotIn("ponytail", h["additionalContext"].lower())


if __name__ == "__main__":
    unittest.main()
