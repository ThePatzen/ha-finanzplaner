"""Authenticated local HTTP views for the native Finanzplaner panel."""

from __future__ import annotations

from datetime import date, datetime, timezone
import asyncio
import base64
from copy import deepcopy
from functools import wraps
import hashlib
import json
import io
import logging
import re
from typing import Any
from uuid import uuid4
import zipfile

from aiohttp import web
from homeassistant.components.http import HomeAssistantView

from . import planning, predictions, smart_rules
from .access import can_access
from .booking_assist import TOPICS
from .const import CONF_ASSIST_WEB, CONF_BOOKING_ASSIST, CONF_RULE_AGENT, DOMAIN
from .core import (
    Booking,
    CATALOG_KINDS,
    CATALOG_VALUE_FIELDS,
    ParsedBooking,
    MAX_CONDITION_DEPTH,
    RULE_CONDITION_FIELDS,
    RULE_FIELDS,
    flat_rule_conditions,
    rule_conditions,
    booking_fingerprint,
    booking_recipient,
    camt_account_references_from_source,
    catalog_id_for_label,
    ensure_account,
    feed_profile_forecast,
    matches_booking_history,
    normalize_account_reference,
    open_bookings,
    overview_breakdown,
    overview_details,
    overview_report,
    overview_values,
    parse_allocation_payload,
    parse_camt053,
    parse_camt053_records,
    parse_mt940,
    parse_mt940_records,
    plan_item_totals,
    record_feed_profile_purchase,
    rule_conflict_index,
    rule_definition_key,
    rule_payload_from_booking,
    rule_suggestion,
    validate_pet_payload,
    validate_category_parent_id,
    validate_catalog_payload,
    validate_feed_profile_payload,
    validate_plan_item_payload,
    validate_rule_payload,
    split_amount,
)
from .coordinator import FinanzplanerCoordinator
from .storage import ensure_catalog_entries, rename_catalog_references
from .importers.excel_template import (
    XlsxImportError,
    confirm_suggestions,
    preview_payload,
    preview_template,
)


_LOGGER = logging.getLogger(__name__)

EXCEL_MAX_BYTES = 10 * 1024 * 1024
BANK_MAX_BYTES = 10 * 1024 * 1024
BANK_MAX_FILES = 500
_IBAN_PATTERN = re.compile(
    r"(?<![A-Z0-9])([A-Z]{2}\s*\d{2}(?:\s*[A-Z0-9]){11,30})(?![A-Z0-9])",
    re.IGNORECASE,
)

# Only generated opaque ID formats may bypass free-text IBAN detection, and
# only in identifier fields. Account values and arbitrary text remain redacted.
_OPAQUE_ID_PATTERN = re.compile(
    r"(?:[0-9a-f]{32}|[0-9a-f]{64}|account-[0-9a-f]{16}|"
    r"catalog-(?:category|area|project)-[0-9a-f]{16})"
)
_OPAQUE_ID_FIELDS = frozenset({
    "plan_item_id", "transfer_id", "suggestion", "revision",
    "id", "rule_id", "account_id", "booking_id", "category_id", "area_id",
    "project_id", "parent_id", "pet_id", "feed_profile_id", "conflicts", "conflict_rule_ids", "duplicate_of",
})
_ACCOUNT_FIELD_NAMES = frozenset({
    "account",
    "account_reference",
    "counterparty_account",
    "account_number",
    "account_no",
    "accountnumber",
    "bank_account",
    "iban",
})
_ACCOUNT_XML_NODE_NAMES = frozenset({
    "acct",
    "account",
    "accountid",
    "cdtracct",
    "dbtracct",
    "iban",
    "othr",
})

# ISO 13616 country lengths. Keeping this local avoids accepting a syntactically
# valid checksum for an unknown country or for a country with the wrong BBAN size.
_IBAN_LENGTHS = {
    "AD": 24,
    "AE": 23,
    "AL": 28,
    "AO": 25,
    "AT": 20,
    "AZ": 28,
    "BA": 20,
    "BE": 16,
    "BG": 22,
    "BH": 22,
    "BI": 16,
    "BR": 29,
    "BF": 27,
    "BY": 28,
    "BJ": 28,
    "BT": 24,
    "CD": 27,
    "CF": 27,
    "CG": 27,
    "CH": 21,
    "CR": 22,
    "CI": 28,
    "CM": 27,
    "CV": 25,
    "CY": 28,
    "CZ": 24,
    "DE": 22,
    "DJ": 27,
    "DK": 18,
    "DO": 28,
    "DZ": 24,
    "EE": 20,
    "EG": 29,
    "ES": 24,
    "FI": 18,
    "FO": 18,
    "FR": 27,
    "GA": 27,
    "GB": 22,
    "GE": 22,
    "GI": 23,
    "GL": 18,
    "GQ": 27,
    "GR": 27,
    "GT": 28,
    "GW": 25,
    "HN": 28,
    "HR": 21,
    "HU": 28,
    "IE": 22,
    "IL": 23,
    "IQ": 23,
    "IS": 26,
    "IT": 27,
    "IR": 26,
    "JO": 30,
    "KW": 30,
    "KZ": 20,
    "KM": 27,
    "LB": 28,
    "LC": 32,
    "LI": 21,
    "LT": 20,
    "LU": 20,
    "LV": 21,
    "LY": 25,
    "MA": 28,
    "MC": 27,
    "MD": 24,
    "ME": 22,
    "MG": 27,
    "MK": 19,
    "ML": 28,
    "MN": 20,
    "MR": 27,
    "MT": 31,
    "MU": 30,
    "MZ": 25,
    "NE": 28,
    "NI": 32,
    "NL": 18,
    "NO": 15,
    "OM": 23,
    "PK": 24,
    "PL": 28,
    "PS": 29,
    "PT": 25,
    "QA": 29,
    "RO": 24,
    "RS": 22,
    "RU": 33,
    "RW": 27,
    "SA": 24,
    "SC": 31,
    "SD": 18,
    "SE": 24,
    "SI": 19,
    "SK": 24,
    "SM": 27,
    "SO": 23,
    "ST": 25,
    "SV": 28,
    "SN": 28,
    "TD": 27,
    "TL": 23,
    "TN": 24,
    "TR": 26,
    "TG": 28,
    "UA": 29,
    "VA": 22,
    "VG": 24,
    "XK": 20,
    "YE": 30,
}


def _coordinator(hass: Any) -> FinanzplanerCoordinator | None:
    entries = hass.data.get(DOMAIN, {})
    return next(
        (value for value in entries.values() if isinstance(value, FinanzplanerCoordinator)),
        None,
    )


def _booking_payload(
    booking: Booking,
    account_id: str | None = None,
) -> dict[str, Any]:
    return {
        "id": booking_fingerprint(booking),
        "account": booking.account,
        "account_id": account_id,
        "account_reference": normalize_account_reference(booking.account),
        "booking_date": booking.booking_date.isoformat(),
        "amount": booking.amount,
        "currency": booking.currency,
        "purpose": booking.purpose,
        "reference": booking.reference,
        "counterparty": booking.counterparty,
        "sender": booking.sender or None,
        "allocations": [],
        "status": "unresolved",
        "matched_rule": None,
    }


def _account_for_reference(
    accounts: dict[str, dict[str, object]],
    reference: object,
) -> dict[str, object] | None:
    normalized = normalize_account_reference(str(reference or ""))
    if not normalized:
        return None
    return next(
        (
            account
            for account in accounts.values()
            if normalize_account_reference(account.get("iban", "")) == normalized
            or normalize_account_reference(account.get("account_reference", ""))
            == normalized
        ),
        None,
    )


def _booking_accounts_payload(
    accounts: dict[str, dict[str, object]],
    booking: dict[str, Any],
) -> dict[str, dict[str, object] | None] | None:
    """Return configured booking-side accounts without inventing a counterparty."""

    account_id = booking.get("account_id")
    statement_account = accounts.get(account_id) if isinstance(account_id, str) else None
    if statement_account is None:
        statement_account = _account_for_reference(
            accounts,
            booking.get("account_reference", booking.get("account")),
        )
    if statement_account is None:
        return None

    references = camt_account_references_from_source(booking.get("source_data"))
    try:
        is_debit = float(booking.get("amount", 0)) < 0
    except (TypeError, ValueError):
        return None
    related_key = "Cdtr" if is_debit else "Dbtr"
    related_account = _account_for_reference(accounts, references.get(related_key))
    if related_account is not None and related_account.get("id") != statement_account.get("id"):
        sender_account, recipient_account = (
            (statement_account, related_account)
            if is_debit
            else (related_account, statement_account)
        )
    else:
        sender_account, recipient_account = (
            (statement_account, None)
            if is_debit
            else (None, statement_account)
        )
    return {
        "sender": account_payload(sender_account) if sender_account is not None else None,
        "recipient": account_payload(recipient_account) if recipient_account is not None else None,
    }


def _booking_response_projection(
    booking: dict[str, Any],
    accounts: dict[str, dict[str, object]] | None = None,
    hass: Any | None = None,
) -> dict[str, Any]:
    """Return booking data suitable for list and import-preview responses."""

    projected = {
        key: value
        for key, value in booking.items()
        if key != "source_data"
    }
    projected.setdefault("sender", None)
    projected["recipient"] = booking_recipient(booking)
    if accounts is not None:
        booking_accounts = _booking_accounts_payload(accounts, booking)
        if booking_accounts is not None:
            projected["booking_accounts"] = booking_accounts
    if hass is not None:
        live_people = {
            state.entity_id: str(
                getattr(state, "attributes", {}).get("friendly_name") or getattr(state, "name", None) or state.entity_id
            )
            for state in hass.states.async_all()
            if state.domain == "person"
        }
        allocations = projected.get("allocations")
        if isinstance(allocations, list):
            projected["allocations"] = [
                {
                    **allocation,
                    "target_status": (
                        "household" if allocation.get("target") == "household"
                        else "available" if allocation.get("target") in live_people
                        else "missing"
                    ),
                    **(
                        {"target_label": live_people[allocation["target"]]}
                        if allocation.get("target") in live_people
                        else {}
                    ),
                }
                if isinstance(allocation, dict) else allocation
                for allocation in allocations
            ]
    return projected


def _stored_booking_fingerprints(bookings: object) -> set[str]:
    """Return stored IDs plus canonical fingerprints for legacy records."""

    fingerprints: set[str] = set()
    if not isinstance(bookings, list):
        return fingerprints
    for item in bookings:
        if not isinstance(item, dict):
            continue
        stored_id = item.get("id")
        if isinstance(stored_id, str):
            fingerprints.add(stored_id)
        try:
            booking = Booking(
                account=str(item.get("account_reference", item.get("account", ""))),
                booking_date=date.fromisoformat(str(item["booking_date"])),
                amount=float(item["amount"]),
                purpose=str(item.get("purpose", "")),
                reference=str(item.get("reference", "")),
                counterparty=str(item.get("counterparty", "")),
                currency=str(item.get("currency", "EUR")),
            )
        except (KeyError, TypeError, ValueError):
            continue
        fingerprints.add(booking_fingerprint(booking))
    return fingerprints


def _stored_bookings_by_fingerprint(bookings: object) -> dict[str, dict[str, Any]]:
    """Liefere je Fingerabdruck den ersten Nicht-Duplikat-Datensatz."""

    indexed: dict[str, dict[str, Any]] = {}
    if not isinstance(bookings, list):
        return indexed
    for item in bookings:
        if not isinstance(item, dict):
            continue
        try:
            booking = Booking(
                account=str(item.get("account_reference", item.get("account", ""))),
                booking_date=date.fromisoformat(str(item["booking_date"])),
                amount=float(item["amount"]),
                purpose=str(item.get("purpose", "")),
                reference=str(item.get("reference", "")),
                counterparty=str(item.get("counterparty", "")),
                currency=str(item.get("currency", "EUR")),
            )
        except (KeyError, TypeError, ValueError):
            continue
        fingerprint = booking_fingerprint(booking)
        if fingerprint not in indexed or item.get("status") != "duplicate":
            indexed[fingerprint] = item
    return indexed


def _redact_account_value(value: object) -> object:
    """Keep account context without exposing a full account identifier."""

    if not isinstance(value, str):
        return value
    normalized = normalize_account_reference(value)
    if not normalized:
        return normalized
    visible_length = min(4, len(normalized) - 1)
    suffix = normalized[-visible_length:] if visible_length else ""
    return f"…{suffix}"


