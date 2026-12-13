"""Cross-check the same synthetic household in all projections."""

from copy import deepcopy
from datetime import date
import unittest

from custom_components.finanzplaner import core, storage


MONTH = "2026-12"
TODAY = date(2026, 12, 13)


def booking(key, amount, day=5, **changes):
    return {"id": key, "amount": amount, "booking_date": f"{MONTH}-{day:02}",
            "status": "resolved", "account_id": "a", "allocations": [], **changes}


def household():
    return {
        "accounts": [{"id": "a", "label": "Giro"}, {"id": "b", "label": "Sparen"}],
        "plan_items": [{"id": "p", "name": "Strom", "direction": "expense",
                        "amount": 100, "due_day": 5, "frequency_months": 1}],
        "bookings": [booking("one", -100)],
    }


class PlanningTests(unittest.TestCase):
    def test_v2_upgrade_preserves_links_and_v4_roundtrip(self):
        old = dict(household(), version=2)
        old["bookings"][0]["account_reference"] = "local"
        old["accounts"][1]["account_reference"] = "local"
        migrated = storage.migrate_store_data(old, "Test")
        self.assertEqual(migrated["version"], 4)
        self.assertEqual(migrated["bookings"][0]["account_id"], "a")
        self.assertEqual(migrated["scenarios"], [])
        self.assertEqual(migrated["goals"], [])
        migrated["bookings"][0]["plan_item_id"] = "p"
        migrated["accounts"][0]["balance_anchor"] = {"date": "2026-12-01", "amount": 200}
        self.assertEqual(storage.normalize_current_store_data(migrated, "Test"), migrated)

    def test_monthly_projections_agree(self):
        data = household()
        data["bookings"] += [
            booking("again", -100, status="duplicate"),
            booking("open", -50, status="unresolved"),
            booking("open2", 50, status="unresolved"),
            booking("nov", 400, status="unresolved", booking_date="2026-11-30"),
        ]
        for result in (core.overview_values(data, MONTH),
                       core.overview_period(data, date(2026, 12, 1), date(2026, 12, 31))):
            self.assertEqual(result["actual"], -100)
            self.assertEqual(result["unresolved_total"], 100)
            self.assertEqual(result["unresolved_count"], 2)
        details = core.overview_details(data, MONTH)
        self.assertEqual(details["trend"]["actual"][-1], -100)
        self.assertEqual(details["household"]["expenses"], -100)
        self.assertEqual(details["comparison"]["areas"][0]["actual"], -100)

    def test_next_payment_ignores_past_and_uses_concrete_amount(self):
        data = household()
        data["plan_items"].extend([
            dict(data["plan_items"][0], id="q", due_date="2026-12-29", amount=600, frequency_months=12),
            dict(data["plan_items"][0], id="m", due_day=15, amount=70),
        ])
        self.assertEqual(core.overview_values(data, MONTH, today=TODAY)["next_major_payment"], "2026-12-29")
        self.assertIsNone(core.overview_values(household(), MONTH, today=TODAY)["next_major_payment"])

    def test_exact_first_date_including_pending_and_ignoring_transfers(self):
        from custom_components.finanzplaner.planning import detect_start
        data = household()
        data["bookings"] += [
            booking("credit", 100, 1), booking("duplicate", -100, 2, status="duplicate"),
            booking("transfer", -100, 3, transfer_id="other"),
            booking("first", -100, 4, status="unresolved"),
        ]
        before = deepcopy(data)
        match = detect_start(data, {"amount": "100,00", "direction": "expense"})["match"]
        self.assertEqual(match["date"], "2026-12-04")
        self.assertEqual(match["id"], "first")
        self.assertIsNone(detect_start(data, {"amount": 101, "direction": "income"})["match"])
        self.assertEqual(data, before)

    def test_history_at_due_date_preserves_previous_months(self):
        payload = dict(household()["plan_items"][0])
        del payload["id"]
        payload["amounts"] = [{"valid_from": "2026-12-06", "amount": "110,12"},
                              {"valid_from": "2026-11-05", "amount": 99}]
        item = core.validate_plan_item_payload(payload, set())
        self.assertEqual(core.plan_item_month_values(item, "2026-10"), (0, 0))
        self.assertEqual(core.plan_item_month_values(item, "2026-11"), (-99, -99))
        self.assertEqual(core.plan_item_month_values(item, "2026-12"), (-99, -99))
        self.assertEqual(core.plan_item_month_values(item, "2027-01"), (-110.12, -110.12))
        payload["amounts"] *= 2
        with self.assertRaises(ValueError):
            core.validate_plan_item_payload(payload, set())

    def test_reconciliation_partial_close_and_undo(self):
        from custom_components.finanzplaner.planning import apply_action, monthly_bookings, payments
        data = household()
        events = payments(data, MONTH, TODAY)
        self.assertTrue(events[0]["overdue"])
        self.assertEqual(monthly_bookings(data, MONTH, events)[0]["suggestion"], "p")
        data["bookings"] = [booking("one", -60), booking("two", -37)]
        command = {"action": "link", "plan_item_id": "p", "booking_id": "one"}
        apply_action(data, command, TODAY)
        self.assertEqual(payments(data, MONTH, TODAY)[0]["remaining"], -40)
        self.assertEqual(core.overview_values(data, MONTH)["forecast"], -137)
        apply_action(data, dict(command, booking_id="two", settled=True), TODAY)
        self.assertEqual(payments(data, MONTH, TODAY)[0]["status"], "Abweichung")
        self.assertEqual(core.overview_values(data, MONTH)["forecast"], -97)
        self.assertEqual(core.overview_details(data, MONTH)["trend"]["forecast"][-1], -97)
        self.assertEqual(core.overview_values(data, "2027-01")["forecast"], -100)
        apply_action(data, {"action": "unlink", "booking_id": "two"}, TODAY)
        self.assertEqual(payments(data, MONTH, TODAY)[0]["remaining"], -40)

    def test_transfer_neutral_and_reversible(self):
        from custom_components.finanzplaner.planning import apply_action
        data = household()
        data["bookings"].append(booking("other", 100, account_id="b"))
        cmd = {"action": "transfer", "booking_id": "one", "other_id": "other"}
        before = deepcopy(data)
        apply_action(data, cmd, TODAY)
        self.assertEqual(core.overview_details(data, MONTH)["household"]["expenses"], 0)
        self.assertEqual(core.cashflow_series(data, TODAY.replace(day=1), TODAY)[0]["income"], 0)
        with self.assertRaises(ValueError):
            apply_action(data, cmd, TODAY)
        apply_action(data, {"action": "unlink", "booking_id": "other"}, TODAY)
        self.assertEqual(before, data)

    def test_detected_mid_month_start_with_no_due_day(self):
        item = {"direction": "expense", "amount": 55,
                "amounts": [{"valid_from": "2026-12-17", "amount": 55},
                            {"valid_from": "2027-01-21", "amount": 66}]}
        self.assertEqual(core.plan_item_month_values(item, "2026-11"), (0, 0))
        self.assertEqual(core.plan_item_month_values(item, MONTH), (-55, -55))
        self.assertEqual(core.plan_item_month_values(item, "2027-01"), (-66, -66))

    def test_energy_once_per_allocation_pv_net_and_year(self):
        from custom_components.finanzplaner.planning import energy
        data = household()
        data["plan_items"][0].update(area="Energie", category="Strom")
        data["bookings"][0]["allocations"] = [
            {"area": "Energie", "category": "Strom", "amount": 80},
            {"project": "PV-Anlage", "category": "Strom", "amount": 20},
        ]
        data["bookings"].append(booking("pv", 50, booking_date="2026-01-01",
                                        allocations=[{"project": "PV-Anlage", "amount": 50}]))
        result = energy(data, MONTH)
        self.assertEqual(result["pv_net"], 30)
        self.assertEqual(sum(row["expense"] for row in result["groups"]), -100)
        self.assertEqual(sum(row["plan"] for row in result["groups"]), -100)

    def test_balances_horizon_and_budget_warning(self):
        from custom_components.finanzplaner.planning import apply_action, liquidity, warnings
        data = household()
        data["bookings"] += [booking("dup", -100, status="duplicate"),
                             booking("check", -11, status="unresolved"), booking("extra", -1)]
        for account in ("a", "b"):
            apply_action(data, {"action": "balance", "account_id": account,
                                "date": "2026-12-01", "amount": 150}, TODAY)
        result = liquidity(data, TODAY)
        self.assertEqual(result["current"], 188)
        self.assertEqual(result["end"], -12)
        self.assertEqual(result["days"][0]["date"], TODAY.isoformat())
        alerts = warnings(data, TODAY, core.overview_values(data, MONTH))
        self.assertTrue(alerts["over_budget"]["active"])
        self.assertEqual(alerts["payment_due"]["overdue"], 1)
        apply_action(data, {"action": "clear_balance", "account_id": "a"}, TODAY)
        self.assertIsNone(liquidity(data, TODAY)["end"])

    def test_goal_follows_link_and_scenario_never_changes_baseline(self):
        from custom_components.finanzplaner.planning import apply_action, workspace
        data = household()
        data["plan_items"][0].update(direction="saving")
        apply_action(data, {"action": "goal", "date": "2026-12-01", "name": "Reise",
                            "opening": 25, "target": 200, "plan_item_id": "p"}, TODAY)
        apply_action(data, {"action": "link", "plan_item_id": "p", "booking_id": "one"}, TODAY)
        apply_action(data, {"action": "scenario", "start": MONTH, "end": MONTH,
                            "name": "Bonus", "amount": 300}, TODAY)
        result = workspace(data, MONTH, TODAY)
        self.assertEqual(result["goals"][0]["saved"], 125)
        months = result["annual"]["months"]
        self.assertEqual(months[-1], {"month": MONTH, "baseline": -100, "variants": [200]})
        self.assertEqual(months[0]["variants"], [-100])
        self.assertEqual(core.overview_values(data, MONTH)["forecast"], -100)
        self.assertEqual(core.overview_details(data, MONTH)["household"]["savings"], -100)
        apply_action(data, {"action": "unlink", "booking_id": "one"}, TODAY)
        self.assertEqual(workspace(data, MONTH, TODAY)["goals"][0]["saved"], 25)

    def test_invalid_actions_leave_store_unchanged(self):
        from custom_components.finanzplaner.planning import apply_action
        data = household()
        data["bookings"].append(booking("other", 100))
        before = deepcopy(data)
        for payload in [
            {"action": "link", "booking_id": "other", "plan_item_id": "p"},
            {"action": "transfer", "booking_id": "one", "other_id": "other"},
            {"action": "balance", "account_id": "a", "date": "2026-12-01", "amount": "NaN"},
            {"action": "scenario", "name": "Test", "start": "2026-05", "end": "2026-04", "amount": 1},
        ]:
            with self.assertRaises(ValueError):
                apply_action(data, payload, TODAY)
            self.assertEqual(data, before)
