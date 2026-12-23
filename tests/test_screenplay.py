"""AK-03 und AK-27 vom ersten Satz bis zur Szene."""

import json

from project_support import FilmCase

from cineyml.project.data import ProjectError
from cineyml.project.loader import open_project
from cineyml.screenplay import read_screenplay


def story():
    return {
        "screenplay": {
            "logline": "Am Bahnsteig entscheidet sich alles.",
            "synopsis": "Ein Zug fährt ein.",
            "treatment": "Wer bleibt?",
            "tone": "leise",
        },
        "acts": [{"id": "I", "title": "Aufbruch"}],
        "sequences": [{"id": "reise", "title": "Die Reise", "act": "I"}],
        "characters": [
            {
                "id": "mila",
                "name": "Mila",
                "age": 32,
                "description": "Schaffnerin",
                "visual_traits": ["Mütze", "Brille"],
                "voice": "alt",
                "role": "Hauptfigur",
                "notes": "ruhig",
            },
            {"id": "paul", "name": "Paul"},
        ],
        "scenes": [
            {
                "id": "zug",
                "number": 20,
                "title": "Abfahrt",
                "act": "I",
                "beats": [{"id": "fahrt", "summary": "Es geht los."}],
            },
            {
                "id": "gleis",
                "number": 10,
                "heading": {"interior_exterior": "EXT", "location": "Bahnsteig", "time": "Abend"},
                "sequence": "reise",
                "beats": [
                    {"id": "ankunft", "summary": "Der Zug hält."},
                    {"id": "wahl", "summary": "Mila zögert."},
                ],
                "content": [
                    {"type": "action", "text": "Die Tür öffnet sich.", "beat": "ankunft"},
                    {"type": "dialogue", "id": "frage", "character": "paul", "text": "Kommst du?"},
                    {"type": "action", "text": "Mila blickt auf."},
                    {
                        "type": "dialogue",
                        "id": "antwort",
                        "character": "mila",
                        "beat": "wahl",
                        "text": "Ich bleibe.",
                        "direction": "flüstert",
                    },
                ],
            },
        ],
    }


class ScreenplayTests(FilmCase):
    def test_logline_alone_and_unnumbered_scenes(self):
        data = self.get("screenplay.yml")
        data["screenplay"] = {"logline": "Am Ende bleibt der Bahnhof."}
        self.put("screenplay.yml", data)
        self.assertIn("leer", self.cli("validate"))
        self.assertEqual(json.loads(self.cli("screenplay", "list", "--json")), {"scenes": []})
        data["scenes"] = [{"id": "z", "heading": "INT. Café"}, {"id": "a", "title": "Nacht"}]
        self.put("screenplay.yml", data)
        self.assertEqual(
            self.cli("screenplay", "list").splitlines(), ["1 · z · INT. Café", "2 · a · Nacht"]
        )

    def test_numbered_scenes_and_interleaved_dialogue(self):
        self.put("screenplay.yml", story())
        self.cli("validate")
        result = self.cli("--project", self.root, "screenplay", "list", "--json", cwd=self.base)
        self.assertEqual(
            json.loads(result)["scenes"],
            [
                {"number": 10, "id": "gleis", "title": "EXT · Bahnsteig · Abend"},
                {"number": 20, "id": "zug", "title": "Abfahrt"},
            ],
        )
        scene = self.cli("screenplay", "show", "gleis")
        self.assertEqual(
            scene.splitlines()[1:],
            [
                "Die Tür öffnet sich.",
                "Paul · Kommst du?",
                "Mila blickt auf.",
                "Mila (flüstert) · Ich bleibe.",
            ],
        )
        self.assertIn("Unbekannte Szene", self.cli("screenplay", "show", "fehlt", success=False))

    def test_character_optional_details_and_name_only(self):
        self.put("screenplay.yml", story())
        text = self.cli("screenplay", "character", "mila")
        for value in ("Mila", "32", "Schaffnerin", "Hauptfigur", "Mütze", "Brille", "ruhig", "alt"):
            self.assertIn(value, text)
        self.assertEqual("paul · Paul", self.cli("screenplay", "character", "paul").strip())
        self.cli("screenplay", "character", "fehlt", success=False)

    def test_invalid_assignments_have_source_locations(self):
        for path, value, expected in (
            (("scenes", 1, "number"), 20, "number"),
            (("scenes", 1, "number"), False, "number"),
            (("scenes", 1, "number"), None, "number"),
            (("scenes", 1, "sequence"), "weg", "sequence"),
            (("sequences", 0, "act"), "II", "act"),
            (("characters", 0, "name"), " ", "name"),
            (("characters", 0, "id"), "paul", "id"),
            (("scenes", 1, "id"), "zug", "id"),
            (("scenes", 1, "content", 3, "id"), "frage", "content[3].id"),
            (("scenes", 1, "content", 1, "character"), "fremd", "content[1].character"),
            (("scenes", 1, "content", 0, "beat"), "fahrt", "content[0].beat"),
            (("scenes", 1, "content", 0, "type"), "code", "content[0].type"),
            (("scenes", 1, "heading"), None, "scenes[1]"),
        ):
            with self.subTest(path=path, value=value):
                data = story()
                item = data
                for field in path[:-1]:
                    item = item[field]
                if value is None:
                    del item[path[-1]]
                else:
                    item[path[-1]] = value
                self.put("screenplay.yml", data)
                with self.assertRaises(ProjectError) as error:
                    read_screenplay(open_project(str(self.root)))
                for detail in ("screenplay.yml", expected):
                    self.assertIn(detail, str(error.exception))
