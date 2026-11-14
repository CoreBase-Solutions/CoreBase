# Projects & Tasks

Projects is an independently selectable business module. It depends on Platform Core and Business Foundation, with no business-module requirements. It adds no runtime libraries or infrastructure services.

The UI includes project ownership, optional shared customers, project states, a task board, My tasks, search, overdue filtering, assignees, due dates, priorities and discussion. Records use bounded pagination; board counts describe the current page. A completed project blocks task and link edits until reopened, and completion requires all tasks to be done. Discussion remains available after completion.

Writes enforce exact permissions, tenant row-level security, tenant-scoped foreign keys and audit records. Projects and tasks support create retry keys and optimistic version checks on edits. Assignment itself grants no access. Task access is workspace-wide for users with the task read permission; private projects and per-project membership are not part of this release.

Optional deal and ticket references resolve through the application composition adapter. Projects imports neither CRM nor Helpdesk. References are validated against current tenant, module activation and permissions; unavailable references are hidden without losing the task. Related-work links open the corresponding record in its module. Disabling another module does not disable Projects.

## Deployment

Add `projects` to the installation's `COREBASE_MODULES` selection, apply migrations through `0015_projects`, register `PROJECTS_MANIFEST`, then follow the normal available/install/consent/enable lifecycle. Grant appropriate exact permissions to customer roles explicitly. Existing roles are not silently expanded by migration. New tenant administrator roles include the first-party Projects grants; activation and consent are still required.

For the dedicated native development workspace, run:

```powershell
.venv/Scripts/python.exe -m corebase_application.dev enable-projects
.venv/Scripts/python.exe -m corebase_application.dev run
```

The explicit development upgrade adds and audits Projects grants on the local administrator role and activates only Projects. It refuses to re-enable a deliberately disabled module. The development launcher refuses production mode.

There are no background reminders, email notifications, recurring tasks, attachments, time tracking or billing in this module yet. These can be separate extensions without becoming prerequisites for basic project work.
