# Fleet

Open **Fleet → Add vehicle** and enter a name and registration plate. Select the vehicle to see its current odometer and its reading history. Search the fleet by name or plate.

To correct a name or plate, open the vehicle and choose **Edit vehicle**. Save the corrected details on the same record to keep its readings and services together. To edit an archived vehicle, restore it first. [Odoo Fleet vehicle form](https://www.odoo.com/documentation/master/applications/hr/fleet/new_vehicle.html)

Enter the current driver's name in **Driver (optional)** when you add or edit a vehicle. Clear the field when the vehicle is unassigned. Search **Vehicles** by driver, name, or plate. The practice delivery van is assigned to **Practice · Aylin**. [Odoo Fleet driver fields](https://www.odoo.com/documentation/master/applications/hr/fleet/new_vehicle.html)

Set **Next service date** when you add or edit a vehicle. In **Vehicles**, enter a date in **Service due by** and select **Search** to see service dates on or before that day, earliest first. The practice van has a date you can search for. Once work is done, record it under **Services**, then set the next date or clear the field. [Odoo Fleet service scheduling](https://www.odoo.com/documentation/19.0/applications/hr/fleet/service.html)

Enter the whole kilometer value shown on the vehicle. The first reading can be zero. Later readings must be higher than the previous reading. Each reading is timestamped by CoreBase and stays in the history. If a save response is lost, **Retry save** recovers the same reading. [Odoo odometer workflow](https://www.odoo.com/documentation/19.0/applications/hr/fleet/odometers.html)

Open a vehicle and choose **Services → Log service** to record the service date and work performed. You can also enter the provider's name and notes. The history sorts by service date, including when you enter older work later. **Retry save** recovers a service after a lost response. [Odoo Fleet Services](https://www.odoo.com/documentation/19.0/applications/hr/fleet/service.html)

Use **Mileage at service (km)** for the reading when the work was performed. It is optional and stays on the service entry. To record the vehicle's current mileage, use the **Odometer** tab. The practice van's oil change shows 11,750 km at service and 12,000 km on its current odometer.

Enter **Service cost** and a three-letter currency code such as **AZN** to record what you paid. Enter zero for free work or leave both fields blank if the cost is unknown. The practice oil change cost 85.50 AZN. [Odoo Fleet service costs](https://www.odoo.com/documentation/19.0/applications/hr/fleet/service.html)

Search service descriptions, notes, or provider names, or enter either date boundary. Both dates are inclusive. After logging a new service, the history returns to its first page with filters cleared so you can find the entry.

The **Services** tab at the top of Fleet shows dated work across vehicles, including archived ones. This list also searches by vehicle name and registration plate. Try searching for **Caspian Garage** in the practice workspace. Select the vehicle in a row to open its service history.

Open a retired vehicle and choose **Archive vehicle**, then confirm. The active list hides it. Choose **Archived** or **All vehicles** to find it and read both histories. **Restore vehicle** returns it to the active list and allows new readings and services. The registration plate stays reserved to the vehicle while it is archived. [Odoo archiving reference](https://www.odoo.com/documentation/19.0/applications/studio/models_modules_apps.html)

Fleet is independently selectable. It requires tenant activation and consent. `corebase.fleet.read` opens the list and history, and `corebase.fleet.manage` authorizes vehicle edits and history entries. Existing tenants require an explicit operator role upgrade. The practice database includes **Practice · Delivery van** with a reading of 12,000 km.
