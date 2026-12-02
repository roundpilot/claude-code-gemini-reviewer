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
| Quota | "paused until `quota_paused_until`" or "available" |
| Reused results | `cached_results` from the last 24 hours |

If agy is missing, signed out or the model isn't available, end with: "Run /gemini-reviewer:setup."
