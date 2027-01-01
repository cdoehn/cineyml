# Die Abnahme von CineYML 3.3 wiederholen

## Mediennotizen und Herkunft in 3.3

Im isolierten Testbaum nach Installation des Pakets ausführen.

```bash
PYTHONPATH=tests python -m unittest -v test_media_notes test_help_pages test_portable.Portable.test_concept_is_offline_bounded_and_includes_unscheduled_scenes test_studies
```

- AK-98/99 prüfen Zeitpunkte zwischen Bildern, Ton- und Bildbereiche, Rückverweise, Fehlermeldungen, Änderung der Montage und Offline-Betrieb.
- AK-100 prüft einen simulierten Auftrag mit zwei Ergebnissen, nachträglich geänderte Auswahl und Prompts, Wiederherstellung aus dem Lauf sowie manuelle und unvollständige Angaben. Keine kostenpflichtige Schnittstelle ist erforderlich.
- AK-101 vergleicht die HTML-Bytes mit und ohne hundert zusätzliche Kandidaten. Direkte Eingaben, zyklische Notizen, Einzel- und Gesamtschnitt, unterschiedliche Layouts und fehlende Medien getrennt prüfen.
- AK-102 vergleicht das wieder eingelesene Quellenpaket, die README und die Hilfe des installierten Programms.

## Studien, Formate und Sichtung in 3.2

In einer getrennten Arbeitskopie das Paket installieren und im Projektstamm ausführen.

```bash
PYTHONPATH=tests python -m unittest -v test_analysis_cache test_studies test_variants test_review test_help_pages
```

- AK-90/91 messen 258 Metadatenabfragen mit 46 Quellen in getrennten Prozessen. Entscheidend sind die Prozesszahlen. Laufzeiten hängen vom Rechner ab. Beschädigung, paralleler Zugriff und fehlender Platz haben eigene Proben.
- AK-92/93 verwenden synthetische Farbflächen und Videoframes als Figurenstudien. Getrennte Revisionen, die Hand mit zwei eigenen Ansichten, die Kostümänderung und der isolierte Profilausschnitt bleiben ohne Anbieter prüfbar.
- AK-94/95 prüfen die roten und blauen Ränder eines breiten Originals, Hochformatmotive, Freigabe und Rückkehr, Wechsel zwischen Bild und Video, Tonidentität, Titel, Überlagerung, Paket und Masterübergabe.
- AK-96/97 vergleichen ein fertiges Endbild mit einer unabhängigen Entnahme. Sie prüfen die Zuordnung bei gebrochenen Raten, Einzelbilder, überlappende Aufnahmen, gleichzeitige Ereignisse, HTML und JSON sowie veränderte Dateien.

## Projektion und zeitlicher Verlauf in 3.1

[AK-86 bis AK-89](test_homography.py) prüfen vier markierte Ecken und eine gerade Linie auf einem Raster von 320 × 180 Pixeln. Die Mittelpunkte der Markierungen dürfen im Ergebnis in 256 × 144 und 128 × 72 um höchstens zwei Pixel je Achse abweichen. Eine animierte Fläche mit beschnittenem Video behält die Bildmarke bei Bild 12 und den Impuls bei Sample 24000 des auf 48 kHz dekodierten Tons. Weitere Gegenproben betreffen kollabierende Vierecke, die Kameraebene, Transparenz, Masken, Wackeln, Kreuzblenden, Abschnitte und die Wiederverwendung des Caches.

Der [Pakettest](test_portable.py) bearbeitet einen Videokandidaten über stdin und vergleicht den freigegebenen mit dem späteren Arbeitsstand. Die ursprüngliche Fassung muss nach dem Archivimport dieselbe Matrix und dieselben dekodierten Bild- und Tondaten liefern. Die [Hilfetests](test_help_pages.py) gleichen die englische CLI und README ab.

```sh
PYTHONPATH=tests python -m unittest -v test_homography test_portable.Portable.test_projected_candidate_edit_freeze_and_archive test_help_pages
```

