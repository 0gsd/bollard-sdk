#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
opups_hook.py: a Claude Code PreToolUse hook that asks you, on your own devices, before Claude runs `git push`,
`gh pr merge` or your deploy commands (popbollard docs/OPUPS.md §19.5). Copy it; see README.md beside it.

It reads the hook's JSON on stdin. For a Bash command that matches, it sends an opup through the `opups` CLI: the
title names the verb ("Run git push?"), the whole command is in the details so you read every character of what
runs, the repo, branch and head are facts, and the subject {tool, command, cwd, repo, branch, head} is what the
receipt attests. It waits for your Go at passkey level (by default) and checks the receipt.

    exit 0   you approved and the receipt checked out: Claude Code carries on with its own permission rules
    exit 2   anything else (Hold, dismissed, expired, a command too long to show in full, opups missing, a network
             error, a bug in this script): the command is blocked and the reason goes to Claude on stderr.
             IT FAILS CLOSED.

Settings ($OPUPS_HOOK_*): PATTERNS (extra regular expressions, one a line, that also need a Go, e.g. deploy
commands), ASSURANCE (tap, device, passkey, security_key; default passkey), WAIT (default 10m; the hook's own timeout
in settings.json must be longer), OPUPS (the opups command; default `opups` on PATH). Standard library only.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

# Gated when the command's words (read case-blind, quotes and backslashes taken out) include both of a pair, anywhere:
# `GIT push`, `g''it push`, `x=git; $x push`, `echo push | xargs git` and `gh api .../pulls/1/merge` all count. It
# over-matches on purpose ("git status; echo push" asks too): being asked once too often is the safe side.
BUILTIN = ((("git", "push"), "git push"), (("gh", "merge"), "gh pr merge"))
JWS = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
DETAILS_MAX, DETAILS_LINES, FACT_MAX = 16000, 400, 120


def block(reason: str) -> None:
    print("opups hook: not running this command: %s" % reason, file=sys.stderr)
    sys.exit(2)


def words(command: str) -> set:
    plain = re.sub(r"\\\n", " ", command).lower().replace("\\", "").replace("'", "").replace('"', "")
    return set(re.findall(r"[a-z0-9_.+-]+", plain))


def match(command: str):
    """The verb a command needs a Go for, or None."""
    found = words(command)
    for pair, verb in BUILTIN:
        if all(w in found for w in pair):
            return verb
    for line in os.environ.get("OPUPS_HOOK_PATTERNS", "").splitlines():
        line = line.strip()
        if line and re.search(line, command, re.IGNORECASE):
            return "this command"
    return None


def git(cwd: str, *args: str):
    try:
        run = subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return run.stdout.strip() if run.returncode == 0 else None


def without_credentials(url):
    return re.sub(r"(?<=://)[^/@]*@", "", url) if url else url


def main() -> None:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        block("the hook's input was not JSON")
    if event.get("tool_name") != "Bash":
        sys.exit(0)
    command = (event.get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        block("no command in the hook's input")
    verb = match(command)
    if verb is None:
        sys.exit(0)                                  # not ours: Claude Code's own rules decide
    if len(command) > DETAILS_MAX or command.count("\n") + 1 > DETAILS_LINES:
        block("the command is too long to show you in full")
    cwd = event.get("cwd") or os.getcwd()
    repo = without_credentials(git(cwd, "remote", "get-url", "origin"))
    branch, head = git(cwd, "rev-parse", "--abbrev-ref", "HEAD"), git(cwd, "rev-parse", "HEAD")
    subject = {"tool": "Bash", "command": command, "cwd": cwd, "repo": repo, "branch": branch, "head": head}
    opups = os.environ.get("OPUPS_HOOK_OPUPS") or shutil.which("opups")
    if not opups:
        block("the opups command is not installed (pip install bollard-sdk, then opups login)")
    title = "Run %s?" % verb
    argv = [opups, "ask", title, "--approve", "--go", "Run", "--hold", "Hold", "--details", "@-",
            "--assurance", os.environ.get("OPUPS_HOOK_ASSURANCE") or "passkey",
            "--wait", os.environ.get("OPUPS_HOOK_WAIT") or "10m"]
    for label, value in (("repo", repo), ("branch", branch), ("head", head)):
        if value:
            if len(value) > FACT_MAX:
                block("the %s is too long to show as a fact" % label)
            argv += ["--fact", "%s=%s" % (label, value)]
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(subject, f, ensure_ascii=False)
        subject_path = f.name
    try:
        argv += ["--subject", "@" + subject_path]
        run = subprocess.run(argv, input=command, capture_output=True, text=True)
    except (OSError, subprocess.SubprocessError) as e:
        block("opups could not run (%s)" % e)
    finally:
        os.unlink(subject_path)
    if run.returncode == 0 and JWS.fullmatch(run.stdout.strip()):   # exit 0 and a receipt, both, or no
        print("opups: approved; receipt %s" % run.stdout.strip()[:24], file=sys.stderr)
        sys.exit(0)
    reason = {1: "you pressed Hold", 2: "it was dismissed, declined or cancelled",
              3: "no answer in time"}.get(run.returncode, "opups failed")
    block("%s (%s)" % (reason, (run.stderr.strip().splitlines() or ["no detail"])[-1]))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as e:                       # a bug here must never let the command through
        block("the hook failed (%s)" % type(e).__name__)
