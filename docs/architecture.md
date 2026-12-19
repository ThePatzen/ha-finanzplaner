# Architektur

## 1. Runtime- und Distributionsgrenze

Finanzplaner ist eine Python-basierte Home-Assistant-Custom-Integration. Die
Verteilung erfolgt über Marketplace oder HACS. Die Integration persistiert Daten lokal in Home
Assistant und liefert ein natives eingebettetes Panel mit HTML, CSS und
clientseitigem JavaScript aus.

Die Integration benötigt `frontend` und `http`. Seit Home Assistant 2024.7
steht die asynchrone Registrierung der Panel-Dateien zur Verfügung. Die
HTTP-Views und der versionsgebundene statische Pfad bleiben während der
Laufzeit von Home Assistant registriert. Panel, Service und Coordinator
gehören zum Konfigurationseintrag. Beim erfolgreichen Entladen werden sie
entfernt und beim Neuladen neu angelegt. Nach einem Paketupdate ist ein
Neustart erforderlich, damit die neue Version geladen wird.

Bei zusätzlichen Freigaben synchronisiert `sidebar.py` den Finanzplaner-Eintrag
über den internen `UserStore` des HA-Frontends. Die Integration passt nur
`sidebar.hiddenPanels` an und markiert automatisch ausgeblendete Einträge mit
`finanzplaner_auto_hidden`. Speichert ein Benutzer seine Seitenleiste selbst,
gilt die neue persönliche Auswahl. Ältere Frontends mit rein lokaler
Seitenleiste nutzen weiterhin den globalen Admin-Filter. Die Zugriffskontrolle
in `access.py` ist unabhängig von der Seitenleiste.

## 2. Verzeichnisübersicht

- `custom_components/finanzplaner/`: Integration, Backend, API, Speicher, Importe, Sensoren und Services
- `custom_components/finanzplaner/frontend/`: statische Panel-Oberfläche, Helfer und Frontend-Tests
- `tests/`: Python-Tests
- `docs/`: Projektwissen sowie Pläne und Designspezifikationen
- `assets/`: visuelle und Distributions-Assets
- `template/`: Excel-Referenzvorlage mit privaten Referenzdaten

## 3. Backend-Datenfluss

Der Laufzeitfluss führt vom Config Flow über den Coordinator zu Storage und
Core. Daraus werden authentifizierte HTTP-Views sowie Sensoren und Services
bedient.

### Lokale Regelvorschläge

`smart_rules.py` ermittelt aus manuellen Bestätigungen Vorschläge und
Aufteilungsentwürfe. `rule_learning.py` trainiert bei ausreichenden Beispielen
ein kleines Netz auf Paaren von Buchungen. Sein Ähnlichkeitswert dient der
Sortierung und der Auswahl ähnlicher Buchungen für neue Gegenparteien.
`training_count` zählt manuelle Beispiele ohne Regeltreffer einschließlich
gespeicherter Assist-Entwürfe. `rule_training_count` zählt separat die
bis zu drei jüngsten verwertbaren Buchungen je aktiver Regel. Dazu prüft
`rule_suggestion` die aktuell passende Regelmenge auf Priorität, Konflikte
und Referenzen. Die kanonische Aufteilung muss übereinstimmen, bei
automatischer Zuordnung auch die ursprüngliche Regel-ID. Die so begrenzten
Trainingsbeispiele liefern keine Stimmen im `NeighbourIndex`.

`predictions.py` wertet davon getrennt manuelle und aktuell verifizierte
regelbasierte Zuordnungen aus. Händler und Textmuster werden nach Konto
und Richtung gruppiert. Gespeicherte Entscheidungen erhöhen das Gewicht
der tatsächlichen Kategorie. Korrekturen und Ablehnungen liefern negative
Beispiele. Die zeitliche Erkennung verlangt zwei frühere Zahlungen mit
höchstens fünf Prozent Betragsabweichung. Für einen konkreten Erstattungsbezug
muss genau ein passender Einkauf innerhalb von 120 Tagen vorliegen.

