"""Config flow for the Finanzplaner integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_ALLOWED_USER_IDS,
    CONF_HOUSEHOLD_NAME,
    CONF_RULE_AGENT,
    DEFAULT_HOUSEHOLD_NAME,
    DOMAIN,
)


class FinanzplanerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up one local household workspace."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        return FinanzplanerOptionsFlow(config_entry)

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=user_input[CONF_HOUSEHOLD_NAME],
                data=user_input,
            )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_HOUSEHOLD_NAME,
                        default=DEFAULT_HOUSEHOLD_NAME,
                    ): str,
                }
            ),
        )


class FinanzplanerOptionsFlow(config_entries.OptionsFlow):
    """Configure household access and the optional Assist agent."""

    def __init__(self, entry: config_entries.ConfigEntry) -> None:
        self._entry = entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        users = [
            user for user in await self.hass.auth.async_get_users()
            if user.is_active and not user.system_generated and not user.is_admin
        ]
        available = {user.id for user in users}
        if user_input is not None:
            selected = user_input.get(CONF_ALLOWED_USER_IDS, [])
            if not set(selected).issubset(available):
                return self.async_abort(reason="users_changed")
            options = {**self._entry.options, CONF_ALLOWED_USER_IDS: selected}
            options.pop(CONF_RULE_AGENT, None)
            if agent := user_input.get(CONF_RULE_AGENT):
                options[CONF_RULE_AGENT] = agent
            return self.async_create_entry(title="", data=options)

        choices = [
            selector.SelectOptionDict(value=user.id, label=f"{user.name or 'HA'} ({user.id[:8]})")
            for user in sorted(users, key=lambda user: (user.name or "").casefold())
        ]
        current = self._entry.options.get(CONF_ALLOWED_USER_IDS, ())
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Optional(
                    CONF_RULE_AGENT,
                    description={"suggested_value": self._entry.options.get(CONF_RULE_AGENT)},
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="conversation")),
                vol.Optional(
                    CONF_ALLOWED_USER_IDS,
                    description={"suggested_value": [uid for uid in current if uid in available]},
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=choices, multiple=True, mode=selector.SelectSelectorMode.LIST,
                    )
                ),
            }),
        )
