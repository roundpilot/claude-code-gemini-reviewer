---
name: ask
description: Ask Gemini a question about this codebase for a second opinion, such as why something fails or how a part works. Use for /gemini-reviewer:ask.
---

# Ask Gemini

1. Take the question from the user's words. Put in what Gemini needs to know that isn't in the code: the symptom, the error text, what was already tried. Write it to a new temporary file with your file-writing tool (never inline in the command: the shell would run backticks or `$(...)` in it).
2. Run it with the Bash tool and `run_in_background: true`, where `<repo>` is `git rev-parse --show-toplevel`:

   ```
   sh "${CLAUDE_PLUGIN_ROOT}/bin/gemini-py" "${CLAUDE_PLUGIN_ROOT}/scripts/gemini_review.py" --kind ask --repo "<repo>" --question-file "<that file>" [--uncommitted] [--doc "<a related doc>"]
   ```

   Gemini reads the repository at the current commit, read-only. Add `--uncommitted` when the question is about edits not committed yet, so Gemini sees them too.
3. When notified, show the answer and say it is Gemini's view. Check its claims against the code before acting on them.
4. If it prints `Gemini skipped: …`, show that line. For "agy not found", "not signed in" or "agy failed", suggest `/gemini-reviewer:setup`.
