"""Local planning projections and explicit, reversible household decisions."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import re
from uuid import uuid4

from .core import (
    CATALOG_VALUE_FIELDS, PLAN_DIRECTIONS, _money, _month_window,
    _overview_booking_amount, _overview_booking_date, _overview_catalog_labels,
    _overview_plan_payment_date, _plan_amount, _plan_date, _stored_plan_date,
    feed_profile_forecast, is_actual, monthly_items, plan_item_month_values,
)


def _records(data, collection):
    return [row for row in data.get(collection, []) if isinstance(row, dict)]


def _find(data, collection, key):
    for row in _records(data, collection):
        if key and row.get("id") == key:
            return row
    raise ValueError("Der Eintrag ist nicht mehr verfügbar. Bitte neu laden.")


def _entry(row):
    return {
        "id": row["id"], "date": row["booking_date"], "amount": row["amount"],
        "account_id": row.get("account_id"),
        "label": row.get("counterparty") or row.get("sender") or row.get("purpose") or "Buchung",
        "plan_item_id": row.get("plan_item_id"), "transfer_id": row.get("transfer_id"),
    }


def detect_start(data, payload):
    """First bank posting of this signed amount, including unclassified entries."""
    amount = _money(_plan_amount(payload.get("amount")))
    direction = payload.get("direction")
    if not isinstance(direction, str) or direction not in PLAN_DIRECTIONS:
        raise ValueError("Bitte eine Zahlungsrichtung auswählen.")
    if direction != "income":
        amount = -amount
    matches = (
        row for row in _records(data, "bookings")
        if row.get("status") != "duplicate" and not row.get("transfer_id")
        and row.get("id") and _overview_booking_date(row)
        and _overview_booking_amount(row) == amount
    )
    first = min(matches, key=lambda row: row["booking_date"], default=None)
    return {"match": _entry(first) if first else None}


def payments(data, month, today):
    start, end = _month_window(month)
    linked = defaultdict(list)
    for row in _records(data, "bookings"):
        if is_actual(row) and row.get("plan_item_id") and str(row.get("booking_date", ""))[:7] == month:
            linked[row["plan_item_id"]].append(row)

    events = []
    for item in monthly_items(data, month):
        _, remaining = plan_item_month_values(item, month)
        original = {key: value for key, value in item.items() if not key.startswith("_")}
        _, planned = plan_item_month_values({**original, "remaining_amount": None}, month)
        if not planned:
            continue
        due = _overview_plan_payment_date(item, start, end)
        dated = bool(item.get("due_day") or item.get("due_date") or item.get("start_date"))
        paid = sum((_overview_booking_amount(row) for row in linked[item.get("id")]), Decimal(0))
        overdue = bool(remaining and dated and due < today)
        if not remaining:
            status = "Erledigt" if paid == _money(planned) else "Abweichung"
        elif paid:
            status = "Teilzahlung"
        else:
            status = "Offen"
        events.append({
            "id": item.get("id"), "name": item.get("name") or "Planposten",
            "date": due.isoformat() if dated else None, "planned": planned, "paid": float(paid),
            "remaining": remaining, "overdue": overdue, "status": status,
            "direction": item.get("direction"),
        })
    for profile in _records(data, "feed_profiles"):
        if not profile.get("active", True):
            continue
        due = _stored_plan_date(feed_profile_forecast(profile, today=today).get("next_purchase_date"))
        if due and start <= due <= end:
            cost = -float(_money(profile.get("expected_cost", 0)))
            events.append({"id": None, "name": profile.get("product") or "Futter",
                           "date": due.isoformat(), "planned": cost, "paid": 0,
                           "remaining": cost, "overdue": due < today, "status": "Futterprognose"})
    return sorted(events, key=lambda event: event["date"] or "9999")


def monthly_bookings(data, month, events):
    """Suggest exact amounts only if neither side has competing candidates."""
    by_amount = defaultdict(list)
    for event in events:
        if event["id"] and event["remaining"]:
            by_amount[_money(event["remaining"])].append(event["id"])
    entries = []
    candidates = defaultdict(list)
    for row in _records(data, "bookings"):
        if (row.get("id") and row.get("status") == "resolved"
                and str(row.get("booking_date", ""))[:7] == month):
            entry = _entry(row)
            entries.append(entry)
            if not entry["plan_item_id"] and not entry["transfer_id"]:
                candidates[_overview_booking_amount(row)].append(entry)
    for amount, rows in candidates.items():
        if len(rows) == len(by_amount[amount]) == 1:
            rows[0]["suggestion"] = by_amount[amount][0]
    return sorted(entries, key=lambda row: row["date"])


def _amount(raw):
    try:
        value = Decimal(str(raw).replace(",", "."))
    except InvalidOperation:
        raise ValueError("Bitte einen Eurobetrag eingeben.") from None
    if not value.is_finite() or abs(value) >= 10**12 or value.as_tuple().exponent < -2:
        raise ValueError("Bitte einen Eurobetrag mit maximal zwei Nachkommastellen eingeben.")
    return float(value)


def _date(value, today):
    parsed = _plan_date(value, "Stichtag")
    if not parsed or parsed > today.isoformat():
        raise ValueError("Bitte einen Stichtag bis einschließlich heute eingeben.")
    return parsed


def _free_booking(data, key):
    row = _find(data, "bookings", key)
    if row.get("status") != "resolved" or row.get("transfer_id") or row.get("plan_item_id"):
        raise ValueError("Bitte eine freie, übernommene Buchung auswählen.")
    return row


def release_transfer(data, row):
    """Only reopen an empty side that was explicitly resolved as an open transfer."""
    row.pop("transfer_id", None)
    if row.pop("transfer_from_review", False) and not row.get("allocations"):
        row["status"] = "unresolved"
    record = data.get("prediction_feedback", {}).get(row.get("id"), {})
    if record.get("choice", {}).get("peer"):
        record.pop("choice")


def apply_action(data, payload, today):
    """Validate all inputs before changing the store. Never infer a saved link."""
    action = payload.get("action")
    if action == "link":
        row = _free_booking(data, payload.get("booking_id"))
        month = row["booking_date"][:7]
        target = next((e for e in payments(data, month, today)
                       if e["id"] and e["id"] == payload.get("plan_item_id")), None)
        if not target or _money(target["remaining"]) * _overview_booking_amount(row) <= 0:
            raise ValueError("Für diesen Monat ist keine passende Zahlung offen.")
        row.update(plan_item_id=target["id"], settled=payload.get("settled") is True,
                   saving_payment=target["direction"] == "saving")
    elif action == "transfer":
        row = _free_booking(data, payload.get("booking_id"))
        other = _free_booking(data, payload.get("other_id"))
        for side in (row, other):
            _find(data, "accounts", side.get("account_id"))
        if (row["account_id"] == other["account_id"] or not _overview_booking_amount(row)
                or _overview_booking_amount(row) != -_overview_booking_amount(other)
                or row.get("currency", "EUR") != other.get("currency", "EUR")):
            raise ValueError("Eine Umbuchung braucht zwei Konten mit gegenläufigen, gleichen Beträgen.")
        row["transfer_id"], other["transfer_id"] = other["id"], row["id"]
    elif action == "unlink":
        row = _find(data, "bookings", payload.get("booking_id"))
        if row.get("transfer_id"):
            other = _find(data, "bookings", row["transfer_id"])
            if other.get("transfer_id") != row["id"]:
                raise ValueError("Die Gegenbuchung stimmt nicht überein.")
            release_transfer(data, other)
            release_transfer(data, row)
        row.pop("plan_item_id", None)
        row.pop("settled", None)
        row.pop("saving_payment", None)
    elif action == "balance":
        account = _find(data, "accounts", payload.get("account_id"))
        account["balance_anchor"] = {"date": _date(payload.get("date"), today),
                                     "amount": _amount(payload.get("amount"))}
    elif action == "clear_balance":
        _find(data, "accounts", payload.get("account_id")).pop("balance_anchor", None)
    elif action in ("goal", "scenario"):
        name = payload.get("name")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise ValueError("Bitte eine Bezeichnung mit bis zu 80 Zeichen eingeben.")
        record = {"name": name.strip()}
        collection = action + "s"
        key = payload.get("id")
        if action == "goal":
            item = _find(data, "plan_items", payload.get("plan_item_id"))
            if item.get("direction") != "saving":
                raise ValueError("Bitte einen Rücklagenposten wählen.")
            if any(g["plan_item_id"] == item["id"] and g["id"] != key for g in data.get("goals", [])):
                raise ValueError("Diese Rücklage ist bereits einem Sparziel zugeordnet.")
            record.update(plan_item_id=item["id"], target=_plan_amount(payload.get("target")),
                          opening=_amount(payload.get("opening")), date=_date(payload.get("date"), today))
        else:
            start, end = payload.get("start"), payload.get("end")
            if not isinstance(start, str) or not isinstance(end, str):
                raise ValueError("Bitte einen Zeitraum auswählen.")
            _month_window(start)
            _month_window(end)
            if start > end or start[:4] != end[:4]:
                raise ValueError("Bitte einen Zeitraum innerhalb eines Jahres wählen.")
            record.update(start=start, end=end, amount=_amount(payload.get("amount")))
        if key:
            _find(data, collection, key).update(record)
        else:
            data.setdefault(collection, []).append({**record, "id": uuid4().hex})
    elif action in ("remove_goal", "remove_scenario"):
        collection = action.removeprefix("remove_") + "s"
        row = _find(data, collection, payload.get("id"))
        data[collection].remove(row)
    else:
        raise ValueError("Unbekannte Planungsaktion.")


def _horizon(data, today):
    end = today + timedelta(days=30)
    cursor = today.replace(day=1)
    events = []
    while cursor <= end:
        month = cursor.isoformat()[:7]
        for event in payments(data, month, today):
            if event["date"] and event["remaining"] and event["date"] <= end.isoformat():
                events.append(event)
        cursor = _month_window(month)[1] + timedelta(days=1)
    return events


def warnings(data, today, overview):
    upcoming = [event for event in _horizon(data, today)
                if event["remaining"] < 0 and event["date"] <= (today + timedelta(days=7)).isoformat()]
    budget = _money(overview["planned_expenses"])
    spent = sum((-_overview_booking_amount(row) for row in _records(data, "bookings")
                 if is_actual(row) and _overview_booking_amount(row) < 0
                 and str(row.get("booking_date", ""))[:7] == today.isoformat()[:7]
                 and row.get("direction") != "saving" and not row.get("saving_payment")), Decimal(0))
    return {
        "payment_due": {"active": bool(upcoming), "count": len(upcoming),
                        "overdue": sum(event["overdue"] for event in upcoming),
                        "first_date": upcoming[0]["date"] if upcoming else None},
        "over_budget": {"active": bool(budget and spent > budget),
                        "budget": float(budget), "spent": float(spent)},
    }


def liquidity(data, today):
    accounts = []
    total = Decimal(0)
    for row in _records(data, "accounts"):
        if not row.get("active", True):
            continue
        anchor = row.get("balance_anchor")
        balance = None
        if anchor:
            balance = _money(anchor["amount"])
            for posting in _records(data, "bookings"):
                if (posting.get("account_id") == row["id"] and posting.get("status") != "duplicate"
                        and anchor["date"] < str(posting.get("booking_date", "")) <= today.isoformat()):
                    balance += _overview_booking_amount(posting)
            total += balance
        accounts.append({"id": row["id"], "name": row.get("label") or row.get("name") or "Konto",
                         "balance": float(balance) if balance is not None else None, "anchor": anchor})
    result = {"accounts": accounts, "current": None, "lowest": None, "end": None, "days": []}
    if not accounts or any(row["balance"] is None for row in accounts):
        return result
    result["current"] = float(total)
    lowest = total
    by_day = defaultdict(Decimal)
    for event in _horizon(data, today):
        by_day[max(today.isoformat(), event["date"])] += _money(event["remaining"])
    for day, delta in sorted(by_day.items()):
        total += delta
        lowest = min(total, lowest)
        result["days"].append({"date": day, "change": float(delta), "balance": float(total)})
    result.update(lowest=float(lowest), end=float(total))
    return result


def savings(data, today):
    goals = []
    for goal in _records(data, "goals"):
        saved = _money(goal["opening"])
        for row in _records(data, "bookings"):
            if (is_actual(row) and row.get("plan_item_id") == goal["plan_item_id"]
                    and goal["date"] < row["booking_date"] <= today.isoformat()):
                saved -= _overview_booking_amount(row)
        goals.append({**goal, "saved": float(saved)})
    return goals


def annual_plan(data, year):
    scenarios = [item for item in _records(data, "scenarios") if item["start"][:4] == year]
    months = []
    for number in range(1, 13):
        month = f"{year}-{number:02}"
        scheduled = sum((_money(plan_item_month_values({**row, "remaining_amount": None}, month)[1])
                         for row in _records(data, "plan_items")), Decimal(0))
        variants = [scheduled + (_money(s["amount"]) if s["start"] <= month <= s["end"] else 0)
                    for s in scenarios]
        months.append({"month": month, "baseline": float(scheduled), "variants": list(map(float, variants))})
    return {"scenarios": scenarios, "months": months}


def energy(data, month):
    """Classify each allocation once, even when area, category and project all match."""
    labels = {field: _overview_catalog_labels(data, kind) for kind, field in CATALOG_VALUE_FIELDS.items()}
    groups = defaultdict(lambda: {"income": Decimal(0), "expense": Decimal(0), "plan": Decimal(0)})
    pv_year = defaultdict(Decimal)

    def add(row, value, period, planned=False):
        names = [labels[field].get(row.get(field + "_id")) or str(row.get(field) or "")
                 for field in ("project", "category", "area")]
        pv = any(re.search(r"\bpv\b|photovoltaik|einspeis|solar", name, re.I) for name in names)
        if not pv and not any(re.search(r"energie|strom|elektrizität", name, re.I) for name in names):
            return
        field = "plan" if planned else "income" if value >= 0 else "expense"
        if period == month:
            groups["Photovoltaik" if pv else "Übrige Energie"][field] += value
        if pv and period[:4] == month[:4]:
            pv_year[field] += value

    for item in _records(data, "plan_items"):
        add(item, _money(plan_item_month_values(item, month)[0]), month, True)
    for booking in _records(data, "bookings"):
        period = str(booking.get("booking_date", ""))[:7]
        if not is_actual(booking) or period[:4] != month[:4]:
            continue
        sign = -1 if _overview_booking_amount(booking) < 0 else 1
        for allocation in _records(booking, "allocations"):
            add(allocation, sign * _money(allocation["amount"]), period)
    return {
        "groups": [{"name": name, **{k: float(v) for k, v in values.items()}}
                   for name, values in sorted(groups.items())],
        "pv_income": float(pv_year["income"]), "pv_cost": float(pv_year["expense"]),
        "pv_net": float(pv_year["income"] + pv_year["expense"]),
    }


def workspace(data, month, today):
    events = payments(data, month, today)
    entries = monthly_bookings(data, month, events)
    # A transfer may be posted on the other account in a different month.
    opposite = {-_money(row["amount"]) for row in entries if not row["transfer_id"] and not row["plan_item_id"]}
    peers = [_entry(row) for row in _records(data, "bookings")
             if row.get("status") == "resolved" and row.get("id")
             and not row.get("transfer_id") and not row.get("plan_item_id")
             and _overview_booking_amount(row) in opposite]
    return {
        "month": month, "today": today.isoformat(), "events": events,
        "bookings": entries, "peers": peers, "liquidity": liquidity(data, today),
        "goals": savings(data, today), "annual": annual_plan(data, month[:4]),
        "saving_items": [{"id": item["id"], "name": item["name"]}
                         for item in _records(data, "plan_items") if item.get("direction") == "saving"],
        "accounts": [{"id": item["id"], "name": item.get("label") or item.get("name") or "Konto"}
                     for item in _records(data, "accounts")],
        "energy": energy(data, month),
    }
