import asyncio
from copy import deepcopy
import importlib
import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from custom_components.finanzplaner.const import DOMAIN


def _load_http_module():
    class HTTPError(Exception):
        status_code = 400

        def __init__(self, *, text=""):
            super().__init__(text)
            self.text = text

    fake_web = types.ModuleType("aiohttp.web")
    for name in ("HTTPBadRequest", "HTTPNotFound", "HTTPUnauthorized"):
        setattr(fake_web, name, HTTPError)
    fake_web.Request = object
    fake_web.Response = object
    fake_web.FileField = object
    fake_aiohttp = types.ModuleType("aiohttp")
    fake_aiohttp.web = fake_web

    class HomeAssistantView:
        def json(self, payload):
            return payload

    fake_http = types.ModuleType("homeassistant.components.http")
    fake_http.HomeAssistantView = HomeAssistantView
    fake_homeassistant = types.ModuleType("homeassistant")
    fake_components = types.ModuleType("homeassistant.components")
    fake_coordinator = types.ModuleType("custom_components.finanzplaner.coordinator")
    fake_coordinator.FinanzplanerCoordinator = type("FinanzplanerCoordinator", (), {})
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
        return importlib.import_module("custom_components.finanzplaner.http")


class Request:
    def __init__(self, hass, query=None, payload=None, json_error=None):
        self.app = {"hass": hass}
        self.query = query or {}
        self._payload = payload
        self._json_error = json_error

    async def json(self):
        if self._json_error:
            raise self._json_error("invalid json")
        return self._payload


class Store:
    def __init__(self, data):
        self.data = data
        self.saves = 0
        self.revision = 0

    async def async_save(self):
        self.saves += 1
        self.revision += 1


class Coordinator:
    def __init__(self, data):
        self.store = Store(data)
        self.data = data
        self.refreshes = 0

    async def async_refresh_data(self):
        self.refreshes += 1

    async def async_refresh(self):
        self.refreshes += 1


class State:
    def __init__(self, entity_id):
        self.entity_id = entity_id
        self.domain = entity_id.split(".", 1)[0]


class States:
    def async_all(self):
        return [State("person.old"), State("person.new")]


class Hass:
    async def async_add_executor_job(self, job):
        return job()

    def __init__(self, coordinator):
        self.data = {DOMAIN: {"entry": coordinator}}
        self.states = States()


class BookingHistoryReportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = _load_http_module()

    def setUp(self):
        self.coordinator = Coordinator({
            "bookings": [
                {
                    "id": "booking-1", "booking_date": "2026-01-10", "amount": -12.34,
                    "purpose": "Rent January", "status": "resolved", "account_id": "account-1",
                    "allocations": [{"target": "person.old", "amount": 12.34, "category_id": "cat-rent"}],
                    "source_data": {"content_base64": "secret"},
                },
                {"id": "booking-2", "booking_date": "2026-02-10", "amount": -20,
                 "purpose": "Rent February", "status": "resolved", "account_id": "account-1", "allocations": []},
                {"id": "booking-3", "booking_date": "2026-02-10", "amount": -5,
                 "purpose": "Food", "status": "unresolved", "account_id": "account-2", "allocations": []},
                {"id": "booking-4", "booking_date": "2026-02-11", "amount": -5,
                 "purpose": "Food duplicate", "status": "duplicate", "account_id": "account-1", "allocations": []},
            ],
            "imports": [
                {"id": "import-rent", "filename": "rent.mt940", "accepted": 2, "content_base64": "secret"},
                {"id": "import-food", "filename": "food.mt940", "accepted": 1},
            ],
            "persons": [], "accounts": [
                {"id": "account-1", "label": "Gemeinsames Girokonto"},
                {"id": "account-2", "label": "Rücklagen"},
            ], "catalogs": {"categories": [], "areas": [], "projects": []},
        })
        self.http.FinanzplanerCoordinator = Coordinator
        self.hass = Hass(self.coordinator)

    def test_planning_read_and_detection_are_masked_and_never_save(self):
        view = self.http.PlanningView()
        self.assertTrue(view.requires_auth)
        data = self.coordinator.store.data
        before = deepcopy(data)
        result = asyncio.run(view.get(Request(self.hass, {"month": "2026-01"})))
        self.assertNotIn("source_data", str(result))
        self.assertNotIn("secret", str(result))
        detected = asyncio.run(view.post(Request(self.hass, payload={
            "action": "detect", "amount": "12,34", "direction": "expense",
        })))
        self.assertEqual(detected["match"]["date"], "2026-01-10")
        self.assertNotIn("source_data", detected["match"])
        self.assertEqual(self.coordinator.store.saves, 0)
        self.assertEqual(before, data)

    def test_planning_confirmation_saves_and_unresolve_detaches(self):
        data = self.coordinator.store.data
        data["plan_items"] = [{"id": "p", "name": "Rent", "amount": 12.34, "direction": "expense"}]
        view = self.http.PlanningView()
        asyncio.run(view.post(Request(self.hass, payload={
            "action": "link", "plan_item_id": "p", "booking_id": "booking-1",
        })))
        self.assertEqual(data["bookings"][0]["plan_item_id"], "p")
        self.assertEqual(self.coordinator.store.saves, 1)
        self.assertEqual(self.coordinator.refreshes, 1)
        asyncio.run(self.http.BookingUnresolveView().post(Request(self.hass), "booking-1"))
        self.assertNotIn("plan_item_id", data["bookings"][0])

    def test_booking_history_filters_and_paginates_without_exposing_source_bytes(self):
        response = asyncio.run(self.http.BookingHistoryView().get(
            Request(self.hass, {"q": "rent", "status": "resolved", "limit": "1"})
        ))
        self.assertEqual(response["total"], 2)
        self.assertEqual(len(response["bookings"]), 1)
        self.assertNotIn("source_data", response["bookings"][0])

    def test_booking_history_zero_limit_returns_all_matching_bookings(self):
        response = asyncio.run(self.http.BookingHistoryView().get(
            Request(self.hass, {"status": "resolved", "limit": "0"})
        ))
        self.assertEqual(response["limit"], 0)
        self.assertEqual(response["total"], 2)
        self.assertEqual([booking["id"] for booking in response["bookings"]], ["booking-1", "booking-2"])

    def test_open_status_includes_unresolved_and_duplicate_bookings(self):
        response = asyncio.run(self.http.BookingHistoryView().get(
            Request(self.hass, {"status": "open", "limit": "0"})
        ))

        self.assertEqual(response["total"], 2)
        self.assertEqual(
            [booking["id"] for booking in response["bookings"]],
            ["booking-3", "booking-4"],
        )

    def test_overview_review_count_matches_all_open_rows_across_months(self):
        self.coordinator.store.data["bookings"].append(
            {"id": "invalid", "booking_date": "bad-date", "status": "unresolved", "amount": 1}
        )
        history = asyncio.run(self.http.BookingHistoryView().get(
            Request(self.hass, {"status": "open", "limit": "1"})
        ))
        self.assertEqual(len(history["bookings"]), 1)
        self.assertEqual(history["total"], 2)
        for month, count, amount in (("2026-01", 0, 0), ("2026-02", 1, 5)):
            with self.subTest(month=month):
                overview = asyncio.run(self.http.OverviewView().get(
                    Request(self.hass, {"month": month})
                ))
                self.assertEqual(overview["unresolved_bookings"], history["total"])
                self.assertEqual(overview["unresolved_count"], count)
                self.assertEqual(overview["unresolved_total"], amount)

    def test_review_count_uses_live_store_even_before_coordinator_refresh(self):
        self.coordinator.store.data = {"bookings": []}
        overview = asyncio.run(self.http.OverviewView().get(Request(self.hass)))
        self.assertTrue(overview["demo"])
        self.assertEqual(overview["unresolved_bookings"], 0)

    def test_camt_credit_uses_creditor_as_recipient_but_keeps_debtor_for_rules(self):
        raw = """<Document><Stmt><Ntry>
            <Amt>15</Amt><CdtDbtInd>CRDT</CdtDbtInd><BookgDt><Dt>2026-02-10</Dt></BookgDt>
            <NtryDtls><TxDtls><RltdPties>
                <Dbtr><Pty><Nm>Testquelle</Nm></Pty></Dbtr>
                <Cdtr><Pty><Nm>Testziel</Nm></Pty></Cdtr>
            </RltdPties></TxDtls></NtryDtls>
        </Ntry></Stmt></Document>"""
        record = self.http.parse_camt053_records(raw)[0]
        row = self.http._booking_payload(record.booking, "account-1")
        row["source_data"] = {**record.source_data, "format": "CAMT.053"}
        self.coordinator.store.data["bookings"] = [row]
        for status in ("unresolved", "resolved"):
            row["status"] = status
            before = deepcopy(row)
            history = asyncio.run(self.http.BookingHistoryView().get(Request(self.hass)))
            details = asyncio.run(self.http.BookingDetailsView().get(Request(self.hass), row["id"]))
            for projected in (history["bookings"][0], details["booking"]):
                self.assertEqual(projected["sender"], "Testquelle")
                self.assertEqual(projected["counterparty"], "Testquelle")
                self.assertEqual(projected["recipient"], "Testziel")
                self.assertEqual(projected["booking_accounts"]["recipient"]["label"], "Gemeinsames Girokonto")
                self.assertNotIn("source_data", projected)
            self.assertEqual(row, before)
        for query in ("Testquelle", "Testziel"):
            found = asyncio.run(self.http.BookingHistoryView().get(Request(self.hass, {"q": query})))
            self.assertEqual(found["total"], 1)

    def test_missing_creditor_never_uses_sender_as_recipient(self):
        row = self.coordinator.store.data["bookings"][2]
        row.update(sender="Testquelle", counterparty="Testquelle", amount=10)
        for source in (None, {"format": "CAMT.053", "record": {"children": []}}):
            row["source_data"] = source
            details = asyncio.run(self.http.BookingDetailsView().get(Request(self.hass), row["id"]))
            self.assertIsNone(details["booking"]["recipient"])
            self.assertEqual(details["booking"]["booking_accounts"]["recipient"]["label"], "Rücklagen")

    def test_missing_counterparty_on_credit_is_not_the_statement_account(self):
        row = self.coordinator.store.data["bookings"][2]
        row.update(sender=None, counterparty="", amount=10)
        details = asyncio.run(self.http.BookingDetailsView().get(Request(self.hass), row["id"]))
        self.assertFalse(details["booking"]["counterparty"])
        self.assertEqual(details["booking"]["booking_accounts"]["recipient"]["label"], "Rücklagen")

    def test_booking_history_q_searches_configured_account_labels(self):
        response = asyncio.run(self.http.BookingHistoryView().get(
            Request(self.hass, {"q": "rücklagen"})
        ))
        self.assertEqual(response["total"], 1)
        self.assertEqual(response["bookings"][0]["id"], "booking-3")

    def test_booking_history_projects_live_target_status_and_label(self):
        response = asyncio.run(self.http.BookingHistoryView().get(Request(self.hass)))

        allocation = response["bookings"][0]["allocations"][0]
        self.assertEqual(allocation["target_status"], "available")
        self.assertEqual(allocation["target_label"], "person.old")

    def test_repair_targets_replaces_only_person_reference_and_preserves_amount(self):
        response = asyncio.run(self.http.BookingTargetRepairView().post(
            Request(self.hass, payload={"repairs": [{"from": "person.old", "to": "person.new"}]}),
            "booking-1",
        ))
        self.assertEqual(response["booking"]["allocations"][0]["amount"], 12.34)
        self.assertEqual(response["booking"]["allocations"][0]["target"], "person.new")
        self.assertEqual(response["booking"]["allocations"][0]["target_status"], "available")
        self.assertEqual(response["booking"]["allocations"][0]["target_label"], "person.new")
        self.assertEqual(self.coordinator.store.saves, 1)
        self.assertEqual(self.coordinator.refreshes, 1)

    def test_report_and_import_history_are_projected(self):
        report = asyncio.run(self.http.ReportView().get(
            Request(self.hass, {"from": "2026-01-01", "to": "2026-02-28", "view": "month"})
        ))
        self.assertIn("cashflow", report["report"])
        imports = asyncio.run(self.http.ImportHistoryView().get(Request(self.hass)))
        self.assertNotIn("content_base64", str(imports))
        self.assertEqual([item["id"] for item in imports["imports"]], ["import-rent", "import-food"])

    def test_import_history_delete_removes_selected_entries_and_preserves_bookings(self):
        response = asyncio.run(self.http.ImportHistoryView().delete(
            Request(self.hass, payload={"import_ids": ["import-rent"]})
        ))

        self.assertEqual(response["deleted"], 1)
        self.assertEqual([item["id"] for item in self.coordinator.store.data["imports"]], ["import-food"])
        self.assertEqual(len(self.coordinator.store.data["bookings"]), 4)
        self.assertEqual(self.coordinator.store.saves, 1)
        self.assertEqual(self.coordinator.refreshes, 1)

    def test_import_history_delete_rejects_unknown_entry_without_mutation(self):
        before = deepcopy(self.coordinator.store.data)

        with self.assertRaises(Exception) as context:
            asyncio.run(self.http.ImportHistoryView().delete(
                Request(self.hass, payload={"import_ids": ["import-missing", "import-rent"]})
            ))

        self.assertEqual(context.exception.text, "Ein oder mehrere Importe wurden nicht gefunden.")
        self.assertEqual(self.coordinator.store.data, before)
        self.assertEqual(self.coordinator.store.saves, 0)
        self.assertEqual(self.coordinator.refreshes, 0)

    def test_report_year_keeps_all_requested_months(self):
        response = asyncio.run(self.http.ReportView().get(
            Request(self.hass, {"from": "2026-01-01", "to": "2026-03-31", "view": "year"})
        ))
        self.assertEqual([item["month"] for item in response["report"]["cashflow"]], ["2026-01", "2026-02", "2026-03"])

    def test_report_cashflow_returns_chronological_series(self):
        response = asyncio.run(self.http.ReportView().get(
            Request(self.hass, {"from": "2026-01-01", "to": "2026-03-31", "view": "cashflow"})
        ))
        self.assertEqual(list(response["report"]), ["cashflow"])
        self.assertEqual([item["month"] for item in response["report"]["cashflow"]], ["2026-01", "2026-02", "2026-03"])

    def test_repair_targets_rejects_invalid_json_without_mutation(self):
        with self.assertRaises(Exception) as context:
            asyncio.run(self.http.BookingTargetRepairView().post(
                Request(self.hass, json_error=ValueError), "booking-1"
            ))
        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(self.coordinator.store.saves, 0)
        self.assertEqual(self.coordinator.refreshes, 0)

    def test_repair_targets_rejects_invalid_second_target_without_mutation(self):
        with self.assertRaises(Exception):
            asyncio.run(self.http.BookingTargetRepairView().post(
                Request(self.hass, payload={"repairs": [
                    {"from": "person.old", "to": "person.new"},
                    {"from": "person.new", "to": "person.missing"},
                ]}), "booking-1"
            ))
        self.assertEqual(self.coordinator.store.data["bookings"][0]["allocations"][0]["target"], "person.old")
        self.assertEqual(self.coordinator.store.saves, 0)
        self.assertEqual(self.coordinator.refreshes, 0)

    def test_repair_targets_rejects_empty_repairs_without_side_effects(self):
        with self.assertRaises(Exception):
            asyncio.run(self.http.BookingTargetRepairView().post(
                Request(self.hass, payload={"repairs": []}), "booking-1"
            ))
        self.assertEqual(self.coordinator.store.saves, 0)
        self.assertEqual(self.coordinator.refreshes, 0)


if __name__ == "__main__":
    unittest.main()
