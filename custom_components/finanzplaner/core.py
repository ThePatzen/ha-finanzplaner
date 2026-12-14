"""Small dependency-free domain core used by the integration and its tests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import re
from typing import Any, TypedDict
import xml.etree.ElementTree as ET

from .booking_source import source_xml_node


MONEY_QUANT = Decimal("0.01")
PLAN_DIRECTIONS = frozenset({"income", "expense", "saving"})
PLAN_FREQUENCIES = frozenset({None, 1, 2, 3, 6, 12})
PLAN_ITEM_FIELDS = frozenset(
    {
        "name",
        "direction",
        "category",
        "category_id",
        "area",
        "area_id",
        "project",
        "project_id",
        "amount",
        "amounts",
        "frequency_months",
        "due_day",
        "due_date",
        "start_date",
        "end_date",
        "target",
        "pet_id",
        "active",
    }
)

CATALOG_KINDS = ("categories", "areas", "projects")
CATALOG_FIELDS = frozenset({"label", "active", "parent_id"})
CATALOG_VALUE_FIELDS = {
    "categories": "category",
    "areas": "area",
    "projects": "project",
}
MAX_CONDITION_DEPTH = 8
_RULE_TEXT_FIELDS = {
    "counterparty": "Die Gegenpartei",
    "sender": "Der Absender",
    "recipient": "Der Zahlungsempfänger",
    "purpose_contains": "Der Verwendungszweckfilter",
}
RULE_CONDITION_FIELDS = (
    "account_id", *_RULE_TEXT_FIELDS, "direction",
    "counterparty_account", "amount_min", "amount_max",
)
RULE_FIELDS = frozenset({
    "label", "active", "priority", "conditions", "allocations", *RULE_CONDITION_FIELDS,
})
RULE_ALLOCATION_FIELDS = frozenset(
    {"target", "share_percent", "area_id", "category_id", "project_id", "pet_id"}
)


def catalog_id_for_label(
    kind: str, label: str, parent_id: str | None = None
) -> str:
    """Return a deterministic local ID for a catalog label."""

    material = f"{kind}:{label.casefold()}"
    if parent_id:
        material = f"{material}:parent:{parent_id}"
    prefix = CATALOG_VALUE_FIELDS.get(kind, kind.rstrip("s"))
    return f"catalog-{prefix}-{hashlib.sha256(material.encode('utf-8')).hexdigest()[:16]}"

PET_FIELDS = frozenset({"name", "pet_type", "active"})
FEED_PROFILE_FIELDS = frozenset(
    {
        "pet_id",
        "product",
        "package_unit",
        "expected_cost",
        "interval_weeks",
        "last_purchase_date",
        "due_soon_days",
        "active",
    }
)


def normalize_account_reference(value: str) -> str:
    """Normalize an imported account reference for matching."""

    return "".join(str(value or "").split()).upper()


def account_id_for_reference(value: str) -> str | None:
    """Return the stable local account ID for a normalized reference."""

    normalized = normalize_account_reference(value)
    if not normalized:
        return None
    return f"account-{hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:16]}"


def validate_pet_payload(payload: object, *, partial: bool = False) -> dict[str, object]:
    """Validate one locally managed pet profile."""

    if not isinstance(payload, dict):
        raise ValueError("Die Tierdaten müssen ein Objekt sein.")
    unknown = set(payload) - PET_FIELDS
    if unknown:
        raise ValueError("Die Tierdaten enthalten ein unbekanntes Feld.")

    normalized: dict[str, object] = {}
    if not partial or "name" in payload:
        name = payload.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Bitte einen Tiernamen eingeben.")
        normalized["name"] = name.strip()
        if len(normalized["name"]) > 80:
            raise ValueError("Der Tiername darf höchstens 80 Zeichen enthalten.")

    if not partial or "pet_type" in payload:
        normalized["pet_type"] = _optional_plan_text(
            payload.get("pet_type"), "Der Tier-Typ", max_length=60
        )

    if not partial or "active" in payload:
        active = payload.get("active", True)
        if not isinstance(active, bool):
            raise ValueError("Der Aktivstatus muss ein boolescher Wert sein.")
        normalized["active"] = active
    return normalized


def validate_catalog_payload(
    payload: object, *, partial: bool = False
) -> dict[str, object]:
    """Validate one editable category, area or project entry."""

    if not isinstance(payload, dict):
        raise ValueError("Die Stammdaten müssen ein Objekt sein.")
    unknown = set(payload) - CATALOG_FIELDS
    if unknown:
        raise ValueError("Die Stammdaten enthalten ein unbekanntes Feld.")

    normalized: dict[str, object] = {}
    if not partial or "label" in payload:
        label = payload.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ValueError("Bitte eine Bezeichnung eingeben.")
        normalized["label"] = label.strip()
        if len(normalized["label"]) > 120:
            raise ValueError("Die Bezeichnung darf höchstens 120 Zeichen enthalten.")

    if not partial or "active" in payload:
        active = payload.get("active", True)
        if not isinstance(active, bool):
            raise ValueError("Der Aktivstatus muss ein boolescher Wert sein.")
        normalized["active"] = active
    if not partial or "parent_id" in payload:
        parent_id = payload.get("parent_id")
        if parent_id in (None, ""):
            normalized["parent_id"] = None
        elif not isinstance(parent_id, str) or not parent_id.strip():
            raise ValueError("Die übergeordnete Kategorie-ID muss als Text angegeben werden.")
        else:
            normalized["parent_id"] = parent_id.strip()
    return normalized


def validate_category_parent_id(
    parent_id: object,
    categories: list[dict[str, object]],
    *,
    entry_id: str | None = None,
) -> str | None:
    """Validate an optional one-level category parent and return its ID."""

    if parent_id in (None, ""):
        return None
    if not isinstance(parent_id, str) or not parent_id.strip():
        raise ValueError("Die übergeordnete Kategorie-ID muss als Text angegeben werden.")
    parent_id = parent_id.strip()
    if entry_id and parent_id == entry_id:
        raise ValueError("Eine Kategorie kann nicht ihre eigene übergeordnete Kategorie sein.")
    parent = next(
        (entry for entry in categories if isinstance(entry, dict) and entry.get("id") == parent_id),
        None,
    )
    if parent is None:
        raise ValueError("Die übergeordnete Kategorie verweist nicht auf eine bekannte übergeordnete Kategorie.")
    if parent.get("parent_id"):
        raise ValueError("Eine Unterkategorie kann keine weitere Unterkategorie sein.")
    return parent_id


def _positive_interval(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, str)):
        raise ValueError(f"{label} muss positiv angegeben werden.")
    try:
        raw = str(value).strip().replace(" ", "").replace(",", ".")
        interval = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{label} muss positiv angegeben werden.") from exc
    if (
        not interval.is_finite()
        or interval <= 0
        or interval > 520
        or interval.as_tuple().exponent < -2
    ):
        raise ValueError(f"{label} muss zwischen 0,01 und 520 Wochen liegen.")
    return float(interval.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def validate_feed_profile_payload(
    payload: object,
    valid_pets: dict[str, dict[str, object]] | set[str],
    *,
    partial: bool = False,
) -> dict[str, object]:
    """Validate one local feed-consumption profile and attach a pet snapshot."""

    if not isinstance(payload, dict):
        raise ValueError("Die Futterprofildaten müssen ein Objekt sein.")
    unknown = set(payload) - FEED_PROFILE_FIELDS
    if unknown:
        raise ValueError("Das Futterprofil enthält ein unbekanntes Feld.")

    normalized: dict[str, object] = {}
    if not partial or "pet_id" in payload:
        pet_id = payload.get("pet_id")
        if not isinstance(pet_id, str) or not pet_id.strip():
            raise ValueError("Bitte ein Tier für das Futterprofil auswählen.")
        pet_id = pet_id.strip()
        if pet_id not in valid_pets:
            raise ValueError("Die Tierzuordnung verweist nicht auf ein bekanntes Tier.")
        normalized["pet_id"] = pet_id
        pet = valid_pets.get(pet_id) if isinstance(valid_pets, dict) else None
        normalized["pet_name"] = (
            _optional_plan_text(pet.get("name"), "Der Tiername", max_length=80)
            if pet is not None
            else None
        )
        normalized["pet_type"] = (
            _optional_plan_text(pet.get("pet_type"), "Der Tier-Typ", max_length=60)
            if pet is not None
            else None
        )

    for field, label, max_length in (
        ("product", "Das Futter", 120),
        ("package_unit", "Die Verpackungseinheit", 80),
    ):
        if not partial or field in payload:
            value = _optional_plan_text(payload.get(field), label, max_length=max_length)
            if value is None:
                raise ValueError(f"Bitte {label[0].lower() + label[1:]} angeben.")
            normalized[field] = value

    if not partial or "expected_cost" in payload:
        normalized["expected_cost"] = _plan_amount(payload.get("expected_cost"))

    if not partial or "interval_weeks" in payload:
        value = payload.get("interval_weeks")
        normalized["interval_weeks"] = (
            None if value in (None, "") else _positive_interval(value, "Das Verbrauchsintervall")
        )

    if not partial or "last_purchase_date" in payload:
        normalized["last_purchase_date"] = _plan_date(
            payload.get("last_purchase_date"), "Das Datum des letzten Kaufs"
        )

    if not partial or "due_soon_days" in payload:
        due_soon_days = payload.get("due_soon_days", 14)
        if (
            isinstance(due_soon_days, bool)
            or not isinstance(due_soon_days, int)
            or not 0 <= due_soon_days <= 90
        ):
            raise ValueError("Das Vorwarnfenster muss zwischen 0 und 90 Tagen liegen.")
        normalized["due_soon_days"] = due_soon_days

    if not partial or "active" in payload:
        active = payload.get("active", True)
        if not isinstance(active, bool):
            raise ValueError("Der Aktivstatus muss ein boolescher Wert sein.")
        normalized["active"] = active
    return normalized


def _optional_plan_text(
    value: object,
    label: str,
    *,
    max_length: int = 120,
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{label} muss als Text angegeben werden.")
    normalized = value.strip()
    if not normalized:
        return None
    if len(normalized) > max_length:
        raise ValueError(f"{label} darf höchstens {max_length} Zeichen enthalten.")
    return normalized


def _plan_date(value: object, label: str) -> str | None:
    normalized = _optional_plan_text(value, label, max_length=10)
    if normalized is None:
        return None
    try:
        parsed = date.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"{label} muss ein gültiges Datum sein.") from exc
    if parsed.isoformat() != normalized:
        raise ValueError(f"{label} muss im Format JJJJ-MM-TT angegeben werden.")
    return normalized


def _plan_amount(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, str)):
        raise ValueError("Der Planbetrag muss ein positiver Eurobetrag sein.")
    try:
        raw = str(value).strip().replace(" ", "")
        if "," in raw:
            raw = raw.replace(".", "").replace(",", ".")
        amount = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Der Planbetrag muss ein positiver Eurobetrag sein.") from exc
    if not amount.is_finite() or amount <= 0 or amount >= 10**12 or amount.as_tuple().exponent < -2:
        raise ValueError(
            "Der Planbetrag muss positiv sein und darf höchstens zwei Nachkommastellen haben."
        )
    return float(amount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))


def validate_plan_item_payload(
    payload: object,
    valid_targets: set[str],
    *,
    partial: bool = False,
    valid_pets: dict[str, dict[str, object]] | set[str] | None = None,
) -> dict[str, object]:
    """Validate editable plan-item fields and return normalized values."""

    if not isinstance(payload, dict):
        raise ValueError("Die Planpostendaten müssen ein Objekt sein.")
    unknown = set(payload) - PLAN_ITEM_FIELDS
    if unknown:
        raise ValueError("Die Planposten enthalten ein unbekanntes Feld.")

    normalized: dict[str, object] = {}
    if not partial or "name" in payload:
        name = payload.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Bitte eine Bezeichnung für den Planposten eingeben.")
        normalized["name"] = name.strip()
        if len(normalized["name"]) > 120:
            raise ValueError("Die Bezeichnung darf höchstens 120 Zeichen enthalten.")

    if not partial or "direction" in payload:
        direction = payload.get("direction")
        if direction not in PLAN_DIRECTIONS:
            raise ValueError("Die Richtung des Planpostens ist ungültig.")
        normalized["direction"] = direction

    if "amounts" in payload:
        rows = payload["amounts"]
        if not isinstance(rows, list) or not rows:
            raise ValueError("Bitte mindestens einen Betrag eingeben.")
        history = []
        dates = set()
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"valid_from", "amount"}:
                raise ValueError("Jeder Betrag braucht ein Feld für den Gültigkeitsbeginn.")
            start = _plan_date(row["valid_from"], "Gültig von")
            if start in dates:
                raise ValueError("Jeder Betrag braucht einen eigenen Gültigkeitsbeginn.")
            dates.add(start)
            history.append({"valid_from": start, "amount": _plan_amount(row["amount"])})
        history.sort(key=lambda row: row["valid_from"] or "")
        normalized["amounts"] = history
        normalized["amount"] = history[0]["amount"]
    elif not partial or "amount" in payload:
        normalized["amount"] = _plan_amount(payload.get("amount"))

    if not partial or "frequency_months" in payload:
        frequency = payload.get("frequency_months")
        if frequency is not None and (
            isinstance(frequency, bool)
            or not isinstance(frequency, int)
            or frequency not in PLAN_FREQUENCIES
        ):
            raise ValueError("Der Rhythmus des Planpostens ist ungültig.")
        normalized["frequency_months"] = frequency

    for field, label in (
        ("category", "Die Kategorie"),
        ("area", "Der Bereich"),
        ("project", "Das Projekt"),
    ):
        if not partial or field in payload:
            normalized[field] = _optional_plan_text(payload.get(field), label)
        id_field = f"{field}_id"
        if not partial or id_field in payload:
            normalized[id_field] = _optional_plan_text(
                payload.get(id_field), f"Die ID für {label[4:].lower()}", max_length=120
            )

    if not partial or "target" in payload:
        target = payload.get("target")
        if target is not None:
            target = _optional_plan_text(target, "Das Planungsziel", max_length=80)
            if target is not None and target not in valid_targets:
                raise ValueError("Das Planungsziel verweist nicht auf eine bekannte Person.")
        normalized["target"] = target

    if not partial or "pet_id" in payload:
        pet_id = payload.get("pet_id")
        if pet_id in (None, ""):
            normalized["pet_id"] = None
            normalized["pet_name"] = None
            normalized["pet_type"] = None
        elif not isinstance(pet_id, str) or not pet_id.strip():
            raise ValueError("Die Tierzuordnung ist ungültig.")
        elif valid_pets is None or pet_id.strip() not in valid_pets:
            raise ValueError("Die Tierzuordnung verweist nicht auf ein bekanntes Tier.")
        else:
            pet_id = pet_id.strip()
            normalized["pet_id"] = pet_id
            pet = valid_pets.get(pet_id) if isinstance(valid_pets, dict) else None
            normalized["pet_name"] = (
                _optional_plan_text(pet.get("name"), "Der Tiername", max_length=80)
                if pet is not None
                else None
            )
            normalized["pet_type"] = (
                _optional_plan_text(pet.get("pet_type"), "Der Tier-Typ", max_length=60)
                if pet is not None
                else None
            )

    if not partial or "active" in payload:
        active = payload.get("active", True)
        if not isinstance(active, bool):
            raise ValueError("Der Aktivstatus muss ein boolescher Wert sein.")
        normalized["active"] = active

    for field, label in (
        ("due_date", "Das Fälligkeitsdatum"),
        ("start_date", "Der Beginn"),
        ("end_date", "Das Ende"),
    ):
        if not partial or field in payload:
            normalized[field] = _plan_date(payload.get(field), label)

    if not partial or "due_day" in payload:
        due_day = payload.get("due_day")
        if due_day in (None, ""):
            normalized["due_day"] = None
        elif isinstance(due_day, bool) or not isinstance(due_day, int) or not 1 <= due_day <= 31:
            raise ValueError("Der Fälligkeitstag muss zwischen 1 und 31 liegen.")
        else:
            normalized["due_day"] = due_day

    start = normalized.get("start_date")
    end = normalized.get("end_date")
    if start and end and start > end:
        raise ValueError("Das Ende darf nicht vor dem Beginn liegen.")

    if not partial or "due_date" in payload:
        due_date = normalized.get("due_date")
        if due_date and start and due_date < start:
            raise ValueError("Das Fälligkeitsdatum darf nicht vor dem Beginn liegen.")
        if due_date and end and due_date > end:
            raise ValueError("Das Fälligkeitsdatum darf nicht nach dem Ende liegen.")

    return normalized


def plan_item_totals(amount: float, frequency_months: int | None) -> tuple[float | None, float]:
    """Return monthly and annual equivalents for a plan-item payment."""

    payment = _money(amount)
    if frequency_months is None:
        return None, float(payment)
    monthly = (payment / Decimal(frequency_months)).quantize(
        MONEY_QUANT, rounding=ROUND_HALF_UP
    )
    annual = (payment * Decimal("12") / Decimal(frequency_months)).quantize(
        MONEY_QUANT, rounding=ROUND_HALF_UP
    )
    return float(monthly), float(annual)


def ensure_account(
    data: dict[str, object],
    account_reference: str,
    iban: str | None = None,
) -> tuple[dict[str, object] | None, bool]:
    """Return the matching imported account, creating it when necessary."""

    normalized_reference = normalize_account_reference(account_reference)
    normalized_iban = normalize_account_reference(iban) if iban else ""
    if not normalized_reference:
        return None, False

    accounts = data.get("accounts")
    if not isinstance(accounts, list):
        accounts = []
        data["accounts"] = accounts

    matching_account: dict[str, object] | None = None
    if normalized_iban:
        matching_account = next(
            (
                account
                for account in accounts
                if isinstance(account, dict)
                and normalize_account_reference(account.get("iban", ""))
                == normalized_iban
            ),
            None,
        )
    if matching_account is None:
        matching_account = next(
            (
                account
                for account in accounts
                if isinstance(account, dict)
                and normalize_account_reference(account.get("account_reference", ""))
                == normalized_reference
            ),
            None,
        )
    if matching_account is not None:
        matching_account.setdefault("bank", None)
        if normalized_iban and not normalize_account_reference(
            matching_account.get("iban", "")
        ):
            matching_account["iban"] = normalized_iban
            matching_account["updated_at"] = datetime.now(timezone.utc).isoformat()
        return matching_account, False

    now_iso = datetime.now(timezone.utc).isoformat()
    account = {
        "id": account_id_for_reference(normalized_reference),
        "label": f"Konto · {normalized_reference[-4:]}",
        "iban": normalized_iban or None,
        "account_reference": normalized_reference,
        "bank": None,
        "currency": "EUR",
        "owner_targets": [],
        "active": True,
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    accounts.append(account)
    return account, True


@dataclass(frozen=True, slots=True)
class Allocation:
    """A booking share assigned to a person or shared household target."""

    target: str
    amount: float
    area: str | None = None
    category: str | None = None
    project: str | None = None
    pet_id: str | None = None
    pet_name: str | None = None
    pet_type: str | None = None
    area_id: str | None = None
    category_id: str | None = None
    project_id: str | None = None


@dataclass(frozen=True, slots=True)
class Booking:
    """Normalized bank booking shared by both bank import formats."""

    account: str
    booking_date: date
    amount: float
    purpose: str = ""
    reference: str = ""
    counterparty: str = ""
    currency: str = "EUR"
    sender: str = ""


@dataclass(frozen=True, slots=True)
class ParsedBooking:
    booking: Booking
    source_data: dict[str, object]


@dataclass(frozen=True, slots=True)
class MonthSnapshot:
    plan: float
    forecast: float
    actual: float
    variance: float
    unresolved_total: float
    has_unresolved: bool


def _money(value: float | int | str | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def validate_allocations(total: float, allocations: list[Allocation]) -> list[str]:
    """Return validation codes when allocation shares do not cover a booking."""

    if not allocations:
        return ["missing_allocation"]
    allocated = sum((_money(item.amount) for item in allocations), Decimal("0.00"))
    expected = abs(_money(total))
    return [] if allocated == expected else ["amount_mismatch"]


def parse_allocation_payload(
    payload: object,
    total: float,
    valid_targets: set[str],
    valid_pets: dict[str, dict[str, object]] | set[str] | None = None,
) -> list[Allocation]:
    """Validate a custom allocation payload without rounding monetary input."""

    if not isinstance(payload, list) or not payload:
        raise ValueError("Die Aufteilung muss eine nicht leere Liste sein.")

    normalized: list[dict[str, object]] = []
    targets: set[str] = set()
    allocated_total = Decimal("0.00")
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("Jeder Anteil muss ein Objekt sein.")

        target = item.get("target")
        if not isinstance(target, str) or not target.strip():
            raise ValueError("Jeder Anteil benötigt ein gültiges Ziel.")
        target = target.strip()
        if target not in valid_targets:
            raise ValueError("Eine Zuordnung verweist nicht auf eine bekannte Person.")
        if target in targets:
            raise ValueError("Jedes Zuordnungsziel darf nur einmal vorkommen.")
        targets.add(target)

        value = item.get("amount")
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            raise ValueError("Jeder Anteil benötigt einen positiven Eurobetrag.")
        try:
            amount = Decimal(str(value))
        except InvalidOperation as exc:
            raise ValueError("Jeder Anteil benötigt einen positiven Eurobetrag.") from exc
        if not amount.is_finite() or amount <= 0 or amount >= 10**12 or amount.as_tuple().exponent < -2:
            raise ValueError(
                "Beträge müssen positiv sein und dürfen höchstens zwei Nachkommastellen haben."
            )

        area = _optional_plan_text(item.get("area"), "Der Bereich")
        area_id = _optional_plan_text(item.get("area_id"), "Die Bereichs-ID", max_length=120)
        category = item.get("category")
        category_id = _optional_plan_text(item.get("category_id"), "Die Kategorie-ID", max_length=120)
        project = item.get("project")
        project_id = _optional_plan_text(item.get("project_id"), "Die Projekt-ID", max_length=120)
        if category is not None and not isinstance(category, str):
            raise ValueError("Die Kategorie muss eine Zeichenfolge sein.")
        if project is not None and not isinstance(project, str):
            raise ValueError("Das Projekt muss eine Zeichenfolge sein.")
        if isinstance(category, str):
            category = category.strip() or None
            if category is not None and len(category) > 120:
                raise ValueError("Die Kategorie darf höchstens 120 Zeichen enthalten.")
        if isinstance(project, str):
            project = project.strip() or None
            if project is not None and len(project) > 120:
                raise ValueError("Das Projekt darf höchstens 120 Zeichen enthalten.")

        pet_id = item.get("pet_id")
        pet_name = None
        pet_type = None
        if pet_id not in (None, ""):
            if not isinstance(pet_id, str) or not pet_id.strip():
                raise ValueError("Die Tierzuordnung ist ungültig.")
            pet_id = pet_id.strip()
            if valid_pets is None or pet_id not in valid_pets:
                raise ValueError("Die Tierzuordnung verweist nicht auf ein bekanntes Tier.")
            pet = valid_pets.get(pet_id) if isinstance(valid_pets, dict) else None
            if pet is not None:
                pet_name = _optional_plan_text(pet.get("name"), "Der Tiername", max_length=80)
                pet_type = _optional_plan_text(pet.get("pet_type"), "Der Tier-Typ", max_length=60)

        allocated_total += amount
        normalized.append(
            {
                "target": target,
                "amount": amount,
                "area": area,
                "area_id": area_id,
                "category": category,
                "category_id": category_id,
                "project": project,
                "project_id": project_id,
                "pet_id": pet_id,
                "pet_name": pet_name,
                "pet_type": pet_type,
            }
        )

    try:
        expected_total = abs(Decimal(str(total)))
    except InvalidOperation as exc:
        raise ValueError(
            "Die Aufteilung deckt den Buchungsbetrag nicht centgenau ab."
        ) from exc
    if not expected_total.is_finite() or allocated_total != expected_total:
        raise ValueError(
            "Die Aufteilung deckt den Buchungsbetrag nicht centgenau ab."
        )

    return [
        Allocation(
            target=str(item["target"]),
            amount=float(item["amount"]),
            area=item["area"],
            area_id=item["area_id"],
            category=item["category"],
            category_id=item["category_id"],
            project=item["project"],
            project_id=item["project_id"],
            pet_id=item["pet_id"],
            pet_name=item["pet_name"],
            pet_type=item["pet_type"],
        )
        for item in normalized
    ]


def split_amount(total: float, targets: list[str]) -> list[Allocation]:
    """Split a booking amount into positive cent-exact shares for its targets."""

    clean_targets = [target.strip() for target in targets if target.strip()]
    if not clean_targets or len(set(clean_targets)) != len(clean_targets):
        raise ValueError("At least one unique allocation target is required")
    cents = int(abs(_money(total)) * 100)
    base, remainder = divmod(cents, len(clean_targets))
    return [
        Allocation(
            target=target,
            amount=float(Decimal(base + (index < remainder)) / Decimal("100")),
        )
        for index, target in enumerate(clean_targets)
    ]


def _normalized_match_text(value: object, label: str, *, required: bool) -> str | None:
    if value is None:
        if required:
            raise ValueError(f"{label} muss als Text angegeben werden.")
        return None
    if not isinstance(value, str):
        raise ValueError(f"{label} muss als Text angegeben werden.")
    normalized = " ".join(value.split())
    if not normalized:
        if required:
            raise ValueError(f"{label} darf nicht leer sein.")
        return None
    return normalized


def _normalized_rule_text(
    value: object, label: str, *, required: bool, max_length: int = 120,
) -> str | None:
    normalized = _normalized_match_text(value, label, required=required)
    if normalized is not None and len(normalized) > max_length:
        raise ValueError(f"{label} darf höchstens {max_length} Zeichen enthalten.")
    return normalized


def _rule_priority(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 1000:
        raise ValueError("Die Regelpriorität muss eine ganze Zahl von 0 bis 1000 sein.")
    return value


def _rule_amount(value: object, label: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{label} muss als positive Zahl angegeben werden.")
    try:
        amount = _money(value)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{label} muss als positive Zahl angegeben werden.") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError(f"{label} muss als positive Zahl angegeben werden.")
    return float(amount)


def _contains_conditions_overlap(
    left: dict[str, object],
    right: dict[str, object],
    field: str,
    label: str,
) -> bool:
    """Prüfe, ob zwei normalisierte Enthält-Filter dieselbe Buchung treffen können."""
    try:
        left_filter = _normalized_match_text(
            left.get(field),
            label,
            required=False,
        )
        right_filter = _normalized_match_text(
            right.get(field),
            label,
            required=False,
        )
    except ValueError:
        # Ungültige Regeln werden an anderer Stelle validiert; der Konflikthinweis
        # darf sie nicht stillschweigend als disjunkt behandeln.
        return True

    if left_filter is None or right_filter is None:
        return True

    left_filter = left_filter.casefold()
    right_filter = right_filter.casefold()
    return left_filter in right_filter or right_filter in left_filter


def rule_conditions(rule: dict[str, Any]) -> dict[str, Any]:
    """Read the condition tree or convert a legacy rule to a conjunction."""
    if "conditions" in rule:
        return rule["conditions"]
    return {
        "operator": "and",
        "items": [
            {key: rule[key]} for key in RULE_CONDITION_FIELDS
            if rule.get(key) is not None and str(rule[key]).strip()
        ],
    }


def flat_rule_conditions(rule: dict[str, Any]) -> dict[str, Any] | None:
    """Expose the legacy shape only if it represents the complete expression."""
    group = rule_conditions(rule)
    if not isinstance(group, dict) or group.get("operator") != "and":
        return None
    result = {}
    for item in group.get("items", []):
        if not isinstance(item, dict) or len(item) != 1:
            return None
        key, value = next(iter(item.items()))
        if key not in RULE_CONDITION_FIELDS or key in result:
            return None
        result[key] = value
    return result


def _normalize_conditions(
    group: object, accounts: dict[str, dict[str, object]] | None = None, depth: int = 0,
) -> dict[str, Any]:
    """Validate all branches, including alternatives that did not match."""
    if depth >= MAX_CONDITION_DEPTH:
        raise ValueError("Höchstens acht Gruppenebenen sind möglich.")
    if not isinstance(group, dict) or set(group) != {"operator", "items"}:
        raise ValueError("Die Bedingungsgruppe ist ungültig.")
    operator = group["operator"]
    if operator not in ("and", "or"):
        raise ValueError("Wähle UND oder ODER für die Bedingungsgruppe.")
    if not isinstance(group["items"], list) or not group["items"]:
        raise ValueError("Jede Gruppe benötigt mindestens eine Bedingung.")
    items = []
    minimum, maximum = 0, float("inf")
    for item in group["items"]:
        if not isinstance(item, dict):
            raise ValueError("Die Bedingung muss ein Objekt sein.")
        if "operator" in item:
            items.append(_normalize_conditions(item, accounts, depth + 1))
            continue
        if len(item) != 1 or next(iter(item)) not in RULE_CONDITION_FIELDS:
            raise ValueError("Die Bedingung muss genau ein bekanntes Feld enthalten.")
        field, value = next(iter(item.items()))
        if field in ("amount_min", "amount_max"):
            value = _rule_amount(value, "Der Betrag")
            if value is None:
                raise ValueError("Der Betrag fehlt.")
            if field == "amount_min":
                minimum = max(minimum, value)
            else:
                maximum = min(maximum, value)
        elif field == "direction":
            if not isinstance(value, str) or value not in PLAN_DIRECTIONS:
                raise ValueError("Die Regelrichtung ist ungültig.")
        elif field == "account_id":
            value = _normalized_rule_text(value, "Die Konto-ID", required=True)
            if accounts is not None:
                _active_reference(value, accounts, "Die Konto-ID")
        elif field == "counterparty_account":
            if not isinstance(value, str) or not normalize_account_reference(value):
                raise ValueError("Das Gegenkonto fehlt.")
            value = normalize_account_reference(value)
            if value.startswith("…"):
                raise ValueError("Bitte das Gegenkonto vollständig angeben.")
        else:
            label = _RULE_TEXT_FIELDS[field]
            value = _normalized_rule_text(value, label, required=True, max_length=160)
        items.append({field: value})
    if operator == "and" and minimum > maximum:
        raise ValueError("Der Mindestbetrag darf den Höchstbetrag nicht überschreiten.")
    return {"operator": operator, "items": items}


def rule_definition_key(rule: dict[str, object]) -> str:
    """Return a stable key for one portable rule definition."""

    return json.dumps(
        {
            **{field: rule.get(field) for field in RULE_FIELDS if field not in RULE_CONDITION_FIELDS},
            "conditions": rule_conditions(rule),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _rule_conditions_overlap(left: dict[str, object], right: dict[str, object]) -> bool:
    """Prüfe, ob zwei Regelbedingungen dieselbe Buchung treffen können."""

    left_account = left.get("account_id")
    right_account = right.get("account_id")
    if (
        left_account not in (None, "")
        and right_account not in (None, "")
        and left_account != right_account
    ):
        return False

    left_groups = set()
    right_groups = set()
    for rule, groups in ((left, left_groups), (right, right_groups)):
        if rule.get("counterparty") not in (None, "") or rule.get("counterparty_account") not in (None, ""):
            groups.add("counterparty")
        for key in ("sender", "recipient", "purpose_contains"):
            if rule.get(key) not in (None, ""):
                groups.add(key)
        if rule.get("direction") not in (None, ""):
            groups.add("direction")
        if rule.get("amount_min") is not None or rule.get("amount_max") is not None:
            groups.add("amount")

    # Different matching dimensions are separate alternatives in the rule
    # catalog.  Treating every missing field as a wildcard creates noise such
    # as a payment-recipient rule conflicting with every purpose rule.
    shared = left_groups & right_groups
    if left_groups and right_groups and not shared:
        return False

    for field in shared.intersection(_RULE_TEXT_FIELDS):
        if not _contains_conditions_overlap(left, right, field, _RULE_TEXT_FIELDS[field]):
            return False

    if "counterparty" in shared:
        left_reference = normalize_account_reference(left.get("counterparty_account", ""))
        right_reference = normalize_account_reference(right.get("counterparty_account", ""))
        if left_reference and right_reference and left_reference != right_reference:
            return False

    if "direction" in shared:
        if left.get("direction") != right.get("direction"):
            return False

    if "amount" in shared:
        left_min = Decimal(str(left.get("amount_min") or 0))
        right_min = Decimal(str(right.get("amount_min") or 0))
        left_max = left.get("amount_max")
        right_max = right.get("amount_max")
        if left_max is not None and left_min > Decimal(str(left_max)):
            return False
        if right_max is not None and right_min > Decimal(str(right_max)):
            return False
        if left_max is not None and right_min > Decimal(str(left_max)):
            return False
        if right_max is not None and left_min > Decimal(str(right_max)):
            return False
    return True


def _merge_branch(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any] | None:
    """Keep the stricter filter when an AND branch repeats a field."""
    merged = {**left, **right}
    for key in left.keys() & right.keys():
        a, b = left[key], right[key]
        if key == "amount_min":
            merged[key] = max(a, b)
        elif key == "amount_max":
            merged[key] = min(a, b)
        elif key in _RULE_TEXT_FIELDS:
            if not _contains_conditions_overlap(left, right, key, key):
                return None
            merged[key] = max(a, b, key=len)
        elif a != b:
            return None
    return merged


def _conflict_branches(group: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand small expressions for the advisory check only.

    Actual booking conflicts always use the complete tree. Avoid exponential
    expansion in the rule overview for many independent sets of alternatives.
    """
    alternatives = group["operator"] == "or"
    branches = [] if alternatives else [{}]
    for item in group["items"]:
        options = _conflict_branches(item) if "operator" in item else [item]
        if alternatives:
            branches.extend(options)
        else:
            if len(branches) * len(options) > 64:
                return []
            branches = [
                merged for left in branches for right in options
                if (merged := _merge_branch(left, right)) is not None
            ]
        if len(branches) > 64:
            return []
    return branches


