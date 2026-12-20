"""Websocket API of Homelab Diagram: list, load, save, create, rename, delete, subscribe.

Everyone who can use Home Assistant may list, load and subscribe (view). Only admins may change diagrams.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send

from .const import DOMAIN, SIGNAL_CHANGED
from .store import DiagramError, DiagramStore, parse_project, slug


def _store(hass: HomeAssistant) -> DiagramStore:
    return hass.data[DOMAIN]["store"]


async def _run(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict, job, *args) -> Any:
    try:
        return await hass.async_add_executor_job(job, *args)
    except DiagramError as err:
        connection.send_error(msg["id"], err.code, str(err))
        return None


def _changed(hass: HomeAssistant, **data: Any) -> None:
    async_dispatcher_send(hass, SIGNAL_CHANGED, data)


@callback
def async_register(hass: HomeAssistant) -> None:
    for cmd in (ws_list, ws_load, ws_save, ws_create, ws_rename, ws_delete, ws_subscribe):
        websocket_api.async_register_command(hass, cmd)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/list"})
@websocket_api.async_response
async def ws_list(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    items = await _run(hass, connection, msg, _store(hass).list)
    if items is not None:
        connection.send_result(msg["id"], {"diagrams": [d.as_dict() for d in items], "admin": connection.user.is_admin})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/load", vol.Required("name"): str})
@websocket_api.async_response
async def ws_load(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    res = await _run(hass, connection, msg, _store(hass).load, msg["name"])
    if res is not None:
        connection.send_result(msg["id"], {"name": msg["name"], "content": res[0], "version": res[1]})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/save",
        vol.Required("name"): str,
        vol.Required("content"): str,
        vol.Optional("version"): vol.Any(str, None),
        vol.Optional("client_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    res = await _run(hass, connection, msg, _store(hass).save, msg["name"], msg["content"], msg.get("version"))
    if res is not None:
        version, changed = res
        connection.send_result(msg["id"], {"version": version, "changed": changed})
        if changed:  # an unchanged save tells no one: other screens have nothing to load
            _changed(hass, action="save", name=msg["name"], version=version, client_id=msg.get("client_id"))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/create",
        vol.Optional("name"): str,
        vol.Optional("title"): str,
        vol.Optional("content"): str,
        vol.Optional("client_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_create(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    title = msg.get("title")
    if not title and msg.get("content"):
        try:
            title = (parse_project(msg["content"]).get("meta") or {}).get("title")
        except DiagramError as err:
            connection.send_error(msg["id"], err.code, str(err))
            return
    name = msg.get("name") or slug(title or "diagram")
    version = await _run(hass, connection, msg, _store(hass).create, name, msg.get("content"), title)
    if version is not None:
        connection.send_result(msg["id"], {"name": name, "version": version})
        _changed(hass, action="create", name=name, version=version, client_id=msg.get("client_id"))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/rename", vol.Required("name"): str, vol.Required("new_name"): str, vol.Optional("client_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_rename(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    if await _run(hass, connection, msg, _store(hass).rename, msg["name"], msg["new_name"]) is None:
        return
    connection.send_result(msg["id"], {"name": msg["new_name"]})
    _changed(hass, action="rename", name=msg["name"], new_name=msg["new_name"], client_id=msg.get("client_id"))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/delete", vol.Required("name"): str, vol.Optional("client_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    moved = await _run(hass, connection, msg, _store(hass).delete, msg["name"])
    if moved is not None:
        connection.send_result(msg["id"], {"trash": moved})
        _changed(hass, action="delete", name=msg["name"], client_id=msg.get("client_id"))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Events for every change: {action, name, version, new_name, client_id}."""

    @callback
    def forward(data: dict) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], data))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_CHANGED, forward)
    connection.send_result(msg["id"])
