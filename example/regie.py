"""Zwei Bahnhofspassagen mit Rückblende, Kostümwechsel und Testtönen."""

import argparse
import json
import subprocess
from pathlib import Path

from bahnhof import build, generate, portrait

from cineyml.project.data import load_yaml, write_yaml


def prepare(root):
    build(root)

    def read(name):
        return load_yaml(root / name, name).value

    def save(name, data):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        write_yaml(path, data)

    def cli(*args):
        return subprocess.check_output(["cineyml", *args], cwd=root, text=True)

    def approve(asset, candidate):
        cli("asset", "select", asset, candidate)
        cli("asset", "approve", asset)

    def take(name, filename, source, audio=False):
        path = Path("assets/media") / ("speech" if audio else "images") / filename
        generate(source, root / path, audio=audio)
        cli("asset", "import", name, path)
        candidates = json.loads(cli("asset", "show", name, "--json"))["assets"][0]["candidates"]
        return candidates[-1]["id"]

    catalog = read("assets/manifest.yml")
    catalog["assets"].extend(
        [
            dict(
                id="mara-now",
                kind="image",
                description="Mara mit aufgerissener Schulter",
                candidates=[],
            ),
            dict(
                id="stimme", kind="speech", description="Maras Satz als Messsignal", candidates=[]
            ),
        ]
    )
    save("assets/manifest.yml", catalog)
    for asset in catalog["assets"][:2]:
        approve(asset["id"], asset["candidates"][0]["id"])
    torn = (
        portrait()
        + ",drawbox=x=281:y=445:w=48:h=9:c=0xecc47d:t=fill,drawbox=x=311:y=454:w=35:h=10:c=0xecc47d:t=fill"
    )
    approve("mara-now", take("mara-now", "riss.png", torn))
    approve(
        "stimme",
        take("stimme", "stimme.wav", "sine=frequency=440:sample_rate=48000:duration=1", True),
    )
    draft = take("stimme", "probe.wav", "sine=frequency=880:sample_rate=48000:duration=1", True)

    project = read("cineyml.yml")
    project["project"]["title"] = "Der letzte Zug"
    project["render"].update(width=640, height=360, strict=True)
    project["files"]["bible"] = "bible/index.yml"
    save("cineyml.yml", project)
    character = "bible/characters/mara.yml"
    save(
        "bible/index.yml",
        dict(
            entries=[character],
            visual_style="bible/visual-style.yml",
            sound_style="bible/sound-style.yml",
            direction={"perspective": "Augenhöhe", "light": "Oberlicht"},
        ),
    )
    save(
        "bible/visual-style.yml",
        dict(
            description="Blau mit warmen Reflexen",
            references=[dict(asset="station-wide", kind="image")],
        ),
    )
    save("bible/sound-style.yml", dict(description="Ein Gong unterbricht die Stille."))
    save(
        character,
        dict(
            id="mara",
            kind="character",
            character="mara",
            description="Reisende",
            states={
                "riss": dict(
                    clothing="Mantel mit Riss", references=[dict(kind="image", asset="mara-now")]
                ),
                "damals": dict(
                    clothing="Sauberer Mantel", references=[dict(kind="image", asset="mara-close")]
                ),
            },
        ),
    )
    script = read("screenplay.yml")
    script["sequences"] = [
        dict(id="nacht", title="Die Nacht"),
        dict(id="traum", title="Erinnerung"),
    ]
    script["scenes"] = [
        dict(
            id="bahnhof",
            title="Am Gleis",
            sequence="nacht",
            states={"mara": "riss"},
            direction={"light": "Kaltes Gegenlicht"},
            content=[dict(id="satz", type="dialogue", character="mara", text="Er kommt.")],
        ),
        dict(id="frueher", title="Rückblende", sequence="traum", states={"mara": "riss"}),
    ]
    save("screenplay.yml", script)
    save(
        "timeline.yml",
        {
            "timeline": [
                dict(
                    id="gleis",
                    scene="bahnhof",
                    source={"asset": "station-wide"},
                    duration=2,
                    direction={"shot_size": "Totale"},
                ),
                dict(
                    id="blick",
                    scene="frueher",
                    source={"asset": "mara-close"},
                    duration=2,
                    states={"mara": "damals"},
                    direction={"light": "Abendsonne"},
                    transition={"type": "crossfade", "duration": 0.6},
                    sfx=[dict(file="assets/media/sounds/gong.wav", at=1.2)],
                ),
                dict(
                    id="zurueck",
                    scene="bahnhof",
                    source={"asset": "mara-now"},
                    duration=2,
                    direction={
                        "shot_size": "Nah",
                        "focal_length": "50 mm",
                        "acting": "Kopf heben",
                        "camera": "Ruhig auslaufen",
                    },
                    motion={"keyframes": [{"time": 0, "x": 100}]},
                    shake={"start": 0.2, "duration": 0.8, "strength": 10, "seed": 1234},
                    sfx=[dict(asset="stimme", dialogue="satz", at=0.4, preview_candidate=draft)],
                ),
            ]
        },
    )
    cli("validate", "--full")
    print(
        "Regieprojekt fertig. Der Entwurf verwendet 880 Hz, die Freigabe 440 Hz als Sprachplatzhalter."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Neuer oder leerer Filmordner")
    prepare(parser.parse_args().directory)
