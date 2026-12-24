"""Ton in FFmpeg zuerst je Quelle, danach je Shot und schließlich für den Film mischen."""

from fractions import Fraction

from ..cut import boundary
from ..sound import mix


def _track(graph, track, label):
    rate = graph.cut.audio_fps
    if track.tempo:
        pieces = []
        for i, s in enumerate(track.tempo):
            length = boundary(s.stop, rate) - boundary(s.first, rate)
            index = graph.input(track.source.path)
            pieces.append(
                graph.chain(
                    f"[{index}:a:0]",
                    [
                        f"aresample={rate}",
                        "aformat=sample_fmts=fltp:channel_layouts=stereo",
                        f"atrim=start_sample={boundary(s.start, rate)}:end_sample={boundary(s.end, rate)}",
                        "asetpts=N/SR/TB",
                        f"asetrate={boundary(s.rate, rate)}",
                        f"aresample={rate}",
                        "asetpts=N/SR/TB",
                        f"apad=whole_len={length}",
                        f"atrim=end_sample={length}",
                    ],
                    f"{label}part{i}",
                )
            )
        ops = [
            f"concat=n={len(pieces)}:v=0:a=1",
            "asetpts=N/SR/TB",
            f"apad=whole_len={track.stop - track.first}",
            f"atrim=end_sample={track.stop - track.first}",
        ]
        if track.first:
            ops.append(f"adelay={track.first}S:all=1")
        return graph.chain("".join(pieces), ops, label)
    index = graph.input(track.source.path)
    length = track.stop - track.first
    ops = [
        f"aresample={rate}",
        "aformat=sample_fmts=fltp:channel_layouts=stereo",
        "asetpts=N/SR/TB",
    ]
    if track.loop:
        count = boundary(Fraction(str(track.source.media.duration)), rate)
        ops.append(f"aloop=loop=-1:size={max(1, count)}")
    ops.extend(
        [
            f"atrim=start_sample={track.skip}:end_sample={track.skip + length}",
            "asetpts=N/SR/TB",
            f"volume={float(track.volume):.12g}",
        ]
    )
    if track.fade_in:
        ops.append(f"afade=t=in:ss=0:ns={track.fade_in}")
    if track.fade_out:
        ops.append(f"afade=t=out:ss={length - track.fade_out}:ns={track.fade_out}")
    if track.first:
        ops.append(f"adelay={track.first}S:all=1")
    return graph.chain(f"[{index}:a:0]", ops, label)


def audio(graph):
    cut = graph.cut
    if cut.layout.master or cut.layout.audio or cut.layout.groups or graph.solo or graph.mute:
        from .mixer import Mixer

        Mixer(graph).output()
        return
    buses = mix(cut)
    silence = graph.chain(
        "",
        [
            f"anullsrc=r={cut.audio_fps}:cl=stereo",
            f"atrim=end_sample={cut.samples}",
            "asetpts=N/SR/TB",
        ],
        "silence",
    )
    inputs = [silence]
    for i, bus in enumerate(buses):
        if not bus.tracks:
            continue
        tracks = [_track(graph, t, f"s{i}_{j}") for j, t in enumerate(bus.tracks)]
        ops = [f"amix=inputs={len(tracks)}:duration=longest:normalize=0:dropout_transition=0"]
        ops.extend(
            f"afade=t={kind}:ss={first}:ns={stop - first}" for kind, first, stop in bus.fades
        )
        inputs.append(graph.chain("".join(tracks), ops, f"bus{i}"))
    graph.chain(
        "".join(inputs),
        [
            f"amix=inputs={len(inputs)}:duration=first:normalize=0:dropout_transition=0",
            f"atrim=start_sample={graph.window.first_sample}:end_sample={graph.window.end_sample}",
            "asetpts=N/SR/TB",
        ],
        "audio",
    )
