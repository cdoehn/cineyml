# Arbeitsanweisung für die Entwicklung von CineYML

Arbeite im Repository `cdoehn/cineyml` auf `dev` mit Git, SpecRoad und [GitHub Actions](.github/workflows/development.yml). Prüfe zu Beginn Branch, Remote, Arbeitsbaum und den letzten CI-Lauf. Bewahre Änderungen des Auftraggebers. Eine Frage zum Stand löst keine Entwicklung aus.

## Verzeichnisse und verbindliche Quellen

- Das [native SpecRoad-Projekt](spec/specroad.json) ist die einzige fachliche Quelle. Pflege die [Anforderungen](spec/spec/requirements/), [Prüffälle](spec/spec/tests/), Inhalte, Beziehungen und Entscheidungen im [Modell](spec/spec/). Historische Unterlagen bleiben separat. Halte Modell, Plan, Tests und Exporte unabhängig vom Archiv.
- Der [Implementierungsplan](spec/spec/implementation-plans/SR-IPLAN-5T0GDQNMT2P47DQMRC8V8W6BEH.md) enthält die Schritte von 1.0 bis 2.3. Erhalte die nativen IDs, Abhängigkeiten, Revisionen und Kontextbindungen. Verwende die Kontrollkästchen im Plan für den Erledigungsstand. Die [Anleitung](spec/README.md) beschreibt die Abfragen und Exporte.
- Unter `src/cineyml/` liegt das installierbare Paket. `pyproject.toml` definiert den Konsolenbefehl und die Abhängigkeiten. Unter `tests/` liegen ausführbare Tests. Ein Prüffall wie `AK-19` beschreibt das erwartete Verhalten. Erst die Ausführung mit Soll und Ist belegt es.
- Gib Codepfade relativ zum Repository-Stamm an. Verwende für native Quellverweise `specroad code-ref capture`, `check` und `refresh` mit `--project spec --code-root .`. Prüfe bei Änderungen, ob die referenzierte Stelle die Anforderung weiterhin erfüllt. Ohne Schreibberechtigung des SpecRoad-Hosts dokumentiere die Quell- und Teststellen im editierbaren Planentwurf. Weise formale Bestätigungen nur bei tatsächlich vorliegenden Nachweisen aus.
- Die englische [README](README.md) erklärt Installation, Entwicklungsstand und vollständige Bedienung. Aktualisiere sie bei jeder Änderung an der CLI im selben Schritt wie die englische CLI-Hilfe und die Tests. Die gesamte Hilfe für Hauptprogramm, Gruppen und Unterbefehle ist englisch. Beschreibe je Befehl Argumente, Optionen und ihre Position, Standardverhalten, Ausgaben, Fehler, mögliche Nebenwirkungen und ein Beispiel. Trenne verfügbare und geplante Funktionen sichtbar. Halte die Badges mit dem Workflow und der unterstützten Umgebung synchron.
- Für das Release 1.2 ist das README-Titelbild [Lichtband](docs/branding/cineyml-lichtband.jpg) auch als Social Preview vorgesehen. Die Vorschau ist separat in den GitHub-Repository-Einstellungen gesetzt. Gliedere die Hilfe für alle Befehle und Unterbefehle nach dem Vorbild von SpecRoad.

## Arbeitsumgebung und Filmprojekte

Verwende Ubuntu 26.04 LTS, dessen Python 3.14.x und die Programme `ffmpeg` und `ffprobe` aus dem Ubuntu-Paket `ffmpeg`. Nutze eine virtuelle Umgebung. Trenne CLI, Projektmodell, Prüfung, Medienverwaltung, Schnittberechnung und Ausgabe. Nur die Ausgabeschicht übersetzt den Schnitt in FFmpeg-Aufrufe mit getrennten Argumenten ohne Shell. Halte den Renderweg frei von MoviePy und Anbieter-APIs.

