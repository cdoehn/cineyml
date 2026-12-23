"""Sprachfassungen als UTF-8-Text mit Zeitbezug zur fertigen Montage."""

from tempfile import NamedTemporaryFile

from ..cut import arrange, boundary
from ..editions import approved
from ..finishing import language_entries
from ..project.loader import open_project
from ..sources import resolve_clips
from .destination import _check_targets


def srt(cut, lang):
    def time(frame):
        secs, ms = divmod(boundary(frame / cut.fps, 1000), 1000)
        minutes, secs = divmod(secs, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"

    return "".join(
        f"{i}\n{time(t['first'])} --> {time(t['stop'])}\n{t['text']}\n\n"
        for i, t in enumerate(language_entries(cut, lang), 1)
    )


def export(args):
    project = (
        approved(args.project, args.approved)
        if args.approved
        else open_project(args.project, args.cut)
    )
    clips, notes, _ = resolve_clips(project, "validate")
    cut = arrange(project, clips, notes)
    data = srt(cut, args.language)
    project.check_git()
    _check_targets(project)
    project.output.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        dir=project.output,
        prefix=project.film.stem + "-",
        suffix="." + args.language + ".srt",
        mode="w",
        encoding="utf-8",
        delete=False,
    ) as stream:
        stream.write(data)
    print("Untertitel erstellt ·", stream.name)
    return 0
