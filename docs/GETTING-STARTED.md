# CoreBase first steps

Open the **Beginner guide** from the workspace home page. Each exercise has a link to the relevant module. You can also expand **What to do first** inside a guided module. Use your profile menu and choose **Settings → Language** to switch between English and Azərbaycanca. Your interface language and exercise progress are saved in the browser.

Azerbaijani is available for the guide, navigation and common workflow controls. Some detailed forms and server messages still appear in English.

## Start the local practice workspace

From the project root, with the development environment installed:

```powershell
npm.cmd run build:web
.venv/Scripts/python.exe -m corebase_application.practice
```

Open [CoreBase practice](http://127.0.0.1:8011/app/). Read the generated `.data/practice/practice-login.json` for the workspace, administrator sign-in, and accounting reviewer sign-in. The practice database is separate and listens only on this computer. Its data persists across restarts. Existing business workspaces are separate.

## Try one exercise

| Module | Start here | Check the result |
| --- | --- | --- |
| CRM | Open **Deals / Pipeline**, find **Practice · Bookshop restock**, and move it to the next stage. | The deal shows its new stage. |
| Sales | Open the quotation for **Practice · Seaside Bookshop**. Choose **Create draft order**, choose the company, and confirm the resulting order. | The confirmed order links back to the quotation. |
| Purchase | Open the draft from **Practice · Paper Supply**. Confirm it, record the receipt, and use **Add to stock** with **PRACTICE-MAIN**. | Stock increases from 12 to 17 notebooks if you have made no other moves. |
| Inventory | Open **Stock → By product** and choose **PRACTICE-NOTE**. Open **PRACTICE-MAIN** and filter activity to Receipts. | The starting receipt shows 12 notebooks and your Purchase receipt adds five more. |
| Accounting | Open **Entries** and find **Practice · Cash sale to review**. Check that debit and credit are both 16 AZN. Sign in as the practice reviewer and post that draft. | Back as administrator, **Balances** shows the original posted example and the newly posted entry. |
| Projects & Tasks | Open **Practice · Bookshop launch** and switch to **Board**. Open **Check warehouse stock** and move it to **In progress**. | The task moves to its new column. |
| Maintenance | Open **Practice · Printer jams**. Choose **Start repair**, then **Mark repaired**. | Select **View equipment history** to find the completed request under that printer. |
| Fleet | Open **Practice · Delivery van** and record 12,050 km. | The current reading becomes 12,050 km and the earlier 12,000 km reading stays in the history. |

For the Fleet service exercise, open **Services** on the practice van. Review its sample oil and filter change, then log an inspection using a service date and a short description.

For a follow-up repair, open **Practice · Printer rollers replaced** in Maintenance. Choose **Reopen repair** to return it to **In progress**.

For the Fleet archive exercise, change **Vehicle status** to **Archived**, open **Practice · Retired pickup**, and choose **Restore vehicle**. Find it in the **Active** list afterwards.

After the Purchase exercise, open the confirmed Sales order. Use **Ship from stock** and select **PRACTICE-MAIN**. Shipping the two notebooks leaves 15 on hand if you followed the exercises in order. Use **Mark delivered** to record the delivery separately.

If an action is missing, check your role and the current record status. A draft saves work for review. Confirmation records the business decision. Stock changes only when a receipt, shipment, transfer or adjustment is recorded.

## Workflows reviewed in Odoo

CoreBase uses its existing modules for these shorter exercises. Each starts with one record and one next action.

| Odoo workflow | CoreBase exercise |
| --- | --- |
| [CRM lead and opportunity pipeline](https://www.odoo.com/documentation/19.0/applications/sales/crm/acquire_leads/convert.html) | Move one deal through its stages. |
| [Sales quotation to order](https://www.odoo.com/documentation/19.0/applications/sales/sales/sales_quotations.html) | Offer a price, confirm the order, then ship. |
| [Purchase requests and orders](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/purchase/manage_deals/rfq.html) | Confirm a supplier order and record the goods arriving. |
| [Inventory locations and movement history](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/inventory/warehouses_storage/reporting/locations.html) | Start with a product, then inspect its warehouse movements. |
| [Accounting journals](https://www.odoo.com/documentation/19.0/applications/finance/accounting/get_started/journals.html) | Review one balanced draft and check the posted balance. |
| [Project task stages](https://www.odoo.com/documentation/19.0/applications/services/project/tasks/task_stages_statuses.html) | Move one task across the board. |
| [Maintenance requests](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/maintenance/maintenance_requests.html) | Report an equipment problem, start the repair, and mark it repaired. |
| [Fleet odometers](https://www.odoo.com/documentation/19.0/applications/hr/fleet/odometers.html) | Log a vehicle’s current reading and review its history. |