Die Buchungsliste liefert `prediction_options` und `prediction_stats`.
Angebote sind über eine serverseitige Kennung an die jeweilige Buchung
gebunden. `prediction_token` beim Speichern der Aufteilung hinterlegt
die erwartete Kategorie oder einen Fingerabdruck der Aufteilung unter
`prediction_feedback`. Die Auswertung vergleicht die aktuelle Zuordnung
mit dieser Erwartung. `POST /api/finanzplaner/bookings/{booking_id}/prediction`
verarbeitet `reject` oder `transfer`. Letzteres prüft das Paar erneut und
nutzt die Validierung der Planung vor der gemeinsamen Übernahme. Nur mit
`transfer_from_review` markierte leere Seiten werden beim Lösen wieder offen.

Für offene Buchungen ohne Regelvorschlag durchsucht `NeighbourIndex` pro Konto
und Richtung je Suchwort bis zu 64 aktuelle manuelle Beispiele. Die Rangfolge
kombiniert die Wortüberschneidung in Gegenpartei und Verwendungszweck mit dem
Netzwert oder ersatzweise dem Betragsverhältnis. Bis zu zwölf nahe Treffer
stimmen über die Aufteilung ab. Bei unterschiedlichen Aufteilungen kann eine
gemeinsame Kategorie allein vorgeschlagen werden. Die Trefferquote bezieht
sich auf die Vergleichsgruppe. `smart_suggestion` mit `source="similarity"`
enthält Trefferzahlen sowie entweder `allocations` oder nur `category_id`.
Der Vergleich liefert ausschließlich Entwürfe für die Prüfliste.

`category_terms.py` vergleicht vollständige Wörter und Wortfolgen aus den
normalisierten Feldern mit aktiven Kategorienamen und einem richtungsabhängigen
Wortschatz. Bei einem eindeutigen Treffer ohne widersprechende Vergleichsbuchung
kann `smart_suggestion` mit `source="keyword"` auch ohne Trainingsdaten eine
`category_id` liefern. Als Begründung dienen der Feldname und ein Begriff
aus dem Katalog oder der Wortliste. Die Prüfliste zeigt dafür keine Trefferquote.

`http.py` führt die Analyse im Executor aus und teilt das Ergebnis zwischen
Prüfliste und Regelansicht. Eine Änderung der Speicherversion im Arbeitsspeicher
oder der verfügbaren HA-Personen macht den Zwischenspeicher ungültig.
`GET /api/finanzplaner/rules/suggestions` liefert die Vorschauen, `POST`
übernimmt, verwirft oder vergleicht eine Variante bzw. setzt Ablehnungen zurück.
Der optionale Aufruf von `conversation.process` nutzt den Benutzerkontext.
Agententext erscheint ausschließlich als Text im zugriffsgeschützten Protokoll.

### Assist in der Buchungsprüfung

Die Optionen `rule_agent` und `booking_assist_mode` steuern die Erweiterung.
`booking_assist.py` bildet erkannte Begriffe, Kürzel und Wortendungen auf
einen festen Wortschatz ab. Die lokale Analyse ergänzt validierte historische
Aufteilungen. Die Buchungsliste liefert eine Vorschau unter `assist_request`
auch neben einem lokalen Vorschlag oder erklärt mit `assist_reason`, warum
keine Anfrage möglich ist. Bei `needs_topic` ist ein ausdrücklich bestätigtes
Stichwort aus `assist_topics` oder eine Namensfreigabe erforderlich.
Die Vorschauversion umfasst auch die zulässigen Namen. Bei der Einzelanfrage
übermittelt das Panel in `name_fields` ausgewählte Rollen wie `sender`,
`recipient` oder `merchant`. Bei aktiver Option `booking_assist_web` kann
das Panel mit `automatic_web` die serverseitig bestimmte Gegenpartei anfragen.
Die geprüfte Vorschau liefert alle Werte. Bei Websuche verlangt der Server
eine JSON-Antwort mit `code` und `suchen`. Ein Vorschlag erfordert mindestens eine vom Agenten gemeldete
Suche. Die Begriffe müssen genau zu den freigegebenen Namen passen.
Bis zu zwei weitere angebotene Kategoriecodes sind in `alternativen`
zulässig. Erläuterungen aus `gruende` erscheinen nur als maskierter Text.

