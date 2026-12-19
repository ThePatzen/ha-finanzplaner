"""Coordinator for locally persisted finance data."""

from __future__ import annotations

from datetime import date
from datetime import timedelta
import logging
from typing import Any

from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .assist_log import AssistLog
from .const import DOMAIN
from .core import overview_values
from .planning import warnings
from .importers.excel_template import ExcelImportPreview
from .storage import FinanceStore

_LOGGER = logging.getLogger(__name__)


class FinanzplanerCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Expose one consistent snapshot to sensors and the panel API."""

    def __init__(self, hass: Any, store: FinanceStore) -> None:
        self.store = store
        self.assist_log = AssistLog(Store(hass, 1, f"{DOMAIN}.assist_log", private=True))
        self.pending_excel_previews: dict[str, ExcelImportPreview] = {}
        super().__init__(
            hass,
            logger=_LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=15),
        )

    async def _async_update_data(self) -> dict[str, Any]:
        data = await self.store.async_load()
        # Keep the derived values in the coordinator snapshot so sensors and
        # API consumers use the same calculation without persisting a cache.
        today = date.today()
        overview = overview_values(data, today.strftime("%Y-%m"), today=today)
        return {**data, "overview": overview, "warnings": warnings(data, today, overview)}

    async def async_refresh_data(self) -> None:
        await self.async_request_refresh()