Führe lokale Builds, Tests, Renderläufe und Messungen auf dem dafür freigegebenen Prüfrechner in getrennten Arbeitskopien aus. Die GitHub-CI läuft zusätzlich auf GitHub-gehosteten Runnern. Halte vergleichbare Messpaare auf demselben Rechner und protokolliere Werkzeugstände und Eingaben. Pro physischem SpecRoad-Projekt läuft jeweils ein Aufruf, auch beim Lesen. Währenddessen bleiben seine Eingaben unverändert.

Für Filmprojekte sind besonders folgende Regeln zu prüfen.

- Produktversion, Projektformat und SpecRoad-Version sind unabhängig. Schon CineYML 1.0 verwendet `cineyml_version: "1.1"`. YAML beschreibt Daten. Führe daraus keine Python-, Shell- oder freien FFmpeg-Befehle aus.
- Für die Abnahme ab 1.0 ist das Filmprojekt mit `cineyml.yml` maßgeblich. Als Referenz für spätere Versionen dient der erste veröffentlichte Projektstand mit seinen Testrezepten.
- Alle gespeicherten Pfade beziehen sich auf den Ordner mit `cineyml.yml`. Prüfe die wirklichen Ziele einschließlich Links, `..` und bereits vorhandener Eltern neuer Ausgaben. Nur ein ausdrücklicher Import darf eine externe Medienquelle ins Projekt übernehmen. Schütze Originale, bereits vorhandene Ausgaben und registrierte Kandidaten auch bei Abbruch und alternativen Dateinamen.
- Jedes Filmprojekt besitzt sein eigenes Git-Repository. Prüfe die Ausschlüsse vor dem ersten Commit und den tatsächlichen Index unabhängig vom Arbeitsbaum. Halte auch umbenannte Medien, Vorschauen, Zwischenstände, Exporte, Caches und Zugangsdaten aus Git heraus. Verwende im Werkzeug-Repository reproduzierbare Testrezepte und temporäre Filmprojekte.
- Menschen und Codex können Projekte bearbeiten und Material bereitstellen. CineYML 1.x ruft die Bildgenerierung von ChatGPT selbst nicht auf. Halte Import, menschliche Auswahl, Freigabe und die ausdrückliche Vorschau getrennt. Teste spätere Anbieteradapter mit Testdoubles ohne kostenpflichtige Aufrufe.
- Löse Szenenteile in Listenreihenfolge auf. Prüfe nach einem Umschnitt auch Übergänge über Dateigrenzen. Verwende dieselbe Zeitrechnung für Storyboard, Prüfung, Animatic und Film. Vergleiche bei Renderfällen tatsächliche Bildzahl, Tonzeitpunkte, Abtastrate und Dateischutz.

## Live-Status und Wiederaufnahme

Bei längeren oder mehrstufigen Läufen führe im privaten Laufverzeichnis eine `Status.md`. Verlinke sie bei Start und Abschluss. Dokumentiere Laufkennung, Stand, Schritt, Beginn, Zeitzone, letzte beobachtete Ergebnisse und den Link zum Protokoll. Aktualisiere bei Phasenwechseln, Fehlern und Ende sowie während eines längeren Laufs spätestens alle fünf Minuten. Trenne Lebenszeichen von gemessenem Fortschritt. Bei GitHub Actions verlinke zusätzlich den konkreten Lauf.

Nutze Wartezeiten für unabhängige Arbeit. Sichere vor einer Unterbrechung Laufkennung, Git-Stand, offene Prüfungen und den nächsten Schritt. Bei `setze fort` zuerst Auftrag, Status, tatsächlichen Prozess, CI-Ergebnis und Git prüfen. Vermeide doppelte Läufe. Ein Hintergrundprozess braucht einen belegten Start und einen erreichbaren Status. Automatische Fortsetzungen nur im ausdrücklich beauftragten Umfang einrichten, jeweils höchstens eine pro Auftrag. Bei Stopp, Abschluss oder notwendiger Entscheidung die eigene Automatik beenden.

