"""AK-25 mit echten MP4-Daten und einem unabhängigen Git-Index."""

import shutil
import subprocess

from project_support import FilmCase

from cineyml.project.data import ProjectError
from cineyml.project.loader import open_project


class MediaExclusions(FilmCase):
    def test_ffprobe_starts_at_the_first_byte_even_after_checking_the_header(self):
        sound = self.root / "aufnahme.aac"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "sine=duration=0.25", sound],
            timeout=15,
            check=True,
        )
        path = sound.rename(self.root / "ton.dat")
        self.assertIn(path.name, self.cli("validate", success=False))
        self.git("add", "ton.dat")
        path.unlink()
        self.assertIn("Git index", self.cli("validate", success=False))

    def test_metadata_only_clone_without_ignored_directories(self):
        shutil.rmtree(self.root / "assets/media")
        (self.root / "output").rmdir()
        self.cli("validate")
        self.assertFalse((self.root / "output").exists())

    def test_pictures_sound_preview_and_master_are_not_staged(self):
        picture = self.root / "assets/media/images/test.png"
        sound = self.root / "takes/test.wav"
        sound.parent.mkdir()
        for source, target in (
            ("color=size=32x32:duration=0.1", picture),
            ("sine=duration=0.25", sound),
        ):
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-nostdin",
                    "-f",
                    "lavfi",
                    "-i",
                    source,
                    "-frames:v",
                    "1",
                    target,
                ],
                timeout=15,
                check=True,
            )
        self.video("output/film.mp4")
        self.video("output/film.animatic.mp4")
        self.put("timeline/teil.yml", {"timeline": []})
        self.put("timeline.yml", {"timeline": [{"include": "timeline/teil.yml"}]})
        self.git("add", "-A")
        self.assertEqual(
            self.git("ls-files").splitlines(),
            [
                ".gitignore",
                "assets/manifest.yml",
                "cineyml.yml",
                "screenplay.yml",
                "timeline.yml",
                "timeline/teil.yml",
            ],
        )
        self.cli("validate")
        self.git("add", "-f", "takes/test.wav")
        self.assertIn("takes/test.wav", self.cli("validate", success=False))

    def test_renamed_video_and_changed_working_copy(self):
        path = self.video("takes/aufnahme.dat")
        video = path.read_bytes()
        (path.parent / "scene.yml").write_text("timeline: []\n")
        exclude = self.root / ".git/info/exclude"
        exclude.parent.mkdir(exist_ok=True)
        exclude.write_text("*.dat\n")
        self.assertIn("takes/aufnahme.dat", self.cli("validate", success=False))
        self.assertFalse((self.root / ".git/index").exists())
        with (self.root / ".gitignore").open("a") as out:
            out.write("/takes/aufnahme.dat\n")
        self.cli("validate")
        self.git("add", "-A")
        indexed = self.git("ls-files")
        self.assertNotIn("aufnahme.dat", indexed)
        for file in (
            "takes/scene.yml",
            ".gitignore",
            "assets/manifest.yml",
            "screenplay.yml",
            "cineyml.yml",
        ):
            self.assertIn(file, indexed)
        self.git("add", "--force", "takes/aufnahme.dat")
        before = (self.root / ".git/index").read_bytes()
        path.write_text("inzwischen ausgetauscht")
        error = self.cli("validate", success=False)
        self.assertIn("Git index", error)
        self.assertIn("aufnahme.dat", error)
        self.assertEqual(before, (self.root / ".git/index").read_bytes())
        self.assertEqual(path.read_text(), "inzwischen ausgetauscht")
        self.assertNotEqual(video, path.read_bytes())

    def test_custom_directories_and_explicit_media(self):
        doc = self.get()
        doc["storage"] = {"media_dir": "roh", "output_dir": "schnitt"}
        doc["render"]["output"] = "schnitt/titel.mp4"
        self.put("cineyml.yml", doc)
        self.video("roh/kandidat.mp4")
        self.video("schnitt/titel.mp4")
        external = self.video("takes/quelle.data")
        error = self.cli("validate", success=False)
        self.assertIn("roh/", error)
        self.assertIn("schnitt/", error)
        with (self.root / ".gitignore").open("a") as out:
            out.write("/roh/\n/schnitt/\n/takes/quelle.data\n")
        project = open_project(str(self.root))
        project.sources.add(external.relative_to(self.root))
        project.check_git()
        self.git("add", "-A")
        names = self.git("ls-files")
        for medium in ("kandidat.mp4", "titel.mp4", "quelle.data"):
            self.assertNotIn(medium, names)
        self.cli("validate", "--full")

    def test_even_an_empty_output_folder_needs_a_rule(self):
        file = self.root / ".gitignore"
        file.write_text(file.read_text().replace("/output/\n", ""))
        self.assertIn("output/", self.cli("validate", success=False))
        file.write_text("/assets/media/\n/output/\n*.yml\n")
        with self.assertRaisesRegex(ProjectError, "cineyml.yml"):
            project = open_project(str(self.root))
            project.check_git()
