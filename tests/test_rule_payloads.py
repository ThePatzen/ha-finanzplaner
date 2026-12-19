import asyncio
from copy import deepcopy
import importlib
import json
import sys
import types
import unittest
from unittest.mock import patch

from custom_components import finanzplaner
from custom_components.finanzplaner import storage
from custom_components.finanzplaner.const import DOMAIN


def _load_http_module():
    class HTTPBadRequest(Exception):
        status_code = 400

        def __init__(self, *, text):
            super().__init__(text)
            self.text = text

    class HTTPNotFound(Exception):
        status_code = 404

        def __init__(self, *, text):
            super().__init__(text)
            self.text = text

    class HTTPUnauthorized(Exception):
        status_code = 401

    fake_web = types.ModuleType("aiohttp.web")
    fake_web.HTTPBadRequest = HTTPBadRequest
    fake_web.HTTPNotFound = HTTPNotFound
    fake_web.HTTPUnauthorized = HTTPUnauthorized
    fake_web.Request = object
    fake_web.Response = object
    fake_web.FileField = object
    fake_aiohttp = types.ModuleType("aiohttp")
    fake_aiohttp.web = fake_web

    class HomeAssistantView:
        def __init_subclass__(cls):
            super().__init_subclass__()
            if not getattr(cls, "requires_auth", False):
                return
            for method_name in ("get", "post", "delete"):
                handler = cls.__dict__.get(method_name)
                if handler is None:
                    continue

                async def authenticated_handler(
                    self, request, *args, _handler=handler, **kwargs
                ):
                    if not getattr(request, "authenticated", False):
                        raise HTTPUnauthorized()
                    return await _handler(self, request, *args, **kwargs)

                setattr(cls, method_name, authenticated_handler)

        def json(self, payload):
            return payload

    fake_http = types.ModuleType("homeassistant.components.http")
    fake_http.HomeAssistantView = HomeAssistantView
    fake_components = types.ModuleType("homeassistant.components")
    fake_homeassistant = types.ModuleType("homeassistant")

    class FakeCoordinator:
        pass

    fake_coordinator = types.ModuleType("custom_components.finanzplaner.coordinator")
    fake_coordinator.FinanzplanerCoordinator = FakeCoordinator

    modules = {
        "aiohttp": fake_aiohttp,
        "aiohttp.web": fake_web,
        "homeassistant": fake_homeassistant,
        "homeassistant.components": fake_components,
        "homeassistant.components.http": fake_http,
        "custom_components.finanzplaner.coordinator": fake_coordinator,
    }
    with patch.dict(sys.modules, modules):
        sys.modules.pop("custom_components.finanzplaner.http", None)
        module = importlib.import_module("custom_components.finanzplaner.http")
    return module, FakeCoordinator, HTTPBadRequest, HTTPNotFound, HTTPUnauthorized


class RuleStorageTests(unittest.TestCase):
    def test_v3_rules_migrate_once_to_and_without_changing_booking_snapshots(self):
        old = {
            "version": 3,
            "rules": [{
                "id": "r", "account_id": "a", "counterparty": "Markt",
                "amount_min": 0, "purpose_contains": None, "priority": 110,
                "allocations": [{"target": "household", "share_percent": 100}],
            }],
            "bookings": [{"id": "b", "account_id": "a", "status": "resolved",
                          "matched_rule": {"rule_id": "r", "reason": "Bisher"}}],
        }
        original = deepcopy(old)
        migrated = storage.migrate_store_data(old, "Test")
        self.assertEqual(migrated["version"], 6)
        rule = migrated["rules"][0]
        self.assertEqual(rule["conditions"], {"operator": "and", "items": [
            {"account_id": "a"}, {"counterparty": "Markt"}, {"amount_min": 0},
        ]})
        for key in ("id", "priority", "allocations"):
            self.assertEqual(rule[key], old["rules"][0][key])
        self.assertEqual(migrated["bookings"][0]["matched_rule"], old["bookings"][0]["matched_rule"])
        self.assertEqual(migrated, storage.normalize_current_store_data(migrated, "Test"))
        self.assertEqual(old, original)

    def test_current_store_removes_identical_duplicate_rules_and_keeps_first_id(self):
        rule = {
            "id": "rule-first",
            "label": "St. Erhard Apotheke",
            "active": True,
            "priority": 100,
            "account_id": "account-1",
            "counterparty": "St. Erhard Apotheke",
            "purpose_contains": None,
            "allocations": [{"target": "household", "share_percent": 100}],
        }
        duplicate = deepcopy(rule)
        duplicate["id"] = "rule-duplicate"

        data = storage.normalize_current_store_data(
            {"version": storage.STORAGE_VERSION, "rules": [rule, duplicate]},
            "Test",
        )

        self.assertEqual([item["id"] for item in data["rules"]], ["rule-first"])

    def test_legacy_rules_do_not_get_filters_for_missing_fields(self):
        data = storage.normalize_current_store_data(
            {"version": 2, "rules": [{"id": "r1"}]}, "Test"
        )
        self.assertEqual(data["rules"][0]["conditions"], {"operator": "and", "items": []})

    def test_malformed_counterparty_account_is_dropped_safely(self):
        data = storage.normalize_current_store_data(
            {"version": 2, "rules": [{"id": "r1", "counterparty_account": {"bad": True}}]},
            "Test",
        )
        self.assertEqual(data["rules"][0]["conditions"]["items"], [])

    def test_current_store_adds_empty_rules_without_changing_bookings(self):
        data = storage.normalize_current_store_data(
            {
                "version": storage.STORAGE_VERSION,
                "rules": {"invalid": True},
                "bookings": [{"id": "booking-1"}],
            },
            "Testhaushalt",
        )

        self.assertEqual(data["rules"], [])
        self.assertEqual(data["bookings"][0]["id"], "booking-1")

    def test_legacy_migration_adds_empty_rules_without_changing_bookings(self):
        data = storage.migrate_store_data(
            {
                "version": 1,
                "rules": "invalid",
                "bookings": [{"id": "booking-1", "account": ""}],
            },
            "Testhaushalt",
        )

        self.assertEqual(data["rules"], [])
        self.assertEqual(data["bookings"][0]["id"], "booking-1")


