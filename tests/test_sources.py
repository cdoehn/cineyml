"""AK-16, AK-35, AK-36, AK-51 und AK-52 vor der Bildausgabe."""

import json
from fractions import Fraction

from material import MANIFEST, MaterialCase

from cineyml.project.data import ProjectError
from cineyml.project.loader import open_project
from cineyml.sources import resolve_clips


class ResolutionTests(MaterialCase):
    def resolve(self, mode="film"):
        return resolve_clips(open_project(str(self.root)), mode)

    def test_storyboard_before_first_import_description_and_missing_duration(self):
        self.scene({"asset": "ort"})
        output = self.cli("storyboard")
        for text in ("bahnhof", "shot", "5 s", "Beschreibung ort", "Asset ort", "Picture pending"):
            self.assertIn(text, output)
        self.scene({"asset": "zug"}, description="Abfahrt")
        output = self.cli("storyboard")
        self.assertIn("Duration pending", output)
        self.assertIn("Abfahrt", output)
        data = json.loads(self.cli("storyboard", "--json"))
        self.assertIsNone(data["shots"][0]["duration"])
        self.assertEqual(data["shots"][0]["status"], "open")
        with self.assertRaisesRegex(ProjectError, "Unknown duration"):
            self.resolve()
        self.cli("validate", success=False)

    def test_tolerant_and_strict_placeholder_policy(self):
        key = self.register("zug", self.video("takes/zug.mp4"))
        self.choose("zug", key)
        self.scene({"asset": "zug"}, start=2, end=5, sfx=[{"asset": "gong"}])
        clips, warnings, _ = self.resolve()
        self.assertEqual(clips[0].picture.status, "black")
        self.assertEqual(clips[0].sounds[0].source.status, "silent")
        self.assertEqual(clips[0].duration, 3)
        self.assertIn(key, warnings[0])
        self.assertIn("gong", warnings[1])
        doc = self.get()
        doc["render"]["strict"] = True
        self.put("cineyml.yml", doc)
        with self.assertRaisesRegex(ProjectError, "not approved"):
            self.resolve()
        self.scene({"asset": "zug"}, start=2, end=5, duration=4)
        self.cli("validate", success=False)

    def test_preview_choice_and_active_approval_are_different(self):
        first = self.register("ort", self.picture())
        second = self.register("ort", self.picture("neu.png", "yellow"))
        self.approve("ort", first)
        self.choose("ort", second)
        self.scene({"asset": "ort"}, preview_candidate=second)
        before = (self.root / MANIFEST).read_bytes()
        self.cli("validate")
        self.assertIn("draft", self.cli("storyboard"))
        self.assertEqual(self.resolve("animatic")[0][0].picture.candidate, second)
        self.assertEqual(self.resolve()[0][0].picture.candidate, first)
        self.assertEqual((self.root / MANIFEST).read_bytes(), before)
        self.scene({"asset": "ort"}, preview_candidate="falsch")
        self.cli("validate", success=False)
        with self.assertRaisesRegex(ProjectError, "preview_candidate"):
            self.resolve("animatic")
        self.assertEqual(self.resolve()[0][0].picture.candidate, first)

    def test_bad_hash_is_fatal_only_for_bound_outputs(self):
        key = self.register("ort", self.picture())
        self.approve("ort", key)
        self.scene({"asset": "ort"}, preview_candidate=key)
        candidate = self.asset("ort")["candidates"][0]
        path = self.root / candidate["path"]
        path.write_bytes(self.picture("neu.png", "blue").read_bytes())
        for mode in ("film", "animatic", "validate"):
            with self.assertRaisesRegex(ProjectError, "SHA-256"):
                self.resolve(mode)
        replacement = self.register("ort", path)
        self.approve("ort", replacement)
        self.assertEqual(self.resolve()[0][0].picture.candidate, replacement)
        self.cli("validate", "--full", success=False)

    def test_strict_preview_without_approval(self):
        key = self.register("ort", self.picture())
        doc = self.get()
        doc["render"]["strict"] = True
        self.put("cineyml.yml", doc)
        self.scene({"asset": "ort"}, preview_candidate=key)
        self.assertEqual(self.resolve("animatic")[0][0].picture.status, "preview")
        with self.assertRaisesRegex(ProjectError, "not approved"):
            self.resolve()
        self.scene({"asset": "zug"}, preview_candidate=key, duration=3)
        self.assertIn("preview_candidate", self.cli("validate", success=False))

    def test_free_video_interval_and_audio(self):
        self.video("takes/zug.mp4")
        self.audio(self.root / "takes/gong.wav")
        self.scene("takes/zug.mp4", start=0.1, end=0.6, sfx=[{"file": "takes/gong.wav", "at": 0.1}])
        clip = self.resolve()[0][0]
        self.assertEqual(clip.source_start, Fraction(1, 10))
        self.assertEqual(clip.duration, Fraction(1, 2))
        self.assertEqual(clip.picture.status, "direct")
        self.assertEqual(len(clip.picture.sha256), 64)
        self.assertEqual(clip.sounds[0].source.kind, "audio")
        self.assertIn("zug.mp4", self.cli("storyboard"))
        for options in (
            {"end": 1.1},
            {"start": 0.6, "end": 0.5},
            {"video_audio": True},
            {"start": 0.5, "duration": 0.75},
            {"start": -1},
            {"end": "2"},
        ):
            self.scene("takes/zug.mp4", **options)
            self.cli("validate", success=False)
        self.scene("takes/gong.wav")
        self.assertIn("media type", self.cli("validate", success=False))
        self.scene("takes/zug.mp4", sfx=[{"file": "takes/zug.mp4"}])
        self.assertIn("media type", self.cli("validate", success=False))
