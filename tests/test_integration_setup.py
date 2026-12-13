"""Regression coverage for non-blocking integration startup."""

import asyncio
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from custom_components import finanzplaner
from custom_components.finanzplaner.const import CONF_ALLOWED_USER_IDS, DOMAIN, PLATFORMS


class IntegrationSetupTests(unittest.IsolatedAsyncioTestCase):
    async def test_setup_reads_manifest_outside_event_loop_and_registers_panel(self):
        manifest_path = Path(finanzplaner.__file__).with_name("manifest.json")
        version = json.loads(manifest_path.read_text(encoding="utf-8"))["version"]
        read_text = Path.read_text
        manifest_reads = []

        def guarded_read_text(path, *args, **kwargs):
            if path == manifest_path:
                try:
                    asyncio.get_running_loop()
                except RuntimeError:
                    pass
                else:
                    self.fail("Startup reads the manifest on the event loop")
                manifest_reads.append(path)
            return read_text(path, *args, **kwargs)

        class FakeStore:
            def __init__(self, hass, household_name):
                self.async_load = AsyncMock()

        class FakeCoordinator:
            def __init__(self, hass, store):
                self.store = store
                self.async_config_entry_first_refresh = AsyncMock()

        panel_calls = []
        frontend = ModuleType("homeassistant.components.frontend")
        frontend.async_register_built_in_panel = lambda hass, **kwargs: panel_calls.append(kwargs)
        frontend.async_remove_panel = Mock()
        components = ModuleType("homeassistant.components")
        components.frontend = frontend
        http = ModuleType("homeassistant.components.http")
        http.StaticPathConfig = lambda url, path, cache_headers: SimpleNamespace(
            url_path=url, path=path, cache_headers=cache_headers
        )
        coordinator_module = ModuleType("custom_components.finanzplaner.coordinator")
        coordinator_module.FinanzplanerCoordinator = FakeCoordinator
        storage_module = ModuleType("custom_components.finanzplaner.storage")
        storage_module.FinanceStore = FakeStore
        services_module = ModuleType("custom_components.finanzplaner.services")
        services_module.async_setup_services = AsyncMock()
        services_module.async_unload_services = AsyncMock()
        modules = {
            "homeassistant": ModuleType("homeassistant"),
            "homeassistant.auth": SimpleNamespace(
                EVENT_USER_ADDED="user_added", EVENT_USER_UPDATED="user_updated"
            ),
            "homeassistant.components": components,
            "homeassistant.components.frontend": frontend,
            "homeassistant.components.http": http,
            "custom_components.finanzplaner.coordinator": coordinator_module,
            "custom_components.finanzplaner.storage": storage_module,
            "custom_components.finanzplaner.services": services_module,
        }
        hass = SimpleNamespace(
            data={DOMAIN: {}},
            bus=SimpleNamespace(async_listen=Mock()),
            async_add_executor_job=asyncio.to_thread,
            http=SimpleNamespace(async_register_static_paths=AsyncMock()),
            config_entries=SimpleNamespace(
                async_forward_entry_setups=AsyncMock(),
                async_unload_platforms=AsyncMock(side_effect=[False, True]),
            ),
        )
        entry = SimpleNamespace(
            entry_id="test-entry", data={}, options={},
            async_on_unload=Mock(), add_update_listener=Mock(),
        )

        with patch.dict(sys.modules, modules), patch.object(Path, "read_text", guarded_read_text):
            self.assertTrue(await finanzplaner.async_setup_entry(hass, entry))
            hass.config_entries.async_forward_entry_setups.assert_awaited_once_with(entry, PLATFORMS)
            coordinator = hass.data[DOMAIN][entry.entry_id]

            self.assertFalse(await finanzplaner.async_unload_entry(hass, entry))
            self.assertIs(hass.data[DOMAIN][entry.entry_id], coordinator)
            frontend.async_remove_panel.assert_not_called()
            services_module.async_unload_services.assert_not_awaited()

            self.assertTrue(await finanzplaner.async_unload_entry(hass, entry))
            self.assertNotIn(entry.entry_id, hass.data[DOMAIN])
            frontend.async_remove_panel.assert_called_once_with(hass, DOMAIN)
            services_module.async_unload_services.assert_awaited_once_with(hass)

            forward = hass.config_entries.async_forward_entry_setups
            forward.side_effect = RuntimeError("Platform setup failed")
            with self.assertRaisesRegex(RuntimeError, "Platform setup failed"):
                await finanzplaner.async_setup_entry(hass, entry)
            self.assertNotIn(entry.entry_id, hass.data[DOMAIN])
            self.assertEqual(frontend.async_remove_panel.call_count, 2)
            self.assertEqual(services_module.async_unload_services.await_count, 2)

            forward.side_effect = None
            self.assertTrue(await finanzplaner.async_setup_entry(hass, entry))
            self.assertIsNot(hass.data[DOMAIN][entry.entry_id], coordinator)
            update = entry.add_update_listener.call_args.args[0]
            entry.async_on_unload.assert_any_call(entry.add_update_listener.return_value)
            entry.async_on_unload.assert_any_call(hass.bus.async_listen.return_value)
            entry.options = {CONF_ALLOWED_USER_IDS: ["selected-user"]}
            await update(hass, entry)
            entry.options = {CONF_ALLOWED_USER_IDS: []}
            await update(hass, entry)

        self.assertEqual(manifest_reads, [manifest_path])
        hass.http.async_register_static_paths.assert_awaited_once()
        self.assertEqual([call["require_admin"] for call in panel_calls], [True, True, True, False, True])
        self.assertTrue(all(call["update"] for call in panel_calls[-2:]))
        self.assertNotIn("selected-user", json.dumps(panel_calls[-2]["config"]))
        self.assertNotEqual(
            panel_calls[-2]["config"]["access_revision"], panel_calls[-1]["config"]["access_revision"]
        )
        self.assertEqual(
            panel_calls[0]["config"]["_panel_custom"], panel_calls[-1]["config"]["_panel_custom"]
        )
        self.assertEqual(services_module.async_setup_services.await_count, 3)
        static_paths = hass.http.async_register_static_paths.call_args.args[0]
        self.assertEqual(static_paths[0].url_path, f"/api/finanzplaner/static/{version}")
        self.assertEqual(static_paths[0].path, str(manifest_path.parent / "frontend"))
        self.assertEqual(
            panel_calls[0]["config"]["_panel_custom"]["module_url"],
            f"/api/finanzplaner/static/{version}/panel.js",
        )
