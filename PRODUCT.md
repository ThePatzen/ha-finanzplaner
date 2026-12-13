# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Python-basierte Home-Assistant-Custom-Integration mit einer nativen, in Home Assistant eingebetteten Finanzoberfläche. Die Integration wird über den Home Assistant Marketplace und auf älteren Installationen über HACS verteilt. Ein separates Frontend-Framework ist nicht festgelegt.

## Users

Mehrere Personen in einem gemeinsamen privaten Haushalt. Die Personen kommen aus den vorhandenen Home-Assistant-`person.*`-Entitäten. Ein Konto kann mehreren Personen gehören; einzelne Buchungen können einer Person, mehreren Personen oder dem gemeinsamen Haushalt zugeordnet werden.

## Product Purpose

Der Finanzplaner ersetzt die bisherige private Finanzplan-Excel-Datei. Er verbindet wiederkehrende Planung mit tatsächlichen Bankbuchungen und zeigt, wie Einnahmen, Ausgaben, Rücklagen und Sonderzahlungen den Haushalt beeinflussen.

Erfolg bedeutet, dass der Haushalt seine Excel-Planung vollständig abbilden, MT940- und CAMT.053-Dateien lokal importieren, Buchungen zuverlässig zuordnen und Planung sowie Ist-Werte gemeinsam auswerten kann.

## Positioning

Der Finanzplaner verbindet die strukturierte Planung wiederkehrender Zahlungen mit einem lokalen Home-Assistant-Workflow. Die Integration nutzt bestehende HA-Personen, unterstützt gemeinsame Konten und mehrstufige Buchungsaufteilungen und verarbeitet Bankdateien ohne Bankzugangsdaten oder externe Finanzplattform.

## Operating Context

Die Anwendung läuft in einer privaten Home-Assistant-Installation und wird über Marketplace oder HACS installiert und aktualisiert. Nutzer pflegen Planposten, Konten und bestätigte Buchungsaufteilungen in der Finanzansicht und laden exportierte Bankdateien bewusst zur Verarbeitung hoch.

Die bestehende Excel-Datei dient als fachliche Referenz und als Quelle für eine einmalige Migration. Sie enthält Einnahmen, Ausgaben, Rücklagen, Urlaubsgeld und projektbezogene Kostenverrechnung für EMX. Bereiche wie „Hunde“ und Projekte wie „PV-Anlage“ gehören zum fachlichen Modell.

## Capabilities and Constraints

Mit Version 0.3.1 geliefert:

- automatische lokale Kontoerkennung aus CAMT.053 und MT940
- Kontenpflege mit mehreren Home-Assistant-Personen oder `Haushalt` als Kontoinhaber
- klare Trennung von Kontoinhabern und fachlichen Buchungszielen
- eine oder mehrere bestätigungspflichtige, centgenaue Aufteilungen pro Buchung
- gemeinsame Aufteilungen mit `target="household"` und optional `area="Hunde"`

Mit Version 0.3.2 verbessert:

- Verwaltungsansichten nutzen die verfügbare Inhaltsbreite und richten Header-Aktionen am rechten Rand aus.
- Buttons mit SVG-Icons halten Icon und Beschriftung in allen Ansichten horizontal zusammen.

Zusätzlich enthalten:

