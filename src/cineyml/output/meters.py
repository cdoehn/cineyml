"""Numerical scopes. Read one selected stream at a time through an inherited descriptor."""

import math
import subprocess
from array import array
from contextlib import contextmanager

from ..project.data import ProjectError


def selection(bounds, args):
    """Preroll audio across video keyframes so the packet straddling a cut is retained."""
    if bounds is None:
        return [], args
    start, end = bounds
    args = list(args)
    if "-vn" in args:
        preroll = min(1.0, start)
        # Keep the second trim on a continuous sample clock even for millisecond container PTS.
        trim = f"atrim=start={preroll:.9f},asetpts=N/SR/TB,atrim=duration={end - start:.9f}"
        if "-af" in args:
            i = args.index("-af") + 1
            args[i] = trim + "," + args[i]
        else:
            args.extend(["-af", trim])
        start -= preroll
        end += 0.1
    return ["-ss", f"{start:.9f}", "-t", f"{end - start:.9f}"], args


@contextmanager
def decode(path, *args, bounds=None):
    seek, args = selection(bounds, args)
    with (
        path.open("rb") as stream,
        subprocess.Popen(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-protocol_whitelist",
                "fd",
                *seek,
                "-i",
                "fd:",
                *args,
                "-",
            ],
            stdin=stream,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proc,
    ):
        try:
            yield proc.stdout
            if proc.wait():
                raise ProjectError("Stream could not be decoded.")
        finally:
            if proc.poll() is None:
                proc.kill()


def audio(path, bounds=None):
    count = clipped = 0
    sums = [0.0, 0.0]
    squares = [0.0, 0.0]
    mono = 0.0
    with decode(path, "-map", "0:a:0", "-vn", "-ac", "2", "-f", "f32le", bounds=bounds) as inp:
        while block := inp.read(524288):
            samples = array("f", block)
            for i in range(0, len(samples), 2):
                left, right = samples[i], samples[i + 1]
                sums[0] += left
                sums[1] += right
                squares[0] += left * left
                squares[1] += right * right
                mono += ((left + right) * 0.5) ** 2
                clipped += int(abs(left) >= 1) + int(abs(right) >= 1)
            count += len(samples) // 2
    if not count or not math.isfinite(mono):
        raise ValueError
    return dict(
        clipping=clipped,
        dc_offset=[n / count for n in sums],
        balance=10 * math.log10(max(squares[1], 1e-20) / max(squares[0], 1e-20)),
        mono_compatibility=10 * math.log10(max(mono, 1e-20) / max(sum(squares) * 0.5, 1e-20))
        if sum(squares) > 0
        else None,
        sample_count=count,
    )


def picture(path, bounds=None):
    # Fixed spatial bins for bounded reports. Preserve the source frame cadence.
    levels = [[0] * 256 for _ in range(3)]
    parade = [[[0] * 16 for _ in range(16)] for _ in range(3)]
    waveform = [[0] * 16 for _ in range(16)]
    vectors = [[0] * 16 for _ in range(16)]
    shifts = []
    count = 0
    previous = None
    with decode(
        path,
        "-map",
        "0:V:0",
        "-an",
        "-vf",
        "scale=64:36:flags=area,format=rgb24",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        bounds=bounds,
    ) as inp:
        while data := inp.read(64 * 36 * 3):
            if len(data) != 64 * 36 * 3:
                raise ValueError
            total = 0
            for i in range(0, len(data), 3):
                x = (i // 3 % 64) // 4
                r, g, b = data[i : i + 3]
                y = (54 * r + 183 * g + 19 * b + 128) // 256
                u = min(255, max(0, 128 + ((b - y) * 138 // 256)))
                v = min(255, max(0, 128 + ((r - y) * 163 // 256)))
                total += y
                for c, num in enumerate((r, g, b)):
                    parade[c][x][num // 16] += 1
                for c, num in enumerate((y, u, v)):
                    levels[c][num] += 1
                waveform[x][y // 16] += 1
                vectors[u // 16][v // 16] += 1
            mean = total / (64 * 36)
            if previous is not None and abs(mean - previous) > 40 and len(shifts) < 1000:
                shifts.append(dict(frame=count, delta_luma=round(mean - previous, 3)))
            previous = mean
            count += 1
    if not count:
        raise ValueError
    return dict(
        histogram=levels, waveform=waveform, rgb_parade=parade, vectorscope=vectors, shifts=shifts
    )
