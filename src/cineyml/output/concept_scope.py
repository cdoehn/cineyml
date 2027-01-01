"""Resolve the offline reading copy before any media transfer or preview decoding."""

from collections import defaultdict

from .. import sheets, variants
from ..generation.references import bible_entries, expanded, owners
from ..project.loader import open_project
from ..sources import resolve_clips


class Scope:
    def __init__(self, catalog, cuts, *, single):
        self.catalog = catalog
        project = catalog.project
        self.entries = bible_entries(project)
        self.roles = defaultdict(set)
        self.assets = set()
        self.cuts = []
        self.studies = defaultdict(list)
        self.notes = catalog.manifest.value.get("media_notes", {})
        self.origins = catalog.manifest.value.get("media_origins", {})
        for cut in cuts:
            view = open_project(str(project.root), cut)
            view.metadata_only = True
            clips, notes, _ = resolve_clips(view, "storyboard")
            self.cuts.append((view, clips, notes))
            for clip in clips:
                self.use(clip.picture.media_id, "In cut")
                for sound in clip.sounds:
                    self.use(sound.source.media_id, "In cut")
                self.visit(clip.shot.source.value, "In cut")
                self.references(clip.shot.source)
                if clip.direction:
                    self.visit(clip.direction.styles, "Style reference")
            for layer in (view.layout, view.finish):
                if layer:
                    self.visit(layer.value, "In cut")
            initial = view.variant, view.resolver.purpose
            for variant in view.manifest.value.get("variants", {}):
                view.variant = variant
                for clip in clips:
                    for purpose in ("film", "storyboard"):
                        view.resolver.purpose = purpose
                        choice, _, _ = variants.effective(view, clip)
                        if choice:
                            self.visit(choice, "Output variant")
                overlay = variants.preset(view).get("overlays", {})
                if view.layout:
                    for layer in view.layout.value.get("video", []):
                        change = overlay.get(layer.get("id"), {})
                        if change.get("visible", True):
                            self.visit(change, "Output variant")
            view.variant, view.resolver.purpose = initial
        for owner in owners(project).values():
            self.references(owner)
        for name, entry in self.entries.items():
            for state in [None, *entry.value.get("states", {})]:
                self.references(entry["states"][state] if state else entry)
                for study in sheets.collect(catalog, entry, state, entries=self.entries):
                    if study["state"] != state:
                        continue
                    draft = sheets.collect(
                        catalog, entry, state, draft=True, only=study["id"], entries=self.entries
                    )[0]
                    self.visit(study, "Character sheet")
                    if draft["views"] != study["views"] or draft["revision"] != study["revision"]:
                        self.visit(draft, "Selected sheet")
                        if draft["revision"] == study["revision"]:
                            study["asset_draft"] = draft
                        else:
                            study["history"] = {draft["revision"]: draft}
                    self.studies[name].append(study)
        if "generation" in project.manifest.value["files"]:
            doc = project.document(project.file("generation"))
            if "prompts" in doc.value:
                for prompt in doc["prompts"].items():
                    self.references(prompt)
            for job in doc.value.get("jobs", []):
                self.visit(job.get("inputs", []), "Job input")
                if job.get("target_asset"):
                    self.assets.add(job["target_asset"])
        for name, asset in catalog.assets.items():
            if not single or name in self.assets:
                selected = asset.value.get("selection", {}).get("candidate")
                approved = asset.value.get("approval", {}).get("candidate")
                self.candidate(selected, "Selected" if selected == approved else "Selected draft")
        self.roots = set(self.roles)
        for mid in sorted(self.roots):
            for item in self.origins.get(mid, {}).get("inputs", []):
                self.use(item["media"], "Generation input")
        self.note_count = sum(len(self.notes.get(mid, [])) for mid in self.roles)

    def use(self, mid, role):
        if mid in self.catalog.project.dictionary:
            self.roles[mid].add(role)

    def candidate(self, cid, role):
        if cid in self.catalog.candidates:
            self.use(self.catalog.candidates[cid].record.value["media"], role)

    def references(self, owner):
        for ref in expanded(self.catalog, owner):
            self.use(ref.get("media"), "Reference")
            if ref.get("asset"):
                self.assets.add(ref["asset"])

    def visit(self, row, role):
        """Visit resolved choices and track sources, never candidate or version histories."""
        if isinstance(row, list):
            for value in row:
                self.visit(value, role)
        if not isinstance(row, dict):
            return
        asset = row.get("asset")
        if isinstance(asset, str) and asset in self.catalog.assets:
            self.assets.add(asset)
            approved = self.catalog.assets[asset].value.get("approval", {}).get("candidate")
            self.candidate(row.get("candidate") or approved, role)
            self.candidate(row.get("preview_candidate"), "Preview")
        for key, value in row.items():
            if key in ("media", "file", "source") and isinstance(value, str):
                self.use(value, role)
            elif key == "references":
                for item in value:
                    self.visit(item, "Reference")
            elif key not in ("history", "choices", "revisions", "candidates"):
                self.visit(value, role)
