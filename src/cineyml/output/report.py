"""Lokales Renderprotokoll ohne Rohinhalte oder Umgebungsvariablen."""

import platform
from importlib.metadata import version

from ..media import fingerprint
from ..project.data import ProjectError
from ..project.git import git


def render_report(project, cut, environment):
    root = project.root
    commit = None
    if (root / ".git").is_dir() and not (root / ".git").is_symlink():
        try:
            commit = (
                git(root, f"--git-dir={root / '.git'}", "rev-parse", "--verify", "HEAD")
                .decode("ascii")
                .strip()
            )
        except ProjectError:
            pass

    def source(row):
        return {
            "role": row.status,
            "kind": row.kind,
            "asset": row.asset,
            "candidate": row.candidate,
            "path": (row.media_id or project.source_key(row.path)) if row.path else None,
            "sha256": row.sha256,
        }

    files = {
        p.as_posix(): fingerprint(root / p)[1]
        for p in sorted(project.metadata)
        if (root / p).is_file() and not project.frozen
    }
    return {
        "git_commit": commit,
        "cut": project.cut_id,
        **({"variant": project.variant} if project.variant else {}),
        "approval": project.frozen["digest"] if project.frozen else None,
        "timeline": project.file("timeline").text(),
        "metadata": files,
        "versions": {
            "cineyml": version("cineyml"),
            "python": platform.python_version(),
            "ffmpeg": environment.ffmpeg.version,
            "ffprobe": environment.ffprobe.version,
        },
        "settings": {**project.manifest.value["render"], "fps": str(cut.fps)},
        "frames": cut.frames,
        "finishing": cut.finish.report(),
        "events": [
            dict(occurrence=a, id=k, bind=cut.layout.anchors[(a, k)], frame=f)
            for (a, k), f in cut.layout.events.items()
        ],
        "samples": cut.samples,
        "media": dict(project.bindings),
        "layers": [source(layer.source) for layer in cut.layout.video],
        "audio_tracks": {
            lane.name: [source(t.source) for t in lane.tracks] for lane in cut.layout.audio
        },
        "shots": [
            {
                "id": item.clip.shot.id,
                "definition": item.clip.shot.definition,
                **(
                    {"frame_map": item.clip.shot.source.value["frame_map"]}
                    if "frame_map" in item.clip.shot.source.value
                    else {}
                ),
                "source_start": str(item.clip.source_start),
                "duration": str(item.clip.duration),
                "source_length": str(item.clip.source_length),
                "speed": [{k: str(v) for k, v in vars(seg).items()} for seg in item.clip.tempo],
                "scene": item.clip.shot.scene,
                "file": item.clip.shot.source.file,
                "includes": [f.value for f in item.clip.shot.includes],
                "first_frame": item.first_frame,
                "end_frame": item.end_frame,
                "first_sample": item.first_sample,
                "end_sample": item.end_sample,
                "picture": source(item.clip.picture),
                **({"framing": item.clip.framing} if item.clip.framing else {}),
                "sounds": [source(track.source) for track in item.clip.sounds],
            }
            for item in cut.placements
        ],
    }
