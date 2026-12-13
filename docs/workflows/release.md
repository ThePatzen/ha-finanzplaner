# Releaseworkflow

Ein Release folgt genau dieser Reihenfolge:

1. Ausdrückliche Release-Autorisierung bestätigen.
2. `custom_components/finanzplaner/manifest.json` und `CHANGELOG.md` auf
   dieselbe Semantic-Version aktualisieren.
3. Die vollständige Prüfsuite ausführen und `git diff --check` prüfen. Vor der
   Erstellung eines Versions-Tags müssen alle lokalen Prüfungen erfolgreich
   abgeschlossen sein: `scripts/check-full` muss mit Status 0 enden. Ein
   fehlgeschlagener, übersprungener oder wegen einer fehlenden Laufzeit nicht
   ausgeführter Test blockiert Tag und Release.
4. Die geprüften Manifest- und Changelog-Änderungen committen und diesen
   Commit als Release-Commit festhalten.
5. Am Release-Commit `hacs.json`, Manifest, Changelog und die Paketstruktur
   unter `custom_components/finanzplaner/` einschließlich `brand/icon.png`
   und `brand/icon@2x.png` prüfen. Den autorisierten Commit pushen und im
   Workflow **Validate** die Tests, beide Home-Assistant-Versionen, HACS und
   Hassfest prüfen. Keine HACS-Prüfung mit `ignore` deaktivieren.
6. Erst nach erfolgreicher Prüfung den passenden lokalen Tag
   `vMAJOR.MINOR.PATCH` auf dem festgehaltenen Release-Commit erstellen.
7. Tag-Ziel mit dem Release-Commit vergleichen, Tag pushen und den Workflow
   für den Tag prüfen. Anschließend das vollständige GitHub-Release mit den
   Änderungshinweisen veröffentlichen. Tag, Commit und Release erneut abgleichen.

GitHub-Befehle, Pushes und die Veröffentlichung eines Releases erfordern
ausdrückliche Autorisierung und die erforderliche externe Freigabe.

Für die erstmalige [Katalogaufnahme](https://contributors.home-assistant.io/marketplace/guides/catalog/)
die Repository-Beschreibung, Themen und aktivierte Issues prüfen. Die Vorlage
von `hacs/default` verlangt Links zum vollständigen Release und zu den
erfolgreichen HACS- und Hassfest-Läufen vor der Veröffentlichung. Den Eintrag
`ThePatzen/ha-finanzplaner` in der Datei `integration` alphabetisch einsortieren.
Die Einreichung ist ein separater Schritt.

Die Harness-Arbeit selbst ändert keine Versionsmetadaten und veröffentlicht
nichts.