def rule_conflict_index(rules: list[dict[str, object]]) -> dict[str, list[str]]:
    """Indiziere aktive Regeln gleicher Priorität mit möglichen Überschneidungen."""

    candidates = []
    for rule in rules:
        if not isinstance(rule, dict) or rule.get("active") is not True:
            continue
        rule_id = rule.get("id")
        if not isinstance(rule_id, str) or not rule_id:
            continue
        try:
            priority = _rule_priority(rule.get("priority", 100))
            branches = _conflict_branches(_normalize_conditions(rule_conditions(rule)))
        except ValueError:
            continue
        candidates.append((rule_id, priority, branches))

    conflicts: dict[str, set[str]] = {}
    for index, (left_id, left_priority, left) in enumerate(candidates):
        for right_id, right_priority, right in candidates[index + 1:]:
            if left_priority != right_priority or not any(
                _rule_conditions_overlap(a, b) for a in left for b in right
            ):
                continue
            conflicts.setdefault(left_id, set()).add(right_id)
            conflicts.setdefault(right_id, set()).add(left_id)
    return {rule_id: sorted(rule_ids) for rule_id, rule_ids in conflicts.items()}


def _active_reference(
    reference_id: str,
    references: dict[str, dict[str, object]],
    label: str,
) -> None:
    reference = references.get(reference_id)
    if reference is None or reference.get("active") is False:
        raise ValueError(f"{label} verweist nicht auf einen aktiven Eintrag.")


