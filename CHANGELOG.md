# Änderungsprotokoll

Alle wichtigen Änderungen am Finanzplaner werden hier dokumentiert.

Das Projekt verwendet Semantic Versioning:

- `MAJOR`: inkompatible Änderungen an Datenmodell oder Bedienung
- `MINOR`: neue rückwärtskompatible Funktionen
- `PATCH`: Fehlerkorrekturen und kleine Verbesserungen

## [0.29.0] – 2026-12-19

### Lernende Buchungsvorschläge

- In der **Buchungshistorie** kannst du bis zu drei begründete Vorschläge
  vergleichen. Der Finanzplaner erkennt wiederkehrende Zahlungen, Händler
  und mögliche Erstattungen. Sparbuchungen wertet er getrennt vom Einkauf aus.
- Kartenzahlungen wie „HoT Telekom“ liefern Hinweise auf Kommunikation.
  Assist unterscheidet gleichnamige Kategorien anhand ihrer Oberkategorie.
- Bei einer möglichen **Umbuchung** kannst du beide Konten prüfen und
  die Gegenbuchungen gemeinsam bestätigen. In der Planung kannst du die
  Verknüpfung wieder lösen.
- Die **Vorschlagsstatistik** zeigt, wie viele offene Buchungen einen
  Vorschlag haben und welche Empfehlungen du übernommen, korrigiert oder
  abgelehnt hast. Für das Lernen zählt die gespeicherte Aufteilung. Das
  lokale neuronale Netz nutzt zusätzlich geprüfte Beispiele aktiver Regeln.

### Optionale Websuche und KI-Abfrageprotokoll

- Du kannst Absender, Empfänger und erkannte Kartenhändler für eine
  Websuche durch einen Assist-Agenten mit Webzugriff freigeben. Dabei
  können auch Privatnamen an externe Dienste gehen und Kosten entstehen.
- **Namen automatisch online prüfen** ist standardmäßig ausgeschaltet.
  Bei aktivierter Option sucht der Agent im Modus **Automatisch** nach der
  Gegenpartei oder dem Kartenhändler, wenn kein lokaler Vorschlag vorliegt.
- Das lokale **KI-Abfrageprotokoll** zeigt die letzten 200 Anfragen,
  vom Agenten gemeldete Websuchen, Antworten und Fehler. Alle Personen
  mit Finanzplaner-Zugriff können freigegebene Namen im Protokoll sehen.

### Update

- Erstelle vor dem Update ein Backup und starte Home Assistant danach neu.
- Der Finanzplaner aktualisiert den lokalen Speicher automatisch auf
  Schema 6. Bestehende Regeln und Zuordnungen bleiben erhalten. Die
  Vorschlagsstatistik beginnt mit den Entscheidungen nach dem Update.

## [0.28.0] – 2026-12-14

### Regeln nach Absender und Zahlungsempfänger

- Unter **Regeln → Regel anlegen** kannst du mit **Absender enthält** und
  **Zahlungsempfänger enthält** beide Seiten einer Buchung getrennt prüfen.
  Ein Konto musst du dafür nicht auswählen.
- Für Absender, Zahlungsempfänger und Gegenpartei schlägt der Finanzplaner
  passende Namen aus der Buchungshistorie vor. Du kannst einen Namen auswählen
  oder einen Teil davon eingeben.
- Kombiniere beispielsweise **Absender enthält** und **Gegenpartei enthält**
  mit **UND**, um Zahlungen verschiedener Personen an denselben Verein
  unterschiedlich zuzuordnen. Fehlt der geprüfte Name in der Buchung,
  trifft die jeweilige Bedingung nicht zu.

### Update

- Erstelle ein Backup und starte Home Assistant nach dem Update neu.
- Bestehende Regeln und bestätigte Buchungen bleiben unverändert. Für offene
  Buchungen kannst du nach dem Speichern **Regeln erneut anwenden** wählen.

## [0.27.0] – 2026-12-14

### KI-Prüfung über alle offenen Buchungen

- **Alle offenen Buchungen mit KI prüfen** berücksichtigt alle Seiten, Konten
  und Zeiträume unabhängig von den aktuellen Filtern. Vor dem Start siehst
  du, wie viele Anfragen möglich sind und welche Buchungen ausgelassen werden.
  Je nach Assist-Agent können Kosten entstehen.
- Die Prüfliste zeigt den Fortschritt und die Zahl der KI-Vorschläge.
  **Prüfung stoppen** lässt die laufende Anfrage noch abschließen.
  Beim Blättern und Filtern bleiben die Ergebnisse im geöffneten Panel sichtbar.

