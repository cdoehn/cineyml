"""Schnittfassungen, positionsgebundene Rückmeldungen und unveränderliche Abnahmen."""

import json
import os
from hashlib import sha256
from tempfile import NamedTemporaryFile

from .assets import _actor, _now
from .cut import arrange, boundary
from .generation.ledger import locked
from .media import fingerprint
from .output.report import render_report
from .project.data import Field, ProjectError, load_yaml, sync_directory
from .project.loader import check_id, open_project
from .project.paths import find_root, resolve
from .runtime import inspect_environment
from .screenplay import read_screenplay
from .sound import mix
from .sources import resolve_clips
from .timecode import code, frames

STATES = ("open", "working", "review", "approved")


def _file(root, key):
    check_id(Field(key, "Command line", "cut"))
    name = f"approvals/{key}.json"
    path = resolve(root, Field(name, "Approval"))
    if path != root / name:
        raise ProjectError("Invalid link under approvals.")
    return path


def _digest(data):
    return sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def approved(directory, key, *, metadata_only=False):
    root = find_root(directory)
    source = _file(root, key)
    if not source.is_file():
        raise ProjectError(f"No approval for “{key}”.")
    try:
        frozen = json.loads(source.read_bytes())
        digest = frozen.pop("digest")
        if _digest(frozen) != digest or frozen["format"] != 1 or frozen["cut"] != key:
            raise ValueError
        frozen["digest"] = digest
        marker = resolve(root, Field("cineyml.yml", "Project"))
        info = load_yaml(marker, "cineyml.yml")
        if info.value["project"]["id"] != frozen["project"]:
            raise ProjectError("Approval belongs to another film project.")
        if not all(isinstance(s, str) for s in frozen["documents"].values()):
            raise ValueError
        project = open_project(str(root), key, frozen=frozen)
        if project.manifest.value["project"]["id"] != frozen["project"]:
            raise ValueError
        project.metadata_only = metadata_only and project.portable
        for name, checksum in frozen["media"].items():
            ref = Field(name, source.name, "media")
            path = project.media_path(ref)
            if project.metadata_only and path.stem == checksum:
                continue
            if (
                (not project.portable and path != root / name)
                or not path.is_file()
                or fingerprint(path)[1] != checksum
            ):
                ref.fail(f"Bound source “{name}” is missing or its SHA-256 does not match.")
    except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
        if isinstance(exc, ProjectError):
            raise
        raise ProjectError(f"Invalid or modified approval “{source.name}”.") from exc
    project.metadata.add(source.relative_to(root))
    project.film = project.film.with_suffix(".approved.mp4")
    project.preview = project.film.with_suffix(".animatic.mp4")
    if project.film.exists() and project.film.is_symlink():
        raise ProjectError("Invalid approval destination.")
    return project


def positions(cut):
    result = []
    for item in cut.placements:
        clip = item.clip
        source = boundary(clip.source_start, cut.fps)
        result.append(
            dict(
                id=clip.shot.id,
                definition=clip.shot.definition,
                scene=clip.shot.scene,
                first_frame=item.first_frame,
                end_frame=item.end_frame,
                source_first_frame=source,
                source_end_frame=boundary(clip.source_start + clip.source_length, cut.fps),
                speed=[
                    {
                        "source_start": str(s.start),
                        "source_end": str(s.end),
                        "start": str(s.first),
                        "end": str(s.stop),
                        "rate": str(s.rate),
                    }
                    for s in clip.tempo
                ],
                events=[
                    dict(id=k, bind=cut.layout.anchors[(a, k)], frame=f)
                    for (a, k), f in cut.layout.events.items()
                    if a == clip.shot.id
                ],
                timecode=code(item.first_frame, cut.fps),
                source_timecode=code(source, cut.fps),
            )
        )
    return result


