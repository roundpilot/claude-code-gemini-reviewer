"""SessionStart hook: give Claude the Gemini review rules and the exact command for this install."""
import json
import sys

from gemini_reminder import auto_on, command

AUTO_ON = """- In any workflow, design docs, plans, whole-branch code reviews, and reviews the user asks for also get a Gemini review through Google Antigravity. Skip small per-task reviews inside a longer plan. Uncommitted changes and pull requests are reviewed only when the user asks.
- If two fix attempts for the same problem have failed, you may ask Gemini for a second opinion: write the problem and what you tried to a temporary file with your file-writing tool, then run {cmd} --kind ask --question-file "<that file>" --uncommitted --repo "<repo>".
- If a review says "quota used up", keep starting Gemini reviews at the usual points: until the time shown they skip instantly without calling Google, then resume by themselves."""

AUTO_OFF = """- Automatic Gemini reviews are off (GEMINI_REVIEWER_AUTO=off): run Gemini only when the user asks, with /gemini-reviewer:review or /gemini-reviewer:ask."""

COMMON = """- Run each review yourself as a background Bash task (run_in_background: true), in the same message as any Claude reviewer, and read the result when notified:
  {cmd} --kind design|plan|code|ask --repo "<repo>" [--doc "<path>"] [--range <base>..<head> | --uncommitted | --pr <number>] [--focus security,performance,tests,simplicity,correctness,accessibility] [--question-file "<file>"] [--fresh]
  Design and plan need --doc. Code needs --range, --uncommitted or --pr, and takes the plan or spec as an optional --doc. Ask needs --question-file: write the question to a temporary file with your file-writing tool, never inline in the command (the shell would run backticks or $(...) inside it). Ask also takes --uncommitted to see edits not yet committed. An unchanged earlier result is reused for 24 hours; add --fresh only when the user asks for a new review.
- Merge both reviews into one list; tag each finding [Claude], [Gemini] or [both]. Check every Gemini finding against the code before acting on it.
- If it prints "Gemini skipped: ...", show that line. If the reason is agy not found, not signed in or agy failed, suggest /gemini-reviewer:setup.
- "quota used up; trying again after HH:MM" means the user's Gemini quota (shared by all Gemini models, refreshed every 5 hours, with a weekly cap) has run out: don't retry and don't suggest setup. The first time, tell the user that Gemini reviews pause until that time and then resume by themselves, that `/usage` inside agy shows what's left, and that paid Google AI plans can enable AI credits in Google's settings.
- "timed out" means try again, not skip: rerun once with less to read (a smaller range or one document), and tell the user they can raise the limit (default 30 minutes) with GEMINI_REVIEWER_TIMEOUT in minutes, in the env section of ~/.claude/settings.json. Only then carry on without Gemini."""


def rules(root):
    cmd = command(root)
    head = "Gemini second reviewer (gemini-reviewer plugin):\n"
    return head + (AUTO_ON if auto_on() else AUTO_OFF).format(cmd=cmd) + "\n" + COMMON.format(cmd=cmd)


def main():
    try:
        root = sys.argv[1] if len(sys.argv) > 1 else ""
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": rules(root)}}))
    except Exception:
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
