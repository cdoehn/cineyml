# Die Abnahme von CineYML 1.0 wiederholen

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
