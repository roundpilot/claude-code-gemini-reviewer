# Changelog

## 1.0.4 (2026-12-02)

- The quota pause ends at the reset time Google reports, not a 5-hour guess.

## 1.0.3 (2026-12-02)

- A used-up Gemini quota shows "quota used up" instead of "agy failed".
- Reviews then pause for 5 hours, skipping instantly, and resume by themselves.
- Claude tells you once and keeps reviewing with Claude meanwhile.

## 1.0.2 (2026-12-02)

- Reviews may run 30 minutes instead of 9; big design reviews need it.
- Set your own limit in minutes with `GEMINI_REVIEWER_TIMEOUT`.
- On a time-out, Claude retries once with less to read before skipping.

## 1.0.1 (2026-12-02)

- Setup runs Google's agy installer after you approve; a `!` line only if blocked.
- README: installing from the Claude desktop app's plugin page, with user scope.
- README: local sessions only; cloud sessions can't reach your agy sign-in.
- `/gemini-reviewer:review` asks what to review when the request is unclear.
- README and rules no longer assume any particular workflow plugin.

## 1.0.0 (2026-12-01)

- Gemini reviews designs, plans and code beside Claude, in any workflow.
- Any review skill, such as `/code-review`, triggers it too.
- Reviews run in a throwaway worktree, so your checkout is never touched.
- Claude runs each review in the background and merges both findings lists.
- The reviewer model is a setting: `GEMINI_REVIEWER_MODEL`, default `gemini-4-neon-high`.
- `/gemini-reviewer:setup` installs agy, signs you in, checks the model, runs a test.
- `/gemini-reviewer:review` runs a Gemini review of anything on request.
- Every failure is one "Gemini skipped" line; Claude carries on alone.
- Works on Windows, macOS and Linux (including WSL), with Python 3.10 or newer.