## Portable Filme und Postproduktion in 3.0

Die [Integrationstests](test_portable.py) für AK-58 bis AK-65 und AK-68 bis AK-74 starten den echten Speicherhelfer über einen isolierten Ersatz für den SSH-Transport. Temporäre Verzeichnisse ersetzen Bibliotheken und Testantworten ersetzen Kling. Die Prüfungen umfassen mehrere Medien-IDs pro Objekt, entfernte Laufwerke, unterbrochene Schreibvorgänge, ältere Freigaben, Rücknahme, alle sechs Erzählebenen, Zustände, Quellenpakete, Renderprofile, Effektketten und freiwillige Messungen. Der Archivrundlauf vergleicht die dekodierte Bildfolge und den PCM-Ton nach einem zweiten Rendern aus einem frischen Speicher.

AK-77 bis AK-79 prüfen sieben Motivarten, Zustände, Kontowechsel, Änderungen, die getrennten Bibliotheken von App und Entwickler-API und den Platzbedarf eines Motivs aus zwei Bildansichten. Testdoppel beantworten alle Anfragen. Ein nicht bestätigter Auftrag darf keine zweite Bestellung verursachen.

AK-80 bis AK-83 prüfen konstante Parameter, lineare, gehaltene und weiche Keyframes sowie stumme Csound-Kontrollwerte. Standbilder und Videos aus POV-Ray und Blender werden mit tatsächlichen Pixeln, Bildraten und Bildzahlen geprüft. Der Blender-Test lädt ein Modell nach dem Archivimport. Installiere `blender`, `povray` und `bubblewrap`. Setze `CINEYML_REQUIRE_RENDERERS=1` für einen Pflichtlauf.

Für AK-76 enthält der Testfilm auch eine noch ungeschnittene Szene und alternative Entwürfe. Der HTML-Test prüft Sprungziele, JPEG-Standbilder, eine viertelsekündige und eine begrenzte Tonprobe, die stumme Ausgabe, fehlende Medien und geschützte Zielpfade.

Die [Analysen](test_inspection.py) für AK-66, AK-67 und AK-75 verwenden kontrollierte Bildverschiebungen und bekannte Zeitstempel. Sie prüfen unter anderem ein Raster von 100 × 100 Zellen, Gegenbewegungen, Lichtwechsel und das einstellbare Zeitfenster für Tonereignisse. Die Bild-Ton-Prüfung verändert keinen Schnitt.

```bash
python -m unittest discover -s tests -p test_portable.py -v
python -m unittest discover -s tests -p test_inspection.py -v
```

## Englische Terminalhilfe und Befehlsreferenz in 2.4.1

