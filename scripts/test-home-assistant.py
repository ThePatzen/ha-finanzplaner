"""Exercise Finanzplaner in an isolated Home Assistant instance on loopback."""

import asyncio
import json
from importlib.util import find_spec
from pathlib import Path
import re
import shutil
import socket
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import aiohttp
from homeassistant import bootstrap, core, loader, runner
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.components import frontend
from homeassistant.components.frontend import storage as frontend_storage
from homeassistant.exceptions import Unauthorized
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import __version__
from homeassistant.helpers import entity_registry

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "finanzplaner"
COMPONENT = Path("custom_components") / DOMAIN
MANIFEST = json.loads((ROOT / COMPONENT / "manifest.json").read_text(encoding="utf-8"))


def check_marketplace(config_dir: Path) -> None:
    """Run the pinned Marketplace parser against the local package without GitHub."""
    from homeassistant.components.marketplace.repositories.base import (
        RepositoryManifest,
        valid_integration_categories,
    )
    from homeassistant.components.marketplace.repositories.integration import (
        IntegrationRepository,
        _check_loadable_manifest,
    )

    repository = IntegrationRepository(
        SimpleNamespace(core=SimpleNamespace(config_path=str(config_dir))),
        "ThePatzen/ha-finanzplaner",
    )
    repository.repository_manifest = RepositoryManifest.from_dict(
        json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    )
    root = config_dir / "custom_components"
    tree = [root, *root.rglob("*")]
    repository.tree = [
        SimpleNamespace(path=p.relative_to(config_dir).as_posix(), type="tree" if p.is_dir() else "blob")
        for p in tree
    ]
    repository.treefiles = [item.path for item in repository.tree]
    assert repository.try_resolve_content()
    assert repository.content.path.remote == COMPONENT.as_posix()
    repository._use_integration_manifest(MANIFEST)
    assert repository.data.domain == DOMAIN and repository.data.config_flow
    assert valid_integration_categories(MANIFEST["categories"]) == ["finance"]
    _check_loadable_manifest(Path(repository.localpath), DOMAIN)
    assert not repository.validate.errors, repository.validate.errors
    print("Marketplace recognized the Finanzplaner package and category.")


def panel_exists(hass: core.HomeAssistant) -> bool:
    if hasattr(frontend, "async_panel_exists"):
        return frontend.async_panel_exists(hass, DOMAIN)
    return DOMAIN in hass.data[frontend.DATA_PANELS]


async def check_sidebar_events(hass):
    """Check user creation and promotion without an options save."""
    user = await hass.auth.async_create_user("New", group_ids=[GROUP_ID_USER])
    await hass.async_block_till_done()
    store = await frontend_storage.async_user_store(hass, user.id)
    assert DOMAIN in store.data["sidebar"]["hiddenPanels"]
    await hass.auth.async_update_user(user, group_ids=[GROUP_ID_ADMIN])
    await hass.async_block_till_done()
    assert DOMAIN not in store.data["sidebar"]["hiddenPanels"]
    await hass.auth.async_update_user(user, group_ids=[GROUP_ID_USER])
    await hass.async_block_till_done()
    assert DOMAIN in store.data["sidebar"]["hiddenPanels"]
    await hass.auth.async_remove_user(user)
    print("Sidebar updates, notifications, user creation and role changes passed.")


