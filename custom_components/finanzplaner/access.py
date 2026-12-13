"""Access to household data, independent of the public HA sensor states."""

from __future__ import annotations

from typing import Any

from .const import CONF_ALLOWED_USER_IDS, DOMAIN


def can_access(hass: Any, user: Any) -> bool:
    """Check the current options of the single loaded household on every request."""
    if user is None or not user.is_active or user.system_generated:
        return False
    entry_id = next(iter(hass.data.get(DOMAIN, {})), None)
    if entry_id is None:
        return False
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None:
        return False
    return user.is_admin or user.id in entry.options.get(CONF_ALLOWED_USER_IDS, ())