def _active_catalog_references(
    catalogs: dict[str, list[dict[str, object]]], kind: str,
) -> dict[str, dict[str, object]]:
    entries = catalogs.get(kind, [])
    if not isinstance(entries, list):
        return {}
    return {
        entry["id"]: entry
        for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    }


def _rule_share_percent(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError("Der prozentuale Anteil muss als Zahl angegeben werden.")
    try:
        share = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Der prozentuale Anteil muss als Zahl angegeben werden.") from exc
    if not share.is_finite() or not Decimal("0.01") <= share <= Decimal("100.00"):
        raise ValueError("Der prozentuale Anteil muss zwischen 0,01 und 100,00 liegen.")
    if share != share.quantize(Decimal("0.01")):
        raise ValueError("Der prozentuale Anteil darf höchstens zwei Nachkommastellen haben.")
    return share


def validate_rule_payload(
    payload: object,
    *,
    valid_targets: set[str],
    accounts: dict[str, dict[str, object]],
    catalogs: dict[str, list[dict[str, object]]],
    pets: dict[str, dict[str, object]],
    partial: bool = False,
) -> dict[str, object]:
    """Validate one persisted booking-rule payload and normalize its fields."""

    if not isinstance(payload, dict):
        raise ValueError("Die Regeldaten müssen ein Objekt sein.")
    unknown = set(payload) - RULE_FIELDS
    if unknown:
        raise ValueError("Die Regeldaten enthalten ein unbekanntes Feld.")

    normalized: dict[str, object] = {}
    if not partial or "label" in payload:
        normalized["label"] = _normalized_rule_text(
            payload.get("label"), "Die Regelbezeichnung", required=True
        )
    if not partial or "active" in payload:
        active = payload.get("active", True)
        if not isinstance(active, bool):
            raise ValueError("Der Aktivstatus muss ein boolescher Wert sein.")
        normalized["active"] = active
    if not partial or "priority" in payload:
        normalized["priority"] = _rule_priority(payload.get("priority", 100))
    if "conditions" in payload and any(payload.get(key) is not None for key in RULE_CONDITION_FIELDS):
        raise ValueError("Gruppen und einzelne Regelfelder dürfen nicht gemischt werden.")
    if not partial or "conditions" in payload or any(key in payload for key in RULE_CONDITION_FIELDS):
        normalized["conditions"] = _normalize_conditions(rule_conditions(payload), accounts)
    if not partial or "allocations" in payload:
        allocations = payload.get("allocations")
        if not isinstance(allocations, list) or not allocations:
            raise ValueError("Die Regelaufteilung muss eine nicht leere Liste sein.")
        seen_targets: set[str] = set()
        total_share = Decimal("0")
        normalized_allocations: list[dict[str, object]] = []
        catalog_references = {
            kind: _active_catalog_references(catalogs, kind) for kind in CATALOG_KINDS
        }
        for allocation in allocations:
            if not isinstance(allocation, dict):
                raise ValueError("Jeder Regelanteil muss ein Objekt sein.")
            unknown_allocation = set(allocation) - RULE_ALLOCATION_FIELDS
            if unknown_allocation:
                raise ValueError("Ein Regelanteil enthält ein unbekanntes Feld.")
            target = _normalized_rule_text(
                allocation.get("target"), "Das Aufteilungsziel", required=True
            )
            if target not in valid_targets:
                raise ValueError("Eine Zuordnung verweist nicht auf eine bekannte Person.")
            if target in seen_targets:
                raise ValueError("Jedes Zuordnungsziel darf nur einmal vorkommen.")
            seen_targets.add(target)
            share_percent = _rule_share_percent(allocation.get("share_percent"))
            total_share += share_percent

            normalized_allocation: dict[str, object] = {
                "target": target,
                "share_percent": float(share_percent),
            }
            for field, kind, label in (
                ("area_id", "areas", "Die Bereichs-ID"),
                ("category_id", "categories", "Die Kategorie-ID"),
                ("project_id", "projects", "Die Projekt-ID"),
            ):
                reference_id = _normalized_rule_text(
                    allocation.get(field), label, required=False
                )
                if reference_id is not None:
                    _active_reference(reference_id, catalog_references[kind], label)
                normalized_allocation[field] = reference_id
            pet_id = _normalized_rule_text(
                allocation.get("pet_id"), "Die Tier-ID", required=False
            )
            if pet_id is not None:
                _active_reference(pet_id, pets, "Die Tier-ID")
            normalized_allocation["pet_id"] = pet_id
            normalized_allocations.append(normalized_allocation)
        if total_share != Decimal("100"):
            raise ValueError("Die Regelanteile müssen zusammen genau 100 Prozent ergeben.")
        normalized["allocations"] = normalized_allocations
    return normalized


def _matching_conditions(
    group: dict[str, Any], booking: dict[str, Any],
) -> list[tuple[str, Any]]:
    """Collect matching leaves, using the first matching branch of each OR group."""
    matched = []
    for item in group["items"]:
        if "operator" in item:
            hits = _matching_conditions(item, booking)
        else:
            field, value = next(iter(item.items()))
            actual = booking.get(field)
            if field in _RULE_TEXT_FIELDS:
                matches = value.casefold() in (actual or "").casefold()
            elif field == "amount_min":
                matches = booking["amount"] >= Decimal(str(value))
            elif field == "amount_max":
                matches = booking["amount"] <= Decimal(str(value))
            else:
                matches = actual == value
            hits = [(field, value)] if matches else []
        if group["operator"] == "or":
            if hits:
                return hits
        elif not hits:
            return []
        else:
            matched.extend(hits)
    return matched


def _rule_match_reason(hits: list[tuple[str, Any]], accounts: dict[str, Any]) -> str:
    reasons = []
    for field, value in hits:
        if field == "account_id":
            reasons.append(f"Konto „{accounts[value].get('label') or value}“.")
        elif field == "counterparty":
            reasons.append(f"Gegenpartei enthält „{value}“.")
        elif field == "sender":
            reasons.append(f"Absender enthält „{value}“.")
        elif field == "recipient":
            reasons.append(f"Zahlungsempfänger enthält „{value}“.")
        elif field == "purpose_contains":
            reasons.append(f"Verwendungszweck enthält „{value}“.")
        elif field == "counterparty_account":
            reasons.append("Gegenkonto stimmt überein.")
        elif field == "direction":
            direction = {"income": "Einnahme", "expense": "Ausgabe", "saving": "Rücklage"}[value]
            reasons.append(f"Richtung „{direction}“ stimmt überein.")
        elif field == "amount_min":
            reasons.append(f"Betrag mindestens {value:.2f} €.")
        elif field == "amount_max":
            reasons.append(f"Betrag höchstens {value:.2f} €.")
    if not any(field == "account_id" for field, _ in hits):
        reasons.insert(0, "Alle Konten (keine Kontobedingung).")
    return " ".join(reasons)


def _materialize_rule_allocations(
    amount: object, allocations: list[dict[str, object]]
) -> list[dict[str, object]] | None:
    try:
        total = abs(_money(amount))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Der Buchungsbetrag ist ungültig.") from exc
    if int(total * 100) < len(allocations):
        return None

    amounts: list[Decimal] = []
    materialized: list[dict[str, object]] = []
    for allocation in allocations:
        share_amount = (total * Decimal(str(allocation["share_percent"])) / Decimal("100")).quantize(
            MONEY_QUANT, rounding=ROUND_HALF_UP
        )
        amounts.append(max(MONEY_QUANT, share_amount))

    remainder = total - sum(amounts, Decimal("0.00"))
    if remainder >= 0:
        amounts[0] += remainder
    else:
        remaining = -remainder
        for index, share_amount in enumerate(amounts):
            reduction = min(share_amount - MONEY_QUANT, remaining)
            amounts[index] = share_amount - reduction
            remaining -= reduction
            if remaining == 0:
                break
        if remaining != 0:
            return None

    for allocation, share_amount in zip(allocations, amounts, strict=True):
        materialized.append({**allocation, "amount": float(share_amount)})
    return materialized


def _unresolved_rule_suggestion(reason: str) -> dict[str, object]:
    return {
        "status": "unresolved",
        "suggestion": None,
        "conflicts": [],
        "reason": reason,
    }


def rule_match_fields(booking: dict[str, Any]) -> dict[str, Any]:
    """Normalize once for both the rule engine and historical previews."""
    amount = _money(booking.get("amount", 0))
    return {
        "amount": abs(amount),
        "direction": booking.get("direction") or ("income" if amount >= 0 else "expense"),
        "counterparty_account": normalize_account_reference(booking.get("counterparty_account", "")),
        "account_id": _normalized_match_text(
            booking.get("account_id"), "Die Konto-ID", required=False
        ),
        "counterparty": _normalized_match_text(
            booking.get("counterparty"), "Die Gegenpartei", required=False
        ),
        "sender": _normalized_match_text(booking.get("sender"), "Der Absender", required=False),
        "recipient": _normalized_match_text(booking_recipient(booking), "Der Zahlungsempfänger", required=False),
        "purpose_contains": _normalized_match_text(
            booking.get("purpose"), "Der Verwendungszweck", required=False
        ),
    }


def rule_suggestion(
    booking: dict[str, object],
    rules: list[dict[str, object]],
    *,
    accounts: dict[str, dict[str, object]],
    valid_targets: set[str],
    catalogs: dict[str, list[dict[str, object]]],
    pets: dict[str, dict[str, object]],
) -> dict[str, object]:
    """Project the one unambiguous active rule suggestion for a booking."""

    if not isinstance(booking, dict) or not isinstance(rules, list):
        return _unresolved_rule_suggestion("Die Buchungs- oder Regeldaten sind ungültig.")
    try:
        normalized_booking = rule_match_fields(booking)
        if normalized_booking["amount"] <= 0:
            return _unresolved_rule_suggestion("Der Buchungsbetrag muss positiv sein.")
    except (InvalidOperation, TypeError):
        return _unresolved_rule_suggestion("Der Buchungsbetrag ist ungültig.")
    except ValueError:
        return _unresolved_rule_suggestion(
            "Die Matching-Felder der Buchung sind ungültig."
        )
    matches = []
    for rule in rules:
        if not isinstance(rule, dict) or rule.get("active") is not True:
            continue
        try:
            # Resolve priority before validating references so broken winners stay visible.
            priority = _rule_priority(rule.get("priority", 100))
            conditions = _normalize_conditions(rule_conditions(rule))
        except ValueError:
            continue
        hits = _matching_conditions(conditions, normalized_booking)
        if hits:
            matches.append((priority, rule, hits))
    if not matches:
        return _unresolved_rule_suggestion("Keine aktive Regel passt zu dieser Buchung.")
    matches.sort(key=lambda match: (-match[0], str(match[1].get("id", ""))))
    highest_matches = [match for match in matches if match[0] == matches[0][0]]
    validated_matches = []
    errors = []
    for _, rule, hits in highest_matches:
        try:
            normalized = validate_rule_payload(
                {field: rule[field] for field in RULE_FIELDS if field in rule},
                valid_targets=valid_targets, accounts=accounts, catalogs=catalogs, pets=pets,
            )
        except ValueError as exc:
            errors.append(f"Regel „{rule.get('label') or rule.get('id', '')}“: {exc}")
        else:
            validated_matches.append((rule, normalized, hits))
    if errors:
        return _unresolved_rule_suggestion(" ".join(errors))
    if len(highest_matches) > 1:
        return {
            "status": "conflict",
            "suggestion": None,
            "conflicts": [str(rule.get("id", "")) for _, rule, _ in highest_matches],
        }
    rule, normalized, hits = validated_matches[0]
    allocations = _materialize_rule_allocations(
        booking.get("amount"), normalized["allocations"]
    )
    if allocations is None:
        return _unresolved_rule_suggestion(
            "Die Regelaufteilung kann für diesen Buchungsbetrag nicht positiv in Cent materialisiert werden."
        )
    reason = _rule_match_reason(hits, accounts)
    return {
        "status": "suggested",
        "suggestion": {
            "rule_id": str(rule.get("id", "")),
            "rule_label": normalized["label"],
            "reason": reason,
            "allocations": allocations,
        },
        "conflicts": [],
    }


def rule_payload_from_booking(booking: dict[str, object]) -> dict[str, object]:
    """Create a reusable rule template from confirmed booking allocations."""

    if not isinstance(booking, dict):
        raise ValueError("Die Buchungsdaten müssen ein Objekt sein.")
    allocations = booking.get("allocations")
    if not isinstance(allocations, list) or not allocations:
        raise ValueError("Die Buchung benötigt bestätigte Aufteilungen.")
    total = abs(_money(booking.get("amount", sum(
        _money(item.get("amount", 0)) for item in allocations if isinstance(item, dict)
    ))))
    if total <= 0:
        raise ValueError("Die Buchung benötigt einen positiven Betrag.")
    template_allocations: list[dict[str, object]] = []
    assigned = Decimal("0")
    for allocation in allocations:
        if not isinstance(allocation, dict):
            raise ValueError("Jeder Buchungsanteil muss ein Objekt sein.")
        amount = _money(allocation.get("amount", 0))
        if amount <= 0:
            raise ValueError("Jeder Buchungsanteil benötigt einen positiven Betrag.")
        share = (amount / total * Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        assigned += share
        template_allocations.append(
            {
                "target": allocation.get("target"),
                "share_percent": float(share),
                "area_id": allocation.get("area_id"),
                "category_id": allocation.get("category_id"),
                "project_id": allocation.get("project_id"),
                "pet_id": allocation.get("pet_id"),
            }
        )
    template_allocations[0]["share_percent"] = float(
        Decimal(str(template_allocations[0]["share_percent"])) + Decimal("100") - assigned
    )
    counterparty = _normalized_match_text(
        booking.get("counterparty"), "Die Gegenpartei", required=False
    )
    purpose = _normalized_match_text(
        booking.get("purpose"), "Der Verwendungszweck", required=False
    )
    return {
        "label": counterparty or (purpose[:120] if purpose else "Buchungsregel"),
        "active": True,
        "priority": 100,
        "account_id": _normalized_match_text(
            booking.get("account_id"), "Die Konto-ID", required=False
        ),
        "counterparty": counterparty,
        "purpose_contains": None,
        "allocations": template_allocations,
    }


def month_snapshot(
    *,
    planned_total: float,
    actual_total: float,
    planned_remaining: float,
    unresolved_total: float,
) -> MonthSnapshot:
    """Build the overview numbers without mixing unresolved bookings into the forecast."""

    plan = _money(planned_total)
    actual = _money(actual_total)
    forecast = _money(actual + _money(planned_remaining))
    variance = _money(forecast - plan)
    unresolved = abs(_money(unresolved_total))
    return MonthSnapshot(
        plan=float(plan),
        forecast=float(forecast),
        actual=float(actual),
        variance=float(variance),
        unresolved_total=float(unresolved),
        has_unresolved=unresolved > 0,
    )


def signed_plan_amount(item: dict[str, object]) -> float:
    """Return a plan amount with imported positive values in balance direction."""

    amount = float(item.get("amount", 0))
    direction = item.get("direction")
    if direction == "income":
        return abs(amount)
    if direction in {"expense", "saving"}:
        return -abs(amount)
    return amount


def _month_window(month: str) -> tuple[date, date]:
    """Return the first and last day represented by an ISO month value."""

    match = re.fullmatch(r"(\d{4})-(\d{2})", str(month))
    if match is None:
        raise ValueError("Der Monat muss im Format JJJJ-MM angegeben werden.")
    year, month_number = (int(value) for value in match.groups())
    if not 1 <= month_number <= 12:
        raise ValueError("Der Monat muss zwischen 01 und 12 liegen.")
    first = date(year, month_number, 1)
    if month_number == 12:
        if year == 9999:
            return first, date.max
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month_number + 1, 1)
    return first, next_month.fromordinal(next_month.toordinal() - 1)


def _stored_plan_date(value: object) -> date | None:
    """Read a persisted plan date without making malformed legacy data fatal."""

    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _feed_purchase_dates(profile: dict[str, object]) -> list[date]:
    """Return valid, unique purchase dates from current and legacy fields."""

    values: list[object] = []
    history = profile.get("purchase_dates", [])
    if isinstance(history, list):
        values.extend(history)
    values.append(profile.get("last_purchase_date"))
    dates = {
        parsed
        for value in values
        if (parsed := _stored_plan_date(value)) is not None
    }
    return sorted(dates)


def feed_profile_forecast(
    profile: dict[str, object], *, today: date | None = None
) -> dict[str, object]:
    """Calculate a transparent next-purchase estimate for one feed profile."""

    reference_date = today or date.today()
    purchases = _feed_purchase_dates(profile)
    last_purchase = purchases[-1] if purchases else None
    average_interval_weeks: float | None = None
    if len(purchases) >= 2:
        average_days = (purchases[-1] - purchases[0]).days / (len(purchases) - 1)
        average_interval_weeks = round(average_days / 7, 2)

    manual_interval = profile.get("interval_weeks")
    if isinstance(manual_interval, (int, float, Decimal)) and not isinstance(manual_interval, bool):
        effective_interval = float(manual_interval)
        interval_source = "manual"
    elif average_interval_weeks is not None:
        effective_interval = average_interval_weeks
        interval_source = "average"
    else:
        effective_interval = None
        interval_source = "none"

    next_purchase: date | None = None
    if last_purchase is not None and effective_interval is not None:
        interval_days = max(1, int(Decimal(str(effective_interval)) * 7 + Decimal("0.5")))
        next_purchase = last_purchase + timedelta(days=interval_days)

    due_soon_days = profile.get("due_soon_days", 14)
    if isinstance(due_soon_days, bool) or not isinstance(due_soon_days, int):
        due_soon_days = 14
    if next_purchase is None:
        status = "planned"
        days_until = None
    else:
        days_until = (next_purchase - reference_date).days
        if days_until < 0:
            status = "overdue"
        elif days_until == 0:
            status = "due"
        elif days_until <= due_soon_days:
            status = "due_soon"
        else:
            status = "planned"

    return {
        "last_purchase_date": last_purchase.isoformat() if last_purchase else None,
        "purchase_count": len(purchases),
        "average_interval_weeks": average_interval_weeks,
        "effective_interval_weeks": effective_interval,
        "interval_source": interval_source,
        "next_purchase_date": next_purchase.isoformat() if next_purchase else None,
        "status": status,
        "days_until_purchase": days_until,
    }


def record_feed_profile_purchase(
    profile: dict[str, object],
    purchase_date: object = None,
    *,
    today: date | None = None,
) -> str:
    """Record one confirmed purchase and return its normalized ISO date."""

    if profile.get("active", True) is False:
        raise ValueError(
            "Ein archiviertes Futterprofil muss vor dem Kauf reaktiviert werden."
        )
    reference_date = today or date.today()
    normalized_date = (
        reference_date.isoformat()
        if purchase_date in (None, "")
        else purchase_date.strip()
        if isinstance(purchase_date, str)
        else None
    )
    if not normalized_date:
        raise ValueError("Bitte ein Kaufdatum im Format JJJJ-MM-TT angeben.")
    try:
        parsed_purchase_date = date.fromisoformat(normalized_date)
    except ValueError as exc:
        raise ValueError(
            "Das Kaufdatum muss im Format JJJJ-MM-TT angegeben werden."
        ) from exc
    if parsed_purchase_date.isoformat() != normalized_date:
        raise ValueError(
            "Das Kaufdatum muss im Format JJJJ-MM-TT angegeben werden."
        )
    if parsed_purchase_date > reference_date:
        raise ValueError("Das Kaufdatum darf nicht in der Zukunft liegen.")

    history = profile.get("purchase_dates", [])
    history_values = history if isinstance(history, list) else []
    purchase_dates = {
        value
        for value in history_values
        if isinstance(value, str)
        and _stored_plan_date(value) is not None
    }
    purchase_dates.add(normalized_date)
    profile["purchase_dates"] = sorted(purchase_dates)
    profile["last_purchase_date"] = profile["purchase_dates"][-1]
    return normalized_date


def feed_profile_month_values(
    profile: dict[str, object], month: str, *, today: date | None = None
) -> tuple[float, float]:
    """Return ``(monthly_budget, scheduled_cashflow)`` for a feed estimate.

    Feed profiles are concrete forecast events, not normalized monthly plan
    items. Their budget contribution is therefore zero, avoiding double count.
    """

    if not profile.get("active", True):
        return 0.0, 0.0
    forecast = feed_profile_forecast(profile, today=today)
    next_purchase = _stored_plan_date(forecast["next_purchase_date"])
    if next_purchase is None:
        return 0.0, 0.0
    month_start, month_end = _month_window(month)
    if not month_start <= next_purchase <= month_end:
        return 0.0, 0.0
    return 0.0, -float(_money(profile.get("expected_cost", 0)))


def _plan_item_occurs_in_month(
    item: dict[str, object],
    month_start: date,
    month_end: date,
    frequency_months: int | None,
) -> bool:
    """Return whether a plan item's concrete payment falls in a month."""

    start = _stored_plan_date(item.get("start_date"))
    end = _stored_plan_date(item.get("end_date"))
    if start and month_end < start or end and month_start > end:
        return False

    due_date = _stored_plan_date(item.get("due_date"))
    if frequency_months is None:
        payment_date = due_date or start
        return payment_date is not None and month_start <= payment_date <= month_end

    anchor = due_date or start
    if anchor:
        if anchor > month_end:
            return False
        month_delta = (month_start.year - anchor.year) * 12 + month_start.month - anchor.month
        return month_delta >= 0 and month_delta % frequency_months == 0

    # A due day is enough to anchor an interval to January without inventing a
    # concrete year. This makes quarterly/annual legacy entries deterministic.
    due_day = item.get("due_day")
    if due_day not in (None, ""):
        return (month_start.month - 1) % frequency_months == 0

    # Legacy monthly entries have always contributed to every month. For a
    # longer rhythm without an anchor, keep the normalized budget value but do
    # not claim a concrete cash-flow date that the data does not provide.
    return frequency_months == 1


def plan_amount_at(item: dict, when: date) -> float:
    """A missing first start means the original amount applied since inception."""
    if not item.get("amounts"):
        return float(item.get("amount", 0))
    for row in reversed(item["amounts"]):
        if not row["valid_from"] or row["valid_from"] <= when.isoformat():
            return float(row["amount"])
    return 0.0


def plan_item_month_values(
    item: dict[str, object], month: str
) -> tuple[float, float]:
    """Return ``(monthly_plan, scheduled_cashflow)`` for one plan item.

    The first value is the normalized budget contribution. The second value is
    the concrete amount still expected in the selected month. Both values are
    signed according to the plan direction.
    """

    month_start, month_end = _month_window(month)
    if not item.get("active", True):
        return 0.0, 0.0

    due = _overview_plan_payment_date(item, month_start, month_end)
    start, end = _stored_plan_date(item.get("start_date")), _stored_plan_date(item.get("end_date"))
    if (start and due < start) or (end and due > end):
        return 0.0, 0.0
    amount = abs(_money(plan_amount_at(item, due)))
    remaining_value = item.get("remaining_amount")
    if item.get("amounts") and len(item["amounts"]) > 1:
        remaining_value = None
    remaining = amount if remaining_value is None else min(amount, abs(_money(remaining_value)))
    remaining = max(Decimal(0), remaining - _money(item.get("_paid", 0)))
    if item.get("_closed"):
        remaining = Decimal(0)

    frequency = item.get("frequency_months", 1)
    if frequency is not None and (
        isinstance(frequency, bool) or not isinstance(frequency, int) or frequency <= 0
    ):
        frequency = 1

    occurs = _plan_item_occurs_in_month(item, month_start, month_end, frequency)
    if frequency is None:
        budget = amount if occurs else Decimal("0.00")
    else:
        budget = (amount / Decimal(frequency)).quantize(
            MONEY_QUANT, rounding=ROUND_HALF_UP
        )

    signed_budget = signed_plan_amount({**item, "amount": float(budget)})
    signed_scheduled = signed_plan_amount(
        {**item, "amount": float(remaining if occurs else Decimal("0.00"))}
    )
    return signed_budget, signed_scheduled


def is_actual(booking: dict) -> bool:
    """Legacy rows without status are posted. Transfers affect only bank balances."""
    return booking.get("status", "resolved") == "resolved" and not booking.get("transfer_id")


def matches_booking_history(
    booking: dict, *, status: str | None = None, start: date | None = None, end: date | None = None
) -> bool:
    """Share the review queue's date and status rules with the overview and sensor."""
    if status == "open":
        if booking.get("status") == "resolved":
            return False
    elif status and booking.get("status") != status:
        return False
    booking_date = _overview_booking_date(booking)
    return (
        booking_date is not None
        and (start is None or booking_date >= start)
        and (end is None or booking_date <= end)
    )


def open_bookings(data: dict, month: str) -> list[dict]:
    return [
        row for row in data.get("bookings", [])
        if isinstance(row, dict) and row.get("status") == "unresolved"
        and not row.get("transfer_id") and str(row.get("booking_date", ""))[:7] == month
    ]


def monthly_items(data: dict, month: str) -> list[dict]:
    """Apply confirmed payments to one occurrence, never to the recurring template."""
    paid = {}
    closed = set()
    for booking in data.get("bookings", []):
        if not isinstance(booking, dict) or not is_actual(booking):
            continue
        key = booking.get("plan_item_id")
        if not key or str(booking.get("booking_date", ""))[:7] != month:
            continue
        paid[key] = paid.get(key, Decimal(0)) + abs(_overview_booking_amount(booking))
        if booking.get("settled"):
            closed.add(key)
    items = []
    for item in data.get("plan_items", []):
        if not isinstance(item, dict) or not item.get("active", True):
            continue
        key = item.get("id")
        if key in paid:
            item = {**item, "_paid": paid[key], "_closed": key in closed}
        items.append(item)
    return items


def overview_values(data: dict, month: str, *, today: date | None = None) -> dict:
    """Return monthly finances and the all-month review queue size."""
    start, end = _month_window(month)
    today = today or date.today()
    period = overview_period(data, start, end, today=today)
    _, _, planned_by_direction, _ = _overview_breakdown_groups(data, month)
    payment_candidates = []
    for item in monthly_items(data, month):
        _, scheduled = plan_item_month_values(item, month)
        due = _overview_plan_payment_date(item, start, end)
        if scheduled and due >= today and (item.get("due_day") or item.get("due_date") or item.get("start_date")):
            payment_candidates.append((abs(_money(scheduled)), due))
    return {
        **period,
        "planned_balance": period["plan"],
        "actual_balance": period["actual"],
        "planned_income": float(_money(planned_by_direction["income"])),
        "planned_expenses": float(_money(planned_by_direction["expense"])),
        "planned_savings": float(_money(planned_by_direction["saving"])),
        "unresolved_amount": period["unresolved_total"],
        "household_balance": period["actual"],
        "next_major_payment": (
            max(payment_candidates, key=lambda candidate: (candidate[0], -candidate[1].toordinal()))[1].isoformat()
            if payment_candidates
            else None
        ),
        "unresolved_bookings": sum(
            1 for booking in data.get("bookings", [])
            if isinstance(booking, dict) and matches_booking_history(booking, status="open")
        ),
    }


def _report_months(start: date, end: date) -> list[str]:
    if not isinstance(start, date) or not isinstance(end, date) or start > end:
        raise ValueError("Der Zeitraum ist ungültig.")
    current = date(start.year, start.month, 1)
    last = date(end.year, end.month, 1)
    months = []
    while current <= last:
        months.append(current.isoformat()[:7])
        if current == last:
            break
        current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)
    return months


