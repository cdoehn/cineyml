"""AK-86–89. Independent landmarks, local clocks, alpha and real FFmpeg sections."""

import json
import math
import subprocess
import unittest
from fractions import Fraction

from material import MaterialCase
from test_audio import waveform

from cineyml.homography import UNIT, homography
from cineyml.output.render import render
from cineyml.project.data import Field, ProjectError

PIN = ((0.12, 0.06), (0.9, 0.22), (0.85, 0.76), (0.16, 0.94))


def plane(**settings):
    row = Field(dict(id="panel", homography=settings), "test.yml")
    return homography(row, Fraction(2), Fraction(24), 256, 144)


def corners(points):
    return [list(p) for p in points]


class Geometry(unittest.TestCase):
    def test_solve_and_recover_all_corners(self):
        for points in [UNIT, PIN, ((-0.12, 0.2), (0.81, 0.17), (1.2, 0.95), (-0.08, 1.3))]:
            m = plane(corners=corners(points)).at(0)
            for original, destination in zip(UNIT, points, strict=True):
                self.assertLess(math.dist(destination, m.map(*original)), 1e-10)
            start, mid, stop = [m.map(x, 0.37) for x in (0, 0.5, 1)]
            self.assertAlmostEqual(
                math.dist(start, mid) + math.dist(mid, stop), math.dist(start, stop)
            )
        self.assertEqual(plane(pose={}).at(0).corners, UNIT)

    def test_pose_axes_aspect_and_pivot(self):
        q = plane(pose=dict(pivot=[0.25, 0.25], x=0.2, y=-0.1, roll=90, scale=0.5)).at(0)
        self.assertLess(math.dist(q.map(0.25, 0.25), (0.45, 0.15)), 1e-9)
        self.assertAlmostEqual(q.map(0.75, 0.25)[1], 0.15 + 0.25 * 256 / 144)
        a, b, c, d = plane(pose=dict(yaw=30, distance=1)).at(0).corners
        self.assertAlmostEqual(math.dist(b, c), 0.8)
        self.assertGreater(math.dist(a, d), 1)
        a, b, c, d = plane(pose=dict(pitch=30)).at(0).corners
        self.assertLess(math.dist(c, d), math.dist(a, b))

    def test_local_time_and_endpoint_holds(self):
        obj = plane(
            keyframes=[
                dict(time={"frame": 6}, pose={"x": -0.25}),
                dict(time="00:00:00:18", pose={"x": 0.25}),
                dict(time=1, pose={"x": 0.1}),
            ]
        )
        for frame, x in [(0, -0.25), (6, -0.25), (12, 0), (18, 0.25), (36, 0.1)]:
            self.assertAlmostEqual(obj.at(Fraction(frame, 24)).corners[0][0], x)

    def test_invalid_keyframes_and_camera_crossing(self):
        for data in [
            {},
            {"corners": [[0, 0]]},
            {"pose": {}, "corners": corners(UNIT)},
            {"keyframes": []},
            {"pose": {"x": math.inf}},
            {"pose": {"yaw": 90}},
            {"pose": {"scale": -1}},
            {"pose": {"distance": 0}},
            {"pose": {"pivot": [2, 0]}},
            {"pose": {"pitch": 45, "distance": 0.1}},
            {"corners": [[0, 0], [1, 1], [0, 1], [1, 0]]},
            {"corners": corners(reversed(UNIT))},
            {"corners": [[0, 0], [1, 0], [1, 1e-12], [0, 1e-12]]},
            {"pose": {}, "fill": "orange,drawbox"},
            {"pose": {}, "interpolation": "unknown"},
            {"keyframes": [dict(time=0, pose={}), dict(time=1, corners=corners(UNIT))]},
            {"keyframes": [dict(time=0, pose={}), dict(time=0, pose={})]},
            {"keyframes": [dict(time=2.1, pose={})]},
        ]:
            with self.subTest(data=data), self.assertRaises(ProjectError):
                plane(**data)
        # Collapse after half a frame despite two perfectly valid keys.
        with self.assertRaisesRegex(ProjectError, "panel.*0.020833"):
            plane(
                keyframes=[
                    dict(time=0, corners=corners(UNIT)),
                    dict(time={"frame": 1}, corners=corners(UNIT[2:] + UNIT[:2])),
                ]
            )


