"""Follow Up: independent local verification for Home Assistant automations."""

from __future__ import annotations

import logging
from pathlib import Path

import probatio
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import callback

from .const import DOMAIN, MODULE_URL, PANEL
from .runtime import FollowUpManager

LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry):
    if not hass.data.get(f"{DOMAIN}_registered"):
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    "/follow_up/frontend", str(Path(__file__).parent / "frontend"), False
                )
            ]
        )
        for command in (ws_get, ws_propose, ws_save, ws_delete, ws_cancel, ws_inspect):
            websocket_api.async_register_command(hass, command)
        hass.data[f"{DOMAIN}_registered"] = True
    manager = FollowUpManager(hass, entry)
    hass.data[DOMAIN] = manager
    frontend.add_extra_js_url(hass, MODULE_URL)
    frontend.async_register_built_in_panel(
        hass,
        "custom",
        sidebar_title="Follow Up",
        sidebar_icon="mdi:check-decagram-outline",
        frontend_url_path=PANEL,
        require_admin=True,
        config={
            "_panel_custom": {
                "name": "follow-up-panel",
                "module_url": MODULE_URL,
                "embed_iframe": False,
                "trust_external": False,
            }
        },
    )
    await manager.start()
    return True


async def async_unload_entry(hass, entry):
    if manager := hass.data.pop(DOMAIN, None):
        await manager.close()
    frontend.async_remove_panel(hass, PANEL)
    frontend.remove_extra_js_url(hass, MODULE_URL)
    return True


def _manager(hass):
    if not (manager := hass.data.get(DOMAIN)):
        raise ValueError("integration_not_loaded")
    return manager


@websocket_api.websocket_command({probatio.Required("type"): "follow_up/get"})
@websocket_api.require_admin
@callback
def ws_get(hass, connection, msg):
    connection.send_result(msg["id"], _manager(hass).snapshot())


@websocket_api.websocket_command(
    {probatio.Required("type"): "follow_up/propose", probatio.Required("entity_id"): str}
)
@websocket_api.require_admin
@callback
def ws_propose(hass, connection, msg):
    try:
        connection.send_result(msg["id"], _manager(hass).proposal(msg["entity_id"]))
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_request", str(err))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "follow_up/save",
        probatio.Required("entity_id"): str,
        probatio.Required("plan"): dict,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_save(hass, connection, msg):
    try:
        await _manager(hass).save_plan(msg["entity_id"], msg["plan"])
        connection.send_result(msg["id"], {"saved": True})
    except Exception as err:
        # Do not expose configuration, rendered templates or secrets in error responses.
        code = str(err) if isinstance(err, ValueError) else "invalid_configuration"
        LOGGER.warning("Follow Up save rejected (%s, %s)", type(err).__name__, code)
        connection.send_error(msg["id"], "invalid_configuration", code)


@websocket_api.websocket_command(
    {probatio.Required("type"): "follow_up/delete", probatio.Required("entity_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete(hass, connection, msg):
    await _manager(hass).delete_plan(msg["entity_id"])
    connection.send_result(msg["id"], {"deleted": True})


@websocket_api.websocket_command(
    {probatio.Required("type"): "follow_up/cancel", probatio.Required("entity_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_cancel(hass, connection, msg):
    manager = _manager(hass)
    await manager.cancel(msg["entity_id"], "user_cancelled")
    await manager.store.async_save(manager.data)
    connection.send_result(msg["id"], {"cancelled": True})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "follow_up/inspect",
        probatio.Required("entity_id"): str,
        probatio.Required("plan"): dict,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_inspect(hass, connection, msg):
    """Evaluate conditions without running any recovery actions."""
    try:
        manager = _manager(hass)
        plan = await manager.validate_plan(msg["entity_id"], msg["plan"])
        results = []
        for checkpoint in plan["checkpoints"]:
            guards = await manager.compile_conditions(checkpoint.get("guards", []))
            checks = await manager.compile_conditions(checkpoint.get("checks", []))
            results.append({"id": checkpoint["id"], "guards": guards({}), "checks": checks({})})
        connection.send_result(msg["id"], results)
    except Exception:
        connection.send_error(msg["id"], "invalid_configuration", "invalid_configuration")
