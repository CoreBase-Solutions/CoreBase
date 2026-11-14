# CoreBase working agreement

Read [the team plan](docs/team/PLAN.md) and [CONTRIBUTING.md](CONTRIBUTING.md) before implementing a feature. Explicit human instructions override this agreement.

- The priority is more complete, independently sellable modules with a simple interface and a lightweight Python/PostgreSQL runtime. No new infrastructure or dependency without a concrete need.
- Shaeeg and Codex own Sales, Purchase, Inventory and Accounting, including backend, frontend, documentation and tests. Start with Sales.
- OmarAlizada owns HR, Appointments, Documents and Expenses, plus CRM, Helpdesk and Projects maintenance. Start with HR employee records and leave requests.
- Work on short-lived branches from updated `main`; one module milestone per PR. Codex branches use `codex/`. Never force-push shared branches, silently discard local work, or merge unfinished features into main.
- Put new UI screens and module-specific CSS in `apps/web/src/features/<module>/`. Keep module tests beside that module and name integration tests `test_<module>_*.py`. Do not reorganize another person's files as part of unrelated work.
- Shared composition, permissions/bootstrap, contracts, Foundation, migrations, navigation, global CSS and lockfiles need explicit coordination in the PR. Both developers may author these changes; only one overlapping shared change should be in flight. Shared ownership is coordination, not a ban on implementing a complete module.
- New migrations must extend the current main head, stay forward-only, and be merged one PR at a time. Never rewrite a migration already on main. Rebase and renumber only a new, unapplied migration after another schema PR lands. Run `python tooling/check_team.py --base origin/main` before review.
- Business modules must not import sibling implementations. Required shared primitives belong in Foundation/contracts; optional connections belong in the composition layer. Standalone functionality must survive a missing or disabled sibling module.
- Enforce exact permissions, module selection/activation/consent, tenant isolation, bounded queries and audit records. Assignment is not authorization. Test real PostgreSQL behavior for affected invariants.
- Use separate clones/worktrees and separate development database state directories per developer. Never share `.env`, `.data`, credentials, database directories or a running database between branches with different schemas.
- Do not spawn agents unless the user explicitly requests delegation. Update your own mission document when work is completed; do not mark tests or a remote setting complete without verification.
