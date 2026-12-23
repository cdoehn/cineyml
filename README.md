# CineYML

[![Entwicklung auf dev](https://github.com/cdoehn/cineyml/actions/workflows/development.yml/badge.svg?branch=dev&event=push)](https://github.com/cdoehn/cineyml/actions/workflows/development.yml?query=branch%3Adev)
[![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Ubuntu 26.04 LTS](https://img.shields.io/badge/Ubuntu-26.04%20LTS-E95420?logo=ubuntu&logoColor=white)](#installation)
[![FFmpeg 8.0.1](https://img.shields.io/badge/FFmpeg-8.0.1-237A34?logo=ffmpeg&logoColor=white)](#umgebung-pruefen)
[![SpecRoad 1.2.0](https://img.shields.io/badge/SpecRoad-1.2.0-5937A4)](spec/README.md)

CineYML soll aus einem Drehbuch, einer Schnittliste und lokalen Medien einen Film machen. Die Schnittliste legt fest, was wann zu sehen und zu hören ist. So lässt sich eine Szene umstellen, ohne dafür Bilddateien umzubenennen oder die Tonspur von Hand zu verschieben.

> **Entwicklungsstand auf `dev` · 1.0.0.dev1**
>
> Du kannst das Paket installieren, die Hilfe öffnen und deine Medienwerkzeuge prüfen. Die Filmbefehle sind im Anschluss als **geplant** beschrieben. In dieser Fassung kannst du noch keinen Film rendern.

[Installation](#installation) · [Verfügbare Befehle](#verfuegbar) · [Filmprojekt ab 1.0](#filmprojekt) · [Beispiel am Bahnhof](#bahnhof) · [Produktion ab 1.1](#produktion) · [Entwicklung und CI](#entwicklung)

## Installation

Verwende Ubuntu 26.04 LTS und das mitgelieferte Python 3.14.x. Die virtuelle Umgebung hält die Python-Pakete des Werkzeugs getrennt vom System. Das Ubuntu-Paket `ffmpeg` liefert beide benötigten Programme. Reguläre Ubuntu-Aktualisierungen sind vorgesehen.

```bash
sudo apt update
sudo apt install git python3.14-venv ffmpeg
git clone --branch dev https://github.com/cdoehn/cineyml.git
cd cineyml
/usr/bin/python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install .
cineyml --version
cineyml doctor
```

Falls du das Repository schon hast, beginne in dessen Stammverzeichnis mit dem Anlegen der Umgebung. Öffnest du später ein neues Terminal, genügt dort `source .venv/bin/activate`. Danach funktioniert `cineyml` auch außerhalb des Quellordners. Mit `deactivate` verlässt du die Umgebung.

<a id="verfuegbar"></a>
## Heute verfügbare CLI

| Aufruf | Wirkung |
| --- | --- |
| `cineyml -h` oder `cineyml --help` | Zeigt die deutschen Hilfetexte und alle installierten Befehle. Funktioniert auch ohne Filmprojekt und ohne FFmpeg. |
| `cineyml --version` | Zeigt die Version des installierten Python-Pakets. |
| `cineyml doctor -h` oder `cineyml doctor --help` | Erklärt den Umgebungsbericht und seine Optionen. |
| `cineyml doctor` | Zeigt die Python-Version und fragt `ffmpeg` und `ffprobe` aus dem `PATH` einzeln mit `-version` ab. Der Bericht ist standardmäßig lesbarer Text. |
| `cineyml doctor --json` | Gibt denselben Befund als ein JSON-Objekt mit englischen Schlüsseln auf der Standardausgabe aus. Die Option steht hinter `doctor`. |

<a id="umgebung-pruefen"></a>
### Umgebung prüfen

`ffmpeg` verarbeitet Bild und Ton. `ffprobe` liest technische Eigenschaften einer Mediendatei. `doctor` prüft, ob beide Programme antworten. Die Filter und Encoder für einen bestimmten Schnitt werden erst vor der jeweiligen Ausgabe relevant. Der Umgebungsbericht öffnet kein Projekt und ändert keine Dateien.

Eine erfolgreiche Prüfung kann so aussehen.

```text
Python    3.14.4
ffmpeg    8.0.1-3ubuntu2
ffprobe   8.0.1-3ubuntu2
```

Mit `--json` erhältst du beispielsweise bei fehlendem `ffprobe` folgenden Bericht.

```json
{
  "ok": false,
  "python": "3.14.4",
  "ffmpeg": {"status": "ok", "version": "8.0.1-3ubuntu2"},
  "ffprobe": {"status": "missing", "version": null}
}
```

| Status im Bericht | Bedeutung und Abhilfe |
| --- | --- |
| `ok` | Die Versionsabfrage war erfolgreich. |
| `missing` | Das Programm fehlt im `PATH`. Prüfe mit `command -v ffmpeg` und `command -v ffprobe`, welche Programme das Terminal findet. |
| `failed` | Der Start, der Rückgabecode oder die Versionsausgabe war fehlerhaft. Prüfe das betreffende Programm mit `-version` und die Paketinstallation. |
| `timeout` | Das Programm hat innerhalb von fünf Sekunden keine vollständige Antwort geliefert. Prüfe, welches Programm im `PATH` zuerst gefunden wird. |

Der **Exitcode** ist `0` bei Erfolg, `1` bei mindestens einem fehlerhaften Werkzeug und `2` bei falschen oder fehlenden Argumenten. In Bash zeigt `echo $?` direkt nach dem Aufruf den letzten Exitcode. Bei einem Aufruffehler steht der Hinweis auf dem Fehlerkanal. Der Text wiederholt keine möglicherweise vertraulichen Argumente.

<a id="filmprojekt"></a>
## Geplant für 1.0 · Lokaler Filmschnitt

Die folgenden Beispiele beschreiben die Schnittstelle aus der [Spezifikation](spec/generated/CineYML.html). `<…>` steht für einen einzusetzenden Wert und `[…]` für einen optionalen Teil. Die Klammern gehören nicht zur Eingabe. Alle Pfade in den YAML-Dateien beziehen sich auf das Verzeichnis mit `cineyml.yml`.

### Projekt anlegen und prüfen

| Aufruf oder Option | Bedeutung |
| --- | --- |
| `cineyml init <directory>` | Legt einen neuen Film im neuen oder leeren Zielordner an. Erzeugt ein eigenes Git-Repository, die YAML-Dateien und Ausschlussregeln. Bestehende Inhalte bleiben erhalten. Es gibt keinen automatischen Commit. |
| `cineyml --project <directory> <command>` | Wählt vor einem Projektbefehl den Ordner mit `cineyml.yml` aus. Relative und absolute Ordnerangaben sind möglich. Ohne Angabe sucht CineYML im aktuellen Ordner und aufwärts nach dem nächsten Projekt. `init` verwendet sein eigenes Ziel. |
| `cineyml validate [project-directory] [--full]` | Prüft das gewählte Projekt. Nur hier ist der Projektordner auch als Positionsargument zulässig. Zusammen mit `--project` wäre das eine doppelte Angabe und damit ein Fehler. Eine leere Timeline führt zu einem Hinweis. |
| `--full` | Ergänzt bei `validate` die Prüfung von Größe und SHA-256 aller registrierten Kandidaten, auch ungenutzter früherer Varianten. Die normale Prüfung umfasst bereits Pfade, Zuordnungen, Dateiexistenz und Medientyp. |
| `--json` | Gibt Listen und Statusberichte mit englischen Schlüsseln aus, beispielsweise `cineyml asset list --json`. Ohne diese Option erscheinen die Meldungen auf Deutsch. |

Die drei folgenden Prüfungen wählen denselben Film. Die letzte vergleicht zusätzlich alle Kandidaten mit ihren registrierten Prüfsummen.

```bash
cineyml init bahnhof
cineyml validate bahnhof
cineyml --project bahnhof validate
cd bahnhof
cineyml validate --full
```

Das [Projektformat](spec/generated/CineYML.html#cy-02-08) heißt bereits bei Produktversion 1.0 `cineyml_version: "1.1"`. Ein neues Projekt beginnt mit 1920 × 1080 Pixeln, 25 Bildern pro Sekunde, 48 kHz und `strict: false`.

```text
bahnhof/
├── cineyml.yml          Projekt-ID, Titel, Verweise und Ausgabeprofil
├── screenplay.yml       Filmidee, Figuren, Szenen und Dialog
├── timeline.yml         Schnittfolge und Verweise auf Szenenteile
├── assets/
│   ├── manifest.yml     Kandidaten, Herkunft, Prüfsummen und Entscheidungen
│   └── media/           Lokale Bilder, Videos und Tonaufnahmen
├── output/              Vorschauen und fertige Filme
└── .gitignore           Ausschlüsse des Filmprojekts
```

**Projektgrenze.** Ein gespeicherter absoluter Pfad oder ein Verweis, der über `..` oder einen symbolischen Link nach außen führt, ist ein Fehler. Das gilt auch bei `strict: false` und ohne `--full`. Externe Dateien gelangen über `asset import` als Kopie ins Projekt.

**Git.** Texte und Verweise bleiben versionierbar. Sämtliche Medien, Kandidaten, Vorschauen, Ausgaben und Caches bleiben lokal. Das gilt auch für umbenannte Dateien und andere Medienordner. Die Prüfung kontrolliert den Git-Index und die Ausschlussregeln. Sie verändert weder Originale noch den Index.

### Drehbuch und Schnitt

| Aufruf | Was du siehst |
| --- | --- |
| `cineyml screenplay list` | Szenen des Drehbuchs in ihrer erzählerischen Reihenfolge. |
| `cineyml screenplay show <scene-id>` | Angaben zu einer Szene, etwa `cineyml screenplay show scene-001`. |
| `cineyml storyboard` | Die tatsächlich angeordnete Shotfolge mit Szenen- und Shot-IDs, Beschreibungen, Dauer, Asset und offenen Bildern. Schon vor dem ersten Import helfen die Bildbeschreibungen. |

Die sechs Ebenen reichen von der Filmidee über Akt, Sequenz, Szene und Beat bis zum **Shot**. Ein Shot ist eine renderbare Einstellung. Akte, Sequenzen und Beats sind optional. Für längere Szenen kannst du die Einstellungen in Unterordnern verteilen. In `timeline.yml` bestimmt die Reihenfolge der Verweise den Schnitt.

```yaml
timeline:
  - include: scenes/bahnhof/platz.yml
  - include: scenes/bahnhof/blick.yml
```

Vertausche die beiden Einträge, um den Blick vor die Totale zu schneiden. Übergänge können über diese Dateigrenze hinweg wirken. Beim Umschnitt werden die neuen Nachbarn und ihre Überlappungen geprüft. Ein Dateiname legt keine Reihenfolge fest.

### Material importieren, auswählen und freigeben

Ein Asset ist der Platz für ein benötigtes Bild, Video oder Geräusch. Ein Kandidat ist eine konkrete Datei für diesen Platz. So kannst du ein zweites Bild ausprobieren und das bisher freigegebene weiter im Film verwenden.

| Aufruf | Wirkung |
| --- | --- |
| `cineyml asset list` | Zeigt die bekannten Assets und ihren Bearbeitungsstand. |
| `cineyml asset show <asset-id>` | Zeigt die Varianten eines Assets mit ihren IDs sowie Auswahl und Freigabe getrennt. |
| `cineyml asset import <asset-id> <file>` | Übernimmt eine Datei für ein zuvor deklariertes Asset. Registriert eine neue Variante und gibt deren ID aus. Das Original bleibt erhalten. |
| `cineyml asset select <asset-id> <candidate-id>` | Markiert den genannten Kandidaten als menschliche Auswahl. Die bisherige Freigabe gilt weiterhin. |
| `cineyml asset approve <asset-id>` | Prüft die ausgewählte Datei und gibt genau diese Variante frei. Bei fehlender Auswahl oder beschädigter Datei bleibt die frühere Freigabe erhalten. |

### Vorschau und fertiger Film

| Aufruf | Quellen und Standardziel |
| --- | --- |
| `cineyml render --animatic` | Rendert eine eigene Vorschau nach `output/film.animatic.mp4`. Nur hier kann ein Bild-Shot mit `preview_candidate` ausdrücklich einen Entwurf verwenden. Sonst gelten die normalen Quellen. |
| `cineyml render` | Rendert den Film nach `output/film.mp4`. Bei Assets zählen die Freigaben. Eine bloße Auswahl oder ein Vorschaukandidat ändert den Film nicht. |

Vor der Ausgabe prüft CineYML die Integrität der verwendeten Quellen. Ein Fehler muss Originale und die letzte erfolgreiche Ausgabe erhalten. Die Vorschau verwendet denselben Schnitt und dieselbe Zeitrechnung wie der Film.

<a id="bahnhof"></a>
### Beispiel · Sechs Sekunden am Bahnhof

Im [vollständigen Beispiel](spec/generated/CineYML.html#kapitel-01) wartet Mara nachts am Bahnhof. Die Totale dauert vier Sekunden, die Nahaufnahme drei. Eine Sekunde überblenden sie sich. Der Schnitt hat damit **sechs Sekunden und 150 Bilder**. Bei Sekunde 3,4 ertönt ein Gong und die Kamera wackelt kurz.

1. Lege im Projekt `bahnhof` die Szene, die beiden Bild-Assets und die Timeline aus dem Beispiel an. Lasse die Vorschau-IDs zunächst weg. Ein Mensch oder Codex kann die Bilder extern erstellen. CineYML 1.x ruft die Bildgenerierung von ChatGPT selbst nicht auf.
2. Lege den Gong unter `assets/media/sounds/gong.wav` ab. Falls du die Szene stumm planst, lasse den `sfx`-Eintrag weg. Importiere die Bilder aus dem benachbarten Ordner `material`.

```bash
cineyml storyboard
cineyml asset import station-wide ../material/vorplatz.png
cineyml asset import mara-close ../material/mara.png
cineyml asset show station-wide
cineyml asset show mara-close
```

3. Trage die ausgegebenen Kandidaten-IDs als `preview_candidate` bei den jeweiligen Shots ein. Prüfe das Projekt mit `cineyml validate --full` und erstelle die Vorschau mit `cineyml render --animatic`.
4. Nach der Sichtung wählt ein Mensch die Bilder aus und gibt sie einzeln frei. Ersetze die folgenden Beispiel-IDs durch die IDs deiner Importe.

```bash
cineyml asset select station-wide cand-wide-01
cineyml asset approve station-wide
cineyml asset select mara-close cand-close-01
cineyml asset approve mara-close
cineyml render
```

### Kompatibilität mit Einzelfilmen

Der Schritt [1.0-16](spec/generated/CineYML-Implementierungsplan.html#p-1-0-16) sieht auch die bisherigen Einzelfilme vor. Diese Aufrufe verwenden eigene Positionsargumente und kein `--project`.

| Geplanter Aufruf | Zweck |
| --- | --- |
| `python3 example/build_example.py` | Erzeugt die lokalen Medien der Demo. |
| `./render.sh example/demo.yml` | Rendert die angegebene Einzelfilmdatei mit `project` und `timeline`. |
| `python3 cineyml.py example/demo.yml` | Startet denselben Einzelfilm direkt über Python 3.14. |
| `./lufs.sh example/assets/audio` | Untersucht WAV-Dateien im genannten Ordner und meldet Dauer, integrierte Lautheit und Peak. |

<a id="produktion"></a>
## Geplant ab 1.1 · Medienproduktion

Ein Prompt beschreibt das gewünschte Ergebnis. Ein Auftrag verbindet Eingaben, Ziel-Asset und Verfahren. Ein Lauf protokolliert die konkrete Ausführung. Lokale Synthese mit Csound verwendet eine separate `.csd`-Datei. Für bereits vorhandenen Ton ist Csound entbehrlich.

| Aufruf | Zweck und Folgen |
| --- | --- |
| `cineyml prompt list` | Listet die beschriebenen Prompts auf. |
| `cineyml prompt show <prompt-id>` | Zeigt einen einzelnen Prompt anhand seiner Kennung. |
| `cineyml job list` | Listet die definierten Produktionsaufträge auf. |
| `cineyml job show <job-id>` | Zeigt Eingaben und Ziel des Auftrags. |
| `cineyml generate <job-id> --dry-run` | Prüft und zeigt die konkrete Anfrage mit Eingaben, Adapter, Parametern, Kandidatenzahl und gegebenenfalls Budget. Dabei wird kein Auftrag versandt und kein Klangprogramm ausgeführt. |
| `cineyml generate <job-id>` | Startet die Ausführung. Onlineaufträge können Geld kosten. Erfolgreiche Ergebnisse werden als Kandidaten registriert. Auswahl und Freigabe bleiben getrennt. |
| `cineyml run status <run-id>` | Zeigt den Laufzustand. Mit `--json` ist der Bericht maschinenlesbar. |
| `cineyml run costs` | Trennt gemeldete Kosten, Schätzungen und offene Beträge nach Währung, Dienst, Auftrag und Lauf. Unbekannte Preise bleiben sichtbar. |
| `cineyml run resume <run-id>` | Prüft bereits gesendete Aufträge beim ursprünglichen Konto und holt ausstehende Ergebnisse ab. Eine ungeklärte Bestellung wird nicht blind erneut versandt. |

Ein Beispiel für einen Probelauf ist `cineyml generate station-wide --dry-run`, wenn der Auftrag im Filmprojekt `station-wide` heißt. Die tatsächliche Ausführung ist ein eigener, bewusster Schritt.

<a id="entwicklung"></a>
## Entwicklung und CI

Der Entwicklungszweig ist `dev`. Installiere für die Mitarbeit in der aktivierten Umgebung auch die Prüfwerkzeuge. Führe die Tests nach jeder Änderung mit dem frisch installierten Paket aus.

```bash
python -m pip install '.[dev]'
ruff format --check src tests tools
ruff check src tests tools
python -m unittest discover -s tests -v
```

Der [GitHub-Actions-Workflow](.github/workflows/development.yml) prüft das installierte Paket und die Dokumentation bei Pushes auf `dev` und Pull Requests gegen `dev`. Der erste Badge zeigt den [Push-Status für dev](https://github.com/cdoehn/cineyml/actions/workflows/development.yml?query=branch%3Adev+event%3Apush). Die übrigen Badges benennen die Zielumgebung und den verwendeten SpecRoad-Stand.

### Spezifikation und Plan lesen

Das [native SpecRoad-Projekt](spec/specroad.json) ist die fachliche Quelle. Die [Quellen des Plans](spec/spec/implementation-plans/SR-IPLAN-5T0GDQNMT2P47DQMRC8V8W6BEH.md) enthalten die Voraussetzungen und Abnahmekriterien. Öffne nach dem Klonen die beiden HTML-Dateien im Browser. Sie funktionieren offline und verweisen aufeinander.

- [Produktspezifikation](spec/generated/CineYML.html) mit Versionsfilter, Anforderungen und Prüffällen
- [Implementierungsplan](spec/generated/CineYML-Implementierungsplan.html) mit Fortschritt und Abhängigkeiten
- [SpecRoad-Befehle für Prüfung und Export](spec/README.md) und [Regeln für die Mitarbeit](AGENTS.md)
