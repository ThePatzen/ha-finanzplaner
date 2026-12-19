"""Local, review-only evidence from payment history and explicit decisions."""

from collections import Counter, defaultdict
from datetime import timedelta
import hashlib
import json
import re

from .category_terms import _words, savings_marker
from .core import _overview_booking_date, _overview_booking_amount


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def category(allocations):
    ids = {part.get("category_id") for part in allocations}
    return next(iter(ids)) if len(ids) == 1 else None


def allocation_key(allocations):
    rows = []
    for part in allocations:
        fields = [part.get(name) or "" for name in ("target", "category_id", "area_id", "project_id", "pet_id")]
        rows.append([*fields, round(float(part["amount"]) * 100)])
    return digest(sorted(rows))


def expectation(hint):
    result = {"source": hint.get("source", "pattern")}
    if hint.get("category_id"):
        result["category_id"] = hint["category_id"]
    elif hint.get("allocations"):
        result["split"] = allocation_key(hint["allocations"])
        result["category_id"] = category(hint["allocations"])
    elif hint.get("peer"):
        result["peer"] = hint["peer"]
    return result


def outcome(booking, choice):
    if choice.get("peer"):
        return "accepted" if choice["peer"] == booking.get("transfer_id") else None
    if booking.get("status") != "resolved" or booking.get("transfer_id") or booking.get("matched_rule"):
        return None
    parts = booking.get("allocations", [])
    if choice.get("split"):
        same = choice["split"] == allocation_key(parts)
    else:
        same = choice.get("category_id") == category(parts)
    return "accepted" if same else "corrected"


def statistics(bookings, feedback):
    totals = Counter(accepted=0, corrected=0, rejected=0)
    sources = defaultdict(Counter)
    for booking in bookings:
        if not isinstance(booking, dict) or not isinstance(booking.get("id"), str):
            continue
        record = feedback.get(booking["id"], {})
        for choice in record.get("rejected", []):
            totals["rejected"] += 1
            sources[choice["source"]]["rejected"] += 1
        if choice := record.get("choice"):
            if status := outcome(booking, choice):
                totals[status] += 1
                sources[choice["source"]][status] += 1
    return {**totals, "sources": dict(sources)}


def rejected(record, hint):
    current = expectation(hint)
    return any(all(current.get(field) == old.get(field) for field in ("category_id", "split", "peer"))
               for old in record.get("rejected", []))


_NOISE = set("""
    der die das und fuer ein eine mit von des den zur bei durch an sepa ecomm comm visa debit
    maestro mastercard rechnung buchung lastschrift dauerauftrag ueberweisung gutschrift auftrag
    zahlung transaktion referenz verwendungszweck betreff auftraggeber kartenzahlung karte kontaktlos
    terminal bankomat einkauf pos sumup paypal abbuchung bank europa europe payments gmbh ltd
    ag austria oesterreich deutschland wien eur euro online nummer kunden belege beleg kunde
    rueckerstattung erstattung retoure storno rueckzahlung guthaben refund stornierung
""".split())


def _tokens(text):
    return tuple(word for word in _words(text) if word.isalpha() and len(word) >= 3 and word not in _NOISE)


def _identity(row):
    fields = row.fields
    side = "recipient" if fields["direction"] == "expense" else "sender"
    party = _tokens(fields.get(side) or fields.get("counterparty"))
    text = re.sub(r"(?<![^\W\d_])STOAMAZON\b", " Amazon ", fields.get("purpose_contains") or "", flags=re.I)
    purpose = _tokens(text)[:3]
    return party, purpose


def _keys(row):
    if savings_marker(row.fields):
        return [("roundup",)]
    party, purpose = _identity(row)
    keys = []
    if party and purpose:
        keys.append(("both", party, purpose))
    if party:
        keys.append(("party", party))
    if purpose and (len(purpose) > 1 or len(purpose[0]) >= 5):
        keys.append(("purpose", purpose))
    return keys


def _scope(row):
    return row.fields["account_id"], row.fields["direction"]