[Die Hilfetests](test_help_pages.py) durchlaufen für CY-11.01, AK-02 und AK-19 den installierten Befehlsbaum. Prüfe mit `python -m unittest discover -s tests -p test_help_pages.py -v` beide Hilfeschalter mit englischen Texten, das Farbschema, schmale Terminals und die Klartextausgabe bei Umleitung. Der Test liest die Beispiele der englischen [Befehlsübersicht](../README.md#all-commands-at-a-glance) mit dem CLI-Parser ein, ohne Produktionsaufträge zu starten. Die [Paketprüfung](../tools/check_packages.py) vergleicht auch die englische [Audio-Anleitung](../README.md#audio-analysis) mit dem Quellpaket.

## Master und Schnittübergabe in 2.3

[AK-47 und AK-48](test_delivery.py) prüfen die Abgabe mit FFV1, ProRes, beiden Farbräumen, drei Zielbildraten und zwei Sprachfassungen. Ein eigener Prozess mit OpenTimelineIO 0.18.1 öffnet die Übergaben. Die Tests vergleichen Lücken, beide Blenden, Medienpfade und einmaligen Ersatz bei weiterhin getrennter Musik. Beschädigte Dateien, fehlende Originale und externe Links müssen scheitern. Die [Entwicklungsanleitung](../README.md#development) beschreibt die getrennte Leserumgebung.

Ein 24-Bit-Stereosignal mit vorgegebenen niederwertigen Bits prüft, dass der Master exakt die fertige Mischung übernimmt. Ein zweiter Test ändert ein Bit der Gesamtmischung nach der Abgabe und aktualisiert die Dateiprüfsumme im Bericht. Die unabhängige Prüfung der Tonspur muss die Abweichung trotzdem erkennen.

## Abschnittsausgabe in 2.2

[AK-45 und AK-46](test_sections.py) prüfen die Wiederverwendung nach Bildwechsel, Hall, geänderter Schrift und Werkzeugwechsel. Sie brechen einen Lauf ab, beschädigen zwei Ergebnisse und erzwingen beim Fortsetzen eine andere Fertigstellungsreihenfolge. Pixel und Stereo-PCM werden vor dem Kodieren byteweise verglichen.

## Bildgestaltung und Sprache in 2.1

[AK-43 und AK-44](test_finishing.py) prüfen die Pixelwerte beider Seiten einer Blende, die Wiederholbarkeit der Körnung, Masken, Farbprofile, Abnahmen und den Text über dem Bild. Eine Zweifarbenquelle mit Testton prüft variable Geschwindigkeit und drei Bindungsarten. Die Tests kopieren DejaVu Sans aus dem Ubuntu-Paket `fonts-dejavu-core` in jedes Testprojekt und vergleichen Deutsch, Englisch und die Ausgabe ohne Untertitel.

## Mehrspurmontage und Ton in 2.0

[AK-41 und AK-42](test_tracks.py) vergleichen Bildüberlagerung und Beschnitt, durchgehende Musik, versetzten Donner, Stereo-Panorama, Ein- und Ausregelzeit der Absenkung, einzeln abschaltbare Effekte und neun synchrone WAV-Ausgaben. Ein Wiederaufruf prüft die gespeicherte Abnahme einschließlich der neuen Tonquellen.

## Schnittfassungen und Abnahme in 1.3

[AK-39 und AK-40](test_editions.py) vergleichen ein 50 Bilder langes Kino und einen unabhängig geschnittenen Trailer. Die Tests tauschen die Gongfreigabe aus, ändern die Bildrate und löschen aktive Teildateien. Die gespeicherte Abnahme muss weiterhin eine bytegleiche Datei ergeben. Defekte Medien und uneindeutige Vorkommen müssen scheitern. Anmerkungen folgen dem Vorkommen oder bleiben am Filmframe. [Die Hilfetests](test_help_pages.py) durchlaufen für jeden Befehl und Unterbefehl beide Hilfeoptionen und prüfen die englische Referenz.

## Regie und Vorproduktion in 1.2

Mit `python -m unittest discover -s tests -p test_preproduction.py -v` prüfst du [AK-37 und AK-38](test_preproduction.py). Die [Anleitung zur Sichtung](../README.md#regie) zeigt das [Bahnhofsprojekt](../example/regie.py) mit einer Rückblende und zwei Kostümzuständen.

Der Vergleich misst Bildzeilen der zweiten Bahnhofspassage ab Bild 85 mit der Bewegung in der Vollvorschau und prüft einen zweiten Ausschnitt ab Bild 93 mitten in der Überblendung. Die verkleinerte Passage enthält 50 Bilder und 96 000 Samples. In den dekodierten Tonspuren trennen die Tests das Ende des Gongs mit 660 Hz, die Dialogprobe mit 880 Hz und das freigegebene Signal mit 440 Hz. Eine getrennte Messung der Bildkante prüft den Versatz von 100 und 50 Pixeln. Der Test vergleicht außerdem vor und nach dem Umschnitt die Referenzen derselben Shot-IDs.

## Medienproduktion in 1.1

Für den vollen Umfang verwende die [Csound-Installation](../README.md#produktion) und setze `CINEYML_REQUIRE_CSOUND=1`. Ohne das optionale Programm überspringt der lokale Testlauf die Synthesetests, sofern diese Variable fehlt. In GitHub Actions sind sie Pflicht. Die Anbieterprüfungen verwenden simulierte Antworten und lokal erzeugte Medien.

| Fälle | Prüfung | Dateien |
| --- | --- | --- |
| AK-04, AK-05, AK-07, AK-08, AK-09, AK-18 | Prompts, Aufträge, neun Bilder, Start- und Endbilder, Referenzen, Sprachtext und Ton | [Anbieter](test_providers.py) |
| AK-11, AK-12, AK-13, AK-14, AK-20, AK-21 | Freigabe, Kontowechsel, unterbrochene Abholung, Schutz von Zugangsdaten, Teilerfolg und frühere Laufdaten | [Läufe](test_production.py), [Anbieter](test_providers.py) |
| AK-23, AK-24 | Zusätzliche Kling-Optionen, Mehrbildelemente für Figuren und Szenen und kontogebundene Löschbestätigung | [Anbieter](test_providers.py) |
| AK-26 | WAV-Aufnahmen, Wechsel der gemessenen Frequenz nach Freigabe, Leitmotiv, Sample und unerlaubter Laufzeitzugriff | [Synthese](test_synthesis.py) |
| AK-34, AK-56 | Kostenbindung vor dem Versand, unklare Annahme, Ablehnung, Budgetgrenze und Serie ohne neues Ergebnis | [Läufe](test_production.py) |
| 1.1-13 | Übernahme eines 1.0-Films, neuer Take im fertigen Film und Folgeauftrag, Abgleich mit dem Restbudget | [Abnahmefilm](test_acceptance.py) |

## Weiterhin gültige Basis aus 1.0

Die [Prüffälle in SpecRoad](../spec/spec/tests/) legen fest, welches Verhalten zählt. Diese Übersicht zeigt, welche Tests die Fälle für 1.0 untersuchen. Für spätere Versionen gelten zusätzliche Anforderungen. Ein Eintrag in dieser Tabelle allein belegt kein erfolgreiches Ergebnis.

Die Tests verwenden Python 3.14, Git und das FFmpeg-Paket von Ubuntu 26.04 LTS. Beginne im Stammverzeichnis des ausgepackten Quellpakets oder des Repositorys mit einer aktivierten, leeren virtuellen Umgebung.

```bash
python -m pip install '.[dev]'
python -m unittest discover -s tests -v
```

Mit `python -m unittest discover -s tests -p test_acceptance.py -v` lässt sich das lokale Abnahmeprojekt getrennt wiederholen. Die Tests erzeugen Filmprojekte in temporären Ordnern. Sie verwenden ausschließlich lokale Testquellen und ändern keine persönlichen Git-Einstellungen.

| Fall | Was der Test vergleicht | Dateien |
| --- | --- | --- |
| AK-01 | Projektwahl, WAV-Dauer, Lautheit und Spitzenpegel | [Analyse](test_analysis.py), [Bahnhof](test_station.py) |
| AK-02 | Leeres Filmprojekt, Startwerte, erneuter Aufruf und Schutz vorhandener Inhalte | [Projekt](test_project.py) |
| AK-03 | Figuren, Szenen, Dialoge und mehrere Einstellungen je Szene | [Drehbuch](test_screenplay.py), [Schnittliste](test_timeline.py) |
| AK-06, AK-10 | Wechsel der wirksamen Bild-, Video- und Tonvarianten nach menschlicher Entscheidung | [Abnahmefilm](test_acceptance.py), [Assets](test_assets.py) |
| AK-15 | Importkopie, Prüfsummen, fachlicher Medientyp und fehlgeschlagene Freigabe | [Assets](test_assets.py) |
| AK-16 | Fehlende Freigaben, schwarzes Bild, Stille und Warnung | [Abnahmefilm](test_acceptance.py), [Quellen](test_sources.py) |
| AK-17 | Projektidentität, Arbeitsverzeichnis, Git-Index und Schreibabbruch | [Projekt](test_project.py), [Git](test_git_media.py) |
| AK-19 | Installierter Befehl, Hilfe, Fehlerkanal, Exitcode und JSON | [CLI](test_cli.py), [Drehbuch](test_screenplay.py), [Assets](test_assets.py) |
| AK-22 | Projektgrenze vor Lese- und Schreibzugriffen, einschließlich Symlinks | [Projekt](test_project.py), [Assets](test_assets.py), [Ausgabe](test_render.py) |
| AK-25 | Umbenannte Medien und Inhalt des Index vor und nach `git add` | [Git](test_git_media.py) |
| AK-27 | Logline, noch leere Timeline, optionale Gliederung und Beats | [Drehbuch](test_screenplay.py), [Schnittliste](test_timeline.py), [Ausgabe](test_render.py) |
| AK-28, AK-29 | Einteilige und verteilte Timeline, Bildmischung und tatsächliches Tonsignal | [Schnittliste](test_timeline.py), [Kamera](test_camera.py), [Ton](test_audio.py) |
| AK-30 | Szenentausch mit Bildprobe, kürzere Variante, neue Nachbarn und Schlussblende | [Abnahmefilm](test_acceptance.py), [Schnittliste](test_timeline.py), [Zeitrechnung](test_cut.py) |
| AK-31 | Vollständiger lokaler Film vor und nach dem Umschnitt | [Abnahmefilm](test_acceptance.py) |
| AK-32, AK-57 | Interpolation, Kamerastoß, Seed, Zeitfenster und 100 Pixel Rand | [Kamera](test_camera.py) |
| AK-33 | Bild- und Videoformate, Quellausschnitt, Blenden und Tonanschlüsse | [Abnahmefilm](test_acceptance.py), [Ausgabe](test_render.py), [Kamera](test_camera.py), [Ton](test_audio.py) |
| AK-35, AK-36 | Sechs Sekunden, 150 Bilder, gleichzeitiger Gong und Stoß bei Bild 85, Austausch nur im Animatic | [Bahnhof](test_station.py), [Quellen](test_sources.py) |
| AK-49 | Direkte FFmpeg-Ausgabe, fehlender Filter oder Encoder und Eingabeschutz | [Ausgabe](test_render.py), [Projekt](test_project.py), [Ton](test_audio.py) |
| AK-50 | Beispiel vor Import, doppelte Schlüssel, Pflichtwerte und Feldtypen | [Projekt](test_project.py), [Schnittliste](test_timeline.py), [Assets](test_assets.py) |
| AK-51, AK-52 | Dateialiase, Platzhalter und Neuimport bei bleibendem Altbefund | [Assets](test_assets.py), [Quellen](test_sources.py), [Abnahmefilm](test_acceptance.py) |
| AK-53 | Schutz fremder und veränderter Ziele, erneuter Export und Abbruch | [Ausgabe](test_render.py) |
| AK-54 | Absolute Bild- und Samplegrenzen, ungültige Dreifachblende | [Zeitrechnung](test_cut.py) |
| AK-55 | Dialog, Musik, Videoton, Vorlauf und 288 000 abspielbare Samples | [Ton](test_audio.py) |

## Vergleichsfilm

[Das Medienrezept](material.py) erzeugt verschiedenfarbige Bilder und Sinustöne mit bekannten Frequenzen. [Der Abnahmefilm](test_acceptance.py) zeigt zuerst ein blaues Bild, dann ein grünes und zuletzt einen roten Videoclip. Jede Einstellung dauert eine Sekunde. Die Sprache bei 440 Hz beginnt nach 0,5 Sekunden, das Signal bei 880 Hz nach 2,2 Sekunden. Beim Vorziehen der Videoszene wandern diese Einsätze auf 1,5 und 0,2 Sekunden. Damit lässt sich eine Änderung am Schnitt direkt am Bild und am dekodierten Ton erkennen.

Für eine sichtbare Vorführung erzeugt [das Bahnhofsrezept](../example/bahnhof.py) ein bleibendes Projekt nach Kapitel 1. Die [Bedienungsanleitung](../README.md#bahnhof) führt durch Vorschau und Freigabe.