### Zweite Einschätzung und unbekannte Zahlungsempfänger

- Mit **KI-Vorschlag anfordern** kannst du einen lokalen Vorschlag mit der
  Einschätzung von Codex Assist oder einem anderen Assist-Agenten vergleichen.
  Die automatische Prüfung überspringt weiterhin Buchungen mit lokalem Vorschlag.
- Der Finanzplaner erkennt mehr Abkürzungen und zusammengesetzte Begriffe.
  Fehlt ein geeigneter Begriff, kannst du ein neutrales Stichwort auswählen
  und den Versand bestätigen. Die Prüfliste erklärt, wenn eine KI-Anfrage
  nicht möglich ist.
- Vollständige Buchungstexte, Kontodaten und Eurobeträge bleiben lokal.
  Erst **Aufteilung speichern** bestätigt eine Buchung.

### Update

- Erstelle ein Backup und starte Home Assistant nach dem Update neu.
  Der eingestellte Assist-Modus bleibt erhalten.

## [0.26.0] – 2026-12-14

### Kategorien und Aufteilungen für neue Zahlungsempfänger

- Unter **Buchungen prüfen** schlägt der Finanzplaner auch bei neuen oder
  fehlenden Gegenparteien passende Kategorien und Aufteilungen vor. Er
  vergleicht ähnliche, manuell bestätigte Buchungen und rechnet Anteile
  centgenau auf den neuen Betrag um.
- Auch ohne Buchungshistorie kann ein Begriff wie „Diesel“ auf die vorhandene
  Kategorie „Kraftstoff“ hinweisen. Die Prüfliste zeigt den erkannten Begriff
  und das Feld. **Kategorie übernehmen** füllt nur leere Kategoriefelder.

### Optionaler Einsatz von Codex Assist

- Wähle unter **Einstellungen → Geräte & Dienste → Finanzplaner → Konfigurieren**
  einen Assist-Agenten, zum Beispiel **Codex Assist**. Für Buchungen ist Assist
  nach dem Update standardmäßig **deaktiviert**.
- **Auf Anfrage** zeigt vor dem Versand eine Vorschau. **Automatisch** fragt
  beim Laden der Prüfliste für geeignete Buchungen ohne lokalen Vorschlag
  den Agenten. Je nach Anbieter können externe Dienste beteiligt sein und
  Kosten entstehen.
- Die Anfrage enthält ausgewählte Begriffe, Zahlungsrichtung, Kategorieoptionen
  und gegebenenfalls anonymisierte Aufteilungsmuster. Kontodaten, Eurobeträge
  und vollständige Buchungstexte bleiben lokal.
- Der Agent kann eine Kategorie oder eine frühere Aufteilung empfehlen.
  Erst **Aufteilung speichern** bestätigt die Buchung.

### Update

- Erstelle ein Backup und starte Home Assistant nach dem Update neu.
  Bestehende Regeln, Buchungszuordnungen und Zugriffsrechte bleiben erhalten.

## [0.25.0] – 2026-12-13

### Intelligente Regeln und Buchungsprüfung

- Unter **Regeln → Intelligente Vorschläge** lassen sich wiederkehrende
  Aufteilungen prüfen, bearbeiten, ablehnen oder als neue Regel bestätigen.
  Beispiele, Abweichungen und offene Treffer helfen beim Vergleich.
- In **Buchungen prüfen** kannst du einen intelligenten Vorschlag in die
  Aufteilung übernehmen. Gespeichert wird erst nach deiner Bestätigung.
- Vorschläge erscheinen ab drei gleich zugeordneten Buchungen und mindestens
  90 % historischer Übereinstimmung. Bei ausreichenden Beispielen hilft ein
  kleines lokales neuronales Netz bei der Sortierung.

### Optionaler Vergleich mit Assist

- Wähle bei Bedarf unter **Einstellungen → Geräte & Dienste → Finanzplaner →
  Konfigurieren** einen Assist-Agenten aus. Ohne Auswahl bleibt die Auswertung lokal.
- Erst nach Bestätigung von **Assist fragen** erhält der Agent die Arten der
  Bedingungen und Trefferzahlen. Je nach Agent kann ein externer Dienst
  beteiligt sein. Namen, Beträge und Buchungstexte bleiben lokal.

### Update

- Erstelle ein Backup und starte Home Assistant nach dem Update neu.
  Der Finanzplaner aktualisiert den Speicher automatisch auf Version 5
  und merkt sich abgelehnte Vorschläge. Bestehende Buchungszuordnungen,
  Regeln und Freigaben bleiben erhalten.

## [0.24.1] – 2026-12-13

### Seitenleiste

