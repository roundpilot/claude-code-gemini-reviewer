"""SessionStart hook: give Claude the Gemini review rules and the exact command for this install."""
import json
import sys

from gemini_reminder import command

RULES = """Gemini second reviewer (gemini-reviewer plugin):
- In any workflow, design docs, plans, whole-branch or pull-request code reviews, and reviews the user asks for also get a Gemini review through Google Antigravity. Skip small per-task reviews inside a longer plan.
- Run it yourself as a background Bash task (run_in_background: true), in the same message as any Claude reviewer, and read the result when notified:
  {cmd} --kind design|plan|code --repo "<repo>" [--doc "<path>"] [--range <base>..<head>]
  Design and plan need --doc. Code needs --range and takes the plan or spec as an optional --doc.
- Merge both reviews into one list; tag each finding [Claude], [Gemini] or [both]. Check every Gemini finding against the code before acting on it.
- If it prints "Gemini skipped: ...", show that line. If the reason is agy not found, not signed in or agy failed, suggest /gemini-reviewer:setup.
- "quota used up; trying again after HH:MM" means the user's Gemini quota (shared by all Gemini models, refreshed every 5 hours, with a weekly cap) has run out: don't retry and don't suggest setup. The first time, tell the user that Gemini reviews pause until that time and then resume by themselves, that `/usage` inside agy shows what's left, and that paid Google AI plans can enable AI credits in Google's settings. Keep starting Gemini reviews at the usual points: until then they skip instantly without calling Google.
- "timed out" means try again, not skip: rerun once with less to read (a smaller range or one document), and tell the user they can raise the limit (default 30 minutes) with GEMINI_REVIEWER_TIMEOUT in minutes, in the env section of ~/.claude/settings.json. Only then carry on without Gemini."""


def main():
    try:
        root = sys.argv[1] if len(sys.argv) > 1 else ""
        text = RULES.format(cmd=command(root))
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
    except Exception:
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
