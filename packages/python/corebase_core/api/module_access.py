"""Tenant lifecycle gates for business HTTP routes.

Deployment availability, tenant activation, consent and user permissions are
separate checks. No wildcard role can bypass tenant activation.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException

from ..policy import PolicyService
from .security import get_policy


def require_module_enabled(name: str) -> Callable[..., Awaitable[None]]:
    """Check current tenant state on each request; never cache across tenants."""

    async def check(
        policy: Annotated[PolicyService, Depends(get_policy)],
    ) -> None:
        if name not in policy.active_modules:
            raise HTTPException(status_code=403, detail="This module is not active")

    return check
