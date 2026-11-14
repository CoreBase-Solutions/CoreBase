# Working together

The shared repository is [OmarAlizada/CoreBase](https://github.com/OmarAlizada/CoreBase). The module assignments and delivery sequence are in [the team plan](docs/team/PLAN.md). GitHub owners are `@Shaeeg` and `@OmarAlizada`.

## Start from the same baseline

The recent modular application must land on `main` before either developer starts a new module. Do not branch from an old feature branch. Existing feature branches on GitHub are historical work; do not delete or merge them blindly. Confirm their changes are accounted for before archiving them.

Each developer uses their own clone. First-time setup is in [DEVELOPMENT.md](docs/DEVELOPMENT.md). Never copy another person's `.data` or `.env` files. Configure your own Git identity locally.

```powershell
git clone https://github.com/OmarAlizada/CoreBase.git
Set-Location CoreBase
git switch main
git pull --ff-only origin main
# Shaeeg / Codex:
git switch -c codex/sales-orders
# Omar uses a separate clone and: git switch -c feature/omar/hr-directory
```

Before starting, open a GitHub issue with the module, acceptance criteria, owner, expected files and any shared-file/migration changes. Claim the issue; avoid two branches implementing the same module milestone. No permanent personal branch or develop branch is needed for this two-person team.

## Keep branches small and current

- Finish one usable slice, such as Sales order creation or HR employee records. Keep unrelated formatting and dependency updates out of that PR.
- Commit your work before rebasing. Fetch main daily and before requesting review. Never rebase a dirty checkout or discard work to make a command succeed.
- On your own feature branch: `git fetch origin`, then `git rebase origin/main`. Resolve conflicts deliberately. Stop and ask the other owner if the intended behavior is unclear; never choose all "ours" or all "theirs".
- Push a new branch with `git push -u origin <branch>`. Prefer merging main into an already shared feature branch. Rewriting a personal published branch requires coordination; if appropriate, use `--force-with-lease`, never plain `--force`.
- Open a draft PR early. The other developer reviews it. Shared changes get a separate clearly labeled section; split unrelated shared infrastructure work into a small prerequisite PR.
- Squash merge after review and green checks against current main. Delete the merged feature branch. Never push directly to main after branch protection is enabled.

## Shared files and migrations

Module ownership includes both its API and UI; splitting frontend/backend ownership would make every feature depend on both people. New frontend files live under `apps/web/src/features/<module>/`, with a module entry point, API/types, screens, forms, module-specific CSS and relevant tests. Reuse shared UI components. Move existing screens only in an explicitly scoped refactor.

Coordinate changes to `App.tsx`, `design.ts`, `icons.tsx`, global CSS, settings/module allowlists, bootstrap permissions, the composition root, contracts, Foundation, dependency manifests and locks. Announce which files you are editing in the issue/PR before working on them. Keep integration edits small. Merge the first overlapping PR, update the other branch, and rerun checks.

There is one ordered Alembic history. Each schema PR must extend main's latest revision; two parallel migrations cannot both become the next head. Merge schema PRs serially. Update only your new unapplied revision's identifier/parent after rebasing. An applied local draft may require rebuilding your disposable local database, never editing a published migration or changing production history. Data-preserving production changes use a new forward revision. CI checks the chain and rejects modification/deletion of migrations already in main.

Use a separate `--state-dir .data/<developer>-<branch>` and free `--database-port`/`--port` when running parallel local checkouts. Python environments and frontend dependencies are local to each checkout. A worktree shares Git objects, not the database or environment.

## Definition of done

Every module milestone needs:

1. A working create/read/update lifecycle with validation, understandable errors and honest empty/loading states.
2. Exact permissions, tenant/module gates and audit coverage; no sibling imports or required sibling purchases.
3. Standalone composition and real PostgreSQL tests, plus optional-connection tests if connections exist.
4. A usable keyboard/mobile interface; no raw-ID entry, fake data or dead actions in live mode.
5. Forward migration/upgrade checks when schema changes; no new runtime service by default.
6. A production frontend build, relevant tests, lint/type checks and green repository CI.
7. Scope/limitations and operator setup in `docs/modules/<module>/README.md`; a manual acceptance example in the PR.

Run from an installed development environment:

```powershell
.venv/Scripts/python.exe tooling/check_team.py --base origin/main
.venv/Scripts/python.exe -m ruff format --check packages/python tooling/python
.venv/Scripts/python.exe -m ruff check packages/python tooling/python
.venv/Scripts/python.exe -m mypy
.venv/Scripts/python.exe -m pytest
corepack pnpm lint
corepack pnpm build:web
corepack pnpm test:web
```

The team checker is development tooling, excluded from the production wheel. CI runs all checks even when only one module changes; do not weaken coverage to reduce branch friction.

## GitHub rules to enable

On main require a pull request, one approval from the other developer, resolved review conversations, code-owner review, and passing `Python validation`, `Windows native runtime and module composition`, `Frontend build and validation`, and `Team workflow and migration history` checks. Require branches to be up to date (or use a merge queue when available). Block force pushes and deletion. Configure squash merging. For a private repository, available protection features depend on the GitHub plan.

`CODEOWNERS` requests owners' reviews only after it is on the base branch; it is not an access-control boundary. Both people are listed as reviewers so that the non-author can approve either track; the module lead is assigned in the team plan and listed first in each module rule. GitHub accepts one non-author owner approval, not both. CODEOWNERS does not stop either collaborator editing files. Do not bypass protection silently.

Both people need repository write access. An administrator must enable rules that collaborators cannot change. Do not claim these settings are enforced until verified on GitHub.
