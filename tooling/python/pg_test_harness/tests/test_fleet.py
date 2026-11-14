from uuid import uuid4

import pytest

from pg_test_harness import PG_BIN
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import _client, activate

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def test_fleet_vehicle_and_odometer_permissions():
    client = _client(["fleet"])
    try:

        def account(label):
            owner = provision_account(label)
            token = login_token(client, owner.slug, owner.admin_email, owner.admin_password)
            activate(client, token, "fleet")
            return owner, {"Authorization": f"Bearer {token}"}

        owner, auth = account("fleet")
        _, other = account("fleet-other")
        root = "/api/v1/fleet/vehicles"
        body = {"name": "Delivery van", "plate": " 10-ab-123 "}
        created = client.post(root, json=body, headers=auth)
        assert created.status_code == 201, created.text
        assert created.json()["plate"] == "10-AB-123"
        assert created.json()["driver"] == ""
        assert client.post(root, json=body, headers=auth).status_code == 409
        assert client.post(root, json=body, headers=other).status_code == 201
        vehicle = root + "/" + created.json()["id"]
        path = vehicle + "/odometer"
        assert client.get(path, headers=other).status_code == 404
        assert client.post(path, json={"kilometers": 1}, headers=other).status_code == 404
        key = {"Idempotency-Key": str(uuid4())}
        first = client.post(path, json={"kilometers": 0}, headers={**auth, **key})
        assert first.status_code == 201, first.text
        assert client.post(path, json={"kilometers": 45}, headers=auth).status_code == 201
        assert (
            client.post(path, json={"kilometers": 0}, headers={**auth, **key}).json()
            == first.json()
        )
        assert (
            client.post(path, json={"kilometers": 50}, headers={**auth, **key}).status_code == 409
        )
        assert client.post(path, json={"kilometers": 12}, headers=auth).status_code == 409
        assert client.post(path, json={"kilometers": 46.1}, headers=auth).status_code == 422
        assert client.get(vehicle, headers=auth).json()["kilometers"] == 45
        assert (
            client.get(root, params={"q": "ab-123"}, headers=auth).json()[0]["id"]
            == created.json()["id"]
        )

        email, password = "reader@fleet.example", "fleet-reader-password"
        seed_user(
            owner.tenant_id,
            email=email,
            password=password,
            display_name="Reader",
            permissions=("corebase.fleet.read",),
        )
        token = login_token(client, owner.slug, email, password)
        reader = {"Authorization": f"Bearer {token}"}
        assert client.get(path, params={"limit": 1}, headers=reader).json()[0]["kilometers"] == 45
        assert client.get(path, params={"limit": 1, "offset": 1}, headers=reader).json() == [
            first.json()
        ]
        assert client.post(path, json={"kilometers": 50}, headers=reader).status_code == 403
        service_path = vehicle + "/services"
        service = {"serviced_on": "2026-10-02", "description": "Oil change", "notes": "New filter"}
        assert client.post(service_path, json=service, headers=reader).status_code == 403
        assert client.get(service_path, headers=other).status_code == 404
        assert client.post(service_path, json=service, headers=other).status_code == 404
        saved = client.post(service_path, json=service, headers={**auth, **key})
        assert saved.status_code == 201, saved.text
        assert (
            client.post(service_path, json=service, headers={**auth, **key}).json() == saved.json()
        )
        assert (
            client.post(
                service_path, json={**service, "description": "Inspection"}, headers={**auth, **key}
            ).status_code
            == 409
        )
        earlier = client.post(
            service_path, json={**service, "serviced_on": "2026-09-25"}, headers=auth
        )
        assert earlier.status_code == 201
        assert (
            client.post(
                service_path, json={**service, "serviced_on": "2026-02-30"}, headers=auth
            ).status_code
            == 422
        )
        assert client.get(service_path, params={"limit": 1}, headers=reader).json() == [
            saved.json()
        ]
        assert client.get(
            service_path, params={"limit": 1, "offset": 1}, headers=reader
        ).json() == [earlier.json()]
        exact = {"q": " FILTER ", "date_from": "2026-09-25", "date_to": "2026-09-25", "limit": 1}
        assert client.get(service_path, params=exact, headers=reader).json() == [earlier.json()]
        assert client.get(service_path, params={**exact, "offset": 1}, headers=reader).json() == []
        assert client.get(service_path, params={"q": "%"}, headers=reader).json() == []
        assert client.get(service_path, params={"q": " OIL CH "}, headers=reader).json() == [
            saved.json(),
            earlier.json(),
        ]
        assert (
            client.get(
                service_path,
                params={"date_from": "2026-10-03", "date_to": "2026-10-02"},
                headers=reader,
            ).status_code
            == 422
        )
        assert client.get(vehicle, headers=auth).json()["kilometers"] == 45
        archive_path = vehicle + "/archive"
        assert (
            client.patch(archive_path, json={"archived": True}, headers=reader).status_code == 403
        )
        assert client.patch(archive_path, json={"archived": True}, headers=other).status_code == 404
        archived = client.patch(archive_path, json={"archived": True}, headers=auth)
        assert archived.status_code == 200, archived.text
        assert archived.json()["archived_at"]
        assert (
            client.patch(archive_path, json={"archived": True}, headers=auth).json()
            == archived.json()
        )
        assert client.get(root, headers=reader).json() == []
        for state in ("archived", "all"):
            assert client.get(root, params={"state": state}, headers=reader).json() == [
                archived.json()
            ]
        assert (
            client.get(root, params={"state": "archived", "q": "missing"}, headers=reader).json()
            == []
        )
        assert client.get(path, headers=reader).json()[0]["kilometers"] == 45
        assert client.get(service_path, headers=reader).json()[0] == saved.json()
        assert client.post(path, json={"kilometers": 60}, headers=auth).status_code == 409
        assert client.post(service_path, json=service, headers=auth).status_code == 409
        assert (
            client.post(path, json={"kilometers": 0}, headers={**auth, **key}).json()
            == first.json()
        )
        assert (
            client.post(service_path, json=service, headers={**auth, **key}).json() == saved.json()
        )
        restored = client.patch(archive_path, json={"archived": False}, headers=auth)
        assert restored.status_code == 200 and restored.json()["archived_at"] is None
        assert client.post(path, json={"kilometers": 60}, headers=auth).status_code == 201
        fleet_services = "/api/v1/fleet/services"
        other_vehicle = client.get(root, headers=other).json()[0]
        assert (
            client.post(
                f"{root}/{other_vehicle['id']}/services",
                json={**service, "serviced_on": "2026-11-01"},
                headers=other,
            ).status_code
            == 201
        )
        visible = client.get(fleet_services, params={"q": "AB-123", "limit": 1}, headers=reader)
        assert visible.status_code == 200, visible.text
        assert visible.json() == [
            {
                **saved.json(),
                "vehicle_name": "Delivery van",
                "plate": "10-AB-123",
                "archived_at": None,
            }
        ]
        assert (
            client.get(fleet_services, params={"date_from": "2026-11-01"}, headers=reader).json()
            == []
        )
        assert client.patch(archive_path, json={"archived": True}, headers=auth).status_code == 200
        archived_services = client.get(fleet_services, params={"limit": 1}, headers=reader).json()
        assert archived_services[0]["archived_at"]
        edit = {
            "expected_name": "Delivery van",
            "expected_plate": "10-AB-123",
            "name": "Service van",
            "plate": " 10-cd-456 ",
        }
        assert client.patch(vehicle, json=edit, headers=reader).status_code == 403
        assert client.patch(vehicle, json=edit, headers=other).status_code == 404
        assert client.patch(vehicle, json=edit, headers=auth).status_code == 409
        assert client.patch(archive_path, json={"archived": False}, headers=auth).status_code == 200
        duplicate = client.post(
            root, json={"name": "Spare van", "plate": "10-CD-456"}, headers=auth
        )
        assert duplicate.status_code == 201
        assert client.patch(vehicle, json=edit, headers=auth).status_code == 409
        edit["plate"] = " 10-ef-789 "
        updated = client.patch(vehicle, json=edit, headers=auth)
        assert updated.status_code == 200, updated.text
        assert updated.json()["plate"] == "10-EF-789"
        assert updated.json()["kilometers"] == 60
        assert client.patch(vehicle, json=edit, headers=auth).json() == updated.json()
        assert (
            client.patch(vehicle, json={**edit, "name": "Stale"}, headers=auth).status_code == 409
        )
        assert client.get(root, params={"q": "service van"}, headers=reader).json() == [
            updated.json()
        ]
        history = client.get(fleet_services, params={"q": "10-EF-789", "limit": 1}, headers=reader)
        assert history.json()[0] == {
            **saved.json(),
            "vehicle_name": "Service van",
            "plate": "10-EF-789",
            "archived_at": None,
        }
        identity = {
            "expected_name": "Service van",
            "name": "Service van",
            "expected_plate": "10-EF-789",
            "plate": "10-EF-789",
        }
        assign = {**identity, "driver": "  Aylin Məmmədova  ", "expected_driver": ""}
        assert client.patch(vehicle, json=assign, headers=reader).status_code == 403
        assert client.patch(vehicle, json=assign, headers=other).status_code == 404
        assigned = client.patch(vehicle, json=assign, headers=auth)
        assert assigned.status_code == 200, assigned.text
        assert assigned.json() == {**updated.json(), "driver": "Aylin Məmmədova"}
        assert client.patch(vehicle, json=assign, headers=auth).json() == assigned.json()
        assert client.get(root, params={"q": "aylin"}, headers=reader).json() == [assigned.json()]
        assert client.get(root, params={"q": "aylin"}, headers=other).json() == []
        assert (
            client.patch(vehicle, json={**assign, "driver": "Samir"}, headers=auth).status_code
            == 409
        )
        legacy = client.patch(vehicle, json={**identity, "name": "Dispatch van"}, headers=auth)
        assert legacy.status_code == 200
        assert legacy.json()["driver"] == "Aylin Məmmədova"
        clear = {
            **identity,
            "name": "Dispatch van",
            "expected_name": "Dispatch van",
            "driver": "",
            "expected_driver": "Aylin Məmmədova",
        }
        cleared = client.patch(vehicle, json=clear, headers=auth)
        assert cleared.status_code == 200 and cleared.json()["driver"] == ""
        assert client.get(root, params={"q": "aylin"}, headers=reader).json() == []
        plan = {
            "name": "Dispatch van",
            "expected_name": "Dispatch van",
            "plate": "10-EF-789",
            "expected_plate": "10-EF-789",
            "next_service_on": "2026-12-03",
            "expected_next_service_on": None,
        }
        assert client.patch(vehicle, json=plan, headers=reader).status_code == 403
        assert client.patch(vehicle, json=plan, headers=other).status_code == 404
        planned = client.patch(vehicle, json=plan, headers=auth)
        assert planned.status_code == 200, planned.text
        assert planned.json()["next_service_on"] == "2026-12-03"
        assert client.patch(vehicle, json=plan, headers=auth).json() == planned.json()
        assert (
            client.patch(
                vehicle, json={**plan, "next_service_on": "2026-12-04"}, headers=auth
            ).status_code
            == 409
        )
        assert client.get(root, params={"service_by": "2026-12-02"}, headers=reader).json() == []
        assert client.get(root, params={"service_by": "2026-12-03"}, headers=reader).json() == [
            planned.json()
        ]
        older_client = {key: value for key, value in plan.items() if "next_service_on" not in key}
        renamed = client.patch(vehicle, json={**older_client, "name": "Route van"}, headers=auth)
        assert renamed.status_code == 200 and renamed.json()["next_service_on"] == "2026-12-03"
        cleared_plan = {
            **plan,
            "name": "Route van",
            "expected_name": "Route van",
            "next_service_on": None,
            "expected_next_service_on": "2026-12-03",
        }
        rescheduled = client.patch(vehicle, json=cleared_plan, headers=auth)
        assert rescheduled.status_code == 200 and rescheduled.json()["next_service_on"] is None
        assert client.get(root, params={"service_by": "2026-12-03"}, headers=reader).json() == []
        provided = {
            **service,
            "provider": "  Caspian Garage  ",
            "kilometers": 0,
            "cost": "0",
            "currency": "AZN",
        }
        provider_key = {"Idempotency-Key": str(uuid4())}
        provider_headers = {**auth, **provider_key}
        assert client.post(service_path, json=provided, headers=reader).status_code == 403
        logged = client.post(service_path, json=provided, headers=provider_headers)
        assert logged.status_code == 201, logged.text
        assert logged.json()["provider"] == "Caspian Garage"
        assert logged.json()["kilometers"] == 0
        assert saved.json()["kilometers"] is None
        assert saved.json()["cost"] is None and saved.json()["currency"] is None
        assert logged.json()["cost"] == "0.00" and logged.json()["currency"] == "AZN"
        for invalid in (
            {"currency": None},
            {"cost": None},
            {"cost": "-1"},
            {"cost": "0.001"},
            {"currency": "azn"},
        ):
            assert (
                client.post(service_path, json={**provided, **invalid}, headers=auth).status_code
                == 422
            )
        assert (
            client.post(
                service_path, json={**provided, "cost": "85.50"}, headers=provider_headers
            ).status_code
            == 409
        )
        assert client.get(vehicle, headers=reader).json()["kilometers"] == 60
        assert (
            client.post(
                service_path, json={**provided, "kilometers": "12"}, headers=auth
            ).status_code
            == 422
        )
        assert (
            client.post(service_path, json=provided, headers=provider_headers).json()
            == logged.json()
        )
        assert (
            client.post(
                service_path,
                json={**provided, "provider": "Another garage"},
                headers=provider_headers,
            ).status_code
            == 409
        )
        for endpoint in (service_path, fleet_services):
            assert [
                (row["id"], row["kilometers"], row["cost"], row["currency"])
                for row in client.get(endpoint, params={"q": "caspian"}, headers=reader).json()
            ] == [(logged.json()["id"], 0, "0.00", "AZN")]
        assert client.get(fleet_services, params={"q": "caspian"}, headers=other).json() == []
    finally:
        client.aclose()