def review(project, cut):
    meta = project.review or Field({}, "Cut")
    meta.fields(optional=("scenes", "shots", "comments"))
    slots = {item.clip.shot.id: item for item in cut.placements}
    scenes = read_screenplay(project).scenes
    for group in ("scenes", "shots"):
        if group not in meta.value:
            continue
        rows = meta[group]
        if not isinstance(rows.value, dict):
            rows.fail("Expected one status per ID.")
        for name in rows.value:
            if rows[name].text() not in STATES:
                rows[name].fail("Expected status open, working, review or approved.")
            if name not in (scenes if group == "scenes" else slots):
                rows[name].fail("Unknown ID in production status.")
    shots = positions(cut)
    for row, item in zip(shots, cut.placements, strict=True):
        sources = [item.clip.picture, *(s.source for s in item.clip.sounds)]
        row.update(
            status=meta.value.get("shots", {}).get(row["id"], "open"),
            missing=[
                s.asset or s.media_id or project.source_key(s.path)
                for s in sources
                if s.status == "missing"
            ],
            pending=[s.asset for s in sources if s.status == "open"],
        )
    comments = []
    ids = set()
    for c in meta["comments"].items() if "comments" in meta.value else []:
        c.fields(("id", "author", "text", "status", "frame"), ("end_frame", "occurrence"))
        for k in ("author", "id", "text", "status"):
            c[k].text()
        if c.value["id"] in ids:
            c.fail("Duplicate comment ID.")
        ids.add(c.value["id"])
        start = frames(c["frame"], cut.fps)
        end = frames(c["end_frame"], cut.fps) if "end_frame" in c.value else start + 1
        if start >= end:
            c.fail("Comment needs a positive range.")
        base = 0
        limit = cut.frames
        if "occurrence" in c.value:
            item = slots.get(c["occurrence"].text())
            base = item.first_frame if item else 0
            limit = item.end_frame if item else 0
        resolved = base + end <= limit
        comments.append(
            {
                **c.value,
                "cut": project.cut_id,
                "resolved": resolved,
                "first_frame": base + start if resolved else None,
                "stop": base + end if resolved else None,
            }
        )
    return dict(
        cut=project.cut_id,
        fps=str(cut.fps),
        frames=cut.frames,
        scenes={k: meta.value.get("scenes", {}).get(k, "open") for k in scenes},
        shots=shots,
        comments=comments,
        tracks=cut.layout.issues,
    )


def approve(project):
    path = _file(project.root, project.cut_id)
    with locked(project):
        if path.exists():
            raise ProjectError("Approval already exists. Use a new cut ID.")
        project.metadata.add(path.relative_to(project.root))
        project.manifest.value["render"]["strict"] = True
        clips, notes, _ = resolve_clips(project, "film")
        cut = arrange(project, clips, notes)
        mix(cut)
        from .variants import check_all

        check_all(project, approve=True)
        state = review(project, cut)
        report = render_report(project, cut, inspect_environment())
        project.check_git()
        data = dict(
            format=1,
            cut=project.cut_id,
            project=project.manifest.value["project"]["id"],
            actor=_actor(),
            at=_now(),
            documents=project.inputs,
            media=project.bindings,
            render=report,
            positions=state["shots"],
        )
        data["digest"] = _digest(data)
        path.parent.mkdir(exist_ok=True)
        with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8") as tmp:
            json.dump(data, tmp, indent=2, ensure_ascii=False, sort_keys=True)
            tmp.write("\n")
            tmp.flush()
            os.fsync(tmp.fileno())
            if _file(project.root, project.cut_id) != path:
                raise ProjectError("Approval destination changed.")
            os.link(tmp.name, path)
        sync_directory(path.parent)
        return path


def execute(args):
    project = open_project(args.project, getattr(args, "id", None))
    if args.action == "approve":
        print(f"Cut approved · {approve(project)}")
        return 0
    if args.action == "list":
        records = [
            dict(id=k, approved=_file(project.root, k).is_file())
            for k in ("main", *project.manifest.value.get("cuts", {}))
        ]
        if args.json:
            print(json.dumps({"cuts": records}, ensure_ascii=False))
        else:
            for r in records:
                print(r["id"], "· approved" if r["approved"] else "· open")
        return 0
    project.reporting = True
    clips, notes, _ = resolve_clips(project, "validate", inspect_only=True)
    data = review(project, arrange(project, clips, notes))
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
        return 0
    print(f"Cut {project.cut_id} · {data['frames']} frames · {data['fps']} fps")
    for key, value in data["scenes"].items():
        print(f"scene {key} · {value}")
    for row in data["shots"]:
        print(
            f"{row['id']} ({row['definition']}) · {row['status']} · film {row['timecode']} · source {row['source_timecode']} · [{row['first_frame']}, {row['end_frame']})"
        )
        for group, label in (("pending", "approval pending"), ("missing", "missing media")):
            if row[group]:
                print(label, "·", ", ".join(row[group]))
    for issue in data["tracks"]:
        print(
            issue["track"],
            "· missing media" if issue["status"] == "missing" else "· approval pending",
            issue["source"],
        )
    for c in data["comments"]:
        location = f"[{c['first_frame']}, {c['stop']})" if c["resolved"] else "unresolved"
        print(f"{c['id']} · {c['author']} · {c['status']} · {location} · {c['text']}")
    return 0
