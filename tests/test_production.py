"""AK-04, AK-05, AK-11 bis AK-14, AK-20, AK-21, AK-34 und AK-56."""

from unittest.mock import patch

from material import MaterialCase

from cineyml.generation.adapters import Reply, Result
from cineyml.generation.engine import Engine
from cineyml.generation.ledger import locked
from cineyml.project.data import ProjectError
from cineyml.project.loader import open_project


class Double:
    operations = frozenset({"image.generate"})

    def __init__(self):
        self.submissions = []
        self.polls = []
        self.queue = []

    def validate(self, request, *, ready):
        return {"mode": "test"}

    def respond(self):
        item = self.queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def submit(self, request, order, inputs):
        self.submissions.append((order["reference"], inputs))
        return self.respond()

    def status(self, request, order):
        self.polls.append((order["reference"], order.get("job_id")))
        return self.respond()

    def collect(self, output):
        return output.content


class ProductionTests(MaterialCase):
    def setUp(self):
        super().setUp()
        settings = self.get()
        settings["files"].update(generation="generation.yml", runs_dir="generation-runs")
        settings["generation_profile"] = "local"
        self.put("cineyml.yml", settings)
        self.route = dict(
            adapter="test",
            account="studio",
            model="fake",
            pricing={"currency": "EUR", "maximum": 3},
        )
        self.job = dict(
            id="new", operation="image.generate", target_asset="ort", candidate_count=1, prompt="p"
        )
        self.config = dict(
            prompts=[dict(id="p", text="Gleis", type="image", negative_text="Regen")],
            profiles={"local": {"routes": {"image.generate": self.route}}},
            jobs=[self.job],
        )
        self.adapter = Double()
        self.image = self.picture().read_bytes()
        self.project = open_project(str(self.root))
        self.engine = Engine(self.project, {"test": self.adapter})
        self.save()

    def save(self):
        self.put("generation.yml", self.config)

    def done(self, n=1, **usage):
        return Reply(
            "completed", outputs=[Result(str(i), self.image) for i in range(n)], usage=usage
        )

    def start(self, *responses):
        self.save()
        self.adapter.queue.extend(responses)
        return self.engine.generate("new")

    def test_batch_and_seven_out_of_nine(self):
        self.job["candidate_count"] = 9
        first = self.start(self.done(4), self.done(5))
        self.assertEqual(first["status"], "completed")
        self.assertEqual(len(set(first["candidates"])), 9)
        self.assertEqual(len(self.adapter.submissions), 2)
        self.approve("ort", first["candidates"][0])
        second = self.done(7)
        second.outputs.extend([Result("x", b""), Result("y", b"unlesbar")])
        run = self.start(second)
        self.assertEqual(
            (run["status"], len(run["candidates"]), len(run["errors"])),
            ("partially_completed", 7, 2),
        )
        asset = self.get("assets/manifest.yml")["assets"][0]
        self.assertEqual(len(asset["candidates"]), 16)
        self.assertEqual(len(set(c["path"] for c in asset["candidates"])), 16)
        for key in ("approval", "selection"):
            self.assertEqual(asset[key]["candidate"], first["candidates"][0])
        self.assertEqual(self.engine.ledger.load(first["id"]), first)

    def test_no_new_results_stops_series(self):
        self.job["candidate_count"] = 5
        a = self.start(self.done(2), self.done(0))
        self.assertEqual((len(a["orders"]), a["status"]), (2, "partially_completed"))
        b = self.start(self.done(0))
        self.assertEqual((len(b["orders"]), b["status"]), (1, "failed"))

    def test_unknown_reservation_reconciled_without_resubmitting(self):
        self.config["budget"] = {"EUR": 20}
        self.route["pricing"]["maximum"] = 12
        self.start(self.done(cost="12", currency="EUR"))
        self.route["pricing"]["maximum"] = 5
        self.start(Reply("submitted", "old"))
        self.route["pricing"]["maximum"] = 4
        self.save()
        preview = self.engine.preview("new")["budget"]
        self.assertFalse(preview["allowed"])
        self.assertEqual(preview["project"]["remaining"], "3")
        self.assertEqual(self.start()["status"], "failed")
        del self.route["pricing"]["maximum"]
        self.assertEqual(self.start()["status"], "failed")
        self.route["pricing"]["maximum"] = 3
        run = self.start(TimeoutError("secret"))
        self.assertEqual(run["status"], "submission_unknown")
        self.assertEqual(self.engine.costs()["totals"]["EUR"]["reserved"], "8")
        self.adapter.queue.extend(
            [
                Reply("submission_unknown"),
                Reply("running", "linked"),
                Reply(
                    "completed", "linked", self.done().outputs, {"cost": "2.25", "currency": "EUR"}
                ),
            ]
        )
        for expected in ("submission_unknown", "running", "completed", "completed"):
            self.assertEqual(self.engine.resume(run["id"])["status"], expected)
        self.assertEqual(len(self.adapter.submissions), 3)
        self.assertEqual(self.adapter.polls[-1], (run["orders"][0]["reference"], "linked"))
        summary = self.engine.costs()["totals"]["EUR"]
        self.assertEqual((summary["actual"], summary["reserved"]), ("14.25", "5"))

    def test_limits_apply_before_each_order_and_separately_per_currency(self):
        self.config["budget"] = {"EUR": 10, "USD": 2}
        self.job.update(candidate_count=3, budget={"EUR": "4.99"})
        run = self.start(self.done(currency="EUR", cost="2"))
        self.assertEqual((run["status"], len(self.adapter.submissions)), ("partially_completed", 1))
        self.assertEqual(self.engine.preview("new")["budget"]["job"]["remaining"], "2.99")
        del self.job["budget"], self.config["budget"]["EUR"]
        self.route["pricing"] = {"currency": "EUR", "estimate": "1"}
        self.start(Reply("running", "unpriced"))
        self.config["budget"]["EUR"] = 10
        self.route["pricing"]["maximum"] = 3
        self.assertEqual(self.start()["status"], "failed")
        self.route["pricing"] = {"currency": "USD", "maximum": 2}
        self.job["candidate_count"] = 1
        self.assertEqual(self.start(self.done())["status"], "completed")
        totals = self.engine.costs()["totals"]
        self.assertEqual((totals["EUR"]["unknown"], totals["USD"]["reserved"]), (1, "2"))
        self.assertEqual(len(self.adapter.submissions), 3)

    def test_corrupt_history_stops_before_booking(self):
        run = self.start(Reply("running", "job"))
        path = f"generation-runs/{run['id']}.yml"
        run["orders"][0]["usage"] = {"currency": [], "cost": "1"}
        self.put(path, {"run": run})
        with self.assertRaisesRegex(ProjectError, "corrupt"):
            self.engine.resume(run["id"])
        with self.assertRaisesRegex(ProjectError, "corrupt"):
            self.start()
        self.assertEqual(len(self.adapter.submissions), 1)
        self.assertEqual(list((self.root / "generation-runs").iterdir()), [self.root / path])
        self.assertFalse(self.adapter.polls)

    def test_account_rejection_and_lock(self):
        run = self.start(Reply("submitted", "provider-id"))
        self.route["account"] = "different"
        self.save()
        with self.assertRaisesRegex(ProjectError, "account"):
            self.engine.resume(run["id"])
        self.assertFalse(self.adapter.polls)
        self.route["account"] = "studio"
        self.save()
        self.adapter.queue.append(Reply("rejected", "provider-id"))
        self.assertEqual(self.engine.resume(run["id"])["status"], "failed")
        self.assertEqual(self.engine.costs()["totals"]["EUR"]["reserved"], "0")
        with locked(self.project), self.assertRaisesRegex(ProjectError, "change"):
            self.engine.generate("new")
        self.assertEqual(len(self.adapter.submissions), 1)

    def test_resume_after_manifest_commit(self):
        run = self.start(Reply("running", "job"))
        outcome = Reply("completed", "job", self.done().outputs)
        self.adapter.queue.extend([outcome, outcome])
        original = self.engine.ledger.save

        def crash(current):
            if current["candidates"]:
                raise KeyboardInterrupt
            original(current)

        with (
            patch.object(self.engine.ledger, "save", side_effect=crash),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.engine.resume(run["id"])
        finished = self.engine.resume(run["id"])
        self.assertEqual(finished["status"], "completed")
        self.assertEqual(len(self.get("assets/manifest.yml")["assets"][0]["candidates"]), 1)
        self.assertEqual(len(self.adapter.submissions), 1)

    def test_approval_and_snapshot(self):
        previous = self.register("blick", self.picture("A.png", "blue"))
        selected = self.register("blick", self.picture("B.png", "lime"))
        self.job["inputs"] = [dict(asset="blick", role="reference_image")]
        self.cli("asset", "select", "blick", selected)
        with self.assertRaisesRegex(ProjectError, "requires approval"):
            self.start()
        self.approve("blick", previous)
        self.cli("asset", "select", "blick", selected)
        run = self.start(self.done())
        self.assertEqual(run["resolved_inputs"][0]["candidate"], previous)
        self.assertEqual(self.adapter.submissions[0][1], [(self.base / "A.png").read_bytes()])
        self.config["prompts"][0]["text"] = "geändert"
        self.route["model"] = "other"
        self.save()
        self.assertEqual(self.engine.ledger.load(run["id"])["prompt_snapshot"]["text"], "Gleis")

    def test_bad_path_and_invalid_transfers(self):
        outside = self.base / "outside"
        outside.mkdir()
        (self.root / "generation-runs").symlink_to(outside)
        with self.assertRaises(ProjectError):
            self.start()
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse(self.adapter.submissions)

    def test_duplicate_result_and_broken_write(self):
        data = self.done()
        data.outputs *= 2
        run = self.start(data)
        self.assertEqual(len(run["candidates"]), 1)
        old = (self.root / "assets/manifest.yml").read_bytes()
        with patch("cineyml.assets.write_yaml", side_effect=OSError):
            self.assertEqual(self.start(self.done())["status"], "failed")
        self.assertEqual((self.root / "assets/manifest.yml").read_bytes(), old)
        self.assertEqual(len(list((self.root / "assets/media/images").iterdir())), 1)