- eigene Planposten-Verwaltung mit Einnahmen, Ausgaben und Rücklagen
- Betragshistorie je Planposten mit manuellem Stichtag oder Erkennung der ersten betrags- und richtungsgleichen Buchung
- bestätigter monatlicher Plan-Ist-Abgleich mit Teilzahlungen und internen Umbuchungen
- Zahlungskalender, Kontostände, 30-Tage-Liquiditätsvorschau, Sparziele, Jahresszenarien, Energie- und PV-Auswertung
- HA-Warnsignale für fällige Zahlungen und überschrittenes Ausgabenbudget
- wiederkehrende und einmalige Planungen mit Fälligkeit und Gültigkeitszeitraum
- authentifizierte Planposten-API mit reversibler Archivierung
- lokale Tierprofile mit stabilem Schlüssel, optionalem Tier-Typ und reversibler Archivierung
- optionale Tier-Snapshots in Planposten und Buchungsaufteilungen, unabhängig von `target`
- lokale Futterprofile mit Verpackungseinheit, erwarteten Kaufkosten, Verbrauchsintervall und Vorwarnfenster
- nächste Kaufprognose aus manuellem Intervall oder durchschnittlichem Abstand bestätigter Käufe
- bestätigte Futterkäufe verschieben das letzte Kaufdatum; erwartete Käufe werden einmalig in der Monatsprognose berücksichtigt
- Futter-Erinnerungsstatus als automationstauglicher Binary-Sensor und HA-Service zur Kaufbestätigung
- lokal verwaltete Stammdaten für Kategorien, Bereiche und Projekte mit stabilen IDs und historischen Namens-Snapshots
- Kategorien können optional genau eine Unterkategorie-Ebene besitzen, zum Beispiel „Shopping“ mit „Amazon“ und „Zalando“
- Regelverwaltung für Buchungsvorschläge mit aktiven und deaktivierten Regeln, Priorität und Aufteilungsvorlage
- Regelliste mit Checkbox-Auswahl einschließlich „Alle auswählen“, JSON-Export und ergänzendem JSON-Import
- Ausgewählte Regeln können nach Bestätigung dauerhaft gelöscht werden; der Import validiert atomar und erzeugt neue lokale IDs
- Die Regelübersicht gruppiert Regeln nach Konto; je Konto werden sie wie beim Matching nach absteigender Priorität und anschließend alphabetisch nach Regelname sortiert.
- Finanzplaner trimmt und normalisiert Konto-IDs und vergleicht sie anschließend exakt. Beim optionalen Zahlungsempfänger normalisiert Finanzplaner den Leerraum, prüft den Regelwert als enthaltenen Textabschnitt und ignoriert die Groß- und Kleinschreibung.
- Regelbedingungen lassen sich in UND- und ODER-Gruppen kombinieren. Dieselbe Bedingungsart kann mehrfach vorkommen. Jede Gruppe braucht mindestens eine Bedingung und jede Regel zählt pro Buchung höchstens einmal.
- automatische Übernahme nur bei einem eindeutigen, gültigen Treffer mit höchster Priorität; Regeln mit gleicher höchster Priorität bleiben ungeklärt
- Die Regelübersicht kennzeichnet aktive Regeln mit potenziell überschneidenden Bedingungen gleicher Priorität und nennt die Konfliktpartner.
- Regelübernahme beim Import und über einen expliziten erneuten Lauf aus der Prüfliste; kein automatisches Nachfassen beim bloßen Anzeigen einer Buchung
- nachvollziehbare Kennzeichnung der verwendeten Regel und ihres Treffergrunds bei automatisch übernommenen Buchungen
- Ansicht aller übernommenen Buchungen mit Rückgängig-Funktion, die die Buchung wieder in die Prüfliste verschiebt
- über Checkboxen auswählbare und dauerhaft löschbare Buchungen in der Prüfliste und der Ansicht übernommener Buchungen
- Duplikate werden als eigene Buchungen mit Status `duplicate` und Verweis auf die ursprüngliche Buchung gespeichert und in der Prüfliste filterbar angezeigt.
- Regelvorlage aus einer bestätigten Buchung über „Als Regel speichern“, mit dem vorhandenen Verwendungszweck als vorbefülltem Filter
- ungültige passende Regeln mit höchster Priorität halten die Buchung mit konkretem Prüfgrund ungeklärt; es erfolgt kein Rückgriff auf niedrigere Prioritäten
- aus bestätigten Buchungen vorbelegte Regeln lassen sich vor der ausdrücklichen Speicherung korrigieren; der Server validiert den bearbeiteten Entwurf
- Regelbedingungen unterstützen zusätzlich Richtung (`income`/`expense`), maskiertes Gegenkonto (`counterparty_account`) und eine inklusive Betragsspanne (`amount_min`/`amount_max`)
- die Buchungshistorie unterstützt Suche, Zeitraum, Status, Konto und Kategorie; die Importhistorie zeigt Dateiname, Format, Zeitpunkt, Buchungs- und Duplikatanzahl ohne Quelldateien und erlaubt das Löschen einzelner Historieneinträge ohne die importierten Buchungen oder Planposten zu verändern
- Prüfliste und Übernahmesicht verwenden die gleichen Buchungshistorie-Filter sowie blätterbare Seiten mit wählbarer, pro Home-Assistant-Benutzer gespeicherter Seitengröße einschließlich „Alle“
- Berichte unterstützen die Modi `month`, `year` und `cashflow`; `month` bleibt die Standardansicht
- fehlende Home-Assistant-Personenziele werden als „Person fehlt“ markiert und können über ein verfügbares Ersatzziel repariert werden

Weitere Produktfähigkeiten und Leitplanken:

