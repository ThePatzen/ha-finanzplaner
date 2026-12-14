# Fachliche und technische Invarianten

## 1. Datenschutz

Vollständige IBANs und rohe Bankdaten bleiben lokal. API, Oberfläche, Logs und
öffentliche Dateien verwenden maskierte Kontodaten. Relevante Grenzen liegen
in `custom_components/finanzplaner/http.py`, `core.py` und den fokussierten
Payload- und Importtests, insbesondere `tests/test_account_payloads.py` und
`tests/test_account_import.py`.

Für Finanzdaten gelten die Berechtigungen aus `access.py`. Alle Finanz-Views
erben von `FinanzplanerView`. Administratoren und zusätzlich per HA-Benutzer-ID
freigegebene Benutzer dürfen auf die Daten zugreifen. Die Freigaben liegen in
den Optionen des Konfigurationseintrags und gelten unabhängig von `person.*`.
Aktionen mit Benutzerkontext prüfen dieselbe Freigabe. Sensoren bleiben
zugänglich und erhalten keine zusätzlichen Finanzdetails.

## 2. Persistenz

Schemaänderungen erfordern eine Migration und Regressionstestabdeckung. Beim
Wechsel auf Version 3 behalten bestehende Kontoverknüpfungen, IDs und
Snapshots ihre Bedeutung. Bestehende Planbeträge erhalten einen ersten
Eintrag ohne Stichtag. Neue Beträge gelten ab ihrem jeweiligen Stichtag.
Version 4 übernimmt die bisherigen Regelfelder als UND-Gruppe. Regel-IDs,
Aufteilungen und historische Zuordnungen bleiben erhalten. Version 5 ergänzt
`dismissed_rule_suggestions` mit SHA-256-Schlüsseln der abgelehnten Muster.
Modellgewichte und Vorschauen werden nicht dauerhaft gespeichert. Direkte
Änderungen an Home-Assistant-`.storage`-Dateien sind verboten. Maßgebliche
Stellen sind `storage.py`, `core.py` und `tests/test_accounts_and_migration.py`.

## 3. Kontosemantik

Kontoinhaber beschreiben Zahlungsquellen und sind nicht automatisch
Buchungsziele. Diese Trennung wird in `core.py`, `http.py` und
`tests/test_allocation_payloads.py` abgesichert.

## 4. Zuordnungssemantik

Ziele, Bereiche, Kategorien, Projekte und Tiere bleiben getrennt. Positive
Cent-Zuordnungen müssen exakt dem absoluten Buchungsbetrag entsprechen. Die
fachliche Kernlogik liegt in `core.py`; relevante Regressionen stehen in
`tests/test_allocation_payloads.py` und `tests/test_finanzplaner_core.py`.

## 5. Importsicherheit

Abgelehnte Importe verändern den Speicher nicht. Doppelte Importe bleiben
prüfbar und erzeugen keine zweite übernommene Buchung. Relevante Einstiegspunkte
sind die Importer unter `custom_components/finanzplaner/importers/`,
`storage.py` und `tests/test_account_import.py`.

## 6. Regelsemantik

Eine Regel hat eine nicht leere Bedingungsgruppe. UND verlangt alle Einträge,
ODER mindestens einen. Gruppen können bis zu acht Ebenen tief verschachtelt
sein. Auch mehrere zutreffende Alternativen ergeben nur einen Treffer pro Regel.
Maßgeblich für tatsächliche Konflikte ist die Auswertung der gesamten Regel
an der Buchung. Die Vorabprüfung möglicher Überschneidungen in der Regelliste
ist ein Hinweis und begrenzt die kombinatorische Suche auf 64 Varianten je Regel.

Nur gültige, eindeutige Treffer mit höchster Priorität dürfen automatisch
übernommen werden. Konflikte bleiben zur Prüfung offen. Die Regeln liegen in
`core.py` und `http.py`; fokussierte Abdeckung bieten `tests/test_rules.py` und
`tests/test_rule_payloads.py`.

Intelligente Vorschläge verwenden nur manuelle Bestätigungen ohne bestehende
Regeltreffer. Sie laufen getrennt vom automatischen Import. Der Lernalgorithmus
darf weder Buchungen bestätigen noch Regelkonflikte auflösen. Eine direkte
Regelübernahme prüft die Vorschauversion und die aktuellen Referenzen erneut.
Der optionale Assist-Regelvergleich überträgt ausschließlich Feldarten und Anzahlen.
Als Antwort gelten nur die angebotenen Varianten oder die manuelle Prüfung.

Die Assist-Buchungserkennung ist standardmäßig deaktiviert. Nur der Server
erstellt die Auswahl aus fest vorgegebenen Begriffen und gültigen lokalen
Referenzen. Der Agent erhält keine freien Bank- oder Katalogtexte. Er kann
nur zwischen angebotenen Codes wählen. Die Auflösung auf Personen und Beträge
erfolgt lokal. Eine Antwort ist immer ein Entwurf. Bestehende Regeln,
Konflikte und lokal abgelehnte Muster dürfen nicht umgangen werden.

## 7. Planung

Nur übernommene externe Buchungen zählen zum Haushalts-Ist. Ungeklärte
Beträge werden je Monat absolut summiert. Duplikate bleiben separat prüfbar.
Eine Bestätigung reduziert nur die offene Zahlung im Buchungsmonat, niemals
den wiederkehrenden Planbetrag. Eine Umbuchung braucht zwei unterschiedliche
Konten und betragsgleiche Gegenbuchungen. Ihre Wirkung auf beide Kontostände
bleibt erhalten. Die Erkennung des ersten Buchungsdatums ist rein lesend.

## 8. Releasesemantik

Version, `CHANGELOG.md` und Git-Tag bewegen sich nur nach ausdrücklicher
Releasefreigabe gemeinsam. Die genaue Reihenfolge steht in
`docs/workflows/release.md`; Versionsdaten liegen in
`custom_components/finanzplaner/manifest.json`.

Diese Invarianten nennen Quellen und fokussierte Testmodule, reproduzieren aber
keine privaten Werte.