async def check_access(hass, entry, session, api):
    """Exercise real HA authentication, option changes and every finance route."""
    async def create_login(name, group):
        user = await hass.auth.async_create_user(name, group_ids=[group])
        refresh = await hass.auth.async_create_refresh_token(user, client_id="http://localhost/")
        token = hass.auth.async_create_access_token(refresh)
        return user.id, {"Authorization": f"Bearer {token}"}

    async def check_overview(headers, expected):
        async with session.get(f"{api}/overview", headers=headers) as response:
            assert response.status == expected, (response.status, expected)

    async def configure(selected, mode="disabled"):
        options = hass.config_entries.options
        flow = await options.async_init(entry.entry_id)
        schema = flow["data_schema"].schema
        assert "rule_agent" in schema
        assert "booking_assist_web" in schema
        assert schema["booking_assist_mode"].config["options"] == ["disabled", "manual", "automatic"]
        selector = schema["allowed_user_ids"]
        assert {o["value"] for o in selector.config["options"]} == {member_id, other_id}
        field = next(key for key in schema if key == "allowed_user_ids")
        assert field.description["suggested_value"] == entry.options.get("allowed_user_ids", [])
        submitted = {"allowed_user_ids": selected, "rule_agent": "conversation.test"} if selected else {}
        if mode != "disabled":
            submitted["booking_assist_mode"] = mode
            submitted["booking_assist_web"] = True
        result = await options.async_configure(flow["flow_id"], user_input=submitted)
        assert result["type"] == "create_entry", result["type"]
        await hass.async_block_till_done()
        assert entry.options["allowed_user_ids"] == selected
        assert entry.options.get("rule_agent") == submitted.get("rule_agent")
        assert entry.options.get("booking_assist_mode") == mode
        assert entry.options["booking_assist_web"] is (mode == "automatic")

    admin_id, admin = await create_login("Admin", GROUP_ID_ADMIN)
    member_id, member = await create_login("Alex", GROUP_ID_USER)
    other_id, other = await create_login("Alex", GROUP_ID_USER)
    await check_overview(admin, 200)
    await check_overview(member, 403)
    options = hass.config_entries.options
    flow = await options.async_init(entry.entry_id)
    invalid = await options.async_configure(flow["flow_id"], user_input={"booking_assist_mode": "automatic"})
    assert invalid["errors"]["rule_agent"] == "agent_required"
    options.async_abort(flow["flow_id"])
    await hass.async_block_till_done()
    account_sidebar = hasattr(frontend_storage, "UserStore")
    if account_sidebar:
        preferences = {"panelOrder": ["energy", "map"], "hiddenPanels": ["history"]}
        other_store = await frontend_storage.async_user_store(hass, other_id)
        await other_store.async_set_item("sidebar", preferences)
        notifications = []
        unsubscribe = other_store.async_subscribe("sidebar", lambda: notifications.append(True))
    await configure([member_id])
    if account_sidebar:
        assert notifications == [True]
        assert other_store.data["sidebar"]["panelOrder"] == preferences["panelOrder"]
        assert other_store.data["sidebar"]["hiddenPanels"] == ["history", DOMAIN]
        member_store = await frontend_storage.async_user_store(hass, member_id)
        admin_store = await frontend_storage.async_user_store(hass, admin_id)
        assert DOMAIN not in member_store.data.get("sidebar", {}).get("hiddenPanels", [])
        assert DOMAIN not in admin_store.data.get("sidebar", {}).get("hiddenPanels", [])
        await configure([other_id])
        assert other_store.data["sidebar"] == preferences
        assert DOMAIN in member_store.data["sidebar"]["hiddenPanels"]
        await check_overview(member, 403)
        await configure([member_id])
        assert DOMAIN not in member_store.data["sidebar"]["hiddenPanels"]
        unsubscribe()
        await check_sidebar_events(hass)
    else:
        assert __version__ == "2024.7.0", "Check the frontend sidebar storage API"
    await check_overview(admin, 200)
    await check_overview(member, 200)
    await check_overview(other, 403)
    await configure([member_id], "manual")
    await configure([member_id], "automatic")
    async with session.get(f"{api}/assist-log", headers=member) as response:
        assert response.status == 200 and (await response.json())["entries"] == []
    async with session.get(f"{api}/bookings", headers=member) as response:
        page = await response.json()
        assert response.status == 200 and page["assist"]["web"] is True
        assert page["prediction_stats"]["accepted"] == 0
    async with session.get(f"{api}/rules/suggestions", headers=member) as response:
        assert response.status == 200
        assert (await response.json())["agent"] == "conversation.test"

    count = 0
    for route in hass.http.app.router.routes():
        path = route.resource.canonical
        if not path.startswith(f"/api/{DOMAIN}/") or "/static/" in path or route.method == "OPTIONS":
            continue
        url = api + re.sub(r"{[^}]+}", "example", path.removeprefix(f"/api/{DOMAIN}"))
        async with session.request(route.method, url, headers=other) as response:
            assert response.status == 403, (path, route.method, response.status)
        count += 1
    assert count >= 50, count

    try:
        await hass.services.async_call(
            DOMAIN, "confirm_feed_purchase", {"feed_profile_id": "missing"},
            blocking=True, context=core.Context(user_id=other_id),
        )
    except Unauthorized:
        pass
    else:
        raise AssertionError("Action accepted a user without access")

    entities = entity_registry.async_entries_for_config_entry(entity_registry.async_get(hass), entry.entry_id)
    assert len(entities) == 14
    for entity in entities:
        async with session.get(
            f"{api.removesuffix(DOMAIN)}states/{entity.entity_id}", headers=other
        ) as response:
            assert response.status == 200, response.status

    await configure([])
    await check_overview(member, 403)
    await check_overview(admin, 200)
    print(f"Access checks passed for {count} routes, options, action and all 14 sensor states.")


