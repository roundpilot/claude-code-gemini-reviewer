import json
import os
import subprocess
import sys
import tempfile
import time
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
from unittest import mock

from gemini_setup import _models, check, sample

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "fake_agy.py")


class SetupTests(unittest.TestCase):
    def setUp(self):
        _isolate_env(self)
        env = mock.patch.dict(os.environ)  # isolate from the user's own GEMINI_REVIEWER_MODEL
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GEMINI_REVIEWER_MODEL", None)
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.local_agy = os.path.join(self.tmp, "agy")
        open(self.local_agy, "w").close()

    def check(self, models="ready", agy=FAKE):
        with mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": agy, "FAKE_AGY_MODELS": models}):
            return check()

    def test_check_ready(self):
        c = self.check()
        self.assertEqual((c["git"], c["agy"], c["signed_in"], c["model_ok"]), (True, FAKE, True, True))

    def test_check_signed_out(self):
        c = self.check(models="signedout")
        self.assertEqual((c["signed_in"], c["model_ok"]), (False, False))

    def test_check_model_missing(self):
        c = self.check(models="nomodel")
        self.assertEqual((c["signed_in"], c["model_ok"]), (True, False))

    def test_check_reports_missing_agy(self):
        c = self.check(agy="/nope/agy")
        self.assertEqual((c["agy"], c["signed_in"], c["model_ok"]), (None, False, False))

    def test_check_uses_local_bin(self):  # Linux default path when agy isn't on PATH
        with mock.patch("os.name", "posix"), mock.patch("shutil.which", return_value=None), \
                mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": ""}), mock.patch("os.path.expanduser", return_value=self.local_agy), \
                mock.patch("gemini_setup._models", return_value=(False, "")):
            self.assertEqual(check()["agy"], self.local_agy)

    def test_models_timeout_with_lingering_child(self):  # final review: must not hang past its limit
        with mock.patch.dict(os.environ, {"FAKE_AGY_MODELS": "hang_child"}):
            start = time.monotonic()
            self.assertEqual(_models(FAKE, timeout_s=3), (False, ""))
            self.assertLess(time.monotonic() - start, 12)

    def test_check_reports_model_and_list(self):  # a configured model the account doesn't have
        with mock.patch.dict(os.environ, {"GEMINI_REVIEWER_MODEL": "gemini-9-gone-high"}):
            c = self.check()
        self.assertEqual((c["model"], c["model_ok"]), ("gemini-9-gone-high", False))
        self.assertIn("gemini-4-neon-high", c["models"])
        self.assertTrue(all(m.startswith("gemini-") for m in c["models"]))

    def test_check_other_available_model(self):
        with mock.patch.dict(os.environ, {"GEMINI_REVIEWER_MODEL": "gemini-4-hydrogen-high"}):
            self.assertTrue(self.check()["model_ok"])

    def test_status_fields(self):
        from gemini_setup import status
        state = os.environ["GEMINI_REVIEWER_STATE_DIR"]
        with mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": FAKE, "FAKE_AGY_MODELS": "ready"}):
            s = status()
        for k in ("model", "model_ok", "signed_in", "timeout_minutes", "auto", "quota_paused_until", "cached_results"):
            self.assertIn(k, s)
        self.assertEqual((s["timeout_minutes"], s["auto"], s["quota_paused_until"], s["cached_results"]), (30, "on", None, 0))
        with open(os.path.join(state, "quota.json"), "w") as f:
            json.dump({"until": time.time() + 3600}, f)
        os.makedirs(os.path.join(state, "cache"))
        for name, age in (("fresh.txt", 60), ("old.txt", 25 * 3600)):
            path = os.path.join(state, "cache", name)
            open(path, "w").close()
            os.utime(path, (time.time() - age, time.time() - age))
        with mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": FAKE, "FAKE_AGY_MODELS": "ready",
                                          "GEMINI_REVIEWER_TIMEOUT": "45", "GEMINI_REVIEWER_AUTO": "off"}):
            s = status()
        self.assertEqual((s["timeout_minutes"], s["auto"], s["cached_results"]), (45, "off", 1))
        self.assertRegex(s["quota_paused_until"], r"^\d\d:\d\d$")
        with open(os.path.join(state, "quota.json"), "w") as f:
            json.dump({"until": time.time() - 60}, f)
        with mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": FAKE, "FAKE_AGY_MODELS": "ready"}):
            self.assertIsNone(status()["quota_paused_until"])

    def test_status_quota_percent_and_reset(self):
        from gemini_setup import status
        with mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": FAKE, "FAKE_AGY_MODELS": "ready"}):
            s = status()
        self.assertEqual(s["quota_5h"]["remaining_percent"], 98)
        self.assertEqual(s["quota_5h"]["resets_in"], "4h 47m")
        self.assertRegex(s["quota_5h"]["resets_at"], r"^\d\d:\d\d$")
        self.assertEqual(s["quota_weekly"]["remaining_percent"], 36)
        self.assertEqual(s["quota_weekly"]["resets_in"], "5d 0h")
        self.assertRegex(s["quota_weekly"]["resets_at"], r"^[A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2} \d\d:\d\d$")

    def test_status_quota_unavailable(self):  # an older agy without `usage`, or signed out
        from gemini_setup import status
        with mock.patch.dict(os.environ, {"GEMINI_REVIEWER_AGY": FAKE, "FAKE_AGY_MODELS": "ready", "FAKE_AGY_USAGE": "missing"}):
            s = status()
        self.assertEqual((s["quota_5h"], s["quota_weekly"]), (None, None))

    def test_resets_in_format(self):
        from gemini_setup import _resets_in
        for seconds, text in ((45, "1m"), (59 * 60, "59m"), (3 * 3600 + 5 * 60, "3h 5m"), (26 * 3600, "1d 2h"), (-10, "now")):
            self.assertEqual(_resets_in(seconds), text, seconds)

    def test_cli_status_prints_json(self):
        env = {**os.environ, "GEMINI_REVIEWER_AGY": FAKE, "FAKE_AGY_MODELS": "ready"}
        p = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "scripts", "gemini_setup.py"), "status"],
                           capture_output=True, env=env)
        self.assertEqual(p.returncode, 0)
        self.assertIn(b'"timeout_minutes": 30', p.stdout)

    def test_check_platform(self):
        self.assertIn(self.check()["platform"], ("windows", "linux", "macos"))

    def test_check_platform_macos(self):
        with mock.patch("os.name", "posix"), mock.patch("sys.platform", "darwin"):
            self.assertEqual(check()["platform"], "macos")

    def test_sample_repo(self):
        d = os.path.join(self.tmp, "sample")
        rng = sample(d)
        self.assertRegex(rng, r"^[0-9a-f]{40}\.\.[0-9a-f]{40}$")
        with open(os.path.join(d, "greet.py"), encoding="utf-8") as f:
            self.assertIn(".lower()", f.read())

    def test_sample_without_git_identity(self):  # no user.name/email, signing on: must still commit
        cfg = os.path.join(self.tmp, "gitconfig")
        with open(cfg, "w") as f:
            f.write("[commit]\n\tgpgsign = true\n")
        env = {"GIT_CONFIG_GLOBAL": cfg, "GIT_CONFIG_NOSYSTEM": "1", "HOME": self.tmp, "USERPROFILE": self.tmp}
        with mock.patch.dict(os.environ, env):
            self.assertIn("..", sample(os.path.join(self.tmp, "s2")))

    def test_cli_check_prints_json(self):
        env = {**os.environ, "GEMINI_REVIEWER_AGY": FAKE, "FAKE_AGY_MODELS": "ready"}
        p = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "scripts", "gemini_setup.py"), "check"],
                           capture_output=True, env=env)
        self.assertEqual(p.returncode, 0)
        self.assertIn(b'"model_ok": true', p.stdout)


if __name__ == "__main__":
    unittest.main()
