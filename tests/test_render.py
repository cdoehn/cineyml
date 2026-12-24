"""AK-22, AK-27, AK-33, AK-49 und AK-53 mit echter H.264- und AAC-Ausgabe."""

import hashlib
import json
import os
import shutil
import subprocess
from unittest.mock import patch

from material import MaterialCase

from cineyml.output.render import render


def streams(path):
    return json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-count_frames",
                "-show_entries",
                "stream=codec_name,avg_frame_rate,nb_read_frames,width,height,duration_ts,time_base,sample_rate",
                "-of",
                "json",
                path,
            ]
        )
    )["streams"]


def pixels(path):
    return subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            path,
            "-vf",
            "scale=1:1,format=rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )


class OutputTests(MaterialCase):
    def setUp(self):
        super().setUp()
        settings = self.get()
        settings["render"].update(width=128, height=72)
        self.put("cineyml.yml", settings)
        self.film = self.root / "output/film.mp4"

    def free_photo(self):
        path = self.picture(self.root / "assets/media/images/test.png")
        self.scene(path.relative_to(self.root).as_posix(), duration=0.4)
        return path

    def test_single_frame_film(self):
        image = self.picture(self.root / "assets/media/images/frame.png")
        self.scene(image.relative_to(self.root).as_posix(), duration=0.04)
        self.assertIn(" · 1 scene · 1 shot\n", self.cli("validate"))
        self.assertIn(" · 1 frame · ", self.cli("render"))
        video, audio = streams(self.film)
        self.assertEqual(video["nb_read_frames"], "1")
        self.assertEqual(audio["duration_ts"], 1920)

    def test_five_second_photo_and_repeat_export(self):
        key = self.register("ort", self.picture())
        self.approve("ort", key)
        self.scene({"asset": "ort"})
        self.assertIn("125 frames", self.cli("--project", self.root, "render", cwd=self.base))
        video, audio = streams(self.film)
        self.assertEqual(
            (video["codec_name"], video["avg_frame_rate"], video["nb_read_frames"]),
            ("h264", "25/1", "125"),
        )
        self.assertEqual((video["width"], video["height"]), (128, 72))
        self.assertEqual(
            (audio["codec_name"], audio["sample_rate"], audio["duration_ts"]),
            ("aac", "48000", 240000),
        )
        self.assertFalse(self.film.with_suffix(".animatic.mp4").exists())
        self.scene({"asset": "ort"}, duration=1)
        self.cli("render")
        self.assertEqual(streams(self.film)[0]["nb_read_frames"], "25")
        self.cli("validate", "--full")

    def test_video_range_and_hard_cut(self):
        self.free_photo()
        path = self.root / "takes/test.mp4"
        path.parent.mkdir()
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=72x96:r=30:d=9,drawbox=c=blue:t=fill:enable='between(t,2,7.99)'",
                "-c:v",
                "libx264",
                path,
            ],
            check=True,
        )
        doc = self.get("timeline.yml")
        doc["timeline"].append(
            {"id": "video", "scene": "bahnhof", "source": "takes/test.mp4", "start": 2, "end": 8}
        )
        self.put("timeline.yml", doc)
        self.cli("render")
        video, audio = streams(self.film)
        self.assertEqual(video["nb_read_frames"], "160")
        self.assertEqual(audio["duration_ts"], 307200)
        data = pixels(self.film)
        self.assertEqual(len(data), 160 * 3)
        self.assertTrue(
            all(red > 180 and blue < 55 for red, blue in zip(data[:30:3], data[2:30:3]))
        )
        self.assertTrue(all(red < 55 and blue > 180 for red, blue in zip(data[30::3], data[32::3])))

    def test_placeholder_black_and_empty_cut(self):
        self.cli("render", success=False)
        self.assertFalse(self.film.exists())
        self.scene({"asset": "zug"}, start=2, end=5)
        self.cli("render")
        data = pixels(self.film)
        self.assertEqual(len(data), 75 * 3)
        self.assertLess(max(data), 10)

    def test_verify_full_render_and_hidden_receipt_after_transfer(self):
        self.free_photo()
        args = ("inspect", "output", "--animatic", "--json")
        self.cli(*args, success=False)
        self.cli("render", "--animatic")
        self.cli("inspect", "output", success=False)
        result = json.loads(self.cli(*args))
        self.assertTrue(result["verified"])
        self.assertEqual((result["kind"], result["cut"]), ("animatic", "main"))
        movie, proof = [self.root / entry["path"] for entry in result["files"]]
        self.assertEqual(movie.name, "film.animatic.mp4")
        self.assertEqual(proof.name, ".film.animatic.mp4.cineyml.json")
        for entry in result["files"]:
            contents = (self.root / entry["path"]).read_bytes()
            self.assertEqual(
                (len(contents), hashlib.sha256(contents).hexdigest()),
                (entry["size_bytes"], entry["sha256"]),
            )
        proof_bytes = proof.read_bytes()
        proof.unlink()
        self.cli(*args, success=False)
        self.assertFalse(proof.exists())
        proof.write_text(json.dumps({**json.loads(proof_bytes), "cut": "another"}))
        self.cli(*args, success=False)
        proof.write_bytes(proof_bytes)
        movie.write_bytes(movie.read_bytes()[:-1])
        self.cli(*args, success=False)
        self.assertEqual(proof.read_bytes(), proof_bytes)

    def test_unauthorized_target_and_changed_movie(self):
        path = self.free_photo()
        self.film.write_bytes(b"fremder Film")
        self.assertIn("no output receipt", self.cli("render", success=False))
        self.assertEqual(self.film.read_bytes(), b"fremder Film")
        self.film.unlink()
        self.film.hardlink_to(path)
        self.assertIn("input", self.cli("render", success=False))
        self.assertTrue(self.film.samefile(path))
        self.film.unlink()
        self.cli("render")
        self.film.write_bytes(b"fremd")
        self.cli("render", success=False)
        self.assertEqual(self.film.read_bytes(), b"fremd")

    def test_other_project_and_linked_destinations(self):
        self.free_photo()
        self.cli("render")
        before = self.film.read_bytes()
        doc = self.get()
        doc["project"]["id"] = "anderer-film"
        self.put("cineyml.yml", doc)
        self.cli("render", success=False)
        self.assertEqual(self.film.read_bytes(), before)
        self.film.unlink()
        outside = self.base / "out.mp4"
        self.film.symlink_to(outside)
        self.cli("render", success=False)
        self.assertFalse(outside.exists())
        self.film.unlink()
        self.film.symlink_to("film.animatic.mp4")
        self.cli("render", success=False)
        self.assertFalse(self.film.exists())

    def test_output_rollback_if_renaming_fails(self):
        self.free_photo()
        self.cli("render")
        before = {p.name: p.read_bytes() for p in self.film.parent.iterdir()}
        self.scene({"asset": "ort"}, duration=1)
        original = os.replace

        def fail(source, target):
            if target == self.film:
                raise OSError("kein Platz")
            return original(source, target)

        with patch("cineyml.output.destination.os.replace", side_effect=fail):
            with self.assertRaises(OSError):
                render(str(self.root))
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.film.parent.iterdir()})
        self.cli("render")

    def test_missing_filter_or_encoder_preserves_output(self):
        self.free_photo()
        self.cli("render")
        before = self.film.read_bytes()
        binary = self.base / "ffmpeg"
        executable = shutil.which("ffmpeg")
        for option, feature in (("-encoders", "libx264"), ("-filters", "scale")):
            with self.subTest(feature=feature):
                binary.write_text(f"""#!/bin/sh
if [ "$2" = "{option}" ]; then
    "{executable}" "$@" | grep -vw {feature}
else
    exec "{executable}" "$@"
fi
""")
                binary.chmod(0o755)
                env = {**os.environ, "PATH": str(self.base) + ":" + os.environ["PATH"]}
                self.assertIn(feature, self.cli("render", success=False, env=env))
                self.assertEqual(self.film.read_bytes(), before)
