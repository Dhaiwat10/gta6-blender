"""Build-up film: reduce construction / light-pass EXRs to the scene-linear stage images each frame needs.
Blender 5.3 headless, CPU compositor + OIDN, Linux or macOS. Compositor only: no Render Layers node,
so no engine renders anything.

    blender -b --factory-startup --python scripts/film_buildup_reduce.py -- \
        [--assemble renders/film/assemble_exr] [--passes renders/film/passes_exr] \
        --out renders/film/buildup_exr [--shots S04] [--frames 418-441] [--force] [--no-denoise-clay] \
        [--denoise-device CPU|GPU] (default CPU; GPU only when no render needs the cards)
        [--part K/N]          (run N processes with K = 1..N: each takes every N-th frame; OIDN does not
                               scale with threads, processes do)
    blender -b --factory-startup --python scripts/film_buildup_reduce.py -- \
        --still renders/exr/CAM_F_Beach_day.exr --out DIR [--stages 1-6]

Output: one small EXR per frame and stage, <out>/<SHOT>_<FFFF>_s<k>.exr (RGBA half, DWAA, scene-linear,
scene units: grade it with the shot's exposure). NO backdrop is baked in: colour is premultiplied by the
geometry coverage and alpha = coverage (Normal length); the cut adds the backdrop (rgb + bg * (1 - alpha)),
so it can still be tuned after the host is gone. Which stages a frame needs comes from the plan
(scripts/film_buildup_plan.py frame_info): construction frames give stage 1 (clay), light-pass frames
give stages 2-6; mid-wipe frames give two. Still mode: <out>/<still>_s<k>.exr for every stage asked.

Stage maths: film.buildup_stages (same formulas as the stills breakdown, film.build_breakdown):
  1 clay = AO x sky light from the world normal, background (no geometry: |Normal| ~ 0) flat pale grey
    (film.CLAY_SKY, constant through the construction); OIDN with the normal guide (low-sample AO)
  2 diffuse colour   3 direct diffuse + emission   4 + diffuse bounce   5 + reflections   6 + water
  3-6 OIDN-denoised cumulative sums with the albedo + normal guides (prefilter Accurate).
Stage 1/2 are scaled by 2^-exposure so the view exposure brings them back (as in the stills).
Exposure: from the input EXR's film note (film:...exposure=..), read from the raw header; --exposure overrides.

Resumable: a stage file newer than its input is skipped (unless --force); inputs younger than 5 s are
left for the next run (still arriving). Files are written to a temporary folder and renamed.
"""
import glob
import json
import os
import re
import shutil
import sys
import time
import traceback

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS)
try:
    import common  # noqa: F401  (machine-wide Blender slot on the Mac; harmless elsewhere)
    _HAVE_COMMON = True
except Exception as _e:
    print("[reduce] common not loaded (%s): running without the slot" % _e, flush=True)
    _HAVE_COMMON = False
import bpy  # noqa: E402

import film  # noqa: E402
import film_buildup_plan as plan  # noqa: E402

ARGV = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
NAME_RE = re.compile(r"^(S\d\d)_(\d{4})\.exr$")


def arg(name, default=None):
    return ARGV[ARGV.index(name) + 1] if name in ARGV else default


def rng(text, lo=1, hi=99999):
    out = set()
    for part in (text or "").split(","):
        if part:
            a, _, b = part.partition("-")
            out.update(range(int(a), int(b or a) + 1))
    return sorted(x for x in out if lo <= x <= hi)


def film_note(path):
    with open(path, "rb") as f:
        head = f.read(1 << 20)
    m = re.search(rb"film:([^\x00]{0,300})", head)
    meta = {}
    if m:
        for kv in m.group(1).decode("latin-1").split(";"):
            if "=" in kv:
                k, v = kv.split("=", 1)
                meta[k.strip()] = v.strip()
    return meta


def exr_size(path):
    """dataWindow of part 0 from the raw header (no image load)."""
    with open(path, "rb") as f:
        head = f.read(1 << 16)
    i = head.find(b"dataWindow\x00box2i\x00")
    if i < 0:
        return None
    import struct
    x0, y0, x1, y1 = struct.unpack("<4i", head[i + 21:i + 37])
    return x1 - x0 + 1, y1 - y0 + 1


