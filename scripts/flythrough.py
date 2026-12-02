"""Little Heron Key - 10 s day flythrough (render session only; nothing is saved to the scene).

    KEYS_GPU=1 Blender -b --factory-startup --python scripts/flythrough.py -- --mode block|flicker|render
        [--frames 0,60,120] [--res 640x360] [--samples 128] [--out renders/fly]

block   : stills at --frames (default 0,60,120,180,239), 640x360, 48 spp -> renders/fly/block/
flicker : 3 consecutive frames (--frames, default 150,151,152) at the final settings -> renders/fly/flicker/
render  : the whole sequence 0..239 -> renders/fly/frame_####.png (resumable: existing frames skipped)

Camera: one smooth path (centripetal Catmull-Rom through PATH, re-parametrised by arc length, eased
with a cosine-ramp trapezoid velocity profile so the speed feels constant between a gentle ease-in
and ease-out); the aim follows its own spline AIM with the same easing; roll stays 0 (horizon level).
Keyed every frame (linear) so motion blur (0.5 shutter) follows the exact path.
Water motion: water_anim.install(scene, fps=24, speed=1.0). Film look: film.build_film(scene, 'day')
in the compositor at render time with a fixed exposure; the grain noise W is driven by the frame.
"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402  (machine-wide Blender slot)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

FPS = 24
NFRAMES = 240
LENS = 30.0
EXPOSURE = None        # None = the day preset's exposure (sky.exposure + offset), fixed for the shot
PATH = [(-80.0, 113.0, 1.3), (-61.0, 100.0, 2.0), (-53.0, 88.5, 5.0), (-49.5, 79.5, 10.0), (-48.0, 74.0, 13.5)]
AIM = [(-30.0, 58.0, 0.6), (-25.0, 48.0, 1.5), (-6.0, 30.0, 2.5), (18.0, 12.0, 2.5), (30.0, 6.0, 2.0)]
EASE = 0.22            # fraction of the shot spent accelerating (and again decelerating)
HIDE = []              # object names hidden in the fly session (none needed: under-way boat stays out of frame)

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def arg(n, d):
    return ARGS[ARGS.index(n) + 1] if n in ARGS and ARGS.index(n) + 1 < len(ARGS) else d


# ------------------------------------------------------------------------------ path maths
def _catmull(pts, n=2000):
    """Dense centripetal Catmull-Rom samples through pts (end tangents by reflection)."""
    P = [Vector(p) for p in pts]
    P = [P[0] + (P[0] - P[1])] + P + [P[-1] + (P[-1] - P[-2])]
    out = []
    segs = len(P) - 3
    for i in range(segs):
        p0, p1, p2, p3 = P[i:i + 4]

        def tj(ti, a, b):
            return ti + max((b - a).length, 1e-6) ** 0.5
        t0 = 0.0; t1 = tj(t0, p0, p1); t2 = tj(t1, p1, p2); t3 = tj(t2, p2, p3)
        m = n // segs
        for k in range(m + (1 if i == segs - 1 else 0)):
            t = t1 + (t2 - t1) * k / m
            a1 = p0 * ((t1 - t) / (t1 - t0)) + p1 * ((t - t0) / (t1 - t0))
            a2 = p1 * ((t2 - t) / (t2 - t1)) + p2 * ((t - t1) / (t2 - t1))
            a3 = p2 * ((t3 - t) / (t3 - t2)) + p3 * ((t - t2) / (t3 - t2))
            b1 = a1 * ((t2 - t) / (t2 - t0)) + a2 * ((t - t0) / (t2 - t0))
            b2 = a2 * ((t3 - t) / (t3 - t1)) + a3 * ((t - t1) / (t3 - t1))
            out.append(b1 * ((t2 - t) / (t2 - t1)) + b2 * ((t - t1) / (t2 - t1)))
    return out


def _arclen_sampler(pts):
    S = _catmull(pts)
    L = [0.0]
    for a, b in zip(S, S[1:]):
        L.append(L[-1] + (b - a).length)
    tot = L[-1]

    def at(s):          # s in 0..1 of arc length
        d = s * tot
        lo, hi = 0, len(L) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if L[mid] <= d:
                lo = mid
            else:
                hi = mid
        f = 0.0 if L[hi] == L[lo] else (d - L[lo]) / (L[hi] - L[lo])
        return S[lo].lerp(S[hi], f)
    return at, tot


def _ease_table(n, e):
    """s(frame) in 0..1: velocity = cosine ramp up over e, flat, cosine ramp down over e."""
    v = []
    for i in range(n):
        t = (i + 0.5) / n
        if t < e:
            w = 0.5 - 0.5 * math.cos(math.pi * t / e)
        elif t > 1 - e:
            w = 0.5 - 0.5 * math.cos(math.pi * (1 - t) / e)
        else:
            w = 1.0
        v.append(w)
    s = [0.0]
    for w in v[:-1]:
        s.append(s[-1] + w)
    s = [x / (s[-1] + v[-1] * 0.0) if s[-1] else 0.0 for x in s]
    return s, max(v) / (sum(v) / n)


def build_camera(scene):
    cd = bpy.data.cameras.new("CAM_Fly")
    cd.lens = LENS
    cd.sensor_width = 36.0
    cd.clip_start = 0.1
    cd.clip_end = 100000.0
    cd.dof.use_dof = False                 # focus at infinity: nothing swims
    cam = bpy.data.objects.new("CAM_Fly", cd)
    scene.collection.objects.link(cam)
    pos, plen = _arclen_sampler(PATH)
    aim, _alen = _arclen_sampler(AIM)
    s_tab, peak = _ease_table(NFRAMES, EASE)
    prev = None
    vmax = 0.0
    for f in range(NFRAMES):
        s = s_tab[f]
        p = pos(s)
        a = aim(s)
        cam.location = p
        cam.rotation_euler = (a - p).to_track_quat("-Z", "Y").to_euler()
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
        if prev is not None:
            vmax = max(vmax, (p - prev).length * FPS)
        prev = p.copy()
    ad = cam.animation_data
    if ad and ad.action:
        for fc in _fcurves(ad.action):
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
    print("[fly] path %.1f m, peak speed %.2f m/s (profile peak/avg %.2f)" % (plen, vmax, peak), flush=True)
    return cam


def _fcurves(action):
    fcs = getattr(action, "fcurves", None)
    if fcs is not None:
        return list(fcs)
    out = []                                # Blender 5 layered actions
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for cb in strip.channelbags:
                out += list(cb.fcurves)
    return out


# ------------------------------------------------------------------------------ session setup
def setup(res, samples, film_on=True):
    import asm_time
    import water_anim
    scene = bpy.context.scene
    asm_time.set_time("day")
    asm_time.render_setup(scene, res=res, samples=samples)
    if EXPOSURE is not None:
        scene.view_settings.exposure = EXPOSURE
    scene.render.fps = FPS
    scene.frame_start, scene.frame_end = 0, NFRAMES - 1
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.5
    for n in HIDE:
        ob = bpy.data.objects.get(n)
        if ob:
            ob.hide_render = True
    info = water_anim.install(scene, fps=FPS, speed=1.0)
    print("[fly] water_anim:", info, flush=True)
    cam = build_camera(scene)
    scene.camera = cam
    if film_on:
        import film
        scene.view_layers[0].use_pass_environment = True
        film.build_film(scene, "day", source="render", exposure=scene.view_settings.exposure)
        scene.render.use_compositing = True
        _grain_per_frame()
    print("[fly] exposure %.2f, %d spp, %dx%d, motion blur 0.5" % (scene.view_settings.exposure, scene.cycles.samples,
                                                                   res[0], res[1]), flush=True)
    return scene


def _grain_per_frame():
    """film.py seeds the grain with a constant W; drive it with the frame so grain dances per frame."""
    n = 0
    for ng in bpy.data.node_groups:
        if not ng.name.startswith("NG_Film_"):
            continue
        for nd in ng.nodes:
            if nd.name.startswith("GRAIN_n") and "W" in nd.inputs:
                base = nd.inputs["W"].default_value
                fc = nd.inputs["W"].driver_add("default_value")
                fc.driver.type = "SCRIPTED"
                fc.driver.expression = "%.3f + frame * 1.618" % base
                n += 1
    print("[fly] grain drivers:", n, flush=True)


def render_frames(scene, frames, out_dir, name_fmt):
    os.makedirs(out_dir, exist_ok=True)
    for f in frames:
        path = os.path.join(out_dir, name_fmt % f)
        if os.path.exists(path):
            continue
        scene.frame_set(f)
        scene.render.filepath = path
        t = time.time()
        bpy.ops.render.render(write_still=True)
        print("[fly] frame %d %.1f s -> %s" % (f, time.time() - t, os.path.basename(path)), flush=True)


def main():
    mode = arg("--mode", "block")
    bpy.ops.wm.open_mainfile(filepath=str(common.SCENE_DIR / "keys_scene.blend"))
    common._no_backups()
    out = arg("--out", str(common.RENDERS / "fly"))
    if mode == "block":
        res = tuple(int(v) for v in arg("--res", "640x360").split("x"))
        scene = setup(res, int(arg("--samples", "48")), film_on=False)
        frames = [int(v) for v in arg("--frames", "0,60,120,180,239").split(",")]
        render_frames(scene, frames, os.path.join(out, "block"), "block_f%03d.png")
    elif mode == "flicker":
        scene = setup((1280, 720), int(arg("--samples", "128")))
        frames = [int(v) for v in arg("--frames", "150,151,152").split(",")]
        render_frames(scene, frames, os.path.join(out, "flicker_%s" % arg("--samples", "128")), "f%03d.png")
    else:
        scene = setup((1280, 720), int(arg("--samples", "128")))
        render_frames(scene, range(NFRAMES), out, "frame_%04d.png")
    print("[fly] DONE", mode, flush=True)


try:
    main()
    sys.stdout.flush()
    os._exit(0)
except Exception:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
