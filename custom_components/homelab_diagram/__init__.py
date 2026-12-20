"""Homelab Diagram: the Homelab Diagram editor on a sidebar page, with its diagrams saved in Home Assistant.

- The editor (a static Blazor WebAssembly build of the fork cyrilknops/homelab-diagram) is served at
  /homelab_diagram/editor/. It holds no data: everyone can load these files, as on any web site.
- The sidebar page (frontend/panel.js) shows the editor in a frame and is its storage host
  (window.homelabDiagramHost): the editor's autosave goes over the websocket API into
  /config/homelab_diagram/<name>.homelab.json.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path

from aiohttp import web

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, EDITOR_URL, PANEL_ELEMENT, PANEL_URL_PATH, STORAGE_DIR, URL_BASE
from .store import DiagramStore
from . import websocket

HERE = Path(__file__).parent
EDITOR_DIR = HERE / "editor"
PANEL_JS = HERE / "frontend" / "panel.js"

mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("application/octet-stream", ".dat")
mimetypes.add_type("application/javascript", ".mjs")


class EditorView(HomeAssistantView):
    """The editor's files. The folder root and unknown paths answer with index.html (a single-page app)."""

    url = EDITOR_URL + "{path:.*}"
    name = "homelab_diagram:editor"
    requires_auth = False

    async def get(self, request: web.Request, path: str = "") -> web.StreamResponse:
        if not (EDITOR_DIR / "index.html").is_file():
            return web.Response(status=503, text="The Homelab Diagram editor files are missing: install a release of ha-homelab-diagram.")
        root = EDITOR_DIR.resolve()
        target = (root / path).resolve() if path else root / "index.html"
        if root not in target.parents and target != root / "index.html" or not target.is_file():
            target = root / "index.html"
        resp = web.FileResponse(target)
        resp.headers["Cache-Control"] = "no-cache"  # revalidate (304 when unchanged); a new release is seen at once
        return resp


class EditorRedirect(HomeAssistantView):
    url = EDITOR_URL.rstrip("/")
    name = "homelab_diagram:editor_root"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        raise web.HTTPFound(EDITOR_URL)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.setdefault(DOMAIN, {})
    store = DiagramStore(hass.config.path(STORAGE_DIR))
    await hass.async_add_executor_job(store.ensure)
    data["store"] = store
    if not data.get("http"):
        # routes can't be removed again, so they stay until Home Assistant restarts
        hass.http.register_view(EditorView())
        hass.http.register_view(EditorRedirect())
        await hass.http.async_register_static_paths([StaticPathConfig(f"{URL_BASE}/panel.js", str(PANEL_JS), False)])
        websocket.async_register(hass)
        data["http"] = True
    stamp = int(await hass.async_add_executor_job(lambda: PANEL_JS.stat().st_mtime))
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_ELEMENT,
        sidebar_title="Homelab",
        sidebar_icon="mdi:lan",
        module_url=f"{URL_BASE}/panel.js?v={stamp}",
        embed_iframe=False,
        require_admin=False,
        config={"editor_url": EDITOR_URL},
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    frontend.async_remove_panel(hass, PANEL_URL_PATH)
    hass.data.get(DOMAIN, {}).pop("store", None)
    return True