async def run(config_dir: Path) -> None:
    # Exclude default integrations unrelated to the panel and its dependencies.
    bootstrap.DEFAULT_INTEGRATIONS.intersection_update(
        {"frontend", "brands", "marketplace", "network", "logger", "labs"}
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = {
        "homeassistant": {
            "name": "Test",
            "time_zone": "Europe/Vienna",
            "country": "AT",
            "language": "de",
            "unit_system": "metric",
            "latitude": 48,
            "longitude": 16,
            "elevation": 1,
        },
        "http": {"server_host": ["127.0.0.1"], "server_port": port},
        "frontend": {},
        "api": {},
    }
    hass = core.HomeAssistant(str(config_dir))
    loader.async_setup(hass)
    hass.config.skip_pip = True
    try:
        ready = await bootstrap.async_from_config_dict(config, hass)
        assert ready and "frontend" in hass.config.components
        await hass.async_start()
        await hass.async_block_till_done()
        entries = hass.config_entries
        flow = await entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        result = await entries.flow.async_configure(
            flow["flow_id"], user_input={"household_name": "Testhaushalt"}
        )
        entry = result["result"]
        async with aiohttp.ClientSession() as session:
            api = f"http://127.0.0.1:{port}/api/{DOMAIN}"
            async with session.get(f"{api}/overview") as response:
                assert response.status == 401, response.status
            await hass.async_block_till_done()
            await check_access(hass, entry, session, api)
            for attempt in range(3):
                if attempt:
                    assert await entries.async_reload(entry.entry_id)
                await hass.async_block_till_done()
                assert entry.state.value == "loaded", entry.state
                assert panel_exists(hass)
                assert hass.services.has_service(DOMAIN, "confirm_feed_purchase")
                entities = entity_registry.async_entries_for_config_entry(
                    entity_registry.async_get(hass), entry.entry_id
                )
                assert len(entities) == 14 and all(hass.states.get(e.entity_id) for e in entities)
                base = f"{api}/static/{MANIFEST['version']}"
                for asset in ("panel.js", "planning-ui.mjs", "panel-utils.mjs"):
                    async with session.get(f"{base}/{asset}") as response:
                        assert response.status == 200 and "javascript" in response.content_type, asset
                        assert await response.read()
        assert await entries.async_unload(entry.entry_id)
        assert not panel_exists(hass)
        assert not hass.services.has_service(DOMAIN, "confirm_feed_purchase")
        assert entry.entry_id not in hass.data[DOMAIN]
        print(f"HA {__version__}: setup, 14 entities, assets, two reloads and unload passed.")
    finally:
        await hass.async_stop(force=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O so test assertions are active")
    with TemporaryDirectory() as directory:
        config_dir = Path(directory)
        shutil.copytree(
            ROOT / COMPONENT, config_dir / COMPONENT,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        sys.path.insert(0, directory)
        if find_spec("homeassistant.components.marketplace"):
            check_marketplace(config_dir)
        else:
            minimum = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))["homeassistant"]
            assert __version__ == minimum, f"Expected minimum HA {minimum} or Marketplace"
        asyncio.run(run(config_dir), loop_factory=getattr(runner, "create_event_loop", None))
