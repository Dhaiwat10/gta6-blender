"""Render the 60 s film "one day on Little Heron Key" (headless, resumable).

    Blender -b --factory-startup --python scripts/render_film.py -- \
        --shots S01,S02|all  [--frames A-B]  [--res 1920x1080]  [--samples 192]  [--out renders/film/exr]
        [--chunk i/n]  [--threshold 0.015]  [--device GPU|CPU|...]  [--gpu-index N]
        [--png] [--pick 0,25,50,75,100] [--step 2] [--sheet DIR] [--check] [--no-blur]

Paths are relative to the project root (the folder holding scripts/ and scene/). Opens
scene/keys_scene.blend, never saves it.

Frames are FILM frames 1..1440 (scripts/film_shots.py has the shot table). Output, one file per
frame, named by shot + film frame: <out>/S01_0001.exr. Existing non-empty files are skipped, so a
killed run just restarts; every frame is written to a temporary name and renamed when complete.

  --shots    comma list of shot names or 'all' (default all)
  --frames   film frame range A-B, or several: A-B,C-D,E (intersected with the shots), default all;
             'buildup-passes' / 'buildup-assemble' = per shot the pass_range / assemble_range of
             scripts/film_buildup_plan.py schedule() (light-pass frames / construction frames)
  --chunk    i/n: only frames with (frame - 1) % n == i - 1 (i = 1..n), to split one job over n machines
  --res      WxH (default 1920x1080);  --samples N (default 128)
  --adaptive-threshold T (alias --threshold): default 0.02, or 0.01 with --passes
  --blur / --no-blur   Cycles motion blur (shutter 0.5) on (default FINAL['motion_blur']) / off; with it off the
             EXR also carries Vector + Depth so blur can be added in post
  --log      text log, one line per frame: time, file, seconds, running average, frames left, ETA
  --device / --gpu-index   passed to render_device.configure(scene, device=..., gpu_index=...);
             without scripts/render_device.py the Metal path (common.enable_gpu, KEYS_GPU=1) is used
  --png      graded PNG previews instead of EXR (film.build_film in the compositor, per-frame grain)
  --pick     percent positions inside each shot instead of every frame (storyboard)
  --step     every k-th frame of each shot (animatic)
  --sheet    DIR: after rendering, one contact sheet per shot DIR/<shot>.png from the picked PNGs
  --metalrt off|on|auto, --kernel-opt off|intersect|full   Metal kernel preferences (this process only)
  --no-reload  keep one scene + render session for all shots (default: reopen the scene file per shot
             and every --reload-every N frames, default 48; frames are deterministic, so this changes nothing
             in the image, it only bounds how long one Cycles persistent-data session lives)
  --passes breakdown   EXR frames that also carry the stills-breakdown passes (BREAKDOWN_PASSES_* below, same
             layer/pass names as renders/exr/*.exr), default --out renders/film/passes_exr, 128 spp, threshold 0.01
  --passes clay        construction frames: Normal, AO, Denoising Normal/Depth only (CLAY_* below), no light
             bounces, haze hidden; default --out renders/film/assemble_exr, 32 spp
  --persistent on|off   override Cycles persistent data (default on; off with --assemble)
  --assemble with --passes clay: film_assemble.install(scene, shot, f0, f1) after every scene (re)load, with
             f0/f1 from film_buildup_plan.schedule()
  --check    print the path checks (ray-cast clearance, under-way boat/wake rule) per shot, render nothing

EXR content (what film_post.py needs, nothing else): Combined + Environment passes, multilayer, half
float, DWAA, RGBA. Header: film note "film:time=..;exposure=..;look=..;shot=S01;frame=17;fps=24"
(film.parse_note reads it; the frame lets film_post seed grain per frame), plus Blender's Frame,
Camera, Memory and RenderTime stamps. Grade afterwards:
    Blender -b --factory-startup --python scripts/film_post.py -- --exr renders/film/exr --out renders/film/png
Per shot, film_shots.SHOTS[i]['post'] lists --set overrides for the grade (e.g. S11 exposure_trim=0.3).

Settings per frame: Cycles, motion blur shutter 0.5, adaptive sampling, OIDN, animated seed,
persistent data, water_anim (fps 24, speed 1) installed in this session only.
"""
import json
import os
import re
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402  (machine-wide Blender slot)

import bpy  # noqa: E402

import film_shots as F  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