def _mask_iban_occurrences(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        normalized = normalize_account_reference(match.group(1))
        return f"…{normalized[-4:]}"

    return _IBAN_PATTERN.sub(replace, value)


def _is_account_field(field: object) -> bool:
    normalized = str(field).casefold()
    return normalized in _ACCOUNT_FIELD_NAMES or bool(
        re.fullmatch(r"\??31[a-z]?", normalized)
    )


def _xml_node_name(value: object) -> str | None:
    if not isinstance(value, dict):
        return None
    name = value.get("name")
    return name.casefold() if isinstance(name, str) else None


def _mask_mt940_account_line(value: str) -> str:
    match = re.match(r"^(\s*:25:)(.*)$", value, re.IGNORECASE)
    if not match:
        return value
    return f"{match.group(1)}{_redact_account_value(match.group(2).strip())}"


def _response_payload(
    value: object,
    *,
    field: str | None = None,
    account_context: bool = False,
) -> object:
    """Copy JSON data while redacting IBANs at every response boundary."""

    if isinstance(value, dict):
        node_name = _xml_node_name(value)
        xml_account_context = account_context or node_name in _ACCOUNT_XML_NODE_NAMES
        redacted: dict[object, object] = {}
        for key, item in value.items():
            if _is_account_field(key) and isinstance(item, str):
                redacted[key] = _redact_account_value(item)
            elif key == "text" and (
                node_name in {"iban", "othr"}
                or (account_context and node_name in {"id", "account", "accountid"})
            ) and isinstance(item, str):
                redacted[key] = _redact_account_value(item)
            else:
                redacted[key] = _response_payload(
                    item,
                    field=str(key),
                    account_context=xml_account_context,
                )
        return redacted
    if isinstance(value, list):
        return [
            _response_payload(item, field=field, account_context=account_context)
            for item in value
        ]
    if isinstance(value, str):
        if field in _OPAQUE_ID_FIELDS and _OPAQUE_ID_PATTERN.fullmatch(value):
            return value
        if field == "lines":
            return _mask_mt940_account_line(value)
        if account_context and _is_account_field(field):
            return _redact_account_value(value)
        return _mask_iban_occurrences(value)
    return value


def account_payload(account: dict[str, object]) -> dict[str, object]:
    """Return an account record without exposing its full IBAN."""

    payload = dict(account)
    iban = normalize_account_reference(payload.pop("iban", ""))
    payload.setdefault("bank", None)
    payload["iban_masked"] = f"•••• {iban[-4:]}" if iban else None
    # Use the same recursive boundary sanitizer as every other API response.
    # This also protects future nested account metadata without mutating the
    # locally stored account record.
    sanitized = _response_payload(payload)
    assert isinstance(sanitized, dict)
    return sanitized


def rule_payload(
    rule: dict[str, object],
    account: dict[str, object] | None = None,
    conflict_rule_ids: list[str] | None = None,
) -> dict[str, object]:
    """Return one rule with current, redacted account display data."""

    payload = {
        field: rule[field]
        for field in (
            "id",
            "label",
            "active",
            "priority",
            "allocations",
            "created_at",
            "updated_at",
        )
        if field in rule
    }
    payload["conditions"] = rule_conditions(rule)
    flat = flat_rule_conditions(rule)
    if flat is not None:
        payload.update({key: flat.get(key) for key in RULE_CONDITION_FIELDS})
    payload["account"] = account_payload(account) if account is not None else None
    payload["conflict_rule_ids"] = list(conflict_rule_ids or [])
    return _response_payload(payload)  # type: ignore[return-value]


def _normalize_iban(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Die IBAN muss als Text angegeben werden.")
    normalized = normalize_account_reference(value)
    if not re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]+", normalized):
        raise ValueError("Bitte eine gültige IBAN eingeben.")
    country = normalized[:2]
    expected_length = _IBAN_LENGTHS.get(country)
    if expected_length is None:
        raise ValueError("Bitte eine IBAN mit bekannter Länderkennung eingeben.")
    if len(normalized) != expected_length:
        raise ValueError(
            f"Bitte eine gültige {country}-IBAN mit {expected_length} Zeichen eingeben."
        )
    rearranged = normalized[4:] + normalized[:4]
    numeric = "".join(
        str(ord(character) - ord("A") + 10) if character.isalpha() else character
        for character in rearranged
    )
    if int(numeric) % 97 != 1:
        raise ValueError("Bitte eine gültige IBAN eingeben.")
    return normalized


def validate_account_update(
    payload: object, valid_targets: set[str]
) -> dict[str, object]:
    """Validate and normalize the editable fields of an account."""

    if not isinstance(payload, dict):
        raise ValueError("Die Kontodaten müssen ein Objekt sein.")

    label = payload.get("label")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("Bitte einen Kontonamen eingeben.")

    owner_targets = payload.get("owner_targets")
    if not isinstance(owner_targets, list) or not all(
        isinstance(target, str) for target in owner_targets
    ):
        raise ValueError("Die Kontoinhaber müssen eine Liste gültiger Ziele sein.")
    normalized_targets = [target.strip() for target in owner_targets]
    if (
        any(not target for target in normalized_targets)
        or len(set(normalized_targets)) != len(normalized_targets)
        or any(target not in valid_targets for target in normalized_targets)
    ):
        raise ValueError("Ein Kontoinhaber verweist nicht auf eine bekannte Person.")

    active = payload.get("active")
    if not isinstance(active, bool):
        raise ValueError("Der Aktivstatus muss ein boolescher Wert sein.")

    update: dict[str, object] = {
        "label": label.strip(),
        "owner_targets": normalized_targets,
        "active": active,
    }
    if "bank" in payload:
        bank = payload["bank"]
        if bank is not None and not isinstance(bank, str):
            raise ValueError("Der Bankname muss als Text angegeben werden.")
        update["bank"] = bank.strip() if isinstance(bank, str) and bank.strip() else None
    if "iban" in payload:
        iban = payload["iban"]
        if iban is not None and not isinstance(iban, str):
            raise ValueError("Die IBAN muss als Text angegeben werden.")
        if isinstance(iban, str) and iban.strip():
            update["iban"] = _normalize_iban(iban)
    return update


def plan_item_payload(item: dict[str, object]) -> dict[str, object]:
    """Return a copy of one plan item for the authenticated panel API."""

    return _response_payload(dict(item))  # type: ignore[return-value]


def pet_payload(pet: dict[str, object]) -> dict[str, object]:
    """Return one pet profile for the authenticated panel API."""

    return _response_payload(dict(pet))  # type: ignore[return-value]


def catalog_payload(entry: dict[str, object]) -> dict[str, object]:
    """Return one category, area or project entry for the panel API."""

    return _response_payload(dict(entry))  # type: ignore[return-value]


def feed_profile_payload(profile: dict[str, object]) -> dict[str, object]:
    """Return a profile together with its explainable forecast fields."""

    return _response_payload(
        {**dict(profile), **feed_profile_forecast(profile)}
    )  # type: ignore[return-value]


def _pet_records(
    coordinator: FinanzplanerCoordinator,
    *,
    active_only: bool = False,
) -> dict[str, dict[str, object]]:
    pets = coordinator.store.data.get("pets", [])
    if not isinstance(pets, list):
        return {}
    return {
        str(pet["id"]): pet
        for pet in pets
        if isinstance(pet, dict)
        and isinstance(pet.get("id"), str)
        and (not active_only or pet.get("active", True) is not False)
    }


def _allocation_pet_records(
    coordinator: FinanzplanerCoordinator,
    booking: dict[str, object],
) -> dict[str, dict[str, object]]:
    """Allow active pets plus snapshots already attached to this booking."""

    pets = _pet_records(coordinator, active_only=True)
    all_pets = _pet_records(coordinator)
    allocations = booking.get("allocations", [])
    if isinstance(allocations, list):
        for allocation in allocations:
            if not isinstance(allocation, dict):
                continue
            pet_id = allocation.get("pet_id")
            if isinstance(pet_id, str) and pet_id in all_pets:
                pets[pet_id] = all_pets[pet_id]
    return pets


def _feed_pet_records(
    coordinator: FinanzplanerCoordinator,
    pet_id: object = None,
) -> dict[str, dict[str, object]]:
    """Allow active pets plus the archived pet already used by a profile."""

    pets = _pet_records(coordinator, active_only=True)
    if isinstance(pet_id, str):
        archived = _pet_records(coordinator).get(pet_id)
        if archived is not None:
            pets[pet_id] = archived
    return pets


def _valid_plan_targets(hass: Any) -> set[str]:
    return {
        "household",
        *(
            state.entity_id
            for state in hass.states.async_all()
            if state.domain == "person"
        ),
    }


def _rule_accounts(
    coordinator: FinanzplanerCoordinator,
) -> dict[str, dict[str, object]]:
    accounts = coordinator.store.data.get("accounts", [])
    if not isinstance(accounts, list):
        return {}
    return {
        account["id"]: account
        for account in accounts
        if isinstance(account, dict) and isinstance(account.get("id"), str)
    }


def _rule_catalogs(
    coordinator: FinanzplanerCoordinator,
) -> dict[str, list[dict[str, object]]]:
    catalogs = coordinator.store.data.get("catalogs", {})
    if not isinstance(catalogs, dict):
        return {kind: [] for kind in CATALOG_KINDS}
    return {
        kind: [entry for entry in catalogs.get(kind, []) if isinstance(entry, dict)]
        if isinstance(catalogs.get(kind), list)
        else []
        for kind in CATALOG_KINDS
    }


def _validated_rule(
    payload: object,
    coordinator: FinanzplanerCoordinator,
    hass: Any,
    *,
    partial: bool = False,
) -> dict[str, object]:
    return validate_rule_payload(
        payload,
        valid_targets=_valid_plan_targets(hass),
        accounts=_rule_accounts(coordinator),
        catalogs=_rule_catalogs(coordinator),
        pets=_pet_records(coordinator),
        partial=partial,
    )


def _rule_export_payload(rule: dict[str, Any]) -> dict[str, Any]:
    """Portable definition without the rule ID or display fields."""
    return {
        "label": rule.get("label"),
        "active": rule.get("active"),
        "priority": rule.get("priority"),
        "conditions": rule_conditions(rule),
        "allocations": rule.get("allocations"),
    }


def _rule_account_id(rule: dict[str, Any]) -> str | None:
    group = rule_conditions(rule)
    if isinstance(group, dict) and group.get("operator") == "and":
        for item in group.get("items", []):
            if isinstance(item, dict) and isinstance(item.get("account_id"), str):
                return item["account_id"]
    return None


def _counterparty_filters(node: Any, depth: int = 0):
    if not isinstance(node, dict) or depth > MAX_CONDITION_DEPTH:
        return
    if isinstance(node.get("counterparty_account"), str):
        yield node
    if isinstance(node.get("items"), list):
        for child in node["items"]:
            yield from _counterparty_filters(child, depth + 1)


def _edited_rule(rule: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    """Merge a partial edit without treating masked references as new accounts."""
    draft = _rule_export_payload(rule)
    if "conditions" not in update and set(update).intersection(RULE_CONDITION_FIELDS):
        flat = flat_rule_conditions(rule)
        if flat is None:
            raise ValueError("Bitte die vollständige Bedingungsgruppe bearbeiten.")
        draft.pop("conditions")
        draft.update(flat)
    draft.update(update)
    if "conditions" not in update and "counterparty_account" not in update:
        return draft
    saved = {
        leaf["counterparty_account"] for leaf in _counterparty_filters(rule_conditions(rule))
    }
    for leaf in _counterparty_filters(draft.get("conditions", draft)):
        value = leaf["counterparty_account"].strip()
        if value.startswith("…"):
            matches = [ref for ref in saved if _redact_account_value(ref) == value]
            if len(matches) != 1:
                raise ValueError("Gegenkonto nicht eindeutig. Bitte erneut eingeben.")
            leaf["counterparty_account"] = matches[0]
    return draft


def _rule_list(coordinator: FinanzplanerCoordinator) -> list[dict[str, object]]:
    rules = coordinator.store.data.get("rules")
    return rules if isinstance(rules, list) else []


async def _open_booking_conflicts(
    coordinator: FinanzplanerCoordinator,
    hass: Any,
    bookings: list[dict[str, Any]],
) -> dict[str, list[str]]:
    """Evaluate the same winning rules as the importer, without saving allocations."""
    rules = list(_rule_list(coordinator))
    if len(rules) < 2:
        return {}
    pending = [
        dict(booking)
        for booking in bookings
        if isinstance(booking, dict)
        and booking.get("status") == "unresolved"
        and isinstance(booking.get("id"), str)
    ]
    if not pending:
        return {}
    accounts = _rule_accounts(coordinator)
    catalogs = _rule_catalogs(coordinator)
    pets = _pet_records(coordinator)
    targets = _valid_plan_targets(hass)

    def evaluate() -> dict[str, list[str]]:
        conflicts = {}
        for booking in pending:
            result = rule_suggestion(
                booking, rules, accounts=accounts, valid_targets=targets,
                catalogs=catalogs, pets=pets,
            )
            ids = result.get("conflicts")
            if result["status"] == "conflict" and isinstance(ids, list):
                conflicts[booking["id"]] = ids
        return conflicts

    # A full rule overview can compare thousands of bookings on one request.
    return await hass.async_add_executor_job(evaluate)


def _append_rule(
    coordinator: FinanzplanerCoordinator, rule: dict[str, object]
) -> None:
    rules = coordinator.store.data.get("rules")
    if not isinstance(rules, list):
        rules = []
        coordinator.store.data["rules"] = rules
    rules.append(rule)


def _allocation_records(allocations: object, hass: Any | None = None) -> list[dict[str, object]]:
    """Serialize validated allocation dataclasses for persistent bookings."""

    if not isinstance(allocations, list):
        return []
    live_people = {
        state.entity_id: str(getattr(state, "attributes", {}).get("friendly_name") or getattr(state, "name", None) or state.entity_id)
        for state in hass.states.async_all()
        if state.domain == "person"
    } if hass is not None else {}
    return [
        {
            "target": allocation.target,
            "amount": allocation.amount,
            "area": allocation.area,
            "area_id": allocation.area_id,
            "category": allocation.category,
            "category_id": allocation.category_id,
            "project": allocation.project,
            "project_id": allocation.project_id,
            "pet_id": allocation.pet_id,
            "pet_name": allocation.pet_name,
            "pet_type": allocation.pet_type,
            **({"target_label": live_people[allocation.target]} if allocation.target in live_people else {}),
        }
        for allocation in allocations
    ]


def _apply_rule_to_booking(
    coordinator: FinanzplanerCoordinator,
    hass: Any,
    booking: dict[str, object],
) -> tuple[bool, dict[str, object]]:
    """Apply one unambiguous rule to a booking without partial mutation."""

    projection = rule_suggestion(
        booking,
        _rule_list(coordinator),
        accounts=_rule_accounts(coordinator),
        valid_targets=_valid_plan_targets(hass),
        catalogs=_rule_catalogs(coordinator),
        pets=_pet_records(coordinator),
    )
    if projection.get("status") != "suggested":
        return False, projection

    suggestion = projection.get("suggestion")
    if not isinstance(suggestion, dict):
        return False, {
            "status": "unresolved",
            "suggestion": None,
            "conflicts": [],
            "reason": "Die passende Regel konnte nicht materialisiert werden.",
        }
    try:
        allocation_payload = [
            _catalog_link_payload(coordinator, allocation)
            for allocation in suggestion.get("allocations", [])
        ]
        allocations = parse_allocation_payload(
            allocation_payload,
            float(booking.get("amount", 0)),
            _valid_plan_targets(hass),
            _allocation_pet_records(coordinator, booking),
        )
    except (TypeError, ValueError) as exc:
        return False, {
            "status": "unresolved",
            "suggestion": None,
            "conflicts": [],
            "reason": f"Die automatische Zuordnung wurde nicht übernommen: {exc}",
        }

    booking["allocations"] = _allocation_records(allocations, hass)
    booking["status"] = "resolved"
    booking["matched_rule"] = {
        "rule_id": suggestion.get("rule_id"),
        "rule_label": suggestion.get("rule_label"),
        "reason": suggestion.get("reason"),
        "applied_at": datetime.now(timezone.utc).isoformat(),
    }
    return True, projection


def _apply_rules_to_unresolved(
    coordinator: FinanzplanerCoordinator,
    hass: Any,
    *,
    candidates: list[dict[str, object]] | None = None,
) -> dict[str, int]:
    """Apply rules to selected unresolved bookings and return a summary."""

    bookings = candidates
    if bookings is None:
        stored_bookings = coordinator.store.data.get("bookings", [])
        bookings = stored_bookings if isinstance(stored_bookings, list) else []
    summary = {"applied": 0, "conflicts": 0, "unresolved": 0}
    for booking in bookings:
        if not isinstance(booking, dict) or booking.get("status") != "unresolved":
            continue
        applied, projection = _apply_rule_to_booking(coordinator, hass, booking)
        if applied:
            summary["applied"] += 1
        elif projection.get("status") == "conflict":
            summary["conflicts"] += 1
        else:
            summary["unresolved"] += 1
    return summary


def _catalog_link_payload(
    coordinator: FinanzplanerCoordinator,
    payload: object,
    *,
    allow_archived: bool = False,
) -> object:
    """Resolve catalog IDs and labels without breaking legacy API clients."""

    if not isinstance(payload, dict):
        return payload
    result = dict(payload)
    for kind, field in CATALOG_VALUE_FIELDS.items():
        id_field = f"{field}_id"
        if id_field not in result and field not in result:
            continue
        requested_id = result.get(id_field)
        label = result.get(field)
        entries = _catalog_entries(coordinator, kind)
        entry = next(
            (
                candidate
                for candidate in entries
                if isinstance(requested_id, str)
                and candidate.get("id") == requested_id
            ),
            None,
        ) if requested_id else None
        if requested_id and entry is None:
            raise ValueError(f"Die Zuordnung für {field} verweist auf keinen Stammdateneintrag.")
        if entry is not None:
            if entry.get("active", True) is False and not allow_archived:
                raise ValueError(f"Die Zuordnung für {field} verweist auf einen archivierten Eintrag.")
            result[id_field] = entry.get("id")
            result[field] = entry.get("label")
            continue
        if isinstance(label, str) and label.strip():
            matching_label = next(
                (
                    candidate
                    for candidate in entries
                    if str(candidate.get("label", "")).casefold()
                    == label.strip().casefold()
                ),
                None,
            )
            if (
                matching_label is not None
                and matching_label.get("active", True) is False
                and not allow_archived
            ):
                raise ValueError(
                    f"Die Zuordnung für {field} verweist auf einen archivierten Eintrag."
                )
            matching = next(
                (
                    candidate
                    for candidate in entries
                    if candidate.get("active", True) is not False
                    and str(candidate.get("label", "")).casefold() == label.strip().casefold()
                ),
                None,
            )
            result[id_field] = matching.get("id") if matching else None
            if matching is not None:
                result[field] = matching.get("label")
        else:
            result[id_field] = None
    return result


def _plan_item_draft(item: dict[str, object]) -> dict[str, object]:
    """Keep only editable fields when validating an existing item."""

    amount = item.get("amount", 0)
    try:
        numeric_amount = float(amount)
    except (TypeError, ValueError):
        numeric_amount = 0.0
    direction = item.get("direction")
    if direction not in {"income", "expense", "saving"}:
        direction = "income" if numeric_amount >= 0 else "expense"
    return {
        "name": item.get("name", ""),
        "direction": direction,
        "category": item.get("category"),
        "category_id": item.get("category_id"),
        "area": item.get("area"),
        "area_id": item.get("area_id"),
        "project": item.get("project"),
        "project_id": item.get("project_id"),
        "amount": abs(numeric_amount),
        "frequency_months": item.get("frequency_months", 1),
        "due_day": item.get("due_day"),
        "due_date": item.get("due_date"),
        "start_date": item.get("start_date"),
        "end_date": item.get("end_date"),
        "target": item.get("target"),
        "pet_id": item.get("pet_id"),
        "active": item.get("active", True),
    }


def _materialize_plan_item(
    values: dict[str, object],
    *,
    item_id: str,
    created_at: str,
    updated_at: str,
) -> dict[str, object]:
    amount = float(values["amount"])
    frequency = values.get("frequency_months")
    monthly, annual = plan_item_totals(amount, frequency if isinstance(frequency, int) else None)
    return {
        "id": item_id,
        **values,
        "amount": amount,
        "amounts": values.get("amounts", [{"valid_from": None, "amount": amount}]),
        "remaining_amount": amount,
        "normalized_monthly": monthly,
        "annual_amount": annual,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def _demo_overview() -> dict[str, Any]:
    return {
        "demo": True,
        "month": date.today().strftime("%Y-%m"),
        "plan": 4200.00,
        "forecast": 3710.00,
        "actual": 3285.40,
        "variance": -490.00,
        "unresolved_bookings": 0,
        "unresolved_count": 0,
        "unresolved_total": 0,
        "planned_balance": 4200.00,
        "actual_balance": 3285.40,
        "areas": [
            {"name": "Haushalt", "value": -120.50},
            {"name": "PV-Anlage", "value": -45.00},
            {"name": "Hunde", "value": -18.90},
            {"name": "Sonstiges", "value": -72.20},
        ],
        "categories": [
            {"name": "Lebensmittel", "value": -612.40},
            {"name": "Wohnen", "value": -540.00},
            {"name": "Strom (inkl. PV)", "value": -221.30},
            {"name": "Hunde", "value": -183.90},
            {"name": "Mobilität", "value": -142.60},
            {"name": "Sonstiges", "value": -234.40},
        ],
        "trend": {
            "planned": [0, 380, 1000, 1600, 2200, 2800, 3400, 3900, 4500, 5200, 6000],
            "forecast": [0, 420, 1100, 1800, 2500, 3000, 3500, 3900, 4300, 4600, 4900],
            "actual": [0, 290, 690, 1020, 1430, 1710, 1980, 2300, 2400],
            "max_value": 8000,
            "today_label": "17. Sep.",
            "today_index": 8,
        },
        "last_unresolved": None,
    }


def _category_grouping(request: web.Request) -> str:
    value = request.query.get("category_grouping")
    if value in (None, "", "structure"):
        return "structure"
    if value == "name":
        return "name"
    raise ValueError("Die Kategoriegruppierung ist ungültig.")


def _overview(
    data: dict[str, Any], month: str | None, category_grouping: str = "structure"
) -> dict[str, Any]:
    if not data.get("plan_items") and not data.get("bookings") and not data.get("feed_profiles"):
        result = _demo_overview()
        if month:
            result["month"] = month
        return result

    month_value = month or date.today().strftime("%Y-%m")
    unresolved = open_bookings(data, month_value)
    values = overview_values(data, month_value)
    return {
        "demo": False,
        "month": month_value,
        **values,
        **overview_details(data, month_value, category_grouping=category_grouping),
        "last_unresolved": unresolved[-1] if unresolved else None,
    }


def _require_access(handler):
    """Enforce household access before reading request bodies or financial data."""
    @wraps(handler)
    async def authorized(request: web.Request, **kwargs: Any):
        if not can_access(request.app["hass"], request.get("hass_user")):
            raise web.HTTPForbidden(text="Kein Zugriff auf den Finanzplaner.")
        return await handler(request, **kwargs)

    return authorized


class FinanzplanerView(HomeAssistantView):
    """Apply the access check inside HA's authentication for every HTTP verb."""

    def register(self, hass, app, router):
        for method in ("get", "post", "put", "patch", "delete", "head", "options"):
            if handler := getattr(self, method, None):
                setattr(self, method, _require_access(handler))
        return super().register(hass, app, router)


class PlanningView(FinanzplanerView):
    """Serve masked planning data and validate explicit user decisions."""

    url = "/api/finanzplaner/planning"
    name = "api:finanzplaner:planning"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        month = request.query.get("month", date.today().strftime("%Y-%m"))
        try:
            result = planning.workspace(coordinator.store.data, month, date.today())
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        return self.json(_response_payload(result))

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (ValueError, TypeError) as exc:
            raise web.HTTPBadRequest(text="Ungültige Planungsdaten.") from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Bitte eine Planungsaktion angeben.")
        try:
            if payload.get("action") == "detect":
                return self.json(_response_payload(planning.detect_start(coordinator.store.data, payload)))
            planning.apply_action(coordinator.store.data, payload, date.today())
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json({"saved": True})


class OverviewView(FinanzplanerView):
    """Return monthly values and the size of the full review queue."""

    url = "/api/finanzplaner/overview"
    name = "api:finanzplaner:overview"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        # Read the same bookings as BookingHistoryView, even during a queued refresh.
        data = coordinator.store.data if coordinator else {}
        try:
            category_grouping = _category_grouping(request)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        return self.json(
            _response_payload(
                _overview(data, request.query.get("month"), category_grouping)
            )
        )


class OverviewBreakdownView(FinanzplanerView):
    """Return authenticated monthly source records for one comparison entry."""

    url = "/api/finanzplaner/overview/breakdown"
    name = "api:finanzplaner:overview:breakdown"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        month = request.query.get("month")
        dimension = request.query.get("dimension")
        key = request.query.get("key")
        if not isinstance(month, str) or not month:
            raise web.HTTPBadRequest(text="Bitte einen Monat im Format JJJJ-MM angeben.")
        if not isinstance(dimension, str) or dimension.strip() not in CATALOG_KINDS:
            raise web.HTTPBadRequest(text="Bitte eine gültige Dimension angeben.")
        if not isinstance(key, str) or not key.strip():
            raise web.HTTPBadRequest(text="Bitte einen Vergleichsschlüssel angeben.")
        try:
            category_grouping = _category_grouping(request)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        coordinator = _coordinator(request.app["hass"])
        data = coordinator.data if coordinator and coordinator.data else {}
        try:
            breakdown = overview_breakdown(
                data,
                month,
                dimension,
                key,
                category_grouping=category_grouping,
            )
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        return self.json(
            _response_payload(
                {
                    **breakdown,
                    "plan_items": [
                        plan_item_payload(item)
                        for item in breakdown["plan_items"]
                        if isinstance(item, dict)
                    ],
                    "bookings": [
                        dict(booking)
                        for booking in breakdown["bookings"]
                        if isinstance(booking, dict)
                    ],
                }
            )
        )


class PersonsView(FinanzplanerView):
    """Expose live Home Assistant person entities, not a copied address book."""

    url = "/api/finanzplaner/persons"
    name = "api:finanzplaner:persons"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        hass = request.app["hass"]
        persons = [
            {
                "entity_id": state.entity_id,
                "name": state.name,
                "unique_id": state.attributes.get("id"),
            }
            for state in hass.states.async_all()
            if state.domain == "person"
        ]
        persons.sort(key=lambda item: item["name"].casefold())
        return self.json({"persons": persons})


class AccountsView(FinanzplanerView):
    """List locally discovered accounts with masked identifiers."""

    url = "/api/finanzplaner/accounts"
    name = "api:finanzplaner:accounts"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        accounts = (
            []
            if coordinator is None
            else coordinator.store.data.get("accounts", [])
        )
        return self.json(
            _response_payload(
                {
                    "accounts": [
                        account_payload(account)
                        for account in accounts
                        if isinstance(account, dict)
                    ]
                }
            )
        )


class AccountView(FinanzplanerView):
    """Update the editable fields of one locally discovered account."""

    url = "/api/finanzplaner/accounts/{account_id}"
    name = "api:finanzplaner:account"
    requires_auth = True

    async def post(self, request: web.Request, account_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")

        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(
                text="Die Kontodaten sind kein gültiges JSON."
            ) from exc

        valid_targets = {
            "household",
            *(
                state.entity_id
                for state in request.app["hass"].states.async_all()
                if state.domain == "person"
            ),
        }
        try:
            update = validate_account_update(payload, valid_targets)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        account = next(
            (
                item
                for item in coordinator.store.data.get("accounts", [])
                if isinstance(item, dict) and item.get("id") == account_id
            ),
            None,
        )
        if account is None:
            raise web.HTTPNotFound(text="Konto nicht gefunden.")

        normalized_iban = update.get("iban")
        if isinstance(normalized_iban, str):
            duplicate = next(
                (
                    item
                    for item in coordinator.store.data.get("accounts", [])
                    if isinstance(item, dict)
                    and item.get("id") != account_id
                    and normalize_account_reference(item.get("iban", ""))
                    == normalized_iban
                ),
                None,
            )
            if duplicate is not None:
                raise web.HTTPBadRequest(
                    text="Diese IBAN ist bereits einem anderen Konto zugeordnet."
                )

        account.update(update)
        account["updated_at"] = datetime.now(timezone.utc).isoformat()
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"account": account_payload(account)}))


class PetsView(FinanzplanerView):
    """List and create locally managed pet profiles."""

    url = "/api/finanzplaner/pets"
    name = "api:finanzplaner:pets"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        pets = [] if coordinator is None else coordinator.store.data.get("pets", [])
        if not isinstance(pets, list):
            pets = []
        return self.json(
            _response_payload(
                {
                    "pets": [
                        pet_payload(pet)
                        for pet in pets
                        if isinstance(pet, dict)
                    ]
                }
            )
        )

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Tierdaten sind kein gültiges JSON.") from exc
        try:
            values = validate_pet_payload(payload)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        now_iso = datetime.now(timezone.utc).isoformat()
        pet = {
            "id": f"pet-{uuid4().hex}",
            **values,
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        pets = coordinator.store.data.get("pets")
        if not isinstance(pets, list):
            pets = []
            coordinator.store.data["pets"] = pets
        pets.append(pet)
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"pet": pet_payload(pet)}))


