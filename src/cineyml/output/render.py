"""Film aus der gemeinsamen Schnittliste lokal kodieren."""

from ..cut import arrange
from ..editions import approved
from ..project.data import ProjectError
from ..project.loader import open_project
from ..sources import resolve_clips
from .destination import destination
from .ffmpeg import Graph
from .report import render_report
from .window import select


def render(
    directory: str | None,
    *,
    animatic=False,
    variant=None,
    cut_id=None,
    approval=None,
    solo=(),
    mute=(),
    subtitles=None,
    cache=False,
    jobs=None,
    chunk_frames=None,
    verify_cache=False,
    preview=False,
    encode_profile=None,
    overrides=None,
    dry_run=False,
    details=None,
    controls=None,
    bypass=None,
    **selection,
):
    if (solo or mute) and not animatic:
        raise ProjectError("Solo and mute require --animatic monitoring.")
    if jobs is not None and not 1 <= jobs <= 32:
        raise ProjectError("--jobs must be between 1 and 32.")
    if chunk_frames is not None and chunk_frames < 1:
        raise ProjectError("--chunk-frames requires a positive frame count.")
    if approval and animatic:
        raise ProjectError("An approved cut cannot use drafts.")
    project = (
        approved(directory, approval, metadata_only=dry_run)
        if approval is not None
        else open_project(directory, cut_id)
    )
    from ..variants import activate, preset

    activate(project, variant)
    project.metadata_only = project.portable and dry_run
    clips, notes, _ = resolve_clips(project, "animatic" if animatic else "film")
    cut = arrange(project, clips, notes)
    from ..mastering import normalize, plan
    from . import quality

    check_plan = plan(project, "preview" if preview else "render", controls)
    if bypass:
        matches = [
            e for e in cut.finish.effects.get(selection.get("shot"), []) if e["id"] == bypass
        ]
        if len(matches) != 1:
            raise ProjectError("Choose a single shot effect to compare.")
        matches[0]["enabled"] = False
    normalization = normalize(project, cut, check_plan[2]) if not dry_run else {}
    name = getattr(controls, "profile", None)
    profile = project.manifest.value["render"]
    from ..encoding import resolve
    from .dependencies import digest
    from .destination import _check_targets

    purpose = "preview" if preview else "animatic" if animatic else "film"
    changes = dict(overrides or {})
    if selection.get("scale") is not None:
        changes["scale"] = selection["scale"]
    enc = resolve(
        project.manifest.value.get("encoding", {}),
        purpose,
        encode_profile or preset(project).get("profile"),
        changes,
    )
    scaled_preset = (
        project.variant and preset(project).get("profile") and selection.get("scale") is None
    )
    if enc["scale"] not in ("1", "1.0"):
        selection["scale"] = enc["scale"]
    window = select(cut, profile, **selection)
    quick = (
        preview
        and not cut.layout.video
        and not cut.finish.active
        and not any(p.camera or p.projection for p in cut.placements)
    )
    graph = Graph(
        cut, dict(profile, width=window.width, height=window.height) if quick else profile, window
    )
    graph.encoding = enc
    graph.portable = project.portable
    graph.language = subtitles
    graph.solo, graph.mute = set(solo), set(mute)
    graph.compose()
    env = graph.preflight()
    report = render_report(project, cut, env)
    report["subtitles"] = subtitles
    if solo or mute:
        report["monitor"] = {"solo": sorted(graph.solo), "mute": sorted(graph.mute)}
    kind = "animatic" if animatic else "film"
    if any(selection.get(k) is not None for k in ("shot", "scene", "sequence", "interval")):
        kind += ".section"
    if selection.get("scale") is not None and not scaled_preset:
        kind += ".small"
    if not project.portable and ("." in kind or project.frozen):
        project.check_git()
    report.update(
        frames=window.frames,
        samples=window.samples,
        window={key: value for key, value in vars(window).items() if key != "fps"},
    )
    report["encoding"] = enc
    report["duration_seconds"] = float(window.duration)
    if "video_bitrate" in enc:
        report["estimated_payload_bytes"] = round(
            window.duration * (enc["video_bitrate"] + enc["audio_bitrate"]) / 8
        )

    report.update(mastering_profile=name, normalization=normalization, bypassed=bypass)
    if (
        preview
        or name
        or bypass
        or encode_profile
        or overrides
        or project.portable
        and selection.get("scale")
        and not scaled_preset
    ):
        key = digest(
            [enc, name, bypass, kind, report["window"], subtitles, sorted(solo), sorted(mute)]
        )[:16]
        project.encode_target = project.film.with_suffix(f".{purpose}-{key}.mp4")
        kind = "alternate"
    target = _check_targets(project)[kind]
    if details is not None:
        if project.variant:
            details.update(variant=project.variant, cut=project.cut_id)
        details.update(
            dry_run=dry_run,
            duration_seconds=report["duration_seconds"],
            estimated_payload_bytes=report.get("estimated_payload_bytes"),
            versions=report["versions"],
            cache_requested=bool(cache or jobs or chunk_frames or verify_cache),
            normalization_pass=check_plan[2].get("mode", "off") != "off",
            target=str(target.relative_to(project.root)),
            encoding=enc,
            mastering_profile=name,
            normalization=normalization,
            bypassed=bypass,
            checks=[dict(quality.describe(k), status="pending") for k in check_plan[0]],
            window=report["window"],
            frames=window.frames,
            samples=window.samples,
        )
    if dry_run:
        return target, window, notes
    if project.portable:
        import shutil

        if not shutil.disk_usage(project.output if project.output.exists() else project.root).free:
            raise ProjectError("No free space in output directory.")
    if kind in ("film", "animatic"):
        from .review_data import editorial

        report["editorial"] = editorial(project, cut)
    with destination(project, kind=kind, report=report) as (temporary, target):
        if cache or jobs or chunk_frames or verify_cache:
            from .sections import sections

            rows = sections(
                project,
                graph,
                temporary,
                kind,
                report,
                chunk_frames or 250,
                jobs or 1,
                verify_cache,
            )
            if details is not None:
                details["sections"] = rows
            for row in [] if getattr(controls, "json", False) else rows:
                status = "reused" if row["reused"] else "recomputed"
                print(
                    f"Frames [{row['first_frame']}, {row['end_frame']}) · {status} · {reason_text(row['reason'])}"
                )
            if verify_cache and not getattr(controls, "json", False):
                print("Frames and samples exactly match the sequential render.")
        else:
            graph.encode(temporary)
        report["checks"] = quality.gate(
            temporary,
            check_plan,
            dict(width=window.width, height=window.height, frames=window.frames, fps=str(cut.fps)),
        )
        if details is not None:
            details["checks"] = report["checks"]
    if details is not None:
        details.update(size_bytes=report["size_bytes"])
    quality.enforce(report["checks"], check_plan, target)
    return target, window, notes


def reason_text(reason):
    labels = {
        "missing": "missing",
        "incomplete": "incomplete",
        "damaged": "corrupt",
        "verified": "verified",
        "profile": "output profile",
        "pictures": "frames",
        "layers": "layers",
        "look": "color",
        "texts": "text",
        "sound": "audio",
        "tools": "tools",
    }
    return labels.get(reason) or "changed · " + ", ".join(
        labels.get(k, k) for k in reason.removeprefix("changed ").split(", ")
    )
