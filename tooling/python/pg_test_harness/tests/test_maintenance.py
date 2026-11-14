"""Standalone maintenance lifecycle and tenant isolation on PostgreSQL."""

from uuid import uuid4

import psycopg
import pytest
from alembic import command

from pg_test_harness import PG_BIN, provision_tenant_in_database
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_migration_0012_proofs import _alembic_cfg, _create_db_with_roles
from pg_test_harness.tests.test_module_composition import _client, activate

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def test_repair_version_upgrade_preserves_existing_stages(pg_cluster):
    database = _create_db_with_roles(pg_cluster, "repair_upgrade_" + uuid4().hex[:8])
    config = _alembic_cfg(database.migrator_dsn)
    command.upgrade(config, "0027_fleet_archive")
    tenant = provision_tenant_in_database(
        database,
        name="Repair upgrade",
        slug="repair-upgrade",
        admin_email="admin@repair.example",
        admin_password="repair-upgrade-password",
    )
    equipment = uuid4()
    stages = ("reported", "in_progress", "repaired")
    with psycopg.connect(database.migrator_dsn) as conn:
        conn.execute(
            "INSERT INTO maintenance_equipment (id, tenant_id, name) VALUES (%s, %s, %s)",
            (equipment, tenant, "Existing printer"),
        )
        for stage in stages:
            conn.execute(
                """INSERT INTO maintenance_requests (id, tenant_id, equipment_id, title, status)
                   VALUES (%s, %s, %s, %s, %s)""",
                (uuid4(), tenant, equipment, stage, stage),
            )
    command.upgrade(config, "head")
    with psycopg.connect(database.app_dsn) as conn:
        conn.execute("SELECT set_config('corebase.tenant_id', %s, true)", (str(tenant),))
        assert conn.execute(
            "SELECT status, status_version FROM maintenance_requests ORDER BY status_version"
        ).fetchall() == list(zip(stages, (1, 2, 3), strict=True))


