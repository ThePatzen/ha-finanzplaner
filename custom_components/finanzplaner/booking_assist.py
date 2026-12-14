"""Build closed-choice Assist requests without passing through user or bank text."""

from collections import Counter
from dataclasses import dataclass
import hashlib
import json

from .category_terms import _EXPENSES, _INCOME, _words
from .core import _materialize_rule_allocations, validate_rule_payload


# Only literal terms from this vocabulary may appear in an outgoing request.
# In particular a catalogue label, merchant or person name is never interpolated.
_VOCABULARY = {
    word: display for display in (
        "Haushalt Wohnen Wohnung Haus Betriebskosten Nebenkosten Einrichtung Garten Baumarkt "
        "Energie Solar Photovoltaik Wasser Abwasser Müll Entsorgung Heizung Strom Gas "
        "Hunde Hund Katze Katzen Haustier Haustiere Tierbedarf Tiernahrung Tierzubehör "
        "Fressnapf Zooplus Futterhaus Premium Select Kauartikel Leckerli Streu Tiergesundheit "
        "Drogerie Kosmetik Hygiene Pflege Gesundheit Medizin Arzt Zahnarzt Krankenhaus "
        "Mobilität Verkehr Auto Fahrzeug Kfz Werkstatt Reparatur Service Reifen Parken "
        "Parkgarage Maut Vignette ASFINAG Diesel Ladestation Ladesäule Bahn Zug Bus Taxi "
        "Fahrkarte Ticket Reise Reisen Urlaub Hotel Unterkunft Flug Freizeit Kultur Kino "
        "Freunde Familie Kinder Schule Bildung Bücher Sport Fitness Verein Mitgliedsbeitrag "
        "Musik Medien Unterhaltung Spiele Abo Abonnement Telefonie Telekommunikation Datenvolumen "
        "Software Hardware Technik Elektronik Computer Cloud Shopping Kleidung Schuhe Mode "
        "Lebensmittel Getränke Essen Bäckerei Kaffee Pizza Lieferung Versand Post Paket "
        "Supermarkt Gastronomie Nahrung Verpflegung Finanzen Kredit Darlehen Zinsen "
        "Rate Gebühren Steuer Steuern Abgaben Spende Spenden Sparen Rücklagen Versicherung "
        "Einnahmen Einkommen Ausgaben Sonstiges Rückzahlung Erstattung Vergütung Bonus "
        "Einspeisung Amazon Zalando IKEA MediaMarkt Bauhaus Hornbach"
    ).split() for word in _words(display)
}
for _names, _related in _EXPENSES + _INCOME:
    for _term in _names + _related:
        if len(_words(_term)) == 1:
            _VOCABULARY[_words(_term)[0]] = _term


def _safe_terms(text):
    return list(dict.fromkeys(_VOCABULARY[word] for word in _words(text) if word in _VOCABULARY))


@dataclass
class AssistRequest:
    summary: str
    choices: dict

    @property
    def revision(self):
        return hashlib.sha256(json.dumps([self.summary, self.choices], sort_keys=True).encode()).hexdigest()

    def prompt(self):
        return (
            "Klassifiziere eine Buchung ohne Werkzeuge oder Aktionen. Wähle eine passende "
            "Kategorie (K) oder eine gut belegte bisherige Aufteilung (A). Bei Unsicherheit "
            "antworte X. Antworte nur mit einem angebotenen Code, ohne Erklärung.\n"
            + self.summary
        )


class BookingChoices:
    """Translate local references into anonymous options for this analysis."""

    def __init__(self, refs):
        self.refs = refs
        categories = refs["catalogs"].get("categories", [])
        active = {entry["id"] for entry in categories if entry.get("id") and entry.get("active") is not False}
        self.labels = {}
        for entry in categories:
            if entry.get("id") not in active or (entry.get("parent_id") and entry["parent_id"] not in active):
                continue
            words = _safe_terms(entry.get("label") or "")
            if words:
                self.labels[entry["id"]] = " ".join(words[:4])
        counts = Counter(self.labels.values())
        self.categories = {key: label for key, label in self.labels.items() if counts[label] == 1}

    def _split(self, row, split):
        try:
            template = validate_rule_payload({"allocations": json.loads(split)}, partial=True, **self.refs)
        except ValueError:
            return None
        parts = template["allocations"]
        if len(parts) > 5 or any(part["category_id"] not in self.categories for part in parts):
            return None
        allocations = _materialize_rule_allocations(row.fields["amount"], parts)
        if not allocations:
            return None
        labels = []
        for part in parts:
            target = "Haushalt" if part["target"] == "household" else "Person"
            extras = [name for key, name in (("pet_id", "Tier"), ("area_id", "Bereich"),
                                               ("project_id", "Projekt")) if part.get(key)]
            labels.append(" ".join([f'{part["share_percent"]:g}%', target,
                                    self.categories[part["category_id"]], *extras]))
        return " + ".join(labels), allocations

    def prepare(self, row, neighbours):
        fields = row.fields
        direction = {"expense": "Ausgabe", "income": "Einnahme"}.get(fields["direction"])
        words = _safe_terms(f'{fields["counterparty"] or ""} {fields["purpose_contains"] or ""}')[:10]
        if not words or not direction or not self.categories:
            return None
        lines = [direction + " · " + ", ".join(words)]
        choices = {}
        for number, (key, label) in enumerate(list(self.categories.items())[:60], 1):
            code = f"K{number}"
            lines.append(f"{code} {label}")
            choices[code] = {"category_id": key}

        # Never let the agent choose between indistinguishable people or projects.
        patterns = {}
        for split, count in Counter(other.split for other in neighbours).most_common():
            option = self._split(row, split)
            if option:
                label, allocations = option
                patterns[label] = None if label in patterns else (count, allocations)
        for number, (label, pattern) in enumerate(patterns.items(), 1):
            if pattern and number <= 4:
                count, allocations = pattern
                code = f"A{number}"
                lines.append(f"{code} {label} ({count} ähnliche Buchungen)")
                choices[code] = {"allocations": allocations}
        return AssistRequest("\n".join(lines), choices)
