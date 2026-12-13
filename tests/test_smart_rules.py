"""Local learning and evidence for reusable, reviewable Finanzplaner suggestions."""

from copy import deepcopy
from decimal import Decimal
import unittest

from custom_components.finanzplaner import core, smart_rules
from custom_components.finanzplaner.rule_learning import SimilarityModel


def booking(index, amount=20, target="household", **changes):
    return {"id": str(index), "counterparty": f"Markt {index}", "purpose": "",
            "booking_date": "2026-03-10", "amount": -amount, "account_id": "a",
            "status": "resolved", "allocations": [{"target": target, "amount": amount}],
            **changes}


class SmartRulesTests(unittest.TestCase):
    def setUp(self):
        self.refs = dict(accounts={"a": {}, "b": {}}, valid_targets={"household", "person.test"},
                         pets={"dog": {}}, catalogs={"categories": [{"id": "food"}]})
        self.rows = [booking(i, 20 + i) for i in range(3)]
        self.open = booking("open", 23, status="unresolved", allocations=[])

    def analyze(self, rows, rules=None, dismissed=None):
        return smart_rules.analyze(rows, rules or [], dismissed or [], **self.refs)

    def test_preview_uses_real_matcher_without_mutation_or_month_limit(self):
        rows = [*self.rows, {**self.open, "counterparty": "SUPERMARKT", "booking_date": "2025-01-03"},
                {**self.open, "id": "other", "account_id": "b"},
                {**self.open, "id": "income", "amount": 20}]
        before = deepcopy(rows)
        result = self.analyze(rows)
        self.assertEqual(rows, before)
        self.assertFalse(result["model_used"])
        self.assertEqual(list(result["hints"]), ["open"])
        item = result["suggestions"][0]
        broad, narrow = item["variants"]
        self.assertEqual((broad["hits"], broad["total"]), (3, 3))
        self.assertEqual(len(broad["open"]), 1)
        self.assertEqual(narrow["open"], [])
        self.assertEqual(broad["rule"]["priority"], 0)
        for variant in (broad, narrow):
            matching = [b["id"] for b in rows if b["status"] == "unresolved" and
                        core.rule_suggestion(b, [variant["rule"]], **self.refs)["status"] == "suggested"]
            self.assertEqual([b["id"] for b in variant["open"]], matching)
        self.assertFalse(self.analyze(rows, dismissed=[item["id"]])["hints"])

    def test_automatic_transfers_duplicates_and_existing_rules_are_not_training_data(self):
        rows = [*self.rows[:2], booking(4, matched_rule={"rule_id": "r"}), booking(5, transfer_id="t"),
                booking(6, status="duplicate"), booking(7, duplicate_of="0")]
        self.assertEqual(self.analyze(rows)["suggestions"], [])
        for priority in (0, 100):
            rule = {"id": "r", "active": True, "counterparty": "Markt", "priority": priority}
            result = self.analyze([*self.rows, self.open], [rule, {**rule, "id": "duplicate"}])
            self.assertEqual(result["suggestions"], [])
            self.assertEqual(result["hints"], {})

    def test_mixed_evidence_and_amount_ranges(self):
        rows = [*self.rows, booking(4, 21, "person.test")]
        self.assertFalse(self.analyze(rows)["suggestions"])
        rows[-1]["amount"] = -100
        rows[-1]["allocations"][0]["amount"] = 100
        item = self.analyze([*rows, self.open])["suggestions"][0]
        self.assertEqual(len(item["variants"]), 1)
        self.assertIn({"amount_max": 22.0}, item["variants"][0]["rule"]["conditions"]["items"])
        self.assertEqual(item["variants"][0]["open"], [])
        mostly = [booking(i) for i in range(9)] + [booking(10, target="person.test")]
        primary = self.analyze(mostly)["suggestions"][0]["variants"][0]
        self.assertEqual((primary["hits"], primary["total"]), (9, 10))
        self.assertEqual(primary["exceptions"][0]["id"], "10")

    def test_generic_bank_phrases_and_numbers_do_not_trigger_a_rule(self):
        rows = [booking(i, counterparty="SEPA Lastschrift", purpose=f"Belegnummer {i}")
                for i in range(5)]
        self.assertEqual(self.analyze(rows)["suggestions"], [])

    def test_purpose_and_split_are_validated_and_materialized_in_cents(self):
        rows = [booking(i, counterparty="", purpose=f"Beitrag Verein {i}", allocations=[
            {"target": "person.test", "amount": 10, "pet_id": "dog"},
            {"target": "household", "amount": 10, "category_id": "food"}
        ]) for i in range(3)]
        rows[0]["allocations"].reverse()
        rows.append({**self.open, "purpose": "Beitrag Verein 12", "amount": -10.01})
        result = self.analyze(rows)
        shares = result["hints"]["open"]["allocations"]
        self.assertEqual(sum(Decimal(str(a["amount"])) for a in shares), Decimal("10.01"))
        self.assertEqual(shares[0]["category_id"], "food")
        self.assertEqual(shares[1]["pet_id"], "dog")
        self.refs["pets"]["dog"]["active"] = False
        self.assertEqual(self.analyze(rows)["suggestions"], [])

    def test_learning_is_deterministic_and_does_not_override_ambiguous_evidence(self):
        rows = [booking(i, 20, purpose="Lebensmittel") for i in range(5)]
        rows += [booking(i, 100, "person.test", counterparty="Werkstatt", purpose="Reparatur")
                 for i in range(5, 10)]
        rows += [{**self.open, "purpose": "Reparatur", "counterparty": "Markt Werkstatt"}]
        result = self.analyze(rows)
        self.assertTrue(result["model_used"])
        self.assertEqual(result, self.analyze(rows))
        self.assertNotIn("open", result["hints"])
        samples = [row for row, _ in smart_rules._samples(rows, []) if row.split]
        model = SimilarityModel.fit(samples)
        self.assertGreater(model.score(samples[0], samples[1]), model.score(samples[0], samples[7]))