def test_equipment_repair_lifecycle_and_permissions():
    client = _client(["maintenance"])
    try:

        def admin(label):
            account = provision_account(label)
            token = login_token(client, account.slug, account.admin_email, account.admin_password)
            activate(client, token, "maintenance")
            return account, {"Authorization": f"Bearer {token}"}

        tenant, auth = admin("maintenance")
        _, other = admin("maintenance-other")
        root = "/api/v1/maintenance"
        key = {"Idempotency-Key": str(uuid4())}
        body = {"name": "Packing printer", "location": "Dispatch"}
        item = client.post(root + "/equipment", json=body, headers={**auth, **key})
        assert item.status_code == 201, item.text
        assert (
            client.post(root + "/equipment", json=body, headers={**auth, **key}).json()
            == item.json()
        )
        assert client.get(root + "/equipment", headers=other).json() == []
        request_body = {
            "equipment_id": item.json()["id"],
            "title": "Roller jams",
            "notes": "At startup",
        }
        assert client.post(root + "/requests", json=request_body, headers=other).status_code == 404
        created = client.post(root + "/requests", json=request_body, headers={**auth, **key})
        assert created.status_code == 201, created.text
        assert created.json()["status"] == "reported"
        detail = root + "/requests/" + created.json()["id"]
        assert client.get(detail, headers=other).status_code == 404
        assert (
            client.post(
                root + "/requests",
                json={**request_body, "title": "Changed"},
                headers={**auth, **key},
            ).status_code
            == 409
        )

        email = "maintenance-reader@example.test"
        password = "maintenance-reader-password"
        seed_user(
            tenant.tenant_id,
            email=email,
            password=password,
            display_name="Reader",
            permissions=("corebase.maintenance.read",),
        )
        token = login_token(client, tenant.slug, email, password)
        reader = {"Authorization": f"Bearer {token}"}
        assert client.get(detail, headers=reader).status_code == 200
        start = {"expected_status": "reported", "status": "in_progress"}
        assert client.patch(detail + "/status", json=start, headers=reader).status_code == 403
        assert (
            client.patch(
                detail + "/status",
                json={"expected_status": "reported", "status": "repaired"},
                headers=auth,
            ).status_code
            == 409
        )
        for transition in (start, {"expected_status": "in_progress", "status": "repaired"}):
            result = client.patch(detail + "/status", json=transition, headers=auth)
            assert result.status_code == 200, result.text
            assert result.json()["status"] == transition["status"]
            assert (
                client.patch(detail + "/status", json=transition, headers=auth).json()
                == result.json()
            )
        assert client.patch(detail + "/status", json=start, headers=auth).status_code == 409
        assert (
            client.get(
                root + "/requests", params={"q": "PRINTER", "status": "repaired"}, headers=reader
            ).json()[0]["id"]
            == created.json()["id"]
        )
        assert (
            client.get(root + "/requests", params={"status": "reported"}, headers=reader).json()
            == []
        )
        equipment_id = item.json()["id"]
        equipment_path = root + "/equipment/" + equipment_id
        assert client.get(equipment_path, headers=reader).json() == item.json()
        assert client.get(equipment_path, headers=other).status_code == 404
        duplicate_name = client.post(
            root + "/equipment", json={**body, "location": "Office"}, headers=auth
        )
        assert duplicate_name.status_code == 201
        newer = client.post(
            root + "/requests",
            json={**request_body, "equipment_id": duplicate_name.json()["id"]},
            headers=auth,
        )
        assert newer.status_code == 201
        filters = {"equipment_id": equipment_id, "q": "PRINTER", "limit": 1}
        history = client.get(root + "/requests", params=filters, headers=reader)
        assert history.status_code == 200
        assert [row["id"] for row in history.json()] == [created.json()["id"]]
        assert (
            client.get(root + "/requests", params={**filters, "offset": 1}, headers=reader).json()
            == []
        )
        assert client.get(root + "/requests", params=filters, headers=other).json() == []
        status_path = detail + "/status"
        reopen = {"expected_status": "repaired", "status": "in_progress", "expected_version": 3}
        assert client.patch(status_path, json=reopen, headers=reader).status_code == 403
        reopened = client.patch(status_path, json=reopen, headers=auth)
        assert reopened.status_code == 200, reopened.text
        assert reopened.json()["status"] == "in_progress"
        assert reopened.json()["status_version"] == 4
        assert client.patch(status_path, json=reopen, headers=auth).json() == reopened.json()
        old_close = {"expected_status": "in_progress", "status": "repaired"}
        for attempt in (old_close, {**old_close, "expected_version": 2}):
            assert client.patch(status_path, json=attempt, headers=auth).status_code == 409
        closed_again = client.patch(
            status_path, json={**old_close, "expected_version": 4}, headers=auth
        )
        assert closed_again.status_code == 200, closed_again.text
        assert closed_again.json()["status_version"] == 5
        assert client.patch(status_path, json=reopen, headers=auth).status_code == 409
        urgent = client.post(
            root + "/requests",
            json={**request_body, "title": "Urgent feed jam", "priority": "urgent"},
            headers=auth,
        )
        assert urgent.status_code == 201 and urgent.json()["priority"] == "urgent"
        later = client.post(
            root + "/requests", json={**request_body, "title": "Routine check"}, headers=auth
        )
        assert later.status_code == 201 and later.json()["priority"] == "normal"
        assert client.get(root + "/requests", params={"limit": 1}, headers=reader).json() == [
            urgent.json()
        ]
        assert client.get(
            root + "/requests", params={"priority": "urgent"}, headers=reader
        ).json() == [urgent.json()]
        assert client.get(
            root + "/requests", params={"equipment_id": equipment_id, "limit": 1}, headers=reader
        ).json() == [later.json()]
        priority_path = detail + "/priority"
        prioritize = {"expected_priority": "normal", "priority": "urgent"}
        assert client.patch(priority_path, json=prioritize, headers=reader).status_code == 403
        assert client.patch(priority_path, json=prioritize, headers=other).status_code == 404
        changed = client.patch(priority_path, json=prioritize, headers=auth)
        assert changed.status_code == 200, changed.text
        assert changed.json() == {**closed_again.json(), "priority": "urgent"}
        assert client.patch(priority_path, json=prioritize, headers=auth).json() == changed.json()
        assert (
            client.post(root + "/requests", json=request_body, headers={**auth, **key}).json()
            == changed.json()
        )
        assert (
            client.post(
                root + "/requests",
                json={**request_body, "priority": "urgent"},
                headers={**auth, **key},
            ).status_code
            == 409
        )
        assert client.get(
            root + "/requests", params={"priority": "urgent"}, headers=reader
        ).json() == [urgent.json(), changed.json()]
        assert (
            client.patch(
                priority_path,
                json={"expected_priority": "normal", "priority": "normal"},
                headers=auth,
            ).status_code
            == 409
        )
        assert (
            client.patch(
                priority_path,
                json={"expected_priority": "urgent", "priority": "normal"},
                headers=auth,
            ).json()
            == closed_again.json()
        )
        original = {"name": "Packing printer", "location": "Dispatch"}
        edit = {
            "expected_name": original["name"],
            "expected_location": original["location"],
            "name": "Shipping label printer",
            "location": "Goods out",
        }
        assert client.patch(equipment_path, json=edit, headers=reader).status_code == 403
        assert client.patch(equipment_path, json=edit, headers=other).status_code == 404
        updated = client.patch(equipment_path, json=edit, headers=auth)
        assert updated.status_code == 200, updated.text
        assert updated.json() == {
            "id": equipment_id,
            "name": "Shipping label printer",
            "location": "Goods out",
            "archived_at": None,
        }
        assert client.patch(equipment_path, json=edit, headers=auth).json() == updated.json()
        assert (
            client.patch(
                equipment_path, json={**edit, "name": "Stale printer"}, headers=auth
            ).status_code
            == 409
        )
        assert client.get(
            root + "/equipment", params={"q": "goods out"}, headers=reader
        ).json() == [updated.json()]
        assert (
            client.get(detail, headers=reader).json()["equipment_name"] == "Shipping label printer"
        )
        assert [
            row["id"]
            for row in client.get(
                root + "/requests", params={**filters, "limit": 3}, headers=reader
            ).json()
        ] == [later.json()["id"], urgent.json()["id"], created.json()["id"]]
        assert (
            client.post(root + "/equipment", json=original, headers={**auth, **key}).json()
            == updated.json()
        )
        assert (
            client.post(
                root + "/equipment",
                json={"name": edit["name"], "location": edit["location"]},
                headers={**auth, **key},
            ).status_code
            == 409
        )
        schedule = {"expected_scheduled_on": None, "scheduled_on": "2026-12-03"}
        open_path = root + "/requests/" + later.json()["id"] + "/schedule"
        assert client.patch(open_path, json=schedule, headers=reader).status_code == 403
        assert client.patch(open_path, json=schedule, headers=other).status_code == 404
        planned = client.patch(open_path, json=schedule, headers=auth)
        assert planned.status_code == 200, planned.text
        assert planned.json() == {
            **later.json(),
            "scheduled_on": "2026-12-03",
            "equipment_name": "Shipping label printer",
        }
        assert client.patch(open_path, json=schedule, headers=auth).json() == planned.json()
        assert (
            client.patch(
                open_path, json={**schedule, "scheduled_on": "2026-12-02"}, headers=auth
            ).status_code
            == 409
        )
        assert client.patch(detail + "/schedule", json=schedule, headers=auth).status_code == 200
        requests = root + "/requests"
        assert (
            client.get(requests, params={"scheduled_by": "2026-12-02"}, headers=reader).json() == []
        )
        assert client.get(
            requests, params={"scheduled_by": "2026-12-03"}, headers=reader
        ).json() == [planned.json()]
        assert (
            client.post(requests, json=request_body, headers={**auth, **key}).json()["scheduled_on"]
            == "2026-12-03"
        )
        cleared = client.patch(
            open_path,
            json={"expected_scheduled_on": "2026-12-03", "scheduled_on": None},
            headers=auth,
        )
        assert cleared.status_code == 200 and cleared.json()["scheduled_on"] is None
        assert (
            client.get(requests, params={"scheduled_by": "2026-12-03"}, headers=reader).json() == []
        )
        preventive = {
            **request_body,
            "maintenance_type": "preventive",
            "priority": "urgent",
            "title": "Clean feed rollers",
            "scheduled_on": "2026-12-04",
        }
        preventive_headers = {**auth, "Idempotency-Key": str(uuid4())}
        assert (
            client.post(
                requests, json={**preventive, "scheduled_on": None}, headers=auth
            ).status_code
            == 422
        )
        assert client.post(requests, json=preventive, headers=reader).status_code == 403
        assert client.post(requests, json=preventive, headers=other).status_code == 404
        booked = client.post(requests, json=preventive, headers=preventive_headers)
        assert booked.status_code == 201, booked.text
        assert booked.json()["maintenance_type"] == "preventive"
        assert booked.json()["scheduled_on"] == "2026-12-04"
        preventive_detail = requests + "/" + booked.json()["id"]
        schedule_endpoint = preventive_detail + "/schedule"
        assert (
            client.patch(
                schedule_endpoint,
                json={"expected_scheduled_on": "2026-12-04", "scheduled_on": None},
                headers=auth,
            ).status_code
            == 409
        )
        moved = client.patch(
            schedule_endpoint,
            json={"expected_scheduled_on": "2026-12-04", "scheduled_on": "2026-12-05"},
            headers=auth,
        )
        assert moved.status_code == 200, moved.text
        assert (
            client.post(requests, json=preventive, headers=preventive_headers).json()
            == moved.json()
        )
        assert (
            client.post(
                requests,
                json={**preventive, "scheduled_on": "2026-12-05"},
                headers=preventive_headers,
            ).status_code
            == 409
        )
        preventive_filter = {"maintenance_type": "preventive", "scheduled_by": "2026-12-05"}
        assert client.get(requests, params=preventive_filter, headers=reader).json() == [
            moved.json()
        ]
        assert client.get(requests, params=preventive_filter, headers=other).json() == []
        earlier = client.patch(
            open_path, json={**schedule, "scheduled_on": "2026-12-02"}, headers=auth
        )
        assert earlier.status_code == 200, earlier.text
        schedule_filter = {"scheduled_only": "true"}
        assert client.get(requests, params=schedule_filter, headers=reader).json() == [
            earlier.json(),
            moved.json(),
        ]
        assert client.get(
            requests, params={**schedule_filter, "limit": 1, "offset": 1}, headers=reader
        ).json() == [moved.json()]
        assert client.get(requests, params=schedule_filter, headers=other).json() == []
        assert client.get(
            requests,
            params={
                **schedule_filter,
                "scheduled_from": "2026-12-05",
                "scheduled_by": "2026-12-05",
            },
            headers=reader,
        ).json() == [moved.json()]
        assert client.get(
            requests, params={**schedule_filter, "scheduled_from": "2026-12-02"}, headers=reader
        ).json() == [earlier.json(), moved.json()]
        assert (
            client.get(
                requests,
                params={
                    **schedule_filter,
                    "scheduled_from": "2026-12-06",
                    "scheduled_by": "2026-12-05",
                },
                headers=reader,
            ).status_code
            == 422
        )
        assert (
            client.patch(preventive_detail + "/status", json=start, headers=auth).status_code == 200
        )
        assert (
            client.patch(preventive_detail + "/status", json=old_close, headers=auth).status_code
            == 200
        )
        assert client.get(requests, params=preventive_filter, headers=reader).json() == []
        assert client.get(requests, params=schedule_filter, headers=reader).json() == [
            earlier.json()
        ]
        assert (
            client.get(
                requests,
                params={"equipment_id": equipment_id, "maintenance_type": "preventive"},
                headers=reader,
            ).json()[0]["status"]
            == "repaired"
        )
        archive_path = equipment_path + "/archive"
        archive = {"archived": True}
        assert client.patch(archive_path, json=archive, headers=reader).status_code == 403
        assert client.patch(archive_path, json=archive, headers=other).status_code == 404
        archived = client.patch(archive_path, json=archive, headers=auth)
        assert archived.status_code == 200, archived.text
        assert archived.json()["archived_at"] is not None
        assert client.patch(archive_path, json=archive, headers=auth).json() == archived.json()
        equipment_list = root + "/equipment"
        assert client.get(equipment_list, params={"q": "Goods out"}, headers=reader).json() == []
        for state in ("archived", "all"):
            assert client.get(
                equipment_list, params={"q": "Goods out", "state": state}, headers=reader
            ).json() == [archived.json()]
        assert client.get(equipment_list, params={"state": "archived"}, headers=other).json() == []
        assert client.get(equipment_path, headers=reader).json() == archived.json()
        assert client.patch(equipment_path, json=edit, headers=auth).status_code == 409
        assert client.post(requests, json=request_body, headers=auth).status_code == 409
        assert client.post(requests, json=preventive, headers=auth).status_code == 409
        assert (
            client.post(requests, json=request_body, headers={**auth, **key}).json()["id"]
            == created.json()["id"]
        )
        assert (
            client.post(equipment_list, json=original, headers={**auth, **key}).json()
            == archived.json()
        )
        assert client.get(requests, params=schedule_filter, headers=reader).json() == [
            earlier.json()
        ]
        pending_status = requests + "/" + earlier.json()["id"] + "/status"
        assert client.patch(pending_status, json=start, headers=auth).status_code == 200
        assert client.patch(pending_status, json=old_close, headers=auth).status_code == 200
        restored = client.patch(archive_path, json={"archived": False}, headers=auth)
        assert restored.json() == updated.json()
        assert client.post(requests, json=preventive, headers=auth).status_code == 201
        cancellation = client.post(requests, json=preventive, headers=auth).json()
        cancel_path = f"{requests}/{cancellation['id']}/status"
        cancel = {"expected_status": "reported", "status": "cancelled", "expected_version": 1}
        assert client.patch(cancel_path, json=cancel, headers=reader).status_code == 403
        assert client.patch(cancel_path, json=cancel, headers=other).status_code == 404
        assert (
            client.patch(
                cancel_path, json={**cancel, "expected_version": 2}, headers=auth
            ).status_code
            == 409
        )
        cancelled = client.patch(cancel_path, json=cancel, headers=auth)
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "cancelled"
        assert client.patch(cancel_path, json=cancel, headers=auth).json() == cancelled.json()
        assert client.patch(cancel_path, json=start, headers=auth).status_code == 409
        assert cancellation["id"] not in [
            row["id"] for row in client.get(requests, params=schedule_filter, headers=reader).json()
        ]
        assert client.get(
            requests, params={"equipment_id": equipment_id, "status": "cancelled"}, headers=reader
        ).json() == [cancelled.json()]
    finally:
        client.aclose()
