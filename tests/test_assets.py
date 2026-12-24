"""AK-15, AK-25, AK-50 bis AK-52 mit echten lokalen Medien."""

import hashlib
import json
import os
from datetime import datetime
from unittest.mock import patch

from material import MANIFEST, MaterialCase

from cineyml.assets import Catalog
from cineyml.project.loader import open_project


class AssetTests(MaterialCase):
    def test_external_voice_copy_technical_data_and_git(self):
        path = self.audio()
        original = path.read_bytes()
        identifier = self.register("mara", path.name)
        path.unlink()
        asset = self.asset("mara")
        self.assertNotIn("selection", asset)
        self.assertNotIn("approval", asset)
        (entry,) = asset["candidates"]
        self.assertEqual(identifier, entry["id"])
        self.assertEqual(entry["origin"], "imported")
        self.assertEqual(entry["mime_type"], "audio/wav")
        self.assertEqual(entry["size_bytes"], len(original))
        self.assertEqual(entry["sha256"], hashlib.sha256(original).hexdigest())
        self.assertIsNotNone(datetime.fromisoformat(entry["created_at"]).tzinfo)
        self.assertEqual(entry["duration"], 0.25)
        self.assertEqual(
            (entry["audio_fps"], entry["channels"], entry["codec"]), (48000, 1, "pcm_s16le")
        )
        copy = self.root / entry["path"]
        self.assertTrue(copy.is_relative_to(self.root / "assets/media"))
        self.assertEqual(copy.read_bytes(), original)
        self.cli("validate", "--full")
        self.git("add", "-A")
        names = self.git("ls-files")
        self.assertIn(MANIFEST, names)
        self.assertNotIn(copy.name, names)
        self.cli("validate", "--full")

    def test_import_type_from_bytes_and_unknown_asset_do_not_copy(self):
        path = self.audio().rename(self.base / "falsches Bild.png")
        before = (self.root / MANIFEST).read_bytes()
        for name in ("ort", "unbekannt", "zug"):
            self.cli("asset", "import", name, path, success=False)
            self.assertEqual((self.root / MANIFEST).read_bytes(), before)
            self.assertFalse(any(f.is_file() for f in (self.root / "assets/media").rglob("*")))
        self.register("gong", path)
        self.assertTrue(self.asset("gong")["candidates"][0]["path"].endswith(".wav"))

    def test_other_project_folder_and_free_media_path(self):
        voice = self.audio(self.root / "takes/mara.wav")
        self.register("mara", voice)
        copy = self.root / self.asset("mara")["candidates"][0]["path"]
        self.assertNotEqual(copy.stat().st_ino, voice.stat().st_ino)
        self.assertEqual(copy.read_bytes(), voice.read_bytes())
        local = self.picture(self.root / "assets/media/images/Archiv.webp")
        self.register("ort", local)
        picture = self.asset("ort")["candidates"][0]
        self.assertEqual(self.root / picture["path"], local)
        self.assertEqual([picture["width"], picture["height"]], [80, 48])
        self.assertEqual(picture["mime_type"], "image/webp")
        video = self.video("takes/test.mp4")
        self.register("zug", video)
        data = self.asset("zug")["candidates"][0]
        self.assertEqual((data["fps"], data["duration"], data["codec"]), (25, 1, "h264"))
        self.cli("validate", "--full")

    def test_do_not_turn_a_direct_source_into_a_candidate(self):
        path = self.picture(self.root / "assets/media/images/frei.jpg")
        self.scene(path.relative_to(self.root).as_posix(), duration=1)
        self.register("ort", path)
        copy = self.root / self.asset("ort")["candidates"][0]["path"]
        self.assertFalse(copy.samefile(path))
        self.cli("validate", "--full")

    def test_direct_and_aliased_references_report_required_asset(self):
        key = self.register("ort", self.picture())
        self.approve("ort", key)
        file = self.root / self.asset("ort")["candidates"][0]["path"]
        link = file.with_name("verweis.png")
        link.symlink_to(file.name)
        alias = file.with_name("zweiter-name.png")
        alias.hardlink_to(file)
        for ref in (file, link, alias):
            self.scene(ref.relative_to(self.root).as_posix())
            error = self.cli("validate", success=False)
            self.assertIn("“ort”", error)
            self.assertIn("timeline[0].source", error)
        self.scene({"asset": "ort"})
        self.cli("validate")

    def test_two_choices_selection_and_approval_are_independent(self):
        four = self.register("ort", self.picture())
        self.cli("asset", "approve", "ort", success=False)
        self.approve("ort", four)
        original = self.asset("ort")
        seven = self.register("ort", self.picture("neu.png", "blue"))
        self.assertEqual(self.asset("ort")["approval"], original["approval"])
        self.assertEqual(self.asset("ort")["selection"], original["selection"])
        config = self.base / "config/cineyml"
        config.mkdir(parents=True)
        (config / "config.yml").write_text("actor: Regie\n")
        self.cli(
            "asset",
            "select",
            "ort",
            seven,
            env={**os.environ, "XDG_CONFIG_HOME": str(config.parent)},
        )
        asset = self.asset("ort")
        self.assertEqual(asset["selection"]["actor"], "Regie")
        self.assertIn("selected_at", asset["selection"])
        self.assertEqual(asset["approval"]["candidate"], four)
        self.assertIn("differs", self.cli("validate", "--full"))
        output = self.cli("asset", "show", "ort")
        for value in (four, seven, "Selection", "Approval", "Candidates"):
            self.assertIn(value, output)
        self.assertEqual(json.loads(self.cli("asset", "list", "--json"))["assets"][0], asset)
        self.assertEqual(json.loads(self.cli("asset", "show", "ort", "--json"))["assets"], [asset])
        self.cli("asset", "approve", "ort")
        self.assertEqual(self.asset("ort")["approval"]["candidate"], seven)
        self.approve("ort", four)
        self.assertEqual(self.asset("ort")["approval"]["candidate"], four)
        self.assertEqual(asset["candidates"], self.asset("ort")["candidates"])

    def test_invalid_missing_changed_and_reimport(self):
        first = self.register("ort", self.picture())
        self.approve("ort", first)
        second = self.register("ort", self.picture("zweites.png", "yellow"))
        self.cli("asset", "select", "blick", second, success=False)
        self.choose("ort", second)
        before = (self.root / MANIFEST).read_bytes()
        damaged = self.asset("ort")["candidates"][1]
        path = self.root / damaged["path"]
        path.unlink()
        self.cli("asset", "approve", "ort", success=False)
        path.write_bytes(self.picture("ersatz.png", "blue").read_bytes())
        self.cli("asset", "approve", "ort", success=False)
        self.assertEqual(before, (self.root / MANIFEST).read_bytes())
        third = self.register("ort", path)
        self.assertNotEqual(third, second)
        self.approve("ort", third)
        self.assertEqual(self.asset("ort")["approval"]["candidate"], third)
        self.assertEqual(self.asset("ort")["candidates"][1], damaged)
        self.assertNotEqual(self.asset("ort")["candidates"][2]["path"], damaged["path"])
        self.cli("validate")
        error = self.cli("validate", "--full", success=False)
        for part in ("ort", second, damaged["path"], "SHA-256"):
            self.assertIn(part, error)

    def test_manifest_failure_keeps_original_and_cleans_copy(self):
        project = open_project(str(self.root))
        catalog = Catalog(project)
        before = (self.root / MANIFEST).read_bytes()
        path = self.picture()
        with patch("cineyml.assets.write_yaml", side_effect=OSError("Abbruch")):
            with self.assertRaises(OSError):
                catalog.add("ort", path)
        self.assertTrue(path.is_file())
        self.assertEqual((self.root / MANIFEST).read_bytes(), before)
        self.assertFalse(any(f.is_file() for f in project.media.rglob("*")))

    def test_escaped_candidate_never_opens_external_media(self):
        self.register("ort", self.picture())
        entry = self.asset("ort")["candidates"][0]
        path = self.root / entry["path"]
        path.unlink()
        path.symlink_to(self.base / "Bild mit Leerzeichen.png")
        for extra in ([], ["--full"]):
            error = self.cli("validate", *extra, success=False)
            self.assertIn(MANIFEST, error)
            self.assertIn(entry["path"], error)
            self.assertIn("candidates[0].path", error)