# final film settings (coordinator decision): 1920x1080, 24 fps, 128 spp, adaptive 0.02, OIDN, persistent data
FINAL = dict(res="1920x1080", samples=128, threshold=0.02, motion_blur=True)

# --passes breakdown (build-up film): the render passes the stills breakdown uses (film.enable_passes, as set
# by scripts/render_shot.py --exr), trimmed to what the build-up film reads (film agent's contract, 2026-12-02).
# Same part names as renders/exr/*.exr: "ViewLayer.<name>.<chan>". Trim here: drop an entry and that pass is
# no longer rendered or written (Combined is always written).
# After each frame the EXR is rewritten (finish_passes_exr): Blender's 32-bit data parts become half float ZIP
# (as film_exr.compact_exr does for the stills), the parts in BREAKDOWN_DROP_PARTS are removed, and every
# other part (Combined and the colour passes, half DWAA) is copied through without re-encoding.
BREAKDOWN_PASSES_VL = [            # bpy view_layer.<attr>  -> EXR part 'ViewLayer.<name>'
    "use_pass_combined",           # Combined (RGBA)
    "use_pass_normal",             # Normal (XYZ, data: half ZIP)
    "use_pass_ambient_occlusion",  # Ambient Occlusion
    "use_pass_emit",               # Emission
    "use_pass_diffuse_direct",     # Diffuse Direct
    "use_pass_diffuse_indirect",   # Diffuse Indirect
    "use_pass_diffuse_color",      # Diffuse Color
    "use_pass_glossy_direct",      # Glossy Direct
    "use_pass_glossy_indirect",    # Glossy Indirect
    "use_pass_glossy_color",       # Glossy Color
    "use_pass_transmission_direct",    # Transmission Direct
    "use_pass_transmission_indirect",  # Transmission Indirect
    "use_pass_transmission_color",     # Transmission Color
]                                  # not read by the build-up film, so off: use_pass_z (Depth), use_pass_environment
BREAKDOWN_PASSES_CYCLES = [        # bpy view_layer.cycles.<attr>
    "denoising_store_passes",      # Denoising Albedo, Denoising Normal (data), Denoising Depth (data), plus
]                                  # Noisy Image, Denoising Specular Albedo, Denoising Roughness (dropped below)
                                   # not read, so off: use_pass_volume_direct, use_pass_volume_indirect
BREAKDOWN_DROP_PARTS = ["Noisy Image", "Denoising Specular Albedo", "Denoising Roughness"]
# --passes clay (construction frames of the build-up film, shown only as grey clay from data passes)
CLAY_PASSES_VL = [
    "use_pass_combined",           # Combined (always written by Cycles)
    "use_pass_normal",             # Normal (data: half ZIP)
    "use_pass_ambient_occlusion",  # Ambient Occlusion
]
CLAY_PASSES_CYCLES = [
    "denoising_store_passes",      # Denoising Normal, Denoising Depth (data); the rest of the set is dropped
]
CLAY_DROP_PARTS = ["Noisy Image", "Denoising Albedo", "Denoising Specular Albedo", "Denoising Roughness"]
CLAY_HIDE = ["Haze_Volume"]        # volume-only objects: no surface, so no effect on Normal/AO/denoising data
CLAY_BOUNCES = dict(diffuse_bounces=0, volume_bounces=0)
# Normal and AO are first-hit passes, but the Denoising Normal/Depth features follow sharp glossy and
# transmissive bounces (water, glass) to the first rough surface, so glossy/transmission/transparent bounces
# keep the scene's values; with every bounce at 0 they stopped on the water surface instead (72 % of
# Denoising Normal pixels differed from the light-pass frames). Diffuse and volume bounces only feed light.

# per pass set: view-layer passes, cycles passes, parts dropped after writing, default output folder,
# default samples, default adaptive threshold
PASS_SETS = {
    "breakdown": dict(vl=BREAKDOWN_PASSES_VL, cy=BREAKDOWN_PASSES_CYCLES, drop=BREAKDOWN_DROP_PARTS,
                      out="renders/film/passes_exr", samples=128, threshold=0.01),
    "clay": dict(vl=CLAY_PASSES_VL, cy=CLAY_PASSES_CYCLES, drop=CLAY_DROP_PARTS,
                 out="renders/film/assemble_exr", samples=32, threshold=0.02),
}
# --frames presets: film_buildup_plan.schedule()[i][key] per shot (no handles)
FRAME_PRESETS = {"buildup-passes": "pass_range", "buildup": "pass_range", "buildup-assemble": "assemble_range"}


