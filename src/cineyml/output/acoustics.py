"""Read-only, fixed-window PCM measurements. Only decoded stereo samples enter NumPy."""

import json
import math
import os
import subprocess
import sys

RATE = 48000


def db(power):
    return round(10 * math.log10(max(float(power), 1e-12)), 3)


def analyze(source, ms, threshold, attacks_only=False):
    import numpy as np

    length = ms * (RATE // 1000)
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-xerror",
        "-protocol_whitelist",
        "fd",
        "-i",
        "fd:",
        "-map",
        "0:a:0",
        "-ar",
        str(RATE),
        "-ac",
        "2",
        "-f",
        "f32le",
        "pipe:1",
    ]
    windows = []
    quiet = []
    attacks = []
    previous = -120.0
    count = 0
    with (
        os.fdopen(source, "rb") as stream,
        subprocess.Popen(
            args, stdin=stream, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        ) as proc,
    ):
        try:
            while raw := proc.stdout.read(length * 8):
                pcm = np.frombuffer(raw, dtype="<f4").reshape(-1, 2).astype(float)
                energy = np.mean(pcm**2, axis=0)
                rms = db(energy.mean())
                start = ms * count
                count += 1
                silent = rms <= threshold
                onset = round(rms - previous, 3)
                if count > 1 and not silent and onset >= 10:
                    attacks.append(start)
                previous = rms
                if attacks_only:
                    continue
                peak = db((np.abs(pcm).max()) ** 2)
                stop = round(start + len(pcm) * 1000 / RATE, 3)
                if silent:
                    if quiet and quiet[-1][1] == start:
                        quiet[-1][1] = stop
                    else:
                        quiet.append([start, stop])
                spectrum = np.sum(
                    np.abs(np.fft.rfft(pcm * np.hanning(len(pcm))[:, None], axis=0)) ** 2, axis=1
                )
                freq = np.fft.rfftfreq(len(pcm), 1 / RATE)
                total = max(1e-20, spectrum.sum())
                windows.append(
                    dict(
                        start_ms=start,
                        end_ms=stop,
                        rms_dbfs=rms,
                        peak_dbfs=peak,
                        right_minus_left_db=round(db(energy[1]) - db(energy[0]), 3),
                        dominant_hz=None if silent else round(float(freq[np.argmax(spectrum)]), 1),
                        bass_share=round(float(spectrum[freq < 200].sum() / total), 5),
                        high_share=round(float(spectrum[freq >= 6000].sum() / total), 5),
                    )
                )
        finally:
            proc.stdout.close()
            if proc.wait():
                raise ValueError("decode")
    if not count:
        raise ValueError("empty")
    if attacks_only:
        return dict(attacks_ms=attacks)
    return dict(
        sample_rate=RATE,
        window_ms=ms,
        silence_dbfs=threshold,
        quiet_ms=quiet,
        attacks_ms=attacks,
        windows=windows,
    )


if __name__ == "__main__":
    try:
        job = json.load(sys.stdin)
        print(json.dumps(analyze(job["files"][0]["fd"], **job["options"]), allow_nan=False))
    except ImportError:
        sys.exit(78)
    except ValueError, OSError, ArithmeticError:
        sys.exit(1)