class PetView(FinanzplanerView):
    """Update or reversibly archive one pet profile."""

    url = "/api/finanzplaner/pets/{pet_id}"
    name = "api:finanzplaner:pet"
    requires_auth = True

    def _find_pet(
        self,
        coordinator: FinanzplanerCoordinator,
        pet_id: str,
    ) -> dict[str, object] | None:
        return _pet_records(coordinator).get(pet_id)

    async def post(self, request: web.Request, pet_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        pet = self._find_pet(coordinator, pet_id)
        if pet is None:
            raise web.HTTPNotFound(text="Tier nicht gefunden.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Tierdaten sind kein gültiges JSON.") from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Die Tierdaten müssen ein Objekt sein.")
        try:
            values = validate_pet_payload(
                {
                    "name": pet.get("name", ""),
                    "pet_type": pet.get("pet_type"),
                    "active": pet.get("active", True),
                    **payload,
                }
            )
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        pet.update(values)
        pet["updated_at"] = datetime.now(timezone.utc).isoformat()
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"pet": pet_payload(pet)}))

    async def delete(self, request: web.Request, pet_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        pet = self._find_pet(coordinator, pet_id)
        if pet is None:
            raise web.HTTPNotFound(text="Tier nicht gefunden.")
        pet["active"] = False
        pet["updated_at"] = datetime.now(timezone.utc).isoformat()
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(
            _response_payload({"pet": pet_payload(pet), "archived": True})
        )


def _catalog_entries(
    coordinator: FinanzplanerCoordinator, kind: str
) -> list[dict[str, object]]:
    catalogs = coordinator.store.data.get("catalogs", {})
    entries = catalogs.get(kind, []) if isinstance(catalogs, dict) else []
    return [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []


def _catalog_scope_key(label: object, parent_id: object = None) -> tuple[str, str]:
    return (str(parent_id or ""), str(label or "").casefold())


def _catalog_kind(kind: str) -> str:
    if kind not in CATALOG_KINDS:
        raise ValueError("Die Stammdatenart ist ungültig.")
    return kind


def _validate_catalog_values(
    coordinator: FinanzplanerCoordinator,
    kind: str,
    values: dict[str, object],
    *,
    entry_id: str | None = None,
) -> dict[str, object]:
    """Validate catalog-specific relationships after field normalization."""

    if kind != "categories":
        if values.get("parent_id") is not None:
            raise ValueError("Nur Kategorien können einer übergeordneten Kategorie zugeordnet werden.")
        values.pop("parent_id", None)
        return values

    categories = _catalog_entries(coordinator, "categories")
    values["parent_id"] = validate_category_parent_id(
        values.get("parent_id"), categories, entry_id=entry_id
    )
    if entry_id and values["parent_id"]:
        has_children = any(
            entry.get("parent_id") == entry_id for entry in categories if entry.get("id") != entry_id
        )
        if has_children:
            raise ValueError("Eine Kategorie mit Unterkategorien kann nicht selbst Unterkategorie werden.")
    return values


def _materialize_catalog_entry(
    values: dict[str, object], *, entry_id: str, now_iso: str
) -> dict[str, object]:
    return {
        "id": entry_id,
        **values,
        "created_at": now_iso,
        "updated_at": now_iso,
    }


class CatalogsView(FinanzplanerView):
    """List the first-class categories, areas and projects."""

    url = "/api/finanzplaner/catalogs"
    name = "api:finanzplaner:catalogs"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        catalogs = (
            {kind: [] for kind in CATALOG_KINDS}
            if coordinator is None
            else {
                kind: [catalog_payload(entry) for entry in _catalog_entries(coordinator, kind)]
                for kind in CATALOG_KINDS
            }
        )
        return self.json(_response_payload({"catalogs": catalogs}))


class CatalogEntriesView(FinanzplanerView):
    """Create one category, area or project."""

    url = "/api/finanzplaner/catalogs/{kind}"
    name = "api:finanzplaner:catalogs:entries"
    requires_auth = True

    async def post(self, request: web.Request, kind: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            kind = _catalog_kind(kind)
            payload = await request.json()
            values = _validate_catalog_values(
                coordinator, kind, validate_catalog_payload(payload)
            )
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        entries = _catalog_entries(coordinator, kind)
        label = str(values["label"])
        scope_key = _catalog_scope_key(label, values.get("parent_id"))
        if any(
            _catalog_scope_key(entry.get("label"), entry.get("parent_id")) == scope_key
            for entry in entries
        ):
            raise web.HTTPBadRequest(text="Diese Bezeichnung ist bereits vorhanden.")
        now_iso = datetime.now(timezone.utc).isoformat()
        entry = _materialize_catalog_entry(
            values,
            entry_id=catalog_id_for_label(
                kind,
                label,
                values.get("parent_id") if kind == "categories" else None,
            ),
            now_iso=now_iso,
        )
        catalogs = coordinator.store.data.setdefault("catalogs", {})
        if not isinstance(catalogs, dict):
            catalogs = {catalog_kind: [] for catalog_kind in CATALOG_KINDS}
            coordinator.store.data["catalogs"] = catalogs
        kind_entries = catalogs.get(kind)
        if not isinstance(kind_entries, list):
            kind_entries = []
            catalogs[kind] = kind_entries
        kind_entries.append(entry)
        kind_entries.sort(key=lambda item: str(item.get("label", "")).casefold())
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"catalog": catalog_payload(entry), "kind": kind}))


