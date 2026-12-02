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
