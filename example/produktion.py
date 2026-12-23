"""Bahnhofsprojekt mit zwei lokalen Csound-Aufträgen aus der Spezifikation."""

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

from bahnhof import build

from cineyml.project.data import load_yaml, write_yaml


def production(root):
    build(root)
    source = Path(__file__).resolve().parent
    chapter = source.parent / "spec/spec/content-blocks/SR-BLOCK-6X9BECMGQJ2ERS2DGZP8B8NSRR.json"
    text = json.loads(chapter.read_bytes())["payload"]["markdown"]
    (program,) = re.findall(r"\x60{3}yaml\n(.*?)\x60{3}", text, re.S)
    (root / "generation.yml").write_text(program, encoding="utf-8")
    (root / "csound").mkdir()
    for name in ("gong.csd", "motiv.csd"):
        shutil.copyfile(source / name, root / "csound" / name)
    manifest = root / "cineyml.yml"
    settings = load_yaml(manifest, manifest.name).value
    settings["files"].update(generation="generation.yml", runs_dir="generation-runs")
    settings["generation_profile"] = "default"
    write_yaml(manifest, settings)
    assets = root / "assets/manifest.yml"
    catalog = load_yaml(assets, assets.name).value
    catalog["assets"].extend(
        [
            dict(
                id="station-gong", kind="sound", description="Gong der Bahnhofsuhr", candidates=[]
            ),
            dict(id="leitmotiv", kind="music", description="Maras Motiv", candidates=[]),
        ]
    )
    write_yaml(assets, catalog)
    cut = root / "timeline.yml"
    edit = load_yaml(cut, cut.name).value
    edit["timeline"][1]["sfx"] = [{"asset": "station-gong", "at": 0.4}]
    write_yaml(cut, edit)
    subprocess.run(["cineyml", "validate", "--full"], cwd=root, check=True)
    print(
        "Mit cineyml job list die Syntheseaufträge ansehen. Vor der Freigabe bleibt der Gong stumm."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Neuer oder leerer Filmordner")
    production(parser.parse_args().directory)
