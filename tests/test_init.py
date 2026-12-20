"""Setup, the editor files, the panel and the websocket API."""

import json

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.homelab_diagram import EDITOR_DIR
from custom_components.homelab_diagram.const import DOMAIN

PROJECT = json.dumps({"schemaVersion": 3, "meta": {"title": "Thuis"}, "nodes": [], "links": []})


async def _setup(hass: HomeAssistant):
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_websocket_flow(hass: HomeAssistant, hass_ws_client, hass_admin_user) -> None:
    await _setup(hass)
    assert "homelab-diagram" in hass.data["frontend_panels"]
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": f"{DOMAIN}/subscribe"})
    assert (await ws.receive_json())["success"]

    await ws.send_json({"id": 2, "type": f"{DOMAIN}/create", "content": PROJECT, "client_id": "a"})
    res = await ws.receive_json()
    assert res["success"] and res["result"]["name"] == "thuis"
    ev = await ws.receive_json()
    assert ev["event"]["action"] == "create" and ev["event"]["name"] == "thuis"

    await ws.send_json({"id": 3, "type": f"{DOMAIN}/load", "name": "thuis"})
    loaded = (await ws.receive_json())["result"]
    changed = json.dumps({**json.loads(PROJECT), "links": [{"id": "x"}]})
    await ws.send_json({"id": 4, "type": f"{DOMAIN}/save", "name": "thuis", "content": changed, "version": loaded["version"], "client_id": "a"})
    saved = await ws.receive_json()
    assert saved["success"]
    ev = await ws.receive_json()
    assert ev["event"] == {"action": "save", "name": "thuis", "version": saved["result"]["version"], "client_id": "a"}

    # a save made from the old version is refused
    await ws.send_json({"id": 5, "type": f"{DOMAIN}/save", "name": "thuis", "content": PROJECT, "version": loaded["version"]})
    res = await ws.receive_json()
    assert not res["success"] and res["error"]["code"] == "conflict"

    # saving what is already there (an editor that just loaded it) writes nothing and tells no one
    await ws.send_json({"id": 6, "type": f"{DOMAIN}/save", "name": "thuis", "content": changed, "version": loaded["version"], "client_id": "b"})
    res = await ws.receive_json()
    assert res["success"] and res["result"] == {"version": saved["result"]["version"], "changed": False}

    await ws.send_json({"id": 8, "type": f"{DOMAIN}/list"})
    res = (await ws.receive_json())["result"]
    assert res["admin"] is True and [d["name"] for d in res["diagrams"]] == ["thuis"]
    import os
    assert os.path.isfile(hass.config.path("homelab_diagram", "thuis.homelab.json"))


async def test_non_admin_can_view_but_not_save(hass: HomeAssistant, hass_ws_client, hass_admin_user, hass_read_only_access_token) -> None:
    await _setup(hass)
    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": f"{DOMAIN}/create", "content": PROJECT})
    res = await admin.receive_json()
    assert res["success"], res
    user = await hass_ws_client(hass, hass_read_only_access_token)
    await user.send_json({"id": 1, "type": f"{DOMAIN}/load", "name": "thuis"})
    assert (await user.receive_json())["success"]
    await user.send_json({"id": 2, "type": f"{DOMAIN}/save", "name": "thuis", "content": PROJECT})
    res = await user.receive_json()
    assert not res["success"] and res["error"]["code"] == "unauthorized"
    await user.send_json({"id": 3, "type": f"{DOMAIN}/list"})
    assert (await user.receive_json())["result"]["admin"] is False


async def test_editor_files_and_fallback(hass: HomeAssistant, hass_client_no_auth, tmp_path, monkeypatch) -> None:
    import custom_components.homelab_diagram as hd

    ed = tmp_path / "editor"
    (ed / "_framework").mkdir(parents=True)
    (ed / "index.html").write_text('<base href="/homelab_diagram/editor/" />index', encoding="utf-8")
    (ed / "_framework" / "dotnet.wasm").write_bytes(b"\0asm")
    monkeypatch.setattr(hd, "EDITOR_DIR", ed)
    await _setup(hass)
    client = await hass_client_no_auth()
    r = await client.get("/homelab_diagram/editor/")
    assert r.status == 200 and "index" in await r.text()
    r = await client.get("/homelab_diagram/editor/_framework/dotnet.wasm")
    assert r.status == 200 and r.headers["Content-Type"] == "application/wasm"
    r = await client.get("/homelab_diagram/editor/some/route")  # unknown path: the app
    assert "index" in await r.text()
    (tmp_path / "secret.txt").write_text("SECRET", encoding="utf-8")
    for p in ("/homelab_diagram/editor/../secret.txt", "/homelab_diagram/editor/%2e%2e/secret.txt", "/homelab_diagram/editor/..%2fsecret.txt"):
        r = await client.get(p)
        assert "SECRET" not in await r.text()
    r = await client.get("/homelab_diagram/editor", allow_redirects=False)
    assert r.status == 302
    r = await client.get("/homelab_diagram/panel.js")
    assert r.status == 200 and "homelab-diagram-panel" in await r.text()


async def test_config_flow(hass: HomeAssistant) -> None:
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert res["type"] == "form"
    res = await hass.config_entries.flow.async_configure(res["flow_id"], {})
    assert res["type"] == "create_entry"
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert res["type"] == "abort" and res["reason"] == "single_instance_allowed"