def arg(name, default=None):
    if name in ARGS:
        i = ARGS.index(name)
        if i + 1 < len(ARGS) and not ARGS[i + 1].startswith("--"):
            return ARGS[i + 1]
        return True
    return default


def rel(p):
    p = str(p)
    return p if os.path.isabs(p) else str(common.ROOT / p)


# ------------------------------------------------------------------------------ frame selection
def select_frames(shot, frange, chunk, pick, step):
    a, b = shot["first"], shot["last"]
    if not pick:                       # final set: own frames + dissolve handles
        a, b = shot["render_first"], shot["render_last"]
    if pick:
        n = b - a + 1
        fr = sorted({a + int(round(p / 100.0 * (n - 1))) for p in pick})
    else:
        fr = list(range(a, b + 1, step))
    if frange:
        fr = [f for f in fr if any(a0 <= f <= b0 for a0, b0 in frange)]
    if chunk:
        i, n = chunk
        fr = [f for f in fr if (f - 1) % n == i - 1]
    return fr


def out_name(shot, frame, ext):
    return "%s_%04d.%s" % (shot["name"], frame, ext)


# ------------------------------------------------------------------------------ device / settings
def configure_device(scene, device, gpu_index):
    try:
        import render_device
    except ImportError:
        render_device = None
    if render_device is not None:
        res = "render_device: %s" % (render_device.configure(scene, device=device, gpu_index=gpu_index),)
    else:
        res = "common.enable_gpu: %s" % common.enable_gpu(scene)
    # Metal only: --metalrt off|on|auto, --kernel-opt off|intersect|full (Cycles preferences)
    cp = bpy.context.preferences.addons["cycles"].preferences
    for flag, prop, vals in (("--metalrt", "metalrt", {"off": "OFF", "on": "ON", "auto": "AUTO"}),
                             ("--kernel-opt", "kernel_optimization_level",
                              {"off": "OFF", "intersect": "INTERSECT", "full": "FULL"})):
        v = arg(flag)
        if v and hasattr(cp, prop):
            try:
                setattr(cp, prop, vals[v.lower()])
                res += " %s=%s" % (prop, getattr(cp, prop))
            except (TypeError, KeyError) as e:
                print("[render_film] %s: %s" % (flag, e), flush=True)
    return res


def render_settings(scene, res, samples, threshold, blur):
    cy = scene.cycles
    r = scene.render
    r.resolution_x, r.resolution_y = res
    r.resolution_percentage = 100
    cy.samples = samples
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = threshold
    cy.use_denoising = True
    cy.use_animated_seed = True
    r.use_persistent_data = True
    r.use_motion_blur = blur
    r.motion_blur_shutter = 0.5
    r.use_stamp = False                       # metadata only, nothing burnt in
    for a in ("use_stamp_memory", "use_stamp_render_time", "use_stamp_frame", "use_stamp_camera",
              "use_stamp_note", "use_stamp_scene"):
        if hasattr(r, a):
            setattr(r, a, True)


def exr_output(scene, blur=True):
    import film
    vl = bpy.context.view_layer
    keep = {"use_pass_combined", "use_pass_environment"}
    if not blur:                      # no render blur: keep Vector + Depth so blur can be added in post
        keep |= {"use_pass_z"}
    for p in film.PASSES_VL:
        setattr(vl, p, p in keep)
    vl.use_pass_vector = not blur
    vl.use_pass_z = not blur
    for p in film.PASSES_CYCLES:
        setattr(vl.cycles, p, False)
    ims = scene.render.image_settings
    ims.media_type = "MULTI_LAYER_IMAGE"
    ims.file_format = "OPEN_EXR_MULTILAYER"
    ims.color_depth = "16"
    try:
        ims.exr_codec = "DWAA"
    except TypeError as e:
        print("[render_film] codec:", e)
    ims.color_mode = "RGBA"
    scene.render.use_compositing = False
    scene["film_compact"] = False


