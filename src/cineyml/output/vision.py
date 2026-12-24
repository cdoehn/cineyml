"""Isolated optional OpenCV worker. Input is a pair of inherited descriptors at most."""

import json
import os
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager

try:
    import cv2 as cv
    import numpy as np
except ImportError, OSError:
    if __name__ == "__main__":
        sys.exit(78)
    raise


@contextmanager
def decode(info, first=0, end=None, native=False):
    """FFmpeg owns decoding. No user-controlled path or filter is passed to OpenCV."""
    factor = 1 if native else min(1.0, 960 / max(info["width"], info["height"]))
    w, h = [max(1, round(info[k] * factor)) for k in ("width", "height")]
    filters = [
        f"trim=start_frame={first}" + (f":end_frame={end}" if end is not None else ""),
        f"scale={w}:{h}:flags=area",
    ]
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-xerror",
        "-threads",
        "1",
        "-noautorotate",
        "-protocol_whitelist",
        "fd",
        "-i",
        "fd:",
        "-map",
        "0:V:0",
        "-vf",
        ",".join(filters),
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "bgr24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]

    def read(stream):
        while data := stream.read(w * h * 3):
            yield np.frombuffer(data, dtype=np.uint8).reshape((h, w, 3))

    with (
        os.fdopen(info["fd"], "rb") as src,
        subprocess.Popen(
            args, stdin=src, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        ) as proc,
    ):
        try:
            yield read(proc.stdout), np.array([w / info["width"], h / info["height"]])
        finally:
            proc.stdout.close()
            if proc.wait():
                raise ValueError("decode")


def edge(info, last):
    frame = None
    with decode(info, end=None if last else 1) as (images, _):
        for frame in images:
            pass
    if frame is None:
        raise ValueError("empty")
    return frame


def join(a, b):
    def metrics(im):
        gray = cv.cvtColor(im, cv.COLOR_BGR2GRAY)
        hist = cv.calcHist([im], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3)
        return cv.normalize(hist, None, alpha=1, norm_type=cv.NORM_L1), float(gray.mean())

    h1, x = metrics(edge(a, True))
    h2, y = metrics(edge(b, False))
    return dict(
        last_luma=round(x, 3),
        first_luma=round(y, 3),
        luma_delta=round(y - x, 3),
        color_distance=round(cv.compareHist(h1, h2, cv.HISTCMP_BHATTACHARYYA), 5),
        same_size=(a["width"], a["height"]) == (b["width"], b["height"]),
        same_rate=a["rate"] == b["rate"],
    )


def tracks(previous, current, mask):
    features = cv.goodFeaturesToTrack(previous, 250, 0.015, 5, mask=mask, blockSize=5)
    if features is None:
        return np.empty((0, 2)), np.empty((0, 2))
    options = dict(winSize=(17, 17), maxLevel=3)
    after, ok, err = cv.calcOpticalFlowPyrLK(previous, current, features, None, **options)
    back, valid, _ = cv.calcOpticalFlowPyrLK(current, previous, after, None, **options)
    keep = (ok & valid).ravel().astype(bool) & (err.ravel() < 24)
    keep &= np.linalg.norm((features - back).reshape(-1, 2), axis=1) < 0.85
    keep &= ((after >= 0) & (after < np.array(current.shape[::-1]))).all(axis=(1, 2))
    return features[keep, 0], after[keep, 0]


def vec(xy):
    return [round(float(x), 3) for x in xy]


def direction(x, y):
    if max(abs(x), abs(y)) < 0.6:
        return "stationary"
    if abs(x) > abs(y) * 1.25:
        return "left" if x < 0 else "right"
    if abs(y) > abs(x) * 1.25:
        return "up" if y < 0 else "down"
    return "diagonal"


