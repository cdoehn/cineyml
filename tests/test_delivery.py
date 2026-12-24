"""AK-47 und AK-48 mit unabhängiger Auswertung der Abgabedateien."""

import hashlib
import json
import os
import subprocess
import sys
import wave

from material import MaterialCase
from test_audio import magnitude, waveform
from test_render import pixels, streams

from cineyml.output.delivery import frozen
from cineyml.output.master import Profile, pcm_digest, write_master

READER = """
import sys,json
import opentimelineio as otio
from pathlib import Path
from urllib.parse import unquote
path=Path(sys.argv[1])
timeline=otio.adapters.read_from_file(str(path))
result=dict(duration=timeline.duration().to_seconds(),tracks={})
for track in timeline.tracks:
    entries=[]
    for item in track:
        r=item.range_in_parent()
        entry=dict(kind=item.schema_name(),name=item.name,start=r.start_time.to_seconds(),duration=r.duration.to_seconds())
        if isinstance(item,otio.schema.Clip):
            url=unquote(item.media_reference.target_url)
            assert not Path(url).is_absolute()
            assert (path.parent/url).is_file(),url
            assert (path.parent/url).resolve().is_relative_to(Path(sys.argv[2]))
            entry.update(url=url,source=item.source_range.start_time.to_seconds())
        entries.append(entry)
    result["tracks"][track.name]=entries
print(json.dumps(result))
"""