def overview_period(
    data: dict[str, object], start: date, end: date, *, today: date | None = None
) -> dict[str, object]:
    """Aggregate the resolved household cashflow for an inclusive date range."""

    months = _report_months(start, end)
    plan = Decimal("0.00")
    scheduled = Decimal("0.00")
    actual = Decimal("0.00")
    feed_forecast = Decimal("0.00")
    unresolved_total = Decimal("0.00")
    unresolved_count = 0
    for month in months:
        month_start, month_end = _month_window(month)
        clipped_start, clipped_end = max(start, month_start), min(end, month_end)
        if clipped_start > clipped_end:
            continue
        for item in monthly_items(data, month):
            monthly, remaining = plan_item_month_values(item, month)
            plan += _money(monthly)
            due = _overview_plan_payment_date(item, month_start, month_end)
            if clipped_start <= due <= clipped_end:
                scheduled += _money(remaining)
        for profile in data.get("feed_profiles", []):
            if isinstance(profile, dict) and profile.get("active", True):
                forecast = feed_profile_forecast(profile, today=today)
                due = _stored_plan_date(forecast.get("next_purchase_date"))
                if due and clipped_start <= due <= clipped_end:
                    feed_forecast -= _money(profile.get("expected_cost", 0))
        for booking in data.get("bookings", []) if isinstance(data.get("bookings"), list) else []:
            if not isinstance(booking, dict):
                continue
            booking_date = _overview_booking_date(booking)
            if booking_date is None or not clipped_start <= booking_date <= clipped_end:
                continue
            amount = _overview_booking_amount(booking)
            if is_actual(booking):
                actual += amount
            elif booking.get("status") == "unresolved" and not booking.get("transfer_id"):
                unresolved_count += 1
                unresolved_total += abs(amount)
    forecast = actual + scheduled + feed_forecast
    return {
        "plan": float(_money(plan)),
        "forecast": float(_money(forecast)),
        "actual": float(_money(actual)),
        "variance": float(_money(forecast - plan)),
        "unresolved_total": float(_money(unresolved_total)),
        "unresolved_count": unresolved_count,
        "feed_forecast_total": float(_money(feed_forecast)),
    }