def motion_pair(prev, curr, box, scale):
    result = dict(direction="unclear", points=0, background_points=0)
    mask = None
    if box is not None:
        x, y, w, h = np.rint(box).astype(int)
        mask = np.zeros_like(prev)
        mask[max(0, y) : max(0, y + h), max(0, x) : max(0, x + w)] = 255
    p, q = tracks(prev, curr, mask)
    result["points"] = len(p)
    if len(p) < 5:
        return result | dict(reason="insufficient_texture_or_occlusion")
    diff = q - p
    result["screen_px"] = vec(np.median(diff, axis=0) / scale)
    if box is not None:
        outside = cv.bitwise_not(cv.dilate(mask, np.ones((25, 25), np.uint8)))
        bg, bg_next = tracks(prev, curr, outside)
        if len(bg) < 12:
            return result | dict(reason="insufficient_background")
        transform, inliers = cv.estimateAffinePartial2D(
            bg, bg_next, method=cv.RANSAC, ransacReprojThreshold=1.5
        )
        if transform is None:
            return result | dict(reason="unstable_background")
        support = bg[inliers.ravel() == 1]
        result["background_points"] = len(support)
        if (
            len(support) < 12
            or len(support) < 0.65 * len(bg)
            or np.any(np.ptp(support, axis=0) < np.array(prev.shape[::-1]) * 0.2)
        ):
            return result | dict(reason="unstable_background")
        predicted = cv.transform(p[None, :, :], transform)[0]
        result["background_px"] = vec(np.median(predicted - p, axis=0) / scale)
        diff = q - predicted
    estimate = np.median(diff, axis=0)
    good = np.linalg.norm(diff - estimate, axis=1) <= max(0.85, 0.3 * np.linalg.norm(estimate))
    result["inliers"] = int(good.sum())
    if good.mean() < 0.65 or good.sum() < 5:
        return result | dict(reason="conflicting_vectors")
    velocity = np.median(diff[good], axis=0) / scale
    result.update(vector_px=vec(velocity), direction=direction(*velocity))
    if box is not None:
        # Follow the consensus in screen space, never move the region on an unclear pair.
        box[:2] += np.median((q - p)[good], axis=0)
    return result


def spans(indices, minimum, extension=0):
    output = []
    for n in indices:
        if not output or n != output[-1][1]:
            output.append([n, n + 1])
        else:
            output[-1][1] += 1
    return [[a, b + extension] for a, b in output if b - a + extension >= minimum]


def luma_jump(previous, current, frame):
    delta = current - previous
    if abs(delta) >= 35:
        return dict(frame=frame, luma_delta=round(delta, 2))
    return None


def flashes(info):
    """Sync needs only luminance, so avoid optical flow and per-pair reports."""
    events = []
    previous = None
    from contextlib import closing

    with closing(timestamps(info)) as clock, decode(info) as (images, _):
        initial = None
        for n, image in enumerate(images):
            t = next(clock, None)
            if n == 0:
                initial = t
            current = float(cv.cvtColor(image, cv.COLOR_BGR2GRAY).mean())
            if previous is not None and (event := luma_jump(previous, current, n)):
                if t is not None and initial is not None and t >= initial:
                    event["pts_ms"] = round((t - initial) * 1000, 3)
                events.append(event)
            previous = current
    if previous is None:
        raise ValueError("empty")
    return dict(luma_changes=events)


def measure(info, first, end, region, expect, freeze):
    pairs = []
    black = []
    static = []
    still = []
    flashes = []
    previous = None
    n = first - 1
    with decode(info, first, end) as (images, scale):
        box = np.array(region, dtype=float) * np.tile(scale, 2) if region else None
        for n, image in enumerate(images, first):
            gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
            if cv.countNonZero(cv.compare(gray, 12, cv.CMP_GT)) < gray.size * 0.005:
                black.append(n)
            if previous is not None:
                change = cv.mean(cv.absdiff(previous, gray))[0]
                if change <= 0.4:
                    static.append(n - 1)
                if event := luma_jump(float(previous.mean()), float(gray.mean()), n):
                    flashes.append(event)
                result = motion_pair(previous, gray, box, scale)
                if result["direction"] == "stationary":
                    still.append(n - 1)
                pairs.append(dict(frame=n - 1, change=round(change, 3), **result))
            previous = gray
    if not pairs or (end is not None and end != n + 1):
        raise ValueError("short")
    counts = Counter(r["direction"] for r in pairs)
    moving = counts.copy()
    for key in ("stationary", "unclear"):
        moving.pop(key, None)
    overall = "unclear"
    reason = None
    if len(pairs) - counts["unclear"] < len(pairs) * 0.6:
        reason = "insufficient_reliable_pairs"
    elif (
        moving
        and moving.most_common(1)[0][1] >= 0.65 * sum(moving.values())
        and sum(moving.values()) >= min(3, len(pairs))
    ):
        overall = moving.most_common(1)[0][0]
    elif counts["stationary"] >= 0.8 * len(pairs):
        overall = "stationary"
    else:
        reason = "no_dominant_direction"
    return dict(
        first=first,
        end=n + 1,
        source_fps=info["rate"],
        space="background_relative" if region else "screen",
        region=region,
        expected=expect,
        direction=overall,
        reason=reason,
        matches=None if not expect or overall == "unclear" else overall == expect,
        counts=dict(counts),
        freeze_frames=spans(static, freeze, 1),
        stationary_frames=spans(still, freeze, 1),
        black_frames=spans(black, 1),
        luma_changes=flashes,
        pairs=pairs,
    )


