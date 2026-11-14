"""Independent Projects workflows, tenancy, retries, conflicts and optional bridges."""

from uuid import uuid4

import pytest

from pg_test_harness import PG_BIN
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import _client, activate

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="native PostgreSQL is required")


@pytest.fixture(scope="module")
def projects_env(api_env):
    a, b = provision_account("projectsa"), provision_account("projectsb")
    client = _client(["projects"])
    ta = login_token(client, a.slug, a.admin_email, a.admin_password)
    tb = login_token(client, b.slug, b.admin_email, b.admin_password)
    activate(client, ta, "projects")
    activate(client, tb, "projects")
    return client, a, b, {"Authorization": f"Bearer {ta}"}, {"Authorization": f"Bearer {tb}"}


def create(client, path, body, auth):
    result = client.post(
        "/api/v1/projects" + path, json=body, headers={**auth, "Idempotency-Key": str(uuid4())}
    )
    assert result.status_code == 201, result.text
    return result.json()


def test_complete_workflow_and_optimistic_edits(projects_env):
    client, _a, _b, auth, _other = projects_env
    me = client.get("/api/v1/auth/me", headers=auth).json()["user_id"]
    project = create(
        client, "/projects", {"name": "Launch %_ workspace", "owner_user_id": me}, auth
    )
    payload = {
        "project_id": project["id"],
        "title": "Prepare %_ rollout",
        "assignee_user_id": me,
        "due_date": "2020-01-01",
    }
    key = {**auth, "Idempotency-Key": str(uuid4())}
    task = client.post("/api/v1/projects/tasks", json=payload, headers=key).json()
    assert (
        client.post("/api/v1/projects/tasks", json=payload, headers=key).json()["id"] == task["id"]
    )
    assert (
        client.post(
            "/api/v1/projects/tasks", json={**payload, "title": "Changed"}, headers=key
        ).status_code
        == 409
    )
    found = client.get(
        "/api/v1/projects/tasks", params={"q": "%_", "mine": True, "overdue": True}, headers=auth
    )
    assert found.status_code == 200, found.text
    assert task["id"] in {row["id"] for row in found.json()}
    changed = client.patch(
        f"/api/v1/projects/tasks/{task['id']}",
        json={"version": task["version"], "status": "in_progress"},
        headers=auth,
    )
    assert changed.status_code == 200, changed.text
    assert (
        client.patch(
            f"/api/v1/projects/tasks/{task['id']}",
            json={"version": task["version"], "status": "done"},
            headers=auth,
        ).status_code
        == 409
    )
    project_done = {"version": project["version"], "status": "completed"}
    assert (
        client.patch(
            f"/api/v1/projects/projects/{project['id']}", json=project_done, headers=auth
        ).status_code
        == 409
    )
    comment = client.post(
        f"/api/v1/projects/tasks/{task['id']}/comments",
        json={"body": "Rollout reviewed."},
        headers=auth,
    )
    assert comment.status_code == 201, comment.text
    assert comment.json()["body"] == "Rollout reviewed."
    done = client.patch(
        f"/api/v1/projects/tasks/{task['id']}",
        json={
            "version": changed.json()["version"],
            "status": "done",
            "assignee_user_id": None,
            "due_date": None,
        },
        headers=auth,
    )
    assert done.status_code == 200, done.text
    assert done.json()["assignee_user_id"] is None and done.json()["due_date"] is None
    completed = client.patch(
        f"/api/v1/projects/projects/{project['id']}", json=project_done, headers=auth
    )
    assert completed.status_code == 200, completed.text
    assert (
        client.post("/api/v1/projects/tasks", json=payload, headers=key).json()["id"] == task["id"]
    )
    assert (
        client.post(
            "/api/v1/projects/tasks", json={**payload, "title": "New task"}, headers=auth
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/v1/projects/tasks/{task['id']}",
            json={"version": done.json()["version"], "status": "todo"},
            headers=auth,
        ).status_code
        == 409
    )
    reopened = client.patch(
        f"/api/v1/projects/projects/{project['id']}",
        json={"version": completed.json()["version"], "status": "active"},
        headers=auth,
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["owner_user_id"] == me


def test_tenant_boundaries_assignment_and_read_only_roles(projects_env):
    client, a, _b, auth, other = projects_env
    foreign_user = client.get("/api/v1/auth/me", headers=other).json()["user_id"]
    project = create(client, "/projects", {"name": "Tenant proof"}, auth)
    task = create(client, "/tasks", {"project_id": project["id"], "title": "Isolated task"}, auth)
    for kind, record in (("projects", project), ("tasks", task)):
        assert (
            client.get(f"/api/v1/projects/{kind}/{record['id']}", headers=other).status_code == 404
        )
    assert (
        client.post(
            "/api/v1/projects/tasks",
            json={"project_id": project["id"], "title": "Foreign parent"},
            headers=other,
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/projects/tasks",
            json={
                "project_id": project["id"],
                "title": "Foreign assignment",
                "assignee_user_id": foreign_user,
            },
            headers=auth,
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/projects/projects",
            json={"name": "Foreign owner", "owner_user_id": foreign_user},
            headers=auth,
        ).status_code
        == 409
    )
    email, password = f"{uuid4()}@example.test", str(uuid4())
    seed_user(
        a.tenant_id,
        email=email,
        password=password,
        display_name="Project viewer",
        permissions=("corebase.projects.project.read",),
    )
    reader = {"Authorization": f"Bearer {login_token(client, a.slug, email, password)}"}
    assert client.get("/api/v1/projects/projects", headers=reader).status_code == 200
    assert client.get("/api/v1/projects/tasks", headers=reader).status_code == 403
    assert client.get("/api/v1/projects/assignees", headers=reader).status_code == 403
    assert client.get("/api/v1/projects/summary", headers=reader).json()["open_tasks"] is None
    assert (
        client.post(
            "/api/v1/projects/projects", json={"name": "Not allowed"}, headers=reader
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/projects/tasks/{task['id']}/links",
            json={"kind": "deal", "reference_id": str(uuid4())},
            headers=auth,
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/projects/tasks/{task['id']}/links", headers=auth).json() == []


def test_optional_links_respect_source_permissions_and_disabling(api_env):
    tenant = provision_account("projectlinks")
    client = _client(["projects", "crm", "helpdesk"])
    token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
    auth = {"Authorization": f"Bearer {token}"}
    for name in ("projects", "crm", "helpdesk"):
        activate(client, token, name)
    party = client.post(
        "/api/v1/foundation/parties",
        json={"name": "Linked customer", "party_kind": "organization"},
        headers=auth,
    ).json()
    deal = client.post(
        "/api/v1/crm/deals", json={"title": "Linked deal", "party_id": party["id"]}, headers=auth
    ).json()
    project = create(
        client, "/projects", {"name": "Linked project", "customer_party_id": party["id"]}, auth
    )
    task = create(client, "/tasks", {"project_id": project["id"], "title": "Follow up"}, auth)
    path = f"/api/v1/projects/tasks/{task['id']}/links"
    linked = client.post(path, json={"kind": "deal", "reference_id": deal["id"]}, headers=auth)
    assert linked.status_code == 200, linked.text
    assert linked.json()["title"] == "Linked deal"
    assert linked.json()["url"].endswith(f"?record={deal['id']}")
    assert len(client.get(path, headers=auth).json()) == 1
    assert (
        client.post(
            "/api/v1/modules/disable", json={"module": "corebase.crm"}, headers=auth
        ).status_code
        == 200
    )
    assert client.get(path, headers=auth).json() == []
    assert client.get("/api/v1/projects/tasks", headers=auth).status_code == 200
    assert (
        client.post(
            path, json={"kind": "deal", "reference_id": deal["id"]}, headers=auth
        ).status_code
        == 403
    )
