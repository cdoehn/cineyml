"""Decode each requested presentation frame once, directly from the finished MP4."""

import base64
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from ..media import fingerprint
from ..project.data import Field, ProjectError
from ..project.paths import resolve
from .comparison import original
from .ffmpeg import _command
from .studies import save

MAX_BYTES = 96 * 1024**2


def selection(indices):
    # A balanced predicate avoids linear work on every decoded frame.
    if len(indices) == 1:
        return f"eq(n,{indices[0]})"
    mid = len(indices) // 2
    return f"if(lt(n,{indices[mid]}),{selection(indices[:mid])},{selection(indices[mid:])})"


def decode(path, folder, frames, size):
    expr = selection(frames)
    graph = folder / "selection"
    graph.write_text(
        f"select='{expr}',scale=w='min(iw,{size})':h='min(ih,{size})':force_original_aspect_ratio=decrease:reset_sar=1,setsar=1"
    )
    with path.open("rb", buffering=0) as stream:
        fd = stream.fileno()
        _command(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-xerror",
                "-protocol_whitelist",
                "fd",
                "-fd",
                str(fd),
                "-threads",
                "2",
                "-i",
                "fd:",
                "-map",
                "0:v:0",
                "-an",
                "-/filter:v",
                str(graph),
                "-fps_mode",
                "passthrough",
                "-frames:v",
                str(len(frames)),
                "-threads",
                "2",
                "-q:v",
                "2",
                "-start_number",
                "0",
                "-f",
                "image2",
                str(folder / "%05d.jpg"),
            ],
            fds=[fd],
        )
    graph.unlink()
    files = sorted(folder.glob("*.jpg"))
    if len(files) != len(frames):
        raise ProjectError("Incomplete coverage in the decoded video.")
    return zip(frames, files, strict=True)


def write_artifacts(args, inputs, result, folder):
    images = {}
    items = {}
    size = 0
    for i, (p, cut, view) in enumerate(inputs):
        path = p.root / view["files"][0]["path"]
        requests = {
            v["frame"]: v for row in result["samples"] if not (v := row["views"][i]).get("missing")
        }
        if not requests:
            continue
        originals = (
            {item.clip.shot.id: item for item in cut.placements} if cut and args.originals else {}
        )
        with TemporaryDirectory(dir=folder) as temp:
            for n, jpeg in decode(path, Path(temp), sorted(requests), args.size):
                ref = requests[n]
                key = ref["artifact"]
                name = f"{key}.jpg"
                raw = jpeg.read_bytes()
                size += len(raw)
                items[key] = dict(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
                if args.frames_dir:
                    os.rename(jpeg, folder / name)
                    items[key]["path"] = (Path(args.frames_dir) / name).as_posix()
                if args.html:
                    images[key] = base64.b64encode(raw).decode()
                    for index, active in enumerate(ref["active"]) if args.originals else ():
                        item = originals.get(active["occurrence"])
                        try:
                            if (
                                not item
                                or not item.clip.picture.path
                                or fingerprint(item.clip.picture.path)[1]
                                != item.clip.picture.sha256
                            ):
                                raise ProjectError("Original unavailable.")
                            src = original(item, n - item.first_frame, cut.fps)
                            if not src:
                                raise ProjectError("No matching source.")
                            src_id = f"{key}-original-{index}"
                            images[src_id] = src
                            items[key].setdefault("originals", {})[str(index)] = src_id
                            size += len(src)
                        except OSError, ProjectError:
                            result["diagnostics"].append(
                                dict(
                                    code="ORIGINAL_UNAVAILABLE",
                                    artifact=key,
                                    occurrence=active["occurrence"],
                                )
                            )
                if args.html and size > MAX_BYTES:
                    raise ProjectError(
                        "Review exceeds the 96 MiB image budget. Reduce --limit or --size."
                    )
        if fingerprint(path)[1] != view["files"][0]["sha256"]:
            raise ProjectError("Output changed while reading it.")
    result["artifacts"] = items
    return images


def export(args, inputs, result):
    project = inputs[0][0]
    base = project.output
    target = None
    if args.frames_dir:
        target = resolve(project.root, Field(args.frames_dir, "--frames-dir"))
        if (
            target != project.root / args.frames_dir
            or not target.is_relative_to(base)
            or target == base
            or os.path.lexists(target)
        ):
            raise ProjectError(
                "Choose a new frame directory under the output folder without links."
            )
    first = inputs[0][2]
    name = args.output or str(
        base.relative_to(project.root) / f"review-{first['cut']}-{first['kind']}.html"
    )
    if args.html and (
        os.path.lexists(project.root / name)
        or (target and (project.root / name).is_relative_to(target))
    ):
        raise ProjectError("Choose a new HTML file outside the selected frame folder.")
    project.check_git()
    base.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=base) as temp:
        folder = Path(temp)
        images = write_artifacts(args, inputs, result, folder)
        if args.html:
            result["html"] = name
            result["layout"] = args.layout
            result["guides"] = args.guides
            text = json.dumps(result, ensure_ascii=True, separators=(",", ":")).replace(
                "<", r"\u003c"
            )
            page = VIEWER.replace("%%MEDIA%%", json.dumps(images, separators=(",", ":"))).replace(
                "%%DATA%%", text
            )
            save(project, name, page)
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
            if resolve(project.root, Field(args.frames_dir, "--frames-dir")) != target:
                raise ProjectError("Target changed during export.")
            target.mkdir(mode=0o700)
            for f in folder.iterdir():
                os.link(f, target / f.name)