def timestamps(info):
    # Reopen the inherited file with an independent offset. Read one PTS at a time.
    args = [
        "ffprobe",
        "-v",
        "error",
        "-protocol_whitelist",
        "fd",
        "-select_streams",
        "V:0",
        "-show_entries",
        "frame=best_effort_timestamp_time",
        "-of",
        "default=nw=1:nk=1",
        "fd:",
    ]
    with (
        open(f"/proc/self/fd/{info['fd']}", "rb") as stream,
        subprocess.Popen(
            args, stdin=stream, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        ) as proc,
    ):
        try:
            for line in proc.stdout:
                try:
                    value = float(line.strip())
                except ValueError:
                    if line.strip() != "N/A":
                        continue
                    value = None
                yield value
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.terminate()


def dense(a, b):
    if min(a.shape) >= 16:
        alg = cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_MEDIUM)
        alg.setFinestScale(0)

        def flow(x, y):
            return alg.calc(x, y, None)
    else:

        def flow(x, y):
            return cv.calcOpticalFlowFarneback(x, y, None, 0.5, 3, 11, 5, 5, 1.2, 0)

    f = flow(a, b)
    rev = flow(b, a)
    h, w = a.shape
    y, x = np.mgrid[:h, :w].astype(np.float32)
    x += f[:, :, 0]
    y += f[:, :, 1]
    err = np.linalg.norm(f + cv.remap(rev, x, y, cv.INTER_LINEAR), axis=2)
    texture = cv.cornerMinEigenVal(a, 5) > 0.00006
    inside = (x >= 0) & (x <= w - 1) & (y >= 0) & (y <= h - 1)
    matching = cv.absdiff(a, cv.remap(b, x, y, cv.INTER_LINEAR)) < 40
    good = inside & texture & matching & (err <= 1.2)
    change = float(cv.absdiff(a, b).mean())
    event = None
    if abs(float(a.mean()) - float(b.mean())) >= 35:
        event = "flash_or_cut"
    elif change > 30 and good.mean() < 0.16:
        event = "possible_cut"
    return f, good, texture, event, change


