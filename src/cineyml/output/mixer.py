"""Alle Ausspielungen aus denselben bearbeiteten Signalen ableiten."""

from collections import defaultdict

from ..project.data import ProjectError
from ..sound import mix
from ..tracks import GROUPS
from .audio import _track


def curve(values, default):
    if not values:
        return str(default)
    result = str(values[-1][1])
    for (a, v), (b, w) in reversed(list(zip(values, values[1:]))):
        result = f"if(lt(t,{b}),{v}+({w}-{v})*max(0,t-{a})/({b}-{a}),{result})"
    return result


def compressor(fx):
    return f"sidechaincompress=threshold={fx['threshold']}:ratio={fx['ratio']}:attack={fx['attack_ms']}:release={fx['release_ms']}:detection=peak"


def effect(fx):
    if fx["type"] == "equalizer":
        return f"equalizer=f={fx['hz']}:t=q:w={fx['q']}:g={fx['gain_db']}"
    times = [1] if fx["type"] == "echo" else [1, 1.31, 1.78, 2.4, 3.8, 5.1, 7.3, 9.3]
    delays = "|".join(str(fx["delay_ms"] * k) for k in times)
    decays = "|".join(str(fx["decay"] / k) for k in times)
    return f"aecho=1:1:{delays}:{decays}"


class Mixer:
    def __init__(self, graph):
        self.graph = graph
        self.cut = graph.cut
        self.window = graph.window
        self.groups = {}
        self.settings = {}
        self.counter = 0

    def name(self):
        self.counter += 1
        return f"mix{self.counter}"

    def op(self, s, *ops):
        return self.graph.chain(s, ops, self.name())

    def split(self, s, n):
        if n == 1:
            return [s]
        outputs = [f"[{self.name()}]" for _ in range(n)]
        self.graph.filters.add("asplit" if n else "anullsink")
        self.graph.graph.append(s + (f"asplit={n}" + "".join(outputs) if n else "anullsink"))
        return outputs

    def pad(self, s):
        return self.op(
            s,
            f"apad=whole_len={self.cut.samples}",
            f"atrim=end_sample={self.cut.samples}",
            "asetpts=N/SR/TB",
            "aformat=sample_fmts=fltp:channel_layouts=stereo",
        )

    def combine(self, signals):
        if not signals:
            return self.pad(
                self.op(
                    "",
                    f"anullsrc=r={self.cut.audio_fps}:cl=stereo",
                    f"atrim=end_sample={self.cut.samples}",
                )
            )
        if len(signals) == 1:
            return signals[0]
        return self.op(
            "".join(signals),
            f"amix=inputs={len(signals)}:duration=first:normalize=0:dropout_transition=0",
        )

    def apply(self, streams, settings):
        if "volume" in settings or "pan" in settings:
            gain = curve(settings.get("volume"), 1)
            p = curve(settings.get("pan"), 0)
            stereo = f"aeval=exprs='val(0)*({gain})*(1-max(0,{p}))|val(1)*({gain})*(1+min(0,{p}))':c=stereo"
            streams = [self.op(s, stereo) for s in streams]
        for fx in settings.get("effects", []):
            if not fx["enabled"]:
                continue
            if fx["type"] != "compressor" and "id" in fx:
                from .effects import sound

                streams = [sound(self, s, fx) for s in streams]
            elif fx["type"] == "compressor":
                # Derselbe Detektor steuert alle Einzeldateien der Gruppe.
                from .effects import wet

                amount = fx.get("mix", 1)
                if amount != 1:
                    splits = [self.split(s, 2) for s in streams]
                    streams = [a for a, _ in splits]
                pairs = [self.split(s, 2) for s in streams]
                key = self.combine([b for a, b in pairs])
                streams = self.keyed([a for a, b in pairs], key, fx)
                if amount != 1:
                    streams = [
                        wet(self, dry, s, amount)
                        for (_, dry), s in zip(splits, streams, strict=True)
                    ]
            else:
                streams = [
                    self.pad(self.op(s, "aformat=sample_fmts=dblp", effect(fx))) for s in streams
                ]
        return streams

    def keyed(self, streams, control, settings):
        return [
            self.op(s + k, compressor(settings))
            for s, k in zip(streams, self.split(control, len(streams)), strict=True)
        ]

    def signals(self):
        signal = {}
        for i, bus in enumerate(mix(self.cut)):
            for j, track in enumerate(bus.tracks):
                name = f"shot-{i + 1}-{j + 1}"
                self.groups[name] = track.group
                self.settings[name] = {}
                s = self.pad(_track(self.graph, track, self.name()))
                for kind, start, stop in bus.fades:
                    s = self.op(s, f"afade=t={kind}:ss={start}:ns={stop - start}")
                signal[name] = s
        for lane in self.cut.layout.audio:
            self.groups[lane.name] = lane.group
            self.settings[lane.name] = lane.mix
            pieces = [
                self.apply([self.pad(_track(self.graph, t, self.name()))], {"effects": t.effects})[
                    0
                ]
                for t in lane.tracks
            ]
            signal[lane.name] = self.apply([self.combine(pieces)], lane.mix)[0]
        groups = self.cut.layout.groups
        dialogue = [k for k in signal if self.groups[k] == "dialogue"]
        music = [k for k in signal if self.groups[k] == "music"]

        def group(names, key):
            if names:
                result = self.apply([signal[k] for k in names], groups.get(key, {}))
                signal.update(zip(names, result, strict=True))

        for kind in GROUPS:
            if kind != "music":
                group([k for k in signal if self.groups[k] == kind], kind)
        controls = [k for k in music if "duck" in self.settings[k]]
        duck = groups.get("music", {}).get("duck")
        if controls or (duck and music):
            triggers = []
            for name in dialogue:
                signal[name], key = self.split(signal[name], 2)
                triggers.append(key)
            keys = self.split(self.combine(triggers), len(controls) + int(bool(duck and music)))
            for name in controls:
                signal[name] = self.keyed([signal[name]], keys.pop(), self.settings[name]["duck"])[
                    0
                ]
        group(music, "music")
        if duck and music:
            result = self.keyed([signal[k] for k in music], keys.pop(), duck)
            signal.update(zip(music, result, strict=True))
        return signal

    def output(self, export=False):
        signals = self.signals()
        solo, mute = self.graph.solo, self.graph.mute
        unknown = (solo | mute) - set(GROUPS) - signals.keys()
        if unknown:
            raise ProjectError(f"Unknown track or group “{sorted(unknown)[0]}”.")
        buses = defaultdict(list)
        buses["mix"] = []
        if export:
            for k in ["me", *("group-" + g for g in GROUPS)]:
                buses[k] = []
        for name, s in signals.items():
            group = self.groups[name]
            selection = {name, group}
            targets = []
            if export:
                targets = ["mix", "group-" + group, "track-" + name]
                if group != "dialogue":
                    targets.append("me")
            elif not mute & selection and (not solo or solo & selection):
                targets = ["mix"]
            for key, signal in zip(targets, self.split(s, len(targets)), strict=True):
                buses[key].append(signal)
        labels = {}
        for key, signals in buses.items():
            bus = self.combine(signals)
            if key == "mix" and self.cut.layout.master:
                if export:
                    bus, raw = self.split(bus, 2)
                    labels["premaster"] = raw
                bus = self.apply([bus], self.cut.layout.master)[0]
            labels[key] = self.graph.chain(
                bus,
                [
                    f"atrim=start_sample={self.window.first_sample}:end_sample={self.window.end_sample}",
                    "asetpts=N/SR/TB",
                ],
                self.name() if export else "audio",
            )
        return labels
