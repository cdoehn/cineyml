"""Exercise the authoring path against the installed package, with no paid requests."""

import json
import os
import subprocess
from unittest.mock import patch

from material import MaterialCase
from project_support import FilmCase


class Authoring(FilmCase):
    def update(self, level, *args, data, dry=False, ok=True):
        result = subprocess.run(
            [
                "cineyml",
                "edit",
                "set",
                level,
                *args,
                "--file",
                "-",
                "--json",
                *(["--dry-run"] if dry else []),
            ],
            cwd=self.root,
            input=data,
            text=True,
            capture_output=True,
            timeout=25,
            check=False,
        )
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode, 0 if ok else 1, result.stderr)
        return json.loads(result.stdout) if ok else result.stderr

    def test_roundtrip(self):
        script = self.root / "screenplay.yml"
        script.write_text("# preserve this\n" + script.read_text())
        previous = script.read_bytes()
        text = "Stiller Himmel\nSäulen aus Dampf.\n"
        change = self.update("film", "--field", "synopsis", data=text, dry=True)
        self.assertEqual(change["entry"]["synopsis"], text)
        self.assertEqual(previous, script.read_bytes())
        self.update("film", "--field", "synopsis", data=text)
        self.assertIn("# preserve this", script.read_text())
        self.update("act", "a", data="title: The encounter")
        self.update("sequence", "q", data="title: Discovery\nact: a")
        self.update("scene", "s", data="heading: Cave\nsequence: q")
        self.update("scene", "s2", data="heading: Outside")
        self.update("beat", "look", "--scene", "s", data="summary: Watch the sky")
        self.update("character", "pilot", data="name: Mara")
        self.update(
            "scene",
            "s",
            data="""content:
- {type: action, beat: look, text: She looks up.}
- {type: dialogue, character: pilot, beat: look, id: question, text: Now?}
""",
        )
        video = "assets/media/videos/movie.mp4"
        self.video(video)
        file = "timeline/act/first.yml"
        self.update(
            "shot", "one", "--timeline", file, data=f"scene: s\nbeats: [look]\nsource: {video}"
        )
        self.update("shot", "two", "--timeline", file, data=f"scene: s2\nsource: {video}")
        previous = (self.root / file).read_bytes()
        self.cli("edit", "set", "scene", "s2", "--before", "s")
        self.assertEqual(previous, (self.root / file).read_bytes())
        snapshot = script.read_bytes()
        self.cli("edit", "set", "shot", "two", "--before", "one")
        self.assertEqual(snapshot, script.read_bytes())
        self.assertEqual(self.get(file)["timeline"][0]["id"], "two")
        self.assertEqual(self.get("screenplay.yml")["scenes"][0]["id"], "s2")
        for args in [
            ("film",),
            ("act", "a"),
            ("sequence", "q"),
            ("scene", "s"),
            ("beat", "look", "--scene", "s"),
            ("shot", "two"),
        ]:
            self.assertTrue(json.loads(self.cli("edit", "get", *args, "--json"))["entry"])
        (self.root / "tone.txt").write_text("Tenser\nand colder.")
        self.cli("edit", "set", "film", "--field", "tone", "--file", "tone.txt")
        self.assertEqual(self.get("screenplay.yml")["screenplay"]["synopsis"], text)
        self.cli("validate", "--full")
        self.assertFalse(any((self.root / "output").iterdir()))

    def test_aliases_and_invalid_input_do_not_change_siblings(self):
        script = self.root / "screenplay.yml"
        script.write_text("""screenplay: {}
characters: []
acts: [&shared {id: one, title: First}]
sequences: [*shared]
scenes: []
""")
        self.cli("validate")
        before = script.read_bytes()
        error = self.update("act", "one", data="title: Second", ok=False)
        self.assertIn("YAML alias", error)
        self.update("film", "--field", "title", data="a\0b", ok=False)
        self.update("film", data="title: A\ntitle: B", ok=False)
        self.update("film", data="tone: .nan", ok=False)
        self.cli("edit", "set", "act", "ghost", "--before", "one", success=False)
        self.assertEqual(script.read_bytes(), before)
        self.update("film", data="title: Light")
        self.assertIn("*shared", script.read_text())
        self.assertEqual(self.get(script)["sequences"][0]["title"], "First")

    def test_invalid_is_atomic(self):
        self.update("scene", "one", data="title: First")
        before = {p: p.read_bytes() for p in self.root.rglob("*.yml")}
        for level, args, data in [
            (
                "shot",
                ["two", "--timeline", "timeline/broken.yml"],
                "scene: missing\nsource: missing",
            ),
            ("scene", ["one"], "act: invalid"),
            ("film", [], "id: other"),
            ("beat", ["b", "--scene", "missing"], "summary: test"),
            (
                "prompt",
                ["p"],
                "type: image\ntext: Example\nreferences: [{kind: file, file: ../secret}]",
            ),
        ]:
            self.update(level, *args, data=data, ok=False)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*.yml")})
        self.assertFalse((self.root / "timeline" / "broken.yml").exists())

    @patch.dict(os.environ, {"LC_ALL": "de_DE.UTF-8", "LANGUAGE": "de"})
    def test_locale(self):
        self.assertIn("Validated", self.cli("validate"))
        self.assertIn("Missing or invalid", self.cli("unknown", success=False))
        self.assertIn("ffmpeg", self.cli("doctor"))
        self.assertIn("Unknown scene", self.cli("screenplay", "show", "nein", success=False))


