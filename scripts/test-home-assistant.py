"""Exercise Finanzplaner in an isolated Home Assistant instance on loopback."""

import asyncio
import json
from importlib.util import find_spec
from pathlib import Path
import shutil
import socket
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import aiohttp
from homeassistant import bootstrap, core, loader, runner
from homeassistant.components import frontend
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
