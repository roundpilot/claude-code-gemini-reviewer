import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAUNCHER = os.path.join(ROOT, "bin", "gemini-py")
TARGET = "target.py"


def git_sh():  # Git for Windows' sh.exe: walk up from the exec path (<root>/mingw64/libexec/git-core)
    if os.name != "nt":
        return shutil.which("sh")
    d = subprocess.run(["git", "--exec-path"], capture_output=True, text=True).stdout.strip()
    while d and os.path.dirname(d) != d:
        for rel in ("bin/sh.exe", "usr/bin/sh.exe"):
            if os.path.isfile(os.path.join(d, rel)):
                return os.path.join(d, rel)
        d = os.path.dirname(d)
    return None


SH = git_sh()
REAL = '#!/bin/sh\ncase "$1" in -c) exit 0;; esac\nout=ok; for a in "$@"; do [ "$a" = "-3" ] && out="ok -3"; done\necho "$out"\n'
OLD = '#!/bin/sh\ncase "$1" in -c) exit 1;; esac\necho old\n'
STUB = '#!/bin/sh\nexit 9009\n'


class LauncherTests(unittest.TestCase):
    def run_launcher(self, real=None, stub=None, old=None, env=None):
        with tempfile.TemporaryDirectory() as d:
            for name, body in ((real, REAL), (stub, STUB), (old, OLD)):
                if name:
                    path = os.path.join(d, name)
                    with open(path, "w", newline="\n") as f:
                        f.write(body)
                    os.chmod(path, 0o755)
            path_var = d + os.pathsep + os.path.dirname(SH) if os.name == "nt" else d  # Git's sh needs its own folder; Linux sh needs nothing
            e = {"PATH": path_var, "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), **(env or {})}
            p = subprocess.run([SH, LAUNCHER, TARGET], capture_output=True, env=e)
            return p.stdout.strip()

    @classmethod
    def setUpClass(cls):
        if not SH:
            raise unittest.SkipTest("no POSIX sh")
        if os.name == "nt" and any(os.path.isfile(os.path.join(os.path.dirname(SH), n)) for n in ("python3", "python", "py")):
            raise unittest.SkipTest("a real python sits next to Git's sh")

    def test_launcher_skips_stub_python3(self):
        self.assertEqual(self.run_launcher(stub="python3", real="python"), b"ok")

    def test_launcher_uses_py_with_3(self):
        self.assertEqual(self.run_launcher(stub="python3", real="py"), b"ok -3")

    def test_launcher_rejects_old_python(self):
        self.assertEqual(self.run_launcher(old="python3", real="python"), b"ok")

    def test_launcher_without_python(self):
        self.assertEqual(self.run_launcher(), b"Gemini skipped: Python 3.10 not found.")

    def test_launcher_quiet_for_hooks(self):
        self.assertEqual(self.run_launcher(env={"GEMINI_REVIEWER_HOOK": "1"}), b"")


if __name__ == "__main__":
    unittest.main()