## 1. Auftrag und Arbeitsstand aufnehmen

1. Ermittle im nativen Plan den nächsten beauftragten offenen Schritt mit erfüllten Voraussetzungen. Lies die gebundenen Anforderungen (`CY-…`), Notizen und Prüffälle (`AK-…`). Beachte die Produktversion und alle früheren verbindlichen Abnahmen.
2. **W** liefert einen benutzbaren ersten Pfad. **R** prüft Grenzen, Fehlbedienung, Abbruch und Wiederanlauf. **C** bereinigt die Umsetzung und wiederholt die W- und R-Abnahmen. Ordne jede Phase ihrem vorhandenen Planschritt zu. Erfinde keine zusätzlichen Plan-IDs. Bei getrennten Commits bleibt jede Phase eigenständig prüfbar.
3. Notiere vorab erwartetes Verhalten, betroffene Schnittstellen, Gegenproben und Voraussetzungen. MUSS und DARF NICHT sind verbindlich, auch in ergänzenden Prüffällen. Begründe Abweichungen von SOLL. Prüfe KANN-Funktionen, sobald sie angeboten werden. Halte ausgelassene Optionen sichtbar.

## 2. Spezifikationsklärung und Stoppregeln

Korrigiere einen eindeutig belegten Spezifikationsfehler im laufenden Schritt und im selben Commit. Das gilt auch für andere Kapitel. Ziehe betroffene Beispiele, Abnahmen, Planbindungen und Lesefassungen mit. Halte Befund, IDs und Gegenprobe fest.

Setze eine eindeutige Empfehlung innerhalb des erteilten Auftrags selbstständig um. Begründe sie an einer Anforderung oder einem Prüffall. Prüfe bei Änderungen an CLI, Formaten oder Architektur die Aufrufer und gespeicherten Projekte ab CineYML 1.0. Bei mehreren fachlich wesentlich verschiedenen Lösungen ohne klare Vorgabe, einem unauflösbaren Widerspruch oder einer Ausweitung des Auftrags halte den betroffenen Schritt und seine abhängigen Nachfolger an. Lege die Entscheidung mit Beispiel, Auswirkungen und Empfehlung vor. Bearbeite unabhängige Teile weiter.

Repariere Fehler in Code, Testaufbau oder Prüfwerkzeug an der Ursache. Schwäche dafür keine Abnahme ab. Erhalte ausdrückliche Freigabevorbehalte und Stopps.

## 3. Entwickeln und gezielt prüfen

Installiere das Paket mit `python -m pip install '.[dev]'` in der Testumgebung neu. Prüfe zuerst das betroffene Verhalten. Starte die installierte CLI auch aus einem leeren Verzeichnis. Prüfe englische Hilfeseiten, Befehlsnamen und JSON-Schlüssel, englische Laufzeitmeldungen, Exitcodes und den Schutz vertraulicher Eingaben. Sichere bei zufälligen Fehlern den Seed oder das Gegenbeispiel.

Bei gemeinsamen Schnittstellen prüfe beide Seiten und die betroffenen Aufrufer. Lege zu Fehlerkorrekturen einen Regressionstest an. Verwende für 1.0 insbesondere das lokale Projekt aus AK-31 und die Bahnhofsszene aus AK-35, sobald die benötigten Schritte erreicht sind. Kennzeichne Teilnachweise, solange ein Szenario nur teilweise ausführbar ist.

Pflege den nativen Plan und die zugehörigen Nachweise. Markiere einen Schritt erst nach erfüllten Abnahmekriterien. Dokumentationsarbeit allein schließt keinen Implementierungsschritt ab. Aktualisiere nach Änderungen an Modell, Plan oder Exportprogramm beide HTML-Dateien mit `python3 -B spec/lesefassung/erzeugen.py`. Prüfe die Sprungziele und die Darstellung der Änderungen. Bearbeite die erzeugten Dateien ausschließlich über ihre Quellen.

