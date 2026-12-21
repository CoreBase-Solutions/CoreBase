"""CoreBase Plugin SDK v1 — formal interface for vertical & third-party modules.

Keeps ``core/`` 100% domain-neutral while giving vertical plugins (such as
``education`` and future clinic/HoReCa/logistics packages) a single contract
for declaring permissions, routers, and mount hooks.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import APIRouter, FastAPI


@dataclass(frozen=True, slots=True)
class CoreBasePlugin:
    key: str
    name: str
    version: str
    permissions: tuple[str, ...] = field(default_factory=tuple)
    routers: tuple[APIRouter, ...] = field(default_factory=tuple)
    on_mount: Callable[[FastAPI, set[str]], None] | None = None


_PLUGINS: dict[str, CoreBasePlugin] = {}


def register_plugin(plugin: CoreBasePlugin) -> None:
    """Register a plugin manifest by unique module key."""
    _PLUGINS[plugin.key] = plugin


def get_plugin(key: str) -> CoreBasePlugin | None:
    return _PLUGINS.get(key)


def list_plugins() -> list[CoreBasePlugin]:
    return sorted(_PLUGINS.values(), key=lambda p: p.key)


def mount_registered_plugins(app: FastAPI, enabled_modules: set[str]) -> None:
    """Mount routers and run mount hooks for every registered plugin in ``enabled_modules``."""
    for plugin in list_plugins():
        if plugin.key not in enabled_modules:
            continue
        for router in plugin.routers:
            app.include_router(router)
        if plugin.on_mount is not None:
            plugin.on_mount(app, enabled_modules)
