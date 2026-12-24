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

    def test_grid_translation_and_streaming(self):
        for shift in (-3, 3):
            video = self.moving(shift)
            self.scene(video, inspection=dict(grid=[3, 2], crop=[120, 52, 30, 30], end=3))
            cmd = ["inspect", "motion", "--shot", "shot"]
            data = json.loads(self.cli(*cmd, "--json"))
            self.assertEqual(len(data["fields"]), 2)
            for pair in data["fields"]:
                self.assertEqual(pair["time_basis"], "pts")
                self.assertEqual(len(pair["rows"]), 2)
                for row in pair["rows"]:
                    self.assertEqual(len(row), 3)
                    for dx, dy, speed, rate, arrow, *_ in row:
                        self.assertAlmostEqual(dx, shift, delta=0.45)
                        self.assertAlmostEqual(dy, 0, delta=0.35)
                        self.assertAlmostEqual(rate, speed / pair["delta_seconds"], delta=0.02)
                        self.assertEqual(arrow, "→" if shift > 0 else "←")
            lines = [
                json.loads(line)
                for line in self.cli(*cmd, "--grid", "1", "1", "--jsonl").splitlines()
            ]
            self.assertEqual(
                [r["type"] for r in lines], ["header", "pair", "row", "pair", "row", "end"]
            )
            self.cli(*cmd, "--grid", "31", "1", success=False)
            self.cli(*cmd, "--grid", "1", "0", success=False)
        grid = json.loads(
            self.cli("inspect", "motion", video, "--grid", "100", "100", "--end", "2", "--json")
        )
        matrix = grid["fields"][0]["rows"]
        self.assertEqual(len(matrix), 100)
        self.assertEqual({len(r) for r in matrix}, {100})
        self.assertTrue(matrix[10][10][-2])
        self.assertEqual(matrix[10][10][4], "·")

    def test_grid_opposed_motion_zoom_flash_and_variable_pts(self):
        rng = random.Random(9217)
        w, h = 256, 144
        texture = rng.randbytes(w * h)

        def frame(scale, dx, dy):
            result = bytearray()
            for y in range(h):
                for x in range(w):
                    shift = 3 if x < w // 2 else -3
                    u = round((x - w // 2) / scale + w // 2 - shift - dx) % w
                    v = round((y - h // 2) / scale + h // 2 - dy) % h
                    result.append(texture[v * w + u])
            return bytes(result)

        data = [
            texture,
            frame(1, 0, 0),
            frame(1, 2, 2),
            frame(1.055, 2, 2),
            bytes([255]) * w * h,
            bytes([255]) * w * h,
        ]
        name = "assets/media/videos/dual.mkv"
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
                "25",
                "-i",
                "pipe:0",
                "-vf",
                "setpts=N+gte(N\\,2)",
                "-fps_mode",
                "vfr",
                "-c:v",
                "ffv1",
                self.root / name,
            ],
            input=b"".join(data),
            check=True,
            timeout=10,
        )
        result = json.loads(self.cli("inspect", "motion", name, "--grid", "8", "4", "--json"))
        a, b, c, d, e = result["fields"]
        self.assertAlmostEqual(a["rows"][2][1][0], 3, delta=0.4)
        self.assertAlmostEqual(a["rows"][2][6][0], -3, delta=0.4)
        self.assertAlmostEqual(b["delta_seconds"], 0.08)
        self.assertAlmostEqual(b["rows"][1][1][3], 2**0.5 * 2 / 0.08, delta=4)
        self.assertLess(c["rows"][1][1][0], -2)
        self.assertGreater(c["rows"][1][6][0], 2)
        self.assertEqual(d["event"], "flash_or_cut")
        self.assertEqual(e["rows"][0][0][-1], "texture")
        native = json.loads(
            self.cli(
                "inspect",
                "motion",
                name,
                "--grid",
                "17",
                "11",
                "--crop",
                "2",
                "3",
                "17",
                "11",
                "--end",
                "2",
                "--json",
            )
        )
        self.assertEqual(len(native["fields"][0]["rows"][-1]), 17)
        self.assertIn("→", self.cli("inspect", "motion", name, "--grid", "8", "4", "--end", "2"))

    def test_coincidence_uses_presentation_time_and_accepts_repeated_hits(self):
        import wave

        cue = "assets/media/sounds/cue.wav"
        path = self.audio(self.root / cue, frequency=1000)
        with wave.open(str(path)) as stream:
            params = stream.getparams()
            pcm = stream.readframes(stream.getnframes())
        with wave.open(str(path), "wb") as stream:
            stream.setparams(params)
            stream.writeframes(bytes(14400 * 2) + pcm)
        video = "assets/media/videos/flash-delayed.mkv"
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
                "-vf",
                "setpts=N+gte(N\\,4)",
                "-fps_mode",
                "vfr",
                "-c:v",
                "ffv1",
                self.root / video,
            ],
            input=bytes(64 * 64 * 4) + bytes([255]) * 64 * 64 * 2 + bytes(64 * 64 * 5),
            check=True,
        )
        cmd = ["inspect", "sync", video, cue, "--json"]

        def report(*options):
            return json.loads(self.cli(*cmd, *options))

        first = report()
        self.assertEqual([r["video_ms"] for r in first["cues"]], [250, 350])
        self.assertEqual(first["matched_events"], 0)
        self.assertEqual(
            report("--delay-ms", "50", "--tolerance-ms", "0")["cues"][0]["residual_ms"], 0
        )
        self.assertTrue(report("--delay-ms", "-50")["cues"][1]["coincident"])
        self.assertEqual(report("--tolerance-ms", "50")["matched_events"], 2)
        self.cli(*cmd, "--tolerance-ms", "-1", success=False)
        # With two attacks, use the expected delayed time for both the hit and residual.
        with wave.open(str(path), "wb") as stream:
            stream.setparams(params)
            stream.writeframes(bytes(14400 * 2) + pcm[:4800] + bytes(4800) + pcm)
        delayed = report("--delay-ms", "150", "--tolerance-ms", "0")["cues"][0]
        self.assertEqual(delayed["coincident_attacks_ms"], [400])
        self.assertEqual(delayed["nearest_attack_ms"], 400)
        self.assertEqual(delayed["residual_ms"], 0)
        with wave.open(str(path), "wb") as stream:
            stream.setparams(params)
            stream.writeframes(bytes(48000))
        self.assertIsNone(report()["cues"][0]["offset_ms"])
        self.assertFalse(report()["cues"][0]["coincident"])