- Der Finanzplaner blendet seinen Menüpunkt für Benutzer ohne Freigabe aus,
  wenn Home Assistant die Seitenleiste pro Benutzerkonto speichert. Änderungen
  an Freigaben und Benutzerrollen werden automatisch übernommen.
- Persönlich ausgeblendete Einträge bleiben verborgen. Die Sensoren und die
  Berechtigungsprüfung für Finanzdaten bleiben unverändert.
- Auf älteren HA-Versionen mit browserlokaler Seitenleiste, etwa 2024.7.0,
  kann der Menüpunkt sichtbar bleiben. Ebenso lässt er sich über die
  persönliche Seitenleiste wieder einblenden. Ohne Freigabe bleibt der
  Zugriff auf die Finanzdaten gesperrt.

### Update

- Starte Home Assistant nach der Installation des Updates neu. Bestehende
  Freigaben bleiben erhalten. Spätere Änderungen an den Freigaben wirken
  ohne Neustart.

## [0.24.0] – 2026-12-13

### Zugriff auf den Finanzplaner

- **Nach dem Update haben zunächst nur Home-Assistant-Administratoren Zugriff.**
  Freigegebene Benutzer können alle gemeinsamen Finanzdaten ansehen, bearbeiten
  und exportieren.
- Panel, Finanzdaten-API und manuelle Aktionen prüfen die Freigabe. Bei zusätzlichen
  Freigaben kann der Menüpunkt auch für gesperrte Benutzer sichtbar sein.
- Alle 14 Sensoren bleiben für alle angemeldeten Benutzer sichtbar. Automationen
  ohne Benutzerkontext laufen weiter.

### Update und Benutzerfreigabe

1. Starte Home Assistant nach der Installation des Updates neu.
2. Öffne **Einstellungen → Geräte & Dienste → Finanzplaner → Konfigurieren**.
3. Wähle die gewünschten Benutzer aus und speichere die Auswahl. Eine leere
   Auswahl beschränkt den Zugriff auf Administratoren. Spätere Änderungen an
   der Freigabe gelten ohne Neustart.

## [0.23.2] – 2026-12-13

### Absender und Zahlungsempfänger bei Gutschriften

- Die Prüfliste, übernommene Buchungen und Details zeigen bei CAMT.053-Gutschriften den Empfänger aus den Bankdaten. Bisher konnte der Absender fälschlich auch als Empfänger erscheinen.
- Fehlt der Empfängername, zeigt die Liste das bekannte Empfängerkonto oder „Zahlungsempfänger nicht erkannt“. Die Suche berücksichtigt jetzt auch den Empfängernamen.
- Der Regelfilter heißt jetzt „Gegenpartei enthält“. Bei Gutschriften ist die Gegenpartei in der Regel der Absender, bei Abbuchungen der Empfänger. Bestehende Regeln und die Duplikaterkennung funktionieren unverändert.

### Update

- Starte Home Assistant nach dem Update neu. Für Buchungen mit gespeicherten CAMT-Daten ist kein erneuter Import nötig.

## [0.23.1] – 2026-12-13

### Alle offenen Buchungen auf einen Blick

- Der Button „Buchungen prüfen“, die Übersichtskarte, die Aufgaben und der Home-Assistant-Sensor `sensor.ungeklarte_buchungen` zählen alle offenen Buchungen über alle Monate. Dazu gehören auch Duplikate, die noch geprüft werden müssen.
- Ein Klick auf den Zähler öffnet die vollständige Prüfliste auf der ersten Seite. Frühere Such- und Datumsfilter werden zurückgesetzt.
- Der offene Eurobetrag bleibt auf den ausgewählten Monat beschränkt und enthält keine Duplikate.
- Auf schmalen Bildschirmen rückt der Button bei Bedarf unter die Monatsauswahl, damit die Zahl vollständig sichtbar bleibt.

### Update

- Starte Home Assistant nach dem Update neu. Wenn du von v0.23.0 aktualisierst, bleibt das Speicherformat unverändert.

## [0.23.0] – 2026-12-13

### Buchungsregeln mit UND und ODER

- Du kannst Bedingungen in einer Regel bis zu acht Ebenen tief verschachteln und dasselbe Feld mehrfach verwenden. So lässt sich zum Beispiel eine Ausgabe auf einem bestimmten Konto zuordnen, wenn entweder der Händlername oder ein Kürzel im Verwendungszweck passt.
- Auch wenn mehrere Alternativen zutreffen, zählt die Regel für diese Buchung nur einmal.

### Regelkonflikte