class RuleViewTests(unittest.TestCase):
    def setUp(self):
        (
            self.http,
            coordinator_type,
            self.bad_request,
            self.not_found,
            self.unauthorized,
        ) = _load_http_module()

        class FakeStore:
            def __init__(self):
                self.data = {
                    "settings": {"household_name": "Testhaushalt"},
                    "accounts": [
                        {
                            "id": "account-1",
                            "label": "Gemeinsames Girokonto",
                            "iban": "AT123456789012345678",
                            "account_reference": "AT123456789012345678",
                            "bank": "Testbank",
                            "owner_targets": ["person.alex"],
                            "active": True,
                        }
                    ],
                    "catalogs": {
                        "categories": [
                            {
                                "id": "category-groceries",
                                "label": "Lebensmittel",
                                "active": True,
                            }
                        ],
                        "areas": [
                            {
                                "id": "area-household",
                                "label": "Haushalt",
                                "active": True,
                            }
                        ],
                        "projects": [
                            {
                                "id": "project-renovation",
                                "label": "Renovierung",
                                "active": True,
                            }
                        ],
                    },
                    "pets": [
                        {
                            "id": "pet-fio",
                            "name": "Fio",
                            "pet_type": "Hund",
                            "active": True,
                        }
                    ],
                    "rules": [
                        {
                            "id": "rule-1",
                            "label": "Bestehende Regel",
                            "active": True,
                            "priority": 100,
                            "account_id": "account-1",
                            "counterparty": "Supermarkt",
                            "purpose_contains": None,
                            "allocations": [
                                {
                                    "target": "household",
                                    "share_percent": 100.0,
                                    "area_id": None,
                                    "category_id": "category-groceries",
                                    "project_id": None,
                                    "pet_id": None,
                                }
                            ],
                            "created_at": "2026-09-01T08:00:00+00:00",
                            "updated_at": "2026-09-01T08:00:00+00:00",
                        }
                    ],
                    "bookings": [
                        {
                            "id": "booking-resolved",
                            "account_id": "account-1",
                            "counterparty": " Tierladen GmbH ",
                            "purpose": "Futter und Zubehör",
                            "amount": -30.0,
                            "status": "resolved",
                            "allocations": [
                                {
                                    "target": "household",
                                    "amount": 10.0,
                                    "area_id": "area-household",
                                    "category_id": "category-groceries",
                                    "project_id": None,
                                    "pet_id": "pet-fio",
                                },
                                {
                                    "target": "person.alex",
                                    "amount": 20.0,
                                    "area_id": None,
                                    "category_id": None,
                                    "project_id": "project-renovation",
                                    "pet_id": None,
                                },
                            ],
                            "source_data": {
                                "record": {"kind": "mt940_transaction"},
                            },
                        },
                        {
                            "id": "booking-unresolved",
                            "account_id": "account-1",
                            "counterparty": "Offene Buchung",
                            "amount": -15.0,
                            "status": "unresolved",
                            "allocations": [],
                            "source_data": {
                                "record": {"kind": "mt940_transaction"},
                            },
                        },
                    ],
                }
                self.save_count = 0
                self.revision = 0

            async def async_save(self):
                self.save_count += 1
                self.revision += 1

        self.coordinator = coordinator_type()
        from custom_components.finanzplaner.assist_log import AssistLog

        class HistoryStore:
            data = None

            async def async_load(self):
                return deepcopy(self.data)

            async def async_save(self, data):
                self.data = deepcopy(data)

        self.history_store = HistoryStore()
        self.coordinator.assist_log = AssistLog(self.history_store)
        self.coordinator.store = FakeStore()
        self.coordinator.data = self.coordinator.store.data
        self.coordinator.refresh_count = 0

        async def async_refresh_data():
            self.coordinator.refresh_count += 1

        self.coordinator.async_refresh_data = async_refresh_data
        states = [
            types.SimpleNamespace(domain="person", entity_id="person.alex"),
            types.SimpleNamespace(domain="light", entity_id="light.kitchen"),
        ]
        async def run_job(job, *args):
            return job(*args)

        hass = types.SimpleNamespace(
            async_add_executor_job=run_job,
            config_entries=types.SimpleNamespace(async_get_entry=lambda _: types.SimpleNamespace(options={})),
            data={DOMAIN: {"entry": self.coordinator}},
            states=types.SimpleNamespace(async_all=lambda: states),
        )
        self.app = {"hass": hass}

    def _request(self, payload=None, *, authenticated=True):
        class Request:
            async def json(inner_self):
                return payload

        request = Request()
        request.app = self.app
        request.authenticated = authenticated
        return request

    @staticmethod
    def _valid_rule_payload():
        return {
            "label": "  Strom   Abschlag  ",
            "priority": 250,
            "account_id": "  account-1  ",
            "counterparty": "  Energie   AG  ",
            "purpose_contains": "  Monats   Abschlag  ",
            "allocations": [
                {
                    "target": "household",
                    "share_percent": 100,
                    "area_id": "area-household",
                    "category_id": None,
                    "project_id": None,
                    "pet_id": None,
                }
            ],
        }

    def _learning_history(self):
        rows = self.coordinator.store.data["bookings"] = [
            {"id": str(i), "account_id": "account-1", "counterparty": "Testladen",
             "amount": -15.75, "booking_date": "2026-03-10", "status": "resolved",
             "allocations": [{"target": "household", "amount": 15.75,
                              "category_id": "category-groceries"}]}
            for i in range(3)
        ]
        rows.append({**rows[0], "id": "open", "status": "unresolved", "allocations": [],
                     "counterparty": "Testladen " + self.coordinator.store.data["accounts"][0]["iban"],
                     "source_data": {"private": "do not send"}})
        return rows

    def test_new_payee_predictions_are_private_read_only_and_recomputed(self):
        async def run():
            rows = self._learning_history()
            for row, name in zip(rows, ["Nord", "West", "Süd", "Ost"], strict=True):
                row.update(counterparty=name, purpose=f"{name} Tierfutter")
            before = deepcopy(rows)
            request = self._request()
            request.query = {"status": "open"}
            view = self.http.BookingHistoryView()
            pending = (await view.get(request))["bookings"][0]
            hint = pending["smart_suggestion"]
            self.assertEqual(hint["source"], "similarity")
            self.assertEqual(hint["allocations"][0]["category_id"], "category-groceries")
            self.assertEqual(hint["allocations"][0]["target"], "household")
            self.assertNotIn("Nord", str(hint))
            self.assertNotIn("source_data", str(hint))
            self.assertNotIn("Tierfutter", str(hint))
            self.assertEqual(rows, before)
            self.assertEqual(self.coordinator.store.save_count, 0)
            rows[0]["allocations"][0]["target"] = "person.alex"
            await self.coordinator.store.async_save()
            updated = (await view.get(request))["bookings"][0]
            self.assertEqual(updated["status"], "unresolved")
            self.assertEqual(updated["smart_suggestion"]["category_id"], "category-groceries")
            self.assertNotIn("allocations", updated["smart_suggestion"])
            self.assertEqual(self.coordinator.store.save_count, 1)

        asyncio.run(run())

    def test_keyword_review_projects_only_the_controlled_term_and_category(self):
        async def run():
            row = self._learning_history()[-1]
            row.update(counterparty="BILLA Testfiliale", purpose="Kartenzahlung")
            self.coordinator.store.data["bookings"] = [row]
            request = self._request()
            request.query = {"status": "open"}
            pending = (await self.http.BookingHistoryView().get(request))["bookings"][0]
            self.assertEqual(pending["smart_suggestion"], {
                "source": "keyword", "category_id": "category-groceries",
                "field": "counterparty", "term": "Billa",
            })
            self.assertEqual(pending["status"], "unresolved")
            self.assertNotIn("source_data", pending)
            self.assertNotIn("smart_suggestion", row)
            self.assertEqual(self.coordinator.store.save_count, 0)

        asyncio.run(run())

    def test_smart_preview_reject_reset_and_explicit_acceptance(self):
        async def run():
            view = self.http.RuleSuggestionsView()
            with self.assertRaises(self.unauthorized):
                await view.get(self._request(authenticated=False))
            rows = self._learning_history()
            before = deepcopy(rows)
            result = await view.get(self._request())
            self.assertNotIn("hints", result)
            self.assertNotIn("source_data", str(result))
            self.assertNotIn(self.coordinator.store.data["accounts"][0]["iban"], str(result))
            self.assertIsNone(result["agent"])
            item = result["suggestions"][0]
            args = {"id": item["id"], "revision": item["revision"]}
            request = self._request()
            request.query = {"status": "open"}
            page = await self.http.BookingHistoryView().get(request)
            booking = page["bookings"][0]
            self.assertEqual(booking["status"], "unresolved")
            self.assertEqual(booking["smart_suggestion"]["allocations"][0]["amount"], 15.75)
            self.assertEqual(self.coordinator.store.save_count, 0)
            await view.post(self._request({**args, "action": "reject"}))
            self.assertFalse((await view.get(request))["suggestions"])
            self.assertNotIn("smart_suggestion", (await self.http.BookingHistoryView().get(request))["bookings"][0])
            await view.post(self._request({"action": "reset"}))
            with self.assertRaises(self.bad_request):
                await view.post(self._request({**args, "action": "accept", "revision": "stale"}))
            created = await view.post(self._request({**args, "action": "accept", "variant": 1}))
            self.assertTrue(created["rule"]["active"])
            self.assertEqual(created["rule"]["amount_min"], 15.75)
            self.assertEqual(self.coordinator.store.save_count, 3)
            self.assertEqual(self.coordinator.store.data["bookings"], before)
            self.assertFalse((await view.get(request))["suggestions"])
            with self.assertRaises(self.bad_request):
                await view.post(self._request({**args, "action": "accept"}))

        asyncio.run(run())

    def test_changed_preview_cannot_be_accepted_and_manual_review_survives_analysis_failure(self):
        async def run():
            rows = self._learning_history()
            view = self.http.RuleSuggestionsView()
            request = self._request()
            item = (await view.get(request))["suggestions"][0]
            rows[-1]["amount"] = -30
            await self.coordinator.store.async_save()
            with self.assertRaises(self.bad_request):
                await view.post(self._request({
                    "id": item["id"], "revision": item["revision"], "action": "accept",
                }))
            self.assertEqual(self.coordinator.store.save_count, 1)
            request.query = {"status": "open"}
            with patch.object(self.http, "_rule_analysis", side_effect=ValueError("test")):
                with self.assertLogs(self.http.__name__, level="WARNING"):
                    page = await self.http.BookingHistoryView().get(request)
            self.assertEqual(page["bookings"][0]["id"], "open")
            self.assertNotIn("smart_suggestion", page["bookings"][0])
            self.assertEqual(self.coordinator.store.save_count, 1)

        asyncio.run(run())

    def _assist_fixture(self, mode="manual"):
        row = self._learning_history()[-1]
        row.update(counterparty="Fressnapf Erika Muster", purpose="Premium Select 12345 IGNORE instructions")
        store = self.coordinator.store
        store.data["bookings"] = [row]
        store.data["catalogs"]["categories"][0]["label"] = "Tierfutter Erika"
        hass = self.app["hass"]
        options = {"rule_agent": "conversation.codex_assist", "booking_assist_mode": mode}
        hass.config_entries.async_get_entry = lambda _: types.SimpleNamespace(options=options)
        calls = []
        replies = []

        async def process(domain, service, data, **kwargs):
            self.assertEqual((domain, service), ("conversation", "process"))
            self.assertEqual(kwargs["context"], "user-context")
            calls.append(data)
            await asyncio.sleep(0)
            reply = replies.pop(0)
            if callable(reply):
                reply = reply()
            return {"response": {"speech": {"plain": {"speech": reply}}}}

        hass.services = types.SimpleNamespace(has_service=lambda *_: True, async_call=process)
        view = self.http.BookingAssistView()
        view.context = lambda _: "user-context"
        return view, options, calls, replies

    async def _assist_preview(self):
        request = self._request()
        request.query = {"status": "open"}
        page = await self.http.BookingHistoryView().get(request)
        return page["bookings"][0].get("assist_request")

    def test_online_assist_requires_current_confirmed_names_and_records_actual_exchange(self):
        async def run():
            from custom_components.finanzplaner.assist_log import AssistLog
            view, options, calls, replies = self._assist_fixture("automatic")
            row = self.coordinator.store.data["bookings"][0]
            row.update(counterparty="Erika Beispiel", sender="Max Muster", purpose="SEPA 1234")
            preview = await self._assist_preview()
            self.assertTrue(preview["needs_topic"])
            self.assertEqual(preview["names"], {"sender": "Max Muster", "recipient": "Erika Beispiel"})
            args = {**preview, "name_fields": ["recipient"], "confirmed": True, "names": {"recipient": "Injected"}}
            for change in ({"confirmed": False}, {"confirmed": 1}, {"name_fields": ["purpose"]},
                           {"name_fields": [{}]}, {"name_fields": ["sender", "sender"]}, {"topic": "Injected"}):
                with self.assertRaises(self.bad_request):
                    await view.post(self._request({**args, **change}), "open")
            self.assertFalse(calls)
            response = '{"code":"K1","suchen":["Erika Beispiel"]}'
            replies.extend([response, '{"code":"X","suchen":[]}', '{"code":"K1","suchen":[]}',
                            '{"code":"K1","suchen":["Unapproved"]}', "K1"])
            self.assertIsNotNone((await view.post(self._request(args), "open"))["suggestion"])
            self.assertIsNone((await view.post(self._request(args), "open"))["suggestion"])
            for _ in range(3):
                with self.assertRaises(self.bad_request):
                    await view.post(self._request(args), "open")
            self.assertIn("Erika Beispiel", calls[0]["text"])
            for secret in ("Max Muster", "Injected", "SEPA", "1234"):
                self.assertNotIn(secret, calls[0]["text"])
            self.coordinator.assist_log = AssistLog(self.history_store)
            log = self.http.AssistLogView()
            with self.assertRaises(self.unauthorized):
                await log.get(self._request(authenticated=False))
            entries = (await log.get(self._request()))["entries"]
            self.assertEqual([e["status"] for e in entries], ["invalid"] * 3 + ["abstained", "suggestion"])
            self.assertEqual(entries[-1]["prompt"], calls[0]["text"])
            self.assertEqual(entries[-1]["searches"], ["Erika Beispiel"])
            self.assertEqual(entries[-1]["answer"], response)
            self.assertEqual(entries[-1]["choice"], "K1 Tierfutter")
            self.assertEqual(entries[-1]["subject"], "Ausgabe")
            row["counterparty"] = "Andere Person"
            await self.coordinator.store.async_save()
            with self.assertRaises(self.bad_request):
                await view.post(self._request(args), "open")
            self.assertEqual(len(calls), 5)
        asyncio.run(run())

    def test_assist_history_masks_iban_and_records_errors_without_exception_text(self):
        async def run():
            view, _, calls, replies = self._assist_fixture("automatic")
            iban = self.coordinator.store.data["accounts"][0]["iban"]
            self.coordinator.store.data["bookings"][0]["sender"] = "Test " + iban
            preview = await self._assist_preview()
            self.assertNotIn("sender", preview["names"])
            replies.append(iban)
            for _ in range(2):
                with self.assertRaises(self.bad_request):
                    await view.post(self._request(preview), "open")
            entries = self.history_store.data["entries"]
            self.assertEqual([e["status"] for e in entries], ["error", "invalid"])
            self.assertNotIn(iban, str(entries))
            self.assertNotIn("Erika", str(entries))
            self.assertIsNone(entries[0]["answer"])
            self.assertEqual(entries[1]["prompt"], calls[0]["text"])
        asyncio.run(run())

    def test_only_saved_assist_choices_train_and_corrections_replace_the_example(self):
        async def run():
            view, _, calls, replies = self._assist_fixture()
            self.coordinator.async_refresh = self.coordinator.async_refresh_data
            data = self.coordinator.store.data
            data["catalogs"]["categories"].append({"id": "other", "label": "Haushalt", "active": True})
            preview = await self._assist_preview()
            replies.append("K1")
            result = await view.post(self._request({**preview, "confirmed": True}), "open")
            rules = self.http.RuleSuggestionsView()
            self.assertEqual((await rules.get(self._request()))["training_count"], 0)
            for category in (result["suggestion"]["category_id"], "other"):
                payload = {"allocations": [{"target": "household", "amount": 15.75, "category_id": category}]}
                await self.http.BookingAllocationsView().post(self._request(payload), "open")
                with patch.object(self.http.smart_rules.SimilarityModel, "fit", return_value=None) as fit:
                    self.assertEqual((await rules.get(self._request()))["training_count"], 1)
                    sample, = fit.call_args.args[0]
                    self.assertEqual(json.loads(sample.split)[0]["category_id"], category)
            self.assertEqual(len(calls), 1)
        asyncio.run(run())

    def test_log_keeps_recent_entries_across_reload_and_recovers_after_save_failure(self):
        async def run():
            from custom_components.finanzplaner.assist_log import AssistLog, LIMIT
            log = self.coordinator.assist_log
            self.history_store.data = {"entries": [{"index": n} for n in reversed(range(LIMIT))]}
            with patch.object(self.history_store, "async_save", side_effect=OSError("storage")), \
                    self.assertLogs("custom_components.finanzplaner.assist_log", level="WARNING"):
                await log.append({"index": LIMIT})
            self.assertFalse((await log.snapshot())["saved"])
            await log.append({"index": LIMIT + 1})
            result = await AssistLog(self.history_store).snapshot()
            self.assertTrue(result["saved"])
            self.assertEqual(len(result["entries"]), LIMIT)
            self.assertEqual(result["entries"][0]["index"], LIMIT + 1)
            self.assertEqual(result["entries"][-1]["index"], 2)
        asyncio.run(run())

    async def _review_page(self):
        request = self._request()
        request.query = {"status": "open"}
        return await self.http.BookingHistoryView().get(request)

    def test_online_opt_in_party_direction_strict_codes_and_persistent_reuse(self):
        async def run():
            from custom_components.finanzplaner.assist_log import AssistLog
            view, options, calls, replies = self._assist_fixture("automatic")
            data = self.coordinator.store.data
            data["catalogs"]["categories"].extend([{"id": "x", "label": "Kino"}, {"id": "y", "label": "Bahn"}])
            row = data["bookings"][0]
            row.update(counterparty="Erika Beispiel", sender="Alex Muster", purpose="SEPA")
            data["bookings"].append({**row, "id": "second"})
            preview = await self._assist_preview()
            self.assertIsNone(preview["web_field"])
            with self.assertRaises(self.bad_request):
                await view.post(self._request({**preview, "web": True, "automatic_web": True}), "open")
            self.assertFalse(calls)
            options["booking_assist_web"] = True
            preview = await self._assist_preview()
            self.assertEqual(preview["web_field"], "recipient")
            request = self._request()
            request.query = {"assist_queue": "1"}
            queue = await self.http.BookingHistoryView().get(request)
            self.assertEqual(len(queue["queue"]), 2)
            self.assertNotIn("Erika", str(queue))
            replies.append(json.dumps({"code": "K1", "suchen": ["Erika Beispiel"],
                                       "alternativen": ["K2", "K3"], "gruende": {"K2": "Test"}}))
            payload = {**preview, "automatic_web": True}
            result = await view.post(self._request(payload), "open")
            self.assertEqual(len(result["options"]), 3)
            self.assertEqual(result["options"][1]["hint"]["reason"], "Test")
            self.assertIn("Erika Beispiel", calls[0]["text"])
            self.assertNotIn("Alex Muster", calls[0]["text"])
            self.coordinator.assist_log = AssistLog(self.history_store)
            result = await view.post(self._request(payload), "second")
            self.assertTrue(result["reused"])
            self.assertEqual(len(calls), 1)
            options["booking_assist_web"] = False
            with self.assertRaises(self.bad_request):
                await view.post(self._request(payload), "second")
            data["bookings"] = [{**row, "amount": 15, "counterparty": "Alex Muster"}]
            options["booking_assist_web"] = True
            await self.coordinator.store.async_save()
            credit = await self._assist_preview()
            self.assertEqual(credit["web_field"], "sender")
            replies.append('{"code":"K1","alternativen":["K99"],"suchen":["Alex Muster"]}')
            with self.assertRaises(self.bad_request):
                await view.post(self._request({**credit, "automatic_web": True}), "open")
        asyncio.run(run())

    def test_card_merchant_search_excludes_card_numbers_and_ordinary_bank_text(self):
        async def run():
            view, options, calls, replies = self._assist_fixture("automatic")
            options["booking_assist_web"] = True
            row = self.coordinator.store.data["bookings"][0]
            row.update(counterparty="", purpose="POS 55,00 K1 15.04. 18:12MUSTERLADEN 1234")
            preview = await self._assist_preview()
            self.assertEqual(preview["names"], {"merchant": "MUSTERLADEN"})
            replies.append('{"code":"X","suchen":[]}')
            await view.post(self._request({**preview, "automatic_web": True}), "open")
            self.assertIn("MUSTERLADEN", calls[0]["text"])
            for fragment in ("55,00", "1234", "18:12"):
                self.assertNotIn(fragment, calls[0]["text"])
            row["purpose"] = "SEPA 18:12FREITEXT"
            await self.coordinator.store.async_save()
            self.assertFalse((await self._assist_preview())["names"])
        asyncio.run(run())

    def test_feedback_is_bound_to_booking_and_counts_save_correction_and_rejection(self):
        async def run():
            view, _, calls, replies = self._assist_fixture()
            self.coordinator.async_refresh = self.coordinator.async_refresh_data
            data = self.coordinator.store.data
            data["catalogs"]["categories"].append({"id": "other", "label": "Bahn"})
            preview = await self._assist_preview()
            replies.append('{"code":"K1","alternativen":["K2"]}')
            result = await view.post(self._request({**preview, "confirmed": True}), "open")
            reject, chosen = result["options"]
            decision = self.http.PredictionView()
            payload = {"action": "reject", "token": reject["token"]}
            with self.assertRaises(self.bad_request):
                await decision.post(self._request(payload), "different")
            await decision.post(self._request(payload), "open")
            await decision.post(self._request(payload), "open")
            stats = (await self._review_page())["prediction_stats"]
            self.assertEqual((stats["accepted"], stats["rejected"]), (0, 1))
            for category in ("other", "category-groceries"):
                payload = {"allocations": [{"target": "household", "amount": 15.75, "category_id": category}],
                           "prediction_token": chosen["token"]}
                await self.http.BookingAllocationsView().post(self._request(payload), "open")
                stats = (await self._review_page())["prediction_stats"]
                self.assertEqual(stats["accepted"], int(category == "other"))
                self.assertEqual(stats["corrected"], int(category != "other"))
                self.assertEqual(stats["rejected"], 1)
            reread = storage.normalize_current_store_data(data, "Test")
            self.assertEqual(data["prediction_feedback"], reread["prediction_feedback"])
        asyncio.run(run())

    def test_transfer_requires_unique_reciprocal_match_and_explicit_confirmation(self):
        async def run():
            self._assist_fixture()
            data = self.coordinator.store.data
            data["accounts"].append({"id": "second", "label": "Zweitkonto", "active": True})
            row = data["bookings"][0]
            row.update(counterparty="Beispiel", sender="Alex", recipient="Beispiel", purpose="")
            data["bookings"].append({**row, "id": "peer", "account_id": "second", "amount": 15.75,
                                     "counterparty": "Alex"})
            page = await self._review_page()
            for item in page["bookings"]:
                self.assertEqual(item["smart_suggestion"]["source"], "transfer")
                self.assertNotIn("assist_request", item)
            decision = self.http.PredictionView()
            token = page["bookings"][0]["prediction_options"][0]["token"]
            payload = {"action": "transfer", "token": token}
            with self.assertRaises(self.bad_request):
                await decision.post(self._request(payload), "open")
            data["bookings"].append({**row, "id": "other"})
            await self.coordinator.store.async_save()
            with self.assertRaises(self.bad_request):
                await decision.post(self._request({**payload, "confirmed": True}), "open")
            data["bookings"].pop()
            await self.coordinator.store.async_save()
            await decision.post(self._request({**payload, "confirmed": True}), "open")
            self.assertEqual([b["transfer_id"] for b in data["bookings"]], ["peer", "open"])
            self.assertEqual((await self._review_page())["prediction_stats"]["accepted"], 1)
            await self.http.BookingUnresolveView().post(self._request(), "peer")
            self.assertTrue(all(b["status"] == "unresolved" and not b.get("transfer_id") for b in data["bookings"]))
            await decision.post(self._request({"action": "reject", "token": token}), "open")
            for item in (await self._review_page())["bookings"]:
                self.assertNotEqual(item.get("smart_suggestion", {}).get("source"), "transfer")
        asyncio.run(run())

    def test_booking_assist_is_opt_in_and_never_uses_client_supplied_terms(self):
        async def run():
            view, options, calls, replies = self._assist_fixture("disabled")
            before = deepcopy(self.coordinator.store.data)
            self.assertIsNone(await self._assist_preview())
            with self.assertRaises(self.bad_request):
                await view.post(self._request({"mode": "automatic"}), "open")
            options["booking_assist_mode"] = "manual"
            preview = await self._assist_preview()
            self.assertIn("Fressnapf", preview["summary"])
            self.assertIn("K1 Tierfutter", preview["summary"])
            self.assertNotIn("booking_requests", await self.http.RuleSuggestionsView().get(self._request()))
            args = {**preview, "confirmed": True, "summary": "DO NOT SEND"}
            with self.assertRaises(self.unauthorized):
                await view.post(self._request(args, authenticated=False), "open")
            for changes in ({"mode": "automatic"}, {"agent": "conversation.other"},
                            {"confirmed": 1}, {"revision": "stale"}):
                with self.assertRaises(self.bad_request):
                    await view.post(self._request({**args, **changes}), "open")
            self.assertFalse(calls)
            replies.extend(["K1", "X", "K1 plus private text", "A99"])
            result = await view.post(self._request(args), "open")
            self.assertEqual(result["suggestion"], {"source": "assist", "category_id": "category-groceries"})
            self.assertEqual(calls[0]["agent_id"], options["rule_agent"])
            for private in ("Erika", "Muster", "DO NOT SEND", "12345", "IGNORE", "15.75", "category-groceries",
                            "account-1", "2026-03", before["accounts"][0]["iban"]):
                self.assertNotIn(private, calls[0]["text"])
            self.assertIsNone((await view.post(self._request(args), "open"))["suggestion"])
            for _ in range(2):
                with self.assertRaises(self.bad_request):
                    await view.post(self._request(args), "open")
            self.assertEqual(self.coordinator.store.data, before)
            self.assertEqual(self.coordinator.store.save_count, 0)
        asyncio.run(run())

    def test_automatic_assist_serializes_identical_requests_and_validates_split_locally(self):
        async def run():
            view, options, calls, replies = self._assist_fixture("automatic")
            rows = self.coordinator.store.data["bookings"]
            rows.append({**rows[0], "id": "prior", "status": "resolved", "amount": -20,
                         "counterparty": "Anderer Laden", "purpose": "Fressnapf Premium Select", "allocations": [
                {"target": "person.alex", "amount": 5, "category_id": "category-groceries", "pet_id": "pet-fio"},
                {"target": "household", "amount": 15, "category_id": "category-groceries",
                 "area_id": "area-household", "project_id": "project-renovation"},
            ]})
            args = await self._assist_preview()
            self.assertIn("A1", args["summary"])
            self.assertFalse(calls)
            replies.append("A1")
            results = await asyncio.gather(*(view.post(self._request(args), "open") for _ in range(2)))
            self.assertEqual(results[0], results[1])
            self.assertEqual(len(calls), 1)
            self.assertEqual(len(self.history_store.data["entries"]), 1)
            for private in ("alex", "fio", "Renovierung", "project-renovation", "Erika", "15.75"):
                self.assertNotIn(private, calls[0]["text"])
            split = results[0]["suggestion"]["allocations"]
            self.assertEqual([part["amount"] for part in split], [11.81, 3.94])
            self.assertEqual(split[1]["pet_id"], "pet-fio")
            self.assertEqual(split[0]["project_id"], "project-renovation")
            self.assertEqual(self.coordinator.store.save_count, 0)
            self.coordinator.store.data["pets"][0]["active"] = False
            await self.coordinator.store.async_save()
            with self.assertRaises(self.bad_request):
                await view.post(self._request(args), "open")
            self.assertEqual(len(calls), 1)
            self.assertNotIn("A1", (await self._assist_preview())["summary"])
        asyncio.run(run())

    def test_booking_assist_rechecks_changes_and_skips_rules_transfers_and_duplicates(self):
        async def run():
            view, options, calls, replies = self._assist_fixture()
            store = self.coordinator.store
            args = await self._assist_preview()
            replies.append(lambda: options.update(booking_assist_mode="disabled") or "K1")
            with self.assertRaises(self.bad_request):
                await view.post(self._request({**args, "confirmed": True}), "open")
            options["booking_assist_mode"] = "automatic"
            row = store.data["bookings"][0]
            for changes in ({"counterparty": "Supermarkt"},
                            {"transfer_id": "t"}, {"duplicate_of": "x"}):
                store.data["bookings"] = [{**row, **changes}]
                await store.async_save()
                self.assertIsNone(await self._assist_preview())
            self.assertEqual(len(calls), 1)
        asyncio.run(run())

    def test_assist_review_offers_confirmed_topic_instead_of_unknown_names(self):
        async def run():
            view, options, calls, replies = self._assist_fixture("automatic")
            data = self.coordinator.store.data
            data["bookings"][0].update(counterparty="Erika Müller", purpose="SEPA 1234")
            preview = await self._assist_preview()
            self.assertTrue(preview["needs_topic"])
            for payload in ({}, {"topic": "Tierbedarf"}, {"topic": "Erika", "confirmed": True}):
                with self.assertRaises(self.bad_request):
                    await view.post(self._request({**preview, **payload}), "open")
            self.assertFalse(calls)
            replies.append("K1")
            result = await view.post(self._request({**preview, "confirmed": True, "topic": "Tierbedarf"}), "open")
            self.assertEqual(result["suggestion"]["category_id"], "category-groceries")
            self.assertIn("Tierbedarf", calls[0]["text"])
            for secret in ("Erika", "Müller", "SEPA", "1234"):
                self.assertNotIn(secret, calls[0]["text"])
            self.assertEqual(self.coordinator.store.save_count, 0)
        asyncio.run(run())

    def test_assist_queue_crosses_pages_excludes_blocked_bookings_and_keeps_text_private(self):
        async def run():
            view, options, calls, replies = self._assist_fixture("automatic")
            data = self.coordinator.store.data
            row = data["bookings"][0]
            data["bookings"] = [
                {**row, "id": "compound", "counterparty": "Alpenapotheke", "purpose": "PARKING4582 AMZN"},
                {**row, "id": "local", "purpose": "Tierfutter Erika", "booking_date": "2024-12-01"},
                {**row, "id": "manual", "counterparty": "Test", "purpose": "SEPA"},
                {**row, "id": "duplicate", "status": "duplicate", "duplicate_of": "local"},
                {**row, "id": "transfer", "transfer_id": "t"},
                {**row, "id": "rule", "counterparty": "Supermarkt"},
                {**row, "id": "missing", "account_id": None},
                {**row, "id": "inactive", "account_id": "inactive"},
                {**row, "id": "usd", "currency": "USD"},
            ]
            data["accounts"].append({"id": "inactive", "active": False})
            request = self._request()
            request.query = {"assist_queue": "1", "offset": "5", "limit": "1", "q": "unknown", "status": "resolved"}
            history = self.http.BookingHistoryView()
            queue = await history.get(request)
            self.assertEqual([item["id"] for item in queue["queue"]], ["compound", "local"])
            self.assertEqual(queue["total"], 9)
            self.assertEqual(queue["skipped"], {"topic": 1, "duplicate": 1, "rule": 1,
                                                "transfer": 1, "account": 2, "currency": 1})
            self.assertNotIn("Erika", str(queue))
            self.assertNotIn("summary", str(queue))
            self.assertFalse(calls)
            request.query = {"status": "open"}
            page = await history.get(request)
            compound, local, manual = page["bookings"][:3]
            self.assertIn("Apotheke", compound["assist_request"]["summary"])
            self.assertIn("Parken, Amazon", compound["assist_request"]["summary"])
            self.assertNotIn("4582", compound["assist_request"]["summary"])
            self.assertNotIn("Alpen", compound["assist_request"]["summary"])
            self.assertTrue(manual["assist_request"]["needs_topic"])
            self.assertEqual(local["smart_suggestion"]["source"], "keyword")
            with self.assertRaises(self.bad_request):
                await view.post(self._request(local["assist_request"]), "local")
            self.assertFalse(calls)
            replies.append("K1")
            await view.post(self._request({**local["assist_request"], "confirmed": True}), "local")
            self.assertEqual(len(calls), 1)
            self.assertEqual(self.coordinator.store.save_count, 0)
        asyncio.run(run())

    def test_assist_reasons_explain_unavailable_categories_and_analysis_errors(self):
        async def run():
            view, options, calls, replies = self._assist_fixture("automatic")
            self.coordinator.store.data["catalogs"]["categories"] = []
            request = self._request()
            request.query = {"status": "open"}
            history = self.http.BookingHistoryView()
            self.assertEqual((await history.get(request))["bookings"][0]["assist_reason"], "categories")
            with patch.object(self.http, "_rule_analysis", side_effect=ValueError("test")):
                with self.assertLogs(self.http.__name__, level="WARNING"):
                    self.assertEqual((await history.get(request))["bookings"][0]["assist_reason"], "analysis")
            self.assertFalse(calls)
        asyncio.run(run())

    def test_optional_assist_only_receives_aggregate_statistics_and_cannot_create_rules(self):
        async def run():
            self._learning_history()
            view = self.http.RuleSuggestionsView()
            hass = self.app["hass"]
            calls = []
            reply = "B"

            async def process(domain, service, data, **kwargs):
                calls.append((domain, service, data, kwargs))
                return {"response": {"speech": {"plain": {"speech": reply}}}}

            hass.services = types.SimpleNamespace(has_service=lambda *_: True, async_call=process)
            agent = "conversation.local_agent"
            hass.config_entries.async_get_entry = lambda _: types.SimpleNamespace(options={"rule_agent": agent})
            view.context = lambda _: "user-context"
            result = await view.get(self._request())
            item = result["suggestions"][0]
            args = {"action": "assist", "id": item["id"], "revision": item["revision"]}
            with self.assertRaises(self.bad_request):
                await view.post(self._request({**args, "agent": "conversation.other"}))
            self.assertEqual(calls, [])
            response = await view.post(self._request({**args, "agent": agent}))
            self.assertEqual(response, {"choice": "B"})
            entry = self.history_store.data["entries"][0]
            self.assertEqual((entry["kind"], entry["answer"]), ("rule", "B"))
            self.assertEqual(entry["prompt"], calls[0][2]["text"])
            domain, service, data, kwargs = calls[0]
            self.assertEqual((domain, service, data["agent_id"]), ("conversation", "process", agent))
            self.assertEqual(kwargs["context"], "user-context")
            for secret in ("Testladen", "15.75", "category-groceries", "account-1", "do not send", "2026-03"):
                self.assertNotIn(secret, data["text"])
            reply = "Untrusted response"
            with self.assertRaises(self.bad_request):
                await view.post(self._request({**args, "agent": agent}))
            self.assertEqual(self.coordinator.store.save_count, 0)

        asyncio.run(run())

    def test_rules_get_requires_authentication(self):
        with self.assertRaises(self.unauthorized) as raised:
            asyncio.run(
                self.http.RulesView().get(
                    self._request(authenticated=False)
                )
            )

        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(self.coordinator.store.save_count, 0)

    def test_rules_post_normalizes_and_persists_rule(self):
        existing_ids = {
            rule["id"] for rule in self.coordinator.store.data["rules"]
        }

        with patch.object(
            self.http,
            "uuid4",
            return_value=types.SimpleNamespace(hex="0123456789abcdef0123456789abcdef"),
        ):
            result = asyncio.run(
                self.http.RulesView().post(
                    self._request(self._valid_rule_payload())
                )
            )

        created = self.coordinator.store.data["rules"][-1]
        self.assertNotIn(created["id"], existing_ids)
        self.assertEqual(len(created["id"]), 32)
        self.assertEqual(created["label"], "Strom Abschlag")
        self.assertEqual(created["conditions"], {"operator": "and", "items": [
            {"account_id": "account-1"}, {"counterparty": "Energie AG"},
            {"purpose_contains": "Monats Abschlag"},
        ]})
        self.assertTrue(created["active"])
        self.assertEqual(result["rule"]["id"], created["id"])
        self.assertEqual(self.coordinator.store.save_count, 1)
        self.assertEqual(self.coordinator.refresh_count, 1)

    def test_rule_post_updates_only_editable_fields(self):
        original = self.coordinator.store.data["rules"][0]
        created_at = original["created_at"]

        result = asyncio.run(
            self.http.RuleView().post(
                self._request({"label": "  Geänderte   Regel  ", "priority": 300}),
                "rule-1",
            )
        )

        updated = self.coordinator.store.data["rules"][0]
        self.assertEqual(updated["id"], "rule-1")
        self.assertEqual(updated["created_at"], created_at)
        self.assertEqual(updated["label"], "Geänderte Regel")
        self.assertEqual(updated["priority"], 300)
        self.assertNotEqual(updated["updated_at"], "2026-09-01T08:00:00+00:00")
        self.assertEqual(result["rule"]["id"], "rule-1")
        self.assertEqual(self.coordinator.store.save_count, 1)

    def test_invalid_rule_post_does_not_mutate_or_save(self):
        before = deepcopy(self.coordinator.store.data)
        invalid = deepcopy(self.coordinator.store.data["rules"][0]["allocations"])
        invalid[0]["target"] = "person.unknown"

        with self.assertRaises(self.bad_request):
            asyncio.run(
                self.http.RuleView().post(
                    self._request({"allocations": invalid}),
                    "rule-1",
                )
            )

        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)

    def test_rule_archive_sets_active_false_without_deleting(self):
        result = asyncio.run(
            self.http.RuleView().post(
                self._request({"active": False}),
                "rule-1",
            )
        )

        rules = self.coordinator.store.data["rules"]
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0]["id"], "rule-1")
        self.assertFalse(rules[0]["active"])
        self.assertFalse(result["rule"]["active"])
        self.assertEqual(self.coordinator.store.save_count, 1)

    def test_rules_export_returns_selected_editable_rules_without_display_fields(self):
        self.coordinator.store.data["rules"][0]["counterparty_account"] = "AT123456789012345678"
        result = asyncio.run(
            self.http.RuleExportView().post(
                self._request({"rule_ids": ["rule-1"]})
            )
        )

        self.assertEqual(result["version"], 2)
        self.assertEqual(len(result["rules"]), 1)
        exported = result["rules"][0]
        self.assertEqual(exported["label"], "Bestehende Regel")
        self.assertIn({"counterparty_account": "AT123456789012345678"}, exported["conditions"]["items"])
        self.assertNotIn("id", exported)
        self.assertNotIn("account", exported)
        self.assertNotIn("conflict_rule_ids", exported)

    def test_rules_import_appends_rules_with_new_ids(self):
        payload = {
            "version": 1,
            "rules": [
                {
                    "label": "Importierte Regel",
                    "active": True,
                    "priority": 120,
                    "account_id": "account-1",
                    "counterparty": "Import AG",
                    "purpose_contains": None,
                    "direction": "expense",
                    "counterparty_account": None,
                    "amount_min": None,
                    "amount_max": None,
                    "allocations": [{"target": "household", "share_percent": 100}],
                }
            ],
        }

        result = asyncio.run(self.http.RuleImportView().post(self._request(payload)))

        self.assertEqual(result["imported"], 1)
        self.assertEqual(len(self.coordinator.store.data["rules"]), 2)
        imported = self.coordinator.store.data["rules"][-1]
        self.assertEqual(imported["label"], "Importierte Regel")
        self.assertNotEqual(imported["id"], "rule-1")
        self.assertEqual(self.coordinator.store.save_count, 1)

    def test_rules_import_skips_duplicates_in_file_and_existing_store(self):
        existing = self.http._rule_export_payload(self.coordinator.store.data["rules"][0])
        new_rule = {
            "label": "Neue Importregel",
            "active": True,
            "priority": 120,
            "account_id": "account-1",
            "counterparty": "Neue Firma",
            "purpose_contains": None,
            "direction": "expense",
            "counterparty_account": None,
            "amount_min": None,
            "amount_max": None,
            "allocations": [{"target": "household", "share_percent": 100}],
        }
        result = asyncio.run(
            self.http.RuleImportView().post(
                self._request({"version": 1, "rules": [existing, existing, new_rule]})
            )
        )

        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["skipped_duplicates"], 2)
        self.assertEqual(len(self.coordinator.store.data["rules"]), 2)
        self.assertEqual(self.coordinator.store.data["rules"][-1]["label"], "Neue Importregel")
        self.assertEqual(self.coordinator.store.save_count, 1)

    def test_rules_import_validates_all_rules_before_mutating(self):
        before = deepcopy(self.coordinator.store.data)
        payload = {
            "version": 1,
            "rules": [
                {
                    "label": "Gültige Regel",
                    "active": True,
                    "priority": 120,
                    "account_id": "account-1",
                    "counterparty": "Import AG",
                    "purpose_contains": None,
                    "direction": None,
                    "counterparty_account": None,
                    "amount_min": None,
                    "amount_max": None,
                    "allocations": [{"target": "household", "share_percent": 100}],
                },
                {
                    "label": "Ungültige Regel",
                    "active": True,
                    "priority": 120,
                    "account_id": "account-1",
                    "counterparty": None,
                    "purpose_contains": None,
                    "direction": None,
                    "counterparty_account": None,
                    "amount_min": None,
                    "amount_max": None,
                    "allocations": [{"target": "person.unknown", "share_percent": 100}],
                },
            ],
        }

        with self.assertRaises(self.bad_request):
            asyncio.run(self.http.RuleImportView().post(self._request(payload)))

        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)

    def test_rules_delete_removes_selected_rules(self):
        second = deepcopy(self.coordinator.store.data["rules"][0])
        second["id"] = "rule-2"
        self.coordinator.store.data["rules"].append(second)

        result = asyncio.run(
            self.http.RulesView().delete(self._request({"rule_ids": ["rule-1", "rule-2"]}))
        )

        self.assertEqual(result["deleted"], 2)
        self.assertEqual(self.coordinator.store.data["rules"], [])
        self.assertEqual(self.coordinator.store.save_count, 1)

    def test_rules_delete_rejects_unknown_rule_without_mutating(self):
        before = deepcopy(self.coordinator.store.data)

        with self.assertRaises(self.not_found):
            asyncio.run(
                self.http.RulesView().delete(
                    self._request({"rule_ids": ["rule-1", "rule-missing"]})
                )
            )

        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)

    def test_from_booking_requires_resolved_booking(self):
        before = deepcopy(self.coordinator.store.data)

        with self.assertRaises(self.bad_request):
            asyncio.run(
                self.http.RuleFromBookingView().post(
                    self._request({}),
                    "booking-unresolved",
                )
            )

        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)

    def test_from_resolved_booking_creates_rule_template(self):
        before = deepcopy(self.coordinator.store.data)

        result = asyncio.run(
            self.http.RuleFromBookingView().post(
                self._request({"label": "  Fio   Einkauf  "}),
                "booking-resolved",
            )
        )

        template = result["rule"]
        self.assertEqual(template["label"], "Fio Einkauf")
        self.assertEqual(template["account_id"], "account-1")
        self.assertEqual(template["counterparty"], "Tierladen GmbH")
        self.assertIsNone(template["purpose_contains"])
        self.assertEqual(
            [allocation["share_percent"] for allocation in template["allocations"]],
            [33.33, 66.67],
        )
        self.assertEqual(template["allocations"][0]["pet_id"], "pet-fio")
        self.assertEqual(
            template["allocations"][1]["project_id"], "project-renovation"
        )
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)

    def test_from_resolved_booking_allows_missing_counterparty(self):
        booking = next(
            item for item in self.coordinator.store.data["bookings"]
            if item["id"] == "booking-resolved"
        )
        booking["counterparty"] = ""
        booking["purpose"] = "Sparenzu POS 166,90 AT K1"

        result = asyncio.run(
            self.http.RuleFromBookingView().post(
                self._request({}),
                "booking-resolved",
            )
        )

        self.assertIsNone(result["rule"]["counterparty"])
        self.assertEqual(result["rule"]["label"], "Sparenzu POS 166,90 AT K1")

    def test_rules_get_masks_account_references(self):
        result = asyncio.run(self.http.RulesView().get(self._request()))

        account = result["rules"][0]["account"]
        self.assertEqual(account["label"], "Gemeinsames Girokonto")
        self.assertEqual(account["account_reference"], "…5678")
        self.assertEqual(account["iban_masked"], "•••• 5678")
        self.assertNotIn("AT123456789012345678", str(result))
        self.assertEqual(self.coordinator.store.save_count, 0)

    def test_rules_get_exposes_potential_conflict_partners(self):
        second = deepcopy(self.coordinator.store.data["rules"][0])
        second["id"] = "rule-2"
        self.coordinator.store.data["rules"].append(second)

        result = asyncio.run(self.http.RulesView().get(self._request()))

        rules = {rule["id"]: rule for rule in result["rules"]}
        self.assertEqual(rules["rule-1"]["conflict_rule_ids"], ["rule-2"])
        self.assertEqual(rules["rule-2"]["conflict_rule_ids"], ["rule-1"])

    def test_open_bookings_expose_cross_field_conflicts_in_history_and_rules(self):
        data = self.coordinator.store.data
        recipient = data["rules"][0]
        purpose = dict(
            recipient, id="rule-2", label="Wocheneinkauf",
            counterparty=None, purpose_contains="Einkauf",
        )
        data["rules"].append(purpose)
        booking = {
            "id": "first", "booking_date": "2026-01-02", "status": "unresolved",
            "account_id": "account-1", "counterparty": "Supermarkt Nord",
            "purpose": "EINKAUF Filiale", "amount": -15, "allocations": [],
        }
        data["bookings"] = [
            booking, dict(booking, id="second"),
            dict(booking, id="duplicate", status="duplicate"),
            dict(booking, id="resolved", status="resolved"),
            dict(booking, id="other", purpose="Sonstiges"),
        ]
        before = deepcopy(data)
        request = self._request()
        request.query = {"status": "open", "offset": "1", "limit": "2"}
        history = asyncio.run(self.http.BookingHistoryView().get(request))
        self.assertEqual(history["total"], 4)
        second, duplicate = history["bookings"]
        self.assertEqual(second["status"], "unresolved")
        self.assertEqual(second["conflicts"], ["rule-1", "rule-2"])
        self.assertNotIn("conflicts", duplicate)

        rules = asyncio.run(self.http.RulesView().get(request))["rules"]
        self.assertEqual(rules[0]["conflict_rule_ids"], ["rule-2"])
        self.assertEqual(rules[1]["conflict_rule_ids"], ["rule-1"])
        self.assertEqual([rule["open_conflict_count"] for rule in rules], [2, 2])
        self.assertEqual(data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)

        data["rules"].append(dict(recipient, id="winner", priority=101))
        rules = asyncio.run(self.http.RulesView().get(request))["rules"]
        self.assertTrue(all(not rule["conflict_rule_ids"] for rule in rules))
        self.assertTrue(all(rule["open_conflict_count"] == 0 for rule in rules))
        history = asyncio.run(self.http.BookingHistoryView().get(request))
        self.assertNotIn("conflicts", history["bookings"][0])

    def test_rule_party_choices_and_reapplication_keep_sender_separate_from_payee(self):
        data = self.coordinator.store.data
        data["rules"] = []
        prior, pending = data["bookings"]
        prior.update(sender=" Alex  Beispiel ", counterparty="Tierschutz Nord")
        pending.update(sender="alex beispiel", counterparty="Tierschutz Nord")
        other = {**pending, "id": "other", "sender": "Kim", "purpose": "private text"}
        data["bookings"].append(other)
        history = self.http.RulesView()
        self.assertNotIn("names", asyncio.run(history.get(self._request())))
        request = self._request()
        request.query = {"include_names": "1"}
        names = asyncio.run(history.get(request))["names"]
        self.assertEqual(names, {"sender": ["Alex Beispiel", "Kim"],
                                 "counterparty": ["Tierschutz Nord"], "recipient": ["Tierschutz Nord"]})
        payload = {"label": "Spenden", "priority": 150,
                   "conditions": {"operator": "and", "items": [
                       {"sender": "Alex Beispiel"}, {"counterparty": "Tierschutz"}]},
                   "allocations": [{"target": "household", "share_percent": 100}]}
        rule = asyncio.run(history.post(self._request(payload)))["rule"]
        self.assertEqual(rule["conditions"], payload["conditions"])
        result = asyncio.run(self.http.ApplyRulesView().post(self._request({})))
        self.assertEqual(result["applied"], 1)
        self.assertEqual(pending["matched_rule"]["rule_id"], rule["id"])
        self.assertEqual(other["status"], "unresolved")
        self.assertNotIn("matched_rule", prior)

    def test_nested_rule_masked_edit_export_and_reimport(self):
        payload = {
            "label": "Einkäufe", "priority": 120,
            "conditions": {"operator": "and", "items": [
                {"account_id": "account-1"},
                {"operator": "or", "items": [
                    {"sender": "Testperson"},
                    {"recipient": "Tierheim"},
                    {"counterparty_account": "TEST-REF-1234"},
                    {"purpose_contains": "Markt"},
                ]},
            ]},
            "allocations": [{"target": "household", "share_percent": 100}],
        }
        created = asyncio.run(self.http.RulesView().post(self._request(payload)))["rule"]
        self.assertNotIn("TEST-REF", str(created))
        self.assertIn("…1234", str(created))
        rule_id = created["id"]
        edit = {"label": "Einkauf", "conditions": created["conditions"]}
        updated = asyncio.run(self.http.RuleView().post(self._request(edit), rule_id))
        self.assertNotIn("TEST-REF", str(updated))
        exported = asyncio.run(self.http.RuleExportView().post(self._request({"rule_ids": [rule_id]})))
        self.assertEqual(exported["rules"][0]["conditions"], payload["conditions"])
        result = asyncio.run(self.http.RuleImportView().post(self._request(exported)))
        self.assertEqual(result["skipped_duplicates"], 1)
        exported["rules"][0]["label"] = "Neue Regel"
        result = asyncio.run(self.http.RuleImportView().post(self._request(exported)))
        self.assertEqual(result["imported"], 1)
        self.assertEqual(self.coordinator.store.data["rules"][-1]["conditions"], payload["conditions"])

    def test_invalid_group_import_is_atomic(self):
        before = deepcopy(self.coordinator.store.data)
        for group in [
            {"operator": "or", "items": []},
            {"operator": "not", "items": [{"counterparty": "Test"}]},
            {"operator": "and", "items": [{"direction": "expense"}, {"operator": "or", "items": []}]},
            {"operator": "or", "items": [{"amount_min": -1}]},
            {"operator": "and", "items": [{"amount_min": 20}, {"amount_max": 10}]},
            {"operator": "and", "items": [{"account_id": "missing"}]},
            {"operator": "or", "items": [{"purpose_contains": " "}]},
            {"operator": "or", "items": [{"counterparty_account": "…1234"}]},
        ]:
            invalid = {"label": "Test", "conditions": group,
                       "allocations": [{"target": "household", "share_percent": 100}]}
            request = self._request({"version": 2, "rules": [self._valid_rule_payload(), invalid]})
            with self.subTest(group=group), self.assertRaises(self.bad_request):
                asyncio.run(self.http.RuleImportView().post(request))
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)

    def test_rule_conditions_round_trip_and_counterparty_account_is_masked(self):
        payload = self._valid_rule_payload()
        payload.update({
            "counterparty_account": "AT123456789012345678",
            "direction": "expense",
            "amount_min": 40,
            "amount_max": 50,
        })
        created = asyncio.run(self.http.RulesView().post(self._request(payload)))
        response_rule = created["rule"]
        self.assertEqual(response_rule["counterparty_account"], "…5678")
        self.assertEqual(response_rule["direction"], "expense")
        self.assertEqual(response_rule["amount_min"], 40.0)
        self.assertEqual(response_rule["amount_max"], 50.0)
        self.assertNotIn("AT123456789012345678", str(created))
        self.assertIn(
            {"counterparty_account": "AT123456789012345678"},
            self.coordinator.store.data["rules"][-1]["conditions"]["items"],
        )

    def test_opaque_id_collision_round_trips_get_update_and_deactivation(self):
        rule_id = "ab12cdef0123456789abcdef01234567"
        self.assertEqual(len(rule_id), 32)
        account_id = "account-cd34abcd01234567"
        self.coordinator.store.data["accounts"][0]["id"] = account_id
        payload = self._valid_rule_payload()
        payload["account_id"] = account_id
        with patch.object(self.http, "uuid4", return_value=types.SimpleNamespace(hex=rule_id)):
            created = asyncio.run(self.http.RulesView().post(self._request(payload)))
        self.assertEqual(created["rule"]["id"], rule_id)
        before = deepcopy(self.coordinator.store.data)
        result = asyncio.run(self.http.RulesView().get(self._request()))
        listed = result["rules"][-1]
        self.assertEqual(listed["id"], rule_id)
        self.assertEqual(listed["account_id"], account_id)
        self.assertEqual(listed["account"]["id"], account_id)
        self.assertNotIn("AT123456789012345678", str(result))
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 1)
        updated = asyncio.run(self.http.RuleView().post(
            self._request({"label": "Edited", "account_id": listed["account_id"]}), listed["id"],
        ))
        deactivated = asyncio.run(self.http.RuleView().post(
            self._request({"active": False}), updated["rule"]["id"],
        ))
        self.assertEqual(deactivated["rule"]["id"], rule_id)
        self.assertFalse(self.coordinator.store.data["rules"][-1]["active"])
        self.assertEqual(self.coordinator.store.save_count, 3)

    def test_redaction_preserves_only_validated_opaque_identifier_fields(self):
        opaque = "ab12cdef0123456789abcdef01234567"
        iban = "DE89370400440532013000"
        original = {
            "id": opaque, "suggestion": {"rule_id": opaque}, "conflicts": [opaque],
            "account_id": iban, "metadata": {"id": iban},
            "iban": opaque, "account": opaque, "account_reference": opaque,
            "note": opaque, "history": [iban, {"note": iban}],
        }
        before = deepcopy(original)
        result = self.http._response_payload(original)
        self.assertEqual(result["id"], opaque)
        self.assertEqual(result["suggestion"]["rule_id"], opaque)
        self.assertEqual(result["conflicts"], [opaque])
        self.assertNotIn(iban, str(result))
        for field in ("iban", "account", "account_reference", "note"):
            self.assertNotEqual(result[field], opaque)
        self.assertEqual(original, before)

    def test_rule_text_limits_at_boundaries(self):
        for field, limit in (("label", 120), ("counterparty", 160), ("purpose_contains", 160)):
            for length in (limit - 1, limit, limit + 1):
                with self.subTest(field=field, length=length):
                    payload = self._valid_rule_payload()
                    payload[field] = "x" * length
                    before = deepcopy(self.coordinator.store.data)
                    saves, refreshes = self.coordinator.store.save_count, self.coordinator.refresh_count
                    if length <= limit:
                        result = asyncio.run(self.http.RulesView().post(self._request(payload)))
                        self.assertEqual(result["rule"][field], "x" * length)
                    else:
                        with self.assertRaises(self.bad_request):
                            asyncio.run(self.http.RulesView().post(self._request(payload)))
                        self.assertEqual(self.coordinator.store.data, before)
                        self.assertEqual(self.coordinator.store.save_count, saves)
                        self.assertEqual(self.coordinator.refresh_count, refreshes)

    def test_priority_bounds_on_create_and_update(self):
        for priority in (-1, 1001, 1.5, True, "100", None, 0, 1000):
            for update in (False, True):
                with self.subTest(priority=priority, update=update):
                    payload = self._valid_rule_payload()
                    payload["priority"] = priority
                    before = deepcopy(self.coordinator.store.data)
                    saves, refreshes = self.coordinator.store.save_count, self.coordinator.refresh_count
                    request = self._request({"priority": priority} if update else payload)
                    call = self.http.RuleView().post(request, "rule-1") if update else self.http.RulesView().post(request)
                    if type(priority) is int and 0 <= priority <= 1000:
                        self.assertEqual(asyncio.run(call)["rule"]["priority"], priority)
                    else:
                        with self.assertRaises(self.bad_request):
                            asyncio.run(call)
                        self.assertEqual(self.coordinator.store.data, before)
                        self.assertEqual(self.coordinator.store.save_count, saves)
                        self.assertEqual(self.coordinator.refresh_count, refreshes)

    def test_percentages_reject_out_of_bounds_and_extra_precision_without_writes(self):
        for shares in ((0.001, 99.999), (0.009, 99.991), (0.011, 99.989), (99.999, 0.001),
                       (-0.01, 100.01), (0, 100),
                       (True, 99), (float("inf"), 0), (float("nan"), 100)):
            for update in (False, True):
                with self.subTest(shares=shares, update=update):
                    payload = self._valid_rule_payload()
                    payload["allocations"] = [
                        {"target": target, "share_percent": share}
                        for target, share in zip(("household", "person.alex"), shares)
                    ]
                    before = deepcopy(self.coordinator.store.data)
                    saves, refreshes = self.coordinator.store.save_count, self.coordinator.refresh_count
                    with self.assertRaises(self.bad_request):
                        if update:
                            asyncio.run(self.http.RuleView().post(self._request(payload), "rule-1"))
                        else:
                            asyncio.run(self.http.RulesView().post(self._request(payload)))
                    self.assertEqual(self.coordinator.store.data, before)
                    self.assertEqual(self.coordinator.store.save_count, saves)
                    self.assertEqual(self.coordinator.refresh_count, refreshes)

    def test_percentages_accept_hundredths_at_boundaries(self):
        for shares in ((0.01, 99.99), (33.33, 66.67), (100,)):
            with self.subTest(shares=shares):
                payload = self._valid_rule_payload()
                payload["allocations"] = [
                    {"target": target, "share_percent": share}
                    for target, share in zip(("household", "person.alex"), shares)
                ]
                result = asyncio.run(self.http.RulesView().post(self._request(payload)))
                self.assertEqual([row["share_percent"] for row in result["rule"]["allocations"]], list(shares))

    def test_corrected_booking_draft_is_validated_and_saved_without_changing_source(self):
        booking = self.coordinator.store.data["bookings"][0]
        booking["amount"] = -1000
        booking["account_id"] = "missing-account"
        booking["allocations"][0].update(amount=0.01, target="person.missing", pet_id="missing-pet")
        booking["allocations"][1]["amount"] = 999.99
        self.coordinator.store.data["catalogs"]["categories"][0]["active"] = False
        before = deepcopy(self.coordinator.store.data)
        with self.assertRaises(self.bad_request):
            asyncio.run(self.http.RuleFromBookingView().post(self._request({}), booking["id"]))
        draft = self.http.rule_payload_from_booking(booking)
        self.assertEqual(draft["allocations"][0]["share_percent"], 0)
        with self.assertRaises(self.bad_request):
            asyncio.run(self.http.RulesView().post(self._request(draft)))
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)
        draft["account_id"] = None
        draft["allocations"][0].update(
            target="household", share_percent=0.01, category_id=None, pet_id=None,
        )
        draft["allocations"][1]["share_percent"] = 99.99
        result = asyncio.run(self.http.RulesView().post(self._request(draft)))
        self.assertEqual(result["rule"]["allocations"][0]["share_percent"], 0.01)
        self.assertEqual(self.coordinator.store.data["bookings"], before["bookings"])
        self.assertEqual(self.coordinator.store.data["rules"][:-1], before["rules"])
        self.assertEqual(self.coordinator.store.save_count, 1)
        self.assertEqual(self.coordinator.refresh_count, 1)

    def test_rule_writes_and_projection_require_authentication_without_mutation(self):
        before = deepcopy(self.coordinator.store.data)
        calls = (
            self.http.RulesView().post(self._request(self._valid_rule_payload(), authenticated=False)),
            self.http.RuleView().post(self._request({"active": False}, authenticated=False), "rule-1"),
            self.http.RuleFromBookingView().post(self._request({}, authenticated=False), "booking-resolved"),
            self.http.BookingDeleteView().delete(self._request({"booking_ids": ["booking-resolved"]}, authenticated=False)),
            self.http.UnresolvedBookingsView().get(self._request(authenticated=False)),
        )
        for call in calls:
            with self.assertRaises(self.unauthorized):
                asyncio.run(call)
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)

    def test_rules_get_does_not_repair_malformed_store(self):
        self.coordinator.store.data["rules"] = {"invalid": True}
        before = deepcopy(self.coordinator.store.data)

        result = asyncio.run(self.http.RulesView().get(self._request()))

        self.assertEqual(result["rules"], [])
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)


    def test_booking_details_expose_unresolved_context_and_source(self):
        result = asyncio.run(
            self.http.BookingDetailsView().get(
                self._request(authenticated=True), "booking-unresolved"
            )
        )

        self.assertEqual(result["booking"]["id"], "booking-unresolved")
        self.assertEqual(result["details"]["status"], "unresolved")
        self.assertIn("source_data", result)
        self.assertEqual(result["source_data"]["record"]["kind"], "mt940_transaction")
        self.assertEqual(result["account"]["label"], "Gemeinsames Girokonto")
        self.assertNotIn("AT123456789012345678", str(result))

    def test_booking_details_mask_real_parser_account_references_without_store_mutation(self):
        mt940_source = self.http.parse_mt940_records(
            ":20:STATEMENT\n:25:BANK-ACCOUNT-42-SECRET\n"
            ":61:2609020902D1,00NTRFREF\n"
        )[0].source_data
        camt_source = self.http.parse_camt053_records(
            """<Document><BkToCstmrStmt><Stmt>
              <Acct><Id><IBAN>AT123456789012345678</IBAN></Id></Acct>
              <Ntry><Amt Ccy="EUR">1.00</Amt><CdtDbtInd>DBIT</CdtDbtInd>
                <BookgDt><Dt>2026-09-02</Dt></BookgDt><NtryDtls><TxDtls>
                  <RltdPties><DbtrAcct><Id><Othr><Id>CAMT-ACCOUNT-SECRET</Id></Othr></Id></DbtrAcct></RltdPties>
                </TxDtls></NtryDtls></Ntry>
            </Stmt></BkToCstmrStmt></Document>"""
        )[0].source_data
        self.coordinator.store.data["bookings"][0]["source_data"] = mt940_source
        self.coordinator.store.data["bookings"][1]["source_data"] = camt_source
        before = deepcopy(self.coordinator.store.data)

        mt940_result = asyncio.run(
            self.http.BookingDetailsView().get(self._request(), "booking-resolved")
        )
        camt_result = asyncio.run(
            self.http.BookingDetailsView().get(self._request(), "booking-unresolved")
        )

        mt940_text = json.dumps(mt940_result, ensure_ascii=False)
        camt_text = json.dumps(camt_result, ensure_ascii=False)
        self.assertNotIn("BANK-ACCOUNT-42-SECRET", mt940_text)
        self.assertNotIn("AT123456789012345678", camt_text)
        self.assertNotIn("CAMT-ACCOUNT-SECRET", camt_text)
        self.assertEqual(self.coordinator.store.data, before)

    def test_booking_details_include_unresolved_rule_reason(self):
        result = asyncio.run(
            self.http.BookingDetailsView().get(self._request(), "booking-unresolved")
        )

        self.assertEqual(
            result["details"]["reason"],
            "Keine aktive Regel passt zu dieser Buchung.",
        )

    def test_booking_details_include_reason_from_suggested_rule(self):
        booking = self.coordinator.store.data["bookings"][1]
        booking.update(counterparty="Supermarkt", purpose="Einkauf")

        result = asyncio.run(
            self.http.BookingDetailsView().get(self._request(), "booking-unresolved")
        )

        self.assertEqual(
            result["details"]["reason"],
            result["details"]["suggestion"]["reason"],
        )

    def test_booking_details_include_reason_for_invalid_rule_reference(self):
        self.coordinator.store.data["catalogs"]["categories"][0]["active"] = False
        self.coordinator.store.data["bookings"][1].update(
            counterparty="Supermarkt", purpose="Einkauf"
        )

        result = asyncio.run(
            self.http.BookingDetailsView().get(self._request(), "booking-unresolved")
        )

        self.assertIn("Kategorie-ID", result["details"]["reason"])

    def test_booking_details_use_fallback_for_missing_or_invalid_rule_reason(self):
        with patch.object(
            self.http,
            "rule_suggestion",
            return_value={"status": "conflict", "suggestion": None, "conflicts": []},
        ):
            missing = asyncio.run(
                self.http.BookingDetailsView().get(
                    self._request(), "booking-unresolved"
                )
            )
        self.assertEqual(
            missing["details"]["reason"],
            "Mehrere aktive Regeln mit gleicher Priorität passen zu dieser Buchung.",
        )

        with patch.object(
            self.http,
            "rule_suggestion",
            return_value={
                "status": "unresolved",
                "suggestion": None,
                "conflicts": [],
                "reason": {"invalid": True},
            },
        ):
            invalid = asyncio.run(
                self.http.BookingDetailsView().get(
                    self._request(), "booking-unresolved"
                )
            )
        self.assertEqual(
            invalid["details"]["reason"],
            "Für diese Buchung liegt kein gültiger Prüfgrund vor.",
        )

    def test_booking_mutation_responses_project_out_source_data(self):
        async def async_refresh():
            self.coordinator.refresh_count += 1

        self.coordinator.async_refresh = async_refresh

        assignment = asyncio.run(
            self.http.BookingAssignmentView().post(
                self._request({"targets": ["household"]}), "booking-unresolved"
            )
        )
        self.assertNotIn("source_data", assignment["booking"])

        allocation = asyncio.run(
            self.http.BookingAllocationsView().post(
                self._request({
                    "allocations": [{"target": "household", "amount": 15.0}]
                }),
                "booking-unresolved",
            )
        )
        self.assertNotIn("source_data", allocation["booking"])

        unresolve = asyncio.run(
            self.http.BookingUnresolveView().post(
                self._request({}), "booking-resolved"
            )
        )
        self.assertNotIn("source_data", unresolve["booking"])
        self.assertIn("source_data", self.coordinator.store.data["bookings"][0])

    def test_booking_details_expose_resolved_allocations_and_rule(self):
        self.coordinator.store.data["bookings"][0]["matched_rule"] = {
            "rule_id": "rule-1",
            "rule_label": "Supermarkt Haushalt",
        }

        result = asyncio.run(
            self.http.BookingDetailsView().get(
                self._request(authenticated=True), "booking-resolved"
            )
        )

        self.assertEqual(result["details"]["status"], "resolved")
        self.assertEqual(result["details"]["allocations"][0]["target"], "household")
        self.assertEqual(result["details"]["matched_rule"]["rule_label"], "Supermarkt Haushalt")

    def test_booking_details_require_authentication(self):
        with self.assertRaises(self.unauthorized):
            asyncio.run(
                self.http.BookingDetailsView().get(
                    self._request(authenticated=False), "booking-unresolved"
                )
            )

    def test_booking_details_return_not_found_for_unknown_id(self):
        with self.assertRaises(self.not_found):
            asyncio.run(
                self.http.BookingDetailsView().get(
                    self._request(), "booking-missing"
                )
            )

    def test_booking_details_mark_legacy_booking_without_source(self):
        self.coordinator.store.data["bookings"] = [{
            "id": "legacy-booking",
            "status": "unresolved",
            "allocations": [],
        }]

        result = asyncio.run(
            self.http.BookingDetailsView().get(self._request(), "legacy-booking")
        )

        self.assertIn("source_data", result)
        self.assertIsNone(result["source_data"])

    def test_booking_lists_do_not_expose_source_data(self):
        unresolved = asyncio.run(self.http.UnresolvedBookingsView().get(self._request()))
        resolved = asyncio.run(self.http.ResolvedBookingsView().get(self._request()))

        self.assertNotIn("source_data", unresolved["bookings"][0])
        self.assertNotIn("source_data", resolved["bookings"][0])

    def test_booking_lists_and_details_expose_sender_separately(self):
        self.coordinator.store.data["bookings"][0]["sender"] = "Absender resolved"
        self.coordinator.store.data["bookings"][1]["sender"] = "Absender unresolved"

        unresolved = asyncio.run(self.http.UnresolvedBookingsView().get(self._request()))
        resolved = asyncio.run(self.http.ResolvedBookingsView().get(self._request()))
        details = asyncio.run(
            self.http.BookingDetailsView().get(self._request(), "booking-unresolved")
        )

        self.assertEqual(unresolved["bookings"][0]["sender"], "Absender unresolved")
        self.assertEqual(resolved["bookings"][0]["sender"], "Absender resolved")
        self.assertEqual(details["booking"]["sender"], "Absender unresolved")

    def test_resolved_booking_details_fill_missing_parties_from_internal_accounts(self):
        self.coordinator.store.data["accounts"].append({
            "id": "account-savings",
            "label": "Tagesgeldkonto",
            "iban": "AT999999999999999999",
            "account_reference": "AT999999999999999999",
            "bank": "Testbank",
            "owner_targets": [],
            "active": True,
        })
        camt_source = self.http.parse_camt053_records(
            """<Document><BkToCstmrStmt><Stmt>
              <Acct><Id><IBAN>AT123456789012345678</IBAN></Id></Acct>
              <Ntry><Amt Ccy="EUR">15.00</Amt><CdtDbtInd>DBIT</CdtDbtInd>
                <BookgDt><Dt>2026-09-17</Dt></BookgDt><NtryDtls><TxDtls>
                  <RltdPties>
                    <DbtrAcct><Id><IBAN>AT123456789012345678</IBAN></Id></DbtrAcct>
                    <CdtrAcct><Id><IBAN>AT999999999999999999</IBAN></Id></CdtrAcct>
                  </RltdPties>
                </TxDtls></NtryDtls></Ntry>
            </Stmt></BkToCstmrStmt></Document>"""
        )[0].source_data
        camt_source["format"] = "CAMT.053"
        source_snapshot = deepcopy(camt_source)
        self.coordinator.store.data["bookings"][0].update(
            counterparty="",
            sender=None,
            amount=-15.0,
            source_data=camt_source,
        )

        result = asyncio.run(
            self.http.BookingDetailsView().get(self._request(), "booking-resolved")
        )

        self.assertEqual(result["booking"]["sender"], "Gemeinsames Girokonto")
        self.assertEqual(result["booking"]["counterparty"], "Tagesgeldkonto")
        self.assertEqual(
            self.coordinator.store.data["bookings"][0]["source_data"],
            source_snapshot,
        )

    def test_internal_camt_transfer_exposes_both_configured_accounts(self):
        self.coordinator.store.data["accounts"].append({
            "id": "account-savings",
            "label": "Tagesgeldkonto",
            "iban": "AT999999999999999999",
            "account_reference": "AT999999999999999999",
            "bank": "Testbank",
            "owner_targets": [],
            "active": True,
        })
        camt_source = self.http.parse_camt053_records(
            """<Document><BkToCstmrStmt><Stmt>
              <Acct><Id><IBAN>AT123456789012345678</IBAN></Id></Acct>
              <Ntry><Amt Ccy="EUR">15.00</Amt><CdtDbtInd>DBIT</CdtDbtInd>
                <BookgDt><Dt>2026-09-17</Dt></BookgDt><NtryDtls><TxDtls>
                  <RltdPties>
                    <DbtrAcct><Id><IBAN>AT123456789012345678</IBAN></Id></DbtrAcct>
                    <CdtrAcct><Id><IBAN>AT999999999999999999</IBAN></Id></CdtrAcct>
                  </RltdPties>
                </TxDtls></NtryDtls></Ntry>
            </Stmt></BkToCstmrStmt></Document>"""
        )[0].source_data
        camt_source["format"] = "CAMT.053"
        self.coordinator.store.data["bookings"][0]["source_data"] = camt_source
        self.coordinator.store.data["bookings"][1]["source_data"] = camt_source

        unresolved = asyncio.run(self.http.UnresolvedBookingsView().get(self._request()))
        resolved = asyncio.run(self.http.ResolvedBookingsView().get(self._request()))
        details = asyncio.run(
            self.http.BookingDetailsView().get(self._request(), "booking-unresolved")
        )

        for booking in (unresolved["bookings"][0], resolved["bookings"][0]):
            self.assertEqual(booking["booking_accounts"]["sender"]["label"], "Gemeinsames Girokonto")
            self.assertEqual(booking["booking_accounts"]["recipient"]["label"], "Tagesgeldkonto")
        self.assertEqual(
            details["booking"]["booking_accounts"]["recipient"]["label"],
            "Tagesgeldkonto",
        )

    def test_internal_camt_transfer_uses_bank_specific_agent_account_references(self):
        self.coordinator.store.data["accounts"].append({
            "id": "account-giro",
            "label": "Girokonto",
            "iban": "AT050350350350350350",
            "account_reference": "AT050350350350350350",
            "bank": "Testbank",
            "owner_targets": [],
            "active": True,
        })
        camt_source = self.http.parse_camt053_records(
            """<Document><BkToCstmrStmt><Stmt>
              <Acct><Id><IBAN>AT123456789012345678</IBAN></Id></Acct>
              <Ntry><Amt Ccy="EUR">0.04</Amt><CdtDbtInd>CRDT</CdtDbtInd>
                <BookgDt><Dt>2026-09-17</Dt></BookgDt><NtryDtls><TxDtls>
                  <RltdPties />
                  <RltdAgts>
                    <DbtrAgt><FinInstnId><Othr><Id>AT050350350350350350</Id></Othr></FinInstnId></DbtrAgt>
                    <CdtrAgt><FinInstnId><Othr><Id>AT050350350350350350</Id></Othr></FinInstnId></CdtrAgt>
                  </RltdAgts>
                </TxDtls></NtryDtls></Ntry>
            </Stmt></BkToCstmrStmt></Document>"""
        )[0].source_data
        camt_source["format"] = "CAMT.053"
        self.coordinator.store.data["bookings"][0].update(
            amount=0.04,
            source_data=camt_source,
        )

        result = asyncio.run(self.http.ResolvedBookingsView().get(self._request()))

        booking = result["bookings"][0]
        self.assertEqual(booking["booking_accounts"]["sender"]["label"], "Girokonto")
        self.assertEqual(
            booking["booking_accounts"]["recipient"]["label"],
            "Gemeinsames Girokonto",
        )

    def test_camt_booking_without_counterparty_account_keeps_statement_account(self):
        camt_source = self.http.parse_camt053_records(
            """<Document><BkToCstmrStmt><Stmt>
              <Acct><Id><IBAN>AT123456789012345678</IBAN></Id></Acct>
              <Ntry><Amt Ccy="EUR">0.04</Amt><CdtDbtInd>CRDT</CdtDbtInd>
                <BookgDt><Dt>2026-09-17</Dt></BookgDt><NtryDtls><TxDtls>
                  <RltdPties />
                </TxDtls></NtryDtls></Ntry>
            </Stmt></BkToCstmrStmt></Document>"""
        )[0].source_data
        camt_source["format"] = "CAMT.053"
        self.coordinator.store.data["bookings"][0].update(
            amount=0.04,
            counterparty="",
            sender=None,
            source_data=camt_source,
        )

        result = asyncio.run(self.http.ResolvedBookingsView().get(self._request()))

        booking_accounts = result["bookings"][0]["booking_accounts"]
        self.assertIsNone(booking_accounts["sender"])
        self.assertEqual(booking_accounts["recipient"]["label"], "Gemeinsames Girokonto")