def cashflow_series(
    data: dict[str, object], start: date, end: date
) -> list[dict[str, object]]:
    """Return one signed cashflow entry for every month in an inclusive range."""

    result = []
    for month in _report_months(start, end):
        month_start, month_end = _month_window(month)
        period = overview_period(data, max(start, month_start), min(end, month_end))
        income = expense = savings = Decimal("0.00")
        for booking in data.get("bookings", []) if isinstance(data.get("bookings"), list) else []:
            if not isinstance(booking, dict) or not is_actual(booking):
                continue
            if not (max(start, month_start) <= (_overview_booking_date(booking) or date.min) <= min(end, month_end)):
                continue
            amount = _overview_booking_amount(booking)
            if booking.get("direction") == "saving" or booking.get("saving_payment"):
                savings += amount
            elif amount >= 0:
                income += amount
            else:
                expense += amount
        entry = {"month": month, "income": float(_money(income)), "expenses": float(_money(expense)), "savings": float(_money(savings)), **period}
        result.append(entry)
    return result


def overview_report(
    data: dict[str, object], start: date, end: date
) -> dict[str, object]:
    """Return period totals and allocation dimensions for reporting consumers."""

    dimensions: dict[str, list[dict[str, object]]] = {}
    for kind in CATALOG_KINDS:
        groups: dict[str, dict[str, object]] = {}
        for month in _report_months(start, end):
            comparison = overview_comparison(data, month).get(kind, [])
            for entry in comparison:
                key = str(entry["key"])
                group = groups.setdefault(key, {"key": key, "name": entry["name"], "plan": 0.0, "forecast": 0.0, "actual": 0.0, "variance": 0.0, "forecast_variance": 0.0, "variance_percent": None})
                for field in ("plan", "forecast", "actual", "variance", "forecast_variance"):
                    group[field] = float(group[field]) + float(entry[field])
        for group in groups.values():
            plan = float(group["plan"])
            group["variance_percent"] = None if plan == 0 else round(float(group["variance"]) / abs(plan) * 100, 2)
        dimensions[kind] = list(groups.values())
    specs = {
        "persons": ("target", data.get("persons", []), "name"),
        "accounts": ("account_id", data.get("accounts", []), "label"),
        "pets": ("pet_id", data.get("pets", []), "name"),
    }
    for kind, (field, records, label_field) in specs.items():
        labels = {}
        for item in records if isinstance(records, list) else []:
            if not isinstance(item, dict):
                continue
            identifier = item.get("entity_id") if field == "target" else item.get("id")
            if identifier:
                labels[str(identifier)] = str(item.get(label_field) or item.get("name") or identifier)
        groups: dict[str, Decimal] = {}
        for booking in data.get("bookings", []) if isinstance(data.get("bookings"), list) else []:
            if not isinstance(booking, dict) or not is_actual(booking):
                continue
            booking_date = _overview_booking_date(booking)
            if booking_date is None or not start <= booking_date <= end:
                continue
            amount = _overview_booking_amount(booking)
            if field == "account_id":
                key = str(booking.get("account_id") or "__unassigned__")
                groups[key] = groups.get(key, Decimal("0.00")) + amount
                continue
            allocations = booking.get("allocations") if isinstance(booking.get("allocations"), list) else []
            for allocation in allocations:
                if not isinstance(allocation, dict):
                    continue
                key = str(allocation.get(field) or "__unassigned__")
                share = abs(_overview_booking_amount(allocation))
                groups[key] = groups.get(key, Decimal("0.00")) + (share if amount >= 0 else -share)
        dimensions[kind] = [{"key": key, "name": labels.get(key, "Nicht zugeordnet"), "actual": float(_money(value))} for key, value in groups.items()]
    return {**overview_period(data, start, end), "dimensions": dimensions, "cashflow": cashflow_series(data, start, end)}


