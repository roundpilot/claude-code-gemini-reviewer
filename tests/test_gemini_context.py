import json
import os
import subprocess
import sys
import unittest

HOOK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "gemini_context.py")


class ContextTests(unittest.TestCase):
    def test_context_shape(self):
        p = subprocess.run([sys.executable, HOOK, r"C:\p"], capture_output=True)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        h = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(h["hookEventName"], "SessionStart")
        for s in ("run_in_background", 'sh "C:/p/bin/gemini-py" "C:/p/scripts/gemini_review.py"',
                  "[Claude], [Gemini] or [both]", "any workflow", "not ponytail", "/gemini-reviewer:setup"):
            self.assertIn(s, h["additionalContext"])


if __name__ == "__main__":
    unittest.main()