def passes_output(scene, blur, pass_set):
    """--passes: the main EXR setup plus the breakdown passes of PASS_SETS[pass_set] (stills names)."""
    import film
    exr_output(scene, blur)
    vl = bpy.context.view_layer
    want_vl, want_cy = PASS_SETS[pass_set]["vl"], PASS_SETS[pass_set]["cy"]
    for p in set(film.PASSES_VL) | set(want_vl):
        setattr(vl, p, p in want_vl or p == "use_pass_combined")
    vl.use_pass_vector = False                 # stills had none; with render blur Cycles has no vectors anyway
    for p in set(film.PASSES_CYCLES) | set(want_cy):
        setattr(vl.cycles, p, p in want_cy)
    if pass_set == "clay":                     # cheap: data passes only (Combined is never shown)
        for k, v in CLAY_BOUNCES.items():
            setattr(scene.cycles, k, v)
        for n in CLAY_HIDE:
            ob = bpy.data.objects.get(n)
            if ob is not None:
                ob.hide_render = True


def assemble_install(scene, shot_name):
    """--assemble: film_assemble.install(scene, shot, f0, f1, seed=0) with the window from film_buildup_plan."""
    import film_assemble
    import film_buildup_plan
    win = {sc["name"]: (sc["f0"], sc["f1"]) for sc in film_buildup_plan.schedule()}
    if shot_name not in win:
        raise ValueError("film_buildup_plan has no assemble window for %s" % shot_name)
    f0, f1 = win[shot_name]
    res = film_assemble.install(scene, shot_name, f0, f1, seed=0)
    print("[render_film] film_assemble.install(%s, %d, %d): %s" % (shot_name, f0, f1, str(res)[:200]), flush=True)
    return res


def finish_passes_exr(path, drop=()):
    """Rewrite a pass-mode EXR in place: float parts -> half ZIP (depths clamped like film_exr.compact_exr),
    parts named ViewLayer.<d> for d in drop removed, all other parts raw-copied (no DWAA re-encode, so the
    Combined stays bit-identical to what Cycles wrote). Returns (bytes_before, bytes_after)."""
    import numpy as np
    import OpenImageIO as oiio
    import film_exr
    specs = film_exr.parts(path)
    keep = [(k, s) for k, s in enumerate(specs)
            if not any((s.getattribute("name") or "").endswith("." + d) for d in drop)]
    new = []
    for k, s in keep:
        ns = oiio.ImageSpec(s)
        if film_exr._is_float(s):
            ns.set_format(oiio.HALF)
            ns.channelformats = ()
            ns.attribute("compression", "zip")
        new.append(ns)
    tmp = path + ".finish_tmp.exr"
    o = oiio.ImageOutput.create(tmp)
    if o is None or not o.open(tmp, new):
        raise RuntimeError("cannot write %s: %s" % (tmp, oiio.geterror()))
    inp = oiio.ImageInput.open(path)
    raw = 0
    for j, (k, s) in enumerate(keep):
        if j:
            o.open(tmp, new[j], "AppendSubimage")
        if film_exr._is_float(s):
            px = oiio.ImageBuf(path, k, 0).get_pixels(oiio.FLOAT)
            if "Depth" in (s.getattribute("name") or ""):
                px = np.minimum(px, film_exr.HALF_MAX_DEPTH)
            ok = o.write_image(px.astype(np.float16))
        else:
            inp.seek_subimage(k, 0)
            ok = o.copy_image(inp)
            raw += bool(ok)
            if not ok:
                ok = o.write_image(oiio.ImageBuf(path, k, 0).get_pixels(oiio.HALF))
        if not ok:
            raise RuntimeError("cannot write part %s of %s: %s" % (s.getattribute("name"), tmp, o.geterror()))
    o.close()
    inp.close()
    before = os.path.getsize(path)
    os.replace(tmp, path)
    after = os.path.getsize(path)
    print("[render_film] passes EXR %s: %d parts (%d dropped, %d copied raw), %.1f -> %.1f MB"
          % (os.path.basename(path), len(keep), len(specs) - len(keep), raw, before / 1e6, after / 1e6), flush=True)
    return before, after


def png_output(scene, shot):
    import film
    bpy.context.view_layer.use_pass_environment = True
    film.build_film(scene, shot["time"], source="render", overrides=shot.get("post") or None,
                    exposure=scene.view_settings.exposure)
    scene.render.use_compositing = True
    ims = scene.render.image_settings
    ims.media_type = "IMAGE"
    ims.file_format = "PNG"
    ims.color_mode = "RGB"
    ims.color_depth = "8"
    _grain_per_frame()


