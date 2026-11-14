# Maintenance

Use **Equipment** to register a machine or tool by name and optional location. Then open **Maintenance requests → Report a problem**, choose the equipment, and describe the fault. A new repair is **Reported**. Choose **Start repair** when work starts and **Mark repaired** after you have checked the equipment.

When a machine moves or its name changes, open it from **Equipment** and choose **Edit equipment**. Its repair history stays on the same record. Search the list by either equipment name or location. For example, find the practice printer by searching for **Dispatch bench**. [Odoo Maintenance equipment setup](https://www.odoo.com/documentation/18.0/applications/inventory_and_mrp/maintenance/maintenance_setup.html)

When a machine is retired, open it and choose **Archive equipment**, then confirm. It moves out of the active equipment list and the new-request picker. Existing requests can still be finished and remain in the machine's history. Select **Archived** or **All equipment** in the **Equipment status** filter to find the record. Use **Restore equipment** to edit it or add work again. Try **Practice · Retired drill** in the practice workspace. [Odoo equipment model](https://github.com/odoo/odoo/blob/19.0/addons/maintenance/models/maintenance.py)

If the same problem returns, open the completed request and choose **Reopen repair**. It returns to **In progress** on the same request. After completing the follow-up work, choose **Mark repaired** again.

If open work is no longer needed, choose **Cancel request**, then **Confirm cancellation**. Cancelled work leaves the Schedule and stays available under **Cancelled** in the request list and equipment history.

Give a repair a date when reporting it, or choose **Schedule repair** after opening it. Use **Change schedule** to move it or clear the date. In **Maintenance requests**, use **Open work scheduled by** and select **Search** to find open work scheduled on or before that day.

For planned upkeep, choose **Plan maintenance** and enter the work title and a date. Choose **Start work** and **Mark complete** as the work progresses. A preventive request keeps a date when rescheduled. Use **Work type** to see repairs or preventive work on its own. [Odoo Maintenance calendar](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/maintenance/maintenance_calendar.html)

Open **Schedule** to see dated open work in day order, with the earliest dates first. Repairs and preventive work appear together. Select a row to open the request and use **Back to schedule** to return. Completed work stays in the equipment history and the main request list.

In **Schedule**, enter **From date**, **To date**, or both, then choose **Search**. Both dates are included. **Back to schedule** returns to the same filters and page. **Clear filters** brings back the full schedule.

When reporting a problem, choose **Urgent** if the repair needs immediate attention. If the situation changes, open the request and choose **Mark urgent** or **Set normal priority**. The main queue puts urgent open repairs first, and the **Priority** filter shows either priority on its own. An equipment's repair history remains newest first. [Odoo Maintenance requests](https://www.odoo.com/documentation/18.0/applications/inventory_and_mrp/maintenance/maintenance_requests.html)

The request list searches by equipment name or work title and filters by status. Open a request to see its notes and share its link with someone who has access.

Select a machine in **Equipment** to see its maintenance history. The page shows dates and statuses for that specific record, so machines with the same name have separate histories. Both **Report a problem** and **Plan maintenance** preselect that machine. From a request, **View equipment history** opens the same page.

## Access

Select `maintenance` in the deployment, then register, install, grant consent and enable the module for the tenant. `corebase.maintenance.read` opens the equipment and repair lists. `corebase.maintenance.manage` authorizes creation, equipment edits, scheduling, status changes, cancellation, and priority changes. The browser requires read access to find records by name. The module works independently of Inventory and Projects.

New tenant administrators receive these permission keys at provisioning. For an existing tenant, an operator must explicitly add the keys to the appropriate roles before its users can open the module.

Both create endpoints accept a UUID `Idempotency-Key`. Repeating the same save returns the existing record. Status changes carry the expected status, next status and current `status_version` as `expected_version`. The server validates the transition and records each accepted write in the audit log. The version keeps a retry from an earlier repair cycle from closing a reopened request.

## Practice

In the practice workspace, open **Practice · Printer jams** to try the repair workflow. Filter **Work type** to **Preventive maintenance** to find **Practice · Clean the feed rollers**, which has a scheduled day. Try moving it to a different day, then starting and completing the work.

To start a fresh practice database alongside an earlier preview, build the web client and run:

```powershell
.venv/Scripts/python.exe -m corebase_application.practice --state-dir .data/maintenance-practice --database-port 55449 --port 8017
```

Read the generated `.data/maintenance-practice/practice-login.json` to sign in.