def _overview_catalog_entries(
    data: dict[str, object], kind: str
) -> dict[str, dict[str, object]]:
    catalogs = data.get("catalogs")
    entries = catalogs.get(kind, []) if isinstance(catalogs, dict) else []
    if not isinstance(entries, list):
        return {}
    return {
        str(entry.get("id")): entry
        for entry in entries
        if isinstance(entry, dict) and entry.get("id")
    }


def _overview_catalog_label(entry: dict[str, object]) -> str:
    label = entry.get("label")
    return label.strip() if isinstance(label, str) else ""


def _overview_catalog_path(
    entry: dict[str, object], entries: dict[str, dict[str, object]]
) -> str:
    label = _overview_catalog_label(entry)
    parent = entries.get(str(entry.get("parent_id")))
    parent_label = _overview_catalog_label(parent) if parent else ""
    return f"{parent_label} → {label}" if parent_label else label


def _overview_catalog_labels(data: dict[str, object], kind: str) -> dict[str, str]:
    """Return stable catalog IDs and their display paths for an overview."""

    entries = _overview_catalog_entries(data, kind)
    return {
        identifier: _overview_catalog_path(entry, entries)
        for identifier, entry in entries.items()
        if _overview_catalog_label(entry)
    }


def _overview_catalog_names(data: dict[str, object], kind: str) -> dict[str, str]:
    """Return stable catalog IDs and their unqualified labels."""

    return {
        identifier: _overview_catalog_label(entry)
        for identifier, entry in _overview_catalog_entries(data, kind).items()
        if _overview_catalog_label(entry)
    }


def _overview_dimension_label(
    value: object,
    identifier: object,
    labels: dict[str, str],
) -> str:
    """Resolve a current catalog label while keeping legacy name snapshots."""

    if identifier not in (None, "") and str(identifier) in labels:
        return labels[str(identifier)]
    if isinstance(value, str) and value.strip():
        return value.strip()
    return "Nicht zugeordnet"


def _overview_booking_date(booking: dict[str, object]) -> date | None:
    value = booking.get("booking_date")
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _overview_booking_amount(booking: dict[str, object]) -> Decimal:
    try:
        return _money(booking.get("amount", 0))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0.00")


class _OverviewComparisonGroup(TypedDict):
    name: str
    plan: Decimal
    scheduled: Decimal
    actual: Decimal


def _overview_comparison_dimension(
    values: dict[str, object],
    kind: str,
    labels: dict[str, str],
    names: dict[str, str] | None = None,
    *,
    category_grouping: str = "structure",
) -> tuple[str, str]:
    """Return the stable comparison key and display label for one dimension."""

    field = CATALOG_VALUE_FIELDS[kind]
    identifier = values.get(f"{field}_id")
    if identifier in (None, ""):
        return "__unassigned__", "Nicht zugeordnet"
    key = str(identifier)
    display_name = _overview_dimension_label(values.get(field), identifier, labels)
    if kind == "categories" and category_grouping == "name":
        name = _overview_dimension_label(
            values.get(field), identifier, names or labels
        )
        return f"category-name:{name.casefold()}", name
    return key, display_name


def _overview_comparison_values(
    groups: dict[str, _OverviewComparisonGroup],
    key: str,
    name: str,
) -> _OverviewComparisonGroup:
    """Return a comparison group, creating it with its stable display name."""

    return groups.setdefault(
        key,
        {
            "name": name,
            "plan": Decimal("0.00"),
            "scheduled": Decimal("0.00"),
            "actual": Decimal("0.00"),
        },
    )


def _overview_comparison_entries(
    groups: dict[str, _OverviewComparisonGroup],
) -> list[dict[str, object]]:
    """Serialize the twelve most material comparison groups."""

    entries: list[dict[str, object]] = []
    for key, values in groups.items():
        plan = _money(values["plan"])
        actual = _money(values["actual"])
        forecast = _money(actual + values["scheduled"])
        if plan == 0 and actual == 0 and forecast == 0:
            continue
        variance = _money(actual - plan)
        forecast_variance = _money(forecast - plan)
        variance_percent = (
            None
            if plan == 0
            else float(
                (variance / abs(plan) * Decimal("100")).quantize(
                    MONEY_QUANT, rounding=ROUND_HALF_UP
                )
            )
        )
        name = values["name"]
        entries.append(
            {
                "key": key,
                "name": name,
                "plan": float(plan),
                "forecast": float(forecast),
                "actual": float(actual),
                "variance": float(variance),
                "forecast_variance": float(forecast_variance),
                "variance_percent": variance_percent,
            }
        )
    entries.sort(
        key=lambda entry: (
            -max(abs(entry["plan"]), abs(entry["forecast"]), abs(entry["actual"])),
            entry["name"].casefold(),
            entry["key"],
        )
    )
    return entries[:12]