Im Modus `manual` bestätigt der Benutzer den Versand. Bei `automatic`
fragt das Panel nacheinander geeignete Buchungen der aktuellen Seite ohne
lokalen Vorschlag ab. Für die explizite Sammelprüfung liefert
`GET /api/finanzplaner/bookings?assist_queue=1` unabhängig von Filtern und
Seitengröße nur IDs, Vorschauversionen, gegebenenfalls die Suchrolle, Einstellungen und Zähler je
Ausschlussgrund. Die Sammelprüfung umfasst auch Zweitmeinungen. Kein GET
ruft den Agenten auf. Nach Bestätigung sendet das Panel einzelne Anfragen
bis zum Abschluss, Abbruch, Verlassen der Prüfliste oder ersten Fehler.

`POST /api/finanzplaner/bookings/{booking_id}/assist` prüft Modus, Agent,
Vorschauversion, Stichwort und erforderliche Bestätigung. Der Server erstellt
die Anfrage selbst und ordnet den Antwortcode einer lokalen Kategorie, einer
früheren Aufteilung oder der manuellen Prüfung zu. Die letzten 500 Antworten
im automatischen Modus bleiben pro Coordinator im Arbeitsspeicher. Anfragen
mit Namen umgehen diesen Cache. Bei automatischer Suche können identische
Anfragen anhand des Agenten, des Prompts und der lokalen Auswahl bis zu
30 Tage lang eine gültige Kategorieantwort aus dem Protokoll verwenden.
Das Panel hält Ergebnisse pro Buchung,
Modus, Agent und Vorschauversion über Seitenwechsel hinweg vor. Erst das Speichern im Aufteilungsdialog ändert die Buchung.

`GET /api/finanzplaner/assist-log` liest die letzten 200 Anfragen aus dem
separaten privaten HA-Store `finanzplaner.assist_log` (Version 1). Ohne
vorhandenes Protokoll beginnt die Liste leer. Der Store enthält Zeit, Agent,
Anfrageart, Prompt, Antwort bis 4.000 Zeichen, Status und gegebenenfalls
Auswahl sowie gemeldete Suchen. Der Schreibzugriff ist serialisiert und
ändert die Revision der Finanzdaten nicht. Bei Schreibfehlern zeigt das
Panel eine Warnung. Der Agent wird dafür kein zweites Mal aufgerufen.

## 4. Import-Datenfluss

Hochgeladene MT940-, CAMT.053- oder Excel-Daten werden geparst und als
Vorschau aufbereitet. Danach werden sie validiert und entweder persistiert oder
ohne Mutation des bestehenden Speichers abgelehnt.

## 5. Frontend-Datenfluss

Das Panel stellt authentifizierte Home-Assistant-Anfragen. Die Antworten und
Benutzeraktionen werden im Panel-State verarbeitet, durch die Helfer in
`panel-utils.mjs` unterstützt und in natives Markup gerendert.

## 6. Risikoreiche Dateien und Verantwortlichkeiten

- `custom_components/finanzplaner/core.py`: fachliche Kernlogik und zentrale Geschäftsabläufe
- `custom_components/finanzplaner/planning.py`: Zahlungsabgleich, Liquidität, Sparziele, Szenarien, Energie und Warnungen
- `custom_components/finanzplaner/frontend/planning-ui.mjs`: Planungsansichten und Betragshistorie
- `custom_components/finanzplaner/storage.py`: lokales Persistenzmodell, Laden, Speichern und Migrationen
- `custom_components/finanzplaner/http.py`: authentifizierte HTTP-Views und API-Grenzen
- `custom_components/finanzplaner/coordinator.py`: Aktualisierung und Bereitstellung des Integrationszustands
- `custom_components/finanzplaner/frontend/panel.js`: Panel-State, Ereignisse, Ansichten und API-Nutzung
- `custom_components/finanzplaner/frontend/panel-utils.mjs`: testbare Frontend-Helfer für Formatierung und Zustandslogik

## 7. Reihenfolge der maßgeblichen Quellen

Bei widersprüchlichen oder unklaren Informationen gilt diese Reihenfolge:

1. `PRODUCT.md`
2. `README.md`
3. `CHANGELOG.md`
4. dieses Architektur-Dokument
5. fokussierte Quellen und Tests

Implementierungskörper und private Beispiele gehören nicht in dieses
Dokument.