VIEWER = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>CineYML · Frame review</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;background:#0e131a;color:#ecf0f3;font:16px/1.45 system-ui;max-width:100rem;padding:1.2rem}header,nav,section{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap}
h1{font-size:.87rem;letter-spacing:.14em;text-transform:uppercase;color:#92e5cf}header{justify-content:space-between}
button,select{cursor:pointer;background:#243342;border:1px solid #42536a;border-radius:.42rem;color:inherit;padding:.6rem;font:inherit;min-height:44px}
button:focus-visible,select:focus-visible{outline:2px solid #a1dec7}button[aria-pressed=true]{color:#122624;background:#96e6c6}
nav{position:sticky;top:0;background:#0e131af5;padding:.6rem 0;z-index:3}
input{width:100%;accent-color:#83dec6;cursor:pointer}select{max-width:100%}#warn{color:#ffd196}
#board{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(23rem,100%),1fr));gap:1rem}
article{min-width:0;background:#151e29;border-radius:.6rem;padding:.8rem}h2{font-size:1.05rem;margin:.25rem 0 .6rem}p{overflow-wrap:anywhere}
.viewport{overflow:auto;max-height:76vh}figure{position:relative;width:fit-content;margin:auto}
img{display:block;width:auto;height:auto;max-width:100%;max-height:69vh;cursor:zoom-in}
i{border:1.5px dashed #9cfdd7;position:absolute;pointer-events:none}
.large figure{width:max-content}.large img{max-width:none;max-height:none;min-width:82vw;cursor:zoom-out}
.mobile #board{grid-template-columns:1fr}.mobile nav{position:static}
#tick{font:1.05rem monospace;color:#ade1fc}small{color:#b4c9d3}details{margin-top:.7rem}summary{cursor:pointer}
@media(max-width:680px){body{padding:.75rem}nav{position:static}#board{grid-template-columns:1fr}button{font-size:.9rem}}
</style>
<header><h1>CineYML / Frame review</h1><span id="tick"></span></header>
<div id="warn" role="status"></div>
<nav aria-label="Frame navigation"><button id="back">← Prev</button><button id="next">Next →</button><button id="prevShot">↑ Shot</button><button id="nextShot">Shot ↓</button><button id="guides">Guides</button><button id="zoom">Zoom</button><button id="stack">Stack</button></nav>
<section><select id="jump" aria-label="Sample"></select><input id="seek" aria-label="Position" type="range" min="0"></section>
<p id="why"></p><main id="board"></main>
<p><small>← → samples · ↑ ↓ same position in adjacent shot · tap an image to zoom · swipe to step · green outlines show source crop or safe margins. File integrity and artistic approval are separate.</small></p>
<script type="application/json" id="plan">%%DATA%%</script>
<script>
"use strict";
const data=JSON.parse(document.getElementById("plan").textContent), images=%%MEDIA%%;
const el=id=>document.getElementById(id), samples=data.samples, shots=data.outputs[0].shots;
let pos=0, guides=data.guides, large=false, stack=data.layout==="mobile", touch;
function make(parent,tag,text){const node=document.createElement(tag); if(text!=null)node.textContent=text;parent.append(node);return node}
function why(r){return [r.occurrence,r.name||r.kind,r.offset==null?"":(r.offset>=0?"+":"")+r.offset].filter(Boolean).join(" ")}
function picture(parent,key,label,rect){
 const wrap=make(parent,"div");wrap.className="viewport";const f=make(wrap,"figure"),im=make(f,"img");
 im.src="data:image/jpeg;base64,"+images[key]; im.alt=label; im.onclick=()=>el("zoom").click();
 if(rect){const box=make(f,"i");["left","top","width","height"].forEach((k,i)=>box.style[k]=(100*rect[i])+"%")}
}
function show(index){
 pos=Math.min(samples.length-1,Math.max(0,index));const row=samples[pos];
 el("seek").value=pos;el("jump").selectedIndex=pos;el("tick").textContent=(pos+1)+" / "+samples.length+"   "+row.timecode;
 document.body.classList.toggle("mobile",stack);document.body.classList.toggle("large",large);
 Object.entries({guides,zoom:large,stack}).forEach(([id,on])=>el(id).setAttribute("aria-pressed",on));
 el("why").textContent=row.reasons.map(why).join("   ·   ");const b=el("board");b.replaceChildren();
 row.views.forEach((v,i)=>{
 const o=data.outputs[i],card=make(b,"article");make(card,"h2",o.cut+" / "+(o.variant||"base")+" · "+o.edit);
 if(v.missing){make(card,"p","Missing coverage");return}
 const a=o.safe_area, x=a.left||0, y=a.top||0;
 picture(card,v.artifact,o.kind,guides?[x,y,1-x-(a.right||0),1-y-(a.bottom||0)]:null);
 make(card,"p",v.timecode+" · #"+v.frame+" · "+o.fps+" fps · Δ "+v.delta+" s");
 v.active.forEach((s,j)=>{
 const label=[s.scene,s.shot,s.occurrence,s.source.media,s.source.asset,s.source.candidate].filter(Boolean).join(" / ");
 make(card,"p",label);const ref=(data.artifacts[v.artifact].originals||{})[j];
 if(ref){const details=make(card,"details");make(details,"summary","Full source");picture(details,ref,label,s.crop)}
 });make(card,"small",o.files[0].path);
 });
}
function step(n){
 const row=samples[pos],base=row.reasons.find(r=>["first","middle","last"].includes(r.kind))||row.reasons[0];
 const id=base.occurrence||row.views[0].active[0]?.occurrence;
 for(let i=shots.findIndex(s=>s.occurrence===id)+n;i>=0&&i<shots.length;i+=n){
 const matches=r=>r.occurrence===shots[i].occurrence;
 let k=samples.findIndex(s=>s.reasons.some(r=>matches(r)&&r.kind===base.kind&&r.offset===base.offset));
 if(k<0)k=samples.findIndex(s=>s.views[0].active.some(matches));if(k>=0&&k!==pos)return show(k)
 }}
el("warn").textContent=data.diagnostics.map(d=>d.code+(d.count?" "+d.count:"")).join(" · ");
el("seek").max=samples.length-1;el("seek").oninput=e=>show(+e.target.value);
samples.forEach((s,i)=>make(el("jump"),"option",s.timecode+" · "+s.reasons.map(why).join(" / ")).value=i);
el("jump").onchange=e=>show(+e.target.value);
el("back").onclick=()=>show(pos-1);el("next").onclick=()=>show(pos+1);
el("prevShot").onclick=()=>step(-1);el("nextShot").onclick=()=>step(1);
el("guides").onclick=()=>{guides=!guides;show(pos)};el("zoom").onclick=()=>{large=!large;show(pos)};el("stack").onclick=()=>{stack=!stack;show(pos)};
document.addEventListener("keydown",e=>{if(["INPUT","SELECT"].includes(e.target.tagName))return;const actions={ArrowLeft:"back",ArrowRight:"next",ArrowUp:"prevShot",ArrowDown:"nextShot"};if(actions[e.key]){e.preventDefault();el(actions[e.key]).click()}});
el("board").addEventListener("touchstart",e=>touch=e.touches[0].clientX,{passive:true});
el("board").addEventListener("touchend",e=>{const dx=e.changedTouches[0].clientX-touch;if(!large&&Math.abs(dx)>55)show(pos+(dx<0?1:-1))},{passive:true});
show(0);
</script></html>"""