def raw(path, fmt="gray"):
    return subprocess.check_output(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-pix_fmt", fmt, "-f", "rawvideo", "-"]
    )


def pixel(data, index, x, y, w=256, h=144):
    n = ((index * h + y) * w + x) * 3
    return tuple(data[n : n + 3])


class Perspective(MaterialCase):
    def setUp(self):
        super().setUp()
        cfg = self.get()
        cfg["render"].update(width=256, height=144, fps=24, audio_fps=48000)
        self.put("cineyml.yml", cfg)
        self.ref = "assets/media/panel.png"
        self.movie = self.root / "output/film.mp4"

    def grid(self):
        # Distinct corner labels encoded as grayscale levels. No font dependency.
        data = bytearray(320 * 180)
        for x, y, value in [(32, 18, 255), (288, 18, 208), (288, 162, 165), (32, 162, 121)]:
            for j in range(y - 9, y + 9):
                data[320 * j + x - 9 : 320 * j + x + 9] = bytes([value]) * 18
        for y in range(88, 92):
            data[y * 320 : y * 320 + 320] = bytes([250]) * 320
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
                "320x180",
                "-i",
                "pipe:0",
                "-frames:v",
                "1",
                self.root / self.ref,
            ],
            input=data,
            check=True,
        )

    def landmarks(self, data, n, projection, w=256, h=144):
        image = data[n * w * h : (n + 1) * w * h]
        for x, y, value in ((0.1, 0.1, 255), (0.9, 0.1, 208), (0.9, 0.9, 165), (0.1, 0.9, 121)):
            u, v = projection.map(x, y)
            a, b = u * w - 0.5, v * h - 0.5
            labels = [
                (i, j)
                for i in range(round(a) - 7, round(a) + 8)
                for j in range(round(b) - 7, round(b) + 8)
                if 0 <= i < w and 0 <= j < h and image[j * w + i] > 70
            ]
            self.assertTrue(labels, (n, x, y, u, v))
            for axis, expected in enumerate((a, b)):
                self.assertAlmostEqual(
                    sum(pair[axis] for pair in labels) / len(labels), expected, delta=2
                )
            self.assertAlmostEqual(image[round(b) * w + round(a)], value, delta=25)
        for x in (0.12, 0.45, 0.87):
            u, v = projection.map(x, 0.5)
            self.assertGreater(
                max(
                    image[j * w + round(u * w - 0.5)]
                    for j in range(round(v * h - 0.5) - 2, round(v * h - 0.5) + 3)
                ),
                65,
            )

    def test_grid_identity_still_animatic_and_pose(self):
        self.grid()
        self.scene(self.ref, duration=1)
        self.cli("render")
        expected = raw(self.movie)
        self.scene(self.ref, duration=1, homography=dict(pose={}))
        self.cli("render")
        self.assertEqual(raw(self.movie), expected)
        for start, end in [
            (dict(corners=corners(UNIT)), dict(corners=corners(PIN))),
            (
                dict(pose={}),
                dict(
                    pose=dict(
                        scale=0.79,
                        pitch=11,
                        yaw=32,
                        roll=-6,
                        pivot=[0.45, 0.46],
                        x=0.02,
                        y=0.035,
                        distance=1.6,
                    )
                ),
            ),
        ]:
            settings = dict(keyframes=[dict(time=0, **start), dict(time=1, **end)])
            self.scene(self.ref, duration=1, homography=settings)
            target = render(str(self.root), animatic=True)[0]
            values = raw(target)
            for n in (0, 12, 23):
                self.landmarks(values, n, plane(**settings).at(Fraction(n, 24)))
            info = json.loads(
                self.cli("render", "--animatic", "--preview", "--scale", "0.5", "--json")
            )
            preview = raw(self.root / info["target"])
            for n in (0, 12, 23):
                self.landmarks(preview, n, plane(**settings).at(Fraction(n, 24)), 128, 72)
        self.scene(self.ref, duration=1, homography=dict(corners=corners(PIN)))
        self.cli("render")
        self.landmarks(raw(self.movie), 0, plane(corners=corners(PIN)).at(0))

    def test_trimmed_video_flash_and_impulse(self):
        clip = "assets/media/take.mkv"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=black:s=256x144:r=24:d=2,drawbox=x=12:y=16:w=20:h=16:c=white:t=fill,drawbox=x=0:y=0:w=iw:h=ih:c=white:t=fill:enable='eq(n,18)'",
                "-f",
                "lavfi",
                "-i",
                "aevalsrc=eq(n\\,36000)*0.8:s=48000:d=2",
                "-c:v",
                "ffv1",
                "-c:a",
                "pcm_s16le",
                self.root / clip,
            ],
            check=True,
        )
        self.scene(clip, start=0.25, end=1.25, video_audio=True)
        self.cli("render")
        sound = waveform(self.movie)
        self.assertAlmostEqual(max(range(len(sound)), key=lambda i: abs(sound[i])), 24000, delta=1)
        setting = dict(keyframes=[dict(time=0, pose={}), dict(time=1, pose=dict(x=0.25))])
        self.scene(clip, start=0.25, end=1.25, video_audio=True, homography=setting)
        self.cli("render")
        values = raw(self.movie)
        self.assertEqual(len(values), 24 * 256 * 144)
        self.assertEqual(waveform(self.movie), sound)
        self.assertEqual([i for i in range(24) if values[(144 * i + 72) * 256 + 110] > 160], [12])
        for i in (0, 10, 23):
            row = values[(144 * i + 24) * 256 : (144 * i + 25) * 256]
            self.assertAlmostEqual(
                next(j for j, p in enumerate(row) if p > 120), 12 + 64 * i / 24, delta=2
            )

    def test_sections_cache_shake_fills_and_crossfade(self):
        self.picture(self.root / self.ref)
        blue = "assets/media/blue.png"
        self.picture(self.root / blue, "blue")
        first = dict(
            id="a",
            scene="bahnhof",
            source=self.ref,
            duration=1,
            shake=dict(seed=42, strength=2),
            homography=dict(fill="00ff00", pose=dict(x=0.25)),
            transition=dict(type="crossfade", duration=0.5),
        )
        second = dict(
            id="b",
            scene="bahnhof",
            source=blue,
            duration=1,
            homography=dict(
                keyframes=[dict(time=0, pose=dict(x=-0.25)), dict(time=1, pose=dict(x=-0.5))]
            ),
        )
        doc = dict(timeline=[first, second])
        self.put("timeline.yml", doc)

        def cached():
            info = {}
            render(str(self.root), chunk_frames=12, verify_cache=True, details=info)
            return [r["reused"] for r in info["sections"]]

        self.assertEqual(cached(), [False] * 3)
        data = raw(self.movie, "rgb24")
        self.assertGreater(pixel(data, 0, 20, 70)[1], 225)
        self.assertGreater(pixel(data, 0, 210, 70)[0], 225)
        self.assertTrue(all(90 < v < 170 for v in pixel(data, 18, 100, 70)[::2]))
        self.assertLess(max(pixel(data, 35, 180, 70)), 10)
        self.assertEqual(cached(), [True] * 3)
        for selection, start in [(dict(shot="b"), 12), (dict(interval=["14f", "26f"]), 14)]:
            target, window, _ = render(str(self.root), **selection)
            sample = raw(target, "rgb24")
            for n in [0, window.frames // 2, window.frames - 1]:
                for x in (20, 100, 230):
                    for left, right in zip(
                        pixel(sample, n, x, 70), pixel(data, n + start, x, 70), strict=True
                    ):
                        self.assertAlmostEqual(left, right, delta=9)
        first["homography"]["pose"]["x"] = 0.1
        self.put("timeline.yml", doc)
        self.assertEqual(cached(), [False, False, True])

    def test_overlay_mask_opacity_and_continuous_local_clock(self):
        self.picture(self.root / self.ref)
        blue = "assets/media/blue.png"
        self.picture(self.root / blue, "blue")
        matte = "assets/media/mask.png"
        self.material(
            self.root / matte,
            "color=black:s=256x144:d=1,drawbox=x=0:y=0:w=128:h=144:c=white:t=fill",
        )
        field = dict(keyframes=[dict(time=0, pose={}), dict(time=1, pose=dict(x=0.5))])
        shots = [dict(id=k, scene="bahnhof", source=self.ref, duration=0.5) for k in ("a", "b")]
        overlay = dict(
            id="screen", file=blue, duration=1, opacity=0.5, mask=dict(file=matte), homography=field
        )
        self.put("timeline.yml", dict(timeline=shots, tracks=dict(video=[overlay])))
        report = json.loads(
            self.cli(
                "inspect",
                "homography",
                "--layer",
                "screen",
                "--frame",
                "12",
                "--all-frames",
                "--json",
            )
        )
        self.assertEqual(report["checked_frames"], 24)
        self.assertAlmostEqual(report["corners"][0][0], 0.25)
        self.cli("render")
        data = raw(self.movie, "rgb24")
        self.assertGreater(pixel(data, 0, 32, 72)[2], 105)
        for x in (32, 215):
            self.assertGreater(pixel(data, 12, x, 72)[0], 235)
        self.assertTrue(all(100 < v < 155 for v in pixel(data, 12, 160, 72)[::2]))

    def test_optional_scan_and_failed_render_preserve_film(self):
        self.picture(self.root / self.ref)
        self.scene(self.ref, duration=1)
        self.cli("render")
        before = self.movie.read_bytes()
        setting = dict(
            keyframes=[
                dict(time=0, pose=dict(yaw=0, distance=0.08)),
                dict(time=1, pose=dict(yaw=80, distance=0.52)),
            ]
        )
        self.scene(self.ref, duration=1, homography=setting)
        self.cli("inspect", "homography", "--shot", "shot")
        error = json.loads(
            self.cli(
                "inspect", "homography", "--shot", "shot", "--all-frames", "--json", success=False
            )
        )
        self.assertRegex(error["error"], "shot.*s .*camera")
        self.assertIn("shot", self.cli("render", success=False))
        self.assertEqual(before, self.movie.read_bytes())

    def test_video_preview_and_frozen_take_have_separate_clocks(self):
        take = self.register("zug", self.material("main.mkv", "testsrc2=s=160x90:r=24:d=1"))
        self.approve("zug", take)
        draft = self.register("zug", self.material("draft.mkv", "testsrc2=s=160x90:r=24:d=0.5"))
        self.scene(dict(asset="zug"), preview_candidate=draft, homography=dict(pose=dict(yaw=15)))
        query = ("inspect", "homography", "--shot", "shot", "--json")
        self.assertEqual(json.loads(self.cli(*query))["frames"], 12)
        self.cli("cut", "approve", "main")
        view = json.loads(self.cli(*query, "--approved", "main", "--frame", "23"))
        self.assertEqual(view["frames"], 24)
        self.assertEqual(json.loads(self.cli("render", "--animatic", "--json"))["frames"], 12)
        self.assertEqual(
            json.loads(self.cli("render", "--approved", "main", "--json"))["frames"], 24
        )

    def test_transparent_draft_over_color_with_overscan(self):
        still = self.material(
            "inset.png",
            "color=red@0.0:s=256x144:d=1,format=rgba,drawbox=x=64:y=0:w=128:h=144:color=blue:t=fill:replace=1",
        )
        draft = self.register("ort", still)
        self.scene(
            dict(asset="ort"),
            duration=0.25,
            preview_candidate=draft,
            homography=dict(fill="00ff00", pose=dict(x=0.125)),
        )
        target = render(str(self.root), animatic=True)[0]
        data = raw(target, "rgb24")
        for x in (10, 65, 240):
            self.assertGreater(pixel(data, 0, x, 72)[1], 225)
        self.assertGreater(pixel(data, 0, 124, 72)[2], 225)
        self.assertNotIn("approval", self.asset("ort"))
