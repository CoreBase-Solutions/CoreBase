"""Plugin SDK v1 manifest for the Education vertical module."""

from __future__ import annotations

from fastapi import FastAPI

from corebase.connectors.education_invoicing import (
    education_exports_router,
    education_invoicing_router,
)
from corebase.core.plugins import CoreBasePlugin, register_plugin
from corebase.modules.education import EDUCATION_PERMISSIONS
from corebase.modules.education.router import education_router


def _on_mount_education(app: FastAPI, enabled: set[str]) -> None:
    app.include_router(education_exports_router)
    if "invoicing" in enabled:
        app.include_router(education_invoicing_router)


EDUCATION_PLUGIN = CoreBasePlugin(
    key="education",
    name="CoreBase Education (Academy & Study Abroad)",
    version="1.0.0",
    permissions=EDUCATION_PERMISSIONS,
    routers=(education_router,),
    on_mount=_on_mount_education,
)


def register_education_plugin() -> CoreBasePlugin:
    register_plugin(EDUCATION_PLUGIN)
    return EDUCATION_PLUGIN