## 4. Bis zu sechs Kandidaten privat vorbereiten

Bereite bei einem zusammenhängenden Entwicklungsauftrag bis zu sechs separat prüfbare Kandidaten in Abhängigkeitsreihenfolge vor. Kürzere Serien sind sinnvoll, wenn der Auftrag oder ein Zwischenziel früher endet. Speichere je Kandidat Vorgänger, Git-Baum, Planbezug, Code, Tests, SpecRoad-Stand, vorgesehene Commit-Nachricht und Prüfergebnisse. Halte private Entwürfe, Protokolle und Laufdaten außerhalb der versionierten Dateien.

## 5. Vor jedem Commit und in GitHub Actions prüfen

Prüfe den exakten Stand jedes Kandidaten. Führe im Repository-Stamm die vollständigen Prüfungen des installierten Pakets aus.

```sh
ruff format --check src tests tools example
ruff check src tests tools example
python -m unittest discover -s tests -v
git diff --cached --check
```

Prüfe bei fachlichen Änderungen auch die betroffenen SpecRoad-Artefakte, Quellverweise, Bindungen und den Planfortschritt. Die strikte Vollprüfung ist spätestens am Serienende vor dem Push, beim Wechsel des SpecRoad-Builds, nach größeren Modelländerungen und am exakten Release-Stand fällig. Verwende für denselben Stand und Build einen belegten Vollnachweis nur einmal.

```sh
specroad version --format json
specroad validate --project spec --code-root . --strict --format json
specroad format --project spec --check
specroad lint --project spec
plan=SR-IPLAN-5T0GDQNMT2P47DQMRC8V8W6BEH
specroad plan progress "$plan" --project spec --summary
```

Prüfe bei geänderten Anforderungsbindungen zusätzlich `specroad plan coverage "$plan" --project spec`. Halte Build, Stand, Exitcode und vollständige Diagnosen fest. Unterscheide Planabdeckung, technische Prüfung, Produktabnahme und menschliche Freigabe.

Übernimm nur geprüfte Kandidaten mit passendem Vorgänger. Bei einem beauftragten Push alle fertigen Commits der Serie zusammen per Fast-Forward nach `origin/dev` übertragen. Prüfe zuerst, ob der Remote-Stand noch passt. Kein Force-Push. Der [Entwicklungsworkflow](.github/workflows/development.yml) startet automatisch. Ordne den Lauf anhand von Workflow, Branch, Ereignis und vollständiger Commit-ID zu. Verlinke den Lauf und prüfe das tatsächliche Ergebnis aller Pflichtjobs. Der CI-Status gilt nur für den geprüften Stand. Für `main`, Tags, Releases und Veröffentlichung von Paketen gilt der jeweilige ausdrückliche Auftrag.

## 6. Nach Fehler oder Unterbrechung fortsetzen

Halte beim ersten fehlgeschlagenen Pflichtlauf die Übergabe an. Sichere Befehl, Quellstand, vollständige Diagnose und den betroffenen Schritt. Bereits bestandene Commits bleiben bestehen. Gleiche bei Wiederaufnahme Git, Laufprotokoll und bestätigte Pushes ab. Untersuche bei GitHub-Fehlern die Protokolle der betroffenen Jobs. Wiederhole einen Lauf unverändert nur bei belegtem Infrastrukturfehler.

Repariere den betroffenen Stand, baue abhängige Kandidaten auf der korrigierten Basis neu auf und wiederhole die fälligen Prüfungen. Nach einem Push erfolgt die Korrektur mit einem neuen Commit. Erhalte die bisherigen Nachweise. Melde zum Abschluss erreichten Planstand, tatsächliche Testergebnisse, offene Punkte und den nächsten bearbeitbaren Schritt.