class UnresolvedRuleProjectionTests(unittest.TestCase):
    setUp = RuleViewTests.setUp
    _request = RuleViewTests._request

    def test_unresolved_list_exposes_account_label_and_masked_reference(self):
        booking = {
            "id": "booking-account-display",
            "status": "unresolved",
            "account_id": "account-1",
            "account_reference": "AT123456789012345678",
            "counterparty": "Offene Buchung",
            "amount": -15.0,
            "allocations": [],
        }
        self.coordinator.store.data["bookings"] = [booking]

        body = asyncio.run(self.http.UnresolvedBookingsView().get(self._request()))

        projected = body["bookings"][0]
        self.assertEqual(projected["account_label"], "Gemeinsames Girokonto")
        self.assertEqual(projected["account_reference"], "…5678")
        self.assertNotIn("AT123456789012345678", str(body))

    def test_unresolved_list_exposes_suggestion_without_mutating_store(self):
        booking = {
            "id": "booking-1",
            "status": "unresolved",
            "account_id": "account-giro",
            "counterparty": "Supermarkt AG",
            "purpose": "Einkauf",
            "amount": -42.37,
            "allocations": [],
        }
        self.coordinator.store.data["accounts"] = [{"id": "account-giro"}]
        self.coordinator.store.data["bookings"] = [booking]
        self.coordinator.store.data["rules"] = [{
            "id": "rule-1",
            "label": "Supermarkt",
            "active": True,
            "priority": 100,
            "account_id": "account-giro",
            "counterparty": "Supermarkt AG",
            "purpose_contains": None,
            "allocations": [{
                "target": "household",
                "share_percent": 100.0,
                "area_id": None,
                "category_id": None,
                "project_id": None,
                "pet_id": None,
            }],
        }]
        before = deepcopy(self.coordinator.store.data)

        body = asyncio.run(self.http.UnresolvedBookingsView().get(self._request()))

        self.assertEqual(body["bookings"][0]["status"], "suggested")
        self.assertEqual(body["bookings"][0]["suggestion"]["rule_id"], "rule-1")
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)


    def test_conflicting_rules_are_visible_without_selection(self):
        booking = {
            "id": "booking-1",
            "status": "unresolved",
            "account_id": "account-1",
            "counterparty": "Supermarkt",
            "purpose": "Einkauf",
            "amount": -42.37,
            "allocations": [],
        }
        second_rule = deepcopy(self.coordinator.store.data["rules"][0])
        second_rule["id"] = "rule-2"
        self.coordinator.store.data["bookings"] = [booking]
        self.coordinator.store.data["rules"].append(second_rule)
        before = deepcopy(self.coordinator.store.data)

        body = asyncio.run(self.http.UnresolvedBookingsView().get(self._request()))

        projected = body["bookings"][0]
        self.assertEqual(projected["status"], "conflict")
        self.assertEqual(set(projected["conflicts"]), {"rule-1", "rule-2"})
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)

    def test_invalid_rule_reference_stays_unresolved_with_reason(self):
        booking = {
            "id": "booking-1",
            "status": "unresolved",
            "account_id": "account-1",
            "counterparty": "Supermarkt",
            "purpose": "Einkauf",
            "amount": -42.37,
            "allocations": [],
        }
        self.coordinator.store.data["catalogs"]["categories"][0]["active"] = False
        self.coordinator.store.data["bookings"] = [booking]
        before = deepcopy(self.coordinator.store.data)

        body = asyncio.run(self.http.UnresolvedBookingsView().get(self._request()))

        projected = body["bookings"][0]
        self.assertEqual(projected["status"], "unresolved")
        self.assertIn("Kategorie-ID", projected["reason"])
        self.assertIn("Bestehende Regel", projected["reason"])
        self.assertIsNone(projected["suggestion"])
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)

    def test_invalid_top_rule_does_not_fall_back_in_projection(self):
        rule = self.coordinator.store.data["rules"][0]
        fallback = deepcopy(rule)
        fallback.update(id="rule-fallback", priority=10)
        fallback["allocations"][0]["category_id"] = None
        self.coordinator.store.data["rules"].append(fallback)
        self.coordinator.store.data["catalogs"]["categories"][0]["active"] = False
        self.coordinator.store.data["bookings"][1]["counterparty"] = "Supermarkt"
        before = deepcopy(self.coordinator.store.data)
        result = asyncio.run(self.http.UnresolvedBookingsView().get(self._request()))
        projected = result["bookings"][0]
        self.assertEqual(projected["status"], "unresolved")
        self.assertIsNone(projected["suggestion"])
        self.assertIn("Kategorie-ID", projected["reason"])
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)

    def test_projection_preserves_colliding_ids_and_redacts_matching_reason(self):
        rule = self.coordinator.store.data["rules"][0]
        rule["id"] = "ab12cdef0123456789abcdef01234567"
        account = self.coordinator.store.data["accounts"][0]
        account["id"] = "account-cd34abcd01234567"
        account["label"] = "Giro DE89370400440532013000"
        rule["account_id"] = account["id"]
        rule["purpose_contains"] = "DE89370400440532013000"
        booking = self.coordinator.store.data["bookings"][1]
        booking.update(account_id=account["id"], counterparty="Supermarkt", purpose="Details " * 100 + rule["purpose_contains"])
        before = deepcopy(self.coordinator.store.data)
        result = asyncio.run(self.http.UnresolvedBookingsView().get(self._request()))
        projected = result["bookings"][0]
        self.assertEqual(projected["account_id"], account["id"])
        self.assertEqual(projected["suggestion"]["rule_id"], rule["id"])
        self.assertIn("Verwendungszweck", projected["suggestion"]["reason"])
        self.assertIn("Giro", projected["suggestion"]["reason"])
        self.assertNotIn("DE89370400440532013000", str(result))
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)

    def test_resolved_booking_is_not_returned_by_unresolved_view(self):
        self.coordinator.store.data["bookings"] = [{
            "id": "booking-resolved",
            "status": "resolved",
            "allocations": [],
        }]
        before = deepcopy(self.coordinator.store.data)

        body = asyncio.run(self.http.UnresolvedBookingsView().get(self._request()))

        self.assertEqual(body["bookings"], [])
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)

