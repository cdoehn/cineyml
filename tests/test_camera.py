"""AK-29, AK-32 und AK-57 mit gemessenen Bildgrenzen."""

import subprocess
from fractions import Fraction

from material import MaterialCase
from test_render import pixels

from cineyml.camera import camera
from cineyml.project.data import Field


class CameraTests(MaterialCase):
    def setUp(self):
        super().setUp()
        settings = self.get()
        settings["render"].update(width=256, height=144)
        self.put("cineyml.yml", settings)
        self.film = self.root / "output/film.mp4"
        self.ref = "assets/media/images/rot.png"
        self.picture(self.root / self.ref, color="red")

    def render(self):
        self.cli("render")
        return pixels(self.film)

    def test_exact_pixel_shift_and_seed(self):
        shake = {"start": 0.2, "duration": 0.4, "strength": 6, "seed": 1234}
        keys = [{"time": 0, "x": 100}]

        def edges():
            self.cli("render")
            rows = subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-nostdin",
                    "-i",
                    self.film,
                    "-vf",
                    "crop=256:2:0:72,format=gray",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )
            return [
                next(i for i, v in enumerate(rows[j : j + 256]) if v > 32)
                for j in range(0, len(rows), 512)
            ]

        self.scene(self.ref, duration=1, motion={"keyframes": keys})
        self.assertEqual(edges(), [100] * 25)
        self.scene(self.ref, duration=1, motion={"keyframes": keys}, shake=shake)
        first = edges()
        self.assertEqual(first, edges())
        self.assertEqual(first[:5] + first[15:], [100] * 15)
        self.assertGreater(len(set(first)), 2)
        self.assertLessEqual(max(abs(v - 100) for v in first), 6)
        shake["seed"] = 4321
        self.scene(self.ref, duration=1, motion={"keyframes": keys}, shake=shake)
        second = edges()
        self.assertNotEqual(first, second)
        self.assertEqual(second[:5] + second[15:], [100] * 15)

    def test_exact_position_and_invalid_keyframes(self):
        keys = [
            {"time": 0, "zoom": 1.15, "x": -60, "y": 20},
            {"time": 6, "zoom": 1.20, "x": 60, "y": -20},
        ]
        point = camera(Field({"motion": {"keyframes": keys}}, "shot"), Fraction(6)).position(
            Fraction(3)
        )
        self.assertEqual((point.x, point.y, point.zoom), (0, 0, Fraction(47, 40)))
        self.scene(
            self.ref,
            duration=6,
            motion={"keyframes": keys},
            shake={"start": 2, "duration": 1.5, "strength": 6, "fps": 25, "seed": 1234},
        )
        self.assertEqual(len(self.render()), 450)
        for settings in (
            {"keyframes": [{"time": 0}, {"time": 0}]},
            {"keyframes": [{"time": 7}]},
            {"keyframes": [{"time": 0, "anchor_x": 1.2}]},
            {"keyframes": [{"time": 0, "zoom": 0}]},
            {"zoom_speed": 1, "keyframes": []},
            {"anchor_y": -0.1},
        ):
            self.scene(self.ref, duration=6, motion=settings)
            self.assertIn("motion", self.cli("validate", success=False))
        self.scene(
            self.ref, duration=1, motion={"zoom_start": 1.0, "zoom_speed": -0.2, "move_x_speed": 10}
        )
        self.render()

    def test_split_blend_dip_and_fade(self):
        other = "assets/media/images/blau.jpg"
        self.picture(self.root / other, color="blue")
        first = {
            "id": "rot",
            "scene": "bahnhof",
            "source": self.ref,
            "duration": 4,
            "transition": {"type": "crossfade", "duration": 1},
        }
        last = {"id": "blau", "scene": "bahnhof", "source": other, "duration": 3}
        self.put("timeline.yml", {"timeline": [first, last]})
        expected = self.render()
        self.put("timeline/99.yml", {"timeline": [first]})
        self.put("timeline/01.yml", {"timeline": [last]})
        self.put(
            "timeline.yml",
            {"timeline": [{"include": "timeline/99.yml"}, {"include": "timeline/01.yml"}]},
        )
        frames = self.render()
        self.assertEqual(frames, expected)
        self.assertEqual(len(frames), 450)
        self.assertGreater(frames[74 * 3], 200)
        self.assertGreater(frames[100 * 3 + 2], 200)
        self.assertTrue(all(80 < v < 180 for v in (frames[87 * 3], frames[87 * 3 + 2])))
        self.assertTrue(all(sum(frames[i : i + 3]) > 175 for i in range(0, len(frames), 3)))
        first["transition"] = {"type": "dip_to_white", "duration": 1}
        last["transition"] = {"type": "fade_to_black", "duration": 1}
        self.put("timeline.yml", {"timeline": [first, last]})
        frames = self.render()
        self.assertEqual(len(frames), 600)
        self.assertGreater(min(frames[110 * 3 : 111 * 3]), 220)
        self.assertLess(max(frames[-3:]), 30)