class References(MaterialCase):
    def test_mixed_reuse_reorder_and_errors(self):
        image = self.picture(self.root / "assets/media/images/mood.png")
        candidate = self.register("ort", self.picture("other.png"))
        video = "assets/media/videos/test.mp4"
        self.video(video)
        self.audio(self.root / "assets/media/sounds/cue.wav")
        (self.root / "note.xyz").write_text("Do not execute")
        references = [
            dict(kind="image", file=str(image.relative_to(self.root)), purpose="sky"),
            dict(kind="image", asset="ort", candidate=candidate),
            dict(kind="video", file=video),
            dict(kind="frame", file=video, timecode="00:00:00:24"),
            dict(kind="frame", file=video, frame=0),
            dict(kind="audio", file="assets/media/sounds/cue.wav"),
            dict(kind="file", file="note.xyz", purpose="Beschriftung"),
        ]
        self.put("patch.yml", dict(text="Nacht", type="image", references=references))
        update = ("edit", "set", "prompt", "idea", "--file", "patch.yml")
        self.cli(*update)
        self.cli("validate")
        self.assertEqual(
            json.loads(self.cli("prompt", "show", "idea", "--json"))["references"], references
        )
        self.assertIn("Beschriftung", self.cli("prompt", "show", "idea"))
        self.put("patch.yml", dict(references=references[1::-1]))
        self.cli(*update)
        self.assertEqual(
            json.loads(self.cli("prompt", "show", "idea", "--json"))["references"],
            references[1::-1],
        )
        snapshot = (self.root / "generation.yml").read_bytes()
        (self.root / "alias").symlink_to(self.base / "other.png")
        for bad in [
            dict(kind="image", asset="missing"),
            dict(kind="file", file="alias"),
            dict(kind="frame", file=video, frame=25),
            dict(kind="file", file="missing"),
            dict(kind="frame", file=video, timecode="00:00:00:25"),
        ]:
            self.put("patch.yml", dict(references=[references[0], bad]))
            error = self.cli(*update, success=False)
            self.assertIn("idea", error)
            self.assertIn("reference [1]", error)
            self.assertEqual(snapshot, (self.root / "generation.yml").read_bytes())
        self.assertFalse((self.root / "generation-runs").exists())
