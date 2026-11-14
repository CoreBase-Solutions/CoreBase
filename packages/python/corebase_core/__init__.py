"""CoreBase Platform Core — Phase 1 (ARCHITECTURE.md §30 Phase 1; ADR-0017/0018).

Reusable platform primitives: tenancy, identity, sessions, RBAC/PolicyService,
AuditService, module lifecycle, events/outbox, jobs, approvals, storage,
settings/feature flags. The core stays small and generic (§6.4): no business
domain logic, no industry/country logic, no commercial logic.
"""

from typing import TYPE_CHECKING, Any

from .native_paths import grant_native_owner_access
from .pagination import DEFAULT_LIMIT, MAX_LIMIT

if TYPE_CHECKING:
    from .api.pagination import Page
    from .api.security import (
        SecurityContext,
        get_policy,
        get_security_context,
        require_permission,
    )
from .approvals import ApprovalError, ApprovalRequest, ApprovalsService
from .audit import AuditService, verify_chain
from .bootstrap import authenticate, provision_tenant
from .db import (
    get_session_factory,
    is_unique_violation,
    maintenance_session,
    tenant_session,
)
from .db_base import Base
from .endpoint_security import (
    EndpointSecurityError,
    forbidden_address,
    inspect_endpoint,
    parse_endpoint,
)
from .events import enqueue_outbox
from .feature_settings import SettingsService
from .identity import (
    Role,
    RolePermission,
    Session,
    User,
    UserRole,
    hash_password,
    new_session_token,
    session_expiry,
    verify_password,
)
from .integration_vault import VaultError, VaultKeyError, get_secret, put_secret, vault_key_bytes
from .jobs import Job, TaskQueue
from .modules import LifecycleError, ModuleRegistry
from .policy import PolicyDecision, PolicyService
from .settings import Settings, get_settings
from .storage import LocalStorage, StorageError
from .tenancy import Branch, Company, Organization, Tenant
from .webhooks import WebhookError, WebhookNotFoundError, WebhookService

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "ApprovalError",
    "ApprovalRequest",
    "ApprovalsService",
    "AuditService",
    "Base",
    "Branch",
    "Company",
    "EndpointSecurityError",
    "Job",
    "LifecycleError",
    "LocalStorage",
    "ModuleRegistry",
    "Organization",
    "Page",
    "PolicyDecision",
    "PolicyService",
    "Role",
    "RolePermission",
    "SecurityContext",
    "Session",
    "Settings",
    "SettingsService",
    "StorageError",
    "TaskQueue",
    "Tenant",
    "User",
    "UserRole",
    "VaultError",
    "VaultKeyError",
    "WebhookError",
    "WebhookNotFoundError",
    "WebhookService",
    "authenticate",
    "enqueue_outbox",
    "forbidden_address",
    "get_policy",
    "get_secret",
    "get_security_context",
    "get_session_factory",
    "get_settings",
    "grant_native_owner_access",
    "hash_password",
    "inspect_endpoint",
    "is_unique_violation",
    "maintenance_session",
    "new_session_token",
    "parse_endpoint",
    "provision_tenant",
    "put_secret",
    "require_permission",
    "session_expiry",
    "tenant_session",
    "vault_key_bytes",
    "verify_chain",
    "verify_password",
]


def __getattr__(name: str) -> Any:
    """Load HTTP adapters only when explicitly requested by a deployment."""
    if name == "Page":
        from .api import pagination

        return getattr(pagination, name)
    if name in ("SecurityContext", "get_policy", "get_security_context", "require_permission"):
        from .api import security

        return getattr(security, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
