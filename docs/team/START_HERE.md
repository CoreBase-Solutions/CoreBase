# Start here

The common application baseline and team workflow are in [PR #6](https://github.com/OmarAlizada/CoreBase/pull/6), branch `codex/team-workflow`. Review and merge this baseline before starting the parallel Sales and HR branches. Until then, remote main does not include the current local application work.

The repository is private. Shaeeg's authenticated account has write access but no administrative permission. Main-branch protection/ruleset enforcement has not been verified or changed by this setup. OmarAlizada must check the repository settings and enable the rules listed in [CONTRIBUTING.md](../../CONTRIBUTING.md), subject to GitHub plan availability. Do not treat the CODEOWNERS file alone as enforcement.

After the PR is merged and CI is green, each developer uses a separate clone:

```powershell
git fetch origin
git switch main
git pull --ff-only origin main
```

Shaeeg + Codex create `codex/sales-orders` and follow [SHAEEG.md](SHAEEG.md). Omar creates `feature/omar/hr-directory` and follows [OMAR.md](OMAR.md). Never create both branches in the same working directory and try to edit it simultaneously.

The [long-term module plan](PLAN.md) sets assignments, order and acceptance criteria. The first implementation pair is Sales + HR. New module branches must include the merged baseline in their history. Every subsequent feature goes through a small reviewed PR; do not use this one-time large baseline PR as the normal PR size.

The setup does not auto-merge PRs, change collaborator permissions, turn on unavailable GitHub plan features, delete historical feature branches or guarantee that conflicts cannot occur. It establishes a common checkpoint, clear ownership, review instructions and a migration-history CI guard.
