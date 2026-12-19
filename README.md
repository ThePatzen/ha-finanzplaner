# Finanzplaner für Home Assistant

Plane Einnahmen, Ausgaben und Rücklagen für deinen Haushalt. Vergleiche die
Planung mit importierten Buchungen und sieh, welche Zahlungen als Nächstes
fällig sind. Finanzplaner läuft lokal in Home Assistant und braucht keinen
Onlinebanking-Zugang.

[Installation](#installation) · [Plan-Ist-Abgleich](#beträge-abgleich-und-prognosen) · [Bankimport](#konten-und-bankimport) · [Automationen](#warnungen-in-home-assistant) · [Änderungen in 0.29.0](CHANGELOG.md)

![Finanzplaner – gemeinsamer Haushaltsüberblick](assets/finanzplaner-hacs.png)

## Installation

Du brauchst ein Administratorkonto und mindestens **Home Assistant 2024.7.0**.
Für den laufenden Betrieb empfehlen wir eine aktuelle stabile Version.
Finanzplaner ist eine Community-Integration. Du kannst sie direkt aus diesem
Repository installieren.

### Home Assistant ab 2026.11

[![Repository im Marketplace öffnen](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=ThePatzen&repository=ha-finanzplaner&category=integration)

1. Öffne **Einstellungen → Marketplace**. Bestätige beim ersten Aufruf den
   Hinweis zu Community-Inhalten. Verbinde GitHub, wenn du dazu aufgefordert wirst.
2. Wähle **Über Link hinzufügen** und gib `https://github.com/ThePatzen/ha-finanzplaner`
   ein. Falls nach dem Typ gefragt wird, wähle **Integration**.
3. Öffne **Finanzplaner** und wähle **Installieren**. Starte Home Assistant
   neu, wenn es dich dazu auffordert. Fahre mit der Einrichtung fort.

Weitere Hinweise findest du in der [Marketplace-Anleitung](https://www.home-assistant.io/integrations/marketplace/).

### Ältere Installationen mit HACS

[![Repository in HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ThePatzen&repository=ha-finanzplaner&category=integration)

Öffne in HACS das Drei-Punkte-Menü und wähle **Benutzerdefinierte Repositorys**.
Füge `https://github.com/ThePatzen/ha-finanzplaner` als **Integration** hinzu,
lade **Finanzplaner** herunter und starte Home Assistant neu.

### Haushalt einrichten

[![Finanzplaner einrichten](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=finanzplaner)

Falls der Dialog noch nicht offen ist, wähle **Einstellungen → Geräte & Dienste →
Integration hinzufügen → Finanzplaner**. Vergib einen Haushaltsnamen.
Pro Home-Assistant-Instanz ist ein gemeinsamer Haushalt möglich.

Öffne **Finanzplaner** in der Seitenleiste. Die leere Übersicht zeigt
gekennzeichnete Demo-Daten. Lege unter **Planen** den ersten Planposten an
oder lade unter **Buchungen prüfen** eine MT940- oder CAMT.053-Datei hoch.
Personen übernimmt Finanzplaner aus Home Assistant (`person.*`).

### Zugriff und Datenschutz

**Standardmäßig können nur Home-Assistant-Administratoren den Finanzplaner
öffnen.** Bestehende Freigaben bleiben beim Update erhalten.
Unter **Einstellungen → Geräte &
Dienste → Finanzplaner → Konfigurieren** kannst du weitere Benutzer auswählen.
Speichere eine leere Auswahl, um alle zusätzlichen Freigaben zu entfernen.
Änderungen gelten ab der nächsten Anfrage, ohne Neustart.

Freigegebene Benutzer können alle gemeinsamen Finanzdaten ansehen, bearbeiten
und exportieren. Die Freigabe gilt für das Panel, die API und die Aktion zum
Bestätigen eines Futterkaufs. Automationen ohne Benutzerkontext laufen weiter.

Auf HA-Versionen mit kontobasierter Seitenleiste (getestet mit 2026.12.2)
blendet der Finanzplaner seinen Menüpunkt für Benutzer ohne Freigabe aus.
Er erscheint bei einer Freigabe wieder, sofern du ihn nicht selbst ausgeblendet
hast. Andere Menüpunkte und ihre Reihenfolge bleiben erhalten.

Wer die Seitenleiste selbst bearbeitet, kann den Eintrag wieder einblenden.
Auch wenn der Finanzplaner als Standardansicht festgelegt ist oder HA die
Seitenleiste nur im Browser speichert (z. B. 2024.7.0), kann der Eintrag
sichtbar bleiben. Ohne Berechtigung bleibt der Zugriff gesperrt.

**Die Sensoren bleiben für alle angemeldeten Benutzer sichtbar.** Dazu gehören
auch Geldbeträge und Warnungen. Die Zuordnung von Personen zu Konten oder
Buchungen hat keinen Einfluss auf die Freigabe.

Bankdateien bleiben im lokalen Speicher von Home Assistant und lassen sich
über ausgewählte Buchungen im Original exportieren. Behandle diese Exporte,
Regeldateien und Backups vertraulich. Teile bei [Fehlerberichten](https://github.com/ThePatzen/ha-finanzplaner/issues)
nur anonymisierte Beispiele. Die Excel-Originaldatei wird nach der Vorschau
nicht gespeichert.

### Aktualisieren und entfernen

- **Update** – Erstelle zuerst ein Backup. Installiere die neue Version über
  Marketplace oder HACS und starte Home Assistant neu. Der lokale Speicher
  wird automatisch auf Version 6 aktualisiert. Bestehende Regeln, Aufteilungen
  und Kontoverknüpfungen bleiben erhalten.
- **Entfernen** – Lösche zuerst den Eintrag unter **Einstellungen → Geräte &
  Dienste → Finanzplaner**. Deinstalliere danach das Paket über Marketplace
  oder HACS und starte Home Assistant neu. Die lokal gespeicherten
  Haushaltsdaten bleiben dabei erhalten.

## Planposten verwalten

Über `Planposten` lassen sich neue Einnahmen, Ausgaben und Rücklagen direkt im Finanzplaner anlegen. Ein Planposten kann monatlich, in längeren Abständen oder einmalig gelten und optional einen Fälligkeitstag, ein Datum sowie einen Gültigkeitszeitraum erhalten. Kategorien, Bereiche und Projekte werden über `Stammdaten` gepflegt; Planposten speichern deren stabile ID und zusätzlich den damaligen Namen als Snapshot. Ein Planungsziel (`Haushalt` oder eine vorhandene Home-Assistant-`person.*`-Entität) bleibt davon getrennt.

Archivieren deaktiviert einen Planposten nur; der Eintrag bleibt erhalten und kann über den Aktiv-Schalter wieder eingeschaltet werden. Beträge werden als positive Eurobeträge gespeichert, die Richtung bestimmt ihre Wirkung in der Übersicht.

## Beträge, Abgleich und Prognosen

Unter **Planen → Planposten öffnen** kannst du für einen Planposten mehrere
Beträge hinterlegen. Jeder Betrag gilt ab seinem Datum bis zur nächsten
Änderung. Ein leerer erster Stichtag steht für den Beginn des Planpostens.
Für eine Zahlung gilt der Betrag am Fälligkeitstag. Ohne festgelegten Termin
oder Startdatum gilt die letzte Änderung des Monats. Bei wiederkehrenden
Zahlungen am 31. zählt in kürzeren Monaten der letzte Kalendertag.

Mit **Gültig von erkennen** sucht Finanzplaner die chronologisch erste
importierte Buchung mit genau diesem Centbetrag und derselben Zahlungsrichtung.
Er durchsucht alle Konten einschließlich ungeklärter Buchungen und überspringt
Duplikate und bestätigte Umbuchungen. Der Zahlungspartner dient zur Kontrolle.
Auch ein anderer Empfänger kann denselben Betrag haben. Prüfe deshalb den
Treffer, passe bei Bedarf das Datum an und speichere den Planposten.
Die Erkennung selbst verknüpft keine Buchung.

**Planen → Abgleich** zeigt die Zahlungen des gewählten Monats. Bei eindeutig
passendem Restbetrag in derselben Richtung erscheint ein Vorschlag. Erst die
Bestätigung verknüpft eine übernommene Buchung mit einem Planposten im
Buchungsmonat. Eine Buchung kann genau eine Zahlung bedienen, eine Zahlung
kann mehrere Teilzahlungen haben. „Auch bei kleinerem Betrag abschließen“
markiert einen abweichenden Betrag als endgültig. Verknüpfungen kannst du
wieder lösen. Die Prognose enthält das bestätigte Ist und offene Restbeträge.
Eine bereits gebuchte Zahlung bleibt bis zur Verknüpfung im Plan offen.

- Bestätigte interne Umbuchungen verbinden zwei übernommene Buchungen mit
  gleichem Betrag und entgegengesetztem Vorzeichen auf verschiedenen Konten.
  Beide Seiten bleiben im jeweiligen Kontostand, im Haushaltsergebnis
  entfallen sie. Beim Löschen oder Zurücksetzen einer Seite löst sich das Paar.
- **Kalender** zeigt pro Monat die Termine und den Zahlungsstatus einschließlich
  Teilzahlungen, Abweichungen, überfälliger Beträge und Futterprognosen.
- **Liquidität** rechnet ab dem eingetragenen Tagesendstand je aktivem Konto
  mit allen späteren Buchungen bis heute außer Duplikaten. Für die gemeinsame
  Vorschau müssen alle aktiven Konten einen Stichtag haben. Sie umfasst heutige
  und in den nächsten 30 Tagen fällige offene Zahlungen sowie überfällige
  Beträge des aktuellen Monats. Termine ohne Datum fehlen in der Vorschau.
  Für verlässliche Werte müssen die Kontoauszüge aktuell und Zahlungen
  abgeglichen sein.
- **Sparziele** verwenden pro Rücklagenposten einen Anfangsstand und ein
  Ziel. Der Fortschritt berücksichtigt nach dem Stichtag verknüpfte
  Rücklagenzahlungen bis heute.
- **Jahresplanung** vergleicht die fälligen Planbeträge mit unabhängigen
  Szenarien. Ein Szenario addiert eine monatliche Änderung im gewählten
  Zeitraum desselben Jahres. Für eine Anschaffung wähle denselben Anfangs-
  und Endmonat und einen negativen Betrag.
- **Energie** erkennt Strom- und PV-Bezeichnungen in Kategorien, Bereichen
  und Projekten. Jede Aufteilung zählt einmal. PV hat Vorrang. Der
  Jahreswert zeigt den Saldo aus gebuchten Erlösen und Kosten.

## Warnungen in Home Assistant

Der Binary-Sensor **Zahlung fällig** meldet offene Ausgaben und Rücklagen
mit Termin bis einschließlich heute plus sieben Tage, einschließlich
überfälliger Posten des aktuellen Monats. **Ausgabenbudget überschritten**
meldet bestätigte Ausgaben über dem positiven Monatsbudget für Ausgaben.
Verknüpfte Rücklagen zählen dabei separat.

[![Vorlage in Home Assistant importieren](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FThePatzen%2Fha-finanzplaner%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Ffinanzplaner%2Fwarnung.yaml)

Die [Automationsvorlage](blueprints/automation/finanzplaner/warnung.yaml)
wird separat importiert. Erstelle für jedes Warnsignal eine eigene Automation. Wähle eine Aktion und
eine Uhrzeit. Die Automation reagiert beim Wechsel von aus auf ein und
wiederholt die Aktion täglich, solange das Signal aktiv ist. Die Integration
selbst verschickt keine Nachrichten.

## Tiere zuordnen

Über `Tiere` lassen sich lokale Profile wie `Fio` mit einem optionalen Tier-Typ
anlegen, bearbeiten und archivieren. Ein Tier ist keine Home-Assistant-Person.
Planposten und Buchungsaufteilungen können die stabile `pet_id` zusätzlich zum
unabhängigen Ziel `Haushalt` oder einer Person speichern. Der damalige Tiername
und Tier-Typ bleiben als Snapshot erhalten, auch wenn das Profil später
archiviert wird. Verbrauchsintervalle und automatische Futterprognosen folgen
in der Ansicht `Futter`. Ein manuelles Intervall bleibt gegenüber dem
Durchschnitt bestätigter Käufe führend. Mit `Kauf heute bestätigen` wird die
Historie fortgeschrieben und der nächste voraussichtliche Kauf neu berechnet;
der erwartete Betrag zählt als konkretes Prognoseereignis und nicht noch einmal
als Monatsbudget. Der Home-Assistant-Sensor `Nächster Futterkauf` liefert das
nächste Datum sowie Status, Tier, Produkt und Berechnungsgrund als Attribute.
Der zusätzliche Binary-Sensor `Futterkauf fällig` wird bei bald fälligen,
heute fälligen oder überfälligen Profilen eingeschaltet. Seine Attribute
enthalten die betroffenen Profil-IDs und Kaufdaten, damit du in Home Assistant
eine eigene Benachrichtigung mit frei wählbarem Empfänger und Zeitplan anlegen
kannst. Der Service `finanzplaner.confirm_feed_purchase` bestätigt einen Kauf
auch aus einer HA-Aktion heraus. Es werden weder Bankbuchungen automatisch
erzeugt noch ungefragt Benachrichtigungen verschickt.

## Stammdaten

Über `Stammdaten` lassen sich Kategorien, Bereiche und Projekte anlegen,
umbenennen, archivieren und wieder aktivieren. Beim Umbenennen bleiben
bestehende Verknüpfungen über ihre stabile ID erhalten; gespeicherte Namen
bleiben als historische Snapshots verfügbar. Archivierte Einträge werden für
neue Zuordnungen nicht angeboten, bleiben in alten Buchungen aber sichtbar.
Kategorien können zusätzlich einer Hauptkategorie zugeordnet werden. Die
Verschachtelung ist auf eine Ebene begrenzt; bestehende Kategorien bleiben
automatisch Hauptkategorien.

## Konten und Bankimport

Der Zähler bei **Buchungen prüfen** und der Sensor **Ungeklärte Buchungen**
zählen die gesamte Prüfliste über alle Monate einschließlich Duplikaten.
Über den Zähler öffnest du die erste Seite ohne zusätzliche Filter.
Der **offene Betrag** bezieht sich auf den ausgewählten Monat und lässt
Duplikate aus. Der Sensor **Ungeklärter Betrag** verwendet den aktuellen Monat.

Beim Import einer CAMT.053- oder MT940-Datei erkennt Finanzplaner das verwendete Konto automatisch und verknüpft neue Buchungen mit diesem Konto. Eindeutige, gültige Regeltreffer mit höchster Priorität werden dabei automatisch übernommen; Konflikte und ungeklärte Treffer bleiben in `Buchungen prüfen`. Mehrere solche Buchungsdateien können auch gemeinsam als ZIP-Datei importiert werden; das Archiv wird vor dem Speichern vollständig geprüft und darf maximal 500 Dateien beziehungsweise 10 MB entpackte Daten enthalten. Damit lassen sich beispielsweise Jahresdaten von fünf Konten mit je zwölf Monatsdateien gemeinsam importieren. Vollständige IBANs bleiben ausschließlich im lokalen Speicher; die Oberfläche und API-Antworten zeigen nur maskierte Kontoangaben. Unbekannte Konten werden ohne automatische Zuordnung angelegt und können anschließend in der Ansicht `Konten` benannt, archiviert und mit mehreren Kontoinhabern gepflegt werden.

Über das Detail-Popup lassen sich ungeklärte und übernommene Buchungen einschließlich ihrer normalisierten Felder und des vollständigen buchungsbezogenen MT940-/CAMT.053-Quellsatzes prüfen. Die Quelldaten werden lokal aufbewahrt, in Oberfläche und API jedoch maskiert dargestellt. Der unveränderte Upload wird pro Datei bytegenau lokal gespeichert und kann über `Originaldaten exportieren` für eine oder mehrere ausgewählte Buchungen heruntergeladen werden; mehrere Dateien werden einmalig als ZIP gebündelt.

Bei CAMT.053 liest Finanzplaner den Absender aus `Dbtr` und den Zahlungsempfänger
aus `Cdtr`. Das funktioniert auch bei früheren Importen mit gespeicherten
CAMT-Daten. Fehlt der Empfängername, zeigt die Liste das bekannte
Empfängerkonto oder „Zahlungsempfänger nicht erkannt“. Fehlt bei MT940
der Absender, steht dort „Nicht vorhanden“.

Die **Gegenpartei** ist bei Gutschriften in der Regel der Absender und bei
Abbuchungen der Zahlungsempfänger. In Regeln kannst du beide Namen auch
getrennt prüfen. Bestehende Regeln und die Duplikaterkennung bleiben unverändert.

Wenn die CAMT-Kontoreferenz des Absenders oder Empfängers zu einem konfigurierten Konto passt, zeigen `Buchungen` und `Buchungen prüfen` die jeweilige Kontobezeichnung direkt neben Absender beziehungsweise Zahlungsempfänger; das Detail-Popup führt beide Konten weiterhin getrennt auf. Die Kontoreferenzen bleiben in Oberfläche und API maskiert; externe Gegenparteien werden weiterhin nur als Absender beziehungsweise Zahlungsempfänger angezeigt.

Kontoinhaber und Zuordnungsziele stammen aus den vorhandenen Home-Assistant-`person.*`-Entitäten; zusätzlich steht `Haushalt` für gemeinsame Konten und Ausgaben bereit. Kontoinhaber beschreiben nur die Zahlungsquelle. Sie werden nicht automatisch auf bestehende oder neue Buchungen übertragen.

## Buchungsregeln

### Intelligente Vorschläge

Öffne **Regeln → Intelligente Vorschläge**. Der Finanzplaner sucht lokal in
manuell bestätigten Buchungen nach wiederkehrenden Aufteilungen. Konto und
Zahlungsrichtung müssen übereinstimmen. Hinzu kommt ein gemeinsamer Text in
der Gegenpartei oder im Verwendungszweck. Automatische Zuordnungen, Duplikate,
interne Umbuchungen und bereits von aktiven Regeln erfasste Fälle bleiben außen vor.

- Mindestens drei Buchungen müssen dieselbe Aufteilung haben. Der Anteil unter
  den passenden Buchungen muss mindestens 90 % betragen. Das ist eine
  historische Trefferquote. Neue Buchungen können davon abweichen.
- Vergleiche **Alle Beträge** und **Beobachtete Spanne**, soweit beide Varianten
  die Kriterien erfüllen. Die Vorschau zeigt Beispiele, Abweichungen und alle
  offenen Treffer der ausgewählten Variante, über Monatsgrenzen hinweg.
- **Regel übernehmen** aktiviert nach Bestätigung eine neue Regel mit Priorität 0.
  **Bearbeiten** öffnet den gewohnten Regeleditor. Vorhandene Buchungen bleiben
  unverändert. Verwende bei Bedarf **Regeln erneut anwenden** in der Prüfliste.
- **Ablehnen** blendet das Muster für den gemeinsamen Haushalt aus. Über
  **Ablehnungen zurücksetzen** kannst du diese Auswahl wieder aufheben.

In **Buchungen prüfen** erscheint bei passenden offenen Buchungen ein
**Intelligenter Vorschlag**. **Vorschlag übernehmen** füllt die Aufteilung als
Entwurf aus. Prüfe den Betrag und die Zuordnung. Erst **Aufteilung speichern**
bestätigt die Buchung. Dabei entsteht keine neue Regel.

### Neue oder fehlende Zahlungsempfänger

Wenn kein Regelvorschlag greift, sucht der Finanzplaner unter **Buchungen
prüfen** auch für neue oder fehlende Gegenparteien nach ähnlichen Buchungen.
Er vergleicht aussagekräftige Wörter im Namen und im Verwendungszweck auf
demselben Konto und in derselben Zahlungsrichtung. Ein ähnlicher Betrag
allein reicht dafür nicht.

Stimmen mindestens drei der bis zu zwölf ähnlichsten Buchungen und mindestens
90 % dieser Vergleichsgruppe überein, erscheint ein **Vorschlag aus ähnlichen
Buchungen**. Eine bisherige Aufteilung von 75 % und 25 % ergibt zum Beispiel
bei 21,01 € einen Entwurf über 15,76 € und 5,25 €. Stimmen nur die Kategorien
überein, füllt **Kategorie übernehmen** ausschließlich leere Kategoriefelder.
Ziele, Beträge und bereits ausgewählte Kategorien bleiben dabei erhalten.
Prüfe den Entwurf vor dem Speichern. Der Vergleich erzeugt keine neue Regel.

Das neuronale Netz hilft bei der Auswahl der Vergleichsbuchungen und bei der
Sortierung der Regelvorschläge, sobald mindestens acht verwertbare Buchungen,
unterschiedliche Aufteilungen und wiederholte Beispiele vorliegen. Bis dahin
nutzt der Vergleich die Wortüberschneidung und das Verhältnis der Beträge.
Die Auswertung läuft lokal ohne Assist. Das Modell wird bei Bedarf berechnet
und nur im Arbeitsspeicher gehalten.

Für das Training zählt die gespeicherte Aufteilung. Das gilt auch, wenn du
einen KI-Vorschlag übernommen oder vor dem Speichern korrigiert hast.
Eine KI-Antwort allein liefert kein Trainingsbeispiel. Zusätzlich nutzt
das Netz pro aktiver Regel bis zu drei der jüngsten passenden Buchungen.
Die Regel muss heute noch eindeutig gewinnen und die gespeicherte Aufteilung
ergeben. Bei automatisch zugeordneten Buchungen muss auch die Regel-ID
übereinstimmen. Die Begrenzung auf drei gilt für das Training. Für die Trefferquote und
die Mindestzahl ähnlicher Buchungen zählen weiterhin nur manuelle
Bestätigungen ohne Regeltreffer.

### Kategorievorschläge aus Begriffen

Auch ohne bisherige Buchungen kann der Finanzplaner unter **Buchungen prüfen**
eine vorhandene Kategorie vorschlagen. Er sucht in der Gegenpartei und im
Verwendungszweck nach vollständigen Kategorienamen und nach Begriffen aus
einer lokalen Wortliste. So kann „Diesel“ auf „Kraftstoff“, „Tierklinik“ auf
„Tierarzt“ und „Lohnzahlung“ bei einer Einnahme auf „Gehalt“ hinweisen.
Auch Kartentexte mit direkt angehängter Uhrzeit wie `10:35HOT TELEKOM`
liefern einen Hinweis auf „Kommunikation“. Bei kommunalen Versorgern
unterscheidet der Finanzplaner Anschlüsse und Wasser anhand der Leistung.

Der Hinweis zeigt den erkannten Begriff und das Feld. Mit **Kategorie übernehmen**
füllst du nur leere Kategoriefelder im Entwurf. Die Zuordnung von Personen und
Beträgen bleibt unverändert. Es werden keine Kategorien angelegt.

Regeln und Vorschläge aus ähnlichen Buchungen haben Vorrang. Widersprechen
vergleichbare Zuordnungen einem einzelnen Begriff, entfällt der Begriffsvorschlag.
Bei mehreren passenden Kategorien kannst du Alternativen vergleichen. Bei
einer passenden Ober- und Unterkategorie wird die Unterkategorie bevorzugt.
Sparbuchungen mit dem Vermerk „Sparen zu“ werden getrennt von den
ursprünglichen Einkäufen ausgewertet.

### Händler, regelmäßige Zahlungen und Erstattungen

In **Buchungen prüfen** schlägt der Finanzplaner auch bei wenigen früheren
Zahlungen passende Kategorien vor. Er vergleicht bereinigte Händlernamen
und Verwendungszwecke je Konto und Zahlungsrichtung. Kartenuhrzeiten und
wechselnde Nummern lässt er dabei weg. Dafür berücksichtigt er auch frühere
Regelzuordnungen, wenn die Regel weiterhin eindeutig passt. Erklärungen
zeigen die Grundlage der Empfehlung. Bei mehreren plausiblen Kategorien
kannst du bis zu drei Vorschläge vergleichen. Erst **Aufteilung speichern**
bestätigt deine Auswahl.

- **Wiederkehrende Zahlung** setzt zwei frühere passende Zahlungen mit
  vergleichbarem Betrag voraus. Die Prüfung berücksichtigt wöchentliche,
  monatliche, vierteljährliche und jährliche Zahlungen.
- **Erstattung** sucht für Gutschriften einen gleich hohen Einkauf auf
  demselben Konto in den letzten 120 Tagen. Der Händler muss dazu passen.
  Bei einem erkennbaren Storno ohne eindeutigen Einkauf bleibt es bei einem
  Kategoriehinweis.
- **Mögliche Umbuchung** zeigt zwei offene Buchungen mit gleichem Tag und
  Gegenbetrag auf unterschiedlichen Konten. Absender und Empfänger müssen
  übereinstimmen. **Umbuchung prüfen** zeigt dir beide Konten. Erst
  **Beide übernehmen** verknüpft die Buchungen. Wenn du die Verknüpfung
  in der Planung löst, erscheinen beide wieder in der Prüfliste, sofern
  sie keine eigene Aufteilung haben.

### Aus Vorschlägen lernen

Unter **Buchungshistorie → Vorschlagsstatistik** siehst du die lokale
Abdeckung aller offenen Buchungen und die Abdeckung der aktuellen Seite
einschließlich der KI-Antworten. Die Tabelle zeigt Entscheidungen je Quelle
für den gesamten Haushalt seit Einführung der Statistik.

- Eine Übernahme zählt beim Speichern. Bei einem Kategorievorschlag zählt
  die Kategorie, bei einer Aufteilung zählen auch Beträge, Ziele und weitere
  Zuordnungen. Spätere Änderungen aktualisieren den bestehenden Eintrag.
  Eine bestätigte Umbuchung zählt als eine Entscheidung.
- **Ablehnen** blendet diese Empfehlung für die Buchung aus. Eine Ablehnung
  und die spätere Übernahme eines anderen Vorschlags zählen getrennt.
  Das Öffnen der Liste und unbeantwortete Vorschläge zählen nicht.
- Der Prozentwert zeigt den Anteil unveränderter Übernahmen an allen
  Entscheidungen. Er misst die bisherige Nutzung. Er ist keine Aussage
  über die Sicherheit der nächsten Empfehlung.

Die endgültige Kategorie bekommt für ähnliche Zahlungen mehr Gewicht.
Eine korrigierte oder ausdrücklich abgelehnte Kategorie erhält weniger
Gewicht, sobald die Buchung zugeordnet ist. Ein erneutes Öffnen entfernt
die Wertung der Übernahme. Die Statistik bleibt in Home Assistant.

### Codex Assist und andere Assist-Agenten

Öffne als Administrator **Einstellungen → Geräte & Dienste → Finanzplaner →
Konfigurieren**. Wähle als **Assist-Agent** zum Beispiel **Codex Assist**
(`conversation.codex_assist`), sofern er in Home Assistant eingerichtet ist.
Unter **KI-Vorschläge für Buchungen** legst du den Modus für den Haushalt fest.

| Betriebsart | Verhalten unter „Buchungen prüfen“ |
| --- | --- |
| **Deaktiviert** (Standard) | Die Buchungserkennung läuft vollständig lokal. Auch bei einem Update mit bereits ausgewähltem Agenten bleibt sie lokal. |
| **Auf Anfrage** | Wähle **KI-Vorschlag anfordern** und prüfe vor dem Bestätigen, welche Angaben an den Agenten gehen. |
| **Automatisch** | Sobald die Prüfliste eine Seite lädt, fragt sie für geeignete Buchungen der Seite nacheinander den Agenten. Eine Bestätigung vor jeder Anfrage entfällt. |

Die automatische Prüfung überspringt Buchungen mit lokalem Vorschlag.
Mit **KI-Vorschlag anfordern** kannst du dir für diese Buchungen eine zweite
Einschätzung holen. Beide Vorschläge bleiben sichtbar. Erkennt der
Finanzplaner bei einem unbekannten Händler keinen geeigneten Begriff,
wähle ein neutrales **Stichwort für Assist** wie „Tierbedarf“ und bestätige
den Versand. Alternativ kannst du **Namen online prüfen** wählen.

**Namen online prüfen** erscheint bei geeigneten Absendern, Empfängern
oder erkannten Kartenhändlern. Wähle die Namen und prüfe die Vorschau.
Auch Privatnamen sind möglich. Erst nach deiner Freigabe für diese Buchung
darf der Agent die ausgewählten Namen einzeln im Web suchen. Das setzt
einen Agenten mit Webzugriff voraus. Der Finanzplaner bittet ihn, bei
fehlendem Zugriff oder unklarer Identität auf eine Empfehlung zu verzichten.
Standardmäßig gehen bei automatischen und gesammelten Prüfungen keine
Namensfelder an den Agenten.

**Namen automatisch online prüfen** ist eine zusätzliche Freigabe in den
Einstellungen der Integration. Sie gilt nur im Modus **Automatisch**.
Fehlt ein lokaler Vorschlag, darf der Agent bei Ausgaben den Empfänger
oder einen erkannten Kartenhändler suchen, bei Einnahmen den Absender.
Das gilt auch für Privatnamen und für die Sammelprüfung. Diese Freigabe
kann Kosten verursachen. Schalte sie aus, um wieder einzeln zu entscheiden.
Für identische Anfragen mit demselben Agenten und derselben Auswahl kann
der Finanzplaner eine Kategorieantwort aus dem lokalen Protokoll bis zu
30 Tage wiederverwenden. Manuell freigegebene Suchen fragen erneut an.

**Alle offenen Buchungen mit KI prüfen** berücksichtigt alle Seiten,
Zeiträume und Konten, auch wenn gerade ein Filter aktiv ist. Vor dem Start
siehst du die Zahl der möglichen Anfragen und die Gründe für ausgelassene
Buchungen. Die Sammelprüfung schließt lokale Vorschläge ein. Duplikate,
interne Umbuchungen, Regeltreffer und Regelkonflikte bleiben ausgeschlossen.
Bei fehlenden Kategorieoptionen erklärt die Prüfliste, was zu tun ist.

Über der Liste siehst du den Fortschritt und die Zahl der KI-Vorschläge.
**Prüfung stoppen** lässt die laufende Anfrage noch abschließen. Beim
Verlassen der Prüfliste oder bei einem Fehler hält die Prüfung an. Bereits
erhaltene Antworten bleiben beim Blättern und Filtern im geöffneten Panel
für unveränderte Anfragen verfügbar.

Der Agent darf bis zu drei vorhandene Kategorien, ein Aufteilungsmuster aus
ähnlichen manuell bestätigten Buchungen oder die manuelle Prüfung empfehlen. Die
Prüfliste kennzeichnet die Empfehlung als **KI-Vorschlag**. Kontrolliere
insbesondere die Personen, Tiere und Projekte einer Aufteilung. Erst
**Aufteilung speichern** bestätigt die Buchung. Es entsteht keine Regel.

**Datenschutz.** Je nach Agent können externe Dienste die Anfrage verarbeiten
und Kosten entstehen. Der Finanzplaner übermittelt die Zahlungsrichtung und
ausgewählte Begriffe aus einer festen Wortliste, zum Beispiel „Fressnapf“,
oder das von dir gewählte Stichwort.
Dazu kommen Kategorieoptionen aus demselben Wortschatz und gegebenenfalls
Prozentanteile, anonyme Zielarten, Hinweise auf Tier, Bereich oder Projekt und
Trefferzahlen früherer Aufteilungen. Diese Angaben können Rückschlüsse auf
Einkäufe erlauben. Die Anfrage enthält keine vollständigen Buchungstexte,
Kontodaten, Eurobeträge oder IDs. Die Namenssuche kann auch den Namen eines
Haushaltsmitglieds enthalten, wenn du ihn auswählst oder die automatische
Suche freigibst. Die automatische Prüfung
verwendet bereits erhaltene Antworten für unveränderte Anfragen erneut,
solange sie im Arbeitsspeicher verfügbar sind.

**KI-Abfrageprotokoll.** Unter **Buchungshistorie → KI-Abfrageprotokoll**
siehst du die letzten 200 Anfragen für Buchungen und Regelvergleiche.
Öffne einen Eintrag für den genauen Anfragetext, Agenten und die Antwort
(bis zu 4.000 Zeichen). Die Übersicht übersetzt den Antwortcode in die
angebotene Auswahl. Bei Namenssuchen stammen die angezeigten Suchbegriffe
vom Agenten. Der Finanzplaner kann die Websuche nicht unabhängig bestätigen.
Das lokale Protokoll kann freigegebene Privatnamen enthalten und ist für
alle mit Finanzplaner-Zugriff sichtbar. IBANs werden maskiert. Eine bereits
zwischengespeicherte Empfehlung erzeugt keinen weiteren Eintrag.

**Regelvergleich.** Unabhängig vom Modus für Buchungen kannst du bei einem
ausgewählten Agenten unter **Regeln → Intelligente Vorschläge** mit **Assist
fragen** zwei Regelvarianten vergleichen. Nach Bestätigung erhält der Agent
ausschließlich Bedingungsarten und Trefferzahlen. Lass das Agentenfeld leer
und wähle **Deaktiviert**, wenn du beide Funktionen rein lokal nutzen möchtest.

### Regeln verwalten

Öffne `Regeln` und wähle `Regel anlegen`. Gib der Regel einen Namen und wähle unter `Bedingungen` die Verknüpfung. Bei **UND** müssen alle Bedingungen zutreffen. Bei **ODER** reicht eine. Über `Bedingung hinzufügen` kannst du dasselbe Feld mehrfach verwenden. Mit `Gruppe hinzufügen` verschachtelst du Bedingungen bis zu acht Ebenen tief. Jede Gruppe braucht mindestens eine Bedingung.

So ordnest du beispielsweise Ausgaben eines Händlers auf einem bestimmten Konto zu, auch wenn der Händler unter verschiedenen Namen abbucht.

1. Wähle **UND** für die äußere Gruppe. Lege `Konto` und `Richtung` mit dem Wert `Ausgabe` fest.
2. Füge eine Gruppe mit **ODER** hinzu. Trage dort den Händlernamen unter `Gegenpartei enthält` und ein typisches Kürzel unter `Verwendungszweck enthält` ein.
3. Lege die Aufteilung fest und speichere die Regel. Jedes Ziel darf einmal vorkommen. Die Anteile müssen zusammen 100 Prozent ergeben.

Für eine Regel nach Namen wähle **Absender enthält**, **Zahlungsempfänger
enthält** oder **Gegenpartei enthält**. Wähle einen Namen aus den importierten
Buchungen oder gib einen Teil des Namens ein. So kannst du beispielsweise mit
**UND** den Absender „Alex Beispiel“ mit der Gegenpartei „Tierheim“ kombinieren.
Das Konto kannst du weglassen. Fehlt der geprüfte Name in der Buchung, trifft
die Bedingung nicht zu.

Der Finanzplaner vergleicht Konto-IDs exakt. Bei Namen und Verwendungszweck sucht er nach Textabschnitten und ignoriert Groß- und Kleinschreibung sowie überzählige Leerzeichen. Auch wenn mehrere Alternativen zutreffen, zählt die Regel einmal.

Die Regelübersicht gruppiert die Regeln nach Konto und blendet die wiederholte Konto-Spalte aus. Die Kontogruppen werden alphabetisch angezeigt; innerhalb einer Gruppe entspricht die Reihenfolge dem Matching: höchste Priorität zuerst, bei gleicher Priorität alphabetisch nach Regelname.

Regeln lassen sich in der Übersicht einzeln oder mit `Alle auswählen` markieren. Die Auswahl kann als versioniertes JSON exportiert werden. Über `JSON importieren` werden Regeldefinitionen ergänzt; der Import validiert die gesamte Datei vor dem Speichern und vergibt neue lokale Regel-IDs. Mit `Auswahl löschen` können markierte Regeln nach einer Bestätigung dauerhaft entfernt werden. Bereits übernommene Buchungen und ihre gespeicherten Regel-Snapshots bleiben dabei unverändert.

Bestehende Regeln werden beim Update einzeln als UND-Gruppen übernommen. Der JSON-Export verwendet Version 2. Der Import liest auch Dateien der Version 1 und behandelt deren Bedingungen als UND-Gruppe.

Für eine offene Buchung prüft Finanzplaner nur aktive Regeln. Die Regel mit der höchsten Priorität liefert den Vorschlag. Treffen mehrere Regeln mit gleicher höchster Priorität zu, zeigt die Prüfliste `Regelkonflikt` an; die Buchung wird nicht automatisch übernommen. Ein eindeutiger Treffer wird nur übernommen, wenn seine Aufteilung serverseitig weiterhin gültig ist.

Die Prüfliste nennt bei einem `Regelkonflikt` die passenden Regeln und ihre gemeinsame Priorität. In der Regelliste siehst du die Konfliktpartner und die Anzahl der betroffenen offenen Buchungen. So erkennst du auch, wenn eine Regel für die Gegenpartei und eine andere für den Verwendungszweck dieselbe Buchung treffen. Duplikate und bereits übernommene Buchungen zählen nicht mit. Die Regelliste warnt weiterhin vor möglichen Überschneidungen, auch wenn noch keine offene Buchung betroffen ist.

Regelnamen dürfen bis zu 120 Zeichen enthalten, Namens- und Verwendungszweckfilter jeweils bis zu 160. Die Priorität ist eine ganze Zahl von 0 bis 1000. Jeder Anteil liegt zwischen 0,01 und 100,00 Prozent und hat höchstens zwei Nachkommastellen. Lange Verwendungszwecke einer Buchung verhindern das Matching nicht. Ist eine passende Regel mit höchster Priorität ungültig, bleibt die Buchung mit dem konkreten Prüfgrund ungeklärt; eine niedrigere Regel übernimmt nicht ersatzweise.

Eindeutige Treffer werden beim Bankimport automatisch gespeichert. Die Buchung enthält dabei einen Snapshot aus Regel-ID, Regelname, Treffergrund und Übernahmezeitpunkt. Nach dem Anlegen oder Ändern einer Regel kannst du in `Buchungen prüfen` mit `Regeln erneut anwenden` alle derzeit ungeklärten Buchungen noch einmal auswerten. Bereits übernommene Buchungen werden dabei nicht verändert; Konflikte und ungeklärte Treffer bleiben zur manuellen Prüfung offen.

Nach einer bestätigten manuellen Aufteilung kannst du in der Prüfliste `Als Regel speichern` wählen. Finanzplaner öffnet daraus eine Regelvorlage mit Konto, der bekannten Gegenpartei, dem vorhandenen Verwendungszweck als vorbefülltem Filter und den bestätigten Anteilen. Ist keine Gegenpartei importiert, bleibt das Feld leer; prüfe dann mindestens Konto oder Verwendungszweckfilter als Bedingung. Passe den Verwendungszweckfilter und die Priorität bei Bedarf an und speichere die Vorlage mit `Regel speichern`. Regeländerungen wirken nicht rückwirkend auf bereits übernommene Buchungen.

Fehlende oder archivierte Zuordnungen und durch Umrechnung ungültige Prozentanteile kannst du im Entwurf korrigieren. Erst `Regel speichern` sendet die bearbeiteten Angaben zur serverseitigen Prüfung und speichert die neue Regel. Die ursprüngliche Buchung bleibt dabei unverändert.

In `Übernommene Buchungen` kannst du sämtliche automatisch und manuell übernommenen Buchungen einsehen. Die Zuordnungsquelle zeigt bei Regelübernahmen die verwendete Regel und ihren Treffergrund. `Zuordnung rückgängig` leert die Aufteilung und setzt die Buchung wieder auf ungeklärt; sie erscheint danach erneut in der Prüfliste und wird erst bei einem erneuten Regel-Lauf wieder automatisch geprüft.

In `Buchungen prüfen` und `Übernommene Buchungen` kannst du Buchungen per Checkbox markieren. `Alle auswählen` markiert die aktuell sichtbare Liste; `Auswahl löschen` entfernt die markierten Buchungen nach einer Sicherheitsbestätigung dauerhaft.

Die `Buchungshistorie` in `Buchungen prüfen` lässt sich über Suche (`q` für Gegenpartei, Verwendungszweck, Referenz, Absender oder Zahlungsempfänger), Zeitraum (`from`/`to`), Status, Konto sowie Kategorie filtern. Die Ansicht zeigt zusätzlich die `Importhistorie` mit Dateiname, Format, Zeitpunkt, Anzahl übernommener Buchungen und Duplikaten; einzelne Historieneinträge können gelöscht werden, ohne Buchungen oder Planposten zu entfernen. Quelldateien werden dort nicht angezeigt.

Wird eine bereits bekannte Bankbuchung erneut importiert, bleibt die ursprüngliche Buchung unverändert und der neue Datensatz wird mit Status `duplicate` sowie einem Verweis auf das Original gespeichert. In der Prüfliste erscheinen solche Einträge unter `Duplikat prüfen`; dort können die Details kontrolliert und der Eintrag gelöscht oder ausdrücklich zugeordnet werden.

Regeln und Vorschläge verarbeitet Finanzplaner lokal in Home Assistant. Vollständige Kontoreferenzen bleiben im lokalen Speicher; Oberfläche und normale API-Antworten zeigen nur maskierte Kontodaten. Der ausdrücklich ausgelöste Regel-JSON-Export enthält die vollständige Gegenkonto-Bedingung, damit ein Reimport die Regel nicht verändert.

Regeln können neben Konto, Absender, Zahlungsempfänger, Gegenpartei und Verwendungszweck auch die `Richtung` (`Einnahme` oder `Ausgabe`), ein maskiertes `Gegenkonto` (`counterparty_account`) sowie eine inklusive `Betragsspanne` mit `Mindestbetrag` (`amount_min`) und `Höchstbetrag` (`amount_max`) enthalten. Eine Regel benötigt mindestens eine dieser Bedingungen; die Betragsgrenzen werden gegen den absoluten Buchungsbetrag geprüft.

## Buchungen aufteilen

Nicht eindeutig regelbare Buchungen werden in `Buchungen prüfen` bewusst bestätigt. Dort lässt sich der Betrag centgenau auf eine oder mehrere Personen beziehungsweise `Haushalt` verteilen. Jede Zeile kann zusätzlich Tier, Bereich, Kategorie und Projekt tragen; eine gemeinsame Futterausgabe wird beispielsweise als Ziel `Haushalt` mit Tier `Fio` und Bereich `Haustiere` gespeichert. Finanzplaner akzeptiert die Aufteilung erst, wenn die positiven Teilbeträge den absoluten Buchungsbetrag exakt abdecken. Auch automatisch übernommene Buchungen bleiben in der Ansicht `Übernommene Buchungen` nachvollziehbar und können dort wieder zur Prüfung geöffnet werden; Benachrichtigungen werden nicht ungefragt verschickt.

In der Übersicht stehen die Berichtsmodi `Monat`, `Jahr` und `Cashflow` zur Verfügung. `Monat` ist die standardmäßige Einzelperiodenansicht, `Jahr` fasst den gewählten Jahreszeitraum zusammen und `Cashflow` zeigt die monatliche Reihe mit Einnahmen, Ausgaben, Rücklagen und Ist-Werten.

Wenn eine gespeicherte Aufteilung auf eine nicht mehr vorhandene Home-Assistant-Person verweist, kennzeichnet die Oberfläche das Ziel mit `Person fehlt`. Über `Personenziel reparieren` wird dieses Ziel für die betroffene Buchung durch ein verfügbares Ersatzziel ersetzt; die Reparatur wird erst nach erfolgreicher serverseitiger Prüfung gespeichert.

## Excel-Plan übernehmen

1. Finanzplaner öffnen und `Buchungen prüfen` auswählen.
2. Die bisherige `.xlsx`-Finanzplanvorlage hochladen.
3. Vorschläge, Beträge, Richtung, Kategorie, Bereich, Projekt und Personenhinweis prüfen; nicht gewünschte Zeilen abwählen.
4. Mit `Planposten übernehmen` bestätigen oder die Vorschau verwerfen.

Die Arbeitsblätter `Einnahmen`, `Ausgaben` und `Sparen  und Rücklagen` werden in Planposten mit Monatsrhythmus übersetzt. `Gehalt`, PV-Erlöse, `Hunde`, Urlaubsgeld und die linke EMX-Kalkulation erhalten passende Prüfhinweise bzw. Vorschläge. `Übersicht` wird nicht importiert. Formelwerte, historische Urlaubsgeldwerte und Abweichungen der EMX-Vergleichstabelle bleiben als Warnungen sichtbar. Die Originaldatei und ihre Bytes werden nicht gespeichert.

## Fachliche Leitplanken

Ein Konto kann mehreren Personen gehören. Das beschreibt die Zahlungsquelle, nicht automatisch die fachliche Zuordnung. Jede Buchung kann auf eine oder mehrere Personen oder `Haushalt` verteilt und je Aufteilungszeile mit dem gemeinsamen Bereich `Hunde`, Kategorien und Projekten ergänzt werden. Gehalt wird als `Einnahmen / Erwerbseinkommen / Gehalt` geführt; PV-Erlöse als `Einnahmen / Energieerlöse / PV-Erlöse` im Projekt `PV-Anlage`.

## Panel und Sensoren

Der Markenlink `Home Assistant` führt aus dem Panel zurück zur normalen Home-Assistant-Oberfläche und berücksichtigt auch Installationen unter einem URL-Unterpfad.

Die Integration stellt unter anderem die Sensoren `Geplanter Restbetrag`, `Tatsächlicher Restbetrag`, `Geplante Einnahmen`, `Geplante Ausgaben`, `Geplante Rücklagen`, `Prognose`, `Ungeklärter Betrag`, `Haushaltssaldo`, `Nächste größere Zahlung`, `Ungeklärte Buchungen` und `Nächster Futterkauf` bereit.

## Entwicklung

```bash
scripts/check-fast
scripts/test-file tests/test_integration_setup.py
scripts/check-full
```

Der [Prüfworkflow](docs/workflows/testing.md) beschreibt die Tests mit echtem
Home Assistant. [Validate](https://github.com/ThePatzen/ha-finanzplaner/actions/workflows/validate.yml)
prüft zusätzlich die Paketstruktur mit HACS und Hassfest.

## Versionierung

Der [Releaseworkflow](docs/workflows/release.md) hält die Version in
`custom_components/finanzplaner/manifest.json`, [CHANGELOG.md](CHANGELOG.md)
und Git-Tag `vMAJOR.MINOR.PATCH` synchron. Die [Architektur](docs/architecture.md)
beschreibt das Zusammenspiel von Panel, API und lokalem Speicher.