def _periodic(row, history):
    """Match two previous comparable charges at a weekly, monthly or yearly interval."""
    today = _overview_booking_date(row.booking)
    if not today:
        return None
    amount = row.fields["amount"]
    gaps = set()
    for other in history:
        previous = _overview_booking_date(other.booking)
        if previous and previous < today and abs(other.fields["amount"] - amount) <= amount / 20:
            gaps.add((today - previous).days)
    for period, tolerance, label in ((7, 1, "wöchentlich"), (30, 4, "monatlich"),
                                     (91, 6, "vierteljährlich"), (365, 7, "jährlich")):
        if all(any(abs(gap - multiple * period) <= tolerance for gap in gaps) for multiple in (1, 2)):
            return label
    return None


def _pairs(rows, feedback):
    """Require a unique match in both directions. Equal amounts alone are insufficient."""
    index = defaultdict(list)
    for row in rows:
        day = _overview_booking_date(row.booking)
        if day:
            index[day, _overview_booking_amount(row.booking)].append(row)
    pairs = {}
    for (day, amount), group in index.items():
        opposite = index.get((day, -amount), [])
        if len(group) != 1 or len(opposite) != 1 or amount <= 0:
            continue
        left, right = group[0], opposite[0]
        if left.fields["account_id"] == right.fields["account_id"]:
            continue
        if any(row.booking.get("plan_item_id") or row.booking.get("allocations")
               or row.booking.get("status") != "unresolved" for row in (left, right)):
            continue
        if any(not left.fields.get(k) or left.fields[k].casefold() != (right.fields.get(k) or "").casefold()
               for k in ("sender", "recipient")):
            continue
        a, b = left.booking["id"], right.booking["id"]
        if any(rejected(feedback.get(key, {}), {"peer": peer}) for key, peer in ((a, b), (b, a))):
            continue
        pairs[a], pairs[b] = b, a
    return pairs


class History:
    """Rank categories only. A merchant or amount must never assign a person."""

    def __init__(self, examples, feedback, active):
        self.by_key = defaultdict(list)
        self.expenses = defaultdict(list)
        self.negative = defaultdict(Counter)
        self.confirmed = defaultdict(set)
        self.active = active
        for row in examples:
            saved = category(row.booking["allocations"])
            if saved not in active:
                continue
            record = feedback.get(row.booking["id"], {})
            choice = record.get("choice", {})
            weight = 2 if choice else 1
            for key in _keys(row):
                scope = _scope(row), key
                self.by_key[scope].append((row, saved, weight))
                if choice:
                    self.confirmed[scope].add(saved)
                if choice.get("category_id") and choice["category_id"] != saved:
                    self.negative[scope][choice["category_id"]] += 2
                for item in record.get("rejected", []):
                    if item.get("category_id") != saved:
                        self.negative[scope][item.get("category_id")] += 1
            if row.fields["direction"] == "expense" and not savings_marker(row.fields):
                self.expenses[row.fields["account_id"], row.fields["amount"]].append((row, saved))

    def refund(self, row):
        day = _overview_booking_date(row.booking)
        if row.fields["direction"] != "income" or not day or savings_marker(row.fields):
            return None
        text = row.fields["purpose_contains"] or ""
        marked = bool(re.search(r"(?<![^\W\d_])(?:sto(?:amazon|www)?|storno|retoure|refund|erstattung|rückerstattung)\b",
                                text, re.I))
        party, purpose = _identity(row)
        matches = []
        for other, saved in self.expenses.get((row.fields["account_id"], row.fields["amount"]), []):
            previous = _overview_booking_date(other.booking)
            if not previous or not day - timedelta(days=120) <= previous <= day:
                continue
            other_party, other_purpose = _identity(other)
            if (party and party == other_party) or (marked and set(purpose) & set(other_purpose)):
                matches.append((previous, saved))
        if len(matches) == 1:
            previous, saved = matches[0]
            return {"source": "refund", "category_id": saved,
                    "reason": f"Mögliche Erstattung zur Zahlung vom {previous:%d.%m.%Y}. "
                              "Betrag, Konto und Händlerhinweis stimmen überein."}
        return None

    def rank(self, row, terms, labels):
        # Scores order the options, they are not probabilities. Prefer a unique refund,
        # then periodic charges, confirmed categories and combined merchant/text matches.
        results = {}
        if refund := self.refund(row):
            results[refund["category_id"]] = (1000, refund)
        for key in _keys(row):
            scope = _scope(row), key
            records = self.by_key.get(scope, ())
            if not records:
                continue
            votes = Counter()
            examples = defaultdict(list)
            party, _ = _identity(row)
            for other, saved, weight in records:
                if key[0] == "purpose" and party:
                    other_party, _ = _identity(other)
                    if other_party and other_party != party:
                        continue
                votes[saved] += weight
                examples[saved].append(other)
            total = sum(len(items) for items in examples.values())
            votes.subtract(self.negative[scope])
            for saved, history in examples.items():
                period = _periodic(row, history)
                if votes[saved] <= 0:
                    continue
                count = len(history)
                score = min(20, votes[saved]) + 25 * votes[saved] / total
                if key[0] == "both":
                    score += 30
                if period:
                    score += 100
                if saved in self.confirmed[scope]:
                    score += 60
                if saved in results and results[saved][0] >= score:
                    continue
                basis = {"both": "Händler und Verwendungszweck", "party": "Zahlungspartner",
                         "purpose": "Verwendungszweck", "roundup": "Sparbuchung"}[key[0]]
                reason = f"Vergleich über {basis}. {count} von {total} früheren Buchungen in dieser Kategorie."
                if period:
                    reason = f"Ähnlicher Betrag, {period} auf diesem Konto. " + reason
                results[saved] = (score, {"source": "recurring" if period else "merchant",
                                          "category_id": saved, "reason": reason})
        if (row.fields["direction"] == "income" and not results
                and re.search(r"(?<![^\W\d_])STOAMAZON\b", row.fields["purpose_contains"] or "", re.I)):
            for key, label in labels.items():
                if key in self.active and label.casefold() == "amazon":
                    results[key] = (15, {"source": "refund", "category_id": key,
                                         "reason": "Der Händlertext deutet auf ein Amazon-Storno hin. "
                                                   "Bitte prüfe den ursprünglichen Einkauf."})
        candidates = terms.candidates(row.fields)
        # Unique keywords already passed the manual-neighbour check in smart_rules.
        if len(candidates) > 1:
            for item in candidates:
                key = item["category_id"]
                if key not in results and key in self.active:
                    results[key] = (10, item)
        return [value for score, value in sorted(results.values(), key=lambda item: -item[0])]


