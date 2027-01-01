"""Serienproduktion mit gesicherter Bestellung und wiederholbarer Abholung."""

import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from ..assets import Catalog, _now
from ..project.data import Field, ProjectError
from .adapters import adapters, identifier
from .budget import amount, costs, currency, decision
from .ledger import FINAL, Ledger, locked
from .model import Production


def _usage(data):
    clean = {}
    if data.get("cost") is not None and data.get("currency"):
        clean.update(cost=str(amount(data["cost"])), currency=currency(data["currency"]))
    for key in ("characters", "units", "credits", "duration_seconds", "list_price"):
        if data.get(key) is not None:
            clean[key] = str(amount(data[key]))
    return clean


def _inputs(catalog, run):
    values = []
    for ref in run["resolved_inputs"]:
        if ref["role"] == "program_resource":
            from ..media import fingerprint

            path = catalog.project.media_path(Field(ref["media"], "Program resource"))
            if fingerprint(path)[1] != ref["sha256"]:
                raise ProjectError("Program input changed.")
            values.append(path)
            continue
        if "subject_media" in ref:
            content = catalog.project.media_path(
                Field(ref["subject_media"], "Subject")
            ).read_bytes()
            if hashlib.sha256(content).hexdigest() != ref["sha256"]:
                raise ProjectError("Subject reference changed.")
            values.append(content)
            continue
        asset = catalog.get_asset(ref["asset"])
        candidate = catalog.candidates.get(ref["candidate"])
        if (
            not candidate
            or asset.value.get("approval", {}).get("candidate") != candidate.id
            or candidate.asset != ref["asset"]
            or candidate.record.value["sha256"] != ref["sha256"]
        ):
            raise ProjectError("Input approval changed.")
        candidate.verify()
        content = candidate.path.read_bytes()
        if hashlib.sha256(content).hexdigest() != ref["sha256"]:
            raise ProjectError("Input changed while loading.")
        values.append(content)
    return values


def _store(catalog, run, order, output, adapter, index):
    if not identifier(output.key):
        raise ProjectError("Invalid result ID.")
    # Die Zuordnung übersteht einen Abbruch zwischen Manifest und Laufdatei.
    key = hashlib.sha256(f"{order['reference']}/{output.key}".encode()).hexdigest()
    candidate_id = "cand-" + key[:32]
    previous = catalog.candidates.get(candidate_id)
    if previous:
        if previous.asset != run["target_asset"] or previous.record.value.get("run") != run["id"]:
            raise ProjectError("Candidate ID already taken.")
        previous.verify()
    else:
        content = adapter.collect(output)
        if not isinstance(content, bytes) or not content:
            raise ProjectError("Empty or interrupted transfer.")
        catalog.project.media.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=catalog.project.media, suffix=".tmp") as work:
            work.write(content)
            work.flush()
            from ..provenance import capture

            catalog.add(
                run["target_asset"],
                Path(work.name),
                run_id=run["id"],
                candidate_id=candidate_id,
                generation=capture(run, index) if catalog.project.portable else None,
            )
    return candidate_id, catalog.candidates[candidate_id].record.value["sha256"]


