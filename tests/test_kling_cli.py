"""Kling contract checks. Never execute a paid job or the installed Kling app."""

import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from material import MaterialCase

from cineyml.cli import main
from cineyml.generation import kling_cli


class KlingCommands(MaterialCase):
    def call(self, *args, ok=True):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(["--project", str(self.root), "kling", *args, "--json"])
        self.assertEqual(code, 0 if ok else 1, stderr.getvalue())
        return json.loads(stdout.getvalue()) if ok else stderr.getvalue()

    def test_route_catalog_and_dry_run(self):
        routes = self.call("endpoints")
        self.assertEqual(len(routes), 85)
        with patch.object(kling_cli.transport, "api") as api:
            for row in routes:
                extra = ["--id", "abc"] if "{id}" in row["path"] else []
                report = self.call("api", row["method"], row["path"], *extra)
                self.assertTrue(report["dry_run"])
            self.call("api", "POST", "https://example.net", ok=False)
            self.call("api", "POST", "/v1/general/delete-voices", "--submit", ok=False)
            self.call("api", "GET", "/tasks", "--query", "token=secret", ok=False)
            self.call("api", "GET", "/v1/videos/effects/{id}", "--id", "../escape", ok=False)
            api.assert_not_called()

    def test_submit_transport_and_redaction(self):
        reply = dict(
            code=0,
            data={"available": "23", "token": "hidden", "url": "https://kling.ai/?key=hidden"},
        )
        with patch.object(
            kling_cli.transport, "api", return_value=(json.dumps(reply).encode(), {})
        ) as api:
            out = self.call(
                "api", "GET", "/tasks", "--query", "task_ids=a&b", "--account", "studio", "--submit"
            )
            api.assert_called_once_with("kling", "studio", "/tasks?task_ids=a%26b", None)
            self.assertNotIn("hidden", str(out))
            self.assertEqual(out["data"]["available"], "23")
            path = self.root / "body.json"
            path.write_text('{"contents":[{"type":"first_frame","url":{"$asset":"ort"}}]}')
            args = (
                "api",
                "POST",
                "/image-to-video/kling-4.5-preview",
                "--data",
                "body.json",
                "--submit",
            )
            id = self.register("ort", self.picture())
            self.call(*args, ok=False)
            self.approve("ort", id)
            self.call(*args)
            self.assertTrue(api.call_args.args[3]["contents"][0]["url"].startswith("iVBOR"))

    def test_invalid_requests_never_leave_the_project(self):
        body = self.root / "request.json"
        with (
            patch.object(kling_cli.transport, "api") as api,
            patch.object(kling_cli, "_app") as invoke,
        ):
            for value in [
                '{"duration":3,"duration":30}',
                '{"duration":1e999}',
                '{"options":{"access_token":"sensitive"}}',
                '{"password":"sensitive"}',
            ]:
                body.write_text(value)
                error = self.call(
                    "api", "POST", "/tasks", "--submit", "--data", body.name, ok=False
                )
                self.assertNotIn("sensitive", error)
            body.write_text('{"id":"--help"}')
            self.call("app", "query_tasks", "--submit", "--data", body.name, ok=False)
            self.call(
                "api",
                "GET",
                "/tasks",
                "--query",
                "task_ids=a,b",
                "--submit",
                "--collect",
                "ort",
                ok=False,
            )
            self.call(
                "api", "POST", "/account/billing/balance", "--submit", "--collect", "ort", ok=False
            )
            api.assert_not_called()
            invoke.assert_not_called()

    def test_local_references_and_budget_never_fall_through_to_direct_generation(self):
        manifest = self.get()
        manifest["files"]["generation"] = "generation.yml"
        self.put("cineyml.yml", manifest)
        (self.root / "notes.txt").write_text("Private notes")
        prompt = dict(
            id="sky",
            type="image",
            text="Dawn",
            negative_text="Grain",
            references=[dict(kind="file", file="notes.txt")],
        )
        doc = dict(prompts=[prompt])
        self.put("generation.yml", doc)
        request = self.root / "request.json"
        request.write_text('{"prompt":{"$prompt":"sky"}}')
        api_args = (
            "api",
            "POST",
            "/image-generation/kling-4.0",
            "--data",
            request.name,
            "--submit",
        )
        app_args = ("app", "text_to_image", "--data", request.name, "--submit")
        with (
            patch.object(kling_cli.transport, "api", return_value=(b'{"code":0}', {})) as api,
            patch.object(kling_cli, "_app", return_value={}) as invoke,
        ):
            self.call(*api_args)
            self.assertEqual(api.call_args.args[3], {"prompt": "Dawn\nAvoid: Grain"})
            api.reset_mock()
            with patch.dict(os.environ, {"CINEYML_KLING_DEFAULT_TOKEN": "Dawn"}):
                self.call(*api_args, ok=False)
                self.call(*app_args, ok=False)
            self.put("generation.yml", dict(**doc, budget={"EUR": "10"}))
            self.call(*api_args, ok=False)
            self.call(*app_args, ok=False)
            api.assert_not_called()
            invoke.assert_not_called()
            self.call("app", "account", "--submit")
            invoke.assert_called_once_with(["account", "--quiet"])

    def test_collect_only_a_matching_completed_task(self):
        args = ("api", "GET", "/tasks", "--query", "task_ids=abc", "--submit", "--collect", "ort")
        link = "https://p.klingai.com/i?signature=hidden"
        task = dict(id="abc", status="succeeded", outputs=[dict(url=link)])
        with (
            patch.object(kling_cli.transport, "api") as api,
            patch.object(
                kling_cli.transport,
                "_send",
                return_value=(self.picture().read_bytes(), {"Content-Type": "image/png"}),
            ) as send,
        ):
            for bad in [
                [dict(task, status="processing")],
                [dict(task, id="other")],
                [dict(task, outputs=[], inputs=task["outputs"])],
                [task, task],
                [dict(task, outputs=[dict(url="https://invalid.example/hidden")])],
            ]:
                api.return_value = (json.dumps(dict(code=0, data=bad)).encode(), {})
                self.assertNotIn("hidden", self.call(*args, ok=False))
            send.assert_not_called()
            self.assertEqual(self.asset("ort")["candidates"], [])
            api.return_value = (json.dumps(dict(code=0, data=[task])).encode(), {})
            saved = self.call(*args)
            send.assert_called_once_with(
                "p.klingai.com", "/i?signature=hidden", None, {}, kling_cli.transport.MAX_MEDIA
            )
            self.assertNotIn("hidden", str(saved))
            self.assertEqual(self.asset("ort")["candidates"][0]["id"], saved["candidate"])
            self.assertNotIn("selection", self.asset("ort"))
            self.assertNotIn("approval", self.asset("ort"))

    def test_audio_and_app_collections(self):
        wav = "https://p.klingai.com/a.wav"
        audio = dict(url_wav=wav, url_mp3="https://p.klingai.com/a.mp3")
        task = dict(task_id="s", task_status="succeed", task_result=dict(audios=[audio]))
        reply = json.dumps(dict(code=0, data=task)).encode()
        with (
            patch.object(kling_cli.transport, "api", return_value=(reply, {})),
            patch.object(
                kling_cli.transport,
                "_send",
                return_value=(self.audio().read_bytes(), {"Content-Type": "audio/wav"}),
            ) as send,
        ):
            self.call(
                "api",
                "GET",
                "/v1/audio/text-to-audio/{id}",
                "--id",
                "s",
                "--submit",
                "--collect",
                "gong",
            )
            self.assertEqual(send.call_args.args[1], "/a.wav")
            self.assertEqual(self.asset("gong")["candidates"][0]["mime_type"], "audio/wav")
        (self.root / "app.json").write_text('{"id":"g1"}')
        app = ("app", "query_tasks", "--data", "app.json", "--submit", "--collect", "ort")
        item = dict(
            generationId="g1", status="COMPLETED", works=[dict(url="https://p.klingai.com/out")]
        )
        with (
            patch.object(kling_cli, "_app") as invoke,
            patch.object(
                kling_cli.transport, "download", return_value=self.picture().read_bytes()
            ) as download,
        ):
            invoke.return_value = dict(body=dict(item, status="FAILED"))
            self.call(*app, ok=False)
            download.assert_not_called()
            invoke.return_value = dict(body=item)
            self.call(*app)
            download.assert_called_once_with("https://p.klingai.com/out")
            self.assertNotIn("approval", self.asset("ort"))

    def test_app_read_and_generate_are_separate(self):
        with patch.object(
            kling_cli, "_app", return_value={"body": {"availableRemainCredits": 9}}
        ) as invoke:
            self.call("app", "account")
            invoke.assert_not_called()
            self.assertEqual(
                self.call("app", "account", "--submit")["body"]["availableRemainCredits"], 9
            )
            invoke.assert_called_once_with(["account", "--quiet"])
            file = self.root / "app.json"
            args = ("app", "image_to_video", "--data", "app.json", "--submit")
            file.write_text('{"output":"../../overwrite"}')
            self.call(*args, ok=False)
            file.write_text('{"prompt":"--output"}')
            self.call(*args, ok=False)
            self.approve("ort", self.register("ort", self.picture()))
            file.write_text(
                json.dumps(
                    dict(
                        model="kling-video-v4_5_preview",
                        prompt="Depart",
                        duration=3,
                        resolution="1080p",
                        inputs=[dict(slot="first_image", asset="ort")],
                    )
                )
            )
            self.call(*args)
            argv = invoke.call_args.args[0]
            self.assertIn("kling-video-v4_5_preview", argv)
            self.assertIn(
                "first_image=" + str(self.root / self.asset("ort")["candidates"][0]["path"]), argv
            )
