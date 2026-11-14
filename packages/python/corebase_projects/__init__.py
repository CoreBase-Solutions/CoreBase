"""Independent Projects module; optional links resolve in the outer composition."""

from typing import TYPE_CHECKING, Any

from .manifest import PROJECTS_MANIFEST, PROJECTS_MODULE_NAME, PROJECTS_PERMISSIONS
from .ports import ProjectReferences, RelatedRecord

if TYPE_CHECKING:
    from .api import router_projects

__all__ = [
    "PROJECTS_MANIFEST",
    "PROJECTS_MODULE_NAME",
    "PROJECTS_PERMISSIONS",
    "ProjectReferences",
    "RelatedRecord",
    "router_projects",
]


def __getattr__(name: str) -> Any:
    if name == "router_projects":
        from .api import router_projects

        return router_projects
    raise AttributeError(name)
