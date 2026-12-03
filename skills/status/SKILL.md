---
name: status
description: Show whether Gemini reviews are ready and how they're set up. Use for /gemini-reviewer:status.
---

# Gemini Reviewer status

Run:

```
sh "${CLAUDE_PLUGIN_ROOT}/bin/gemini-py" "${CLAUDE_PLUGIN_ROOT}/scripts/gemini_setup.py" status
```

It prints one JSON object. If the output is not JSON, say "Python 3.10 isn't installed." and stop.

Show a short table, values only:

| | |
|---|---|
| agy | the path, or "not installed" |
| Signed in | yes / no |
| Model | `model`, and "not available" if `model_ok` is false |
| Time limit | `timeout_minutes` minutes |
| Automatic reviews | `auto` |
| Gemini quota, 5 hours | from `quota_5h`: "98% left, resets in 4h 46m (13:11)", or "unknown" if null |
| Gemini quota, weekly | from `quota_weekly`: "36% left, resets in 5d 0h (Tue 08 Dec 08:58)", or "unknown" if null |
| Reviews | "paused until `quota_paused_until`" if set, otherwise "running" |
| Reused results | `cached_results` from the last 24 hours |

If agy is missing, signed out or the model isn't available, end with: "Run /gemini-reviewer:setup." If a quota is at 10% or less, add one line saying reviews may pause when it runs out.
