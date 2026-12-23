"""AK-03, AK-27, AK-28 und AK-30 auf Ebene der Schnittliste."""

import json
import re
import wave
from pathlib import Path

from project_support import FilmCase

from cineyml.assets import Catalog
from cineyml.project.data import ProjectError
from cineyml.project.loader import open_project
from cineyml.screenplay import read_screenplay
from cineyml.timeline import load_shots


def shot(scene, number, **extra):
    return dict(id=f"{scene}{number}", scene=scene, source={"asset": "bild"}, duration=2, **extra)


class TimelineTests(FilmCase):
    def setUp(self):
        super().setUp()
        self.put(
            "screenplay.yml",
            {
                "screenplay": {},
                "characters": [],
                "scenes": [
                    {
                        "id": name,
                        "title": name,
                        "beats": [
                            {"id": f"{name}{part}", "summary": part} for part in ("Anfang", "Ende")
                        ],
                    }
                    for name in "ABC"
                ],
            },
        )
        self.put(
            "assets/manifest.yml",
            {
                "assets": [
                    {"id": "bild", "kind": "image", "description": "Das Gleis", "candidates": []}
                ]
            },
        )

    def timeline(self, filename, *parts):
        self.put(filename, {"timeline": list(parts)})
        return {"include": filename}

    def read(self):
        project = open_project(str(self.root))
        return load_shots(project, read_screenplay(project), Catalog(project))

    def test_story_and_beat_order_independent_of_cut(self):
        first = shot("B", 1, beats=["BAnfang", "BEnde"])
        second = shot("B", 2, beats=["BEnde"])
        self.timeline("timeline.yml", first, second, shot("A", 1))
        self.assertEqual([s.beats for s in self.read()], [("BAnfang", "BEnde"), ("BEnde",), ()])
        self.assertEqual(self.cli("screenplay", "list").splitlines()[0], "1 · A · A")

    def test_station_example_from_specroad_before_import(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "spec/spec/content-blocks/SR-BLOCK-18XRAMKZM3DGZFC83EXS6WYPBZ.json"
        )
        markdown = json.loads(source.read_text())["payload"]["markdown"]
        documents = re.findall(r"```yaml\n(.*?)```", markdown, re.S)
        for filename, document in zip(
            ("screenplay.yml", "assets/manifest.yml", "timeline.yml"), documents, strict=True
        ):
            (self.root / filename).write_text(
                re.sub(r"^ +preview_candidate:.*\n", "", document, flags=re.M)
            )
        with wave.open(str(self.root / "assets/media/sounds/gong.wav"), "wb") as file:
            file.setparams((1, 2, 48000, 0, "NONE", ""))
            file.writeframes(bytes(48000))
        self.assertIn("1 Szene · 2 Einstellungen", self.cli("validate", "--full"))
        self.assertEqual([s.id for s in self.read()], ["shot-wide", "shot-close"])

    def test_flat_split_reordered_and_replaced(self):
        baseline = [shot(s, n) for s in "ABC" for n in (1, 2)]
        baseline[1]["transition"] = {"type": "crossfade", "duration": 0.5}
        self.timeline("timeline.yml", *baseline)
        flat = self.read()
        refs = []
        for i, name in enumerate("ABC"):
            last = self.timeline(f"timeline/{name}/01.yml", baseline[2 * i + 1])
            first = self.timeline(f"timeline/{name}/99.yml", baseline[2 * i])
            refs.append(self.timeline(f"timeline/{name}/index.yml", first, last))
        short = self.timeline("timeline/C/kurz.yml", shot("C", 3))
        self.timeline("timeline/C/verworfen.yml", {"include": "fehlt.yml"})
        self.timeline("timeline.yml", *refs)
        split = self.read()
        self.assertEqual([s.source.value for s in split], [s.source.value for s in flat])
        self.assertEqual(split[0].source.file, "timeline/A/99.yml")
        self.assertEqual(
            [entry.value for entry in split[0].includes],
            ["timeline/A/index.yml", "timeline/A/99.yml"],
        )
        self.assertIn(
            "3 Szenen · 6 Einstellungen",
            self.cli("--project", self.root, "validate", cwd=self.base),
        )
        original = {
            path: path.read_bytes()
            for path in self.root.rglob("*.yml")
            if path != self.root / "timeline.yml"
        }
        a, b, c = refs
        self.timeline("timeline.yml", a, c, b)
        shots = self.read()
        self.assertEqual([s.id for s in shots], ["A1", "A2", "C1", "C2", "B1", "B2"])
        self.assertEqual(shots[1].source.value["transition"]["duration"], 0.5)
        self.timeline("timeline.yml", a, short, b)
        self.assertEqual([s.id for s in self.read()], ["A1", "A2", "C3", "B1", "B2"])
        for path, content in original.items():
            self.assertEqual(path.read_bytes(), content)

    def test_missing_escaped_and_cyclic_parts(self):
        index = "timeline/A/index.yml"
        self.timeline("timeline.yml", {"include": index})
        self.timeline(index)
        (self.root / "alias.yml").symlink_to(index)
        outside = self.base / "extern.yml"
        outside.write_text("privat")
        (self.root / "extern.yml").symlink_to(outside)
        for ref, detail in (
            ("fehlt.yml", "fehlt.yml"),
            ("../extern.yml", "../extern.yml"),
            ("extern.yml", "extern.yml"),
            ("alias.yml", "Zyklus"),
            (index, "Zyklus"),
        ):
            with self.subTest(ref=ref):
                self.timeline(index, {"include": ref})
                error = self.cli("validate", success=False)
                for label in (index, "timeline[0].include", detail):
                    self.assertIn(label, error)
                self.assertNotIn("privat", error)
        self.timeline(index, {"include": "teil.yml", "id": "A1"})
        self.assertIn("timeline[0].id", self.cli("validate", success=False))

    def test_duplicate_shot_mentions_both_parts(self):
        entries = [self.timeline(f"timeline/{name}.yml", shot("A", 1)) for name in ("vor", "nach")]
        self.timeline("timeline.yml", *entries)
        error = self.cli("validate", success=False)
        for value in ("A1", "timeline/vor.yml", "timeline/nach.yml"):
            self.assertIn(value, error)

    def test_invalid_assignment_points_to_part_and_field(self):
        for key, value in (
            ("id", ""),
            ("scene", "Fremd"),
            ("beats", ["BEnde"]),
            ("source", {"asset": "unbekannt"}),
            ("source", {"file": "weg.png", "asset": "bild"}),
            ("source", None),
            ("motion", {"unklar": 4}),
            ("sfx", [{"file": "ton.wav", "asset": "ton"}]),
            ("ambience", [{"asset": "bild"}]),
            ("duration", True),
            ("source", "../bild"),
            ("j_cut", {"file": "../spur.wav"}),
        ):
            with self.subTest(key=key, value=value):
                row = shot("A", 1)
                row[key] = value
                entry = self.timeline("timeline/teil.yml", row)
                self.timeline("timeline.yml", entry)
                with self.assertRaises(ProjectError) as error:
                    self.read()
                self.assertIn("timeline/teil.yml", str(error.exception))
                self.assertIn(f"timeline[0].{key}", str(error.exception))
        doc = self.get("assets/manifest.yml")
        doc["assets"][0]["candidates"] = None
        self.put("assets/manifest.yml", doc)
        self.assertIn("assets[0].candidates", self.cli("validate", success=False))
