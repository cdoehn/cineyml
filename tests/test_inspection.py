"""Measure known translations independently of a camera pan. No provider or project media."""

import json
import random
import subprocess

from material import MaterialCase


class Inspection(MaterialCase):
    def moving(self, shift, pan=0):
        rng = random.Random(44)
        w, h = 256, 144
        tile = 60
        bg = rng.randbytes(w * h)
        obj = rng.randbytes(tile**2)
        frames = []
        for i in range(12):
            t = min(i, 6)
            x = 105 + t * (shift + pan)
            frame = bytearray()
            for y in range(h):
                row = bg[y * w : (y + 1) * w]
                k = (-t * pan) % w
                row = row[k:] + row[:k]
                if 42 <= y < 42 + tile:
                    offset = (y - 42) * tile
                    row = row[:x] + obj[offset : offset + tile] + row[x + tile :]
                frame.extend(row)
            frames.append(frame)
        file = f"assets/media/videos/shot-{shift}-{pan}.mkv"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "gray",
                "-s",
                f"{w}x{h}",
                "-r",
                "24",
                "-i",
                "pipe:0",
                "-c:v",
                "ffv1",
                self.root / file,
            ],
            input=b"".join(frames),
            check=True,
            timeout=10,
        )
        return file

    def test_motion_both_directions_against_pan_and_stop(self):
        for shift, pan, expected in [(-3, 4, "left"), (3, -4, "right")]:
            video = self.moving(shift, pan)
            self.scene(
                video,
                inspection={
                    "first": 0,
                    "end": 12,
                    "region": [115, 52, 40, 40],
                    "expect": expected,
                    "freeze": 5,
                },
            )
            self.cli("validate")
            report = json.loads(self.cli("inspect", "motion", "--shot", "shot", "--json"))
            self.assertEqual(report["direction"], expected, report)
            self.assertTrue(report["matches"])
            self.assertEqual(report["freeze_frames"], [[6, 12]])
            self.assertEqual(report["stationary_frames"], [[6, 12]])
            for step in report["pairs"][:6]:
                self.assertAlmostEqual(step["background_px"][0], pan, delta=0.25)
                self.assertAlmostEqual(step["vector_px"][0], shift, delta=0.25)
            first = self.cli("inspect", "motion", video, "--end", "6", "--json")
            self.assertEqual(first, self.cli("inspect", "motion", video, "--end", "6", "--json"))
            self.assertEqual(json.loads(first)["direction"], "right" if pan > 0 else "left")

    def test_flat_frames_and_boundaries(self):
        video = "assets/media/videos/blank.mp4"
        self.video(video)
        opts = ("inspect", "motion", video)
        data = json.loads(self.cli(*opts, "--expect", "right", "--json"))
        self.assertEqual(data["direction"], "unclear")
        self.assertIsNone(data["matches"])
        self.assertEqual(data["freeze_frames"], [[0, 25]])
        self.assertEqual(data["pairs"][0]["points"], 0)
        self.assertIn("insufficient", self.cli(*opts))
        for bad in [
            ("--region", "0", "0", "65", "32"),
            ("--first", "-1"),
            ("--end", "26"),
            ("--freeze", "1"),
        ]:
            self.cli(*opts, *bad, success=False)
        self.cli("inspect", "join", video, "../external", success=False)
        self.assertEqual(
            json.loads(self.cli("inspect", "join", video, video, "--json"))["color_distance"], 0
        )
        blue = "assets/media/images/blue.png"
        self.picture(self.root / blue, color="blue")
        result = json.loads(self.cli("inspect", "join", video, blue, "--json"))
        self.assertGreater(result["color_distance"], 0.9)
        self.assertLess(result["luma_delta"], -20)
        self.assertFalse(any((self.root / "output").iterdir()))

    def test_precise_duration_video_preview_and_approval(self):
        path = self.base / "clip.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:s=64x64:r=24",
                "-frames:v",
                "26",
                path,
            ],
            check=True,
        )
        key = self.register("zug", path)
        doc = self.get()
        doc["render"].update(width=64, height=64, fps=24, strict=True)
        self.put("cineyml.yml", doc)
        self.scene({"asset": "zug"}, preview_candidate=key, end={"frame": 26})
        self.cli("validate", "--full")
        self.assertIn("26 frames", self.cli("render", "--animatic"))
        self.assertNotIn("approval", self.asset("zug"))
        self.cli("render", success=False)
        self.approve("zug", key)
        self.assertIn("26 frames", self.cli("render"))
        self.scene({"asset": "zug"}, end={"frame": 27})
        self.cli("validate", success=False)

    def test_exact_frame_map(self):
        from test_render import pixels

        path = "assets/media/videos/steps.mp4"
        clip = self.root / path
        data = b"".join(
            bytes(color) * (64 * 64)
            for color in [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]
        )
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                "64x64",
                "-r",
                "24",
                "-i",
                "pipe:0",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                clip,
            ],
            input=data,
            check=True,
        )
        doc = self.get()
        doc["render"].update(width=64, height=64, fps=25)
        self.put("cineyml.yml", doc)
        self.scene(path, frame_map=[0, 0, 2, 3, 3, 3])
        self.assertIn("6 frames", self.cli("render"))
        rgb = pixels(self.root / "output/film.mp4")
        self.assertEqual(len(rgb), 18)
        for i, col in enumerate([(255, 0, 0)] * 2 + [(0, 0, 255)] + [(255, 255, 255)] * 3):
            for actual, expected in zip(rgb[i * 3 : i * 3 + 3], col, strict=True):
                self.assertAlmostEqual(actual, expected, delta=12)
        for mapping in ([], [4], [1, 0], [0, True]):
            self.scene(path, frame_map=mapping)
            self.cli("validate", success=False)
        for key in ("start", "end", "speed", "duration", "video_audio"):
            self.scene(path, frame_map=[2], **{key: True if key == "video_audio" else 1})
            self.cli("validate", success=False)
        self.scene(path, frame_map=[1, 1, 1])
        self.assertIn("3 frames", self.cli("render"))
        rgb = pixels(self.root / "output/film.mp4")
        self.assertEqual(len(rgb), 9)
        for actual, expected in zip(rgb, [0, 255, 0] * 3, strict=True):
            self.assertAlmostEqual(actual, expected, delta=12)

    def test_analysis_and_sync_against_known_offset(self):
        import wave

        cue = "assets/media/sounds/cue.wav"
        path = self.audio(self.root / cue, frequency=1000)
        with wave.open(str(path)) as stream:
            params = stream.getparams()
            pcm = stream.readframes(stream.getnframes())
        with wave.open(str(path), "wb") as stream:
            stream.setparams(params)
            stream.writeframes(bytes(14400 * 2) + pcm)
        report = json.loads(self.cli("inspect", "sound", cue, "--json"))
        self.assertEqual(report["quiet_ms"], [[0, 300]])
        self.assertEqual(report["attacks_ms"], [300])
        self.assertEqual(report["windows"][-1]["dominant_hz"], 1000)
        self.assertAlmostEqual(report["windows"][-1]["right_minus_left_db"], 0)
        video = "assets/media/videos/flash.mkv"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "gray",
                "-s",
                "64x64",
                "-r",
                "20",
                "-i",
                "pipe:0",
                "-c:v",
                "ffv1",
                self.root / video,
            ],
            input=bytes(64 * 64 * 5) + bytes([255]) * 64 * 64 * 5,
            check=True,
        )
        synced = json.loads(self.cli("inspect", "sync", video, cue, "--json"))
        self.assertEqual(synced["cues"][0]["offset_ms"], 50)
        self.assertEqual(synced["attacks_ms"], report["attacks_ms"])
        changes = json.loads(self.cli("inspect", "motion", video, "--json"))["luma_changes"]
        self.assertEqual(len(changes), len(synced["cues"]))
        self.assertEqual(changes[0]["luma_delta"], synced["cues"][0]["luma_delta"])
        self.cli("inspect", "sound", cue, "--window-ms", "-2", success=False)
