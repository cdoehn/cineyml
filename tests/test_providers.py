"""AK-04, AK-07, AK-08, AK-09, AK-12, AK-13, AK-18, AK-21, AK-23 und AK-24."""

import json
import os
from unittest.mock import Mock, patch

from material import MaterialCase

from cineyml.generation import transport
from cineyml.generation.elements import binding
from cineyml.generation.engine import Engine
from cineyml.generation.model import Production
from cineyml.generation.transport import download
from cineyml.project.data import ProjectError
from cineyml.project.loader import open_project


def answer(data):
    return json.dumps(
        dict(code=0, data=data, message="Set-Cookie: private; Authorization: sample-token")
    ).encode(), {}


def task(state="submitted", key="order-one", **extra):
    return dict(status=state, id=key, **extra)


class Providers(MaterialCase):
    def setUp(self):
        super().setUp()
        settings = self.get()
        settings["files"]["generation"] = "generation.yml"
        self.put("cineyml.yml", settings)
        self.job = dict(
            id="picture",
            operation="image.generate",
            target_asset="ort",
            candidate_count=1,
            prompt="p",
        )
        self.prompt = dict(id="p", text="Nacht", type="image", tags=["opener"])
        self.route = dict(
            adapter="kling", account="studio", model="kling-3.0-omni", keep_response=True
        )
        self.profile = dict(routes={"image.generate": self.route})
        self.data = dict(profiles={"default": self.profile}, jobs=[self.job], prompts=[self.prompt])
        self.save()
        self.project = open_project(str(self.root))
        self.engine = Engine(self.project)
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "CINEYML_KLING_STUDIO_TOKEN": "sample-token",
                    "CINEYML_ELEVENLABS_STUDIO_API_KEY": "eleven-secret",
                },
            )
        )
        self.api = self.enterContext(patch.object(transport, "api"))
        self.download = self.enterContext(patch.object(transport, "download"))

    def save(self):
        self.put("generation.yml", self.data)

    def inputs(self):
        for name, color in (("ort", "red"), ("blick", "blue")):
            image = self.material(name + ".png", f"color={color}:s=640x360:d=0.1")
            self.approve(name, self.register(name, image))

    def test_lists_preview_and_invalid_configuration(self):
        self.cli("validate")
        self.assertIn("picture", self.cli("job", "list"))
        self.assertIn("Nacht", self.cli("prompt", "show", "p"))
        self.assertIn("image.generate", self.cli("job", "show", "picture"))
        self.assertEqual(len(json.loads(self.cli("prompt", "list", "--json"))["prompts"]), 1)
        preview = json.loads(self.cli("generate", "picture", "--dry-run", "--json"))
        self.assertEqual(preview["account"], "studio")
        self.assertFalse((self.root / "generation-runs").exists())
        self.api.assert_not_called()
        env = os.environ.copy()
        del env["CINEYML_KLING_STUDIO_TOKEN"]
        self.cli("validate", env=env)
        self.assertIn(
            "credentials", self.cli("generate", "picture", "--dry-run", success=False, env=env)
        )
        for change in (
            {"candidate_count": 0},
            {"candidate_count": True},
            {"target_asset": "missing"},
            {"operation": "music.generate"},
            {"target_asset": "zug"},
            {"inputs": [{"role": "end_image", "asset": "gong"}]},
            {"requirements": {"loop": True}},
        ):
            self.data["jobs"] = [self.job | change]
            self.save()
            self.cli("validate", success=False)
        self.data["jobs"] = [self.job, self.job]
        self.save()
        self.assertIn("Duplicate ID", self.cli("validate", success=False))
        self.data["jobs"] = [self.job]
        self.route.update(model="unknown")
        self.save()
        self.assertIn("model", self.cli("validate", success=False))
        self.route.update(model="kling-3.0-omni", parameters={"secret": "sample-token"})
        self.save()
        self.assertNotIn(
            "sample-token", self.cli("generate", "picture", "--dry-run", success=False)
        )

    def test_negative_prompt_boundary(self):
        self.prompt.update(text="x" * 2491, negative_text="y")
        self.save()
        self.engine.preview("picture")
        self.prompt.update(negative_text="yz")
        self.save()
        with self.assertRaisesRegex(ProjectError, "2500"):
            self.engine.preview("picture")
        self.api.assert_not_called()

    def test_prompt_without_negative_is_unchanged(self):
        self.api.return_value = answer(task())
        self.engine.generate("picture")
        self.assertEqual(self.api.call_args_list[0].args[3]["contents"][0]["text"], "Nacht")

    def test_nine_images_via_async_tasks(self):
        self.prompt.update(text="Nacht\nMoonlight", negative_text="Unschärfe")
        self.inputs()
        self.job["candidate_count"] = 9
        self.job["inputs"] = [
            {"role": "reference_image", "asset": name} for name in ("blick", "ort")
        ]
        self.route["parameters"] = {"resolution": "2k"}
        self.save()
        ids = []
        calls = []

        def response(adapter, account, path, payload=None):
            if payload:
                ids.append(str(len(ids) + 1))
                calls.append(payload)
                return answer(task(key=ids[-1]))
            self.assertEqual(path, "/tasks?task_ids=" + ids[-1])
            rows = [
                dict(id=str(n), type="image", url="https://p.klingai.com/i?signature=hidden")
                for n in range(calls[-1]["settings"]["n"])
            ]
            return answer(
                [
                    task(
                        "succeeded",
                        ids[-1],
                        outputs=rows,
                        billing=[
                            {"charge_type": "cash", "amount": "0.2", "currency": "EUR"},
                            {"charge_type": "cash", "amount": "0.3", "currency": "EUR"},
                            {"charge_type": "unit", "amount": "1.75"},
                        ],
                    )
                ]
            )

        self.api.side_effect = response
        self.download.return_value = self.picture().read_bytes()
        run = self.engine.generate("picture")
        self.assertEqual(run["status"], "completed")
        self.assertEqual(len(run["candidates"]), 9)
        self.assertEqual([x["settings"]["n"] for x in calls], [4, 4, 1])
        self.assertEqual(calls[0]["contents"][0]["text"], "Nacht\nMoonlight\nAvoid: Unschärfe")
        self.assertEqual(calls[0]["settings"]["resolution"], "2k")
        self.assertEqual([r["asset"] for r in run["resolved_inputs"]], ["blick", "ort"])
        self.assertEqual(
            [r["type"] for r in calls[0]["contents"]], ["prompt", "refer_image", "refer_image"]
        )
        self.assertEqual(self.engine.costs()["totals"]["EUR"]["actual"], "1.5")
        self.assertEqual(run["orders"][0]["usage"]["units"], "1.75")
        text = self.cli("run", "status", run["id"], "--json")
        self.assertEqual(len(json.loads(text)["run"]["orders"][0]["response"]), 3)
        self.cli("validate", "--full")
        self.assertIn("1.5", self.cli("run", "costs"))
        for secret in ("sample-token", "signature", "hidden", "Authorization", "Set-Cookie"):
            self.assertNotIn(secret, text)
            self.assertFalse(any(secret in p.read_text() for p in self.root.rglob("*.yml")))

    def test_video_modes_recovery_and_mismatched_response(self):
        self.inputs()
        self.profile["routes"] = {"video.generate": self.route}
        self.route["parameters"] = {"audio": "native"}
        self.job.update(
            operation="video.generate",
            target_asset="zug",
            requirements={"duration_seconds": 6, "aspect_ratio": "16:9"},
        )
        self.prompt.update(type="video", negative_text="Camera shake")
        for roles in (
            [],
            ["start_image"],
            ["start_image", "end_image"],
            ["reference_image"],
            ["reference_image"] * 2,
            ["start_image", "end_image", "reference_image"],
        ):
            self.job["inputs"] = [
                dict(asset="ort" if i % 2 else "blick", role=r) for i, r in enumerate(roles)
            ]
            self.save()
            request = self.engine.preview("picture")
            self.assertEqual([r["role"] for r in request["resolved_inputs"]], roles)
        self.api.side_effect = [
            answer(task()),
            answer([task("processing")]),
            answer([task("succeeded", "foreign")]),
            answer([task("succeeded", outputs=[dict(id="clip", url="https://x.klingai.com/f")])]),
        ]
        self.download.return_value = self.video("video.mp4").read_bytes()
        run = self.engine.generate("picture")
        body = self.api.call_args_list[0].args[3]
        self.assertEqual(
            [row["type"] for row in body["contents"]],
            ["prompt", "first_frame", "last_frame", "refer_image"],
        )
        self.assertEqual(body["contents"][0]["text"], "Nacht\nAvoid: Camera shake")
        self.assertEqual((body["settings"]["audio"], body["settings"]["duration"]), ("native", 6))
        self.assertEqual(run["status"], "running")
        self.assertEqual(self.engine.resume(run["id"])["status"], "running")
        self.download.assert_not_called()
        self.assertEqual(self.engine.resume(run["id"])["status"], "completed")
        self.assertEqual(len([c for c in self.api.call_args_list if len(c.args) == 4]), 1)
        self.job["inputs"] = [dict(asset="blick", role="end_image")]
        self.save()
        self.cli("validate", success=False)
        self.cli("generate", "picture", "--dry-run", success=False)

    def test_reference_video_rechecks_signed_result_before_booking(self):
        self.profile["routes"] = {"video.generate": self.route}
        self.prompt["type"] = "video"
        self.job.update(operation="video.generate", target_asset="zug")
        self.save()
        url = "https://p.klingai.com/video.mp4?signature=temporary"
        result = task("succeeded", outputs=[dict(id="clip", url=url)])
        self.api.side_effect = [
            answer(result),
            answer([result]),
            answer(task("submitted", "new")),
            answer([task("processing", "new")]),
            answer([result]),
        ]
        self.download.return_value = self.material(
            "clip.mp4", "testsrc2=s=1280x720:r=25:d=3"
        ).read_bytes()
        run = self.engine.generate("picture")
        self.approve("zug", run["candidates"][0])
        self.job["inputs"] = [dict(asset="zug", role="reference_video")]
        self.save()
        self.engine.preview("picture")
        self.assertEqual(self.api.call_count, 1)
        next_run = self.engine.generate("picture")
        self.assertEqual(next_run["status"], "running")
        self.assertEqual(self.api.call_args_list[2].args[3]["contents"][1]["url"], url)
        self.assertNotIn("signature=", str(next_run))
        self.download.return_value = b"changed"
        self.assertEqual(self.engine.generate("picture")["orders"], [])
        self.assertEqual(self.api.call_count, 5)

    def test_elevenlabs_dialogue_sound_music_and_takes(self):
        doc = self.get("screenplay.yml")
        doc["characters"] = [{"id": "m", "name": "Mara", "voice": "main"}]
        doc["scenes"][0]["content"] = [
            {"type": "dialogue", "text": "Halt!", "character": "m", "id": "line"}
        ]
        self.put("screenplay.yml", doc)
        self.profile.update(
            voices={
                "main": dict(account="studio", adapter="elevenlabs", external_voice_id="voice1")
            }
        )
        self.route.update(adapter="elevenlabs", output_format="wav")
        data = self.audio().read_bytes()
        self.api.side_effect = [
            (data, {"request-id": f"take{i}", "character-cost": "5", "Set-Cookie": "key"})
            for i in range(6)
        ]
        for kind, name, model, params in [
            ("speech", "mara", "eleven_multilingual_v2", {}),
            ("sound", "gong", "eleven_text_to_sound_v3", {"duration_seconds": 2, "loop": True}),
            ("music", "musik", "music_v2", {"duration_seconds": 12}),
        ]:
            op = kind + ".generate"
            self.prompt.update(type=kind)
            self.profile["routes"] = {op: self.route}
            self.route.update(model=model)
            self.job.update(operation=op, target_asset=name, candidate_count=2, requirements=params)
            if kind == "speech":
                self.job["content"] = {"dialogue": "line"}
            else:
                self.job.pop("content", None)
            self.save()
            run = self.engine.generate("picture")
            self.assertEqual((run["status"], len(run["candidates"])), ("completed", 2))
            self.assertNotIn("approval", self.asset(name))
            path, body = self.api.call_args.args[2:]
            self.assertIn("output_format=wav_44100", path)
            self.assertEqual(body["model_id"], model)
            self.assertEqual(run["orders"][0]["usage"]["characters"], "5")
            if kind == "speech":
                self.assertEqual(body["text"], "Halt!")
                self.assertIn("/voice1?", path)
                self.assertEqual(run["external_voice_id"], "voice1")
                self.job.update(content={"text": "Noch ein Satz"}, voice="main")
                self.save()
                self.assertEqual(self.engine.preview("picture")["spoken_text"], "Noch ein Satz")
                self.job.pop("voice")
                self.save()
                self.cli("validate", success=False)
            elif kind == "sound":
                self.assertTrue(body["loop"])
            else:
                self.assertEqual(body["music_length_ms"], 12000)

    def test_rate_limit_and_timeout(self):
        self.api.side_effect = [
            transport.TransportError("rate_limit"),
            TimeoutError("sample-token"),
        ]
        rejected = self.engine.generate("picture")
        self.assertIn("Rate limit", rejected["error"])
        unknown = self.engine.generate("picture")
        self.assertIn("Network or transfer error", unknown["error"])
        self.assertNotIn("sample-token", str(unknown))
        ref = unknown["orders"][0]["reference"]
        self.api.side_effect = [
            answer([task("processing", external_id="bad")]),
            answer([task("processing", external_id=ref)]),
        ]
        self.assertEqual(self.engine.resume(unknown["id"])["status"], "submission_unknown")
        self.assertEqual(self.engine.resume(unknown["id"])["status"], "running")
        self.assertEqual(self.api.call_args.args[2], "/tasks?external_task_ids=" + ref)

    def test_http_boundaries(self):
        for url in (
            "http://p.klingai.com/f",
            "https://bad.example/f",
            "https://localhost/f",
            "https://foo.klingai.com:1234/x",
        ):
            with self.assertRaises(ProjectError):
                download(url)
        connection = Mock()
        response = connection.getresponse.return_value
        response.status = 200
        response.getheader.return_value = "19"
        response.read.return_value = b"short"
        with (
            patch.object(transport, "HTTPSConnection", return_value=connection),
            self.assertRaises(ProjectError),
        ):
            download("https://p.klingai.com/f")
        self.assertEqual(connection.request.call_args.kwargs["headers"], {})

    def test_characters_and_scenes_bound_to_original_account(self):
        self.inputs()
        script = self.get("screenplay.yml")
        script["characters"] = [{"id": "m", "name": "Mara"}]
        self.put("screenplay.yml", script)
        self.data["elements"] = []
        for i, (kind, local, tag) in enumerate(
            [("character", "m", "o_102"), ("scene", "bahnhof", "o_106")], 1
        ):
            self.data["elements"].append(
                dict(
                    id=kind,
                    kind=kind,
                    local_id=local,
                    name=local,
                    description="Abend",
                    references=["ort", "blick"],
                )
            )
            self.save()
            active = answer(
                {
                    "task_id": "t",
                    "task_status": "succeed",
                    "task_result": {"elements": [{"element_id": i, "status": "succeed"}]},
                }
            )
            self.api.side_effect = [answer({"task_id": "t", "task_status": "submitted"}), active]
            created = self.engine.generate(kind, element="create")
            self.assertEqual(created["element_id"], str(i))
            self.assertEqual(self.api.call_args_list[-2].args[3]["tag_list"][0]["tag_id"], tag)
            self.assertIn(kind, self.cli("element", "show", kind))
        self.job["elements"] = ["character", "scene"]
        self.save()
        self.assertEqual(
            [e["element_id"] for e in self.engine.preview("picture")["elements"]], ["1", "2"]
        )
        self.route["account"] = "other"
        self.save()
        with self.assertRaises(ProjectError):
            self.engine.preview("picture")
        with self.assertRaises(ProjectError):
            self.engine.generate("scene", element="delete", confirm="other:2")
        self.route["account"] = "studio"
        self.save()
        with self.assertRaises(ProjectError):
            self.engine.generate("scene", element="delete", confirm="studio:1")
        self.api.side_effect = [answer({"task_id": "del", "task_status": "succeed"})]
        self.assertEqual(
            self.engine.generate("scene", element="delete", confirm="studio:2")["status"],
            "completed",
        )
        self.assertNotIn("element_id", binding(Production(self.project), "scene"))
        self.assertEqual(binding(Production(self.project), "character")["element_id"], "1")
        self.assertEqual(self.get("screenplay.yml"), script)
        self.assertTrue(self.asset("ort")["candidates"])

    def test_preview_45_managed_orders(self):
        self.profile["routes"] = {"video.generate": self.route}
        self.job.update(
            operation="video.generate",
            target_asset="zug",
            requirements={"duration_seconds": 3, "aspect_ratio": "16:9"},
        )
        self.prompt.update(
            type="video",
            negative_text="Freeze",
            references=[{"kind": "file", "file": "screenplay.yml"}],
        )
        self.route.update(
            model="kling-4.5-preview", parameters={"resolution": "480p", "prompt_mode": "director"}
        )
        self.save()
        self.api.side_effect = [answer(task()), answer([task("processing")])]
        run = self.engine.generate("picture")
        self.assertNotIn("references", run["prompt_snapshot"])
        path, body = self.api.call_args_list[0].args[2:]
        self.assertEqual(path, "/text-to-video/kling-4.5-preview")
        self.assertEqual(body["prompt"], "Nacht\nAvoid: Freeze")
        self.assertEqual(
            body["settings"],
            dict(resolution="480p", duration=3, aspect_ratio="16:9", prompt_mode="director"),
        )
        self.inputs()
        self.job.update(
            inputs=[dict(asset="ort", role="start_image"), dict(asset="blick", role="end_image")]
        )
        self.route["parameters"]["resolution"] = "1080p"
        self.save()
        self.api.reset_mock()
        self.api.side_effect = [answer(task(key="next")), answer([task("processing", "next")])]
        self.engine.generate("picture")
        path, body = self.api.call_args_list[0].args[2:]
        self.assertEqual(path, "/image-to-video/kling-4.5-preview")
        self.assertEqual(
            [r["type"] for r in body["contents"]], ["prompt", "first_frame", "last_frame"]
        )
        self.assertNotIn("aspect_ratio", body["settings"])
        for duration in [2, 3.5, 46]:
            self.job["requirements"]["duration_seconds"] = duration
            self.save()
            with self.assertRaises(ProjectError):
                self.engine.preview("picture")