- Unterstützung eines gemeinsamen Haushalts mit mehreren Personen
- Personenreferenzen aus Home-Assistant-`person.*`-Entitäten
- mehrere Kontoinhaber pro Bankkonto
- eine oder mehrere Aufteilungen pro Buchung
- gemeinsame Bereiche wie „Hunde“
- frei verwaltbare Kategorien und Projekte
- geplante Einnahmen, Ausgaben, Rücklagen und einmalige Sonderzahlungen
- Gehalt als Erwerbseinkommen
- PV-Erlöse und zugehörige Kosten im Projekt „PV-Anlage“
- manuelle Importe von MT940 und CAMT.053
- Duplikaterkennung, Importhistorie und Prüfliste
- Excel-Migration aus der bereitgestellten Vorlage
- Monats-, Jahres- und Cashflow-Auswertungen
- Kennzahlen als Home-Assistant-Sensoren
- Sensoren für Plan-/Ist-Restbetrag, geplante Einnahmen, Ausgaben und Rücklagen, Prognose, ungeklärten Betrag, Haushaltssaldo, nächste größere Zahlung, ungeklärte Buchungen und nächsten Futterkauf
- Installation und Updates über Marketplace ab Home Assistant 2026.11 oder über HACS auf älteren Installationen
- EUR als erste Währung
- lokale Verarbeitung ohne Bankzugangsdaten
- Nur eindeutige, gültige Regeltreffer mit höchster Priorität werden beim Import oder auf ausdrückliche Anforderung automatisch übernommen. Konflikte, ungültige Treffer und fehlende Treffer bleiben in der Prüfliste.
- Manuelle Zuordnungen werden ausdrücklich gespeichert; eine automatische oder manuelle Übernahme kann über die Ansicht „Übernommene Buchungen“ rückgängig gemacht werden.
- Regeländerungen und deaktivierte Regeln verändern bestehende bestätigte Buchungsaufteilungen nicht rückwirkend.
- Vollständige Kontoreferenzen bleiben im lokalen Speicher; Panel und normale API-Antworten zeigen Kontodaten nur maskiert. Ein ausdrücklich angeforderter Regel-Export enthält die vollständige Gegenkonto-Bedingung, damit der lokale JSON-Reimport verlustfrei bleibt.
- Die normalisierten Parserfelder bleiben für die Fachlogik erhalten; zusätzlich wird der vollständige buchungsbezogene MT940-/CAMT.053-Quellsatz lokal zur Prüfung aufbewahrt und in API sowie Panel maskiert dargestellt.
- CAMT.053-Buchungen führen Absender und Zahlungsempfänger getrennt; bei fehlenden MT940-Absenderdaten wird dies ausdrücklich als nicht vorhanden angezeigt.
- Wenn eine CAMT-Absender- oder Empfängerkontoreferenz einem konfigurierten Konto entspricht, zeigen Buchungen und Prüfliste die jeweilige Kontobezeichnung direkt neben Absender beziehungsweise Zahlungsempfänger; Buchungsdetails führen beide Konten weiterhin getrennt auf.
- Unveränderte Uploads von Bankdateien werden pro Datei lokal aufbewahrt und können aus Buchungen einzeln oder als ZIP exportiert werden; Excel-Originaldateien bleiben ausgeschlossen.
- keine direkte Open-Banking-Anbindung in der ersten Version
- keine automatische Überwachung eines Dateiordners in der ersten Version
- keine echten Finanzdaten im öffentlichen Repository

Die Begriffe „Planposten“, „Buchung“, „Aufteilung“, „Bereich“, „Kategorie“, „Projekt“, „Person“ und „Haushalt“ bilden die zentrale Fachsprache der Anwendung.

## Evidence on Hand

- Excel-Referenz: `template/Finanzplan Template.xlsx`
- Architekturentwurf: `docs/superpowers/specs/2026-09-14-ha-finanzplaner-design.md`
- GitHub-Repository: `ThePatzen/ha-finanzplaner`

Die Excel-Datei enthält private Finanzdaten und bleibt aus dem öffentlichen Repository ausgeschlossen. Es liegen noch keine anonymisierten Bankdateien, Screenshots, Markenassets, Nutzerinterviews oder Nutzungsmetriken vor.

## Product Principles

1. Planung und tatsächliche Buchungen bleiben getrennte, aber vergleichbare Daten.
2. Zahlungsquelle, Personenzuordnung und fachlicher Zweck bleiben unabhängig voneinander.
3. Der Haushalt kann eine Buchung nachvollziehbar auf mehrere Personen, Bereiche und Projekte aufteilen.
4. Die Anwendung verarbeitet Finanzdaten lokal und macht Importe sowie Korrekturen nachvollziehbar.
5. Die Bedienung fügt sich in Home Assistant ein und benötigt keine parallele Konten- oder Personenverwaltung.
