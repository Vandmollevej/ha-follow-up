"""Install and configure Follow Up in Devices & services."""

from __future__ import annotations

import probatio
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import DEFAULTS, DOMAIN
from .runtime import validate_settings


def settings_schema(settings):
    fields = {}
    for key, low, high in (
        ("interval", 5, 86400),
        ("attempts", 1, 1000),
        ("retention_days", 1, 365),
        ("settle_seconds", 1, 300),
    ):
        fields[probatio.Required(key, default=settings[key])] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=low, max=high, step=1, mode=selector.NumberSelectorMode.BOX
            )
        )
    for key in ("notify", "stop_on_manual", "watch_triggers"):
        fields[probatio.Required(key, default=settings[key])] = selector.BooleanSelector()
    fields[probatio.Optional("notify_action", default=settings.get("notify_action", ""))] = (
        selector.TextSelector()
    )
    return probatio.Schema(fields)


class FollowUpConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """One local integration with any number of watched automations."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors = {}
        if user_input is not None:
            try:
                settings = validate_settings(user_input)
            except ValueError:
                errors["base"] = "invalid_settings"
            else:
                return self.async_create_entry(title="Follow Up", data={}, options=settings)
        return self.async_show_form(
            step_id="user",
            data_schema=settings_schema({**DEFAULTS, **(user_input or {})}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return FollowUpOptionsFlow()


class FollowUpOptionsFlow(config_entries.OptionsFlowWithReload):
    """Global defaults; individual follow-ups can override them."""

    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                settings = validate_settings(user_input)
            except ValueError:
                errors["base"] = "invalid_settings"
            else:
                return self.async_create_entry(data=settings)
        return self.async_show_form(
            step_id="init",
            data_schema=settings_schema(
                {**DEFAULTS, **self.config_entry.options, **(user_input or {})}
            ),
            errors=errors,
        )
