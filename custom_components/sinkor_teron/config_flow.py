"""Config flow for Invital Sinkor Teron."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import callback

from .const import DEFAULT_NAME, DEFAULT_PORT, DOMAIN
from .protocol import SinkorTeronClient, SinkorTeronError


class SinkorTeronConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> SinkorTeronOptionsFlow:
        """Return the options flow."""
        return SinkorTeronOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input.get(CONF_PORT, DEFAULT_PORT)
            await self.async_set_unique_id(f"{host}:{port}")
            self._abort_if_unique_id_configured()
            try:
                await SinkorTeronClient(host, port).async_get_state()
            except SinkorTeronError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=user_input.get(CONF_NAME) or DEFAULT_NAME,
                    data={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_NAME: user_input.get(CONF_NAME) or DEFAULT_NAME,
                    },
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, "")): str,
                vol.Required(CONF_PORT, default=(user_input or {}).get(CONF_PORT, DEFAULT_PORT)): int,
                vol.Required(CONF_NAME, default=(user_input or {}).get(CONF_NAME, DEFAULT_NAME)): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)


class SinkorTeronOptionsFlow(OptionsFlow):
    """Allow changing the lamp IP address and port."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self.config_entry
        current_host = entry.options.get(CONF_HOST, entry.data.get(CONF_HOST, ""))
        current_port = entry.options.get(CONF_PORT, entry.data.get(CONF_PORT, DEFAULT_PORT))

        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            port = int(user_input.get(CONF_PORT, DEFAULT_PORT))
            try:
                await SinkorTeronClient(host, port).async_get_state()
            except SinkorTeronError:
                errors["base"] = "cannot_connect"
                current_host, current_port = host, port
            else:
                if host != entry.data.get(CONF_HOST) or port != entry.data.get(CONF_PORT, DEFAULT_PORT):
                    self.hass.config_entries.async_update_entry(
                        entry, data={**entry.data, CONF_HOST: host, CONF_PORT: port}
                    )
                return self.async_create_entry(title="", data={})

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=current_host): str,
                vol.Required(CONF_PORT, default=current_port): int,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