def _grain_per_frame():
    """film.py seeds the grain with a constant W; drive it with the frame so the grain changes per frame."""
    for ng in bpy.data.node_groups:
        if not ng.name.startswith("NG_Film_"):
            continue
        for nd in ng.nodes:
            if nd.name.startswith("GRAIN_n") and "W" in nd.inputs:
                sock = nd.inputs["W"]
                if sock.is_linked:
                    continue
                try:
                    sock.driver_remove("default_value")
                except Exception:
                    pass
                fc = sock.driver_add("default_value")
                fc.driver.type = "SCRIPTED"
                fc.driver.expression = "%.3f + frame * 1.618" % sock.default_value


def stamp_note(scene, shot, frame):
    import film
    film.stamp_metadata(scene, shot["time"])
    scene.render.stamp_note_text += ";shot=%s;frame=%d;fps=%d" % (shot["name"], frame, F.FPS)


# ------------------------------------------------------------------------------ file metadata
def _exr_attr(path, name):
    try:
        d = open(path, "rb").read(400000)
    except OSError:
        return None
    key = name.encode() + b"\x00string\x00"
    i = d.find(key)
    if i < 0:
        return None
    j = i + len(key)
    n = int.from_bytes(d[j:j + 4], "little")
    return d[j + 4:j + 4 + n].decode(errors="replace")


def _png_attr(path, name):
    import struct
    import zlib
    try:
        b = open(path, "rb").read()
    except OSError:
        return None
    i = 8
    while i < len(b):
        n, typ = struct.unpack(">I4s", b[i:i + 8])
        data = b[i + 8:i + 8 + n]
        if typ in (b"tEXt", b"zTXt"):
            k, _, v = data.partition(b"\0")
            if k.decode("latin1") == name:
                return (zlib.decompress(v[1:]) if typ == b"zTXt" else v).decode("latin1")
        if typ == b"IEND":
            break
        i += 12 + n
    return None


def file_stats(path):
    get = _exr_attr if path.endswith(".exr") else _png_attr
    mem = get(path, "Memory") or ""
    rt = get(path, "RenderTime") or ""
    m = re.search(r"([\d.]+)\s*([MG])", mem)
    peak = float(m.group(1)) * (1024 if m.group(2) == "G" else 1) if m else None
    return peak, rt


def _maxrss_mb():
    import resource
    v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return v / 1048576.0 if sys.platform == "darwin" else v / 1024.0


# ------------------------------------------------------------------------------ contact sheet
def contact_sheet(shot, files, out_png):
    import OpenImageIO as oiio
    from OpenImageIO import ImageBufAlgo as A
    files = [(lab, p) for lab, p in files if os.path.exists(p)]
    if not files:
        return None
    first = oiio.ImageBuf(files[0][1])
    tw, th = first.spec().width, first.spec().height
    pad, lab, head = 6, 24, 34
    W = len(files) * tw + (len(files) + 1) * pad
    H = head + lab + th + 2 * pad
    sheet = oiio.ImageBuf(oiio.ImageSpec(W, H, 3, oiio.UINT8))
    A.fill(sheet, (0.08, 0.08, 0.08))
    labels = [(pad, H - 24, "%s  %s/%s  %.0f s  f%d-%d  %.0f mm  %s" % (
        shot["name"], shot["time"], shot["sky"], shot["seconds"], shot["first"], shot["last"], shot["lens"],
        shot.get("note", "")), 18)]
    for i, (text, p) in enumerate(files):
        x = pad + i * (tw + pad)
        src = oiio.ImageBuf(p)
        A.paste(sheet, x, head + lab, 0, 0, src, roi=oiio.ROI(0, tw, 0, th, 0, 1, 0, 3))
        labels.append((x + 3, H - (head + 18), text, 15))
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    sheet.write(out_png)
    try:
        import blf
        import imbuf
        ib = imbuf.load(out_png)
        with blf.bind_imbuf(0, ib):
            blf.color(0, 0.93, 0.93, 0.93, 1.0)
            for (x, y, text, size) in labels:
                blf.size(0, size)
                blf.position(0, x, y, 0)
                blf.draw_buffer(0, text)
        imbuf.write(ib, filepath=out_png)
    except Exception as e:
        print("[render_film] labels skipped:", e)
    return out_png


