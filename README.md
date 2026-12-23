# ![CineYML](docs/branding/cineyml-lichtband.jpg)

[![Version 1.2.0](https://img.shields.io/badge/Release-1.2.0-176253)](https://github.com/cdoehn/cineyml/releases/tag/v1.2.0)
[![Prüfungen auf main](https://github.com/cdoehn/cineyml/actions/workflows/development.yml/badge.svg?branch=main&event=push)](https://github.com/cdoehn/cineyml/actions/workflows/development.yml?query=branch%3Amain)
[![Entwicklung auf dev](https://github.com/cdoehn/cineyml/actions/workflows/development.yml/badge.svg?branch=dev&event=push)](https://github.com/cdoehn/cineyml/actions/workflows/development.yml?query=branch%3Adev)
[![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Ubuntu 26.04 LTS](https://img.shields.io/badge/Ubuntu-26.04%20LTS-E95420?logo=ubuntu&logoColor=white)](#installation)
[![FFmpeg 8.0.1](https://img.shields.io/badge/FFmpeg-8.0.1-237A34?logo=ffmpeg&logoColor=white)](#umgebung-pruefen)
[![SpecRoad 1.2.0](https://img.shields.io/badge/SpecRoad-1.2.0-5937A4)](spec/README.md)

CineYML schneidet aus lokalen Bildern, Videos und Tonaufnahmen einen Film. Im Drehbuch beschreibst du die Geschichte. Die Schnittliste legt fest, was wann zu sehen und zu hören ist. Verschiebe eine Szene, prüfe die Anschlüsse im bebilderten Storyboard und rendere nur die Passage, die du dir ansehen möchtest.

**Neu in Version 1.2.0** sind die Film-Bibel, Regieangaben, das HTML-Storyboard und Teilvorschauen mit provisorischem Ton. Projekte im Format `1.1` bleiben direkt nutzbar. Du kannst allein, im Team oder mit Codex an den YAML-Dateien arbeiten und über Csound, Kling oder ElevenLabs neue Varianten erzeugen. Vorschau und Film entstehen lokal als getrennte MP4-Dateien mit H.264-Bild und AAC-Ton.

[Installation](#installation) · [Verfügbare Befehle](#verfuegbar) · [Filmprojekt ab 1.0](#filmprojekt) · [Beispiel am Bahnhof](#bahnhof) · [Regie und Sichtung](#regie) · [Produktion ab 1.1](#produktion) · [Entwicklung und CI](#entwicklung)

## Installation

Verwende Ubuntu 26.04 LTS und das mitgelieferte Python 3.14.x. Die virtuelle Umgebung hält die Python-Pakete des Werkzeugs getrennt vom System. Das Ubuntu-Paket `ffmpeg` liefert beide benötigten Programme. Reguläre Ubuntu-Aktualisierungen sind vorgesehen.

```bash
sudo apt update
sudo apt install git python3.14-venv ffmpeg
git clone --branch v1.2.0 --depth 1 https://github.com/cdoehn/cineyml.git
cd cineyml
/usr/bin/python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install .
cineyml --version
cineyml doctor
```

Falls du das Repository schon hast, beginne in dessen Stammverzeichnis mit dem Anlegen der Umgebung. Öffnest du später ein neues Terminal, genügt dort `source .venv/bin/activate`. Danach funktioniert `cineyml` auch außerhalb des Quellordners. Mit `deactivate` verlässt du die Umgebung.

Für die reine CLI-Installation gibt es beim [GitHub-Release](https://github.com/cdoehn/cineyml/releases/tag/v1.2.0) das Wheel `cineyml-1.2.0-py3-none-any.whl`. Lade die Datei und `SHA256SUMS` in einen neuen Ordner, aktiviere dort eine Python-3.14-Umgebung und prüfe das Paket vor der Installation.

```bash
sha256sum --check --ignore-missing SHA256SUMS
python -m pip install ./cineyml-1.2.0-py3-none-any.whl
cineyml doctor
```

Das Quellpaket `cineyml-1.2.0.tar.gz` enthält zusätzlich das Bahnhofsbeispiel, die Tests und das SpecRoad-Projekt. Die Installation benötigt die YAML-Bibliothek `ruamel.yaml`. Schnitt, Prüfung und Vorschau funktionieren offline. Die optionalen Produktionsadapter benötigen die unten beschriebenen Werkzeuge oder ein Konto beim jeweiligen Dienst.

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

Der **Exitcode** ist `0` bei Erfolg, `1` bei einem Problem mit einem Werkzeug oder Projekt und `2` bei einem Syntaxfehler im Aufruf. In Bash zeigt `echo $?` direkt nach dem Aufruf den letzten Exitcode. Die deutsche Fehlermeldung steht auf dem Fehlerkanal. Mit `-h` oder `--help` nach jedem Befehl bekommst du seine Hilfe, zum Beispiel `cineyml screenplay list --help`.

<a id="filmprojekt"></a>
## Filmprojekt anlegen und bearbeiten

Die folgenden Beispiele beschreiben die Schnittstelle aus der [Spezifikation](spec/generated/CineYML.html). `<…>` steht für einen einzusetzenden Wert und `[…]` für einen optionalen Teil. Die Klammern gehören nicht zur Eingabe. Alle Pfade in den YAML-Dateien beziehen sich auf das Verzeichnis mit `cineyml.yml`.

### Projekt anlegen und prüfen

| Aufruf oder Option | Bedeutung |
| --- | --- |
| `cineyml init <directory>` | Legt einen neuen Film im neuen oder leeren Zielordner an. Erzeugt ein eigenes Git-Repository, die YAML-Dateien und Ausschlussregeln. Bestehende Inhalte bleiben erhalten. Es gibt keinen automatischen Commit. |
| `cineyml --project <directory> <command>` | Wählt vor einem Projektbefehl den Ordner mit `cineyml.yml` aus. Relative und absolute Ordnerangaben sind möglich. Ohne Angabe sucht CineYML im aktuellen Ordner und aufwärts nach dem nächsten Projekt. `init` verwendet sein eigenes Ziel. |
| `cineyml validate [project-directory] [--full]` | Prüft das gewählte Projekt. Nur hier ist der Projektordner auch als Positionsargument zulässig. Zusammen mit `--project` wäre das eine doppelte Angabe und damit ein Fehler. Eine leere Timeline führt zu einem Hinweis. |
| `--full` | Ergänzt bei `validate` die Prüfung von Größe und SHA-256 aller registrierten Kandidaten, auch ungenutzter früherer Varianten. Die normale Prüfung umfasst bereits Pfade, Zuordnungen, Dateiexistenz und die deklarierte Medienart. |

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

Speichere die Dokumente als YAML 1.2 in UTF-8. `validate` meldet Fehler mit Datei und Feld, zum Beispiel `screenplay.yml · scenes[0].content[1].character` bei einer unbekannten Figur. Es gibt pro Datei ein Dokument mit eindeutigen Feldnamen. `strict: false` ist ein Wahrheitswert, `strict: "false"` wäre Text.

**Projektgrenze.** Ein gespeicherter absoluter Pfad oder ein Verweis, der über `..` oder einen symbolischen Link nach außen führt, ist ein Fehler. Das gilt auch bei `strict: false` und ohne `--full`. Interne symbolische Links sind möglich.

**Git.** Texte und Verweise bleiben versionierbar. Sämtliche Medien, Kandidaten, Vorschauen, Ausgaben und Caches bleiben lokal. Passe beim Wechsel der Ordner auch die `.gitignore` im Filmprojekt an. Ergänze für ein Video mit unbekannter Endung zum Beispiel `/takes/aufnahme.dat`. Eine nur persönliche Git-Regel reicht dafür nicht aus. `validate` untersucht auch bisher unreferenzierte Dateien und prüft beim Git-Index den tatsächlich vorgemerkten Inhalt. Sieh dir vor dem ersten Commit das Ergebnis im Filmprojekt an.

```bash
cineyml validate
git status --short --ignored
```

Die Prüfung verändert weder Originale noch den Index. Eine bereits erfasste Mediendatei musst du zusätzlich aus dem Index entfernen. Eine neue Ausschlussregel allein lässt sie in der Versionsverwaltung.

### Drehbuch und Schnitt

| Aufruf | Was du siehst |
| --- | --- |
| `cineyml screenplay list` | Nummer, ID und Titel in Erzählreihenfolge. Ohne Nummern gilt die Reihenfolge der Liste, sonst benötigt jede Szene eine eindeutige positive ganze `number`. |
| `cineyml screenplay list --json` | Liefert ein Objekt mit der Liste `scenes` und den englischen Feldern `number`, `id` und `title`. Eine leere Liste ist zulässig. |
| `cineyml screenplay show <scene-id>` | Zeigt die Szene mit Handlung und Dialogen, etwa `cineyml screenplay show scene-001`. |
| `cineyml screenplay character <character-id>` | Zeigt Namen und freiwillige Figurenangaben, etwa `cineyml screenplay character mara`. Eine logische Stimme braucht hierfür kein Anbieterprofil. |

Die Drehbuchbefehle lesen die Projektdateien und ändern sie dabei nicht. Eine unbekannte ID führt zu einem Fehler. Zum Ausprobieren kannst du `screenplay.yml` im neu angelegten Film durch dieses kurze Drehbuch ersetzen.

```yaml
screenplay:
  logline: Mara wartet auf den letzten Zug.
characters:
  - id: mara
    name: Mara
    role: Reisende
scenes:
  - id: scene-001
    title: Am Bahnsteig
    content:
      - {type: action, text: Der Zug hält.}
      - {type: dialogue, id: frage, character: mara, text: "Fährt er noch weiter?"}
```

Die sechs Ebenen reichen von der Filmidee über Akt, Sequenz, Szene und Beat bis zum **Shot**. Ein Shot ist eine renderbare Einstellung. Akte, Sequenzen und Beats sind optional. Für längere Szenen kannst du die Einstellungen in Unterordnern verteilen. In `timeline.yml` bestimmt die Reihenfolge der Verweise den Schnitt.

```yaml
timeline:
  - include: scenes/bahnhof/platz.yml
  - include: scenes/bahnhof/blick.yml
```

Jede eingebundene Datei beginnt wieder mit `timeline:` und enthält eine Liste von Shots oder weiteren `include`-Einträgen. Auch verschachtelte Pfade gelten ab dem Filmordner. Vertausche die beiden Einträge, um den Blick vor die Totale zu schneiden. Du kannst einen Eintrag durch eine andere Fassung ersetzen. Unbenutzte Varianten bleiben aus dem Schnitt. `validate` meldet fehlende Teile, Zyklen und doppelte Shot-IDs.

<a id="regie"></a>
## Regie und Sichtung ab 1.2

In [Der letzte Zug](example/regie.py) steht Mara am Gleis. Die Rückblende zeigt ihren noch unbeschädigten Mantel. Wenn der Gong ertönt, kehrt der Film zum Bahnhof zurück. Probiere den Ablauf im geklonten Repository mit aktivierter Python-Umgebung aus. Der Beispielordner muss neu oder leer sein.

```bash
python example/regie.py ../der-letzte-zug
cd ../der-letzte-zug
cineyml storyboard --shot zurueck
cineyml storyboard --html
cineyml render --animatic
cineyml render --animatic --scene bahnhof --passage 2 --scale 0.5
cineyml render
```

Öffne `output/film.storyboard.html`, `output/film.animatic.mp4`, `output/film.animatic.section.small.mp4` und `output/film.mp4`. Die zweite Bahnhofspassage beginnt bei 3,4 Sekunden mitten im nachklingenden Gong. Die Bildüberblendung dauert 0,6 Sekunden. Als messbare Dialogplatzhalter verwendet der Entwurf einen hohen Ton mit 880 Hz und der Film einen tieferen mit 440 Hz. Das Beispiel importiert synthetische Testmedien und gibt seine eigenen Beispielkandidaten frei. Es braucht keinen Onlinezugang.

### Die Film-Bibel einrichten

Ergänze unter `files` in `cineyml.yml` die Zeile `bible: bible/index.yml`. Ohne diese optionale Angabe bleiben bestehende Projekte nutzbar. Die Pfade der Bibel gehen vom Filmordner aus. In `bible/index.yml` kannst du Einträge und Gestaltungsvorgaben direkt angeben oder auf einzelne YAML-Dokumente verteilen.

```yaml
entries:
  - bible/characters/mara.yml
visual_style:
  description: Blau mit warmen Reflexen
  references:
    - {asset: station-wide, kind: image}
sound_style:
  description: Ein Gong unterbricht die Stille.
direction:
  perspective: Augenhöhe
  light: Oberlicht
```

In `bible/characters/mara.yml` bleibt die Identität derselben Drehbuchfigur auch beim Kostümwechsel erhalten.

```yaml
id: mara
kind: character
character: mara
description: Reisende
states:
  riss:
    clothing: Mantel mit Riss
    references:
      - {asset: mara-now, kind: image}
  damals:
    clothing: Sauberer Mantel
    references:
      - {asset: mara-close, kind: image}
```

- Jeder Eintrag braucht `id`, `description` und `kind`. Verfügbar sind `character`, `location`, `costume`, `prop` und `vehicle`. Die optionale Angabe `character` verbindet eine Figur mit ihrer Drehbuch-ID und übernimmt deren Stimme als Vorgabe.
- Jeder benannte Zustand enthält mindestens eine Angabe aus `description`, `clothing`, `injuries`, `props`, `voice` als Text oder eine Liste `references`. Gemeinsame Referenzen am Eintrag und die des Zustands gelten zusammen. Die Medienart muss der des freigegebenen Assets entsprechen. Für den Bildstil kommen `image` und `video` infrage, für den Klangstil `speech`, `music` und `sound`. Das Projekt prüft die Freigabe und die Datei auch bei unbenutzten Referenzen.
- Mit `states: {mara: riss}` legst du den Zustand in der Bibel oder Szene fest. Am Shot in der Rückblende überschreibt `states: {mara: damals}` diese Angabe. Bei unbekannten IDs oder Zuständen zeigt `validate` das fehlerhafte Feld. Der Schnitt darf bewusst zwischen gültigen Zuständen wechseln.
- Unter `direction` stehen die Textfelder `shot_size`, `perspective`, `focal_length` (etwa `50 mm`), `light`, `camera` und `acting`. CineYML übernimmt die Werte der Bibel, dann der Szene und zuletzt des Shots je Feld. Bei `visual_style` und `sound_style` ersetzt jeweils das enger gefasste Dokument die ganze Stilvorgabe.
- Eine Regienotiz verändert weder Bildbewegung noch Prompts. Verwende für die Bildbewegung `motion` und `shake`. Für eine Bestellung trägst du die gewünschte Referenz ausdrücklich unter `inputs` ein, etwa `{asset: mara-now, role: reference_image}`. Die [Medienproduktion](#produktion) verwendet den freigegebenen Kandidaten.

### Storyboard und Teilvorschau bedienen

```text
cineyml storyboard [--shot <id>] [--json | --html]
cineyml render [--animatic] [--shot <id> | --scene <id> | --sequence <id> | --range <start> <end>] [--passage <n>] [--scale <factor>]
```

| Option nach dem Befehl | Wirkung |
| --- | --- |
| `storyboard --shot zurueck` | Zeigt die Einstellung mit Dialog, Regie, Stil, aktiven Referenzen und Zuständen der Nachbarn. Ohne Filter erscheinen alle Shots im Schnitt. |
| `storyboard --json` | Gibt die gleichen Daten strukturiert aus. `previous` und `next` zeigen die Nachbarn in der aktuellen Reihenfolge. |
| `storyboard --html` | Schreibt eine eigenständige HTML-Datei mit eingebetteten JPEG-Vorschaubildern. Ein Video zeigt das erste Bild des verwendeten Bereichs. Lücken sind markiert. Du kannst einen Shot filtern und jeweils ein Ausgabeformat wählen. |
| `render --shot zurueck` | Rendert eine Einstellung mit dem darin sichtbaren und hörbaren Nachbarmaterial. |
| `render --scene bahnhof --passage 2` | Rendert die zweite zusammenhängende Folge der Szene im aktuellen Schnitt. |
| `render --sequence nacht --passage 1` | Wählt die erste zusammenhängende Folge der Szenen mit dieser Sequenz-ID. |
| `render --range 3.4 5.4` | Wählt Sekunden ab Filmbeginn mit exklusivem Ende. Beide Grenzen werden auf das nächste Bild gerundet, bei Gleichstand nach oben. Der Bereich muss im Film liegen und mindestens ein Bild enthalten. |
| `render --scale 0.5` | Erzeugt eine Vorschau in halber Breite und Höhe. Der Faktor muss größer als 0 und höchstens 1 sein und ganze Pixelmaße ergeben. Aus 100 Pixeln Versatz werden hier 50. |

Pro Aufruf kannst du **einen** Bereich wählen. Ohne Bereich gilt der gesamte Schnitt. Bei mehreren getrennten Passagen einer Szene oder Sequenz ist `--passage` erforderlich. Die Zählung beginnt bei 1. Bei fehlender oder ungültiger Wahl nennt CineYML die möglichen Bildbereiche. Im Beispiel umfasst `1 [0, 50)` die Bilder 0 bis 49 und `2 [85, 135)` die Bilder 85 bis 134. Bildbewegung und Mischung behalten ihren Zeitbezug. Der aktuelle Renderweg verarbeitet dazu den Gesamtschnitt vor dem Zuschnitt. Ein kurzer Ausschnitt kann daher auch Material außerhalb des Ausschnitts benötigen.

**Vorläufiger Ton** funktioniert wie ein Bildentwurf. Gib an einer Tonspur mit `asset` unter `sfx`, `j_cut` oder `ambience` die Kandidaten-ID desselben Assets an. Die Zeile ersetzt für die Sichtung die Tonquelle der Spur. Im Beispiel gehört der Dialog `satz` zur Szene des Shots. Ersetze die Beispiel-ID durch die tatsächliche Kandidaten-ID aus `cineyml asset show stimme`.

```yaml
sfx:
  - asset: stimme
    dialogue: satz
    at: 0.4
    preview_candidate: cand-beispiel
```

Storyboard und Animatic kennzeichnen den provisorischen Ton. Die Filmfassung verwendet die Freigabe. Ein Dialog benötigt ein Sprach-Asset. Fehlt die Tonzuordnung im Shot, erscheinen die passenden Zeilen aus dem Drehbuch als Szenendialog. Kein Sichtungsbefehl löst einen Auftrag oder eine neue Freigabe aus.

**Ausgaben** tragen bei Bereichswahl den Zusatz `.section` und bei Angabe von `--scale` den Zusatz `.small`, auch beim Faktor 1. `--animatic` kann mit beiden kombiniert werden und wählt die Entwürfe. Ohne diese Option gelten die Filmquellen. Der nächste Aufruf derselben Ausgabeart ersetzt die unveränderte eigene Datei, auch wenn du einen anderen Bereich gewählt hast. Der Bericht enthält unter `window` die absoluten Grenzen in Bildern und Samples sowie die Ausgabegröße. Alle Vorschauen bleiben im von Git ausgeschlossenen Ausgabeordner.

## Storyboard und Medien

`cineyml storyboard` zeigt die tatsächliche Shotfolge mit Szenen- und Shot-IDs, Beschreibungen, Dauer, Asset und offenen Bildern. Mit `cineyml storyboard --json` bekommst du eine Liste `shots` mit englischen Schlüsseln. Der Status `open` kennzeichnet ein offenes Bild, `direct` eine freie Projektdatei, `preview` einen ausdrücklich bezeichneten Entwurf und `approved` eine Freigabe. Fehlt bei einem offenen Video die Dauer, siehst du „Dauer offen“ bzw. `null`. Die Anzeige verändert keine Entscheidung.

Für das kurze Drehbuch oben kannst du den folgenden Bedarf in `assets/manifest.yml` beschreiben.

```yaml
assets:
  - id: station-wide
    kind: image
    description: Totale des Bahnsteigs, kurz vor Mitternacht
    candidates: []
```

Trage in `timeline.yml` zunächst eine einzelne Einstellung ein.

```yaml
timeline:
  - id: shot-wide
    scene: scene-001
    source: {asset: station-wide}
    duration: 4
```

`cineyml storyboard` zeigt jetzt bereits die Beschreibung und die vier Sekunden der Einstellung. Bei einem Bild ohne Zeitangabe gelten fünf Sekunden. Für Videos beschränken `start` und `end` den Quellausschnitt in Sekunden, `duration` kann ihn verkürzen. Eine Bildüberblendung liegt am ausgehenden Shot. Vier und drei Sekunden mit einer Sekunde Überlappung ergeben sechs Sekunden Film. Eine gleichzeitige Tonüberblendung nutzt denselben Zeitraum. Das gilt auch zwischen Teildateien. `validate` prüft nach jedem Umschnitt die neuen Nachbarn und die Bildgrenzen.

### Material importieren, auswählen und freigeben

Ein Asset ist der Platz für ein benötigtes Bild, Video oder Geräusch. Ein Kandidat ist eine konkrete Datei für diesen Platz. So kannst du ein zweites Bild ausprobieren und das bisher freigegebene weiter im Film verwenden.

| Aufruf | Wirkung |
| --- | --- |
| `cineyml asset list` | Zeigt die bekannten Assets und ihren Bearbeitungsstand. |
| `cineyml asset list --json` | Gibt die Liste mit englischen Schlüsseln aus. |
| `cineyml asset show <asset-id>` | Zeigt die Varianten eines Assets mit ihren IDs sowie Auswahl und Freigabe getrennt. |
| `cineyml asset show <asset-id> --json` | Gibt das vollständige Asset einschließlich Prüfsummen und technischen Daten unter `assets` aus. |
| `cineyml asset import <asset-id> <file>` | Übernimmt eine Datei für ein zuvor deklariertes Asset. Registriert eine neue Variante und gibt deren ID aus. Das Original bleibt erhalten. |
| `cineyml asset select <asset-id> <candidate-id>` | Markiert den genannten Kandidaten als menschliche Auswahl. Die bisherige Freigabe gilt weiterhin. |
| `cineyml asset approve <asset-id>` | Prüft die ausgewählte Datei und gibt genau diese Variante frei. Bei fehlender Auswahl oder beschädigter Datei bleibt die frühere Freigabe erhalten. |

`kind` steht für `image`, `video`, `speech`, `sound` oder `music`. Die drei Tonarten unterscheiden sich durch ihre Verwendung. Die Datei beim Import bezieht sich auf dein aktuelles Arbeitsverzeichnis. Auch absolute Pfade sind hier möglich. Falsche Medienarten und unbekannte Assets führen vor dem Kopieren zu einem Fehler.

```bash
cineyml asset list
cineyml asset import station-wide ../material/vorplatz.png
cineyml asset show station-wide
cineyml storyboard --json
```

Der Import meldet die neue Kandidaten-ID. Lege auch neue Fassungen als eigene Kandidaten an. Dateien außerhalb des Medienordners werden kopiert. Eine freie Datei im Medienordner kann ihren Platz behalten. Ein direkter Verweis auf einen registrierten Kandidaten ist auch über einen zweiten Dateinamen unzulässig. Verwende dafür `source: {asset: station-wide}`.

Sichte die Datei im Bildbetrachter. Ersetze in der nächsten Befehlsfolge `cand-beispiel` durch die tatsächliche ID und triff Auswahl und Freigabe getrennt.

```bash
cineyml asset select station-wide cand-beispiel
cineyml asset approve station-wide
cineyml validate --full
```

Beide Entscheidungen speichern die Person und den Zeitpunkt. Setze bei Bedarf `actor: Regie` in `~/.config/cineyml/config.yml` oder unter `$XDG_CONFIG_HOME/cineyml/config.yml`. Sonst gilt der lokale Benutzername. Eine abweichende Auswahl wird bei der Prüfung als Hinweis angezeigt. Eine beschädigte Datei bleibt über ihre alte Prüfsumme nachweisbar. Registriere eine intakte Fassung neu, wähle sie aus und gib sie frei. `validate --full` zeigt auch den früheren Schaden weiter an.

## Vorschau und fertiger Film

| Aufruf | Quellen und Standardziel |
| --- | --- |
| `cineyml render --animatic` | Rendert eine eigene Vorschau nach `output/film.animatic.mp4`. Hier können Bild-Shots und Tonspuren mit `preview_candidate` ausdrücklich einen Entwurf verwenden. Sonst gelten die normalen Quellen. |
| `cineyml render` | Rendert den Film nach `output/film.mp4`. Bei Assets zählen die Freigaben. Eine bloße Auswahl oder ein Vorschaukandidat ändert den Film nicht. |

Vor der Ausgabe prüft CineYML die Integrität der verwendeten Quellen. `strict: true` stoppt die Ausgabe bei fehlender Freigabe. Im Animatic darfst du Bild und Ton über `preview_candidate` benennen. Mit `strict: false` bleibt fehlender Ton stumm und für offene Bilder erscheint Schwarz, sofern die Dauer feststeht. Bei einer fehlenden Videofreigabe braucht der Shot dazu eine `duration` oder einen begrenzten Quellausschnitt. Eine fehlerhafte verwendete Datei stoppt die Ausgabe in beiden Modi.

Die Vorschau verwendet denselben Schnitt und dieselbe Zeitrechnung wie der Film. Die Bildquelle darf PNG, JPEG, WebP oder ein Video in MP4, MOV, MKV, AVI oder WebM sein. CineYML passt sie bildfüllend ein und beschneidet sie mittig. Das folgende Beispiel bewegt sie über vier Sekunden und blendet eine Sekunde vor dem Ende zur nächsten Einstellung über. Diese Felder gehören in den Shot.

```yaml
duration: 4
motion:
  keyframes:
    - {time: 0, zoom: 1.10, x: -40, y: 0}
    - {time: 4, zoom: 1.15, x: 40, y: 0}
shake: {start: 2, duration: 0.6, strength: 4, fps: 25, seed: 1234}
transition: {type: crossfade, duration: 1}
```

Positive Werte von `x` und `y` verschieben das Bild nach rechts und unten. Unbedeckte Ränder sind schwarz. `shake` legt einen reproduzierbaren Versatz darüber. Für Ton bettet `ambience` Atmosphären ein, `sfx` setzt Geräusche, Sprache oder Musik mit `at` relativ zum Shotbeginn. Die Videotonspur braucht `video_audio: true`. `j_cut.before` zieht Ton vor, `l_cut.duration` verlängert die Atmosphäre. Eine eigene `audio_transition` mit `type: crossfade` braucht auf beiden Seiten genug Ton für die gesamte Blende.

**Dateischutz.** Der Befehl erzeugt das Ergebnis zuerst in einem temporären Verzeichnis am Ziel. Erst nach der Prüfung mit `ffprobe` ersetzt er die bisherige eigene Ausgabe. Bewahre die versteckte Datei `.film.mp4.cineyml.json` neben dem Film auf. Sie bindet Ausgabeart, Projekt, Ziel und Prüfsumme. Ein fremder Film oder ein geänderter Export wird geschützt. Für jede erfolgreiche Ausgabe dokumentiert ein separates `*.render-*.json` im selben Ordner die Schnittfolge, verwendeten Dateien samt Prüfsummen und Werkzeugversionen. Beide Nachweise bleiben lokal.

<a id="bahnhof"></a>
### Beispiel · Sechs Sekunden am Bahnhof

Im [vollständigen Beispiel](spec/generated/CineYML.html#kapitel-01) wartet Mara nachts am Bahnhof. Die Totale dauert vier Sekunden, die Nahaufnahme drei. Eine Sekunde überblenden sie sich. Der Schnitt hat damit **sechs Sekunden und 150 Bilder**. Bei Sekunde 3,4 ertönt ein Gong und die Kamera wackelt kurz.

Zum Ausprobieren erzeugt das [lokale Rezept](example/bahnhof.py) im neuen oder leeren Zielordner die Projektdateien aus Kapitel 1, zwei einfache Testmotive und einen Gong. Der Aufruf importiert die Motive als ausdrückliche Vorschaukandidaten. Auswahl und Freigabe bleiben offen. Starte aus dem CineYML-Repository mit aktivierter Umgebung.

```bash
python3 example/bahnhof.py ../bahnhof-probe
cineyml --project ../bahnhof-probe storyboard
cineyml --project ../bahnhof-probe render --animatic
```

Öffne `../bahnhof-probe/output/film.animatic.mp4` zur Sichtung. Für ein eigenes Projekt mit deinen Bildern gehst du so vor.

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

### Tonaufnahmen im Filmprojekt prüfen

`cineyml audio analyze <directory>` prüft die WAV-Dateien direkt im angegebenen Ordner. Der Pfad gilt relativ zum Filmprojekt mit `cineyml.yml`. Für die Dateien aus dem Bahnhofsbeispiel kannst du aus dem Repository heraus diesen Befehl verwenden.

```bash
cineyml --project ../bahnhof-probe audio analyze assets/media/sounds
```

Jede Zeile enthält Dateinamen, Dauer in Sekunden, integrierte Lautheit in LUFS und den höchsten Sample-Pegel in dBFS. Die Aufnahmen und Projektdateien bleiben unverändert. Fehlt der Ordner, führt ein Link nach außen oder enthält der Ordner keine lesbaren WAV-Dateien, endet der Befehl mit einer Fehlermeldung. Auch eine einzelne unlesbare WAV-Datei wird gemeldet.

<a id="produktion"></a>
## Medienproduktion ab Version 1.1

Ein **Prompt** beschreibt Inhalt und Stil. Ein **Auftrag** bestimmt Ziel-Asset, Eingaben und Anzahl. Ein **Profil** wählt Modell, Konto, Stimme oder Klangprogramm. Ein **Lauf** hält die konkrete Ausführung fest. Auch die neueste Variante kommt erst nach Auswahl und Freigabe in den Film.

**Bestehende Projekte aus CineYML 1.0** lassen sich direkt weiter schneiden. Nur für die Produktion ergänzt du in `cineyml.yml` die beiden Dateiverweise unter dem vorhandenen `files` und wählst das Profil auf der obersten Ebene.

```yaml
files:
  screenplay: screenplay.yml
  timeline: timeline.yml
  assets: assets/manifest.yml
  generation: generation.yml
  runs_dir: generation-runs
generation_profile: default
```

`runs_dir` und `generation_profile` haben die gezeigten Standardwerte. Behalte das Laufverzeichnis zusammen mit dem Film. Die Kostenübersicht liest diese Historie. Setze weder den Ordner noch die Laufdateien zurück, solange Bestellungen offen sind. Nimm die Textdateien samt `.csd` und Laufdaten ins Git auf. Kandidaten, Samples und Ausgabeordner bleiben ausgeschlossen.

### Aufträge und Läufe bedienen

Alle folgenden Aufrufe akzeptieren vor dem Befehl `--project ORDNER`. Ganz am Ende liefert `--json` einen maschinenlesbaren Bericht mit englischen Schlüsseln. Ohne diese Option erscheinen Listen und Status als lesbarer Text, Details und Probeläufe mit den aufgelösten Feldern. `--help` oder `-h` zeigt an jeder Befehlsstufe die Hilfe.

| Aufruf | Zweck und Folgen |
| --- | --- |
| `cineyml prompt list` | Listet IDs und Arten aller Prompts. |
| `cineyml prompt show <prompt-id>` | Zeigt die Definition mit Text, optionalem Negativtext und Tags. |
| `cineyml job list` | Listet die Auftrags-IDs und Operationen. |
| `cineyml job show <job-id>` | Zeigt den gespeicherten Auftrag vor Auflösung der Eingaben. |
| `cineyml generate <job-id> --dry-run` | Prüft Profil, Eingaben und Betriebsbereitschaft. Zeigt die konkrete Anfrage und das Budget. Schreibt keine Laufdatei, führt kein Klangprogramm aus und sendet nichts. |
| `cineyml generate <job-id>` | Startet einen neuen Lauf mit eigener ID. Onlineaufträge können Geld kosten. Lokale Synthese oder erfolgreiche Downloads erzeugen Kandidaten. |
| `cineyml run status <run-id>` | Liest den gespeicherten Lauf ohne Netzwerkzugriff. `--json` zeigt auch den früheren Prompt, die tatsächlichen Eingaben, die Bestellungen und ihre Zeitpunkte. |
| `cineyml run costs` | Trennt tatsächliche Kosten, offene Beträge und Schätzungen nach Währung. Zeigt die Bestellungen je Dienst, Konto, Auftrag und Lauf. |
| `cineyml run resume <run-id>` | Fragt einen übermittelten Auftrag beim ursprünglichen Konto ab und holt ausstehende Ergebnisse. Nach einem erfolgreichen Teilauftrag können bis zur gewünschten Anzahl weitere kostenpflichtige Bestellungen folgen. |

Jeder Aufruf von `generate` ohne `--dry-run` ist ein neuer Produktionswunsch. Verwende nach einer Unterbrechung die vorhandene Lauf-ID mit `run resume`. Während der Produktion schützt eine Schreibsperre im Filmordner die Kostenbindung und das Manifest. Gleichzeitige Änderungen im selben Projekt werden abgewiesen.

### Ein eigenes Klangprogramm ausprobieren

Das [Beispiel](example/produktion.py) ergänzt die Bahnhofsszene um [einen Gong](example/gong.csd) und [ein Leitmotiv](example/motiv.csd). Die Aufträge stammen direkt aus dem SpecRoad-Projekt. Die Synthese verwendet das offizielle [Csound-7.0.0-Paket für Linux x86-64](https://github.com/csound/csound/releases/tag/7.0.0). Dafür werden auf Ubuntu 26.04 die Werkzeuge `bubblewrap` und `strace` benötigt. Der Schnitt bereits vorhandener WAV-Dateien funktioniert ohne diese Erweiterung.

Wechsle ins Quellverzeichnis und aktiviere die virtuelle Umgebung. Der folgende Ablauf legt die Csound-Dateien unter `.local` im Werkzeug-Repository ab.

```bash
sudo apt install bubblewrap strace curl
mkdir -p .local
curl -fLsS https://github.com/csound/csound/releases/download/7.0.0/csound-linux-minimal-x86_64-7.0.0.zip -o .local/csound.zip
echo 'f74e897cbd1f266d85aaa0dc9d331dfb8fe4b976d8724b44aefe7eb5f4f6a43f  .local/csound.zip' | sha256sum --check
python -m zipfile -e .local/csound.zip .local
chmod +x .local/csound-linux-minimal-x86_64-7.0.0/csound
export PATH="$PWD/.local/csound-linux-minimal-x86_64-7.0.0:$PATH"
python example/produktion.py ../bahnhof-ton
cd ../bahnhof-ton
cineyml job list
cineyml generate job-station-gong --dry-run
cineyml generate job-station-gong
cineyml generate job-main-motif
cineyml asset show station-gong
```

Höre die WAV-Dateien unter `assets/media/sounds` und `assets/media/music` an. Ersetze in der nächsten Zeile `KANDIDAT` durch die gewünschte ID. Das Beispiel lässt den Gong bei Sekunde 3,4 erklingen. Das Leitmotiv steht für eine spätere Verwendung bereit.

```bash
cineyml asset select station-gong KANDIDAT
cineyml asset approve station-gong
cineyml render --animatic
```

Für eine zweite Variante änderst du in `generation.yml` den Wert `frequency_hz` von 440 auf 220 und startest denselben Auftrag erneut. Die bisherige Freigabe bleibt bestehen.

`sound.synthesize` verwendet das Programm aus `content.program` und die gleichnamige Zuordnung unter `profiles.default.routes.sound.synthesize.programs`. Das Ziel-Asset ist `sound` oder `music`. Numerische `parameters` werden als Orchester- und Partiturmakros übergeben. `$frequency_hz`, `$tempo_bpm`, `$duration_seconds` aus `requirements` und die ab eins gezählte Variante `$take` sind Beispiele. Ein leeres `CsOptions` überlässt die WAV-Ausgabe dem Adapter. Über `inputs` deklarierte, freigegebene `source_audio`-Assets sind im isolierten Prozess in Listenreihenfolge als `sample_1`, `sample_2` usw. verfügbar. Projektfremde Dateien und fremde Ausgaben sind gesperrt. Schlägt die Isolierung oder Zugriffskontrolle fehl, entsteht kein Kandidat.

### Onlineaufträge konfigurieren

Das folgende Beispiel für `generation.yml` benötigt ein deklariertes Bild-Asset `station-wide`. Die Zahlen sind ein Rechenbeispiel. Ersetze sie vor einem echten Auftrag durch belastbare Preisobergrenzen deines Tarifs. Die Währung muss mit der Abrechnung übereinstimmen.

```yaml
budget: {EUR: "20.00"}
prompts:
  - id: bahnsteig
    type: image
    text: Bahnhofsvorplatz bei Nacht, Licht fällt aus den hohen Fenstern.
    negative_text: Keine sichtbaren Schriftzüge.
    tags: [aussen, nacht]
jobs:
  - id: ansicht
    operation: image.generate
    target_asset: station-wide
    prompt: bahnsteig
    candidate_count: 9
    budget: {EUR: "12.00"}
    requirements: {aspect_ratio: "16:9"}
profiles:
  default:
    routes:
      image.generate:
        adapter: kling
        account: studio
        model: kling-3.0-omni
        parameters: {resolution: 2k}
        pricing: {currency: EUR, maximum: "3.00", estimate: "2.50"}
      video.generate:
        adapter: kling
        account: studio
        model: kling-3.0-omni
        parameters: {resolution: 1080p, audio: "off"}
      speech.generate:
        adapter: elevenlabs
        account: ton
        model: eleven_multilingual_v2
        output_format: wav
      sound.generate:
        adapter: elevenlabs
        account: ton
        model: eleven_text_to_sound_v3
        output_format: wav
      music.generate:
        adapter: elevenlabs
        account: ton
        model: music_v2
        output_format: wav
    voices:
      mara-main:
        adapter: elevenlabs
        account: ton
        external_voice_id: ID_AUS_DEINEM_KONTO
```

`account` ist ein lokaler Name aus Kleinbuchstaben, Ziffern und Bindestrichen, beginnend mit einem Buchstaben. Verwende für jedes Anbieter-Konto eine eigene dauerhafte Kennung. Hinterlege die Zugangsdaten ausschließlich in der Umgebung des Prozesses. Das Beispiel erwartet `CINEYML_KLING_STUDIO_TOKEN` für den [Kling-API-Schlüssel](https://kling.ai/document-api/api/get-started/authentication) und `CINEYML_ELEVENLABS_TON_API_KEY` für ElevenLabs. Die Kontokennung erscheint in Großbuchstaben mit Unterstrichen anstelle von Bindestrichen. Speichere keine Schlüssel in Prompts, Profilen, URLs, Shell-Skripten oder Git.

```bash
cineyml validate --full
cineyml prompt show bahnsteig
cineyml job show ansicht
cineyml generate ansicht --dry-run --json
cineyml run costs --json
```

`validate` prüft die Projektkonfiguration und freigegebenen Eingaben ohne Anmeldung. Ein konkreter Probelauf prüft zusätzlich die lokale Verfügbarkeit der Zugangsdaten. Die Gültigkeit beim Dienst, Tarifrechte und das tatsächliche Guthaben kann er offline nicht feststellen. Nur `cineyml generate ansicht` bestellt die Bilder. Die übrigen Beispielrouten brauchen beim gezeigten Filmlimit vor einer Bestellung jeweils ihre eigene `pricing`-Angabe.

| Operation | Vorgaben für die Route und den Auftrag |
| --- | --- |
| `image.generate` | [Kling Omni Image](https://kling.ai/document-api/apiReference/model/OmniImage) mit Text oder bis zu zehn Referenzbildern und Elementen zusammen. Optionale Auflösung `1k`, `2k` oder `4k`. CineYML fordert bis zu vier Einzelbilder je Bestellung an. |
| `video.generate` | [Kling Omni Video](https://kling.ai/document-api/api/video/3-0-omni/video-omni) mit Text, Startbild, optionalem Endbild, Referenzbildern und optional einem Referenzvideo. Dauer als `duration_seconds` von 3 bis 15 ganzen Sekunden, standardmäßig 5. Auflösung `720p`, `1080p` oder `4k`, Ton `off` oder `native`. |
| `speech.generate` | [ElevenLabs Sprache](https://elevenlabs.io/docs/api-reference/text-to-speech/convert). Der Auftrag benennt `voice: mara-main` sowie optional `content: {dialogue: dialogue-001}` oder `content: {text: "Der Zug kommt!"}`. Ohne `content` gilt der Prompttext. Ein Dialog kann die Stimme aus der Figur übernehmen. |
| `sound.generate` | [ElevenLabs Geräusche](https://elevenlabs.io/docs/api-reference/text-to-sound-effects/convert) mit `requirements: {duration_seconds: 12, loop: true}`. Möglich sind 0,5 bis 30 Sekunden. Ohne Dauer bestimmt der Dienst die Länge. |
| `music.generate` | [ElevenLabs Musik](https://elevenlabs.io/docs/api-reference/music/compose) mit optionalen 3 bis 600 Sekunden in Millisekundenschritten. |

Der Prompttyp entspricht jeweils dem Wort vor `.generate`. Bei ElevenLabs wird standardmäßig `wav_44100` verwendet, ebenso bei `wav`. `mp3` wählt `mp3_44100_128`. Die Verfügbarkeit hängt vom Tarif ab. Mehrere Takes erhalten jeweils eine eigene Datei.

Für `reference_video` benötigt Kling eine abrufbare URL. CineYML verwendet ausschließlich eine bereits von demselben Kling-Konto erzeugte und lokal freigegebene Variante. Vor der Bestellung ruft der Adapter das frühere Ergebnis neu ab und vergleicht die Bytes. Bei abgelaufenem oder verändertem Inhalt stoppt der Vorgang. Ein importierter Clip lässt sich weiterhin lokal schneiden. Es gibt keinen automatischen Upload zu einem weiteren Dienst.

`inputs` ist eine geordnete Liste von Zuordnungen wie `{role: reference_image, asset: station-wide}`. Für Kling stehen auch `start_image`, `end_image` und beim Video `reference_video` zur Verfügung. Benutze freigegebene PNG- oder JPEG-Bilder mit mindestens 300 Pixeln je Seite und höchstens 10 MB. Der Adapter prüft Rollen, Maße und Kombinationen. Wähle eine unterstützte Auflösung und ein Seitenverhältnis. Exakte Pixelvorgaben wie `width` und `height` weist diese Route vor dem Versand zurück. Die Anmeldung und der Abruf erfolgen über die Singapur-API von Kling. Der Download erhält keinen Anmeldeschlüssel.

### Figuren und Szenen als Kling-Elemente verwenden

Das Projekt kann [Kling-Mehrbildelemente](https://kling.ai/document-api/api/video/3-0-omni/elements) für Figuren und Szenen anlegen. Ergänze `elements` auf der obersten Ebene von `generation.yml`. Gib eine bestehende Figuren-ID oder bei `kind: scene` eine Szenen-ID an. Die erste Referenz ist die Vorderansicht. Ein bis drei weitere freigegebene Bilder zeigen andere Ansichten. Bei einem Budget ergänze `element_pricing` nach demselben Muster wie `pricing` in der Bildroute.

```yaml
elements:
  - id: mara
    kind: character
    local_id: figur-mara
    name: Mara
    description: Mara mit rotem Schal
    references: [mara-front, mara-seite]
```

| Aufruf | Wirkung |
| --- | --- |
| `cineyml element list` | Zeigt die lokalen Zuordnungen im gewählten Konto. |
| `cineyml element show <alias>` | Zeigt Drehbuch-ID, Kontokennung und externe ID oder den offenen Lauf. |
| `cineyml element create <alias>` | Erstellt ein Element über die Kling-Bildroute. `--dry-run` prüft nur die Anfrage. |
| `cineyml element delete <alias> --confirm <account>:<element-id>` | Löscht die bestätigte externe Zuordnung unwiderruflich beim Dienst. `--dry-run` prüft die Bestätigung ohne Versand. Drehbuch, Kandidaten und frühere Laufbelege bleiben erhalten. |

Prüfe zuerst `cineyml element create mara --dry-run`. Sobald die Anlage erfolgreich abgeschlossen ist, kann ein Bild- oder Videoauftrag über `elements: [mara]` dieselbe Figur wiederverwenden. Eine Zuordnung gilt nur beim ursprünglichen Konto. Für eine geänderte Fassung lege ein weiteres Element mit eigenem Alias an. Der Adapter bietet keine direkte Bearbeitung bestehender externer Elemente.

### Laufstatus, Abbruch und Budget verstehen

`generation-runs/<run-id>.yml` enthält die tatsächliche Definition mit Eingaben, Profil, Modell, Bestellungen, SHA-256-Werten und Ergebnissen. Bei `keep_response: true` speichert die Route zusätzlich eine Zusammenfassung aus Status, Ergebnisanzahl und erlaubten Nutzungsfeldern. Zugangsdaten und signierte Downloadlinks gehören nicht in die Laufhistorie.

| Status | Bedeutung und nächster Schritt |
| --- | --- |
| `created` | Der Lauf wurde angelegt. Bei Abbruch vor dem Versand beendet `run resume` den Lauf ohne Bestellung. |
| `submission_unknown` | Die Annahme ist ungeklärt. Nur mit `run resume` abgleichen. Ohne eindeutige Rückmeldung bleibt der Betrag gebunden. Bei verlorener synchroner ElevenLabs-Antwort ist keine automatische Zuordnung möglich. |
| `submitted`, `running` | Die Bestellung wurde bestätigt oder läuft. Später `cineyml run resume LAUF-ID` verwenden. |
| `completed` | Die gewünschten Ergebnisse wurden übernommen. Mit `asset show` sichten und anschließend einzeln auswählen und freigeben. |
| `partially_completed` | Erfolge bleiben registriert. Die Laufdatei nennt die Fehler. Prüfe vor einem neuen Auftrag die bereits vorhandenen Varianten. |
| `failed` | Es wurde kein verwertbarer Kandidat übernommen. Prüfe Fehler und Kosten vor einem neuen Auftrag. |

Der Vorgang endet bei einem offenen Versand, einem Fehler oder einer abgeschlossenen Bestellung ohne neue Ergebnisse. `generate` und `run resume` melden Fehler, Teilerfolge und unklare Annahmen mit Exitcode 1. Statusabfragen lesen die vorhandenen Daten und lösen keine Bestellung aus.

Für jeden Teilauftrag gilt die Obergrenze `maximum` der Route. Selbst ein einzelner Teilauftrag kann mehrere Varianten liefern. Bei einem Limit von 20 Euro, 12 Euro Istkosten und 5 Euro offen bleiben 3 Euro. Eine Schätzung allein genügt unter einem Limit nicht. Ohne belastbare Obergrenze oder bei unklarer offener Höhe sperrt CineYML weitere Bestellungen im betroffenen Budget. Für eine Währung ohne festgelegtes Limit besteht keine Kostengrenze. Eine bestätigte Ablehnung löst die Bindung. Ein gemeldeter Istbetrag ersetzt sie genau einmal. Auch ein fertiger Take kann finanziell offen bleiben, etwa wenn der Dienst nur Verbrauchseinheiten meldet. Das Budget beruht auf den hinterlegten Preisgrenzen und den lokalen Laufdaten. Es ersetzt keine Ausgabensperre beim Anbieter.

<a id="entwicklung"></a>
## Entwicklung und CI

Die [Abnahme von 1.0 bis 1.2](tests/README.md) verbindet die Prüffälle in SpecRoad mit den ausführbaren Tests und den reproduzierbaren Medienrezepten. Die GitHub-CI installiert auch Csound 7 und verlangt die echte lokale Synthese. Alle externen Anfragen werden in den Tests simuliert.

Der Entwicklungszweig ist `dev`. Installiere für die Mitarbeit in der aktivierten Umgebung auch die Prüfwerkzeuge. Führe die Tests nach jeder Änderung mit dem frisch installierten Paket aus.

```bash
python -m pip install '.[dev]'
ruff format --check src tests tools example
ruff check src tests tools example
python -m unittest discover -s tests -v
```

Der [GitHub-Actions-Workflow](https://github.com/cdoehn/cineyml/actions/workflows/development.yml) prüft das installierte Paket und die Dokumentation bei Pushes auf `dev` und `main` sowie bei Pull Requests gegen `dev`. Er baut das Quellpaket und daraus das Wheel. Die Badges zeigen den Release-Stand, beide Branch-Prüfungen, die Zielumgebung und den verwendeten SpecRoad-Stand.

### Spezifikation und Plan lesen

Das [native SpecRoad-Projekt](spec/specroad.json) ist die fachliche Quelle. Die [Quellen des Plans](spec/spec/implementation-plans/SR-IPLAN-5T0GDQNMT2P47DQMRC8V8W6BEH.md) enthalten die Voraussetzungen und Abnahmekriterien. Öffne nach dem Klonen die beiden HTML-Dateien im Browser. Sie funktionieren offline und verweisen aufeinander.

- [Produktspezifikation](spec/generated/CineYML.html) mit Versionsfilter, Anforderungen und Prüffällen
- [Implementierungsplan](spec/generated/CineYML-Implementierungsplan.html) mit Fortschritt und Abhängigkeiten
- [SpecRoad-Befehle für Prüfung und Export](spec/README.md) und [Regeln für die Mitarbeit](AGENTS.md)
