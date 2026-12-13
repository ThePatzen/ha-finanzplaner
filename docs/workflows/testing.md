# Prüfworkflow

Die passende Prüfung richtet sich nach dem Änderungsumfang:

| Change scope | Required entrypoint |
| --- | --- |
| Markdown or skill-only change | `scripts/check-fast` plus `git diff --check` |
| One Python module or backend behavior | `scripts/test-file tests/<matching-file>.py` plus `scripts/check-fast` |
| Frontend helper or panel behavior | `scripts/test-file custom_components/finanzplaner/frontend/panel-utils.test.mjs` plus `node --check custom_components/finanzplaner/frontend/panel.js` |
| Storage, import, API, or cross-cutting behavior | `scripts/check-full` |
| Release preparation | `scripts/check-full` plus the release workflow document |

Für einzelne Backendmodule wird `<matching-file>.py` durch das passende
Testmodul unter `tests/` ersetzt. Die Prüfmatrix ist risikobasiert: Der
kleinste passende Einstiegspunkt wird ergänzt, wenn der Änderungsumfang eine
breitere Prüfung verlangt.

Fehlt Node.js, beenden Node-abhängige Prüfungen den Lauf mit Status 2. Das ist
als Umgebungsbeschränkung zu melden; es darf nicht als bestandene Frontend-
Prüfung ausgegeben werden.

## Test mit Home Assistant

Die GitHub-Action [Validate](../../.github/workflows/validate.yml) führt zusätzlich
zur lokalen Suite HACS, Hassfest und zwei isolierte Home-Assistant-Tests aus.
Für die Mindestversion 2024.7.0 verwende Python 3.12. Für 2026.12.2 mit
Marketplace verwende Python 3.14. Jede Version benötigt eine eigene Umgebung.

```bash
python3.12 -m venv .venv/minimum
.venv/minimum/bin/python -m pip install -r scripts/ha-2024.7.0.txt
.venv/minimum/bin/python scripts/test-home-assistant.py

python3.14 -m venv .venv/marketplace
.venv/marketplace/bin/python -m pip install -r scripts/ha-2026.12.2.txt
.venv/marketplace/bin/python scripts/test-home-assistant.py
```

Der Test startet Home Assistant mit einem leeren temporären Verzeichnis auf
`127.0.0.1`. Er prüft die Einrichtung, die Freigabe und den Entzug
des Zugriffs, alle Finanz-API-Routen, den Service und die Sichtbarkeit aller
14 Entitäten für gesperrte Benutzer. Er prüft außerdem die Panel-Dateien,
zweimaliges Neuladen und Entladen.
Die neuere Umgebung prüft zusätzlich die Seitenleiste bei Freigabe, Entzug,
Benutzeranlage und Rollenwechsel sowie die lokale Paketerkennung mit dem
Marketplace-Code dieser Version. Der Test lädt keine Daten von GitHub und
greift auf keine bestehende Home-Assistant-Installation zu.

Beim Aktualisieren der Testmatrix die passenden Frontend- und Pillow-Versionen
von Home Assistant übernehmen. Der Test der Paketerkennung verwendet interne
Marketplace-Methoden. Prüfe diese beim Versionswechsel mit.