class CatalogEntryView(FinanzplanerView):
    """Update or reversibly archive one catalog entry."""

    url = "/api/finanzplaner/catalogs/{kind}/{entry_id}"
    name = "api:finanzplaner:catalog"
    requires_auth = True

    def _find_entry(
        self,
        coordinator: FinanzplanerCoordinator,
        kind: str,
        entry_id: str,
    ) -> dict[str, object] | None:
        return next(
            (entry for entry in _catalog_entries(coordinator, kind) if entry.get("id") == entry_id),
            None,
        )

    async def post(self, request: web.Request, kind: str, entry_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            kind = _catalog_kind(kind)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        entry = self._find_entry(coordinator, kind, entry_id)
        if entry is None:
            raise web.HTTPNotFound(text="Stammdateneintrag nicht gefunden.")
        try:
            payload = await request.json()
            values = _validate_catalog_values(
                coordinator,
                kind,
                validate_catalog_payload(
                    {
                        "label": entry.get("label", ""),
                        "active": entry.get("active", True),
                        "parent_id": entry.get("parent_id"),
                        **payload,
                    }
                ),
                entry_id=entry_id,
            )
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        label = str(values["label"])
        scope_key = _catalog_scope_key(label, values.get("parent_id"))
        if any(
            other is not entry
            and _catalog_scope_key(other.get("label"), other.get("parent_id")) == scope_key
            for other in _catalog_entries(coordinator, kind)
        ):
            raise web.HTTPBadRequest(text="Diese Bezeichnung ist bereits vorhanden.")
        old_label = str(entry.get("label", ""))
        rename_catalog_references(
            coordinator.store.data, kind, old_label, label, str(entry.get("id", entry_id))
        )
        entry.update(values)
        entry["updated_at"] = datetime.now(timezone.utc).isoformat()
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"catalog": catalog_payload(entry), "kind": kind}))

    async def delete(self, request: web.Request, kind: str, entry_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            kind = _catalog_kind(kind)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        entry = self._find_entry(coordinator, kind, entry_id)
        if entry is None:
            raise web.HTTPNotFound(text="Stammdateneintrag nicht gefunden.")
        entry["active"] = False
        entry["updated_at"] = datetime.now(timezone.utc).isoformat()
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(
            _response_payload({"catalog": catalog_payload(entry), "kind": kind, "archived": True})
        )


def _feed_profile_draft(profile: dict[str, object]) -> dict[str, object]:
    """Keep only editable feed-profile fields for update validation."""

    return {
        "pet_id": profile.get("pet_id"),
        "product": profile.get("product", ""),
        "package_unit": profile.get("package_unit", ""),
        "expected_cost": profile.get("expected_cost", 0),
        "interval_weeks": profile.get("interval_weeks"),
        "last_purchase_date": profile.get("last_purchase_date"),
        "due_soon_days": profile.get("due_soon_days", 14),
        "active": profile.get("active", True),
    }


def _materialize_feed_profile(
    values: dict[str, object],
    *,
    profile_id: str,
    created_at: str,
    updated_at: str,
) -> dict[str, object]:
    last_purchase = values.get("last_purchase_date")
    return {
        "id": profile_id,
        **values,
        "purchase_dates": [last_purchase] if last_purchase else [],
        "created_at": created_at,
        "updated_at": updated_at,
    }


class FeedProfilesView(FinanzplanerView):
    """List and create local feed-consumption profiles."""

    url = "/api/finanzplaner/feed-profiles"
    name = "api:finanzplaner:feed-profiles"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        profiles = [] if coordinator is None else coordinator.store.data.get("feed_profiles", [])
        if not isinstance(profiles, list):
            profiles = []
        return self.json(
            _response_payload(
                {
                    "feed_profiles": [
                        feed_profile_payload(profile)
                        for profile in profiles
                        if isinstance(profile, dict)
                    ]
                }
            )
        )

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Futterprofildaten sind kein gültiges JSON.") from exc
        try:
            values = validate_feed_profile_payload(
                payload,
                _pet_records(coordinator, active_only=True),
            )
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        now_iso = datetime.now(timezone.utc).isoformat()
        profile = _materialize_feed_profile(
            values,
            profile_id=f"feed-profile-{uuid4().hex}",
            created_at=now_iso,
            updated_at=now_iso,
        )
        profiles = coordinator.store.data.get("feed_profiles")
        if not isinstance(profiles, list):
            profiles = []
            coordinator.store.data["feed_profiles"] = profiles
        profiles.append(profile)
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"feed_profile": feed_profile_payload(profile)}))


class FeedProfileView(FinanzplanerView):
    """Update or reversibly archive one feed profile."""

    url = "/api/finanzplaner/feed-profiles/{feed_profile_id}"
    name = "api:finanzplaner:feed-profile"
    requires_auth = True

    def _find_profile(
        self,
        coordinator: FinanzplanerCoordinator,
        feed_profile_id: str,
    ) -> dict[str, object] | None:
        profiles = coordinator.store.data.get("feed_profiles", [])
        return next(
            (
                profile
                for profile in profiles
                if isinstance(profile, dict) and profile.get("id") == feed_profile_id
            ),
            None,
        ) if isinstance(profiles, list) else None

    async def post(self, request: web.Request, feed_profile_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        profile = self._find_profile(coordinator, feed_profile_id)
        if profile is None:
            raise web.HTTPNotFound(text="Futterprofil nicht gefunden.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Futterprofildaten sind kein gültiges JSON.") from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Die Futterprofildaten müssen ein Objekt sein.")
        try:
            values = validate_feed_profile_payload(
                {**_feed_profile_draft(profile), **payload},
                _feed_pet_records(coordinator, profile.get("pet_id")),
            )
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        profile.update(values)
        history = profile.get("purchase_dates", [])
        purchase_dates = set(history) if isinstance(history, list) else set()
        last_purchase = values.get("last_purchase_date")
        if isinstance(last_purchase, str):
            purchase_dates.add(last_purchase)
        profile["purchase_dates"] = sorted(
            value for value in purchase_dates if isinstance(value, str)
        )
        profile["updated_at"] = datetime.now(timezone.utc).isoformat()
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"feed_profile": feed_profile_payload(profile)}))

    async def delete(self, request: web.Request, feed_profile_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        profile = self._find_profile(coordinator, feed_profile_id)
        if profile is None:
            raise web.HTTPNotFound(text="Futterprofil nicht gefunden.")
        profile["active"] = False
        profile["updated_at"] = datetime.now(timezone.utc).isoformat()
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(
            _response_payload(
                {"feed_profile": feed_profile_payload(profile), "archived": True}
            )
        )


class FeedProfilePurchaseView(FinanzplanerView):
    """Record a confirmed purchase and move the next forecast forward."""

    url = "/api/finanzplaner/feed-profiles/{feed_profile_id}/purchase"
    name = "api:finanzplaner:feed-profile:purchase"
    requires_auth = True

    async def post(self, request: web.Request, feed_profile_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        profile = FeedProfileView()._find_profile(coordinator, feed_profile_id)
        if profile is None:
            raise web.HTTPNotFound(text="Futterprofil nicht gefunden.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Der Kauf ist kein gültiges JSON.") from exc
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Der Kauf muss als Objekt übermittelt werden.")
        if set(payload) - {"purchase_date"}:
            raise web.HTTPBadRequest(text="Der Kauf enthält ein unbekanntes Feld.")
        try:
            normalized_date = record_feed_profile_purchase(
                profile, payload.get("purchase_date")
            )
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        profile["updated_at"] = datetime.now(timezone.utc).isoformat()
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(
            _response_payload(
                {
                    "feed_profile": feed_profile_payload(profile),
                    "purchase_date": normalized_date,
                }
            )
        )


class PlanItemsView(FinanzplanerView):
    """List plan items and create a new recurring or one-time plan item."""

    url = "/api/finanzplaner/plan-items"
    name = "api:finanzplaner:plan-items"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        plan_items = (
            []
            if coordinator is None
            else coordinator.store.data.get("plan_items", [])
        )
        return self.json(
            _response_payload(
                {
                    "plan_items": [
                        plan_item_payload(item)
                        for item in plan_items
                        if isinstance(item, dict)
                    ]
                }
            )
        )

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(
                text="Die Planpostendaten sind kein gültiges JSON."
            ) from exc
        if isinstance(payload, dict) and "frequency_months" not in payload:
            payload = {**payload, "frequency_months": 1}
        try:
            payload = _catalog_link_payload(coordinator, payload)
            values = validate_plan_item_payload(
                payload,
                _valid_plan_targets(request.app["hass"]),
                valid_pets=_pet_records(coordinator, active_only=True),
            )
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        now_iso = datetime.now(timezone.utc).isoformat()
        item = _materialize_plan_item(
            values,
            item_id=f"plan-item-{uuid4().hex}",
            created_at=now_iso,
            updated_at=now_iso,
        )
        coordinator.store.data.setdefault("plan_items", []).append(item)
        ensure_catalog_entries(coordinator.store.data, values)
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"plan_item": plan_item_payload(item)}))