# ------------------------------------------------------------------------------ main
def main():
    shots_arg = arg("--shots", "all")
    names = [s["name"] for s in F.SHOTS] if shots_arg in ("all", True) else shots_arg.split(",")
    for n in names:
        if n not in F.BY_NAME:
            raise ValueError("unknown shot %s (have %s)" % (n, [s["name"] for s in F.SHOTS]))
    frange = None
    frange_by_shot = None
    if arg("--frames") in FRAME_PRESETS:          # film agent's build-up schedule: one range per shot
        import film_buildup_plan
        key = FRAME_PRESETS[arg("--frames")]
        frange_by_shot = {sc["name"]: [tuple(sc[key])] for sc in film_buildup_plan.schedule()}
    elif arg("--frames"):
        frange = []
        for part in arg("--frames").split(","):
            a, _, b = part.partition("-")
            frange.append((int(a), int(b or a)))
    chunk = None
    if arg("--chunk"):
        i, n = (int(v) for v in arg("--chunk").split("/"))
        if not 1 <= i <= n:
            raise ValueError("--chunk i/n needs 1 <= i <= n")
        chunk = (i, n)
    pset = PASS_SETS.get(arg("--passes")) if isinstance(arg("--passes"), str) else None
    res = tuple(int(v) for v in arg("--res", FINAL["res"]).split("x"))
    samples = int(arg("--samples", str(pset["samples"] if pset else FINAL["samples"])))
    thr_arg = arg("--adaptive-threshold", arg("--threshold"))
    threshold = float(thr_arg) if thr_arg else (pset["threshold"] if pset else FINAL["threshold"])
    png = bool(arg("--png", False))
    pick = [float(v) for v in arg("--pick").split(",")] if arg("--pick") else None
    step = int(arg("--step", "1"))
    passes = arg("--passes")
    if passes is not None:
        if passes not in PASS_SETS:
            raise ValueError("--passes needs one of %s" % sorted(PASS_SETS))
        if png:
            raise ValueError("--passes writes EXR; it cannot be combined with --png")
    assemble = bool(arg("--assemble", False))
    persistent = {"on": True, "off": False}.get(arg("--persistent")) if arg("--persistent") else None
    if assemble and persistent is None:
        # construction frames change visibility / scale / GN modifiers every frame: measured on S04 398-403 + 419,
        # persistent data on and off give identical data passes and the same speed (12.3 vs 11.8 s), so off:
        # every frame is a fresh sync and nothing can carry over from the previous frame's construction state
        persistent = False
    if assemble and passes != "clay":
        raise ValueError("--assemble renders construction frames: use it with --passes clay")
    out = rel(arg("--out", "renders/film/png" if png else (PASS_SETS[passes]["out"] if passes else "renders/film/exr")))
    sheet_dir = rel(arg("--sheet")) if arg("--sheet") else None
    device = arg("--device", None)
    gpu_index = int(arg("--gpu-index")) if arg("--gpu-index") else None
    blur = FINAL["motion_blur"] and not arg("--no-blur", False)
    if arg("--blur", False):
        blur = True
    log_txt = rel(arg("--log")) if arg("--log") else None
    check = bool(arg("--check", False))
    ext = "png" if png else "exr"
    os.makedirs(out, exist_ok=True)

    plan = []
    for n in names:
        s = F.BY_NAME[n]
        if frange_by_shot is not None:
            fr = select_frames(s, frange_by_shot.get(n, []), chunk, pick, step) if n in frange_by_shot else []
        else:
            fr = select_frames(s, frange, chunk, pick, step)
        todo = [f for f in fr if not (os.path.exists(os.path.join(out, out_name(s, f, ext)))
                                     and os.path.getsize(os.path.join(out, out_name(s, f, ext))) > 0)]
        plan.append((s, fr, todo))
    total = sum(len(t) for _s, _f, t in plan)
    print("[render_film] %d frames to render (%d already done), %dx%d, %d spp, -> %s"
          % (total, sum(len(f) for _s, f, _t in plan) - total, res[0], res[1], samples, out), flush=True)
    if total == 0 and not check and not sheet_dir:
        return

    reload_each = not arg("--no-reload", False)
    reload_every = 0 if arg("--no-reload", False) else int(arg("--reload-every", "48"))
    loaded = False
    log_path = os.path.join(out, "render_log.jsonl")
    done_t = []
    for s, fr, todo in plan:
        if not todo and not check and not sheet_dir:
            continue
        t0 = time.time()
        # Fresh scene per shot: Cycles persistent data carried across shots / time-of-day switches put the
        # S09 water into a different (dark) state from one frame to the next in the animatic (film frame 1161).
        # Reopening the file drops the old render session; persistent data still applies within the shot.
        if reload_each or not loaded:
            bpy.ops.wm.open_mainfile(filepath=str(common.SCENE_DIR / "keys_scene.blend"), load_ui=False)
            common._no_backups()
            loaded = True
        scene = bpy.context.scene
        info = F.setup_shot(scene, s["name"], water=True, motion_blur=blur)
        print("[render_film] shot", json.dumps(info), "setup %.1f s" % (time.time() - t0), flush=True)
        if log_txt and todo:
            with open(log_txt, "a") as fh:
                fh.write("%s shot %s setup %.1f s, %d frames to do\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                                                       s["name"], time.time() - t0, len(todo)))
        if check:
            w = F.wake_check(s)
            t1 = time.time()
            c = F.clearance_check(scene, s["name"])
            print("[render_film] CHECK %s wake %s clearance %s (%.1f s)" % (s["name"], w, c, time.time() - t1),
                  flush=True)
            continue
        def prepare(scene):
            render_settings(scene, res, samples, threshold, blur)
            dev = configure_device(scene, device, gpu_index)
            if png:
                png_output(scene, s)
            elif passes:
                passes_output(scene, blur, passes)
            else:
                exr_output(scene, blur)
            if persistent is not None:
                scene.render.use_persistent_data = persistent
            if assemble:                       # after setup_shot / every reload, before rendering
                assemble_install(scene, s["name"])
            print("[render_film] %s device %s, exposure %.2f" % (s["name"], dev, scene.view_settings.exposure),
                  flush=True)
        if todo:
            prepare(scene)
        since_load = 0
        for f in todo:
            if reload_every and since_load >= reload_every:       # bounded session length (see above)
                t1 = time.time()
                bpy.ops.wm.open_mainfile(filepath=str(common.SCENE_DIR / "keys_scene.blend"), load_ui=False)
                common._no_backups()
                scene = bpy.context.scene
                F.setup_shot(scene, s["name"], water=True, motion_blur=blur)
                prepare(scene)
                since_load = 0
                print("[render_film] reloaded scene for %s in %.1f s" % (s["name"], time.time() - t1), flush=True)
            since_load += 1
            final = os.path.join(out, out_name(s, f, ext))
            tmp = os.path.join(out, ".tmp_" + out_name(s, f, ext))
            scene.frame_set(f)
            stamp_note(scene, s, f)
            scene.render.filepath = tmp
            t = time.time()
            bpy.ops.render.render(write_still=True)
            dt = time.time() - t
            if not os.path.exists(tmp):
                raise RuntimeError("render wrote nothing for frame %d" % f)
            if passes:
                finish_passes_exr(tmp, PASS_SETS[passes]["drop"])
            os.replace(tmp, final)
            peak, rt = file_stats(final)
            rec = dict(shot=s["name"], frame=f, file=os.path.basename(final), seconds=round(dt, 2),
                       render_time=rt, peak_mb=peak, mb=round(os.path.getsize(final) / 1e6, 2),
                       res="%dx%d" % res, samples=samples, device=scene.cycles.device,
                       maxrss_mb=round(_maxrss_mb()))
            with open(log_path, "a") as fh:
                fh.write(json.dumps(rec) + "\n")
            print("[render_film] %s %.1f s peak %s MB %.2f MB" % (rec["file"], dt, peak, rec["mb"]), flush=True)
            done_t.append(dt)
            left = total - len(done_t)
            avg = sum(done_t) / len(done_t)
            if log_txt:
                with open(log_txt, "a") as fh:
                    fh.write("%s %s  %.1f s  avg %.1f s  left %d  ETA %s\n" % (
                        time.strftime("%Y-%m-%d %H:%M:%S"), rec["file"], dt, avg, left,
                        time.strftime("%H:%M", time.localtime(time.time() + left * avg))))
        if sheet_dir and pick:
            files = []
            n = s["last"] - s["first"] + 1
            for p in pick:
                f = s["first"] + int(round(p / 100.0 * (n - 1)))
                files.append(("%g%%  f%d  %.2f s" % (p, f, (f - 1) / F.FPS), os.path.join(out, out_name(s, f, ext))))
            sp = contact_sheet(s, files, os.path.join(sheet_dir, s["name"] + ".png"))
            print("[render_film] sheet", sp, flush=True)
    print("[render_film] DONE", flush=True)


try:
    main()
    sys.stdout.flush()
    os._exit(0)
except Exception:
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
