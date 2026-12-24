"""Ein Abgabeprofil auf die Bilder und Samples der gebundenen Fassung anwenden."""

import json
from dataclasses import dataclass
from fractions import Fraction

from ..cut import boundary
from ..finishing import PROFILES
from ..project.data import ProjectError
from .ffmpeg import Graph, _check_features, _command
from .pictures import pictures
from .window import select


@dataclass(frozen=True)
class Profile:
    width: int
    height: int
    fps: str
    color_space: str
    codec: str
    sample_rate: int
    frames: int
    samples: int
    sample_delta: int
    bit_depth: int = 8

    @property
    def filename(self):
        return "master.mkv" if self.codec == "ffv1" else "master.mov"

    def check(self, cut):
        if self.bit_depth not in (8, 10) or (self.codec == "prores" and self.bit_depth != 10):
            raise ProjectError("FFV1 needs 8 or 10 bits. ProRes requires 10 bits.")
        if self.codec not in ("ffv1", "prores") or self.color_space not in PROFILES:
            raise ProjectError("Invalid master format or color profile.")
        if (
            any(
                type(n) is not int or n < 1
                for n in (self.width, self.height, self.frames, self.samples, self.sample_rate)
            )
            or max(self.width, self.height) > 16384
            or self.sample_rate not in (44100, 48000, 88200, 96000, 192000)
        ):
            raise ProjectError("Invalid master dimensions or sample rate.")
        fps = Fraction(self.fps)
        if (
            not 0 < fps <= 240
            or self.frames != boundary(cut.duration, fps)
            or self.samples != boundary(self.frames / fps, self.sample_rate)
            or self.sample_delta != self.samples - boundary(cut.duration, self.sample_rate)
        ):
            raise ProjectError("Frame and sample boundaries do not match approval.")
        return self


def profile(args, cut, settings):
    try:
        fps = Fraction(args.fps) if args.fps is not None else cut.fps
    except ValueError, ZeroDivisionError:
        raise ProjectError("Invalid master frame rate.") from None
    if not 0 < fps <= 240 or max(fps.numerator, fps.denominator) > 2147483647:
        raise ProjectError("Invalid master frame rate.")
    rate = cut.audio_fps if args.sample_rate is None else args.sample_rate
    frames = boundary(cut.duration, fps)
    samples = boundary(frames / fps, rate)
    return Profile(
        settings["width"] if args.width is None else args.width,
        settings["height"] if args.height is None else args.height,
        str(fps),
        args.color_space or cut.finish.output,
        args.codec,
        rate,
        frames,
        samples,
        samples - boundary(cut.duration, rate),
        getattr(args, "bit_depth", 10 if args.codec == "prores" else 8),
    ).check(cut)


def resample(graph, label, name, profile):
    ops = [
        f"aresample={profile.sample_rate}",
        f"apad=whole_len={profile.samples}",
        f"atrim=end_sample={profile.samples}",
        "asetpts=N/SR/TB",
    ]
    return graph.chain(label, ops, name)


def write_master(project, cut, profile, work, folder):
    settings = project.manifest.value["render"]
    graph = Graph(cut, settings, select(cut, settings))
    pictures(graph)
    # Der Ton liegt bereits auf der Zielzeitachse. Die Gesamtmischung bitgenau
    # übernehmen, damit kein zweiter Filtergraph die Dynamik neu berechnet.
    mix = graph.input(folder / "mixes" / "mix.wav")
    # Quellbild k gilt von k/F bis (k+1)/F. Dessen erster Zielindex
    # ist ceil(k*Z/F), auch an einer exakten Grenze.
    video = [
        "tpad=stop_mode=clone:stop=1",
        f"fps=fps={profile.fps}:round=up:start_time=0",
        f"trim=end_frame={profile.frames}",
        f"settb=expr={1 / Fraction(profile.fps)}",
        "setpts=N",
    ]
    if (profile.width, profile.height) != (graph.width, graph.height):
        video.extend([f"scale={profile.width}:{profile.height}:flags=lanczos", "setsar=1"])
    color = profile.color_space
    if color != cut.finish.output:
        video.append(f"colorspace=iall={cut.finish.output}:all={color}:format=yuv444p")
    video.append(f"setparams=color_primaries={color}:color_trc={color}:colorspace={color}:range=tv")
    graph.chain("[video]", video, "master")
    codec = (
        [
            "-c:v",
            "ffv1",
            "-level",
            "3",
            "-pix_fmt",
            "yuv444p10le" if profile.bit_depth == 10 else "yuv444p",
        ]
        if profile.codec == "ffv1"
        else ["-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuv444p10le"]
    )
    graph.preflight()
    _check_features("-encoders", {codec[1]}, "Encoder")
    target = folder / profile.filename
    graph.run_graph(
        work,
        [
            "-map",
            "[master]",
            "-map",
            f"{mix}:a:0",
            "-map_metadata",
            "-1",
            *codec,
            "-threads",
            "3",
            "-color_primaries",
            color,
            "-colorspace",
            color,
            "-color_trc",
            color,
            "-r",
            profile.fps,
            "-c:a",
            "copy",
            str(target),
        ],
    )
    return target


def verify_master(path, profile):
    data = json.loads(
        _command(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-of",
                "json",
                "-show_entries",
                "stream=codec_name,width,height,avg_frame_rate,nb_read_frames,start_time,sample_rate,channels,color_space,color_transfer,color_primaries",
                "-count_frames",
                str(path),
            ]
        )
    )
    try:
        video, audio = data["streams"]
        # Nur die Anzahl der dekodierten Frames und die Größe der PCM-Pakete
        # erfassen. Bei langen Filmen keine Bildmetadatenliste im RAM halten.
        packets = _command(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-select_streams",
                "a:0",
                "-show_entries",
                "packet=size",
                "-of",
                "csv=p=0",
                str(path),
            ]
        )
        if (
            int(video["nb_read_frames"]) != profile.frames
            or sum(map(int, packets.splitlines())) != profile.samples * 6
        ):
            raise ValueError
        if Fraction(video["start_time"]) or Fraction(audio["start_time"]):
            raise ValueError
        if (
            video["codec_name"],
            video["width"],
            video["height"],
            Fraction(video["avg_frame_rate"]),
        ) != (profile.codec, profile.width, profile.height, Fraction(profile.fps)):
            raise ValueError
        if any(
            video[k] != profile.color_space
            for k in ("color_space", "color_primaries", "color_transfer")
        ):
            raise ValueError
        if (audio["codec_name"], int(audio["sample_rate"]), audio["channels"]) != (
            "pcm_s24le",
            profile.sample_rate,
            2,
        ):
            raise ValueError
    except KeyError, ValueError, ZeroDivisionError, TypeError:
        raise ProjectError(f"Master “{path.name}” does not match the delivery profile.") from None


def pcm_digest(path):
    return _command(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-xerror",
            "-protocol_whitelist",
            "file",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-c:a",
            "pcm_s24le",
            "-f",
            "hash",
            "-hash",
            "sha256",
            "-",
        ]
    ).strip()