class PlanItemView(FinanzplanerView):
    """Update or reversibly archive one plan item."""

    url = "/api/finanzplaner/plan-items/{plan_item_id}"
    name = "api:finanzplaner:plan-item"
    requires_auth = True

    def _find_item(
        self,
        coordinator: FinanzplanerCoordinator,
        plan_item_id: str,
    ) -> dict[str, object] | None:
        return next(
            (
                item
                for item in coordinator.store.data.get("plan_items", [])
                if isinstance(item, dict) and item.get("id") == plan_item_id
            ),
            None,
        )

    async def post(self, request: web.Request, plan_item_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        item = self._find_item(coordinator, plan_item_id)
        if item is None:
            raise web.HTTPNotFound(text="Planposten nicht gefunden.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(
                text="Die Planpostendaten sind kein gültiges JSON."
            ) from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Die Planpostendaten müssen ein Objekt sein.")
        try:
            payload = _catalog_link_payload(coordinator, payload, allow_archived=True)
            if item.get("amounts") and "amounts" not in payload:
                if "amount" in payload and len(item["amounts"]) > 1:
                    raise ValueError("Bitte die gesamte Betragshistorie bearbeiten.")
                if "amount" not in payload:
                    payload["amounts"] = item["amounts"]
                else:
                    payload["amounts"] = [{**item["amounts"][0], "amount": payload["amount"]}]
            values = validate_plan_item_payload(
                {**_plan_item_draft(item), **payload},
                _valid_plan_targets(request.app["hass"]),
                valid_pets=_pet_records(coordinator),
            )
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        if item.get("direction") != values["direction"] and (
            any(row.get("plan_item_id") == plan_item_id for row in coordinator.store.data.get("bookings", []))
            or any(goal.get("plan_item_id") == plan_item_id for goal in coordinator.store.data.get("goals", []))
        ):
            raise web.HTTPBadRequest(text="Bitte zuerst verknüpfte Buchungen oder Sparziele lösen.")
        item.update(
            _materialize_plan_item(
                values,
                item_id=str(item["id"]),
                created_at=str(item.get("created_at", datetime.now(timezone.utc).isoformat())),
                updated_at=datetime.now(timezone.utc).isoformat(),
            )
        )
        ensure_catalog_entries(coordinator.store.data, values)
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"plan_item": plan_item_payload(item)}))

    async def delete(self, request: web.Request, plan_item_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        item = self._find_item(coordinator, plan_item_id)
        if item is None:
            raise web.HTTPNotFound(text="Planposten nicht gefunden.")
        item["active"] = False
        item["updated_at"] = datetime.now(timezone.utc).isoformat()
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(
            _response_payload(
                {"plan_item": plan_item_payload(item), "archived": True}
            )
        )


async def _save_new_rule(coordinator, values):
    now = datetime.now(timezone.utc).isoformat()
    rule = {"id": uuid4().hex, **values, "created_at": now, "updated_at": now}
    _append_rule(coordinator, rule)
    await coordinator.store.async_save()
    await coordinator.async_refresh_data()
    return rule


async def _rule_analysis(coordinator, hass):
    """Reuse a single background job until a data write or a change in HA persons."""
    store = coordinator.store
    targets = _valid_plan_targets(hass)
    enabled = _booking_assist_settings(hass) is not None
    key = (store.revision, targets, enabled)
    cached = getattr(coordinator, "rule_analysis", None)
    if cached and cached[0] == key:
        return await asyncio.shield(cached[1])

    # Copy only normalized fields, never uploaded bank files or source records.
    columns = ("id", "status", "amount", "direction", "currency", "booking_date",
               "account_id", "counterparty", "counterparty_account", "purpose", "sender",
               "allocations", "matched_rule", "duplicate_of", "transfer_id", "plan_item_id")
    bookings = []
    for row in store.data.get("bookings", []):
        if not isinstance(row, dict) or row.get("status") not in ("resolved", "unresolved"):
            continue
        if row.get("duplicate_of") or row.get("transfer_id"):
            continue
        snapshot = {field: row[field] for field in columns if field in row}
        snapshot["recipient"] = booking_recipient(row)
        if isinstance(row.get("matched_rule"), dict) and row["matched_rule"]:
            snapshot["matched_rule"] = {"rule_id": row["matched_rule"].get("rule_id")}
        if isinstance(row.get("allocations"), list):
            snapshot["allocations"] = [dict(a) for a in row["allocations"] if isinstance(a, dict)]
            if len(snapshot["allocations"]) != len(row["allocations"]):
                continue
        bookings.append(snapshot)
    rules = deepcopy(_rule_list(coordinator))
    dismissed = set(store.data.get("dismissed_rule_suggestions", []))
    refs = deepcopy(dict(accounts=_rule_accounts(coordinator), catalogs=_rule_catalogs(coordinator),
                         pets=_pet_records(coordinator), valid_targets=targets))

    feedback = deepcopy(store.data.get("prediction_feedback", {}))

    def evaluate():
        result = smart_rules.analyze(bookings, rules, dismissed, booking_assist=enabled, feedback=feedback, **refs)
        return {**result, "feedback": feedback}

    job = asyncio.ensure_future(hass.async_add_executor_job(evaluate))
    coordinator.rule_analysis = (key, job)
    try:
        return await asyncio.shield(job)
    except Exception:
        if coordinator.rule_analysis[1] is job:
            coordinator.rule_analysis = None
        raise


def _assist_options(hass):
    entries = getattr(hass, "config_entries", None)
    entry = entries.async_get_entry(next(iter(hass.data[DOMAIN]))) if entries else None
    return entry.options if entry else {}


def _rule_agent(hass):
    agent = _assist_options(hass).get(CONF_RULE_AGENT)
    return agent if isinstance(agent, str) and agent.startswith("conversation.") else None


def _booking_assist_settings(hass):
    mode = _assist_options(hass).get(CONF_BOOKING_ASSIST)
    agent = _rule_agent(hass)
    if mode in ("manual", "automatic") and agent:
        settings = {"mode": mode, "agent": agent}
        if mode == "automatic" and _assist_options(hass).get(CONF_ASSIST_WEB) is True:
            settings["web"] = True
        return settings
    return None


async def _ask_rule_agent(hass, agent, suggestion, context):
    """The agent can only choose between locally verified variants or abstain."""
    lines = [
        "Bewerte ausschließlich diese Statistik ohne Werkzeuge oder Aktionen. "
        "Welche Zuordnungsregel ist zuverlässig und deckt möglichst viele offene Fälle ab? "
        "Antworte nur mit A oder B für eine angebotene Variante oder C für manuell prüfen."
    ]
    for code, variant in zip("AB", suggestion["variants"]):
        fields = [next(iter(item)) for item in variant["rule"]["conditions"]["items"]]
        lines.append(
            f"{code}: {', '.join(fields)}. Übereinstimmung {variant['hits']} von "
            f"{variant['total']}, offene Fälle {len(variant['open'])}."
        )
    codes = set("AB"[:len(suggestion["variants"])]) | {"C"}
    result = await _agent_choice(hass, agent, "\n".join(lines), codes, context, kind="rule")
    return {"choice": result["codes"][0]}


def _agent_codes(speech, names, entry, allowed):
    """Treat reported searches as agent statements, never as independent proof."""
    if entry["kind"] != "rule":
        fenced = re.fullmatch(r"\s*```(?:json)?\s*(\{.*\})\s*```\s*", speech, re.I | re.S)
        if fenced:
            speech = fenced[1]
    if names and speech.strip().upper() in ("X", "X."):
        return {"codes": ["X"], "reasons": {}}
    answer, alternatives, reasons = speech, [], {}
    if names or (entry["kind"] == "booking" and speech.lstrip().startswith("{")):
        result = json.loads(speech)
        if not isinstance(result, dict):
            raise ValueError
        answer = result.get("code")
        alternatives = result.get("alternativen", [])
        if isinstance(result.get("gruende"), dict):
            reasons = result["gruende"]
        if names:
            searches = result.get("suchen")
            if not isinstance(searches, list) or not all(term in names for term in searches):
                raise ValueError
            entry["searches"] = searches
    if not isinstance(answer, str) or not isinstance(alternatives, list) or len(alternatives) > 2:
        raise ValueError
    code = answer.strip().upper().rstrip(".")
    if code not in allowed or (names and not entry["searches"] and code != "X"):
        raise ValueError
    if alternatives and (not code.startswith("K") or any(
        not isinstance(alt, str) or not alt.startswith("K") or alt not in allowed for alt in alternatives
    )):
        raise ValueError
    selected = list(dict.fromkeys([code, *alternatives]))
    return {"codes": selected, "reasons": {
        key: _mask_iban_occurrences(reasons[key])[:220] for key in selected if isinstance(reasons.get(key), str)
    }}


async def _agent_choice(hass, agent, prompt, codes, context, *, kind, names=(), subject=None, lookup=None):
    if not agent or not hass.services.has_service("conversation", "process"):
        raise web.HTTPBadRequest(text="Der konfigurierte Assist-Agent ist nicht verfügbar.")
    log = _coordinator(hass).assist_log
    entry = {
        "time": datetime.now(timezone.utc).isoformat(), "agent": agent, "kind": kind,
        "subject": subject, "prompt": prompt, "answer": None, "status": "error",
    }
    try:
        async with asyncio.timeout(30):
            result = await hass.services.async_call(
                "conversation", "process",
                {"text": prompt, "agent_id": agent, "language": "de"},
                blocking=True, return_response=True, context=context,
            )
        response = result["response"]
        speech = response["speech"]["plain"]["speech"]
        if not isinstance(speech, str):
            raise ValueError
        entry["answer"] = _mask_iban_occurrences(speech)[:4000]
        if len(speech) > 4000:
            entry["truncated"] = True
        if response.get("response_type") == "error" or len(speech) > 4000:
            raise ValueError
        entry["status"] = "invalid"
        selected = _agent_codes(speech, names, entry, codes)
        code = selected["codes"][0]
        if lookup and code.startswith("K"):
            entry.update(lookup=lookup, result=selected)
        entry["status"] = "abstained" if code in ("X", "C") else "suggestion"
        entry["choice"] = next((line for line in prompt.splitlines()
                                if line.startswith((code + " ", code + ":"))), code)
        return selected
    except Exception:
        raise web.HTTPBadRequest(
            text="Assist konnte keine Empfehlung geben. Bitte manuell prüfen."
        ) from None
    finally:
        await log.append(_response_payload(entry))


class AssistLogView(FinanzplanerView):
    """Read only the local history, even after Assist has been disabled."""

    url = "/api/finanzplaner/assist-log"
    name = "api:finanzplaner:assist_log"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        return self.json(_response_payload(await coordinator.assist_log.snapshot()))


def _web_field(settings, analysis, key, query):
    if (settings.get("web") and key not in analysis["hints"]
            and not analysis["predictions"].get(key) and not analysis["feedback"].get(key)):
        return query.web_field
    return None


def _offer(coordinator, booking_id, hint):
    """Bind feedback to a server-issued proposal, never to client-provided categories."""
    if not hasattr(coordinator, "prediction_offers"):
        coordinator.prediction_offers = {}
    offers = coordinator.prediction_offers
    expected = predictions.expectation(hint)
    token = predictions.digest([booking_id, expected])
    if len(offers) >= 5000 and token not in offers:
        offers.pop(next(iter(offers)))
    offers[token] = (booking_id, expected)
    return token


def _offered(coordinator, booking_id, token):
    if isinstance(token, str):
        offer = getattr(coordinator, "prediction_offers", {}).get(token)
        if offer and offer[0] == booking_id:
            return offer[1]
    return None


class BookingAssistView(FinanzplanerView):
    """Ask the selected agent about a server-built preview without modifying the ledger."""

    url = "/api/finanzplaner/bookings/{booking_id}/assist"
    name = "api:finanzplaner:bookings:assist"
    requires_auth = True

    async def post(self, request: web.Request, booking_id: str) -> web.Response:
        hass = request.app["hass"]
        coordinator = _coordinator(hass)
        try:
            payload = await request.json()
        except (ValueError, TypeError):
            raise web.HTTPBadRequest(text="Ungültige Anfrage.") from None
        settings = _booking_assist_settings(hass) if coordinator else None
        if not settings or not isinstance(payload, dict) or any(
            payload.get(key) != value for key, value in settings.items()
        ):
            raise web.HTTPBadRequest(text="Assist ist deaktiviert oder wurde geändert. Bitte neu laden.")
        if settings["mode"] == "manual" and payload.get("confirmed") is not True:
            raise web.HTTPBadRequest(text="Bitte bestätige zuerst den Versand.")

        # A second panel must not duplicate an in-flight automatic request.
        if not hasattr(coordinator, "booking_assist_lock"):
            coordinator.booking_assist_lock = asyncio.Lock()
            coordinator.booking_assist_answers = {}
        async with coordinator.booking_assist_lock:
            version = coordinator.store.revision
            targets = _valid_plan_targets(hass)

            def ensure_current():
                if (_coordinator(hass) is not coordinator or coordinator.store.revision != version
                        or _booking_assist_settings(hass) != settings or _valid_plan_targets(hass) != targets):
                    raise web.HTTPBadRequest(text="Die Buchungsprüfung hat sich geändert. Bitte neu laden.")

            analysis = await _rule_analysis(coordinator, hass)
            ensure_current()
            query = analysis["booking_requests"].get(booking_id)
            if not query or query.revision != payload.get("revision"):
                raise web.HTTPBadRequest(text="Dieser Vorschlag ist nicht mehr verfügbar.")
            name_fields = payload.get("name_fields", [])
            if (not isinstance(name_fields, list) or len(name_fields) > 2
                    or any(not isinstance(key, str) or key not in query.names for key in name_fields)
                    or len(set(name_fields)) != len(name_fields)
                    or (name_fields and payload.get("confirmed") is not True)):
                raise web.HTTPBadRequest(text="Bitte prüfe und bestätige die Namen.")
            if payload.get("automatic_web") is True:
                field = _web_field(settings, analysis, booking_id, query)
                if not field or name_fields or payload.get("topic") is not None:
                    raise web.HTTPBadRequest(text="Die Online-Freigabe oder der Vorschlag hat sich geändert.")
                name_fields = [field]
            topic = payload.get("topic")
            if topic is not None and (not query.needs_topic or topic not in TOPICS):
                raise web.HTTPBadRequest(text="Das Stichwort ist nicht zulässig.")
            if query.needs_topic and not name_fields and (topic is None or payload.get("confirmed") is not True):
                raise web.HTTPBadRequest(text="Bitte wähle und bestätige ein Stichwort.")
            if ((booking_id in analysis["hints"] or analysis["predictions"].get(booking_id))
                    and payload.get("confirmed") is not True):
                raise web.HTTPBadRequest(text="Bitte bestätige die zusätzliche KI-Prüfung.")
            agent = settings["agent"]
            cache = coordinator.booking_assist_answers
            key = (agent, booking_id, query.revision, topic)
            cacheable = settings["mode"] == "automatic" and not name_fields
            selected = cache.get(key) if cacheable else None
            prompt = query.prompt(topic, name_fields)
            lookup = predictions.digest([agent, prompt, query.choices]) if name_fields else None
            if payload.get("automatic_web") is True:
                try:
                    selected = await coordinator.assist_log.recent_search(lookup)
                except Exception:
                    raise web.HTTPBadRequest(text="Das lokale Suchprotokoll ist nicht verfügbar.") from None
                ensure_current()
            reused = selected is not None
            if selected is None:
                selected = await _agent_choice(
                    hass, agent, prompt, set(query.choices) | {"X"},
                    self.context(request), kind="online" if name_fields else "booking",
                    names=tuple(query.names[key] for key in name_fields), lookup=lookup,
                    subject=query.summary.splitlines()[0] + (f" · {topic}" if topic else ""),
                )
                ensure_current()
                if cacheable:
                    if len(cache) >= 500:
                        cache.pop(next(iter(cache)))
                    cache[key] = selected
            options = []
            record = analysis["feedback"].get(booking_id, {})
            for code in selected["codes"]:
                if code not in query.choices:
                    continue
                hint = {"source": "assist", **query.choices[code]}
                if reason := selected["reasons"].get(code):
                    hint["reason"] = reason
                if predictions.rejected(record, hint):
                    continue
                options.append({"hint": hint, "token": _offer(coordinator, booking_id, hint)})
            return self.json(_response_payload({
                "suggestion": options[0]["hint"] if options else None,
                "options": options, "reused": reused and bool(name_fields), "online": bool(name_fields),
            }))


class RuleSuggestionsView(FinanzplanerView):
    """Preview and explicitly accept or dismiss local rule candidates."""

    url = "/api/finanzplaner/rules/suggestions"
    name = "api:finanzplaner:rules:suggestions"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        hass = request.app["hass"]
        coordinator = _coordinator(hass)
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        result = await _rule_analysis(coordinator, hass)
        public = {key: value for key, value in result.items() if key not in ("hints", "booking_requests", "assist_reasons", "feedback", "predictions")}
        return self.json(_response_payload({**public, "agent": _rule_agent(hass)}))

    async def post(self, request: web.Request) -> web.Response:
        hass = request.app["hass"]
        coordinator = _coordinator(hass)
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (ValueError, TypeError):
            raise web.HTTPBadRequest(text="Ungültige Anfrage.") from None
        action = payload.get("action") if isinstance(payload, dict) else None
        store = coordinator.store
        if action == "reset":
            store.data["dismissed_rule_suggestions"] = []
            await store.async_save()
            return self.json({"reset": True})
        if action not in ("accept", "reject", "assist"):
            raise web.HTTPBadRequest(text="Unbekannte Aktion.")
        revision = store.revision
        analysis = await _rule_analysis(coordinator, hass)
        candidate = next((item for item in analysis["suggestions"]
                          if item["id"] == payload.get("id")
                          and item["revision"] == payload.get("revision")), None)
        if not candidate or revision != store.revision or _coordinator(hass) is not coordinator:
            raise web.HTTPBadRequest(text="Der Vorschlag hat sich geändert. Bitte neu laden.")
        if action == "assist":
            agent = _rule_agent(hass)
            if agent != payload.get("agent"):
                raise web.HTTPBadRequest(text="Der Assist-Agent hat sich geändert. Bitte neu laden.")
            return self.json(await _ask_rule_agent(hass, agent, candidate, self.context(request)))
        if action == "reject":
            store.data.setdefault("dismissed_rule_suggestions", []).append(candidate["id"])
            await store.async_save()
            return self.json({"rejected": True})
        index = payload.get("variant", 0)
        if type(index) is not int or not 0 <= index < len(candidate["variants"]):
            raise web.HTTPBadRequest(text="Ungültige Variante.")
        try:
            values = _validated_rule(candidate["variants"][index]["rule"], coordinator, hass)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        rule = await _save_new_rule(coordinator, values)
        return self.json({"rule": rule_payload(rule)})


def _rule_party_names(bookings):
    """Offer the same distinct names as the booking list, independent of its filters."""
    names = {field: {} for field in ("sender", "recipient", "counterparty")}
    for booking in bookings:
        if not isinstance(booking, dict) or booking.get("status") == "duplicate":
            continue
        for field, unique in names.items():
            value = booking_recipient(booking) if field == "recipient" else booking.get(field)
            if not isinstance(value, str):
                continue
            name = " ".join(value.split())
            if name and len(name) <= 160 and _mask_iban_occurrences(name) == name:
                unique.setdefault(name.casefold(), name)
    return {field: sorted(unique.values(), key=str.casefold) for field, unique in names.items()}


class RulesView(FinanzplanerView):
    """List and create local booking-allocation rules."""

    url = "/api/finanzplaner/rules"
    name = "api:finanzplaner:rules"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            return self.json({"rules": []})
        accounts = _rule_accounts(coordinator)
        rules = _rule_list(coordinator)
        partners = {
            rule_id: set(ids) for rule_id, ids in rule_conflict_index(rules).items()
        }
        conflicts = await _open_booking_conflicts(
            coordinator, request.app["hass"], coordinator.store.data.get("bookings", [])
        )
        counts: dict[str, int] = {}
        for ids in conflicts.values():
            group = set(ids)
            for rule_id in group:
                partners.setdefault(rule_id, set()).update(group - {rule_id})
                counts[rule_id] = counts.get(rule_id, 0) + 1

        projected = []
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            rule_id = str(rule.get("id"))
            account_id = _rule_account_id(rule)
            account = accounts.get(account_id) if isinstance(account_id, str) else None
            payload = rule_payload(rule, account, sorted(partners.get(rule_id, ())))
            payload["open_conflict_count"] = counts.get(rule_id, 0)
            projected.append(payload)
        result = {"rules": projected}
        if getattr(request, "query", {}).get("include_names") == "1":
            bookings = coordinator.store.data.get("bookings", [])
            result["names"] = await request.app["hass"].async_add_executor_job(
                _rule_party_names, list(bookings)
            )
        return self.json(_response_payload(result))

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Regeldaten sind kein gültiges JSON.") from exc
        candidate = {**payload, "active": True} if isinstance(payload, dict) else payload
        try:
            values = _validated_rule(candidate, coordinator, request.app["hass"])
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        rule = await _save_new_rule(coordinator, values)
        account_id = _rule_account_id(rule)
        account = (
            _rule_accounts(coordinator).get(account_id)
            if isinstance(account_id, str)
            else None
        )
        return self.json(_response_payload({"rule": rule_payload(rule, account)}))

    async def delete(self, request: web.Request) -> web.Response:
        """Permanently delete a selected set of rules."""

        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Löschung ist kein gültiges JSON.") from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Die Löschung muss als Objekt übermittelt werden.")
        rule_ids = payload.get("rule_ids")
        if not isinstance(rule_ids, list) or not rule_ids or not all(
            isinstance(rule_id, str) and rule_id.strip() for rule_id in rule_ids
        ):
            raise web.HTTPBadRequest(text="Bitte mindestens eine Regel zum Löschen auswählen.")
        if len(set(rule_ids)) != len(rule_ids):
            raise web.HTTPBadRequest(text="Eine Regel darf nur einmal zum Löschen ausgewählt werden.")
        rules = _rule_list(coordinator)
        rules_by_id = {
            str(rule.get("id")): rule
            for rule in rules
            if isinstance(rule, dict) and isinstance(rule.get("id"), str)
        }
        missing = [rule_id for rule_id in rule_ids if rule_id not in rules_by_id]
        if missing:
            raise web.HTTPNotFound(text=f"Regel nicht gefunden: {missing[0]}.")
        selected = set(rule_ids)
        coordinator.store.data["rules"] = [
            rule for rule in rules if str(rule.get("id")) not in selected
        ]
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json({"deleted": len(rule_ids)})


class RuleExportView(FinanzplanerView):
    """Export explicitly selected rule definitions."""

    url = "/api/finanzplaner/rules/export"
    name = "api:finanzplaner:rules:export"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Der Export ist kein gültiges JSON.") from exc
        rule_ids = payload.get("rule_ids") if isinstance(payload, dict) else None
        if not isinstance(rule_ids, list) or not rule_ids or not all(
            isinstance(rule_id, str) and rule_id.strip() for rule_id in rule_ids
        ):
            raise web.HTTPBadRequest(text="Bitte mindestens eine Regel zum Export auswählen.")
        rules_by_id = {
            str(rule.get("id")): rule
            for rule in _rule_list(coordinator)
            if isinstance(rule, dict) and isinstance(rule.get("id"), str)
        }
        missing = [rule_id for rule_id in rule_ids if rule_id not in rules_by_id]
        if missing:
            raise web.HTTPNotFound(text=f"Regel nicht gefunden: {missing[0]}.")
        return self.json({
            "format": "finanzplaner-rules",
            "version": 2,
            "rules": [_rule_export_payload(rules_by_id[rule_id]) for rule_id in rule_ids],
        })


