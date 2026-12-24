"""The GridDispatch sidebar panel: static files and panel registration."""

from __future__ import annotations

import hashlib
from pathlib import Path

from homeassistant.core import HomeAssistant

from .const import DOMAIN

PANEL_URL = "griddispatch"
PANEL_ELEMENT = "griddispatch-panel"
STATIC_URL = "/griddispatch_static"
FRONTEND_DIR = Path(__file__).parent / "frontend"
_DATA = f"{DOMAIN}_panel"


def _version() -> str:
    """Hash of the frontend files, part of the URL so browsers load new code."""
    digest = hashlib.sha1()
    for path in sorted(FRONTEND_DIR.glob("*.js")):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


async def async_register_panel(hass: HomeAssistant) -> None:
    """Serve the frontend and add the panel to the sidebar (once per run)."""
    if "frontend" not in hass.config.components or getattr(hass, "http", None) is None:
        return  # tests and minimal setups without the frontend
    from homeassistant.components import frontend, panel_custom
    from homeassistant.components.http import StaticPathConfig

    state = hass.data.setdefault(_DATA, {})
    if "base" not in state:
        version = await hass.async_add_executor_job(_version)
        base = f"{STATIC_URL}/{version}"
        await hass.http.async_register_static_paths(
            [StaticPathConfig(base, str(FRONTEND_DIR), cache_headers=False)]
        )
        state["base"] = base
    if PANEL_URL in hass.data.get(frontend.DATA_PANELS, {}):
        return
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name=PANEL_ELEMENT,
        frontend_url_path=PANEL_URL,
        module_url=f"{state['base']}/griddispatch-panel.js",
        sidebar_title="GridDispatch",
        sidebar_icon="mdi:solar-power-variant-outline",
        require_admin=False,
        config={},
    )


def async_remove_panel(hass: HomeAssistant) -> None:
    if "frontend" not in hass.config.components:
        return
    from homeassistant.components import frontend

    frontend.async_remove_panel(hass, PANEL_URL)
