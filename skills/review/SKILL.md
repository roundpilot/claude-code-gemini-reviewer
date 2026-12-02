---
name: review
description: Run a Gemini review of a design doc, a plan or a commit range when the user asks for one.
---

# Gemini review on request

1. Work out what to review from the user's words. If you can't tell (for example a name that matches no file, branch or commit), say what you looked for and ask for a design doc, a plan, a branch or a commit range; don't guess.
   - a design doc → `--kind design --doc "<path>"`
   - a plan → `--kind plan --doc "<path>"`
   - code → `--kind code --range <base>..<head>`, plus the plan or spec as `--doc` when there is one. With no range given, review the current branch: `<base>` is `git merge-base <default branch> HEAD`, `<head>` is `HEAD`, both as full commit IDs.
   - `--repo` is the repository's top folder (`git rev-parse --show-toplevel`).
2. Run it with the Bash tool and `run_in_background: true`:

   ```
   sh "${CLAUDE_PLUGIN_ROOT}/bin/gemini-py" "${CLAUDE_PLUGIN_ROOT}/scripts/gemini_review.py" --kind <kind> --repo "<repo>" [--doc "<path>"] [--range <base>..<head>]
   ```

3. When notified, show the result. If a Claude review of the same thing ran too, merge both into one list and tag each finding [Claude], [Gemini] or [both]. Check every Gemini finding against the code before acting on it.
4. If it prints `Gemini skipped: …`, show that line. For "agy not found", "not signed in" or "agy failed", suggest `/gemini-reviewer:setup`.
