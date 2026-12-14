"""Local, explainable category hints for the manual booking review."""

from collections import defaultdict
import re
import unicodedata


# Catalogue names on the left also serve as search terms. The right side
# contains related booking terms, never new categories to create.
_EXPENSES = (
    (("Kraftstoff", "Tanken", "Treibstoff", "Sprit"), ("Diesel", "Benzin", "Tankstelle", "Super 95")),
    (("Lebensmittel", "Supermarkt"), ("Billa", "Interspar", "Eurospar", "Lidl", "Penny Markt", "Hofer KG")),
    (("Restaurant", "Gastronomie", "Essen gehen"), ("Gasthaus", "Pizzeria", "Wirtshaus")),
    (("Miete", "Wohnungsmiete"), ("Mietzins", "Monatsmiete", "Mietzahlung")),
    (("Strom", "Stromkosten", "Elektrizität"), ("Stromrechnung", "Stromabschlag", "Stromlieferung")),
    (("Heizung", "Heizkosten"), ("Fernwärme", "Heizöl", "Gasrechnung")),
    (("Internet", "Breitband"), ("Glasfaser", "Internetanschluss")),
    (("Mobilfunk", "Handy", "Telefon"), ("Handyrechnung", "Mobilfunkrechnung", "Handytarif")),
    (("Versicherung", "Versicherungen"), ("Versicherungsprämie", "Polizzennummer", "Haftpflicht")),
    (("Apotheke", "Medikamente", "Arzneimittel"), ("Apothekenrechnung",)),
    (("Tierarzt", "Tierarztkosten"), ("Tierärztin", "Tierklinik", "Tierarztpraxis", "Tierarztrechnung")),
    (("Tierfutter", "Futter"), ("Hundefutter", "Katzenfutter", "Trockenfutter", "Nassfutter")),
    (("Öffis", "Öffentlicher Verkehr", "ÖPNV"), ("ÖBB", "Klimaticket", "Wiener Linien")),
    (("Bankgebühren", "Kontoführung"), ("Kontoführungsentgelt", "Kontoführungsgebühr")),
    (("Streaming",), ("Netflix", "Spotify", "Disney Plus")),
)
_INCOME = (
    (("Gehalt", "Lohn", "Erwerbseinkommen"), ("Lohnzahlung", "Gehaltszahlung", "Monatsgehalt")),
    (("Pension", "Rente"), ("Pensionszahlung", "Rentenzahlung")),
    (("Familienbeihilfe", "Kindergeld"), ("Kinderabsetzbetrag",)),
    (("PV-Erlöse", "Einspeisevergütung"), ("Stromeinspeisung", "Einspeisegutschrift")),
)


def _words(text):
    # Keep digits inside tokens so reference numbers cannot turn into words.
    text = unicodedata.normalize("NFC", text or "").casefold()
    text = text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    return tuple(re.findall(r"[^\W_]+", text))


class CategoryTerms:
    """Match complete phrases against active IDs, independently of training."""

    def __init__(self, categories, ignored):
        self.parents = {entry["id"]: entry.get("parent_id") for entry in categories
                        if entry.get("id") and entry.get("active") is not False}
        self.index = defaultdict(list)
        ignored_words = {_words(word) for word in ignored}
        topics = {}
        for direction, groups in (("expense", _EXPENSES), ("income", _INCOME)):
            for names, related in groups:
                for name in names:
                    topics[_words(name)] = (direction, names + related)

        for entry in categories:
            key = entry.get("id")
            parent = self.parents.get(key)
            if key not in self.parents or (parent and parent not in self.parents):
                continue
            label = (entry.get("label") or "").strip()
            words = _words(label)
            if not words or words in ignored_words:
                continue
            if words in topics:
                direction, terms = topics[words]
            elif any(len(word) >= 4 and word.isalpha() and (word,) not in ignored_words for word in words):
                direction, terms = None, (label,)
            else:
                continue
            for term in terms:
                phrase = _words(term)
                self.index[phrase[0]].append((phrase, direction, key, term))

    def match(self, fields):
        matches = {}
        for field, column in (("purpose", "purpose_contains"), ("counterparty", "counterparty")):
            words = _words(fields[column])
            for i, word in enumerate(words):
                for phrase, direction, key, term in self.index.get(word, ()):
                    if direction and direction != fields["direction"]:
                        continue
                    if words[i:i + len(phrase)] == phrase:
                        # Return controlled vocabulary or a catalogue label only.
                        matches.setdefault(key, {"source": "keyword", "category_id": key,
                                                 "field": field, "term": term})
        # A specific child explains a parent hit. Unrelated hits remain ambiguous.
        unique = matches.keys() - {self.parents[key] for key in matches}
        return matches[unique.pop()] if len(unique) == 1 else None
