"""Discover auditable allocation rules from manually confirmed bookings."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re
from typing import Any

from . import predictions
from .booking_assist import BookingChoices
from .category_terms import CategoryTerms, savings_marker
from .core import (
    _matching_conditions,
    _materialize_rule_allocations,
    _normalize_conditions,
    rule_conditions,
    rule_match_fields,
    rule_payload_from_booking,
    rule_suggestion,
    validate_rule_payload,
)
from .rule_learning import NeighbourIndex, SimilarityModel

MIN_HITS = 3
MIN_PERCENT = 90
MAX_RESULTS = 30
MAX_EXAMPLES_PER_RULE = 3
_GENERIC = {
    "zahlung", "rechnung", "überweisung", "lastschrift", "kartenzahlung",
    "auftrag", "sepa", "dauerauftrag", "abbuchung", "gutschrift", "pos", "gmbh",
    "basislastschrift", "echtzeitüberweisung", "kreditkarte", "debitkarte",
    "karteneinsatz", "online", "beleg", "belegnummer", "buchung", "referenz",
}
_BANK_WORDS = _GENERIC | {
    "karte", "debit", "visa", "mastercard", "kontaktlos", "ecommerce", "kasse",
    "terminal", "bank", "paypal", "sumup", "einkauf", "kauf", "bestellung",
    "zahlungsempfänger", "auftraggeber", "verwendungszweck", "kundennummer",
    "mandat", "mandatsreferenz", "österreich", "austria", "deutschland", "germany",
    "wien", "filiale", "limited", "international", "datum", "uhrzeit", "betrag",
}


@dataclass
class Sample:
    booking: dict
    fields: dict
    split: str | None
    words: set[str]
    terms: set[str]


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _split(booking: dict) -> str | None:
    """Canonical percentage split, independent of the order of the input rows."""
    allocations = booking.get("allocations")
    if not isinstance(allocations, list) or not allocations:
        return None
    if any(not isinstance(row, dict) or not isinstance(row.get("target"), str)
           or any(row.get(name) and not row.get(name + "_id") for name in ("category", "area", "project"))
           for row in allocations):
        return None
    ordered = sorted(allocations, key=lambda row: row["target"])
    amounts = [Decimal(str(row["amount"])) for row in ordered]
    if min(amounts) <= 0 or sum(amounts) != abs(Decimal(str(booking["amount"]))):
        return None
    template = rule_payload_from_booking({**booking, "allocations": ordered})
    shares = template["allocations"]
    actual = _materialize_rule_allocations(booking["amount"], shares)
    if not actual or amounts != [Decimal(str(row["amount"])) for row in actual]:
        return None
    return json.dumps(shares, sort_keys=True)


def _samples(bookings, rules, reasons=None):
    active = []
    for rule in rules:
        if isinstance(rule, dict) and rule.get("active") is True:
            try:
                active.append((_normalize_conditions(rule_conditions(rule)), rule))
            except ValueError:
                continue
    for booking in bookings:
        if (booking.get("status") not in ("resolved", "unresolved") or booking.get("duplicate_of")
                or booking.get("transfer_id")
                or not booking.get("account_id") or not booking.get("id")
                or booking.get("currency", "EUR") != "EUR"):
            continue
        try:
            fields = rule_match_fields(booking)
            if not fields["amount"].is_finite() or not fields["amount"]:
                continue
            # Even invalid winners and conflicts must stay with the ordinary review flow.
            covered = [rule for group, rule in active if _matching_conditions(group, fields)]
            if booking.get("matched_rule") and (not covered or booking["status"] != "resolved"):
                continue
            if covered and reasons is not None and booking["status"] == "unresolved":
                reasons[booking["id"]] = "rule"
            split = _split(booking) if booking["status"] == "resolved" else None
        except (ValueError, KeyError, TypeError, InvalidOperation):
            continue
        words = set(re.findall(r"[^\W\d_]{3,}", (fields["purpose_contains"] or "").casefold()))
        text = f'{fields["counterparty"] or ""} {fields["purpose_contains"] or ""}'
        terms = {word for word in re.findall(r"\b[^\W\d_]{4,}\b", text[:512].casefold())
                 if word not in _BANK_WORDS}
        yield Sample(booking, fields, split, words, terms), covered


def _anchors(sample):
    """Use recurring text, leaving out transaction numbers and generic bank terms."""
    if marker := savings_marker(sample.fields):
        yield "purpose_contains", marker
        return
    for field in ("counterparty", "purpose_contains"):
        text = sample.fields[field] or ""
        phrases = re.findall(r"[^\W\d_]+(?: [^\W\d_]+){0,2}", text[:160])
        for phrase in phrases[:3]:
            if not any(len(word) >= 3 and word not in _GENERIC for word in phrase.casefold().split()):
                continue
            if len(phrase) >= (3 if field == "counterparty" else 6):
                yield field, phrase
            if field == "counterparty":
                break


def _groups(rows):
    """Index by short prefixes, then check actual 'contains' semantics including exceptions."""
    anchors = {}
    counts = Counter()
    for sample in rows:
        if sample.split:
            keys = {(field, phrase.casefold()): phrase for field, phrase in _anchors(sample)}
            counts.update(keys.keys())
            anchors.update(keys)
    prefixes = defaultdict(list)
    for (field, needle), count in counts.items():
        if count >= 2:
            prefixes[field, needle[:3]].append(needle)
    matches = defaultdict(list)
    for index, row in enumerate(rows):
        for field in ("counterparty", "purpose_contains"):
            text = (row.fields[field] or "").casefold()
            for prefix in {text[i:i + 3] for i in range(len(text) - 2)}:
                for needle in prefixes.get((field, prefix), ()):
                    if needle in text:
                        matches[field, needle].append(index)
    for key, indexes in matches.items():
        yield {key[0]: anchors[key]}, [rows[i] for i in indexes]


def _example(row, *, show_split=False):
    example = {key: row.booking.get(key) for key in ("id", "booking_date", "amount", "counterparty")}
    if show_split and row.split:
        example["allocations"] = json.loads(row.split)
    return example


def _variant(conditions, split, history, pending, refs):
    correct = [row for row in history if row.split == split]
    if len(correct) < MIN_HITS or len(correct) * 100 < len(history) * MIN_PERCENT:
        return None
    label = conditions.get("counterparty") or conditions["purpose_contains"]
    try:
        rule = validate_rule_payload(
            {**conditions, "priority": 0, "active": True, "label": label[:120],
             "allocations": json.loads(split)}, **refs
        )
    except ValueError:
        return None
    open_rows = [row for row in pending
                 if _materialize_rule_allocations(row.fields["amount"], rule["allocations"])]
    return {
        "rule": rule, "hits": len(correct), "total": len(history),
        "examples": [_example(row) for row in correct[:3]],
        "exceptions": [_example(row, show_split=True) for row in history if row.split != split][:5],
        "open": [_example(row) for row in open_rows],
    }


def _candidates(rows, blocked, refs, model):
    for anchor, group in _groups(rows):
        field, phrase = next(iter(anchor.items()))
        # A plain merchant rule would also match the purchase copied into a round-up.
        if len({bool(savings_marker(row.fields)) for row in group}) > 1:
            continue
        # Never create an observed tie with another priority-zero rule.
        if any(phrase.casefold() in (row.fields[field] or "").casefold() for row in blocked):
            continue
        history = [row for row in group if row.booking["status"] == "resolved"]
        pending = [row for row in group if row.booking["status"] == "unresolved"]
        frequencies = Counter(row.split for row in history if row.split)
        for split, count in frequencies.most_common():
            if count < MIN_HITS:
                break
            correct = [row for row in history if row.split == split]
            fields = correct[0].fields
            conditions = {"account_id": fields["account_id"], "direction": fields["direction"], **anchor}
            broad = _variant(conditions, split, history, pending, refs)
            amounts = [row.fields["amount"] for row in correct]
            low, high = min(amounts), max(amounts)
            bounded = {**conditions, "amount_min": float(low), "amount_max": float(high)}
            narrow = _variant(
                bounded, split, [row for row in history if low <= row.fields["amount"] <= high],
                [row for row in pending if low <= row.fields["amount"] <= high], refs,
            )
            variants = [v for v in (broad, narrow) if v]
            if not variants:
                continue
            # Statistics govern eligibility. The neural similarity only ranks evidence.
            comparison = pending[:4] or correct[1:4]
            similarity = sum(model.score(correct[0], row) for row in comparison) / len(comparison) if model else 0
            primary = variants[0]
            key = _digest([conditions["account_id"], conditions["direction"], field, phrase.casefold(), split])
            score = (len(primary["open"]), primary["hits"] / primary["total"],
                     count, similarity, field == "counterparty", len(phrase), phrase.casefold())
            yield score, {row.booking["id"] for row in correct}, {
                "id": key, "revision": _digest(variants), "variants": variants,
            }


def _consensus(values):
    value, hits = Counter(values).most_common(1)[0]
    if value and hits >= MIN_HITS and hits * 100 >= len(values) * MIN_PERCENT:
        return value, {"source": "similarity", "hits": hits, "total": len(values)}
    return None, None


def _single_category(split):
    categories = {part["category_id"] for part in json.loads(split)}
    return categories.pop() if len(categories) == 1 else None


def _prediction(row, neighbours, refs):
    """Propose the agreed split, or just a common category if targets differ."""
    if len(neighbours) < MIN_HITS:
        return None
    split, hint = _consensus([other.split for other in neighbours])
    if not split:
        category, hint = _consensus([_single_category(other.split) for other in neighbours])
        if category and any(entry.get("id") == category and entry.get("active") is not False
                            for entry in refs["catalogs"].get("categories", [])):
            return {**hint, "category_id": category}
        return None
    try:
        template = validate_rule_payload({
            "account_id": row.fields["account_id"], "direction": row.fields["direction"],
            "label": "Ähnliche Buchungen", "allocations": json.loads(split),
        }, **refs)
    except ValueError:
        return None
    allocations = _materialize_rule_allocations(row.fields["amount"], template["allocations"])
    return {**hint, "allocations": allocations} if allocations else None


@dataclass
class _Review:
    hints: dict = field(default_factory=dict)
    requests: dict = field(default_factory=dict)
    reasons: dict = field(default_factory=dict)


def _review_hints(rows, excluded, model, refs, terms, choices, review):
    pending = [row for row in rows if row.booking["status"] == "unresolved"]
    if not pending:
        return
    known = {row.fields["counterparty"].casefold() for row in rows
             if row.booking["status"] == "resolved" and row.fields["counterparty"]}
    index = NeighbourIndex((row for row in rows if row.split), model)
    for row in pending:
        key = row.booking["id"]
        if key in excluded and not review.hints.get(key):
            review.reasons[key] = "excluded"
            continue
        neighbours = index.nearest(row)
        if choices:
            if request := choices.prepare(row, neighbours):
                review.requests[key] = request
            else:
                review.reasons[key] = "categories" if not choices.categories else "invalid"
        if key in excluded:
            continue
        if (row.fields["counterparty"] or "").casefold() not in known:
            hint = _prediction(row, neighbours, refs)
            if hint:
                review.hints[key] = hint
                continue
        # A word alone must not overrule even a small set of manual assignments.
        keyword = terms.match(row.fields)
        if keyword and all(_single_category(other.split) == keyword["category_id"] for other in neighbours):
            review.hints[key] = keyword


def _verified_rule_history(candidates, refs):
    """Use only current, unambiguous rules that reproduce the saved allocation."""
    seen = set()
    for row, matching in sorted(candidates, key=lambda pair: str(pair[0].booking.get("booking_date", "")),
                                reverse=True):
        booking = row.booking
        account = refs["accounts"].get(row.fields["account_id"])
        if account is None or account.get("active") is False or booking["id"] in seen:
            continue
        applied = booking.get("matched_rule")
        if applied and (not isinstance(applied, dict) or not isinstance(applied.get("rule_id"), str)):
            continue
        try:
            suggestion = rule_suggestion(booking, matching, **refs)["suggestion"]
            if not suggestion:
                continue
            key = suggestion["rule_id"]
            if not key or (applied and key != applied["rule_id"]):
                continue
            if row.split != _split({**booking, "allocations": suggestion["allocations"]}):
                continue
        except (ValueError, KeyError, TypeError, InvalidOperation):
            continue
        seen.add(booking["id"])
        yield key, row


def analyze(bookings, rules, dismissed, *, booking_assist=False, feedback=None, **refs):
    """Build local previews and draft-only booking hints. Never change the ledger."""
    groups = defaultdict(list)
    blocked = defaultdict(list)
    training = []
    rule_candidates = []
    review = _Review()
    for row, covered in _samples(bookings, rules, review.reasons):
        scope = row.fields["account_id"], row.fields["direction"]
        if covered:
            if row.split:
                rule_candidates.append((row, covered))
            if any(rule.get("priority") == 0 for rule in covered):
                blocked[scope].append(row)
            continue
        groups[scope].append(row)
        if row.split:
            training.append(row)
    # Full history is needed to distinguish a single refund from repeated identical payments.
    # Limit training separately. Neither collection contributes votes to manual consensus.
    rule_history, rule_examples = [], []
    counts = Counter()
    for key, row in _verified_rule_history(rule_candidates, refs):
        rule_history.append(row)
        if counts[key] < MAX_EXAMPLES_PER_RULE:
            rule_examples.append(row)
            counts[key] += 1
    model = SimilarityModel.fit(training + rule_examples)
    candidates = []
    for scope, rows in groups.items():
        if len(rows) >= MIN_HITS:
            rows.sort(key=lambda row: str(row.booking.get("booking_date", "")), reverse=True)
            candidates.extend(_candidates(rows, blocked[scope], refs, model))
    suggestions = []
    available = 0
    claimed = set()
    # Never reintroduce a dismissed, conflicting or already covered suggestion.
    excluded = {item["id"] for _, _, candidate in candidates
                for variant in candidate["variants"] for item in variant["open"]}
    for _, evidence, candidate in sorted(candidates, key=lambda item: item[0], reverse=True):
        if claimed.intersection(evidence):
            continue
        claimed.update(evidence)
        if candidate["id"] in dismissed:
            continue
        available += 1
        primary = candidate["variants"][0]
        if len(suggestions) < MAX_RESULTS:
            suggestions.append(candidate)
        for booking in primary["open"]:
            allocations = _materialize_rule_allocations(booking["amount"], primary["rule"]["allocations"])
            hint = {"label": primary["rule"]["label"], "hits": primary["hits"],
                    "total": primary["total"], "allocations": allocations}
            # Contradictory matches need a manual decision, even if one ranks higher.
            previous = review.hints.get(booking["id"], hint)
            if not previous or previous["allocations"] != allocations:
                hint = None
            review.hints[booking["id"]] = hint
    terms = CategoryTerms(refs["catalogs"].get("categories", []), _BANK_WORDS)
    choices = BookingChoices(refs) if booking_assist else None
    for (account_id, _), rows in groups.items():
        account = refs["accounts"].get(account_id)
        if account is not None and account.get("active") is not False:
            ordinary, savings = [], []
            for row in rows:
                (savings if savings_marker(row.fields) else ordinary).append(row)
            for subset in (ordinary, savings):
                _review_hints(subset, excluded, model, refs, terms, choices, review)
        else:
            review.reasons.update({row.booking["id"]: "account" for row in rows if row.booking["status"] == "unresolved"})
    ranked = predictions.enrich(groups, rule_history, review, terms, refs, feedback or {})
    return {"predictions": ranked, "suggestions": suggestions, "hints": {k: v for k, v in review.hints.items() if v},
            "booking_requests": review.requests, "assist_reasons": review.reasons,
            "training_count": len(training), "rule_training_count": len(rule_examples), "available": available,
            "model_used": model is not None, "dismissed_count": len(dismissed)}