def overview_comparison(
    data: dict[str, object],
    month: str,
    *,
    today: date | None = None,
    category_grouping: str = "structure",
) -> dict[str, list[dict[str, object]]]:
    """Project monthly plan, forecast and actual values by catalog dimension."""

    if category_grouping not in {"structure", "name"}:
        raise ValueError("Die Kategoriegruppierung ist ungültig.")
    labels = {kind: _overview_catalog_labels(data, kind) for kind in CATALOG_KINDS}
    names = {kind: _overview_catalog_names(data, kind) for kind in CATALOG_KINDS}
    groups: dict[str, dict[str, _OverviewComparisonGroup]] = {
        kind: {} for kind in CATALOG_KINDS
    }

    plan_items = monthly_items(data, month)
    if isinstance(plan_items, list):
        for item in plan_items:
            if not isinstance(item, dict) or not item.get("active", True):
                continue
            plan, scheduled = plan_item_month_values(item, month)
            for kind in CATALOG_KINDS:
                key, name = _overview_comparison_dimension(
                    item,
                    kind,
                    labels[kind],
                    names[kind],
                    category_grouping=category_grouping if kind == "categories" else "structure",
                )
                values = _overview_comparison_values(groups[kind], key, name)
                values["name"] = name
                values["plan"] += _money(plan)
                values["scheduled"] += _money(scheduled)

    month_start, month_end = _month_window(month)
    bookings = data.get("bookings", [])
    if isinstance(bookings, list):
        for booking in bookings:
            if not isinstance(booking, dict) or not is_actual(booking):
                continue
            booking_date = _overview_booking_date(booking)
            if booking_date is None or not month_start <= booking_date <= month_end:
                continue
            amount = _overview_booking_amount(booking)
            allocated = Decimal("0.00")
            allocations = booking.get("allocations")
            if isinstance(allocations, list):
                for allocation in allocations:
                    if not isinstance(allocation, dict):
                        continue
                    try:
                        share = abs(_money(allocation.get("amount", 0)))
                    except (InvalidOperation, ValueError, TypeError):
                        continue
                    if share == 0:
                        continue
                    allocated += share
                    signed_share = share if amount >= 0 else -share
                    for kind in CATALOG_KINDS:
                        key, name = _overview_comparison_dimension(
                            allocation,
                            kind,
                            labels[kind],
                            names[kind],
                            category_grouping=category_grouping if kind == "categories" else "structure",
                        )
                        values = _overview_comparison_values(groups[kind], key, name)
                        values["name"] = name
                        values["actual"] += signed_share
            remainder = max(Decimal("0.00"), abs(amount) - allocated)
            if remainder:
                signed_remainder = remainder if amount >= 0 else -remainder
                for kind in CATALOG_KINDS:
                    values = _overview_comparison_values(
                        groups[kind], "__unassigned__", "Nicht zugeordnet"
                    )
                    values["name"] = "Nicht zugeordnet"
                    values["actual"] += signed_remainder

    feed_profiles = data.get("feed_profiles", [])
    if isinstance(feed_profiles, list):
        for profile in feed_profiles:
            if not isinstance(profile, dict):
                continue
            _, scheduled = feed_profile_month_values(profile, month, today=today)
            if not scheduled:
                continue
            for kind in CATALOG_KINDS:
                values = _overview_comparison_values(
                    groups[kind], "__unassigned__", "Nicht zugeordnet"
                )
                values["name"] = "Nicht zugeordnet"
                values["scheduled"] += _money(scheduled)

    return {kind: _overview_comparison_entries(groups[kind]) for kind in CATALOG_KINDS}


def _overview_breakdown_dimension(dimension: str) -> str:
    """Normalize one supported overview comparison dimension."""

    normalized = dimension.strip() if isinstance(dimension, str) else ""
    if normalized not in CATALOG_KINDS:
        raise ValueError("Die Dimension muss Bereiche, Kategorien oder Projekte sein.")
    return normalized


def overview_breakdown(
    data: dict[str, object],
    month: str,
    dimension: str,
    key: str,
    *,
    category_grouping: str = "structure",
) -> dict[str, object]:
    """Return the records contributing to one monthly comparison entry."""

    kind = _overview_breakdown_dimension(dimension)
    normalized_key = key.strip() if isinstance(key, str) else ""
    if not normalized_key:
        raise ValueError("Bitte einen Vergleichsschlüssel angeben.")

    comparison = overview_comparison(
        data,
        month,
        category_grouping=category_grouping,
    )
    entry = next(
        (
            value
            for value in comparison[kind]
            if value.get("key") == normalized_key
        ),
        None,
    )
    if entry is None:
        raise ValueError("Der Vergleichseintrag ist nicht verfügbar.")

    labels = _overview_catalog_labels(data, kind)
    names = _overview_catalog_names(data, kind)
    active_grouping = category_grouping if kind == "categories" else "structure"
    plan_items: list[dict[str, object]] = []
    source_categories: dict[str, str] = {}
    stored_plan_items = monthly_items(data, month)
    if isinstance(stored_plan_items, list):
        for item in stored_plan_items:
            if not isinstance(item, dict) or not item.get("active", True):
                continue
            item_key, item_name = _overview_comparison_dimension(
                item,
                kind,
                labels,
                names,
                category_grouping=active_grouping,
            )
            plan, scheduled = plan_item_month_values(item, month)
            if item_key == normalized_key and (plan or scheduled):
                public_item = {k: v for k, v in item.items() if not k.startswith("_")}
                due = _overview_plan_payment_date(item, *_month_window(month))
                public_item.update(amount=plan_amount_at(item, due), remaining_amount=abs(scheduled))
                plan_items.append(public_item)
                if active_grouping == "name" and kind == "categories":
                    identifier = item.get("category_id")
                    if identifier not in (None, ""):
                        source_categories[str(identifier)] = labels.get(
                            str(identifier), item_name
                        )

    month_start, month_end = _month_window(month)
    bookings: list[dict[str, object]] = []
    stored_bookings = data.get("bookings", [])
    if isinstance(stored_bookings, list):
        for booking in stored_bookings:
            if not isinstance(booking, dict) or not is_actual(booking):
                continue
            booking_date = _overview_booking_date(booking)
            if booking_date is None or not month_start <= booking_date <= month_end:
                continue

            amount = _overview_booking_amount(booking)
            allocated = Decimal("0.00")
            matched = Decimal("0.00")
            allocations = booking.get("allocations")
            if isinstance(allocations, list):
                for allocation in allocations:
                    if not isinstance(allocation, dict):
                        continue
                    try:
                        share = abs(_money(allocation.get("amount", 0)))
                    except (InvalidOperation, ValueError, TypeError):
                        continue
                    if share == 0:
                        continue
                    allocated += share
                    allocation_key, allocation_name = _overview_comparison_dimension(
                        allocation,
                        kind,
                        labels,
                        names,
                        category_grouping=active_grouping,
                    )
                    if allocation_key == normalized_key:
                        matched += share if amount >= 0 else -share
                        if active_grouping == "name" and kind == "categories":
                            identifier = allocation.get("category_id")
                            if identifier not in (None, ""):
                                source_categories[str(identifier)] = labels.get(
                                    str(identifier), allocation_name
                                )

            if normalized_key == "__unassigned__":
                remainder = max(Decimal("0.00"), abs(amount) - allocated)
                matched += remainder if amount >= 0 else -remainder
            if matched:
                bookings.append({**dict(booking), "matched_amount": float(_money(matched))})

    result = {
        "month": month,
        "dimension": kind,
        "key": normalized_key,
        "name": entry["name"],
        "plan_items": plan_items,
        "bookings": bookings,
    }
    if active_grouping == "name" and kind == "categories":
        result["source_categories"] = [
            {"key": key_value, "name": name}
            for key_value, name in sorted(
                source_categories.items(), key=lambda item: (item[1].casefold(), item[0])
            )
        ]
    return result


def _overview_breakdown(
    groups: dict[str, dict[str, Decimal]],
    *,
    limit: int,
) -> list[dict[str, object]]:
    """Serialize the largest Plan/Ist groups for the overview cards."""

    entries = []
    for name, values in groups.items():
        plan = float(_money(values["plan"]))
        actual = float(_money(values["actual"]))
        if plan == 0 and actual == 0:
            continue
        entries.append(
            {
                "name": name,
                "value": actual,
                "plan": plan,
                "actual": actual,
                "variance": float(_money(actual - plan)),
            }
        )
    entries.sort(key=lambda entry: (-max(abs(entry["actual"]), abs(entry["plan"])), entry["name"].casefold()))
    return entries[:limit]


def _overview_plan_payment_date(
    item: dict[str, object],
    month_start: date,
    month_end: date,
) -> date:
    """Choose a deterministic day for a concrete plan event in a month."""

    due_date = _stored_plan_date(item.get("due_date"))
    if due_date and month_start <= due_date <= month_end:
        return due_date
    start_date = _stored_plan_date(item.get("start_date"))
    due_day = item.get("due_day")
    if not isinstance(due_day, int) or isinstance(due_day, bool) or due_day < 1:
        if not due_date and not start_date:
            # Without a due day the last rate introduced this month applies.
            for rate in reversed(item.get("amounts", [])):
                effective = _stored_plan_date(rate.get("valid_from"))
                if effective and month_start <= effective <= month_end:
                    return effective
        due_day = (due_date or start_date or month_start).day
    return month_start.replace(day=min(due_day, month_end.day))


def _overview_breakdown_groups(
    data: dict[str, object],
    month: str,
) -> tuple[
    dict[str, dict[str, Decimal]],
    dict[str, dict[str, Decimal]],
    dict[str, Decimal],
    dict[str, Decimal],
]:
    """Aggregate plan items and bookings by area/category and household type."""

    area_labels = _overview_catalog_labels(data, "areas")
    category_labels = _overview_catalog_labels(data, "categories")
    area_groups: dict[str, dict[str, Decimal]] = {}
    category_groups: dict[str, dict[str, Decimal]] = {}
    planned_by_direction = {
        "income": Decimal("0.00"),
        "expense": Decimal("0.00"),
        "saving": Decimal("0.00"),
    }
    actual_by_direction = {
        "income": Decimal("0.00"),
        "expense": Decimal("0.00"),
        "saving": Decimal("0.00"),
    }

    plan_items = monthly_items(data, month)
    if isinstance(plan_items, list):
        for item in plan_items:
            if not isinstance(item, dict) or not item.get("active", True):
                continue
            monthly, _ = plan_item_month_values(item, month)
            amount = _money(monthly)
            direction = item.get("direction")
            if direction in planned_by_direction:
                planned_by_direction[direction] += abs(amount)
            if amount == 0:
                continue
            area = _overview_dimension_label(item.get("area"), item.get("area_id"), area_labels)
            category = _overview_dimension_label(
                item.get("category"), item.get("category_id"), category_labels
            )
            area_groups.setdefault(area, {"plan": Decimal("0.00"), "actual": Decimal("0.00")})["plan"] += amount
            category_groups.setdefault(category, {"plan": Decimal("0.00"), "actual": Decimal("0.00")})["plan"] += amount

    month_start, month_end = _month_window(month)
    bookings = data.get("bookings", [])
    if isinstance(bookings, list):
        for booking in bookings:
            if not isinstance(booking, dict) or not is_actual(booking):
                continue
            booking_date = _overview_booking_date(booking)
            if booking_date is None or not month_start <= booking_date <= month_end:
                continue
            amount = _overview_booking_amount(booking)
            if booking.get("direction") == "saving" or booking.get("saving_payment"):
                actual_by_direction["saving"] += amount
            elif amount > 0:
                actual_by_direction["income"] += amount
            elif amount < 0:
                actual_by_direction["expense"] += amount

            allocations = booking.get("allocations")
            clean_allocations = [
                allocation for allocation in allocations
                if isinstance(allocation, dict)
            ] if isinstance(allocations, list) else []
            allocated = Decimal("0.00")
            for allocation in clean_allocations:
                try:
                    share = abs(_money(allocation.get("amount", 0)))
                except (InvalidOperation, ValueError, TypeError):
                    continue
                if share == 0:
                    continue
                allocated += share
                signed_share = share if amount >= 0 else -share
                area = _overview_dimension_label(
                    allocation.get("area"), allocation.get("area_id"), area_labels
                )
                category = _overview_dimension_label(
                    allocation.get("category"),
                    allocation.get("category_id"),
                    category_labels,
                )
                area_groups.setdefault(area, {"plan": Decimal("0.00"), "actual": Decimal("0.00")})["actual"] += signed_share
                category_groups.setdefault(category, {"plan": Decimal("0.00"), "actual": Decimal("0.00")})["actual"] += signed_share

            remainder = abs(amount) - allocated
            if not clean_allocations or remainder > 0:
                remainder = max(Decimal("0.00"), remainder)
                signed_remainder = remainder if amount >= 0 else -remainder
                area_groups.setdefault("Nicht zugeordnet", {"plan": Decimal("0.00"), "actual": Decimal("0.00")})["actual"] += signed_remainder
                category_groups.setdefault("Nicht zugeordnet", {"plan": Decimal("0.00"), "actual": Decimal("0.00")})["actual"] += signed_remainder

    return area_groups, category_groups, planned_by_direction, actual_by_direction


