"""Compile trusted numbers to FFmpeg perspective expressions, independent of clip length."""

from ..homography import UNIT


def _curve(plane, component, fps, first):
    # FFmpeg 8 perspective counts the first output as on=1, regardless of PTS.
    values = [key[component] for key in plane.keys]
    if min(values) == max(values):
        return str(values[0])
    frames = [float(t * fps - first + 1) for t in plane.times]

    def segment(lo, hi):
        if hi - lo == 1:
            a, b = values[lo], values[hi]
            if a == b:
                return str(a)
            dt = float((plane.times[hi] - plane.times[lo]) * fps)
            return f"({a}+({b - a})*clip((on-({frames[lo]}))/{dt},0,1))"
        mid = (lo + hi) // 2
        return f"if(lt(on,{frames[mid]}),{segment(lo, mid)},{segment(mid, hi)})"

    return segment(0, len(values) - 1)


def _pin(u, v, axis):
    # Registers 0..7 contain TL, TR, BR, BL as x/y pairs. Use the same
    # signed areas as the numeric solver to extrapolate the sampling border.
    def area(i):
        a, b, c = (2 * ((i + j) % 4) for j in range(3))
        return (
            f"((ld({b})-ld({a}))*(ld({c + 1})-ld({a + 1}))"
            f"-(ld({b + 1})-ld({a + 1}))*(ld({c})-ld({a})))"
        )

    weights = [f"({a})*{area(i)}" for a, i in ((1 - u - v, 1), (u, 2), (v, 0))]
    terms = [f"{w}*ld({i + axis})" for w, i in zip(weights, (0, 2, 6), strict=True)]
    return f"({'+'.join(terms)})/({'+'.join(weights)})"


def _pose(u, v, axis, aspect):
    # Registers follow POSE, then pivot x and y. Store intermediate values
    # back into the retired scale, pitch and yaw registers.
    return (
        f"st(9,({u}-ld(7))*ld(2));st(2,({v}-ld(8))*ld(2)/{aspect});"
        "st(3,ld(3)*PI/180);st(4,ld(4)*PI/180);st(5,ld(5)*PI/180);"
        "st(6,ld(6)/(ld(6)+ld(9)*sin(ld(4))+ld(2)*sin(ld(3))*cos(ld(4))));"
        "st(4,ld(9)*cos(ld(4))-ld(2)*sin(ld(3))*sin(ld(4)));"
        "st(3,ld(2)*cos(ld(3)));"
        + (
            "ld(7)+ld(0)+ld(6)*(ld(4)*cos(ld(5))-ld(3)*sin(ld(5)))"
            if axis == 0
            else f"ld(8)+ld(1)+{aspect}*ld(6)*(ld(4)*sin(ld(5))+ld(3)*cos(ld(5)))"
        )
    )


def _filter(plane, fps, first):
    w, h = plane.width, plane.height
    moving = len(plane.times) > 1
    options = ["sense=destination", "interpolation=linear", "eval=frame" if moving else "eval=init"]
    if moving:
        registers = "".join(
            f"st({i},{_curve(plane, i, fps, first)});" for i in range(len(plane.keys[0]))
        )
    else:
        matrix = plane.at(plane.times[0])
    # A one-pixel transparent guard stops FFmpeg extending the nearest
    # edge over the canvas. Perspective uses [0,W] rather than pixel edges.
    for i, (x, y) in enumerate((UNIT[0], UNIT[1], UNIT[3], UNIT[2])):
        u = x + (2 * x - 0.5) / w
        v = y + (2 * y - 0.5) / h
        for axis, size in enumerate((w, h)):
            if not moving:
                expr = str(matrix.map(u, v)[axis] * size + 0.5)
            else:
                value = _pin(u, v, axis) if plane.mode == "corners" else _pose(u, v, axis, w / h)
                expr = f"{registers}0.5+{size}*({value})"
            options.append(f"{'xy'[axis]}{i}='{expr}'")
    return "perspective=" + ":".join(options)


def warp(graph, video, plane, first, count, label):
    if len(plane.times) > 1:
        graph.planes.append((plane, first, count))
    return graph.chain(
        video,
        [
            "format=yuva444p",
            "premultiply=inplace=1",
            "pad=iw+2:ih+2:1:1:color=black@0",
            _filter(plane, graph.cut.fps, first),
            f"crop={plane.width}:{plane.height}:1:1:exact=1",
            "unpremultiply=inplace=1",
            "setsar=1",
        ],
        label,
    )
