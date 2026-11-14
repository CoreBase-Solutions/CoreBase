"""Deployment composition, outside the platform and business layers.

Only explicitly selected, first-party modules are imported. Every business
module works with the shared foundation; no sibling module is required.
"""

from collections.abc import Sequence

from fastapi import APIRouter, Depends, FastAPI

from corebase_business_foundation import foundation_routers
from corebase_core.api.app import create_app
from corebase_core.api.module_access import require_module_enabled
from corebase_core.settings import get_settings

from .email import SMTPPasswordRecovery, recovery_configured
from .frontend import mount_frontend

MODULE_NAMES = (
    "crm",
    "sales",
    "purchase",
    "inventory",
    "helpdesk",
    "accounting",
    "projects",
    "maintenance",
    "fleet",
)


def _router(name: str) -> APIRouter:
    # Static imports are intentional: configuration never executes arbitrary code.
    if name == "crm":
        from corebase_crm import router_crm

        return router_crm
    if name == "projects":
        from corebase_projects import router_projects

        return router_projects
    if name == "maintenance":
        from corebase_maintenance.api import router_maintenance

        return router_maintenance
    if name == "fleet":
        from corebase_fleet.api import router_fleet

        return router_fleet
    if name == "sales":
        from corebase_sales import router_sales

        return router_sales
    if name == "purchase":
        from corebase_purchase import router_purchase

        return router_purchase
    if name == "inventory":
        from corebase_inventory import router_inventory

        return router_inventory
    if name == "helpdesk":
        from corebase_helpdesk import router_helpdesk

        return router_helpdesk
    if name == "accounting":
        from corebase_accounting_core import router_accounting

        return router_accounting
    raise ValueError(f"Unknown business module: {name}")


def create_application(modules: Sequence[str] | None = None) -> FastAPI:
    """Compose the foundation and selected modules, with tenant lifecycle gates.

    Selection controls deployment availability, never user authorization or
    payment entitlement. An empty selection is a foundation-only deployment.
    """
    selected = tuple(get_settings().modules if modules is None else modules)
    unknown = set(selected) - set(MODULE_NAMES)
    if unknown:
        raise ValueError(f"Unknown business modules: {', '.join(sorted(unknown))}")
    if len(selected) != len(set(selected)):
        raise ValueError("Business modules must not be repeated")
    app = create_app(extra_routers=foundation_routers())
    settings = get_settings()
    if recovery_configured(settings):
        app.state.password_recovery = SMTPPasswordRecovery(settings)
        app.state.password_recovery_az = SMTPPasswordRecovery(settings, language="az")
    app.title = "CoreBase"
    app.state.module_names = tuple(f"corebase.{name}" for name in selected)
    if "projects" in selected:
        from .project_references import DeploymentProjectReferences

        app.state.project_references = DeploymentProjectReferences(selected)
    for name in selected:
        app.include_router(
            _router(name),
            prefix="/api/v1",
            dependencies=[Depends(require_module_enabled(f"corebase.{name}"))],
        )
    if {"purchase", "inventory"}.issubset(selected):
        from .purchase_inventory import router_purchase_inventory

        app.include_router(router_purchase_inventory, prefix="/api/v1")
    if {"sales", "inventory"}.issubset(selected):
        from .sales_inventory import router_sales_inventory

        app.include_router(router_sales_inventory, prefix="/api/v1")
    mount_frontend(app, get_settings().web_client_dir)
    return app


__all__ = ["MODULE_NAMES", "create_application"]