def overview_details(
    data: dict[str, object],
    month: str,
    *,
    today: date | None = None,
    category_grouping: str = "structure",
) -> dict[str, object]:
    """Calculate the detailed live dashboard contract for one month."""

    month_start, month_end = _month_window(month)
    area_groups, category_groups, planned, actual = _overview_breakdown_groups(data, month)
    plan_total = sum(
        (value for values in area_groups.values() for value in [values["plan"]]),
        Decimal("0.00"),
    )
    actual_total = sum(
        (value for values in area_groups.values() for value in [values["actual"]]),
        Decimal("0.00"),
    )

    day_count = (month_end - month_start).days + 1
    days = [month_start + timedelta(days=index) for index in range(day_count)]
    actual_by_day = {current: Decimal("0.00") for current in days}
    scheduled_by_day = {current: Decimal("0.00") for current in days}
    plan_items = monthly_items(data, month)
    if isinstance(plan_items, list):
        for item in plan_items:
            if not isinstance(item, dict) or not item.get("active", True):
                continue
            _, scheduled = plan_item_month_values(item, month)
            if scheduled:
                event_date = _overview_plan_payment_date(item, month_start, month_end)
                scheduled_by_day[event_date] += _money(scheduled)

    feed_profiles = data.get("feed_profiles", [])
    if isinstance(feed_profiles, list):
        for profile in feed_profiles:
            if not isinstance(profile, dict):
                continue
            forecast = feed_profile_forecast(profile, today=today)
            purchase_date = _stored_plan_date(forecast.get("next_purchase_date"))
            if purchase_date and month_start <= purchase_date <= month_end:
                scheduled_by_day[purchase_date] += -_money(profile.get("expected_cost", 0))

    bookings = data.get("bookings", [])
    if isinstance(bookings, list):
        for booking in bookings:
            if not isinstance(booking, dict) or not is_actual(booking):
                continue
            booking_date = _overview_booking_date(booking)
            if booking_date in actual_by_day:
                actual_by_day[booking_date] += _overview_booking_amount(booking)

    planned_running = Decimal("0.00")
    forecast_running = Decimal("0.00")
    actual_running = Decimal("0.00")
    planned_values: list[float] = []
    forecast_values: list[float] = []
    actual_values: list[float] = []
    for current in days:
        planned_running += plan_total / Decimal(day_count)
        actual_running += actual_by_day[current]
        forecast_running += actual_by_day[current] + scheduled_by_day[current]
        planned_values.append(float(_money(planned_running)))
        forecast_values.append(float(_money(forecast_running)))
        actual_values.append(float(_money(actual_running)))

    reference_date = today or date.today()
    today_index = 0 if reference_date < month_start else day_count - 1
    if month_start <= reference_date <= month_end:
        today_index = reference_date.day - 1
    all_values = planned_values + forecast_values + actual_values + [0.0]
    return {
        "household": {
            "income": float(_money(actual["income"])),
            "expenses": float(_money(actual["expense"])),
            "savings": float(_money(actual["saving"])),
            "available": float(_money(actual_total)),
            "income_plan": float(_money(planned["income"])),
            "expenses_plan": float(_money(-planned["expense"])),
            "savings_plan": float(_money(-planned["saving"])),
            "available_plan": float(_money(plan_total)),
        },
        "areas": _overview_breakdown(area_groups, limit=6),
        "categories": _overview_breakdown(category_groups, limit=6),
        "comparison": overview_comparison(
            data,
            month,
            today=today,
            category_grouping=category_grouping,
        ),
        "trend": {
            "planned": planned_values,
            "forecast": forecast_values,
            "actual": actual_values,
            "min_value": min(all_values),
            "max_value": max(all_values),
            "today_index": today_index,
            "today_label": reference_date.strftime("%d. %b.") if month_start <= reference_date <= month_end else None,
        },
    }


def _parse_amount(value: str) -> float:
    normalized = value.strip().replace(" ", "")
    if "," in normalized:
        normalized = normalized.replace(".", "").replace(",", ".")
    try:
        return float(Decimal(normalized).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid amount: {value!r}") from exc


def _parse_date(value: str) -> date:
    return date(2000 + int(value[0:2]), int(value[2:4]), int(value[4:6]))


def parse_mt940_records(raw: str) -> list[ParsedBooking]:
    """Parse the common MT940 transaction subset into normalized bookings."""

    account = ""
    bookings: list[ParsedBooking] = []
    current: dict[str, object] | None = None
    current_lines: list[str] = []
    context_lines: list[str] = []

    def finish() -> None:
        nonlocal current, current_lines
        if current is not None:
            bookings.append(
                ParsedBooking(
                    booking=Booking(account=account, **current),
                    source_data={
                        "record": {"kind": "mt940_transaction", "lines": current_lines},
                        "context": {"lines": context_lines.copy()},
                    },
                )
            )
            current = None
            current_lines = []

    for raw_line in raw.splitlines():
        line = raw_line.strip()
        if line.startswith(":20:"):
            finish()
            account = ""
            context_lines = [raw_line]
        elif line.startswith(":25:"):
            finish()
            account = line[4:].strip()
            context_lines.append(raw_line)
        elif line.startswith(":61:"):
            finish()
            match = re.match(
                r":61:(?P<date>\d{6})(?:\d{4})?(?P<direction>[CD])(?P<amount>[\d.,]+)"
                r"(?:N[A-Z0-9]{3})?(?P<reference>[^/]*)",
                line,
            )
            if not match:
                raise ValueError(f"Unsupported MT940 :61: line: {line}")
            current = {
                "booking_date": _parse_date(match.group("date")),
                "amount": _parse_amount(match.group("amount"))
                * (1 if match.group("direction") == "C" else -1),
                "reference": match.group("reference").strip(),
                "purpose": "",
            }
            current_lines = [raw_line]
        elif current is not None:
            current_lines.append(raw_line)
            if line.startswith(":86:"):
                current["purpose"] = line[4:].strip()
        else:
            context_lines.append(raw_line)
    finish()
    return bookings


def parse_mt940(raw: str) -> list[Booking]:
    return [record.booking for record in parse_mt940_records(raw)]


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _descendant_text(element: ET.Element, name: str) -> str:
    for child in element.iter():
        if _local_name(child.tag) == name and child.text:
            return child.text.strip()
    return ""


def _camt_related_party_name(entry: ET.Element, party_name: str) -> str:
    for related_parties in entry.iter():
        if _local_name(related_parties.tag) != "RltdPties":
            continue
        for party in related_parties:
            if _local_name(party.tag) == party_name:
                name = _descendant_text(party, "Nm")
                if name:
                    return name
    return ""


def _camt_counterparty(entry: ET.Element, direction: str) -> str:
    party_name = {"DBIT": "Cdtr", "CRDT": "Dbtr"}.get(direction.upper())
    if party_name:
        name = _camt_related_party_name(entry, party_name)
        if name:
            return name
    return _descendant_text(entry, "Nm")


def parse_camt053_records(raw: str) -> list[ParsedBooking]:
    """Parse CAMT.053 entries without binding the UI to a bank-specific namespace."""

    root = ET.fromstring(raw)
    bookings: list[ParsedBooking] = []
    for statement in root.iter():
        if _local_name(statement.tag) != "Stmt":
            continue
        account = ""
        account_node = next(
            (child for child in statement if _local_name(child.tag) == "Acct"),
            None,
        )
        if account_node is not None:
            account = _descendant_text(account_node, "IBAN")
        for entry in statement.iter():
            if _local_name(entry.tag) != "Ntry":
                continue
            amount_node = next(
                (node for node in entry if _local_name(node.tag) == "Amt"), None
            )
            direction = _descendant_text(entry, "CdtDbtInd")
            date_text = _descendant_text(entry, "Dt")
            if amount_node is None or not amount_node.text or not date_text:
                continue
            try:
                booking_date = date.fromisoformat(date_text[:10])
            except ValueError as exc:
                raise ValueError(f"Unsupported CAMT.053 booking date: {date_text!r}") from exc
            amount = _parse_amount(amount_node.text)
            if direction.upper() != "CRDT":
                amount = -amount
            bookings.append(
                ParsedBooking(
                    booking=Booking(
                        account=account,
                        booking_date=booking_date,
                        amount=amount,
                        purpose=_descendant_text(entry, "Ustrd"),
                        reference=_descendant_text(entry, "EndToEndId"),
                        counterparty=_camt_counterparty(entry, direction),
                        currency=amount_node.attrib.get("Ccy", "EUR"),
                        sender=_camt_related_party_name(entry, "Dbtr"),
                    ),
                    source_data={
                        "record": source_xml_node(entry),
                        "context": {
                            "statement": source_xml_node(
                                statement, exclude_names=frozenset({"Ntry"})
                            ),
                            "account": account,
                        },
                    },
                )
            )
    return bookings


def parse_camt053(raw: str) -> list[Booking]:
    return [record.booking for record in parse_camt053_records(raw)]


def _source_node_text(node: object, name: str) -> str:
    if not isinstance(node, dict):
        return ""
    if node.get("name") == name:
        text = node.get("text")
        if isinstance(text, str) and text.strip():
            return text.strip()
        if name in {"Dbtr", "Cdtr"}:
            children = node.get("children")
            if isinstance(children, list):
                return _source_node_text_from_children(children, "Nm")
    children = node.get("children")
    if isinstance(children, list):
        for child in children:
            text = _source_node_text(child, name)
            if text:
                return text
    return ""


def _source_node_text_from_children(children: list[object], name: str) -> str:
    for child in children:
        text = _source_node_text(child, name)
        if text:
            return text
    return ""


def _party_from_camt_source(source_data: object, party: str) -> str | None:
    """Read the named party from the stored transaction, never from an agent."""

    if not isinstance(source_data, dict) or source_data.get("format") != "CAMT.053":
        return None
    record = source_data.get("record")
    if not isinstance(record, dict):
        return None
    children = record.get("children")
    if not isinstance(children, list):
        return None
    for child in children:
        if not isinstance(child, dict) or child.get("name") != "NtryDtls":
            continue
        name = _source_node_text(child, party)
        if name:
            return name
    return None


def sender_from_camt_source(source_data: object) -> str | None:
    """Extract a stored CAMT debtor name for non-destructive backfills."""
    return _party_from_camt_source(source_data, "Dbtr")


def booking_recipient(booking: dict[str, Any]) -> str | None:
    """Keep the displayed creditor separate from the direction-dependent counterparty."""
    source = booking.get("source_data")
    if isinstance(source, dict) and source.get("format") == "CAMT.053":
        return _party_from_camt_source(source, "Cdtr")
    # Local rule-analysis snapshots carry the extracted name without the source record.
    if "recipient" in booking:
        return str(booking.get("recipient") or "").strip() or None
    # Older records may only have a counterparty. On a credit this is the sender.
    if _overview_booking_amount(booking) < 0:
        return str(booking.get("counterparty") or "").strip() or None
    return None


def camt_account_references_from_source(source_data: object) -> dict[str, str]:
    """Extract related debtor and creditor account references from CAMT data."""

    if not isinstance(source_data, dict) or source_data.get("format") != "CAMT.053":
        return {}
    record = source_data.get("record")
    if not isinstance(record, dict):
        return {}

    references: dict[str, str] = {}

    def visit(node: object, account_names: dict[str, str]) -> None:
        if not isinstance(node, dict):
            return
        name = node.get("name")
        if name in account_names:
            reference = _source_node_text(node, "IBAN") or _source_node_text(node, "Id")
            key = account_names[name]
            if reference and key not in references:
                references[key] = reference
        children = node.get("children")
        if isinstance(children, list):
            for child in children:
                visit(child, account_names)

    visit(record, {"DbtrAcct": "Dbtr", "CdtrAcct": "Cdtr"})
    # Some bank exports put the related account reference in an agent node
    # instead of providing the standard DbtrAcct/CdtrAcct nodes.
    visit(record, {"DbtrAgt": "Dbtr", "CdtrAgt": "Cdtr"})
    return references


def booking_fingerprint(booking: Booking) -> str:
    """Generate a stable deduplication key from normalized booking fields."""

    material = "|".join(
        (
            normalize_account_reference(booking.account),
            booking.booking_date.isoformat(),
            f"{_money(booking.amount):.2f}",
            booking.reference.strip().upper(),
            booking.counterparty.strip().casefold(),
            booking.purpose.strip().casefold(),
        )
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
