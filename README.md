<div align="center">

# Gemini Reviewer for Claude Code

**A Claude Code plugin that adds Google's Gemini as a second reviewer, beside Claude.**

![version](https://img.shields.io/badge/version-1.2.0-6f42c1)
![platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-2ea44f)
![for](https://img.shields.io/badge/for-Claude%20Code-d97757)
![reviewer](https://img.shields.io/badge/reviewer-Gemini%20via%20Antigravity-1a73e8)
![works with](https://img.shields.io/badge/works%20with-any%20workflow-orange)

</div>

Claude reviews your work. Gemini reviews it too, at the same time, through your own Google account. You get one merged list, each finding tagged with who caught it.

Two different model families miss different things. In testing, each caught real bugs the other missed.

> **Allowed by Google since 1 December 2026.** Google's Antigravity terms now permit calling its `agy` CLI "as a tool or subagent from another harness", which is how this plugin works. Before that date it wasn't allowed on consumer plans. See [Terms](#terms).

---

## What you get

When a review runs, you see something like this:

```text
Final review: Claude + Gemini

[both]   Important  gemini_review.py:73    A range like "--output=x..HEAD" is passed to git as an option.
[Claude] Important  gemini_review.py:105   A hung agy child keeps the timeout from firing on Windows.
[Gemini] Minor      gemini_reminder.py:26  A relative path with no cwd builds a bogus absolute path.
```

- **Works in any workflow.** Claude adds a Gemini review whenever it reviews a design, a plan or code, including when a review skill such as Claude Code's own `/code-review` or `/security-review` starts.
- **Parallel.** Gemini runs in the background beside Claude's reviewer, so it adds almost no waiting.
- **Read-only.** Gemini works in a throwaway copy of your repo that is deleted afterwards. Your checkout is never touched.
- **Never in the way.** If Gemini can't run, you get one line saying why, and Claude carries on alone.

## Where Gemini joins in

**In any Claude Code workflow:**

| When | What happens |
|---|---|
| Claude reviews a design, plan or code for you | Claude runs Gemini alongside and merges both lists |
| A review skill starts (`/code-review`, `/security-review`, …) | A reminder makes sure Gemini runs on the same work |
| You ask: `/gemini-reviewer:review` | Gemini reviews what you name |

**Optional: if you use the [superpowers](https://github.com/obra/superpowers) plugin,** Gemini also joins each of its stages automatically:

```mermaid
flowchart LR
    D[Design doc] -->|Gemini| P[Plan]
    P -->|Gemini| T[Tasks]
    T -->|Claude only| T
    T --> F{Final review}
    F --> C[Claude reviewer]
    F --> N[Gemini]
    C --> M[One merged list]
    N --> M
```

| Review | Claude | Gemini |
|---|:---:|:---:|
| Design doc | ✓ | ✓ |
| Plan | ✓ | ✓ |
| Each task's review | ✓ | |
| Final whole-branch review | ✓ | ✓ |
| A review you ask for | ✓ | ✓ |

Per-task reviews stay Claude-only: a plan can have twenty tasks, and Gemini on each would add up.

---

## Install in two minutes

### You need

- **Claude Code** on Windows, macOS or Linux (including WSL)
- **Python 3.10+** and **git**. On macOS, the Python Apple ships is 3.9: install a newer one with `brew install python` or from python.org.
- **A Google account whose plan includes a strong Gemini model** (setup checks this for you)
- **A local session.** Gemini runs through `agy` on your own computer, so the plugin works in terminal, IDE and desktop-app sessions on your machine (or over SSH), not in cloud sessions.

### 1. Install the plugin

**Claude desktop app:** type `/plugin` (or use **+ → Plugins** next to the message box). On the plugins page, add a marketplace from GitHub with this URL, then install **gemini-reviewer** from it. When asked for a scope, choose **user**, so it works in every project:

```text
https://github.com/roundpilot/claude-code-gemini-reviewer
```

**Claude Code in a terminal or an IDE:**

```text
/plugin marketplace add roundpilot/claude-code-gemini-reviewer
/plugin install gemini-reviewer@roundpilot
```

Or from a shell:

```bash
claude plugin marketplace add roundpilot/claude-code-gemini-reviewer
claude plugin install gemini-reviewer@roundpilot
```

### 2. Run setup

Start a new Claude Code session, then:

```text
/gemini-reviewer:setup
```

Setup walks through the rest and stops at the first thing that needs you:

1. Checks Python and git.
2. If Google's `agy` command-line tool is missing, installs it with Google's official installer once you approve. In auto mode, which blocks that, it gives you the installer as one `!` line to run instead.
3. If you're not signed in, tells you the one command to run in a terminal. Sign in with your Google account, then type `/exit`.
4. Checks the reviewer model is available on your account, and lists the ones that are if it isn't.
5. Runs a 30-second test review on a tiny sample repo with a planted bug, and shows you Gemini catching it.

When you see **Gemini is ready.**, you're done.

### 3. Allow the review command once

The first Gemini review in a project asks permission to run its command. Choose **always allow**. Updating the plugin asks once more, because the plugin's folder changes with each version.

> **Auto mode:** Claude Code's safety check may stop a review and ask first, because it sends your code to Google. That's deliberate: approve it for projects whose code you're allowed to share, and decline for the rest.

---

## Using it

### Automatically

Nothing to do. When Claude reviews a design, a plan or code, or a review skill like `/code-review` starts, it runs Gemini alongside.

### By hand

```text
/gemini-reviewer:review the current branch
/gemini-reviewer:review my uncommitted changes
/gemini-reviewer:review PR 42
/gemini-reviewer:review docs/plans/new-billing.md, focus on security
/gemini-reviewer:ask why does login time out after a password reset?
/gemini-reviewer:status
```

| Command | What it does |
|---|---|
| `/gemini-reviewer:review` | Reviews a design doc, a plan, a branch or commit range, your **uncommitted changes**, or a GitHub **pull request**. Add a focus: security, performance, tests, simplicity, correctness or accessibility. |
| `/gemini-reviewer:ask` | Asks Gemini a question about the codebase, for a second opinion on a bug or a design. Read-only, like reviews. |
| `/gemini-reviewer:status` | Shows the model, sign-in, time limit, automatic reviews on or off, your Gemini quota (% left of the 5-hour and weekly limits, and when each resets), any quota pause, and reused results. |
| `/gemini-reviewer:setup` | Installs and signs in `agy`, checks the model, runs a test review. |

Uncommitted changes and pull requests are reviewed only when you ask. Claude never starts them by itself. A pull request is compared with the branch it targets; its commits are downloaded into git's storage, but no branch or ref in your repo changes.

With automatic reviews on, Claude may also ask Gemini for a second opinion by itself after two failed attempts to fix the same problem.

**Unchanged work isn't reviewed twice.** If Gemini already reviewed exactly the same thing (same content, model and focus) in the last 24 hours, you get that result straight away, marked `(cached from 14:02)`. Ask for "a fresh review" to run it again.

### Use cases

| You want to… | Type |
|---|---|
| Check your work before committing | `/gemini-reviewer:review my uncommitted changes` |
| Get a second opinion on a branch before merging | `/gemini-reviewer:review the current branch` |
| Review someone's pull request | `/gemini-reviewer:review PR 42` |
| Look for security holes in a change | `/gemini-reviewer:review my uncommitted changes, focus on security` |
| Sanity-check a design or plan before building it | `/gemini-reviewer:review docs/plans/new-billing.md` |
| Get unstuck on a bug Claude can't fix | `/gemini-reviewer:ask why does login time out after a password reset?` |
| Understand unfamiliar code | `/gemini-reviewer:ask how does the payment retry logic work?` |
| Run a review again after it was reused | `/gemini-reviewer:review the current branch, fresh` |
| Check everything is set up, or how much Gemini quota is left | `/gemini-reviewer:status` |

Type `/gemini-reviewer:review` on its own and Claude asks what to review (the current branch, your uncommitted changes, a pull request or a document) and whether to focus on anything.

### Settings

All optional, in the `env` section of `~/.claude/settings.json`; start a new session after changing them.

| Setting | Default | What it does |
|---|---|---|
| `GEMINI_REVIEWER_MODEL` | `gemini-4-neon-high` | Which Gemini model and reasoning level reviews (see below) |
| `GEMINI_REVIEWER_TIMEOUT` | `30` | Time limit per review, in minutes |
| `GEMINI_REVIEWER_AUTO` | `on` | `off`: Gemini runs only when you ask |

### Turning automatic reviews off

To use Gemini only when you ask, add this to the `env` section of `~/.claude/settings.json` and start a new session:

```json
{
  "env": {
    "GEMINI_REVIEWER_AUTO": "off"
  }
}
```

The commands keep working. Delete the line to turn automatic reviews back on.

### Choosing the model and reasoning level

Reviews use **`gemini-4-neon-high`** unless you choose another. In Antigravity the model and its reasoning level are one name: the ending is the level.

| Ending | Reasoning | Speed |
|---|---|---|
| `-low` | Least | Fastest |
| `-medium` | Some | |
| `-high` | Deep (the default) | |
| `-xhigh` | Deepest | Slowest, uses the most quota |

**1. See which models your account has.** Either run `/gemini-reviewer:setup`, which lists the Gemini models available to you, or run this in a terminal:

```bash
agy models
```

```text
gemini-4-neon-high       Gemini 4 Neon (High)
gemini-4-neon-xhigh      Gemini 4 Neon (XHigh)
gemini-4-carbon-high     Gemini 4 Carbon (High)
gemini-4-hydrogen-high   Gemini 4 Hydrogen (High)
...
```

Use the name in the first column. The list depends on your Google plan and changes when Google ships new models.

**2. Set it** in Claude Code's user settings file, under `env`:

| System | File |
|---|---|
| Windows | `%USERPROFILE%\.claude\settings.json` |
| macOS, Linux | `~/.claude/settings.json` |

```json
{
  "env": {
    "GEMINI_REVIEWER_MODEL": "gemini-4-neon-xhigh"
  }
}
```

If the file already has an `env` section, add the line to it.

**3. Start a new Claude Code session**, then run `/gemini-reviewer:setup` to check the model is available. Each review's first line names the model it used: `Gemini review (gemini-4-neon-xhigh):`.

To go back to the default, delete the line.

**When Google renames or retires a model,** reviews start saying `Gemini skipped: agy failed.` Run `/gemini-reviewer:setup`: it says the model is gone and lists the ones you have.

### Time limit

A review stops after **30 minutes**, so a stuck one can't run for hours. Reviews run in the background, so a long one doesn't hold up your session. To change the limit, set it in minutes in the same `env` section as the model:

```json
{
  "env": {
    "GEMINI_REVIEWER_TIMEOUT": "45"
  }
}
```

Start a new session afterwards. If a review times out, Claude tries once more with less to read before carrying on without Gemini.

### What a result looks like

```text
Gemini review (gemini-4-neon-high):
Critical, greet.py:5, shout() calls .lower() instead of .upper().
Important, test_greet.py:4, Missing unit test for shout().
```

Small changes take about a minute. A whole branch takes a few minutes; a design checked against a large codebase can take 10 or more. The limit is 30 minutes (see below).

---

## How it works

1. Claude Code starts the review as a **background task**, so your session keeps working.
2. The script makes a **throwaway git worktree** at the reviewed commit, and writes the diff, commit list and any plan or spec into a temporary folder.
3. It runs `agy` headless on the configured Gemini model (by default **Gemini 4 Neon, High**) in **plan mode**. Gemini can read and search files but has no shell, and works only in the throwaway copy.
4. Gemini's findings come back as one line each: severity, `file:line`, problem.
5. The worktree and temporary files are deleted. If the review hangs, the whole process tree is ended when the time limit runs out (30 minutes unless you change it).

**What Gemini sees:** the tracked files at the reviewed commit, the diff, and the plan or spec you point it at. It also reads the project's own `CLAUDE.md`, `AGENTS.md` or `GEMINI.md` for conventions.

**What Gemini never sees:** your conversation with Claude, your global Claude settings, files your `.gitignore` ignores (such as `.env`), or anything outside the repo. Untracked files that aren't ignored are included only when you ask for a review of uncommitted changes.

---

## Troubleshooting

Every problem ends in one line starting `Gemini skipped:`, and Claude carries on without Gemini.

| Message | What to do |
|---|---|
| `agy not found` | Run `/gemini-reviewer:setup`. |
| `not signed in` | Run `/gemini-reviewer:setup`, or run `agy` in a terminal and sign in. |
| `Python 3.10 not found` | Install Python 3.10 or newer: python.org on Windows, `brew install python` on macOS, your package manager on Linux. |
| `not a git repo` | Gemini reviews git repositories only. |
| `couldn't read the diff` | The commit range is wrong. Use `base..head` with commits that exist. |
| `no changes to review` | You asked for uncommitted changes, but there aren't any. |
| `couldn't fetch that pull request` | The number is wrong, or the repo has no GitHub `origin` remote you can read. |
| `no question` | `/gemini-reviewer:ask` needs a question. |
| `a file read was blocked` | Gemini tried to read outside the repo. Usually a path in the plan; try again. |
| `quota used up; trying again after 19:40` | Your Gemini quota ran out. Google refreshes it every 5 hours (a weekly limit can last longer). Reviews skip instantly until the reset time Google reports (shown in the message), then resume by themselves. `/usage` inside `agy` shows what's left; paid Google AI plans can turn on AI credits for more. |
| `timed out` | The review hit its time limit (30 minutes by default). Claude retries once with less to read; to allow longer, set `GEMINI_REVIEWER_TIMEOUT` (see *Time limit*). |
| `empty reply` | Gemini answered with nothing. Try again. |
| `agy failed` | Run `/gemini-reviewer:setup`: it checks sign-in and whether your model still exists (Google renames them; see *Choosing the model and reasoning level*). Otherwise run `agy` in a terminal, often quota or an update. |

**The plugin doesn't seem to do anything, or `/gemini-reviewer:review` "isn't installed".** Start a new session after installing; plugins load at session start. Check the session runs on your computer, not in the cloud. In the desktop app, **+ → Plugins → Manage plugins** should list gemini-reviewer as enabled; if it was installed for one project only, reinstall it with **user** scope. Then run `/code-review` on a branch: a "Gemini review" reminder should appear.

**Install fails with a git error.** Check you can reach GitHub: `git ls-remote https://github.com/roundpilot/claude-code-gemini-reviewer.git` should print a line ending in `refs/heads/main`.

---

## Terms

Google's Antigravity terms allow this since 1 December 2026: running the unmodified `agy` CLI in headless mode "as a tool or subagent from another harness" is permitted ([Antigravity FAQ](https://antigravity.google/docs/faq)). Two rules still apply to everyone using this plugin:

- **Use your own Google account.** Sharing or pooling one plan across several people is not allowed.
- **Don't repurpose `agy` as a raw model proxy.** This plugin doesn't: Gemini runs as Google's full, unmodified agent.

## Privacy

Reviewed code, diffs and documents go to Google's Gemini model under the Google account `agy` is signed in with, and are handled under that account's terms. Nothing else leaves your machine. Only use Gemini on code you're allowed to share with Google.

## Update and uninstall

```text
/plugin update gemini-reviewer@roundpilot
/plugin uninstall gemini-reviewer@roundpilot
```

Uninstalling leaves `agy` and your Google sign-in in place. Remove `agy` separately if you no longer want it.

## Files

| Path | What it is |
|---|---|
| `scripts/gemini_review.py` | Runs one review and prints the findings or a skip line |
| `scripts/gemini_reminder.py` | Hook: reminds Claude to run Gemini at the right moments |
| `scripts/gemini_context.py` | Hook: gives each session the rules and the exact command |
| `scripts/gemini_setup.py` | Setup's and status's checker, and the sample-repo maker |
| `skills/` | `/gemini-reviewer:review`, `:ask`, `:status` and `:setup` |
| `bin/gemini-py` | Finds a working Python 3.10+ on Windows, macOS and Linux |
| `tests/` | `python -m unittest discover -s tests -t .` |

## License

[MIT](LICENSE)