def enrich(groups, rules, review, terms, refs, feedback):
    accounts = refs["accounts"]
    labels = {item["id"]: item.get("label") or "" for item in refs["catalogs"].get("categories", [])
              if item.get("id") and item.get("active") is not False}
    active = {key for key in labels if not terms.parents.get(key) or terms.parents[key] in labels}
    eligible = [row for (account, _), group in groups.items()
                if account in accounts and accounts[account].get("active") is not False for row in group]
    pending = [row for row in eligible if row.booking["status"] == "unresolved"
               and review.reasons.get(row.booking["id"]) in (None, "categories")]
    pair_rows = [row for row in pending if row.booking["id"] not in review.hints
                 or review.hints[row.booking["id"]].get("source")]
    confirmed = [row for row in eligible if row.split] + rules
    pairs = _pairs(pair_rows + confirmed, feedback)
    history = History(confirmed, feedback, active)
    result = {}
    for row in pending:
        key = row.booking["id"]
        record = feedback.get(key, {})
        if key in pairs:
            review.requests.pop(key, None)
            review.hints.pop(key, None)
            review.reasons[key] = "transfer"
            result[key] = [{"source": "transfer", "peer": pairs[key]}]
            continue
        primary = review.hints.get(key)
        if primary and rejected(record, primary):
            review.hints.pop(key)
            primary = None
        if primary and not primary.get("source"):
            continue
        ranked = history.rank(row, terms, labels)
        # A saved correction for this merchant outweighs a generic word match.
        corrected = {cat for feature in _keys(row) for cat in history.negative.get((_scope(row), feature), {})}
        if primary and primary.get("source") == "keyword" and (
                primary["category_id"] in corrected or (ranked and ranked[0]["source"] in ("refund", "recurring"))):
            review.hints.pop(key)
            primary = None
        seen = {primary.get("category_id") or category(primary.get("allocations", []))} if primary else set()
        for hint in ranked:
            if hint["category_id"] in seen or rejected(record, hint):
                continue
            if hint["source"] == "keyword" and hint["category_id"] in corrected:
                continue
            seen.add(hint["category_id"])
            result.setdefault(key, []).append(hint)
            if len(seen) == 3:
                break
    return result