def grid_rows(a, b, options, delta):
    x, y, w, h = options["crop"]
    cols, rows = options["grid"]
    flow, valid, texture, event, change = dense(a, b)
    yield dict(
        event=event,
        mean_change=round(change, 4),
        near_frozen=change <= 0.4,
        black=float((b >= 12).mean()) < 0.005,
    )
    edges = x + np.arange(cols + 1) * w // cols
    arrows = "→↘↓↙←↖↑↗"
    for r in range(rows):
        sl = slice(y + r * h // rows, y + (r + 1) * h // rows)
        # Work in row-sized blocks. A native pixel field never builds a full object matrix.
        maxw = (w + cols - 1) // cols
        xs = edges[:-1, None] + np.arange(maxw)
        include = xs < edges[1:, None]
        xs = xs.clip(max=a.shape[1] - 1)
        good = valid[sl, xs] & include
        support = good.sum(axis=(0, 2))
        area = include.sum(axis=1) * (sl.stop - sl.start)
        textured = (texture[sl, xs] & include).any(axis=(0, 2))
        values = flow[sl, xs].transpose(1, 0, 2, 3).reshape(cols, -1, 2).copy()
        values[~good.transpose(1, 0, 2).reshape(cols, -1)] = np.nan
        values[support == 0, 0] = 0
        med = np.nanmedian(values, axis=1)
        spread = np.sqrt(np.nanmean(np.sum((values - med[:, None, :]) ** 2, axis=2), axis=1))
        speed = np.linalg.norm(med, axis=1)
        symbols = np.rint(np.arctan2(med[:, 1], med[:, 0]) * 4 / np.pi).astype(int) % 8
        cells = []
        for j in range(cols):
            reason = event
            if reason is None:
                if not textured[j]:
                    reason = "texture"
                elif support[j] < area[j] * 0.25:
                    reason = "occlusion_or_mismatch"
                elif spread[j] > max(1.0, 0.65 * speed[j]):
                    reason = "disagreement"
            if reason:
                data = [None, None, None, None, "?"]
            else:
                size = float(speed[j])
                data = [round(float(t), 4) for t in med[j]] + [
                    round(size, 4),
                    round(size / delta, 3) if delta else None,
                    "·" if size < 0.25 else arrows[symbols[j]],
                ]
            cells.append(
                data
                + [
                    int(support[j]),
                    round(float(spread[j]), 4) if support[j] else None,
                    not reason,
                    reason,
                ]
            )
        yield cells


def fields(info, options):
    from fractions import Fraction

    first, end, mode = options["first"], options["end"], options["mode"]
    clock = timestamps(info)
    prevtime = None
    previous = None
    count = 0
    hold = 0

    def encode(data):
        return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))

    header = dict(
        source=options["source"],
        space="screen",
        units="source pixels",
        algorithm="DIS medium" if min(info["width"], info["height"]) >= 16 else "Farneback",
        opencv=cv.__version__,
        grid=options["grid"],
        crop=options["crop"],
        source_resolution=[info["width"], info["height"]],
        analysis_resolution=[info["width"], info["height"]],
        order="top to bottom, left to right",
        columns=[
            "dx_px",
            "dy_px",
            "px_per_frame",
            "px_per_second",
            "direction",
            "support",
            "spread_px",
            "valid",
            "reason",
        ],
    )
    if mode == "jsonl":
        print(encode(dict(type="header", **header)), flush=True)
    elif mode == "json":
        print(encode(header)[:-1] + ',"fields":[', end="")
    else:
        print(
            f"{header['source']} · grid {header['grid']} · crop {header['crop']} · → +x, ↓ +y, · stationary, ? unknown. Speed in px/pair: 0 <0.25, 1 <1, 2 <2, 3 <4, 4 <8, 5 <16, + >=16"
        )
    try:
        for _ in range(first):
            next(clock, None)
        with decode(info, first, end, native=True) as (images, _):
            for n, image in enumerate(images, first):
                b = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
                t = next(clock, None)
                if previous is not None:
                    dt = t - prevtime if t is not None and prevtime is not None else None
                    basis = "pts"
                    if dt is None:
                        basis = "nominal_fps" if info["rate"] else "unknown"
                        dt = 1 / float(Fraction(info["rate"])) if info["rate"] else None
                    elif dt <= 0:
                        basis = "unknown"
                        dt = None
                    rows = grid_rows(previous, b, options, dt)
                    meta = next(rows)
                    hold = hold + 1 if meta["near_frozen"] else 0
                    meta.update(
                        first=n - 1,
                        second=n,
                        timestamps=[prevtime, t],
                        delta_seconds=dt,
                        time_basis=basis,
                        freeze=hold + 1 >= options["freeze"],
                    )
                    if mode == "jsonl":
                        print(encode(dict(type="pair", **meta)))
                    elif mode == "json":
                        print(("," if count else "") + encode(meta)[:-1] + ',"rows":[', end="")
                    else:
                        print(
                            f"Frames {n - 1} → {n} · {dt} s ({basis}) · {meta['event'] or 'motion'}"
                        )
                    for i, cells in enumerate(rows):
                        if mode == "jsonl":
                            print(
                                encode(dict(type="row", first=n - 1, row=i, cells=cells)),
                                flush=True,
                            )
                        elif mode == "json":
                            print(("," if i else "") + encode(cells), end="")
                        else:
                            direction = "".join(cell[4] for cell in cells)
                            speeds = "".join(
                                "?"
                                if c[2] is None
                                else "012345+"[sum(c[2] >= k for k in (0.25, 1, 2, 4, 8, 16))]
                                for c in cells
                            )
                            print(direction, " ", speeds)
                    if mode == "json":
                        print("]}", end="")
                    count += 1
                previous = b
                prevtime = t
    finally:
        clock.close()
    if not count or end is not None and first + count + 1 != end:
        raise ValueError("short")
    if mode == "jsonl":
        print(encode(dict(type="end", pairs=count, complete=True)))
    if mode == "json":
        print('],"complete":true}')


if __name__ == "__main__":
    cv.setNumThreads(1)
    cv.setRNGSeed(0)
    cv.ocl.setUseOpenCL(False)
    request = json.load(sys.stdin)
    files = request["files"]
    try:
        if request["options"].get("grid"):
            fields(files[0], request["options"])
            sys.exit(0)
        if request["options"].get("flashes_only"):
            data = flashes(files[0])
        elif len(files) == 2:
            data = join(*files)
        else:
            data = measure(files[0], **request["options"])
    except ValueError, cv.error, OverflowError, OSError:
        sys.exit(1)
    print(json.dumps(dict(opencv=cv.__version__, **data), allow_nan=False))
