# Changelog

## 1.0.0 (2026-12-01)

- Gemini reviews designs, plans and code beside Claude, in any workflow.
- Review skills like `/code-review` trigger it; superpowers stages do automatically.
- Reviews run in a throwaway worktree, so your checkout is never touched.
- Claude runs each review in the background and merges both findings lists.
- The reviewer model is a setting: `GEMINI_REVIEWER_MODEL`, default `gemini-4-neon-high`.
- `/gemini-reviewer:setup` installs agy, signs you in, checks the model, runs a test.
- `/gemini-reviewer:review` runs a Gemini review of anything on request.
- Every failure is one "Gemini skipped" line; Claude carries on alone.
- Works on Windows, macOS and Linux (including WSL), with Python 3.10 or newer.
