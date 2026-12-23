# CineYML

[![Version 1.0.0](https://img.shields.io/badge/Release-1.0.0-176253)](https://github.com/cdoehn/cineyml/releases/tag/v1.0.0)
[![Prüfungen auf main](https://github.com/cdoehn/cineyml/actions/workflows/development.yml/badge.svg?branch=main&event=push)](https://github.com/cdoehn/cineyml/actions/workflows/development.yml?query=branch%3Amain)
[![Entwicklung auf dev](https://github.com/cdoehn/cineyml/actions/workflows/development.yml/badge.svg?branch=dev&event=push)](https://github.com/cdoehn/cineyml/actions/workflows/development.yml?query=branch%3Adev)
[![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Ubuntu 26.04 LTS](https://img.shields.io/badge/Ubuntu-26.04%20LTS-E95420?logo=ubuntu&logoColor=white)](#installation)
[![FFmpeg 8.0.1](https://img.shields.io/badge/FFmpeg-8.0.1-237A34?logo=ffmpeg&logoColor=white)](#umgebung-pruefen)
[![SpecRoad 1.2.0](https://img.shields.io/badge/SpecRoad-1.2.0-5937A4)](spec/README.md)

CineYML schneidet aus lokalen Bildern, Videos und Tonaufnahmen einen Film. Im Drehbuch beschreibst du die Geschichte. Die Schnittliste legt fest, was wann zu sehen und zu hören ist. So kannst du eine Szene umstellen, ohne Bilddateien umzubenennen oder die Tonspur von Hand zu verschieben.

**Version 1.0.0** arbeitet mit Filmprojekten im Format `1.1`. Du kannst allein, im Team oder mit Codex an den YAML-Dateien arbeiten. Das Storyboard zeigt den Schnitt schon vor dem ersten Import. Ein Animatic lässt dich Entwurfsbilder sichten, bevor du sie für den Film freigibst. Vorschau und Film entstehen lokal als getrennte MP4-Dateien mit H.264-Bild und AAC-Ton.

[Installation](#installation) · [Verfügbare Befehle](#verfuegbar) · [Filmprojekt ab 1.0](#filmprojekt) · [Beispiel am Bahnhof](#bahnhof) · [Produktion ab 1.1](#produktion) · [Entwicklung und CI](#entwicklung)

## Installation

Verwende Ubuntu 26.04 LTS und das mitgelieferte Python 3.14.x. Die virtuelle Umgebung hält die Python-Pakete des Werkzeugs getrennt vom System. Das Ubuntu-Paket `ffmpeg` liefert beide benötigten Programme. Reguläre Ubuntu-Aktualisierungen sind vorgesehen.

```bash
sudo apt update
sudo apt install git python3.14-venv ffmpeg
git clone --branch v1.0.0 --depth 1 https://github.com/cdoehn/cineyml.git
cd cineyml
/usr/bin/python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install .
cineyml --version
cineyml doctor
```

Falls du das Repository schon hast, beginne in dessen Stammverzeichnis mit dem Anlegen der Umgebung. Öffnest du später ein neues Terminal, genügt dort `source .venv/bin/activate`. Danach funktioniert `cineyml` auch außerhalb des Quellordners. Mit `deactivate` verlässt du die Umgebung.

Für die reine CLI-Installation gibt es beim [GitHub-Release](https://github.com/cdoehn/cineyml/releases/tag/v1.0.0) das Wheel `cineyml-1.0.0-py3-none-any.whl`. Lade die Datei und `SHA256SUMS` in einen neuen Ordner, aktiviere dort eine Python-3.14-Umgebung und prüfe das Paket vor der Installation.

```bash
sha256sum --check --ignore-missing SHA256SUMS
python -m pip install ./cineyml-1.0.0-py3-none-any.whl
cineyml doctor
```

Das Quellpaket `cineyml-1.0.0.tar.gz` enthält zusätzlich das Bahnhofsbeispiel, die Tests und das SpecRoad-Projekt. Die Installation benötigt die YAML-Bibliothek `ruamel.yaml`. Nach der Installation funktionieren die Projektbefehle ohne Netzverbindung.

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
| `cineyml render --animatic` | Rendert eine eigene Vorschau nach `output/film.animatic.mp4`. Nur hier kann ein Bild-Shot mit `preview_candidate` ausdrücklich einen Entwurf verwenden. Sonst gelten die normalen Quellen. |
| `cineyml render` | Rendert den Film nach `output/film.mp4`. Bei Assets zählen die Freigaben. Eine bloße Auswahl oder ein Vorschaukandidat ändert den Film nicht. |

Vor der Ausgabe prüft CineYML die Integrität der verwendeten Quellen. `strict: true` stoppt die Ausgabe bei fehlender Freigabe. Im Animatic darfst du weiterhin ein Bild über `preview_candidate` benennen. Mit `strict: false` bleibt fehlender Ton stumm und für offene Bilder erscheint Schwarz, sofern die Dauer feststeht. Bei einer fehlenden Videofreigabe braucht der Shot dazu eine `duration` oder einen begrenzten Quellausschnitt. Eine fehlerhafte verwendete Datei stoppt die Ausgabe in beiden Modi.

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

Die [Abnahme für Version 1.0](tests/README.md) verbindet die 28 Prüffälle aus SpecRoad mit den ausführbaren Tests und den reproduzierbaren Medienrezepten.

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
