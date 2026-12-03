---
name: review
description: Run a Gemini review of a design doc, a plan, a commit range or branch, uncommitted changes, or a GitHub pull request when the user asks for one, optionally focused on security, performance, tests, simplicity, correctness or accessibility.
---

# Gemini review on request

1. If the user typed nothing after the command, ask with one multiple-choice question (your AskUserQuestion tool), then continue with their answers:
   - **What to review:** The current branch (Recommended), My uncommitted changes, A pull request, A design doc or plan. For a pull request, then ask its number; for a doc, ask which file.
   - **Focus** (multiple choice, optional): Security, Performance, Tests, Simplicity, Correctness, Accessibility.

   Otherwise, work out what to review from the user's words. If you can't tell (for example a name that matches no file, branch or commit), say what you looked for and ask for a design doc, a plan, a branch, a commit range, "uncommitted changes" or a pull request number; don't guess.
   - a design doc → `--kind design --doc "<path>"`
   - a plan → `--kind plan --doc "<path>"`
   - code on a branch or range → `--kind code --range <base>..<head>`, plus the plan or spec as `--doc` when there is one. With no range given, review the current branch: `<base>` is `git merge-base <default branch> HEAD`, `<head>` is `HEAD`, both as full commit IDs.
   - uncommitted changes ("what I've changed", "before I commit") → `--kind code --uncommitted`. Staged, unstaged and new untracked files are included; ignored files are not.
   - a pull request ("PR 42", "#42") → `--kind code --pr 42`. It needs a GitHub `origin` remote.
   - a focus ("check it for security", "look at the tests") → add `--focus` with any of `security,performance,tests,simplicity,correctness,accessibility`.
   - "a fresh review" or "review it again" → add `--fresh`; otherwise an unchanged result from the last 24 hours is reused.
   - `--repo` is the repository's top folder (`git rev-parse --show-toplevel`).
2. Run it with the Bash tool and `run_in_background: true`:

   ```
   sh "${CLAUDE_PLUGIN_ROOT}/bin/gemini-py" "${CLAUDE_PLUGIN_ROOT}/scripts/gemini_review.py" --kind <kind> --repo "<repo>" [--doc "<path>"] [--range <base>..<head> | --uncommitted | --pr <number>] [--focus <words>] [--fresh]
   ```

3. When notified, show the result. If a Claude review of the same thing ran too, merge both into one list and tag each finding [Claude], [Gemini] or [both]. Check every Gemini finding against the code before acting on it.
4. If it prints `Gemini skipped: …`, show that line. For "agy not found", "not signed in" or "agy failed", suggest `/gemini-reviewer:setup`.
