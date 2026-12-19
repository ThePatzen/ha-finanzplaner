"""Bounded local history of Assist requests, independent of ledger revisions."""

import asyncio
from datetime import datetime, timedelta, timezone
import logging


_LOGGER = logging.getLogger(__name__)
LIMIT = 200


class AssistLog:
    def __init__(self, store):
        self._store = store
        self._lock = asyncio.Lock()
        self._entries = None
        self._saved = True

    async def _load(self):
        if self._entries is None:
            data = await self._store.async_load()
            self._entries = (data or {}).get("entries", [])[:LIMIT]

    async def append(self, entry):
        async with self._lock:
            try:
                await self._load()
                self._entries = [entry, *self._entries[:LIMIT - 1]]
                await self._store.async_save({"entries": self._entries})
                self._saved = True
            except Exception:
                # A logging failure must never trigger a second agent request.
                self._saved = False
                _LOGGER.warning("Assist history could not be saved")

    async def recent_search(self, key):
        """Only reuse category answers with identical agent, inputs and catalogue."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        async with self._lock:
            await self._load()
            for item in self._entries:
                if item.get("lookup") == key and item.get("time", "") >= cutoff:
                    return item.get("result")
        return None

    async def snapshot(self):
        async with self._lock:
            await self._load()
            return {"entries": self._entries, "saved": self._saved}