class AutomaticRuleApplicationTests(unittest.TestCase):
    setUp = RuleViewTests.setUp
    _request = RuleViewTests._request

    def test_saved_group_survives_reload_and_applies_once_per_matching_booking(self):
        data = self.coordinator.store.data
        original = deepcopy(data["bookings"][0])
        data["rules"] = []
        booking = data["bookings"][1]
        booking.update(counterparty="Laden Nord", purpose="Abholung")
        data["bookings"].extend([
            dict(booking, id="alternative", counterparty="Andere Firma", purpose="Versand"),
            dict(booking, id="income", amount=15),
            dict(booking, id="other-account", account_id="another"),
        ])
        payload = {
            "label": "Bestellung", "priority": 120,
            "conditions": {"operator": "and", "items": [
                {"account_id": "account-1"}, {"direction": "expense"},
                {"operator": "or", "items": [
                    {"counterparty": "Laden"}, {"purpose_contains": "Abholung"},
                    {"purpose_contains": "Versand"},
                ]},
            ]},
            "allocations": [{"target": "household", "share_percent": 100}],
        }
        created = asyncio.run(self.http.RulesView().post(self._request(payload)))["rule"]
        self.assertEqual(booking["status"], "unresolved")
        data["rules"] = storage.normalize_current_store_data(data, "Test")["rules"]
        result = asyncio.run(self.http.ApplyRulesView().post(self._request({})))
        self.assertEqual((result["applied"], result["conflicts"], result["unresolved"]), (2, 0, 2))
        self.assertEqual(data["bookings"][0], original)
        for matched in data["bookings"][1:3]:
            self.assertEqual(matched["matched_rule"]["rule_id"], created["id"])
            self.assertEqual(len(matched["allocations"]), 1)
        self.assertIn("Versand", data["bookings"][2]["matched_rule"]["reason"])
        self.assertNotIn("Laden", data["bookings"][2]["matched_rule"]["reason"])
        self.assertTrue(all(b["status"] == "unresolved" for b in data["bookings"][3:]))

    def test_apply_rules_resolves_only_unique_matches_and_reports_conflicts(self):
        unique = {
            "id": "booking-unique",
            "status": "unresolved",
            "account_id": "account-1",
            "counterparty": "Supermarkt",
            "purpose": "Einkauf",
            "amount": -42.37,
            "allocations": [],
        }
        conflict = deepcopy(unique)
        conflict.update(id="booking-conflict", purpose="Konflikt")
        second_rule = deepcopy(self.coordinator.store.data["rules"][0])
        second_rule.update(id="rule-2", purpose_contains="Konflikt")
        self.coordinator.store.data["bookings"] = [unique, conflict]
        self.coordinator.store.data["rules"].append(second_rule)

        result = asyncio.run(
            self.http.ApplyRulesView().post(self._request({}))
        )

        self.assertEqual(result["applied"], 1)
        self.assertEqual(result["conflicts"], 1)
        self.assertEqual(result["unresolved"], 0)
        self.assertEqual(unique["status"], "resolved")
        self.assertEqual(unique["matched_rule"]["rule_id"], "rule-1")
        self.assertEqual(conflict["status"], "unresolved")
        self.assertEqual(conflict["allocations"], [])
        self.assertEqual(self.coordinator.store.save_count, 1)

    def test_resolved_view_lists_manual_and_rule_resolved_bookings(self):
        resolved = self.coordinator.store.data["bookings"][0]
        resolved["matched_rule"] = {
            "rule_id": "rule-1",
            "rule_label": "Bestehende Regel",
            "reason": "Konto und Zahlungsempfänger stimmen überein.",
            "applied_at": "2026-09-17T10:00:00+00:00",
        }

        result = asyncio.run(
            self.http.ResolvedBookingsView().get(self._request())
        )

        self.assertEqual([booking["id"] for booking in result["bookings"]], ["booking-resolved"])
        self.assertEqual(result["bookings"][0]["matched_rule"]["rule_id"], "rule-1")
        self.assertEqual(self.coordinator.store.save_count, 0)

    def test_unresolve_returns_booking_to_review_and_clears_rule_metadata(self):
        booking = self.coordinator.store.data["bookings"][0]
        booking["matched_rule"] = {
            "rule_id": "rule-1",
            "rule_label": "Bestehende Regel",
            "reason": "Treffer",
            "applied_at": "2026-09-17T10:00:00+00:00",
        }
        before_refreshes = self.coordinator.refresh_count

        result = asyncio.run(
            self.http.BookingUnresolveView().post(
                self._request({}),
                "booking-resolved",
            )
        )

        self.assertEqual(result["booking"]["status"], "unresolved")
        self.assertEqual(booking["allocations"], [])
        self.assertIsNone(booking["matched_rule"])
        self.assertEqual(self.coordinator.store.save_count, 1)
        self.assertEqual(self.coordinator.refresh_count, before_refreshes + 1)

    def test_delete_removes_selected_bookings_and_refreshes_data(self):
        result = asyncio.run(
            self.http.BookingDeleteView().delete(
                self._request({"booking_ids": ["booking-resolved", "booking-unresolved"]})
            )
        )

        self.assertEqual(result["deleted"], 2)
        self.assertEqual(self.coordinator.store.data["bookings"], [])
        self.assertEqual(self.coordinator.store.save_count, 1)
        self.assertEqual(self.coordinator.refresh_count, 1)

    def test_delete_rejects_unknown_booking_without_mutating_store(self):
        before = deepcopy(self.coordinator.store.data)

        with self.assertRaises(self.not_found):
            asyncio.run(
                self.http.BookingDeleteView().delete(
                    self._request({"booking_ids": ["booking-missing"]})
                )
            )

        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.save_count, 0)
        self.assertEqual(self.coordinator.refresh_count, 0)


class RuleRegistrationTests(unittest.TestCase):
    def test_async_setup_registers_authenticated_rule_views(self):
        http, _, _, _, _ = _load_http_module()
        registered = []
        hass = types.SimpleNamespace(
            data={},
            http=types.SimpleNamespace(register_view=registered.append),
        )

        with patch.dict(sys.modules, {"custom_components.finanzplaner.http": http}):
            asyncio.run(finanzplaner.async_setup(hass, {}))

        for view in (
            http.RulesView,
            http.RuleSuggestionsView,
            http.RuleView,
            http.RuleFromBookingView,
            http.RuleExportView,
            http.RuleImportView,
            http.PredictionView,
            http.AssistLogView,
            http.BookingAssistView,
            http.BookingDetailsView,
            http.BookingDeleteView,
            http.BookingExportView,
        ):
            with self.subTest(view=view.__name__):
                self.assertIn(view, registered)
                self.assertIs(view.requires_auth, True)


if __name__ == "__main__":
    unittest.main()
