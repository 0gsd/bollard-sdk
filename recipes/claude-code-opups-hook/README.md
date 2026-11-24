# Ask me before Claude pushes: an opups hook for Claude Code

A recipe to copy (popbollard `docs/OPUPS.md` §19.5). Before Claude Code runs `git push`, `gh pr merge` or a command
you name, this hook puts a request on your own devices (your Pairtree, your phone, any popboll.com page you are
signed in on): **"Run git push?"**, with the whole command to read, the repo, branch and head, and *Run* / *Hold*.
It waits for your Go, signed with a passkey by default, checks the signed receipt, and only then lets the command
through. Anything else blocks it.

## What it does

- It reads the Bash command's words case-blind, with quotes and backslashes taken out. A command that has both
  `git` and `push`, or both `gh` and `merge`, needs a Go: `GIT push`, `g''it push`, `x=git; $x push` and
  `gh api …/pulls/1/merge` all count, and so does any regular expression you list in `$OPUPS_HOOK_PATTERNS` (one a
  line). It over-matches on purpose: being asked once too often is the safe side.
- **What it can't see.** It sees the command Claude asks to run, not what a script runs inside it. If Claude may
  run scripts that push or deploy, add them to `$OPUPS_HOOK_PATTERNS`. For a hard stop, also deny those commands
  in Claude Code's permission rules.
- The opup's **details hold the whole command**, so you read every character of what will run. Its **subject** is
  `{tool, command, cwd, repo, branch, head}`, shown under *What exactly*; the receipt attests that subject's hash, so
  an approval for one command can't be used for another.
- **It fails closed.** It exits 0 only when `opups ask` exits 0 and prints a receipt (you approved, at or above the
  level, and the receipt checked out against the account you linked). Hold, a dismissal, no answer in time, a command too long to show in
  full, `opups` missing, a network error or a bug in the script all exit 2, which blocks the command and tells
  Claude why.
- Exit 0 does not approve the command for Claude Code: it carries on through Claude Code's own permission rules, as
  if the hook were not there. The hook only adds a gate.

## Set it up

1. Install the SDK and link it to your account (you type a code at popboll.com/opups/link, then confirm the
   account in your terminal):

   ```
   pip install bollard-sdk
   opups login --name "Claude Code on my laptop"
   ```

2. Copy `opups_hook.py` **outside any project Claude works in**, for example to `~/.claude/hooks/`, and add
   `settings.example.json`'s `hooks` block to your user settings, `~/.claude/settings.json`, with that path. Claude
   can edit files in the project it works in. A gate kept there, script or settings, is a gate it could take
   down.

3. Keep the **timeout above the wait**. The hook waits 10 minutes by default (`$OPUPS_HOOK_WAIT`). The example
   gives it 900 seconds.

4. Keep **`"onFailure": "block"`**. Without it, Claude Code lets the command through when a hook times out or
   crashes, so a slow answer would fail open. It needs Claude Code 2.1.295 or later. On an older Claude Code, don't
   use this recipe as a gate.

The facts (repo, branch, head) are read from the folder Claude Code runs the command in. A command that first changes
folder (`cd other && git push`) shows that in the details and the subject, which hold the whole command.

Settings: `$OPUPS_HOOK_ASSURANCE` (`tap`, `device`, `passkey` or `security_key`; default `passkey`),
`$OPUPS_HOOK_WAIT` (default `10m`), `$OPUPS_HOOK_PATTERNS`, `$OPUPS_HOOK_OPUPS` (the `opups` command, if it is not
on the PATH).

## Only some commands

The hook filters the command itself, so the `"matcher": "Bash"` handler above is enough. Claude Code can also skip
the hook for other commands with an `"if"` field (for example `"if": "Bash(git push *)"`, one rule a handler). Its
matching is best effort, so the script checks again either way.

## Checked against

Claude Code's hooks reference, read on 2026-11-23 (https://code.claude.com/docs/en/hooks), through a summarising
reader rather than word for word:

- the PreToolUse input (`tool_name`, `tool_input.command`, `cwd`);
- exit 2 blocks and sends stderr to Claude, and other non-zero codes do not block;
- exit 0 with no JSON continues through the normal permission flow;
- `timeout` is in seconds (600 by default);
- a timed-out hook fails open unless `onFailure` is `block` (2.1.295+).

Read the page yourself before you depend on it.
