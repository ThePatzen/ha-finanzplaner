"""Synchronize the HA sidebar independently of the server-side access check."""

from __future__ import annotations

import logging
from typing import Any

from .access import can_access
from .const import CONF_ALLOWED_USER_IDS, DOMAIN, PANEL_URL

_LOGGER = logging.getLogger(__name__)
_AUTO_HIDDEN = "finanzplaner_auto_hidden"


def _sidebar_update(sidebar: Any, allowed: bool) -> dict[str, Any] | None:
    """Only undo a hide made by this integration, preserving personal choices."""
    if not isinstance(sidebar, dict):
        return None
    hidden = sidebar.get("hiddenPanels", [])
    if not isinstance(hidden, list):
        return None
    if allowed:
        if sidebar.get(_AUTO_HIDDEN) is not True:
            return None
        updated = dict(sidebar)
        del updated[_AUTO_HIDDEN]
        updated["hiddenPanels"] = [panel for panel in hidden if panel != PANEL_URL]
        return updated
    if PANEL_URL in hidden:
        return None
    return {**sidebar, "hiddenPanels": [*hidden, PANEL_URL], _AUTO_HIDDEN: True}


async def async_sync_sidebar(hass: Any, entry: Any, *, user_id: str | None = None) -> None:
    """Use HA's per-user frontend store where sidebar subscriptions are supported."""
    try:
        from homeassistant.components.frontend.storage import UserStore, async_user_store
    except ImportError:
        # Older frontends (including HA 2024.7) keep sidebar choices in the browser.
        return

    if not hasattr(UserStore, "async_set_item"):
        return
    users = (
        [await hass.auth.async_get_user(user_id)]
        if user_id is not None
        else await hass.auth.async_get_users()
    )
    for user in users:
        if user is None or user.system_generated or not user.is_active:
            continue
        if not user.is_admin and not entry.options.get(CONF_ALLOWED_USER_IDS):
            # HA already filters the entire panel in administrator-only mode.
            continue
        try:
            store = await async_user_store(hass, user.id)
            if entry.entry_id not in hass.data.get(DOMAIN, {}):
                return
            update = _sidebar_update(store.data.get("sidebar", {}), can_access(hass, user))
            if update is not None:
                await store.async_set_item("sidebar", update)
        except Exception:
            # One broken preference must not prevent panel or sensor setup.
            _LOGGER.warning("Could not synchronize a Finanzplaner sidebar entry", exc_info=True)


async def async_setup_sidebar(hass: Any, entry: Any) -> None:
    """Follow new accounts, role changes and reactivations for this entry."""
    from homeassistant.auth import EVENT_USER_ADDED, EVENT_USER_UPDATED

    async def user_changed(event: Any) -> None:
        await async_sync_sidebar(hass, entry, user_id=event.data["user_id"])

    for event_type in (EVENT_USER_ADDED, EVENT_USER_UPDATED):
        entry.async_on_unload(hass.bus.async_listen(event_type, user_changed))
    await async_sync_sidebar(hass, entry)
