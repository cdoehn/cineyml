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
def decode(info, first=0, end=None):
    """FFmpeg owns decoding. No user-controlled path or filter is passed to OpenCV."""
    factor = min(1.0, 960 / max(info["width"], info["height"]))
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
    with decode(info) as (images, _):
        for n, image in enumerate(images):
            current = float(cv.cvtColor(image, cv.COLOR_BGR2GRAY).mean())
            if previous is not None and (event := luma_jump(previous, current, n)):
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


if __name__ == "__main__":
    cv.setNumThreads(1)
    cv.setRNGSeed(0)
    cv.ocl.setUseOpenCL(False)
    request = json.load(sys.stdin)
    files = request["files"]
    try:
        if request["options"].get("flashes_only"):
            data = flashes(files[0])
        elif len(files) == 2:
            data = join(*files)
        else:
            data = measure(files[0], **request["options"])
    except ValueError, cv.error, OverflowError, OSError:
        sys.exit(1)
    print(json.dumps(dict(opencv=cv.__version__, **data), allow_nan=False))
