"""Storage tenant isolation & path-traversal safety (§58).

``LocalStorage`` methods are ``async`` (the port serves remote drivers too);
these hermetic tests drive them with plain ``asyncio.run`` — no database, no
harness, fully portable.
"""

import asyncio
from uuid import uuid4

import pytest

from corebase_contracts import Actor
from corebase_core.policy import PolicyService
from corebase_core.storage import LocalStorage, StorageError


def _policy_with_storage(*, allowed: bool) -> PolicyService:
    perms = ("corebase.storage.objects.manage",) if allowed else ()
    return PolicyService(
        actor=Actor(type="user", id="u1"),
        tenant_id=uuid4(),
        permissions=frozenset(perms),
    )


def _run(coro):
    return asyncio.run(coro)


class TestTenantScoping:
    def test_objects_live_under_tenant_directory(self, tmp_path):
        storage = LocalStorage(tmp_path)
        tenant = uuid4()
        oid = _run(
            storage.put(
                tenant_id=tenant, content=b"payload", policy=_policy_with_storage(allowed=True)
            )
        )
        path = storage._object_path(tenant, oid)
        assert path.is_file()
        assert path.parent == (tmp_path / str(tenant)).resolve()

    def test_other_tenant_cannot_read_object(self, tmp_path):
        storage = LocalStorage(tmp_path)
        tenant_a, tenant_b = uuid4(), uuid4()
        oid = _run(
            storage.put(
                tenant_id=tenant_a, content=b"secret", policy=_policy_with_storage(allowed=True)
            )
        )
        with pytest.raises(StorageError):
            _run(
                storage.get(
                    tenant_id=tenant_b, object_id=oid, policy=_policy_with_storage(allowed=True)
                )
            )

    def test_path_traversal_object_ids_rejected(self, tmp_path):
        storage = LocalStorage(tmp_path)
        tenant = uuid4()
        policy = _policy_with_storage(allowed=True)
        for evil in ("../../etc/passwd", "..%2f..%2f", "abc/def", "x\\y", "", ".", ".."):
            with pytest.raises(StorageError):
                _run(storage.get(tenant_id=tenant, object_id=evil, policy=policy))
            with pytest.raises(StorageError):
                _run(storage.delete(tenant_id=tenant, object_id=evil, policy=policy))

    def test_roundtrip_and_delete(self, tmp_path):
        storage = LocalStorage(tmp_path)
        tenant = uuid4()
        policy = _policy_with_storage(allowed=True)
        oid = _run(storage.put(tenant_id=tenant, content=b"roundtrip", policy=policy))
        assert _run(storage.get(tenant_id=tenant, object_id=oid, policy=policy)) == b"roundtrip"
        _run(storage.delete(tenant_id=tenant, object_id=oid, policy=policy))
        with pytest.raises(StorageError):
            _run(storage.get(tenant_id=tenant, object_id=oid, policy=policy))


class TestAuthorization:
    def test_policy_service_gates_every_operation(self, tmp_path):
        storage = LocalStorage(tmp_path)
        tenant = uuid4()
        denied = _policy_with_storage(allowed=False)
        with pytest.raises(PermissionError):
            _run(storage.put(tenant_id=tenant, content=b"x", policy=denied))
        with pytest.raises(PermissionError):
            _run(storage.get(tenant_id=tenant, object_id=str(uuid4()), policy=denied))
        with pytest.raises(PermissionError):
            _run(storage.delete(tenant_id=tenant, object_id=str(uuid4()), policy=denied))
