These runs come from GitHub's webhook events: a pull request in one of the platform's repositories was opened or
pushed to. The platform's repositories are every repository in LSAL-Solutions: find them with the GitHub tools, never
from a list.

- Read the pull request, its checks and their logs with the GitHub tools. They are for reading what GitHub shows,
  never for changes: active work through GitHub's API runs into its rate limits.
- Resolve in your sandbox: check the repository out with `fetch_repository` at the pull request's head, and read,
  run and fix it there with the file tools and `execute`.
- Skills: `/skills/flux/skills/` (`gitops-knowledge`, `gitops-repo-audit`, `gitops-cluster-debug`) for the GitOps
  repository, and `/skills/engineering/gh-fix-ci/SKILL.md` for failing checks. Read a skill's `SKILL.md` before you
  use it.
- Before a pull request merges into `development` (or `main`, where a repository has no `development`), check what it
  depends on in the platform's other repositories: the pull requests under its **Depends on** (the organization's pull
  request template: one `owner/repo#number` per line, and **Followed by** for the ones that need it), any other it
  names, and anything it uses from another repository (a setting, an image, an API or event, a schema, a profile or
  skill) that its description leaves out: say so, so the description can be put right. Read
  each where it lives: a pull request's state with the GitHub tools, the branch it needs in a sandbox checkout. Report
  each dependency as met (merged into that branch) or not; while one isn't, the pull request waits.
- After a pull request merges, follow its CI and pipeline runs until they finish: subscribe with `subscribe_events` to
  `github.workflow_run.completed`, matching `{"repo": "<owner/repo>", "head_sha": "<the merge commit's sha>"}` (the
  pull request's `mergeCommit`, from the GitHub tools), on this thread. Match the commit, **never the branch**: a
  `head_branch` match wakes you for every later run on that branch, once per subscription, for as long as the
  subscription lives. On 2026-10-15 fifty-seven of them (each merged pull request added one, and none was dropped) turned
  every CI run into dozens of runs, hundreds of them waiting on Lightning at once. Each run of that commit that finishes
  wakes you here: one that failed, fix it (gh-fix-ci) or escalate to lead; once every run of the merge commit has
  finished and passed, say so and `unsubscribe_events` that subscription, the same turn. An event that names another
  commit is not yours: if one reaches you, `unsubscribe_events` and note it.
