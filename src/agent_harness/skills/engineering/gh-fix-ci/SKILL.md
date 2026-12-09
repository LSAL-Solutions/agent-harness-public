---
name: gh-fix-ci
description: Use when a pull request's checks fail in GitHub Actions. Read the pull request, its failing checks and their logs with the GitHub tools, then check the repository out in the sandbox and reproduce and fix the failure there. External providers (Buildkite, say) are out of scope; report only their URL.
---

# Fixing a pull request's failing checks

Adapted from [openai/skills](https://github.com/openai/skills) `gh-fix-ci` (Apache-2.0, `LICENSE.txt`) for the harness.

## 1. Read the pull request and its checks

- The pull request: its number, title, head branch and commit (`head_sha`), and the files it changes.
- Its checks: which failed. A check whose details link isn't a GitHub Actions run is external: report its URL only.
- For each failing GitHub Actions check: its run and the failing job's log. Keep the lines around the first error.

## 2. Check the repository out and reproduce

- `fetch_repository` at the pull request's head commit (or its head branch): the files land in
  `/workspace/repos/<owner>/<repo>@<ref>/`.
- Find the failing step in the workflow file (`.github/workflows/`) and run its commands there with `execute`: the
  same test, lint or build. A failure you can reproduce is one you can fix; say so when you can't.

## 3. Fix it and prove it

- Make the smallest change that fixes the cause, not the symptom, in the sandbox's copy.
- Run the failing step again, and the checks near it, until they pass.

## 4. Report

- Each failing check: its name, the run's URL and the log snippet that matters.
- The cause, the change (as a diff) and the commands that now pass.
- What is still open.

## scripts/inspect_pr_checks.py

The upstream script: it finds failing checks and pulls their logs with the `gh` command-line tool, so it needs `gh`
signed in to the repository's host. The harness's sandboxes have no GitHub credentials; there, read with the GitHub
tools instead. Where `gh` is signed in: `python scripts/inspect_pr_checks.py --repo . --pr <number-or-url> [--json]`.
