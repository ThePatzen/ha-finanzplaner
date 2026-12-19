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

    def unknown_payee(self):
        examples = [booking(i, counterparty=name, purpose=f"{item} Tierfutter", allocations=[
            {"target": "person.test", "amount": 5, "pet_id": "dog", "category_id": "food"},
            {"target": "household", "amount": 15, "category_id": "food"},
        ]) for i, (name, item) in enumerate([
            ("Zoowelt", "Kauf"), ("Tierladen", "Paket"), ("Landhandel", "Bestellung"),
        ])]
        return [*examples, {**self.open, "counterparty": "Neuer Laden", "purpose": "Tierfutter Hund",
                            "amount": -21.01}]

    def test_communication_from_card_text_and_distinct_hierarchical_assist_choices(self):
        self.refs["catalogs"]["categories"] = [
            {"id": "tel", "label": "Kommunikation"}, {"id": "shop", "label": "Shopping"},
            {"id": "online", "label": "Amazon", "parent_id": "shop"}, {"id": "direct", "label": "Amazon"},
        ]
        row = {**self.open, "counterparty": "", "purpose": "E-COMM 10:35HOT TELEKOM"}
        result = smart_rules.analyze([row], [], set(), booking_assist=True, **self.refs)
        self.assertEqual(result["hints"]["open"]["category_id"], "tel")
        query = result["booking_requests"]["open"]
        self.assertFalse(query.needs_topic)
        self.assertIn("Mobilfunk", query.summary)
        self.assertIn("Shopping › Amazon", query.summary)
        self.assertIn("K4 Amazon", query.summary)
        self.assertEqual(query.names, {"merchant": "HOT TELEKOM"})
        self.assertNotIn("HOT TELEKOM", query.prompt())
        for text in ("HOT", "HOTEL", "Buchung 999TELEKOM", "SPARENZU 10:35HOT TELEKOM"):
            self.assertFalse(self.analyze([{**row, "purpose": text}])["hints"])
        self.assertFalse(self.analyze([{**row, "amount": 20}])["hints"])

    def test_history_ranks_three_categories_and_detects_a_regular_payment(self):
        self.refs["catalogs"]["categories"] = [{"id": name, "label": name} for name in "ABCD"]
        rows = [booking(i, amount, counterparty="Anbieter GmbH", purpose=f"Beleg {i}", booking_date=day,
                        allocations=[{"target": "household", "amount": amount, "category_id": key}])
                for i, (day, key, amount) in enumerate((
                    ("2026-03-01", "B", 10), ("2026-02-01", "B", 10),
                    ("2026-02-03", "A", 30), ("2026-01-03", "C", 40), ("2026-03-10", "D", 80)))]
        current = {**self.open, "counterparty": "Anbieter", "amount": -10, "booking_date": "2026-04-01"}
        options = self.analyze(rows + [current])["predictions"]["open"]
        self.assertEqual(len(options), 3)
        self.assertEqual((options[0]["source"], options[0]["category_id"]), ("recurring", "B"))
        self.assertIn("monatlich", options[0]["reason"])
        self.assertNotIn("allocations", options[0])
        for changes in ({"account_id": "b"}, {"counterparty": "Anderer"}, {"transfer_id": "t"},
                        {"duplicate_of": "cancel"}, {"amount": 12}):
            self.assertFalse(self.analyze(rows + [{**current, **changes}])["predictions"])

    def test_card_fingerprint_preserves_roundups_and_requires_precise_atm_format(self):
        self.refs["catalogs"]["categories"] = [{"id": "cash", "label": "Bargeld"}, {"id": "shop", "label": "Einkauf"}]
        for text in ("SB-AUSZAHLUNG", "AUTOMAT 123456 K2 03.04. 09:00"):
            self.assertEqual(self.analyze([{**self.open, "purpose": text}])["hints"]["open"]["category_id"], "cash")
        for text in ("Parkautomat", "Automat", "AUTOMAT TEST"):
            self.assertFalse(self.analyze([{**self.open, "purpose": text}])["hints"])
        prior = booking("old", counterparty="", purpose="E-COMM 12:45MUSTERLADEN 345",
                        allocations=[{"target": "household", "amount": 20, "category_id": "shop"}])
        row = {**self.open, "counterparty": "", "purpose": "E-COMM 19:23MUSTERLADEN 234"}
        self.assertEqual(self.analyze([prior, row])["predictions"]["open"][0]["category_id"], "shop")
        self.assertFalse(self.analyze([prior, {**row, "purpose": "SPARENZU " + row["purpose"]}])["predictions"])

    def test_roundups_never_create_a_purchase_rule_or_vote_on_a_regular_purchase(self):
        rows = [booking(i, counterparty="Beispiel", purpose=f"SPARENZU Tierhandel Beispiel {i}")
                for i in range(4)]
        current = {**self.open, "counterparty": "Anderer", "purpose": "Tierhandel Beispiel"}
        result = self.analyze([*rows, current])
        self.assertNotIn("open", result["hints"])
        self.assertNotIn("open", result["predictions"])
        self.assertTrue(all(not option["open"] for suggestion in result["suggestions"]
                            for option in suggestion["variants"]))
        reverse = self.analyze([*self.rows, {**self.open, "purpose": "SPAREN ZU Markt"}])
        self.assertFalse(reverse["hints"])
        self.assertFalse(reverse["suggestions"])

    def test_shared_payment_text_does_not_replace_a_different_known_merchant(self):
        old = booking("old", counterparty="Anbieter Nord", purpose="Wartungsvertrag",
                      allocations=[{"target": "household", "amount": 20, "category_id": "food"}])
        row = {**self.open, "counterparty": "Anbieter West", "purpose": "Wartungsvertrag"}
        self.assertNotIn("open", self.analyze([old, row])["predictions"])

    def test_refund_needs_merchant_and_unique_prior_payment_in_date_window(self):
        old = booking("old", counterparty="Beispiel", booking_date="2026-02-20",
                      allocations=[{"target": "household", "amount": 20, "category_id": "food"}])
        row = {**self.open, "counterparty": "Beispiel", "amount": 20, "purpose": "Retoure"}
        result = self.analyze([old, row])["predictions"]["open"][0]
        self.assertEqual(result["source"], "refund")
        self.assertIn("20.02.2026", result["reason"])
        self.assertFalse(self.analyze([old, {**old, "id": "second"}, row])["predictions"])
        for changes in ({"amount": 21}, {"booking_date": "2027-03-01"}, {"counterparty": "Anderer"}):
            self.assertFalse(self.analyze([old, {**row, **changes}])["predictions"])

    def test_correction_of_keyword_and_rejection_are_negative_examples(self):
        self.refs["catalogs"]["categories"] = [{"id": "cash", "label": "Bargeld"},
                                                {"id": "food", "label": "Lebensmittel"}]
        old = booking("old", counterparty="Billa", allocations=[
            {"target": "household", "amount": 20, "category_id": "cash"}])
        row = {**self.open, "counterparty": "Billa"}
        feedback = {"old": {"choice": {"source": "keyword", "category_id": "food"}}}
        result = smart_rules.analyze([old, row], [], set(), feedback=feedback, **self.refs)
        self.assertNotIn("open", result["hints"])
        self.assertEqual([x["category_id"] for x in result["predictions"]["open"]], ["cash"])
        feedback["open"] = {"rejected": [{"source": "merchant", "category_id": "cash"}]}
        result = smart_rules.analyze([old, row], [], set(), feedback=feedback, **self.refs)
        self.assertNotIn("open", result["predictions"])

    def test_keywords_match_active_categories_without_training_and_only_return_safe_evidence(self):
        self.refs["catalogs"]["categories"] = [
            {"id": "fuel", "label": "Kraftstoff"}, {"id": "salary", "label": "Gehalt"},
            {"id": "vet", "label": "Tierarzt"}, {"id": "food", "label": "Lebensmittel"},
            {"id": "custom", "label": "Musik Schule"},
        ]
        for field, text, amount, category, term in (
            ("purpose", "Beleg 4711 DIESEL privat", -50, "fuel", "Diesel"),
            ("purpose", "Verein Musik-Schule Juni", -10, "custom", "Musik Schule"),
            ("counterparty", "Tierärztin Mustermann", -75, "vet", "Tierärztin"),
            ("counterparty", "BILLA PLUS", -20, "food", "Billa"),
            ("purpose", "Lohnzahlung Mai", 500, "salary", "Lohnzahlung"),
        ):
            with self.subTest(field=field, text=text):
                row = {**self.open, "counterparty": "", field: text, "amount": amount}
                before = deepcopy(row)
                result = self.analyze([row])
                self.assertEqual(row, before)
                self.assertEqual(result["hints"]["open"], {
                    "source": "keyword", "category_id": category, "term": term, "field": field,
                })
                self.assertFalse(result["suggestions"])
                self.assertEqual(result["training_count"], 0)

    def test_keywords_do_not_guess_from_substrings_wrong_direction_or_competing_categories(self):
        self.refs["catalogs"]["categories"] = [
            {"id": "power", "label": "Strom"}, {"id": "rent", "label": "Miete"},
            {"id": "salary", "label": "Gehalt"}, {"id": "bank", "label": "Überweisung"},
            {"id": "old", "label": "Apotheke", "active": False},
        ]
        for text in ("Mieterstrom", "Strom123", "Miete und Stromabschlag", "Gehalt",
                     "Apotheke", "Überweisung 22", "Diesel"):
            with self.subTest(text=text):
                self.assertFalse(self.analyze([{**self.open, "purpose": text}])["hints"])
        row = {**self.open, "purpose": "Stromabschlag"}
        self.assertEqual(self.analyze([row])["hints"]["open"]["category_id"], "power")
        for change in ({"status": "duplicate"}, {"transfer_id": "t"}, {"amount": 20}):
            self.assertFalse(self.analyze([{**row, **change}])["hints"])
        rule = {"active": True, "purpose_contains": "Strom", "priority": 0}
        self.assertFalse(self.analyze([row], [rule])["hints"])

    def test_keywords_prefer_specific_subcategory_and_respect_manual_evidence(self):
        self.refs["catalogs"]["categories"] = [
            {"id": "animals", "label": "Haustiere"},
            {"id": "food", "label": "Tierfutter", "parent_id": "animals"},
            {"id": "other", "label": "Sonstiges"},
        ]
        row = {**self.open, "counterparty": "Haustiere", "purpose": "Hundefutter"}
        self.assertEqual(self.analyze([row])["hints"]["open"]["category_id"], "food")
        prior = booking("old", counterparty="Haustiere", purpose="Hundefutter",
                        allocations=[{"target": "household", "amount": 20, "category_id": "other"}])
        self.assertFalse(self.analyze([prior, row])["hints"])
        self.refs["catalogs"]["categories"][0]["active"] = False
        self.assertFalse(self.analyze([row])["hints"])

    def test_unknown_payee_gets_cent_accurate_draft_without_a_rule(self):
        rows = self.unknown_payee()
        before = deepcopy(rows)
        result = self.analyze(rows)
        self.assertEqual(rows, before)
        self.assertFalse(result["suggestions"])
        hint = result["hints"]["open"]
        self.assertEqual((hint["source"], hint["hits"], hint["total"]), ("similarity", 3, 3))
        shared, personal = hint["allocations"]
        self.assertEqual((shared["amount"], shared["category_id"]), (15.76, "food"))
        self.assertEqual((personal["amount"], personal["target"], personal["pet_id"]),
                         (5.25, "person.test", "dog"))
        self.assertNotIn("Tierfutter", str(hint))
        self.assertNotIn("Zoowelt", str(hint))

    def test_agreement_only_on_category_does_not_invent_a_target(self):
        rows = self.unknown_payee()
        rows[0]["allocations"] = [{"target": "person.test", "amount": 20, "category_id": "food"}]
        hint = self.analyze(rows)["hints"]["open"]
        self.assertEqual(hint, {"source": "similarity", "category_id": "food", "hits": 3, "total": 3})
        rows[0]["allocations"][0]["category_id"] = None
        self.assertFalse(self.analyze(rows)["hints"])
        rows[0]["allocations"][0]["category_id"] = "food"
        self.refs["catalogs"]["categories"][0]["active"] = False
        self.assertFalse(self.analyze(rows)["hints"])

    def test_new_name_can_match_other_names_without_purpose_or_a_shared_rule_phrase(self):
        rows = self.unknown_payee()
        for row in rows:
            row.update(counterparty=f'{row["counterparty"]} Tierfutter', purpose="")
        self.assertIn("open", self.analyze(rows)["hints"])

    def test_missing_names_can_still_use_purpose_but_bank_terms_are_insufficient(self):
        rows = self.unknown_payee()
        for row in rows:
            row["counterparty"] = ""
        self.assertIn("open", self.analyze(rows)["hints"])
        for row in rows:
            row["purpose"] = f'Kartenzahlung SEPA Belegnummer {row["id"]}'
        self.assertFalse(self.analyze(rows)["hints"])

    def test_trained_neighbours_use_historical_agreement_and_not_model_confidence(self):
        names = ["Ahorn", "Birke", "Buche", "Eiche", "Esche",
                 "Fichte", "Kiefer", "Linde", "Tanne", "Ulme"]
        rows = [booking(i, counterparty=name, purpose=f"{name} Fahrrad",
                        target="person.test" if i == 0 else "household")
                for i, name in enumerate(names)]
        rows.append({**self.open, "counterparty": "Erle", "purpose": "Erle Fahrrad"})
        result = self.analyze(rows)
        self.assertTrue(result["model_used"])
        self.assertEqual(result, self.analyze(rows))
        hint = result["hints"]["open"]
        self.assertEqual((hint["source"], hint["hits"], hint["total"]), ("similarity", 9, 10))
        self.assertEqual(hint["allocations"][0]["target"], "household")
        rows[1]["allocations"][0]["target"] = "person.test"
        self.assertFalse(self.analyze(rows)["hints"])

    def test_neighbours_require_relevant_text_valid_scope_and_manual_history(self):
        rows = self.unknown_payee()
        for change in ({"account_id": "b"}, {"amount": 20}, {"purpose": "SEPA Rechnung 123"},
                       {"status": "duplicate"}, {"matched_rule": {"rule_id": "r"}},
                       {"transfer_id": "t"}, {"duplicate_of": "x"}, {"currency": "USD"}):
            with self.subTest(change=change):
                self.assertFalse(self.analyze([{**rows[0], **change}, *rows[1:]])["hints"])
        for change in ({"purpose": ""}, {"amount": -0.01}, {"counterparty": "  ZOOWELT "},
                       {"account_id": "b"}, {"amount": 21}, {"duplicate_of": "0"}):
            with self.subTest(change=change):
                self.assertFalse(self.analyze([*rows[:-1], {**rows[-1], **change}])["hints"])
        for priority in (0, 100):
            active = {"active": True, "priority": priority, "counterparty": "Neuer Laden"}
            self.assertFalse(self.analyze(rows, [active])["hints"])
        self.refs["pets"]["dog"]["active"] = False
        self.assertFalse(self.analyze(rows)["hints"])

    def test_dismissed_rule_does_not_return_as_a_neighbour_prediction(self):
        rows = self.unknown_payee()
        for row in rows:
            row["purpose"] = "Tierfutter Hund"
        result = self.analyze(rows)
        self.assertNotIn("source", result["hints"]["open"])
        self.assertFalse(self.analyze(rows, dismissed=[result["suggestions"][0]["id"]])["hints"])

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

    def test_current_rules_train_similarity_but_never_vote_or_seed_new_rules(self):
        rows = []
        rules = []
        for i, merchant in enumerate(("Musterladen", "Testbetrieb", "Beispielfirma")):
            target = "person.test" if i else "household"
            rules.append({"id": merchant, "label": merchant, "active": True, "counterparty": merchant,
                          "allocations": [{"target": target, "share_percent": 100}]})
            rows.extend(booking(f"{i}-{j}", counterparty=merchant, purpose="Fahrrad",
                                target=target, matched_rule={"rule_id": merchant}) for j in range(8))
        rows.append({**self.open, "counterparty": "Anderer Laden", "purpose": "Fahrrad"})
        result = self.analyze(rows, rules)
        self.assertEqual(result["training_count"], 0)
        self.assertEqual(result["rule_training_count"], 9)
        self.assertTrue(result["model_used"])
        self.assertFalse(result["hints"])
        self.assertFalse(result["suggestions"])
        self.assertEqual(result, self.analyze(rows, rules))

    def test_rule_training_rechecks_allocations_references_conflicts_and_origin(self):
        rule = {"id": "r", "label": "Markt", "active": True, "counterparty": "Markt", "priority": 0,
                "allocations": [{"target": "household", "share_percent": 100}]}
        row = booking("match", matched_rule={"rule_id": "r"})
        self.assertEqual(self.analyze([row], [rule])["rule_training_count"], 1)
        self.assertEqual(self.analyze([booking("manual")], [rule])["rule_training_count"], 1)
        for rules in ([], [{**rule, "active": False}], [{**rule, "id": "other"}],
                      [rule, {**rule, "id": "conflict"}], [{**rule, "counterparty": "Anders"}],
                      [{**rule, "allocations": [{"target": "person.missing", "share_percent": 100}]}]):
            result = self.analyze([row], rules)
            self.assertEqual((result["training_count"], result["rule_training_count"]), (0, 0))
        for change in ({"allocations": [{"target": "person.test", "amount": 20}]}, {"duplicate_of": "dup"},
                       {"currency": "USD"}, {"transfer_id": "transfer"}, {"account_id": "missing"}):
            self.assertEqual(self.analyze([{**row, **change}], [rule])["rule_training_count"], 0)

    def test_transfers_duplicates_and_conflicting_rules_are_not_training_data(self):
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
