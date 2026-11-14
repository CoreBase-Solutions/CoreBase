"""Serve the built browser client and its server-authoritative workspace scope."""

from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from corebase_core import PolicyService
from corebase_core.api.security import get_policy


class WorkspaceOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    modules: list[str]
    permissions: list[str]


def mount_frontend(app: FastAPI, directory: str) -> None:
    """The browser sees only effective grants, never raw role or tenant input."""

    @app.get("/api/v1/workspace", response_model=WorkspaceOut, tags=["workspace"])
    async def workspace(
        request: Request,
        policy: Annotated[PolicyService, Depends(get_policy)],
    ) -> WorkspaceOut:
        candidates = {
            "corebase.users.manage",
            "corebase.users.read",
            "corebase.roles.read",
            "corebase.roles.manage",
            "corebase.foundation.parties.read",
            "corebase.foundation.parties.manage",
            "corebase.foundation.units.manage",
            "corebase.tenancy.read",
            "corebase.tenancy.manage",
            "corebase.modules.read",
            "corebase.approvals.read",
            "corebase.approvals.request",
        }
        modules: list[str] = []
        for name in request.app.state.module_names:
            permitted = {
                key for key in policy.module_permissions.get(name, ()) if policy.check(key).allowed
            }
            candidates.update(permitted)
            if name in policy.active_modules and permitted:
                modules.append(name.removeprefix("corebase."))
        return WorkspaceOut(
            modules=modules,
            permissions=sorted(key for key in candidates if policy.check(key).allowed),
        )

    root = Path(directory).resolve()
    if not (root / "index.html").is_file():
        return  # API-only deployments remain valid without a Node build.
    assets = root / "assets"
    if assets.is_dir():
        app.mount("/app/assets", StaticFiles(directory=assets), name="web-assets")

    @app.get("/app", include_in_schema=False)
    async def browser_redirect() -> RedirectResponse:
        return RedirectResponse("/app/", status_code=307)

    @app.get("/app/{path:path}", include_in_schema=False)
    async def browser_client(path: str) -> FileResponse:
        # Only the known index file is served here. Client paths are never
        # interpreted as filesystem paths; asset traversal is handled by StaticFiles.
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-store"})


__all__ = ["mount_frontend"]
