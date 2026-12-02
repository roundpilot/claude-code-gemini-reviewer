"""PostToolUse hook: remind Claude to run a Gemini review at design docs, plans, final reviews and review skills."""
import json
import os
import re
import sys

DOC = re.compile(r"/docs/superpowers/(specs|plans)/[^/]+\.md$", re.IGNORECASE)
SHA = r"[ \t`]*([0-9a-f]{7,40})\b"
BASE = re.compile(r"\*\*Base:\*\*" + SHA)
HEAD = re.compile(r"\*\*Head:\*\*" + SHA)


def _slash(p):
    return p.replace("\\", "/")


def _is_abs(p):
    return p.startswith("/") or re.match(r"^[A-Za-z]:/", p) is not None


def auto_on():
    return (os.environ.get("GEMINI_REVIEWER_AUTO") or "on").strip().lower() != "off"


def command(root):
    root = _slash(root).rstrip("/")
    return f'sh "{root}/bin/gemini-py" "{root}/scripts/gemini_review.py"'


def reminder(event, root=""):
    if not auto_on():
        return None
    cmd = command(root)
    tool, cwd = event.get("tool_name"), _slash(event.get("cwd") or "")
    inp = event.get("tool_input") or {}
    if tool == "Write":
        path = _slash(inp.get("file_path") or "")
        if path and not _is_abs(path):
            path = cwd.rstrip("/") + "/" + path
        m = DOC.search(path)
        if not m:
            return None
        kind = "design" if m.group(1).lower() == "specs" else "plan"
        return (f"Gemini review: unless one already ran on this version of the document, run in the background: "
                f'{cmd} --kind {kind} --repo "{path[:m.start()]}" --doc "{path}". '
                f"Run it beside any Claude review and merge the findings.")
    if tool in ("Agent", "Task"):
        prompt = inp.get("prompt") or ""
        if "Senior Code Reviewer" not in prompt or "Git Range to Review" not in prompt:
            return None
        b, h = BASE.search(prompt), HEAD.search(prompt)
        rng = f" --range {b.group(1)}..{h.group(1)}" if b and h else ""
        return (f"Gemini review: unless one already ran on this range, run in the background: "
                f'{cmd} --kind code --repo "{cwd}"{rng} [--doc "<the plan or spec this review used>"]. '
                f"Merge its findings with this review.")
    if tool == "Skill":
        name = (inp.get("skill") or "").lower()
        if "review" in name and not name.startswith("gemini-reviewer"):
            return (f"Gemini review: a review started. Unless one already ran on the same work, run in the background: "
                    f'{cmd} --kind code --repo "{cwd}" --range <base>..<head> (the range under review) '
                    f'[--doc "<the plan or spec>"]. Merge its findings with this review.')
        return None
    return None


def main():
    try:
        root = sys.argv[1] if len(sys.argv) > 1 else ""
        text = reminder(json.loads(sys.stdin.buffer.read().decode("utf-8")), root)
        if text:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))
    except Exception:
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