class DeliveryTests(MaterialCase):
    def setUp(self):
        super().setUp()
        cfg = self.get()
        cfg["render"].update(width=128, height=72)
        self.put("cineyml.yml", cfg)
        self.shots = []
        for name, freq, duration in [("red", 600, 4), ("blue", 1000, 3)]:
            file = "assets/media/" + name + ".png"
            self.picture(self.root / file, name)
            sound = "assets/media/" + name + ".wav"
            self.material(
                self.root / sound, f"sine=frequency={freq}:sample_rate=48000:duration={duration}"
            )
            self.shots.append(
                dict(
                    id=name,
                    scene="bahnhof",
                    source=file,
                    duration=duration,
                    ambience=[dict(file=sound)],
                )
            )
        self.shots[0].update(
            transition=dict(type="crossfade", duration=1),
            audio_transition=dict(type="crossfade", duration=1),
            shake=dict(seed=42, strength=3),
        )
        self.material(
            self.root / "assets/media/theme.wav", "sine=frequency=300:sample_rate=48000:duration=6"
        )
        self.material(
            self.root / "assets/media/voice.wav", "sine=frequency=800:sample_rate=48000:duration=1"
        )
        self.doc = dict(
            timeline=self.shots,
            tracks=dict(
                audio=[
                    dict(id="score", group="music", clips=[dict(file="assets/media/theme.wav")]),
                    dict(
                        id="voice",
                        group="dialogue",
                        clips=[dict(file="assets/media/voice.wav", at=1)],
                    ),
                ]
            ),
            finish=dict(subtitles={k: [dict(text=k, at=1, duration=0.5)] for k in ("de", "en")}),
        )

    def freeze(self):
        self.put("timeline.yml", self.doc)
        self.cli("cut", "approve", "main")
        (self.root / "timeline.yml").unlink()

    def deliver(self, *args):
        data = json.loads(self.cli("deliver", "create", "main", "--json", *args))
        folder = self.root / data["directory"]
        self.assertEqual(data["report"], json.loads((folder / "delivery.json").read_text()))
        return folder, data["report"]

    def read_otio(self, folder):
        reader = os.environ.get("CINEYML_OTIO_READER", sys.executable)
        return json.loads(
            subprocess.check_output(
                [reader, "-c", READER, folder / "edit.otio", self.root], text=True, timeout=20
            )
        )

    def test_master_and_otio(self):
        self.freeze()
        folder, report = self.deliver(
            "--fps",
            "24",
            "--width",
            "160",
            "--height",
            "90",
            "--sample-rate",
            "48000",
            "--language",
            "de=voice",
            "--subtitles",
            "de",
            "--subtitles",
            "en",
        )
        profile = report["profile"]
        self.assertEqual(
            (profile["frames"], profile["samples"], profile["sample_delta"]), (144, 288000, 0)
        )
        video, audio = streams(folder / "master.mkv")
        self.assertEqual(
            (video["width"], video["height"], video["nb_read_frames"], audio["codec_name"]),
            (160, 90, "144", "pcm_s24le"),
        )
        self.assertEqual(streams(folder / "review.mp4")[0]["nb_read_frames"], "150")
        for code in ("de", "en"):
            self.assertIn(code, (folder / (code + ".srt")).read_text())
        self.assertTrue(-55 < float(report["lufs"]) < 0)
        self.assertTrue(-50 < float(report["peak_dbfs"]) < 0)
        with wave.open(str(folder / "language-de.wav")) as language:
            self.assertEqual(language.getnframes(), 288000)
            self.assertFalse(any(language.readframes(48000)))
        for name in ("mix", "me"):
            signal = waveform(folder / f"mixes/{name}.wav")
            self.assertGreater(magnitude(signal, 1.3, 300), 0.05)
            self.assertEqual(magnitude(signal, 1.3, 800) > 0.05, name == "mix")
        parsed = self.read_otio(folder)
        self.assertEqual(parsed["duration"], 6)
        main = parsed["tracks"]["main"]
        self.assertEqual([x["name"] for x in main], ["red", "Crossfade", "blue"])
        self.assertEqual([main[1][k] for k in ("start", "duration")], [3, 1])
        self.assertTrue(main[0]["url"].endswith("red.png"))
        self.assertEqual(main[2]["source"], 0.48)
        sound = parsed["tracks"]["shot-audio"]
        self.assertEqual(
            [(x["kind"], x["start"], x["duration"]) for x in sound],
            [(x["kind"], x["start"], x["duration"]) for x in main],
        )
        self.assertEqual(parsed["tracks"]["voice"][0]["kind"], "Gap")
        self.assertEqual(parsed["tracks"]["voice"][1]["start"], 1)
        self.assertIn("shake", report["editorial"]["limitations"][0]["effects"])
        self.assertEqual(report["editorial"]["replacements"], [])
        relative = folder.relative_to(self.root)
        self.cli("deliver", "check", relative)
        original = (folder / "edit.otio").read_bytes()
        bad = json.loads(original)
        bad["tracks"]["children"][0]["children"][0]["media_references"]["DEFAULT_MEDIA"][
            "target_url"
        ] = "../../../outside.mp4"
        altered = json.dumps(bad).encode()
        (folder / "edit.otio").write_bytes(altered)
        report["files"]["edit.otio"] = hashlib.sha256(altered).hexdigest()
        (folder / "delivery.json").write_text(json.dumps(report))
        self.assertIn("media reference", self.cli("deliver", "check", relative, success=False))
        (folder / "edit.otio").write_bytes(original)
        report["files"]["edit.otio"] = hashlib.sha256(original).hexdigest()
        (folder / "delivery.json").write_text(json.dumps(report))
        (folder / "de.srt").unlink()
        self.assertIn("de.srt", self.cli("deliver", "check", relative, success=False))
        self.assertEqual(self.git("ls-files", "output"), "")
        self.assertIn("delivery", self.git("check-ignore", str(relative / "master.mkv")))

    def test_fallback_once_and_fraction(self):
        self.freeze()
        folder, report = self.deliver(
            "--bake",
            "--codec",
            "prores",
            "--fps",
            "24000/1001",
            "--sample-rate",
            "44100",
            "--color-space",
            "smpte170m",
        )
        profile = report["profile"]
        self.assertEqual(profile["frames"], 144)
        self.assertEqual(profile["samples"], 264865)
        self.assertEqual(profile["sample_delta"], 265)
        self.assertEqual(streams(folder / "master.mov")[0]["codec_name"], "prores")
        self.assertGreater(magnitude(waveform(folder / "master.mov"), 2.1, 300), 0.05)
        parsed = self.read_otio(folder)
        self.assertEqual(parsed["duration"], 6)
        main = parsed["tracks"]["main"]
        self.assertEqual([e["kind"] for e in main], ["Clip", "Transition", "Clip"])
        self.assertEqual((main[1]["start"], main[1]["duration"]), (3, 1))
        self.assertEqual(main[0]["url"], "picture-1.mkv")
        self.assertTrue(main[2]["url"].endswith("blue.png"))
        self.assertTrue(parsed["tracks"]["score"][0]["url"].endswith("theme.wav"))
        self.assertFalse(
            any("red.png" in e.get("url", "") for rows in parsed["tracks"].values() for e in rows)
        )
        detail = report["editorial"]["replacements"][0]
        self.assertEqual(
            (detail["tracks"], detail["occurrences"], detail["first_frame"], detail["end_frame"]),
            (["main"], ["red"], 0, 100),
        )
        self.assertTrue((self.root / detail["project_path"]).is_file())
        self.assertEqual(len(streams(folder / "picture-1.mkv")), 1)
        self.cli("deliver", "check", folder.relative_to(self.root))
        (folder / "master.mov").write_bytes(b"changed")
        self.assertIn(
            "master.mov", self.cli("deliver", "check", folder.relative_to(self.root), success=False)
        )

    def test_target_frame_selection_and_preflight(self):
        self.shots[0].pop("transition")
        self.shots[0].pop("audio_transition")
        self.shots[0].pop("shake")
        self.shots[0]["duration"] = 0.28
        self.shots[1]["duration"] = 2
        self.freeze()
        for flags in [
            ("--fps", "0"),
            ("--width", "0"),
            ("--language", "de=score"),
            ("--subtitles", "ja"),
        ]:
            self.cli("deliver", "create", "main", *flags, success=False)
        self.assertFalse(list((self.root / "output").glob("delivery-*")))
        folder, report = self.deliver("--fps", "24")
        colors = pixels(folder / "master.mkv")
        self.assertEqual(len(colors), 55 * 3)
        self.assertGreater(colors[6 * 3], 200)
        self.assertGreater(colors[7 * 3 + 2], 200)
        self.assertEqual(report["profile"]["sample_delta"], 560)
        (self.root / "assets/media/blue.png").unlink()
        self.assertIn("blue.png", self.cli("deliver", "create", "main", success=False))
        self.assertEqual(len(list((self.root / "output").glob("delivery-*"))), 1)

    def test_master_uses_exact_24_bit_delivery_mix(self):
        self.freeze()
        project, cut, _, _ = frozen(str(self.root), "main")
        cfg = Profile(128, 72, "30", "bt709", "ffv1", 48000, 180, 288000, 0)
        folder = self.base / "package"
        mix = folder / "mixes/mix.wav"
        mix.parent.mkdir(parents=True)
        # Eindeutige niederwertige Bits auf beiden Kanälen erkennen eine erneute Mischung.
        pcm = bytes.fromhex("010000 feffff 030000 fcffff") * (cfg.samples // 2)
        with wave.open(str(mix), "wb") as stream:
            stream.setparams((2, 3, cfg.sample_rate, 0, "NONE", ""))
            stream.writeframes(pcm)
        master = write_master(project, cut, cfg, self.base, folder)
        self.assertEqual(pcm_digest(master), b"SHA256=" + hashlib.sha256(pcm).hexdigest().encode())

    def test_global_bake_preserves_separate_sound_and_approval(self):
        self.doc["finish"]["grain"] = dict(seed=20, strength=8)
        self.doc["tracks"]["groups"] = dict(music=dict(duck=dict(threshold=0.01)))
        self.doc["tracks"]["video"] = [
            dict(
                id="inset",
                file="assets/media/blue.png",
                at=1,
                duration=2,
                width=18,
                height=14,
                opacity=0.5,
            )
        ]
        self.freeze()
        folder, report = self.deliver("--bake", "--fps", "30")
        tracks = self.read_otio(folder)["tracks"]
        self.assertNotIn("inset", tracks)
        self.assertEqual([x.get("url") for x in tracks["main"]], ["picture.mkv"])
        self.assertEqual(len(streams(folder / "picture.mkv")), 1)
        self.assertEqual(streams(folder / "picture.mkv")[0]["nb_read_frames"], "150")
        self.assertEqual(report["profile"]["frames"], 180)
        self.assertEqual(tracks["score"][0]["url"], "mixes/track-score.wav")
        self.assertEqual(tracks["voice"][1]["start"], 1)
        self.assertEqual(
            report["editorial"]["transitions"][0],
            dict(first_frame=75, end_frame=100, type="crossfade"),
        )
        self.assertEqual(report["editorial"]["replacements"][0]["tracks"], ["main", "inset"])
        # Eine neue Dateiprüfsumme allein darf eine abweichende Mischung nicht legitimieren.
        mix = folder / "mixes/mix.wav"
        original = mix.read_bytes()
        changed = original[:-1] + bytes([original[-1] ^ 1])
        mix.write_bytes(changed)
        report["files"]["mixes/mix.wav"] = hashlib.sha256(changed).hexdigest()
        (folder / "delivery.json").write_text(json.dumps(report))
        self.assertIn(
            "full mix",
            self.cli("deliver", "check", folder.relative_to(self.root), success=False),
        )
        mix.write_bytes(original)
        report["files"]["mixes/mix.wav"] = hashlib.sha256(original).hexdigest()
        report["start_frame"] = 1
        (folder / "delivery.json").write_text(json.dumps(report))
        self.assertIn(
            "Cut details do not match the approval",
            self.cli("deliver", "check", folder.relative_to(self.root), success=False),
        )

    def test_approved_asset_and_symlinks(self):
        asset = self.picture("outside.png")
        candidate = self.register("ort", asset)
        self.approve("ort", candidate)
        self.shots[0]["source"] = {"asset": "ort"}
        self.freeze()
        folder, _ = self.deliver("--fps", "20")
        ref = self.read_otio(folder)["tracks"]["main"][0]["url"]
        original = (folder / ref).resolve()
        self.assertTrue(original.is_relative_to(self.root))
        original.unlink()
        self.assertIn(original.name, self.cli("deliver", "create", "main", success=False))
        original.symlink_to(asset)
        self.cli("deliver", "check", folder.relative_to(self.root), success=False)
        self.assertEqual(len(list((self.root / "output").glob("delivery-*"))), 1)

    def test_placeholders_never_delivered(self):
        self.shots[0]["source"] = {"asset": "ort"}
        self.put("timeline.yml", self.doc)
        self.cli("cut", "approve", "main", success=False)
        self.cli("deliver", "create", "main", success=False)