class Reducer:
    def __init__(self):
        if _HAVE_COMMON and hasattr(common, "reset_scene"):
            common.reset_scene()
        else:
            bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        r = scene.render
        film._set_enum(r, "engine", "BLENDER_WORKBENCH")
        dd = (arg("--denoise-device") or "CPU").upper()    # GPU: OIDN on CUDA/HIP/Metal when the GPUs are free
        for prop, val in (("compositor_device", "CPU"), ("compositor_precision", "FULL"),
                          ("compositor_denoise_device", dd)):
            film._set_enum(r, prop, val)
        r.use_compositing = True
        r.use_sequencer = False
        r.use_stamp = False
        r.resolution_percentage = 100
        cam = bpy.data.objects.new("RD_Cam", bpy.data.cameras.new("RD_Cam"))
        scene.collection.objects.link(cam)
        scene.camera = cam
        self.scene = scene
        self.img = None

    def run(self, exr, stages, outs, exposure=None, denoise_clay=True, frame=1, water_gain=1.0):
        """Write stage k of `exr` to outs[k] for k in stages. Returns seconds."""
        t0 = time.time()
        sc = self.scene
        size = exr_size(exr)
        if size:
            sc.render.resolution_x, sc.render.resolution_y = size
        meta = film_note(exr)
        e = float(exposure if exposure is not None else meta.get("exposure", 0.0))
        nt = film._scene_tree(sc, "CMP_Reduce")
        if self.img is None:
            self.img = film.load_exr(exr)
        else:
            self.img.filepath = exr
            self.img.reload()
        src = nt.nodes.new("CompositorNodeImage")
        src.image = self.img
        src.name = src.label = "Source"
        socks = film.buildup_stages(nt, src, e, list(stages), denoise_clay=denoise_clay, alpha=True,
                                    water_gain=water_gain)
        fo = nt.nodes.new("CompositorNodeOutputFile")
        f = fo.format
        f.media_type = "IMAGE"
        f.file_format = "OPEN_EXR"
        f.color_depth = "16"
        film._set_enum(f, "exr_codec", "DWAA")
        film._set_enum(f, "color_mode", "RGBA")
        fo.file_name = ""
        for k in stages:
            fo.file_output_items.new("RGBA", "s%d_" % k)
            nt.links.new(socks[k], fo.inputs["s%d_" % k])
        gout = nt.nodes.new("NodeGroupOutput")
        nt.links.new(socks[stages[0]], gout.inputs[0])
        tmp = os.path.join(os.path.dirname(outs[stages[0]]), ".rd_tmp_%d" % os.getpid())
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        fo.directory = tmp + "/"
        sc.frame_current = int(frame)
        bpy.ops.render.render(write_still=False)
        for k in stages:
            got = glob.glob(os.path.join(tmp, "s%d_*.exr" % k))
            if not got:
                raise RuntimeError("compositor wrote no stage %d for %s" % (k, exr))
            os.replace(got[0], outs[k])
        shutil.rmtree(tmp, ignore_errors=True)
        return time.time() - t0, e


def main():
    out = os.path.abspath(arg("--out", "renders/film/buildup_exr"))
    os.makedirs(out, exist_ok=True)
    exposure = arg("--exposure")
    force = "--force" in ARGV
    dclay = "--no-denoise-clay" not in ARGV
    rd = Reducer()
    t_all = time.time()
    if arg("--still"):
        still = os.path.abspath(arg("--still"))
        base = os.path.splitext(os.path.basename(still))[0]
        stages = rng(arg("--stages", "1-6"), 1, 6)
        outs = {k: os.path.join(out, "%s_s%d.exr" % (base, k)) for k in stages}
        dt, e = rd.run(still, stages, outs, exposure, dclay)
        print(json.dumps(dict(event="still", stages=stages, exposure=e, seconds=round(dt, 2))), flush=True)
        return
    shots = set(filter(None, (arg("--shots") or "").split(",")))
    frames = set(rng(arg("--frames"))) if arg("--frames") else None
    sched = plan.schedule()
    jobs = []
    for kind, key in (("assemble", "assemble_stages"), ("passes", "pass_stages")):
        d = arg("--" + kind)
        if not d:
            continue
        d = os.path.abspath(d)
        for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            m = NAME_RE.match(fn)
            if not m or (shots and m.group(1) not in shots):
                continue
            fr = int(m.group(2))
            if frames is not None and fr not in frames:
                continue
            info = plan.frame_info(fr, sched)
            st = info[key]
            if arg("--stages"):            # testing: force these stages (of this input kind) on every frame
                allowed = plan.ASSEMBLE_STAGES if kind == "assemble" else plan.PASS_STAGES
                st = [k for k in rng(arg("--stages"), 1, 6) if k in allowed]
            if info["shot"] != m.group(1) or not st:
                continue
            src = os.path.join(d, fn)
            if time.time() - os.path.getmtime(src) < 5:
                continue
            jobs.append((kind, fr, src, st))
    if arg("--part"):                     # k/n: this process takes every n-th candidate (run n in parallel);
        k, n = (int(v) for v in arg("--part").split("/"))   # split BEFORE the up-to-date test, so parts
        jobs = jobs[k - 1::n]                               # started late do not lose their share
    todo_jobs = []
    for kind, fr, src, st in jobs:
        outs = {k: os.path.join(out, "%s_%04d_s%d.exr" % (os.path.basename(src)[:3], fr, k)) for k in st}
        todo = [k for k in st if force or not os.path.exists(outs[k])
                or os.path.getmtime(outs[k]) < os.path.getmtime(src)]
        if todo:
            todo_jobs.append((kind, fr, src, todo, outs))
    jobs = todo_jobs
    print(json.dumps(dict(event="plan", jobs=len(jobs), stage_files=sum(len(j[3]) for j in jobs), into=out)), flush=True)
    n_err = 0
    for kind, fr, src, st, outs in jobs:
        try:
            wg = plan.water_clay_gain(os.path.basename(src)[:3])
            dt, e = rd.run(src, st, outs, exposure, dclay, frame=fr, water_gain=wg)
            print(json.dumps(dict(event="frame", kind=kind, file=os.path.basename(src), stages=st,
                                  exposure=e, water_gain=round(wg, 3), seconds=round(dt, 2))), flush=True)
        except Exception as ex:
            n_err += 1
            print(json.dumps(dict(event="error", kind=kind, file=os.path.basename(src), error=repr(ex))), flush=True)
            traceback.print_exc()
    print(json.dumps(dict(event="done", jobs=len(jobs), errors=n_err, seconds=round(time.time() - t_all, 1))), flush=True)


try:
    main()
    sys.stdout.flush()
    os._exit(0)
except Exception:
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