- Die Prüfliste zeigt bei gleicher höchster Priorität die passenden Regeln und ihre Priorität. Die Buchung bleibt offen, bis der Konflikt geklärt ist.
- Die Regelliste nennt die Konfliktpartner und zählt die betroffenen offenen Buchungen auch dann, wenn die Regeln unterschiedliche Felder prüfen. Duplikate und bereits übernommene Buchungen zählen nicht mit.

### Hinweise zum Update

- **Erstelle vor dem Update ein Backup von Home Assistant und starte Home Assistant nach der Installation neu.** Finanzplaner stellt den lokalen Speicher automatisch auf Version 4 um. Bisherige Bedingungen werden je Regel als UND-Gruppe übernommen. Bestehende Aufteilungen und historische Zuordnungen bleiben erhalten.
- Der JSON-Export für Regeln verwendet Version 2. Dateien der Version 1 kannst du weiterhin importieren.

## [0.22.0] – 2026-12-13

### Home Assistant Marketplace

- Die [Installationsanleitung](https://github.com/ThePatzen/ha-finanzplaner#installation) enthält Direktlinks für Marketplace, HACS und die Einrichtung in Home Assistant.
- Finanzplaner ist als lokal berechnender Dienst in der Kategorie Finanzen beschrieben. Das Integrationssymbol liegt in zwei Auflösungen vor.
- **Mindestversion ist Home Assistant 2024.7.0.** Älteren Versionen fehlt die für das Panel benötigte HTTP-Schnittstelle. Sichere Home Assistant vor dem Update und starte es danach neu.

### Behoben

- Nach einem Neuladen erscheint das Panel wieder in der Seitenleiste. Die Integration registriert den statischen Pfad einmal pro Home-Assistant-Instanz und entfernt das Panel beim Entladen.

### Qualitätssicherung

- HACS, Hassfest und Tests mit echtem Home Assistant prüfen die Integration einschließlich Einrichtung, Panel-Dateien und wiederholtem Neuladen.

## [0.21.0] – 2026-12-13

### Neu

- Planposten können mehrere Beträge mit eigenem Gültigkeitsbeginn haben. „Gültig von erkennen“ schlägt das Datum der ersten Buchung mit passendem Betrag und gleicher Zahlungsrichtung vor. Prüfe den Treffer vor dem Speichern, da die Suche alle Konten einbezieht.
- Im Plan-Ist-Abgleich kannst du Zahlungen bestätigen, Teilbeträge verrechnen und interne Umbuchungen verknüpfen. Der Kalender zeigt offene und überfällige Zahlungen.
- Unter „Planen“ findest du Kontostände mit 30-Tage-Liquiditätsvorschau, Sparziele und mehrere Szenarien für die Jahresplanung.
- Die Energieansicht zeigt die monatlichen Erlöse und Kosten sowie das PV-Jahresergebnis.
- Zwei neue Home-Assistant-Binary-Sensoren melden fällige Zahlungen und ein überschrittenes Ausgabenbudget. Eine optionale Automationsvorlage liegt im Repository.

### Korrekturen

- Monatsübersicht, Berichte und Sensoren berechnen das Haushalts-Ist aus bestätigten externen Buchungen. Duplikate bleiben in der Prüfliste. Offene Beträge werden pro Monat ohne Verrechnung von Einnahmen und Ausgaben summiert.
- Die Prognose berücksichtigt nach dem Abgleich nur den offenen Rest einer Zahlung. „Nächste größere Zahlung“ überspringt vergangene Termine.
- Die Energieauswertung zählt jede Aufteilung nur einmal, auch wenn Bereich, Kategorie und Projekt gleichzeitig passen.

### Hinweise zum Update

- Sichere Home Assistant vor dem Update. Beim ersten Start migriert Finanzplaner den lokalen Speicher automatisch auf Version 3. Bestehende Planbeträge gelten zunächst ohne eigenen Stichtag. Kontoverknüpfungen bleiben erhalten.
- Bereits bezahlte Planposten bleiben bis zur Bestätigung im Abgleich offen. Für die Liquiditätsvorschau benötigt jedes aktive Konto einen Tagesendstand mit Datum.

## [0.20.2] – 2026-10-05

- Der Datumssensor „Nächste größere Zahlung“ liefert Home Assistant ein echtes Date-Objekt, auch bei späteren Aktualisierungen; fehlende oder ungültige Datumswerte ergeben einen unbekannten Zustand.
- Das Lesen der Manifest-Version beim Start läuft außerhalb des Home-Assistant-Ereignisloops, um blockierende Dateioperationen zu vermeiden.

## [0.20.1] – 2026-09-20

- Die Regelkonfliktanzeige meldet unabhängige Zahlungsempfänger- und Verwendungszweckregeln nicht mehr als Konflikt.
- Identische Regeln werden beim Laden dedupliziert und beim JSON-Import übersprungen.
- Der Regelimport zeigt übersprungene Duplikate in der Rückmeldung an.

## [0.20.0] – 2026-09-20

- Importhistorie-Einträge können einzeln gelöscht werden, ohne Buchungen oder Planposten zu entfernen.
- Seitengrößen der paginierten Buchungslisten werden pro Home-Assistant-Benutzer im Browser gespeichert.
- Aufgaben und Energie sind als eigene Menüpunkte verfügbar; das Mehr-Menü entfällt.
- Die Datei-Auswahl im Importbereich verwendet einen zugänglichen, einheitlich gestalteten Button.

## [0.19.1] – 2026-09-19

- Die Konfliktanzeige der Buchungsregeln berücksichtigt Verwendungszweckfilter
  und meldet getrennte Filter nicht mehr pauschal als Duplikatkonflikt.
- Zahlungsempfänger-Regeln prüfen nun einen normalisierten, nicht
  groß-/kleinschreibungssensitiven enthaltenen Textabschnitt; die
  Konflikterkennung verwendet dieselbe Semantik.

## [0.19.0] – 2026-09-19

- Regeln können einzeln oder vollständig markiert und als versioniertes JSON exportiert werden.
- JSON-Regelimporte ergänzen den Bestand atomar mit neuen lokalen IDs.
- Ausgewählte Regeln können nach Bestätigung dauerhaft gelöscht werden.

## [0.18.0] – 2026-09-19

- Erneute Bankimporte speichern Duplikate als eigene prüfbare Buchungen mit Status `duplicate` und Originalverweis.
- Die Regelliste zeigt potenzielle Konflikte aktiver Regeln gleicher Priorität samt Konfliktpartnern.

## [0.17.0] – 2026-09-18

- Die Navigation bündelt Buchungen, Planung und weitere Bereiche in sieben Hauptpunkten; Konten, Personen, Tiere und Stammdaten sind unter Haushalt → Verwalten erreichbar.
- Berichtsschalter in der Übersicht haben einen sichtbaren aktiven Zustand und zeigen nach dem Umschalten den gewählten Zeitraum nachvollziehbar an.
- Leere oder nicht erreichbare Live-Daten werden nicht mehr durch Demo-Kennzahlen ersetzt; stattdessen zeigt die Übersicht eine klare Fehlermeldung mit erneutem Ladeversuch.

## [0.16.0] – 2026-09-18

- Unterkategorien dürfen unter verschiedenen Hauptkategorien denselben Namen tragen, zum Beispiel „Haus → Gebühren“ und „Bank → Gebühren“.
- Auswahlfelder, Stammdaten, Regeln und Filter zeigen Unterkategorien mit ihrem vollständigen Pfad statt mit dem technischen Präfix „Unterkategorie ·“.
- Der Budget-Ist-Vergleich kann Kategorien entweder nach Struktur getrennt oder nach gleichem Namen zusammengefasst auswerten; die Detailansicht weist die beteiligten Quellpfade aus.

## [0.15.0] – 2026-09-18

- Kategorien unterstützen optional genau eine Unterkategorie-Ebene, die in Stammdaten- und Zuordnungsauswahl eingerückt angezeigt wird.

## [0.14.0] – 2026-09-18

- Übernommene Buchungen behalten das bekannte Konto des Kontoauszugs auch dann als richtungsrichtiges Absender- oder Empfängerkonto, wenn der CAMT-Satz kein Gegenkonto enthält; unbekannte Gegenkonten werden nicht erfunden.
- Buchungen und übernommene Buchungen werden in der Oberfläche nach Konto gruppiert.

## [0.13.1] – 2026-09-18

- Übernommene Buchungsdetails ergänzen fehlende Absender und Zahlungsempfänger aus auflösbaren internen Kontoreferenzen.
- Die gespeicherten unveränderten CAMT-/MT940-Quelldaten bleiben von dieser Anzeigeergänzung unberührt.

## [0.13.0] – 2026-09-18

- Prüfliste und Übernahmesicht teilen sich übersichtlich angeordnete Filter; beide Ansichten unterstützen blätterbare Seiten, wählbare Seitengrößen und „Alle“.

## [0.12.0] – 2026-09-18

- Bank-spezifische CAMT-Kontoreferenzen aus `DbtrAgt` und `CdtrAgt` werden bei internen Überweisungen erkannt, damit Absender- und Empfängerkonto auch in übernommenen Buchungen korrekt angezeigt werden.
- Die Regelansicht gruppiert Regeln nach Konto; die Konto-Spalte entfällt. Innerhalb der Gruppen werden Regeln wie beim Matching nach absteigender Priorität und danach alphabetisch nach Regelname sortiert.
- Die Buchungshistorie kann nach Suche, Zeitraum, Status, Konto und Kategorie gefiltert werden; die Importhistorie zeigt Dateiname, Format, Zeitpunkt sowie Buchungs- und Duplikatanzahl.
- Regeln unterstützen Richtung, maskiertes Gegenkonto und eine inklusive Betragsspanne mit Mindest- und Höchstbetrag.
- Die Übersicht bietet die Berichtsmodi `month`, `year` und `cashflow`; die Monatsansicht bleibt der Standard.
- Fehlende Home-Assistant-Personenziele werden als `Person fehlt` markiert und können mit einem verfügbaren Ersatzziel repariert werden.
- Die Übersichtssensoren umfassen Plan-/Ist-Restbetrag, geplante Einnahmen, Ausgaben und Rücklagen, Prognose, ungeklärten Betrag, Haushaltssaldo, nächste größere Zahlung, ungeklärte Buchungen und nächsten Futterkauf.

## [0.11.0] – 2026-09-18

- Interne Konten werden in ungeklärten und übernommenen Buchungen direkt neben Absender und Zahlungsempfänger angezeigt; das redundante Kontenpaar rechts entfällt.
- Beim Erstellen einer Regel aus einer übernommenen Buchung wird der vorhandene Verwendungszweck als vorbefüllter Verwendungszweckfilter übernommen.

## [0.10.0] – 2026-09-17

- CAMT-Kontoreferenzen werden gegen konfigurierte Konten abgeglichen und interne Überweisungen in Buchungen, Prüfliste sowie Buchungsdetails als Absenderkonto → Empfängerkonto angezeigt.
- Die Kontoreferenzen bleiben maskiert; Fingerprints und Regelmatching bleiben unverändert.
- Unveränderte Bank-Uploads werden pro Datei lokal aufbewahrt und können für ausgewählte Buchungen einzeln oder gesammelt als ZIP exportiert werden.

## [0.9.0] – 2026-09-17

- CAMT.053-Absender werden separat vom Zahlungsempfänger gespeichert und in Buchungen, Prüfliste sowie Buchungsdetails angezeigt.
- Bestehende CAMT-Buchungen werden beim Laden aus den gespeicherten Quelldaten nachangereichert; Duplikatfingerprints und Regelmatching bleiben unverändert.
- Fehlende MT940-Absender werden ausdrücklich als „Nicht vorhanden“ dargestellt.

## [0.8.1] – 2026-09-17

- CAMT.053-Lastschriften zeigen jetzt den Zahlungsempfänger statt des eigenen Kontoinhabers als Gegenpartei.

## [0.8.0] – 2026-09-17

- Buchungsdetails als Popup für ungeklärte und übernommene Buchungen
- verlustfreie Quelldatenansicht für importierte MT940-/CAMT.053-Buchungssätze

## [0.7.0] – 2026-09-17

- Ungeklärte Buchungen zeigen das erkannte Konto jetzt mit Kontonamen und maskierter Referenz klar getrennt vom Zuordnungsziel.
- Monatsübersicht um einen Budget-Ist-Vergleich für Bereiche, Kategorien und Projekte erweitert; die Tabelle zeigt Plan, Prognose, Ist und Abweichung.
- Vergleichszeilen öffnen eine Inline-Detailansicht mit den passenden Planposten und Buchungen; Buchungen zeigen den zugeordneten Teilbetrag.
- Monatsverlauf proportional skaliert und den zugänglichen Chart-Inhalt gegen sichtbaren Textüberlauf abgesichert.

## [0.6.0] – 2026-09-17
- Buchungen können in der Prüfliste und der Ansicht übernommener Buchungen per Checkbox einzeln oder vollständig ausgewählt und dauerhaft gelöscht werden.

## [0.5.0] – 2026-09-17

- Eindeutige, gültige Regeltreffer werden beim Import automatisch übernommen; gleichrangige Regelkonflikte und ungeklärte Treffer bleiben in der Prüfliste.
- Die Prüfliste bietet `Regeln erneut anwenden`, um nach neuen oder geänderten Regeln offene Buchungen erneut zu prüfen.
- Übernommene Buchungen sind in einer eigenen Ansicht vollständig einsehbar; automatische Zuordnungen speichern die zutreffende Regel als Snapshot mit Treffergrund.
- Eine Zuordnung kann rückgängig gemacht werden und landet wieder als ungeklärte Buchung in der Prüfliste.

## [0.4.1] – 2026-09-17

- Zahlungsempfänger in Regeln optional gemacht, damit importierte Buchungen ohne getrennt gelieferten Empfänger als Konto- oder Verwendungszweckregel gespeichert werden können
- Prüfliste zeigt Zahlungsempfänger und Verwendungszweck getrennt und kennzeichnet fehlende Zahlungsempfänger ausdrücklich
- Globale Feedbackmeldungen erscheinen in allen Ansichten als kurzlebiger, zugänglicher Popup-Presenter mit explizitem Schließen und Browser-Fallback.
- Der interne Zielwert `household` wird in der Oberfläche überall als „Haushalt“ angezeigt; API- und Speicherwerte bleiben unverändert.
- Excel-Bestätigungsfeedback bleibt nach dem Aktualisieren der Monatsübersicht erhalten.
- Monatsverlaufsdiagramm erhält auf großen und kleinen Ansichten mehr vertikalen Raum.

## [0.4.0] – 2026-09-17

- Regelverwaltung für Buchungsvorschläge mit aktiven, deaktivierten und priorisierten Regeln ergänzt
- Konto- und Zahlungsempfänger-Matching präzisiert: Finanzplaner trimmt und normalisiert Konto-IDs und vergleicht sie anschließend exakt. Beim Zahlungsempfänger normalisiert Finanzplaner den Leerraum, vergleicht den vollständigen Text exakt und ignoriert die Groß- und Kleinschreibung; der Verwendungszweckfilter bleibt optional
- Vorschläge mit höchster Priorität und ein sichtbarer Konfliktstatus bei gleicher Priorität ergänzt
- `Vorschlag übernehmen` übernimmt die Aufteilung nur in den Entwurf; `Aufteilung speichern` verlangt die ausdrückliche Bestätigung
- `Als Regel speichern` erstellt aus einer bestätigten Buchung eine prüfbare Regelvorlage; Regeländerungen wirken nicht rückwirkend auf bestätigte Aufteilungen
- Regelverarbeitung bleibt lokal; Kontodaten erscheinen in Panel und API nur maskiert
- Opaque IDs bleiben an der Maskierungsgrenze erhalten; lange Buchungstexte und ungültige Spitzenregeln werden beim Matching korrekt behandelt, mit Begründung der tatsächlich verwendeten Bedingungen
- Regelgrenzen für Text, Priorität und Prozentgenauigkeit in API und Formular angeglichen; korrigierte Vorlagen aus bestätigten Buchungen lassen sich ausdrücklich speichern
- Energie, Kalender, Aufgaben, Haushalt und Personen als nutzbare Übersichtsansichten ergänzt
- Mehrere MT940- und CAMT.053-Buchungsdateien können gemeinsam als geprüftes ZIP importiert werden
- ZIP-Bankimporte erlauben bis zu 500 Dateien für umfangreiche Jahresimporte

## [0.3.4] – 2026-09-16

- Live-Dashboard ergänzt um echte Haushalts-, Bereichs- und Kategorieauswertungen sowie Monatsverlauf aus Planposten, Buchungen und Futterprognosen
- Import → Zuordnung → Übersicht als durchgängigen API-Workflow abgesichert
- Ungespeicherte Änderungen werden beim Verlassen einer Bearbeitungsansicht und beim Schließen des Browsers geschützt

## [0.3.3] – 2026-09-16

- Planposten, Tiere, Futterprofile, Stammdaten und Konten starten mit einer tabellarischen Übersichtsansicht
- Editierformulare werden erst nach „Bearbeiten“ oder „Anlegen“ geöffnet und führen nach dem Speichern zurück zur Übersicht
- Tabellen nutzen semantische Spaltenüberschriften, zugängliche Captions und responsive horizontale Darstellung

## [0.3.2] – 2026-09-16

- Tier-Neuanlage bleibt nach erfolgreichem Speichern wieder aktiv
- SVG-Icons stehen in Buttons aller Ansichten neben dem jeweiligen Text
- Verwaltungsansichten nutzen die verfügbare Inhaltsbreite; Header-Aktionen werden am rechten Rand ausgerichtet

## [0.3.1] – 2026-09-16

- Planposten-Ansicht mit authentifiziertem CRUD-API, Rhythmus, Fälligkeit und Gültigkeitszeitraum ergänzt
- Planposten werden beim Archivieren deaktiviert und bleiben für eine spätere Reaktivierung erhalten
- lokale Tierprofile mit stabilem Schlüssel, Tier-Typ und reversibler Archivierung ergänzt
- optionale Tierreferenzen in Planposten und Buchungsaufteilungen ergänzt; historische Namen bleiben als Snapshot erhalten
- Bereiche in Aufteilungen sind frei benennbar und nicht mehr auf eine feste Whitelist begrenzt
- Futterprofile mit Verpackungseinheit, Kaufkosten, Verbrauchsintervall und Vorwarnfenster ergänzt
- bestätigte Futterkäufe, durchschnittliche Kaufabstände und Status für die nächste Kaufprognose ergänzt
- erwartete Futterkäufe als einmaliges Ereignis in die Monatsprognose sowie als HA-Sensor aufgenommen
- Futter-Erinnerungsstatus als automationstauglichen Binary-Sensor und Kaufbestätigungs-Service ergänzt
- Kategorien, Bereiche und Projekte als lokal verwaltete Stammdaten mit stabilen IDs und Namens-Snapshots ergänzt
- Planposten und Buchungsaufteilungen auf katalogisierte Zuordnungen migriert; archivierte Einträge bleiben historisch lesbar

## [0.3.0] – 2026-09-15

- Konten bei CAMT.053- und MT940-Importen automatisch erkannt und bestehenden Buchungen stabil zugeordnet
- Kontenansicht für Anzeigename, mehrere Home-Assistant-Kontoinhaber und Archivstatus ergänzt
- bestätigungspflichtige Buchungsaufteilungen mit frei änderbaren, centgenauen Beträgen sowie Ziel, Bereich, Kategorie und Projekt eingeführt
- gemeinsame Ausgaben als `household` mit optionalem Bereich `Hunde` modelliert, ohne Kontoinhaber automatisch als Buchungsziele zu übernehmen
- vollständige IBANs an API-Grenzen maskiert und Klartextfehler im Panel lesbar gemacht

## [0.2.3] – 2026-09-15

- statische Panel-Dateien je Release über einen eigenen URL-Pfad ausgeliefert, damit Browser- und Proxy-Caches keine ältere Oberfläche weiterverwenden

## [0.2.2] – 2026-09-15

- authentifizierte Panel-API-Aufrufe für Excel-, Bankimport und Prüfliste repariert

## [0.2.1] – 2026-09-15

- HACS- und Home-Assistant-Branding-Assets ergänzt
- README um eine visuelle Produktdarstellung erweitert

## [0.2.0] – 2026-09-15

- Excel-Finanzplanvorlage mit Vorschau, Warnungen und bestätigungsgebundener Übernahme
- positive Planbeträge mit Richtung `income`, `expense` oder `saving`
- Zuordnungsvorschläge für Gehalt, PV-Anlage, Hunde, Urlaubsgeld und EMX
- Rücksprung aus dem Panel zur normalen Home-Assistant-Oberfläche inklusive URL-Unterpfad

## [0.1.1] – 2026-09-14

- HACS-Installation auf den normalen GitHub-Quellarchiv-Download umgestellt
- fehlerhafte Abhängigkeit von einem nicht vorhandenen `finanzplaner.zip`-Release-Asset entfernt

## [0.1.0] – 2026-09-14

Erste vorbereitete vertikale Version:

- HACS- und Home-Assistant-Integrationsstruktur
- native Übersicht für Planung, Prognose, Ist und ungeklärte Buchungen
- MT940- und CAMT.053-Import mit Duplikaterkennung
- Home-Assistant-Personen als Zuordnungsziele
- Mehrfachzuordnung auf Personen, Haushalt und den Bereich Hunde
- persistenter lokaler Speicher und zentrale HA-Sensoren
- visuelles Konzept „Statusfeld mit Prüfstreifen"

[0.1.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.1.0
[0.1.1]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.1.1
[0.2.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.2.0
[0.2.1]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.2.1
[0.2.2]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.2.2
[0.2.3]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.2.3
[0.3.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.3.0
[0.3.1]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.3.1
[0.3.2]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.3.2
[0.3.3]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.3.3
[0.3.4]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.3.4
[0.4.1]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.4.1
[0.4.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.4.0
[0.12.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.12.0
[0.13.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.13.0
[0.13.1]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.13.1
[0.14.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.14.0
[0.15.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.15.0
[0.16.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.16.0
[0.18.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.18.0
[0.19.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.19.0
[0.20.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.20.0
[0.21.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.21.0
[0.20.2]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.20.2
[0.20.1]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.20.1
[0.17.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.17.0
[0.11.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.11.0
[0.10.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.10.0
[0.9.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.9.0
[0.8.1]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.8.1
[0.8.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.8.0
[0.7.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.7.0
[0.6.0]: https://github.com/ThePatzen/ha-finanzplaner/releases/tag/v0.6.0