class Engine:
    def __init__(self, project, registry=None):
        self.project = project
        self.registry = adapters() if registry is None else registry
        self.ledger = Ledger(project)

    def costs(self):
        with locked(self.project):
            return costs(self.ledger.all())

    def _request(self, key, element, confirm, catalog=None):
        model = Production(self.project, self.registry)
        if element:
            from .elements import element_request

            return element_request(model, key, element, confirm, ready=True)
        return model.request(key, ready=True, catalog=catalog)

    def preview(self, key, *, element=None, confirm=None):
        with locked(self.project):
            request = self._request(key, element, confirm)
            self.ledger.path("run-probe")
            self.project.check_git()
            request["budget"] = decision(request, self.ledger.all())
            return request

    def generate(self, key, *, element=None, confirm=None):
        with locked(self.project):
            catalog = Catalog(self.project)
            request = self._request(key, element, confirm, catalog)
            run = dict(
                request,
                id="run-" + uuid4().hex,
                project_id=self.project.manifest.value["project"]["id"],
                created_at=_now(),
                status="created",
                provider_job_ids=[],
                orders=[],
                candidates=[],
                results=[],
                errors=[],
                error=None,
            )
            previous = self.ledger.all()
            self.ledger.save(run, create=True)
            return self._series(run, catalog, self.registry[run["adapter"]], previous)

    def resume(self, run_id):
        with locked(self.project):
            run = self.ledger.load(run_id)
            if run["status"] in FINAL:
                return run
            if run["adapter"] in ("csound", "local"):
                return self._finish(run, "Local generation interrupted. Restart if needed.")
            current = Production(self.project, self.registry)
            route = current.route(
                "image.generate" if run.get("element") else run["operation"]
            ).value
            if (
                route.get("account") != run["account"]
                or route["adapter"] != run["adapter"]
                or run["adapter"] not in self.registry
            ):
                raise ProjectError("Choose the original account and provider to resume.")
            if not run["orders"]:
                return self._finish(run, "Interrupted before submission.")
            catalog = Catalog(self.project)
            adapter = self.registry[run["adapter"]]
            self.project.check_git()
            order = run["orders"][-1]
            if order["state"] not in FINAL:
                try:
                    reply = adapter.status(run, order)
                except (ProjectError, OSError) as exc:
                    return self._uncertain(run, order, exc)
                if not self._apply(run, order, reply, catalog, adapter):
                    return run
            if len(run["candidates"]) >= run["requested_candidate_count"] or run["errors"]:
                return self._finish(run)
            # Ein unvollständiger Lauf darf keine neue Bestellung aus einer inzwischen
            # geänderten Definition oder mit einem erhöhten Preis auslösen.
            try:
                current_request = current.request(run["job"], ready=True, catalog=catalog)
            except ProjectError:
                return self._finish(run, "Job no longer available. No further orders.")
            if any(run.get(k) != v for k, v in current_request.items()):
                return self._finish(run, "Job or budget changed. No further orders.")
            return self._series(run, catalog, adapter)

    def _series(self, run, catalog, adapter, previous=None):
        if previous is None:
            previous = [entry for entry in self.ledger.all() if entry["id"] != run["id"]]
        while len(run["candidates"]) < run["requested_candidate_count"]:
            budget = decision(run, [*previous, run])
            if not budget["allowed"]:
                return self._finish(run, budget["reason"])
            try:
                outgoing = run
                if run.get("subject_plan"):
                    from ..subjects import provider

                    outgoing = provider(run["adapter"]).for_submission(self.project, run)
                inputs = _inputs(catalog, run)
                if hasattr(adapter, "prepare"):
                    adapter.prepare(run, inputs)
            except ProjectError, OSError:
                return self._finish(
                    run,
                    "Approved input no longer available locally or at the original provider.",
                )
            order = dict(
                reference="order-" + uuid4().hex,
                state="submission_unknown",
                requested=run["requested_candidate_count"] - len(run["candidates"]),
                created_at=_now(),
                pricing=run["pricing"],
                usage={},
                results=[],
            )
            run["orders"].append(order)
            run["status"] = "submission_unknown"
            self.ledger.save(run)
            try:
                reply = adapter.submit(outgoing, order, inputs)
            except (OSError, ProjectError) as exc:
                if run["adapter"] in ("csound", "local"):
                    order["state"] = "failed"
                    return self._finish(
                        run,
                        str(exc) if isinstance(exc, ProjectError) else "Local generation failed.",
                    )
                return self._uncertain(run, order, exc)
            if not self._apply(run, order, reply, catalog, adapter):
                if run["status"] not in ("submitted", "running") or not getattr(
                    adapter, "poll_after_submit", False
                ):
                    return run
                try:
                    reply = adapter.status(run, order)
                except (ProjectError, OSError) as exc:
                    return self._uncertain(run, order, exc)
                if not self._apply(run, order, reply, catalog, adapter):
                    return run
        return self._finish(run)

    def _uncertain(self, run, order, exc):
        state = "running" if order.get("job_id") else "submission_unknown"
        run["status"] = order["state"] = state
        run["error"] = (
            "Network or transfer error. Acceptance or result unknown. Continue only with run resume."
        )
        if getattr(exc, "code", None) == "rate_limit":
            run["error"] = "Rate limit reached. Reconcile later with run resume."
        self.ledger.save(run)
        return run

    def _apply(self, run, order, reply, catalog, adapter):
        if reply.job_id and any(
            previous.get("job_id") == reply.job_id for previous in run["orders"][:-1]
        ):
            order["state"] = "failed"
            self._finish(
                run,
                "Provider returned an existing order. No duplicate imported.",
            )
            return False
        if (
            reply.job_id is not None
            and not identifier(reply.job_id)
            or order.get("job_id")
            and reply.job_id != order["job_id"]
            or reply.state == "submission_unknown"
        ):
            self._uncertain(run, order, None)
            return False
        if reply.job_id:
            order["job_id"] = reply.job_id
            if reply.job_id not in run["provider_job_ids"]:
                run["provider_job_ids"].append(reply.job_id)
        now = _now()
        order.setdefault("submitted_at", now)
        run.setdefault("submitted_at", now)
        order["updated_at"] = now
        run["error"] = None
        try:
            order["usage"].update(_usage(reply.usage))
        except ProjectError:
            order["usage_unverified"] = True
        if run["keep_response"]:
            order["response"] = {
                "status": reply.state,
                "outputs": len(reply.outputs),
                "usage": dict(order["usage"]),
            }
        if reply.state in ("failed", "rejected"):
            order["state"] = reply.state
            self._finish(run, reply.error or "Provider reported an error.")
            return False
        if reply.state in ("submitted", "running"):
            run["status"] = order["state"] = reply.state
            self.ledger.save(run)
            return False
        if reply.state != "completed":
            self._uncertain(run, order, None)
            return False
        if run.get("element"):
            if (
                not identifier(reply.element_id)
                or run.get("element_id", reply.element_id) != reply.element_id
            ):
                self._uncertain(run, order, None)
                return False
            run["element_id"] = reply.element_id
            order["state"] = "completed"
            order["completed_at"] = _now()
            self._finish(run)
            return False
        run["status"] = "running"
        order["state"] = "collecting"
        self.ledger.save(run)
        seen = set()
        for index, output in enumerate(reply.outputs):
            if output.key in seen:
                continue
            seen.add(output.key)
            slot = index + sum(len(item["results"]) for item in run["orders"][:-1])
            try:
                cid, digest = _store(catalog, run, order, output, adapter, slot)
            except ProjectError, OSError:
                message = (
                    f"Result {index + 1} could not be fully downloaded, verified or registered."
                )
                if message not in run["errors"]:
                    run["errors"].append(message)
            else:
                if cid not in run["candidates"]:
                    run["candidates"].append(cid)
                    order["results"].append(cid)
                    result = {"candidate": cid, "sha256": digest}
                    if catalog.project.portable:
                        # Keep the original output position even if another download failed.
                        result["result_index"] = slot
                    run["results"].append(result)
            self.ledger.save(run)
        order["state"] = "completed"
        order["completed_at"] = _now()
        if not order["results"] and not run["errors"]:
            self._finish(run, "Suborder yielded no usable new candidates.")
            return False
        if run["errors"]:
            self._finish(run)
            return False
        return True

    def _finish(self, run, error=None):
        if error:
            run["errors"].append(error)
        if run["errors"]:
            run["error"] = run["errors"][-1]
            run["status"] = "partially_completed" if run["candidates"] else "failed"
        else:
            run["status"] = "completed"
        run["completed_at"] = _now()
        self.ledger.save(run)
        return run