class RuleImportView(FinanzplanerView):
    """Validate and append a portable rule export atomically."""

    url = "/api/finanzplaner/rules/import"
    name = "api:finanzplaner:rules:import"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Der Import ist kein gültiges JSON.") from exc
        if not isinstance(payload, dict) or payload.get("version") not in (1, 2):
            raise web.HTTPBadRequest(text="Die Regeldatei hat kein unterstütztes Format.")
        imported_rules = payload.get("rules")
        if not isinstance(imported_rules, list) or not imported_rules:
            raise web.HTTPBadRequest(text="Die Regeldatei enthält keine Regeln.")

        normalized_rules: list[dict[str, object]] = []
        try:
            for index, imported_rule in enumerate(imported_rules, start=1):
                if not isinstance(imported_rule, dict):
                    raise ValueError(f"Regel {index} muss ein Objekt sein.")
                unknown = set(imported_rule) - set(RULE_FIELDS)
                if unknown:
                    raise ValueError(f"Regel {index} enthält ein unbekanntes Feld.")
                normalized_rules.append(
                    _validated_rule(imported_rule, coordinator, request.app["hass"])
                )
        except ValueError as exc:
            raise web.HTTPBadRequest(text=f"Import abgebrochen: {exc}") from exc

        now_iso = datetime.now(timezone.utc).isoformat()
        rules = _rule_list(coordinator)
        existing_definitions = {
            rule_definition_key(rule)
            for rule in rules
            if isinstance(rule, dict)
        }
        imported_count = 0
        skipped_duplicates = 0
        for normalized in normalized_rules:
            definition_key = rule_definition_key(normalized)
            if definition_key in existing_definitions:
                skipped_duplicates += 1
                continue
            rules.append({
                "id": uuid4().hex,
                **normalized,
                "created_at": now_iso,
                "updated_at": now_iso,
            })
            existing_definitions.add(definition_key)
            imported_count += 1
        if imported_count:
            await coordinator.store.async_save()
            await coordinator.async_refresh_data()
        return self.json({
            "imported": imported_count,
            "skipped_duplicates": skipped_duplicates,
        })


class RuleView(FinanzplanerView):
    """Update editable fields or reversibly deactivate one booking rule."""

    url = "/api/finanzplaner/rules/{rule_id}"
    name = "api:finanzplaner:rule"
    requires_auth = True

    @staticmethod
    def _find_rule(
        coordinator: FinanzplanerCoordinator, rule_id: str
    ) -> dict[str, object] | None:
        return next(
            (
                rule
                for rule in _rule_list(coordinator)
                if isinstance(rule, dict) and rule.get("id") == rule_id
            ),
            None,
        )

    async def post(self, request: web.Request, rule_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        rule = self._find_rule(coordinator, rule_id)
        if rule is None:
            raise web.HTTPNotFound(text="Regel nicht gefunden.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Regeldaten sind kein gültiges JSON.") from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Die Regeldaten müssen ein Objekt sein.")
        try:
            values = _validated_rule(
                _edited_rule(rule, payload),
                coordinator,
                request.app["hass"],
            )
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        for key in RULE_CONDITION_FIELDS:
            rule.pop(key, None)
        rule.update(values)
        rule["updated_at"] = datetime.now(timezone.utc).isoformat()
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        account_id = _rule_account_id(rule)
        account = (
            _rule_accounts(coordinator).get(account_id)
            if isinstance(account_id, str)
            else None
        )
        return self.json(_response_payload({"rule": rule_payload(rule, account)}))


class RuleFromBookingView(FinanzplanerView):
    """Build a validated booking-rule template from one resolved booking."""

    url = "/api/finanzplaner/rules/from-booking/{booking_id}"
    name = "api:finanzplaner:rule:from-booking"
    requires_auth = True

    async def post(self, request: web.Request, booking_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        bookings = coordinator.store.data.get("bookings", [])
        booking = next(
            (
                item
                for item in bookings
                if isinstance(item, dict) and item.get("id") == booking_id
            ),
            None,
        ) if isinstance(bookings, list) else None
        if booking is None or booking.get("status") != "resolved":
            raise web.HTTPBadRequest(
                text="Nur eine bestätigte Buchung kann als Regel gespeichert werden."
            )
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Regeldaten sind kein gültiges JSON.") from exc
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Die Regeldaten müssen ein Objekt sein.")
        if set(payload) - {"label"}:
            raise web.HTTPBadRequest(text="Die Regeldaten enthalten ein unbekanntes Feld.")
        try:
            candidate = rule_payload_from_booking(booking)
            candidate["purpose_contains"] = None
            if "label" in payload:
                candidate["label"] = payload["label"]
            values = _validated_rule(
                candidate,
                coordinator,
                request.app["hass"],
            )
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        account_id = _rule_account_id(values)
        account = (
            _rule_accounts(coordinator).get(account_id)
            if isinstance(account_id, str)
            else None
        )
        return self.json(_response_payload({"rule": rule_payload(values, account)}))


class UnresolvedBookingsView(FinanzplanerView):
    """List imported bookings that still need an allocation."""

    url = "/api/finanzplaner/bookings/unresolved"
    name = "api:finanzplaner:bookings:unresolved"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        bookings = [] if not coordinator or not coordinator.data else coordinator.data.get("bookings", [])
        unresolved = [booking for booking in bookings if booking.get("status") != "resolved"]
        if coordinator is None:
            return self.json(_response_payload({
                "bookings": [_booking_response_projection(booking) for booking in unresolved]
            }))
        accounts = _rule_accounts(coordinator)
        catalogs = _rule_catalogs(coordinator)
        pets = _pet_records(coordinator)
        rules = _rule_list(coordinator)
        targets = _valid_plan_targets(request.app["hass"])
        projected = []
        for booking in unresolved:
            suggestion = rule_suggestion(
                booking,
                rules,
                accounts=accounts,
                valid_targets=targets,
                catalogs=catalogs,
                pets=pets,
            )
            account_id = booking.get("account_id")
            account = accounts.get(account_id) if isinstance(account_id, str) else None
            account_label = account.get("label") if isinstance(account, dict) else None
            projected.append({
                **_booking_response_projection(booking, accounts, request.app["hass"]),
                "account_label": account_label if isinstance(account_label, str) else None,
                **suggestion,
            })
        return self.json(_response_payload({"bookings": projected}))


def _booking_detail_reason(
    booking: dict[str, object], suggestion: dict[str, object]
) -> str | None:
    """Return a safe, human-readable explanation for the detail view."""

    if booking.get("status") == "resolved":
        matched_rule = booking.get("matched_rule")
        reason = matched_rule.get("reason") if isinstance(matched_rule, dict) else None
        return reason if isinstance(reason, str) and reason.strip() else None

    reason = suggestion.get("reason")
    if isinstance(reason, str) and reason.strip():
        return reason
    nested_suggestion = suggestion.get("suggestion")
    if isinstance(nested_suggestion, dict):
        reason = nested_suggestion.get("reason")
        if isinstance(reason, str) and reason.strip():
            return reason
    if suggestion.get("status") == "conflict":
        return "Mehrere aktive Regeln mit gleicher Priorität passen zu dieser Buchung."
    return "Für diese Buchung liegt kein gültiger Prüfgrund vor."


def _booking_detail_projection(
    booking: dict[str, object],
    booking_accounts: dict[str, dict[str, object] | None] | None,
) -> dict[str, object]:
    """Project display fallbacks without changing the stored source data."""

    projected = dict(booking)
    projected["recipient"] = booking_recipient(booking)
    if not isinstance(booking_accounts, dict):
        return projected
    counterparty_side = "recipient" if float(booking.get("amount", 0)) < 0 else "sender"
    for field, account_key in (("sender", "sender"), ("counterparty", counterparty_side)):
        if str(projected.get(field) or "").strip():
            continue
        account = booking_accounts.get(account_key)
        label = account.get("label") if isinstance(account, dict) else None
        if isinstance(label, str) and label.strip():
            projected[field] = label
    return projected


def _booking_details_payload(
    coordinator: FinanzplanerCoordinator,
    hass: Any,
    booking: dict[str, object],
) -> dict[str, object]:
    """Build the full, read-only detail context for one stored booking."""

    suggestion: dict[str, object] = {}
    if booking.get("status") != "resolved":
        suggestion = rule_suggestion(
            booking,
            _rule_list(coordinator),
            accounts=_rule_accounts(coordinator),
            valid_targets=_valid_plan_targets(hass),
            catalogs=_rule_catalogs(coordinator),
            pets=_pet_records(coordinator),
        )
    account_id = booking.get("account_id")
    account = (
        _rule_accounts(coordinator).get(account_id)
        if isinstance(account_id, str)
        else None
    )
    booking_accounts = _booking_accounts_payload(_rule_accounts(coordinator), booking)
    return {
        "booking": {
            **{
                key: value
                for key, value in _booking_detail_projection(booking, booking_accounts).items()
                if key != "source_data"
            },
            "booking_accounts": booking_accounts,
        },
        "account": account_payload(account) if isinstance(account, dict) else None,
        "details": {
            "status": booking.get("status"),
            "suggestion": suggestion.get("suggestion"),
            "suggestion_status": suggestion.get("status"),
            "conflicts": suggestion.get("conflicts", []),
            "matched_rule": booking.get("matched_rule"),
            "allocations": booking.get("allocations", []),
            "reason": _booking_detail_reason(booking, suggestion),
        },
        "source_data": booking.get("source_data"),
    }


class BookingDetailsView(FinanzplanerView):
    """Expose the full context for one unresolved or resolved booking."""

    url = "/api/finanzplaner/bookings/{booking_id}/details"
    name = "api:finanzplaner:booking:details"
    requires_auth = True

    async def get(self, request: web.Request, booking_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        bookings = coordinator.store.data.get("bookings", [])
        booking = next(
            (
                item
                for item in bookings
                if isinstance(item, dict) and item.get("id") == booking_id
            ),
            None,
        ) if isinstance(bookings, list) else None
        if booking is None:
            raise web.HTTPNotFound(text="Buchung nicht gefunden.")
        return self.json(
            _response_payload(
                _booking_details_payload(coordinator, request.app["hass"], booking)
            )
        )


class ResolvedBookingsView(FinanzplanerView):
    """List every booking that has a confirmed allocation."""

    url = "/api/finanzplaner/bookings/resolved"
    name = "api:finanzplaner:bookings:resolved"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        bookings = [] if not coordinator or not coordinator.data else coordinator.data.get("bookings", [])
        resolved = [
            booking
            for booking in bookings
            if isinstance(booking, dict) and booking.get("status") == "resolved"
        ]
        accounts = _rule_accounts(coordinator) if coordinator is not None else None
        return self.json(_response_payload({
            "bookings": [
                _booking_response_projection(booking, accounts, request.app["hass"])
                for booking in resolved
            ]
        }))


def _strict_query_date(value: object, field: str) -> date | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise web.HTTPBadRequest(text=f"{field} muss ein Datum im Format YYYY-MM-DD sein.")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise web.HTTPBadRequest(text=f"{field} muss ein Datum im Format YYYY-MM-DD sein.") from exc


def _query_int(request: web.Request, field: str, default: int, minimum: int = 0) -> int:
    raw = request.query.get(field)
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise web.HTTPBadRequest(text=f"{field} ist ungültig.") from exc
    if value < minimum:
        raise web.HTTPBadRequest(text=f"{field} ist ungültig.")
    return value


def _booking_matches(
    booking: dict[str, Any],
    query: Any,
    accounts: dict[str, dict[str, object]] | None = None,
) -> bool:
    start = _strict_query_date(query.get("from"), "from")
    end = _strict_query_date(query.get("to"), "to")
    if start and end and start > end:
        raise web.HTTPBadRequest(text="Der Zeitraum ist ungültig.")
    if not matches_booking_history(booking, status=query.get("status"), start=start, end=end):
        return False
    if query.get("account_id") and booking.get("account_id") != query.get("account_id"):
        return False
    search = str(query.get("q", "")).strip().casefold()
    account = accounts.get(booking.get("account_id")) if accounts else None
    searchable = ("purpose", "reference", "counterparty", "sender")
    search_text = " ".join(
        str(booking.get(field, "")) for field in searchable
    )
    if account:
        search_text += f" {account.get('label', '')}"
    if (
        search
        and search not in search_text.casefold()
        and search not in (booking_recipient(booking) or "").casefold()
    ):
        return False
    allocation_filters = {field: query.get(field) for field in ("target", "category_id", "area_id", "project_id")}
    allocation_filters = {key: value for key, value in allocation_filters.items() if value}
    if allocation_filters:
        allocations = booking.get("allocations", [])
        if not any(isinstance(item, dict) and all(item.get(key) == value for key, value in allocation_filters.items()) for item in allocations if isinstance(allocations, list)):
            return False
    return True


def _assist_reason(item, settings, reasons, failed):
    if not settings:
        return "disabled"
    if failed:
        return "analysis"
    if item.get("duplicate_of") or item.get("status") == "duplicate":
        return "duplicate"
    if item.get("transfer_id"):
        return "transfer"
    if item.get("matched_rule"):
        return "rule"
    if not item.get("account_id"):
        return "account"
    if item.get("currency", "EUR") != "EUR":
        return "currency"
    return reasons.get(item.get("id"), "invalid")


class PredictionView(FinanzplanerView):
    """Record an explicit rejection or confirm a verified pair of open bookings."""

    url = "/api/finanzplaner/bookings/{booking_id}/prediction"
    name = "api:finanzplaner:bookings:prediction"
    requires_auth = True

    async def post(self, request: web.Request, booking_id: str) -> web.Response:
        hass = request.app["hass"]
        coordinator = _coordinator(hass)
        try:
            payload = await request.json()
        except (ValueError, TypeError):
            raise web.HTTPBadRequest(text="Ungültige Anfrage.") from None
        if not coordinator or not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Ungültige Anfrage.")
        offered = _offered(coordinator, booking_id, payload.get("token"))
        action = payload.get("action")
        if not offered or action not in ("reject", "transfer"):
            raise web.HTTPBadRequest(text="Bitte lade die Vorschläge neu.")
        store = coordinator.store
        revision = store.revision
        analysis = await _rule_analysis(coordinator, hass)
        if revision != store.revision or _coordinator(hass) is not coordinator:
            raise web.HTTPBadRequest(text="Die Buchungen haben sich geändert. Bitte neu laden.")
        data = store.data
        rows = {b["id"]: b for b in data["bookings"] if isinstance(b, dict) and b.get("status") == "unresolved"}
        if booking_id not in rows or rows[booking_id].get("transfer_id") or rows[booking_id].get("duplicate_of"):
            raise web.HTTPBadRequest(text="Diese Buchung ist nicht mehr offen.")
        peer = offered.get("peer")
        if peer and (peer not in rows or offered not in analysis["predictions"].get(booking_id, [])):
            raise web.HTTPBadRequest(text="Die Gegenbuchung ist nicht mehr verfügbar.")
        if not peer and analysis["assist_reasons"].get(booking_id) in ("rule", "transfer", "excluded"):
            raise web.HTTPBadRequest(text="Dieser Vorschlag ist nicht mehr verfügbar.")
        record = data.get("prediction_feedback", {}).get(booking_id, {})
        if action == "transfer":
            if not peer or payload.get("confirmed") is not True:
                raise web.HTTPBadRequest(text="Bitte bestätige die Umbuchung.")
            # Validate the ordinary planning constraints before touching either open booking.
            pair = [{**rows[key], "status": "resolved"} for key in (booking_id, peer)]
            try:
                planning.apply_action({**data, "bookings": pair},
                                      {"action": "transfer", "booking_id": booking_id, "other_id": peer},
                                      date.today())
            except ValueError as exc:
                raise web.HTTPBadRequest(text=str(exc)) from exc
            for item in pair:
                rows[item["id"]].update(status="resolved", transfer_id=item["transfer_id"], transfer_from_review=True)
            record["choice"] = offered
        else:
            rejected = record.setdefault("rejected", [])
            if offered not in rejected:
                rejected.append(offered)
        data.setdefault("prediction_feedback", {})[booking_id] = record
        await store.async_save()
        await coordinator.async_refresh_data()
        return self.json({"saved": True})


class BookingHistoryView(FinanzplanerView):
    url = "/api/finanzplaner/bookings"
    name = "api:finanzplaner:bookings:history"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        bookings = coordinator.store.data.get("bookings", []) if coordinator else []
        if not isinstance(bookings, list):
            bookings = []
        limit = _query_int(request, "limit", 100, 0)
        offset = _query_int(request, "offset", 0)
        accounts = _rule_accounts(coordinator) if coordinator else None
        queue_only = request.query.get("assist_queue") == "1"
        filters = {"status": "open"} if queue_only else request.query
        matching = [
            item for item in bookings
            if isinstance(item, dict)
            and _booking_matches(item, filters, accounts)
        ]
        end = offset + limit if limit else None
        page = matching if queue_only else matching[offset:end]
        conflicts = {}
        if coordinator:
            conflicts = await _open_booking_conflicts(coordinator, request.app["hass"], page)
        hints, requests, reasons, ranked = {}, {}, {}, {}
        failed = False
        settings = _booking_assist_settings(request.app["hass"]) if coordinator else None
        if coordinator and any(item.get("status") == "unresolved" for item in page):
            try:
                analysis = await _rule_analysis(coordinator, request.app["hass"])
                hints = analysis["hints"]
                ranked = analysis["predictions"]
                requests = analysis["booking_requests"]
                reasons = analysis["assist_reasons"]
            except Exception:
                # A failed optional analysis must never prevent manual review.
                failed = True
                _LOGGER.warning("Local suggestions unavailable for the booking review")
        reasons = {**reasons, **dict.fromkeys(conflicts, "conflict")}
        peers = {row["id"]: row for row in bookings if isinstance(row, dict) and isinstance(row.get("id"), str)}
        projected = []
        skipped = {}
        for item in page:
            key = item.get("id")
            query = requests.get(key) if settings and key not in conflicts and item.get("status") == "unresolved" else None
            web_field = _web_field(settings, analysis, key, query) if query else None
            if queue_only:
                # Do not expose names in the cross-page queue.
                if query and (not query.needs_topic or web_field):
                    projected.append({"id": key, "revision": query.revision, **({"web_field": web_field} if web_field else {})})
                else:
                    reason = "topic" if query else _assist_reason(item, settings, reasons, failed)
                    skipped[reason] = skipped.get(reason, 0) + 1
                continue
            booking = _booking_response_projection(item, accounts, request.app["hass"])
            if key in conflicts:
                booking["conflicts"] = conflicts[key]
            elif item.get("status") == "unresolved":
                options = list(ranked.get(key, []))
                if hint := hints.get(key):
                    options.insert(0, hint)
                if options:
                    if peer := peers.get(options[0].get("peer")):
                        account = accounts.get(peer["account_id"], {})
                        booking["transfer_account"] = account.get("label") or "Gegenkonto"
                        booking["account_label"] = accounts.get(item["account_id"], {}).get("label") or "Dieses Konto"
                    booking["smart_suggestion"] = options[0]
                    booking["prediction_options"] = [
                        {"token": _offer(coordinator, key, value), "hint": value} for value in options
                    ]
                if query:
                    booking["assist_request"] = {
                        **settings, "revision": query.revision,
                        "summary": query.summary, "needs_topic": query.needs_topic, "names": query.names,
                        "web_field": web_field,
                    }
                else:
                    booking["assist_reason"] = _assist_reason(item, settings, reasons, failed)
            projected.append(booking)
        if queue_only:
            return self.json(_response_payload({"queue": projected, "skipped": skipped,
                                                "total": len(matching), "assist": settings}))
        stats = None
        if coordinator:
            stats = predictions.statistics(bookings, coordinator.store.data.get("prediction_feedback", {}))
            if not failed and any(item.get("status") == "unresolved" for item in page):
                stats["open"] = sum(b.get("status") == "unresolved" and not b.get("duplicate_of")
                                    and not b.get("transfer_id") for b in peers.values())
                stats["local"] = len(hints.keys() | ranked.keys())
        return self.json(_response_payload({
            "bookings": projected,
            "assist": settings, "assist_topics": list(TOPICS) if settings else [],
            "prediction_stats": stats,
            "total": len(matching), "limit": limit, "offset": offset,
            "filters": {key: value for key, value in request.query.items() if key in {"q", "from", "to", "account_id", "target", "category_id", "area_id", "project_id", "status"}},
        }))


class ImportHistoryView(FinanzplanerView):
    url = "/api/finanzplaner/imports"
    name = "api:finanzplaner:imports"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        imports = coordinator.store.data.get("imports", []) if coordinator else []
        projected = [{key: value for key, value in item.items() if key not in {"content_base64", "original_uploads"}} for item in imports if isinstance(item, dict)]
        return self.json(_response_payload({"imports": projected}))

    async def delete(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Löschung ist kein gültiges JSON.") from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Die Löschung muss als Objekt übermittelt werden.")
        import_ids = payload.get("import_ids")
        if not isinstance(import_ids, list) or not import_ids or not all(
            isinstance(import_id, str) and import_id.strip() for import_id in import_ids
        ):
            raise web.HTTPBadRequest(text="Bitte mindestens einen Import zum Löschen auswählen.")
        if len(set(import_ids)) != len(import_ids):
            raise web.HTTPBadRequest(text="Ein Import darf nur einmal zum Löschen ausgewählt werden.")

        imports = coordinator.store.data.get("imports", [])
        if not isinstance(imports, list):
            raise web.HTTPBadRequest(text="Die gespeicherte Importhistorie ist ungültig.")
        stored_ids = {
            item.get("id")
            for item in imports
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
        requested_ids = {import_id.strip() for import_id in import_ids}
        if not requested_ids.issubset(stored_ids):
            raise web.HTTPNotFound(text="Ein oder mehrere Importe wurden nicht gefunden.")

        coordinator.store.data["imports"] = [
            item for item in imports
            if not isinstance(item, dict) or item.get("id") not in requested_ids
        ]
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"deleted": len(requested_ids)}))


class ReportView(FinanzplanerView):
    url = "/api/finanzplaner/report"
    name = "api:finanzplaner:report"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        start = _strict_query_date(request.query.get("from"), "from")
        end = _strict_query_date(request.query.get("to"), "to")
        view = request.query.get("view", "month")
        if start is None or end is None or start > end or view not in {"month", "year", "cashflow"}:
            raise web.HTTPBadRequest(text="Zeitraum oder Reportansicht ist ungültig.")
        report = overview_report(coordinator.store.data, start, end)
        if view == "cashflow":
            report = {"cashflow": report["cashflow"]}
        return self.json(_response_payload({"report": report, "from": start.isoformat(), "to": end.isoformat(), "view": view}))


class BookingTargetRepairView(FinanzplanerView):
    url = "/api/finanzplaner/bookings/{booking_id}/repair-targets"
    name = "api:finanzplaner:booking:repair-targets"
    requires_auth = True

    async def post(self, request: web.Request, booking_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        booking = next((item for item in coordinator.store.data.get("bookings", []) if isinstance(item, dict) and item.get("id") == booking_id), None)
        if booking is None:
            raise web.HTTPNotFound(text="Buchung nicht gefunden.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Reparatur ist kein gültiges JSON.") from exc
        repairs = payload.get("repairs") if isinstance(payload, dict) else None
        if not isinstance(repairs, list) or not repairs:
            raise web.HTTPBadRequest(text="Reparaturen müssen als Liste übermittelt werden.")
        valid_targets = _valid_plan_targets(request.app["hass"])
        replacements = []
        for repair in repairs:
            if not isinstance(repair, dict) or not isinstance(repair.get("from"), str) or repair.get("to") not in valid_targets:
                raise web.HTTPBadRequest(text="Mindestens ein Reparaturziel ist ungültig.")
            replacements.append((repair["from"], repair["to"]))
        for allocation in booking.get("allocations", []):
            if isinstance(allocation, dict):
                for source, target in replacements:
                    if allocation.get("target") == source:
                        allocation["target"] = target
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"booking": _booking_response_projection(booking, hass=request.app["hass"])}))


