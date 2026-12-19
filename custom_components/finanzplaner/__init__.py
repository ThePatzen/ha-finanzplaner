"""Home Assistant entry point for Finanzplaner."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from .const import (
    CONF_ALLOWED_USER_IDS,
    CONF_HOUSEHOLD_NAME,
    DEFAULT_HOUSEHOLD_NAME,
    DOMAIN,
    PLATFORMS,
    panel_static_path,
)
from .sidebar import async_setup_sidebar, async_sync_sidebar

# Keep the finance modules importable without installing Home Assistant.
try:
    from homeassistant.helpers import config_validation as cv
except ModuleNotFoundError as err:
    if err.name != "homeassistant":
        raise
    cv = None

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN) if cv is not None else None
_STATIC_URL_KEY = f"{DOMAIN}_static_url"


def _integration_version() -> str:
    """Read the release version used to isolate frontend module caches."""

    manifest_path = Path(__file__).with_name("manifest.json")
    return json.loads(manifest_path.read_text(encoding="utf-8"))["version"]


async def async_setup(hass: Any, config: dict[str, Any]) -> bool:
    """Register the API views once; setup itself is completed by the config entry."""

    from .http import (
        AccountsView,
        AccountView,
        ApplyRulesView,
        BookingAllocationsView,
        PredictionView,
        AssistLogView,
        BookingAssistView,
        BookingDetailsView,
        BookingDeleteView,
        BookingExportView,
        BookingHistoryView,
        BookingTargetRepairView,
        CatalogEntriesView,
        CatalogEntryView,
        CatalogsView,
        BookingAssignmentView,
        BookingUnresolveView,
        ExcelConfirmView,
        ExcelPreviewView,
        FeedProfilePurchaseView,
        FeedProfileView,
        FeedProfilesView,
        ImportView,
        ImportHistoryView,
        OverviewBreakdownView,
        OverviewView,
        PetView,
        PetsView,
        PlanningView,
        PlanItemView,
        PlanItemsView,
        PersonsView,
        RuleExportView,
        RuleFromBookingView,
        RuleImportView,
        RuleSuggestionsView,
        RuleView,
        ReportView,
        RulesView,
        ResolvedBookingsView,
        UnresolvedBookingsView,
    )

    hass.data.setdefault(DOMAIN, {})
    hass.http.register_view(OverviewView)
    hass.http.register_view(OverviewBreakdownView)
    hass.http.register_view(PlanningView)
    hass.http.register_view(PlanItemsView)
    hass.http.register_view(PlanItemView)
    hass.http.register_view(PersonsView)
    hass.http.register_view(AccountsView)
    hass.http.register_view(AccountView)
    hass.http.register_view(PetsView)
    hass.http.register_view(PetView)
    hass.http.register_view(FeedProfilesView)
    hass.http.register_view(FeedProfileView)
    hass.http.register_view(FeedProfilePurchaseView)
    hass.http.register_view(CatalogsView)
    hass.http.register_view(CatalogEntriesView)
    hass.http.register_view(CatalogEntryView)
    hass.http.register_view(RulesView)
    hass.http.register_view(RuleExportView)
    hass.http.register_view(RuleImportView)
    hass.http.register_view(RuleSuggestionsView)
    hass.http.register_view(RuleView)
    hass.http.register_view(RuleFromBookingView)
    hass.http.register_view(UnresolvedBookingsView)
    hass.http.register_view(ResolvedBookingsView)
    hass.http.register_view(ApplyRulesView)
    hass.http.register_view(BookingDetailsView)
    hass.http.register_view(BookingAssignmentView)
    hass.http.register_view(BookingAllocationsView)
    hass.http.register_view(BookingDeleteView)
    hass.http.register_view(BookingExportView)
    hass.http.register_view(BookingHistoryView)
    hass.http.register_view(PredictionView)
    hass.http.register_view(AssistLogView)
    hass.http.register_view(BookingAssistView)
    hass.http.register_view(BookingTargetRepairView)
    hass.http.register_view(BookingUnresolveView)
    hass.http.register_view(ImportView)
    hass.http.register_view(ImportHistoryView)
    hass.http.register_view(ReportView)
    hass.http.register_view(ExcelPreviewView)
    hass.http.register_view(ExcelConfirmView)
    return True


async def async_setup_entry(hass: Any, entry: Any) -> bool:
    """Load the local store, coordinator, sensors and native panel."""

    from homeassistant.components.http import StaticPathConfig

    from .coordinator import FinanzplanerCoordinator
    from .storage import FinanceStore
    from .services import async_setup_services

    household_name = entry.data.get(CONF_HOUSEHOLD_NAME, DEFAULT_HOUSEHOLD_NAME)
    store = FinanceStore(hass, household_name)
    await store.async_load()
    coordinator = FinanzplanerCoordinator(hass, store)
    await coordinator.async_config_entry_first_refresh()

    # HTTP routes live for the lifetime of the HA instance, panels for one entry.
    if _STATIC_URL_KEY not in hass.data:
        static_dir = Path(__file__).parent / "frontend"
        version = await hass.async_add_executor_job(_integration_version)
        static_url = panel_static_path(version)
        await hass.http.async_register_static_paths(
            [StaticPathConfig(static_url, str(static_dir), False)]
        )
        hass.data[_STATIC_URL_KEY] = static_url
    _register_panel(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_async_update_panel))
    hass.data[DOMAIN][entry.entry_id] = coordinator
    try:
        await async_setup_sidebar(hass, entry)
        await async_setup_services(hass, entry.entry_id)
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        await _async_cleanup_entry(hass, entry)
        raise
    return True


def _register_panel(hass: Any, entry: Any, *, update: bool = False) -> None:
    """Hide the sidebar entry from regular users in administrator-only mode."""
    from homeassistant.components import frontend

    static_url = hass.data[_STATIC_URL_KEY]
    frontend.async_register_built_in_panel(
        hass,
        component_name="custom",
        sidebar_title="Finanzplaner",
        sidebar_icon="mdi:chart-timeline-variant",
        frontend_url_path=DOMAIN,
        require_admin=not entry.options.get(CONF_ALLOWED_USER_IDS),
        update=update,
        config={
            "access_revision": uuid4().hex,
            "_panel_custom": {
                "name": "finanzplaner-panel",
                "module_url": f"{static_url}/panel.js",
                "embed_iframe": False,
            }
        },
    )


async def _async_update_panel(hass: Any, entry: Any) -> None:
    """Prompt open panels to recheck access without reloading sensors."""
    await async_sync_sidebar(hass, entry)
    _register_panel(hass, entry, update=True)


async def _async_cleanup_entry(hass: Any, entry: Any) -> None:
    """Release entry resources after a failed setup or successful unload."""

    from homeassistant.components import frontend

    from .services import async_unload_services

    frontend.async_remove_panel(hass, DOMAIN)
    await async_unload_services(hass)
    hass.data[DOMAIN].pop(entry.entry_id, None)


async def async_unload_entry(hass: Any, entry: Any) -> bool:
    """Unload the coordinator and platform entities."""

    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await _async_cleanup_entry(hass, entry)
    return unloaded