class BookingDeleteView(FinanzplanerView):
    """Permanently delete a selected set of bookings."""

    url = "/api/finanzplaner/bookings"
    name = "api:finanzplaner:bookings:delete"
    requires_auth = True

    async def delete(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(
                text="Die Löschung ist kein gültiges JSON."
            ) from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Die Löschung muss als Objekt übermittelt werden.")

        booking_ids = payload.get("booking_ids")
        if not isinstance(booking_ids, list) or not booking_ids:
            raise web.HTTPBadRequest(text="Bitte mindestens eine Buchung zum Löschen auswählen.")
        if not all(isinstance(booking_id, str) and booking_id.strip() for booking_id in booking_ids):
            raise web.HTTPBadRequest(text="Die Buchungs-IDs müssen gültige Texte sein.")
        requested_ids = list(dict.fromkeys(booking_id.strip() for booking_id in booking_ids))

        stored_bookings = coordinator.store.data.get("bookings", [])
        if not isinstance(stored_bookings, list):
            raise web.HTTPBadRequest(text="Die gespeicherten Buchungen sind ungültig.")
        stored_ids = {
            booking.get("id")
            for booking in stored_bookings
            if isinstance(booking, dict) and isinstance(booking.get("id"), str)
        }
        if any(booking_id not in stored_ids for booking_id in requested_ids):
            raise web.HTTPNotFound(text="Eine oder mehrere Buchungen wurden nicht gefunden.")

        requested_id_set = set(requested_ids)
        for booking in stored_bookings:
            if isinstance(booking, dict) and booking.get("transfer_id") in requested_id_set:
                planning.release_transfer(coordinator.store.data, booking)
        for key in requested_ids:
            coordinator.store.data.get("prediction_feedback", {}).pop(key, None)
        coordinator.store.data["bookings"] = [
            booking
            for booking in stored_bookings
            if not isinstance(booking, dict) or booking.get("id") not in requested_id_set
        ]
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(_response_payload({"deleted": len(requested_ids)}))


class ApplyRulesView(FinanzplanerView):
    """Re-apply rules to every currently unresolved booking."""

    url = "/api/finanzplaner/bookings/apply-rules"
    name = "api:finanzplaner:bookings:apply-rules"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        summary = _apply_rules_to_unresolved(coordinator, request.app["hass"])
        if summary["applied"]:
            await coordinator.store.async_save()
            await coordinator.async_refresh_data()
        return self.json(_response_payload(summary))


class BookingAssignmentView(FinanzplanerView):
    """Resolve one booking against live Home Assistant persons or the household."""

    url = "/api/finanzplaner/bookings/{booking_id}"
    name = "api:finanzplaner:booking"
    requires_auth = True

    async def post(self, request: web.Request, booking_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Zuordnung ist kein gültiges JSON.") from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Die Zuordnung muss ein Objekt sein.")

        targets = payload.get("targets")
        if not isinstance(targets, list) or not all(isinstance(target, str) for target in targets):
            raise web.HTTPBadRequest(text="Bitte mindestens ein gültiges Zuordnungsziel auswählen.")
        valid_targets = {
            "household",
            *(
                state.entity_id
                for state in request.app["hass"].states.async_all()
                if state.domain == "person"
            ),
        }
        booking = next(
            (
                item
                for item in coordinator.store.data.get("bookings", [])
                if item.get("id") == booking_id
            ),
            None,
        )
        if booking is None:
            raise web.HTTPNotFound(text="Buchung nicht gefunden.")

        area = payload.get("area") or None
        area_id = payload.get("area_id")
        category = payload.get("category")
        category_id = payload.get("category_id")
        project = payload.get("project")
        project_id = payload.get("project_id")
        pet_id = payload.get("pet_id")
        try:
            split = split_amount(float(booking.get("amount", 0)), targets)
            allocation_payload = [
                _catalog_link_payload(
                    coordinator,
                    {
                        "target": allocation.target,
                        "amount": allocation.amount,
                        "area": area,
                        "area_id": area_id,
                        "category": category,
                        "category_id": category_id,
                        "project": project,
                        "project_id": project_id,
                        "pet_id": pet_id,
                    },
                    allow_archived=True,
                )
                for allocation in split
            ]
            allocations = parse_allocation_payload(
                allocation_payload,
                float(booking.get("amount", 0)),
                valid_targets,
                _allocation_pet_records(coordinator, booking),
            )
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        booking["allocations"] = _allocation_records(allocations, request.app["hass"])
        for allocation in booking["allocations"]:
            ensure_catalog_entries(coordinator.store.data, allocation)
        booking["status"] = "resolved"
        booking["matched_rule"] = None
        await coordinator.store.async_save()
        await coordinator.async_refresh()
        return self.json(
            _response_payload({"booking": _booking_response_projection(booking, hass=request.app["hass"])})
        )


class BookingAllocationsView(FinanzplanerView):
    """Persist a custom cent-exact allocation for one booking."""

    url = "/api/finanzplaner/bookings/{booking_id}/allocations"
    name = "api:finanzplaner:booking:allocations"
    requires_auth = True

    async def post(self, request: web.Request, booking_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(
                text="Die Aufteilung ist kein gültiges JSON."
            ) from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(
                text="Die Aufteilung muss als Objekt übermittelt werden."
            )
        allocation_payload = payload.get("allocations")
        if not isinstance(allocation_payload, list):
            raise web.HTTPBadRequest(
                text="Das Feld allocations muss eine Liste sein."
            )

        booking = next(
            (
                item
                for item in coordinator.store.data.get("bookings", [])
                if isinstance(item, dict) and item.get("id") == booking_id
            ),
            None,
        )
        if booking is None:
            raise web.HTTPNotFound(text="Buchung nicht gefunden.")

        valid_targets = {
            "household",
            *(
                state.entity_id
                for state in request.app["hass"].states.async_all()
                if state.domain == "person"
            ),
        }
        valid_targets.update(
            allocation.get("target")
            for allocation in booking.get("allocations", [])
            if isinstance(allocation, dict) and isinstance(allocation.get("target"), str)
        )
        try:
            allocation_payload = [
                _catalog_link_payload(coordinator, item, allow_archived=True)
                for item in allocation_payload
            ]
            allocations = parse_allocation_payload(
                allocation_payload,
                float(booking.get("amount", 0)),
                valid_targets,
                _allocation_pet_records(coordinator, booking),
            )
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        choice = _offered(coordinator, booking_id, payload.get("prediction_token"))
        if choice and not choice.get("peer") and booking.get("status") == "unresolved":
            feedback = coordinator.store.data.setdefault("prediction_feedback", {})
            feedback.setdefault(booking_id, {})["choice"] = choice
        booking["allocations"] = _allocation_records(allocations, request.app["hass"])
        for allocation in booking["allocations"]:
            ensure_catalog_entries(coordinator.store.data, allocation)
        booking["status"] = "resolved"
        booking["matched_rule"] = None
        await coordinator.store.async_save()
        await coordinator.async_refresh()
        return self.json(
            _response_payload({"booking": _booking_response_projection(booking, hass=request.app["hass"])})
        )


class BookingUnresolveView(FinanzplanerView):
    """Move one resolved booking back into the review queue."""

    url = "/api/finanzplaner/bookings/{booking_id}/unresolve"
    name = "api:finanzplaner:booking:unresolve"
    requires_auth = True

    async def post(self, request: web.Request, booking_id: str) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        booking = next(
            (
                item
                for item in coordinator.store.data.get("bookings", [])
                if isinstance(item, dict) and item.get("id") == booking_id
            ),
            None,
        )
        if booking is None:
            raise web.HTTPNotFound(text="Buchung nicht gefunden.")
        if booking.get("status") != "resolved":
            raise web.HTTPBadRequest(text="Die Buchung ist noch nicht übernommen.")
        booking.pop("plan_item_id", None)
        booking.pop("settled", None)
        booking.pop("saving_payment", None)
        if peer := booking.get("transfer_id"):
            for other in coordinator.store.data["bookings"]:
                if other.get("id") == peer:
                    planning.release_transfer(coordinator.store.data, other)
            planning.release_transfer(coordinator.store.data, booking)
        coordinator.store.data.get("prediction_feedback", {}).get(booking_id, {}).pop("choice", None)
        booking["allocations"] = []
        booking["matched_rule"] = None
        booking["status"] = "unresolved"
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(
            _response_payload({"booking": _booking_response_projection(booking, hass=request.app["hass"])})
        )


class ImportView(FinanzplanerView):
    """Import MT940/CAMT.053 files after an explicit user upload."""

    url = "/api/finanzplaner/import"
    name = "api:finanzplaner:import"
    requires_auth = True

    @staticmethod
    def _decode_bank_file(raw_bytes: bytes) -> str:
        try:
            return raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            return raw_bytes.decode("latin-1")

    @classmethod
    def _parse_bank_file(
        cls,
        filename: str,
        raw_bytes: bytes,
        *,
        require_bookings: bool = False,
    ) -> tuple[list[ParsedBooking], str]:
        if len(raw_bytes) > BANK_MAX_BYTES:
            raise ValueError("Die Buchungsdatei ist größer als 10 MB.")
        raw = cls._decode_bank_file(raw_bytes)
        if filename.lower().endswith((".xml", ".camt", ".camt053")) or "<Document" in raw:
            parsed = parse_camt053_records(raw)
            format_name = "CAMT.053"
        else:
            parsed = parse_mt940_records(raw)
            format_name = "MT940"
        if require_bookings and not parsed:
            raise ValueError(f"{filename} enthält keine lesbaren Buchungen.")
        return parsed, format_name

    @classmethod
    def _archive_files(
        cls,
        raw_bytes: bytes,
    ) -> list[tuple[str, bytes, list[ParsedBooking], str]]:
        if len(raw_bytes) > BANK_MAX_BYTES:
            raise ValueError("Die ZIP-Datei ist größer als 10 MB.")
        try:
            archive = zipfile.ZipFile(io.BytesIO(raw_bytes))
        except zipfile.BadZipFile as exc:
            raise ValueError("Die ZIP-Datei konnte nicht gelesen werden.") from exc

        members = []
        total_uncompressed = 0
        with archive:
            for info in archive.infolist():
                member_name = info.filename.replace("\\", "/")
                if info.is_dir() or member_name.startswith("__MACOSX/") or member_name == ".DS_Store" or member_name.endswith("/.DS_Store") or member_name.rsplit("/", 1)[-1].startswith("._"):
                    continue
                if member_name.startswith("/") or ".." in member_name.split("/"):
                    raise ValueError(f"Unsicherer Dateipfad im ZIP: {info.filename}")
                if len(members) >= BANK_MAX_FILES:
                    raise ValueError(f"Ein ZIP darf höchstens {BANK_MAX_FILES} Buchungsdateien enthalten.")
                if info.file_size > BANK_MAX_BYTES or total_uncompressed + info.file_size > BANK_MAX_BYTES:
                    raise ValueError("Die entpackten ZIP-Dateien sind zusammen größer als 10 MB.")
                if info.file_size < 1:
                    raise ValueError(f"{info.filename} ist leer.")
                member_bytes = archive.read(info)
                total_uncompressed += len(member_bytes)
                parsed, format_name = cls._parse_bank_file(member_name, member_bytes, require_bookings=True)
                members.append((member_name, member_bytes, parsed, format_name))
        if not members:
            raise ValueError("Das ZIP enthält keine Buchungsdateien.")
        return members

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        form = await request.post()
        upload = form.get("file")
        if not isinstance(upload, web.FileField):
            raise web.HTTPBadRequest(text="Bitte eine MT940-, CAMT.053- oder ZIP-Datei auswählen.")
        raw_bytes = upload.file.read(BANK_MAX_BYTES + 1)
        filename = upload.filename or "Import"
        try:
            if filename.lower().endswith(".zip"):
                import_files = self._archive_files(raw_bytes)
            else:
                parsed, format_name = self._parse_bank_file(filename, raw_bytes)
                import_files = [(filename, raw_bytes, parsed, format_name)]
        except Exception as exc:
            raise web.HTTPBadRequest(text=f"Import konnte nicht gelesen werden: {exc}") from exc

        existing = _stored_booking_fingerprints(
            coordinator.store.data.get("bookings", [])
        )
        stored_by_fingerprint = _stored_bookings_by_fingerprint(
            coordinator.store.data.get("bookings", [])
        )
        accepted = []
        duplicates = 0
        new_account_ids: set[str] = set()
        unconfigured_account_ids: set[str] = set()
        file_summaries = []
        original_uploads = coordinator.store.data.setdefault("original_uploads", [])
        if not isinstance(original_uploads, list):
            original_uploads = []
            coordinator.store.data["original_uploads"] = original_uploads
        stored_upload_hashes = {
            item.get("sha256")
            for item in original_uploads
            if isinstance(item, dict) and isinstance(item.get("sha256"), str)
        }
        existing_source_hashes = {
            source_data.get("file_sha256")
            for item in coordinator.store.data.get("bookings", [])
            if isinstance(item, dict)
            and isinstance(source_data := item.get("source_data"), dict)
            and isinstance(source_data.get("file_sha256"), str)
        }
        for source_filename, source_bytes, parsed, format_name in import_files:
            file_accepted = 0
            file_duplicates = 0
            source_hash = hashlib.sha256(source_bytes).hexdigest()
            for record_index, parsed_booking in enumerate(parsed):
                payload = _booking_payload(parsed_booking.booking)
                payload["source_data"] = {
                    **parsed_booking.source_data,
                    "format": format_name,
                    "filename": source_filename,
                    "file_sha256": source_hash,
                    "record_index": record_index,
                }
                if payload["id"] in existing:
                    duplicates += 1
                    file_duplicates += 1
                    original = stored_by_fingerprint.get(payload["id"])
                    duplicate = {
                        **payload,
                        "id": f"duplicate-{uuid4().hex}",
                        "status": "duplicate",
                        "duplicate_of": (
                            original.get("id")
                            if isinstance(original, dict)
                            else payload["id"]
                        ),
                    }
                    if isinstance(original, dict) and "account_id" in original:
                        duplicate["account_id"] = original.get("account_id")
                    coordinator.store.data["bookings"].append(duplicate)
                    continue
                account, created = ensure_account(
                    coordinator.store.data,
                    parsed_booking.booking.account,
                    parsed_booking.booking.account if format_name == "CAMT.053" else None,
                )
                if account is not None:
                    account_id = account.get("id")
                    payload["account_id"] = account_id
                    if isinstance(account_id, str):
                        if created:
                            new_account_ids.add(account_id)
                        if not account.get("owner_targets"):
                            unconfigured_account_ids.add(account_id)
                existing.add(payload["id"])
                stored_by_fingerprint[payload["id"]] = payload
                coordinator.store.data["bookings"].append(payload)
                accepted.append(payload)
                file_accepted += 1
            if (
                parsed
                and source_hash not in stored_upload_hashes
                and (file_accepted or file_duplicates or source_hash in existing_source_hashes)
            ):
                original_uploads.append({
                    "sha256": source_hash,
                    "filename": source_filename,
                    "format": format_name,
                    "content_base64": base64.b64encode(source_bytes).decode("ascii"),
                })
                stored_upload_hashes.add(source_hash)
            if len(import_files) > 1:
                file_summaries.append(
                    {
                        "filename": source_filename,
                        "format": format_name,
                        "sha256": source_hash,
                        "accepted": file_accepted,
                        "duplicates": file_duplicates,
                    }
                )
        auto_summary = _apply_rules_to_unresolved(
            coordinator,
            request.app["hass"],
            candidates=accepted,
        )
        archive_import = filename.lower().endswith(".zip")
        import_record = {
            "id": uuid4().hex,
            "format": "ZIP" if archive_import else import_files[0][3],
            "filename": filename,
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "accepted": len(accepted),
            "duplicates": duplicates,
        }
        if archive_import:
            import_record["files"] = file_summaries
        coordinator.store.data["imports"].append(
            import_record
        )
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        return self.json(
            _response_payload(
                {
                    "format": "ZIP" if archive_import else import_files[0][3],
                    "accepted": len(accepted),
                    "duplicates": duplicates,
                    "new_accounts": len(new_account_ids),
                    "unconfigured_accounts": len(unconfigured_account_ids),
                    "auto_assigned": auto_summary["applied"],
                    "rule_conflicts": auto_summary["conflicts"],
                    "rule_unresolved": auto_summary["unresolved"],
                    "files": file_summaries if archive_import else [],
                    "preview": [_booking_response_projection(booking) for booking in accepted],
                }
            )
        )


class BookingExportView(FinanzplanerView):
    """Download the unchanged bank uploads belonging to selected bookings."""

    url = "/api/finanzplaner/bookings/export"
    name = "api:finanzplaner:bookings:export"
    requires_auth = True

    @staticmethod
    def _safe_filename(filename: object, fallback: str) -> str:
        value = str(filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        value = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
        return value or fallback

    @staticmethod
    def _uploads_by_hash(data: dict[str, object]) -> dict[str, dict[str, object]]:
        uploads = data.get("original_uploads", [])
        if not isinstance(uploads, list):
            return {}
        return {
            item["sha256"]: item
            for item in uploads
            if isinstance(item, dict)
            and isinstance(item.get("sha256"), str)
            and isinstance(item.get("content_base64"), str)
        }

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(
                text="Der Export ist kein gültiges JSON."
            ) from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Der Export muss als Objekt übermittelt werden.")
        booking_ids = payload.get("booking_ids")
        if not isinstance(booking_ids, list) or not booking_ids:
            raise web.HTTPBadRequest(text="Bitte mindestens eine Buchung zum Export auswählen.")
        if not all(isinstance(booking_id, str) and booking_id.strip() for booking_id in booking_ids):
            raise web.HTTPBadRequest(text="Die Buchungs-IDs müssen gültige Texte sein.")
        requested_ids = list(dict.fromkeys(booking_id.strip() for booking_id in booking_ids))

        stored_bookings = coordinator.store.data.get("bookings", [])
        if not isinstance(stored_bookings, list):
            raise web.HTTPBadRequest(text="Die gespeicherten Buchungen sind ungültig.")
        selected = {
            booking.get("id"): booking
            for booking in stored_bookings
            if isinstance(booking, dict) and isinstance(booking.get("id"), str)
        }
        if any(booking_id not in selected for booking_id in requested_ids):
            raise web.HTTPNotFound(text="Eine oder mehrere Buchungen wurden nicht gefunden.")

        uploads = self._uploads_by_hash(coordinator.store.data)
        originals: list[tuple[str, bytes]] = []
        seen_hashes: set[str] = set()
        for booking_id in requested_ids:
            booking = selected[booking_id]
            source_data = booking.get("source_data")
            source_hash = source_data.get("file_sha256") if isinstance(source_data, dict) else None
            upload = uploads.get(source_hash) if isinstance(source_hash, str) else None
            if upload is None:
                raise web.HTTPBadRequest(
                    text="Für mindestens eine ausgewählte Buchung ist kein originaler Upload gespeichert."
                )
            if source_hash in seen_hashes:
                continue
            try:
                content = base64.b64decode(upload["content_base64"], validate=True)
            except (ValueError, TypeError):
                raise web.HTTPBadRequest(
                    text="Ein gespeicherter Original-Upload ist ungültig."
                )
            filename = self._safe_filename(upload.get("filename"), f"buchung-{len(originals) + 1}.dat")
            originals.append((filename, content))
            seen_hashes.add(source_hash)

        if len(requested_ids) == 1:
            filename, content = originals[0]
            content_type = "application/xml" if filename.lower().endswith((".xml", ".camt", ".camt053")) else "text/plain"
            return web.Response(
                body=content,
                content_type=content_type,
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )

        archive_buffer = io.BytesIO()
        used_names: set[str] = set()
        with zipfile.ZipFile(archive_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for filename, content in originals:
                archive_name = filename
                stem, separator, suffix = filename.rpartition(".")
                stem = stem if separator else filename
                suffix = f".{suffix}" if separator else ""
                duplicate_index = 2
                while archive_name in used_names:
                    archive_name = f"{stem}-{duplicate_index}{suffix}"
                    duplicate_index += 1
                used_names.add(archive_name)
                archive.writestr(archive_name, content)
        return web.Response(
            body=archive_buffer.getvalue(),
            content_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="originale-buchungen.zip"'},
        )


class ExcelPreviewView(FinanzplanerView):
    """Analyze an uploaded workbook without persisting its bytes or suggestions."""

    url = "/api/finanzplaner/excel/preview"
    name = "api:finanzplaner:excel:preview"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        form = await request.post()
        upload = form.get("file")
        if not isinstance(upload, web.FileField):
            raise web.HTTPBadRequest(text="Bitte eine XLSX-Datei auswählen.")
        filename = upload.filename or ""
        if not filename.lower().endswith(".xlsx"):
            raise web.HTTPBadRequest(text="Bitte eine XLSX-Datei auswählen.")
        raw_bytes = upload.file.read(EXCEL_MAX_BYTES + 1)
        if len(raw_bytes) > EXCEL_MAX_BYTES:
            raise web.HTTPBadRequest(text="Die XLSX-Datei darf höchstens 10 MiB groß sein.")
        try:
            preview = preview_template(raw_bytes, uuid4().hex)
        except XlsxImportError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        coordinator.pending_excel_previews[preview.preview_id] = preview
        return self.json(preview_payload(preview))


class ExcelConfirmView(FinanzplanerView):
    """Persist only the explicitly selected items from a transient preview."""

    url = "/api/finanzplaner/excel/confirm"
    name = "api:finanzplaner:excel:confirm"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPBadRequest(text="Finanzplaner ist nicht eingerichtet.")
        try:
            payload = await request.json()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text="Die Bestätigung ist kein gültiges JSON.") from exc
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest(text="Die Bestätigung muss ein Objekt sein.")
        preview_id = payload.get("preview_id")
        if not isinstance(preview_id, str) or not preview_id:
            raise web.HTTPBadRequest(text="Eine gültige Vorschau-ID ist erforderlich.")
        preview = coordinator.pending_excel_previews.get(preview_id)
        if preview is None:
            raise web.HTTPNotFound(text="Die Excel-Vorschau wurde nicht gefunden.")
        try:
            selected_ids = payload.get("selected_ids")
            overrides = payload.get("overrides")
            items, skipped = confirm_suggestions(preview, selected_ids, overrides)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        import_id = uuid4().hex
        for item in items:
            item["import_id"] = import_id
        coordinator.store.data.setdefault("plan_items", []).extend(items)
        for item in items:
            ensure_catalog_entries(coordinator.store.data, item)
        coordinator.store.data.setdefault("imports", []).append(
            {
                "id": import_id,
                "format": "XLSX",
                "import_id": import_id,
                "accepted": len(items),
                "skipped": skipped,
                "source_sheets": sorted({item["source_sheet"] for item in items}),
                "warning_count": len(preview.warnings),
            }
        )
        await coordinator.store.async_save()
        await coordinator.async_refresh_data()
        coordinator.pending_excel_previews.pop(preview_id, None)
        return self.json(
            {
                "import_id": import_id,
                "accepted": len(items),
                "skipped": skipped,
            }
        )
