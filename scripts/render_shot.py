"""Render cameras of the master scene for a time preset.

    KEYS_GPU=1 "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup \
        --python "<ROOT>/scripts/render_shot.py" -- --cams CAM_A_Aerial,CAM_F_Beach --time day \
        --res 1280x720 --samples 128 --out renders/test

Opens scene/keys_scene.blend, calls asm_time.set_time(time) (same function as the assembler), renders
each camera to <out>/<camera>_<time>.png, appends timings + peak memory to <out>/render_log.json.
--cams all  renders every CAM_* camera.  --jobs "day:all;golden:CAM_C_Sunset" renders several presets. CAM_Map is written as layout_map_<time>.png.

Options:
  --sky hdri|baked|...   override asm_config.SKY_MODE for this run;  --suffix _hdri   appended to the file stem
  --exr                  raw multilayer EXR to renders/exr/<camera>_<time><suffix>.exr (film.enable_passes after
                         set_time, compositing off, auto-compacted); grade it afterwards with film_post.py:
                         Blender -b --factory-startup --python scripts/film_post.py -- --exr renders/exr/X.exr --out renders/final
  --final                2560x1440, 256 spp, adaptive threshold 0.015, OIDN (asm_config.RENDER_FINAL)
  --tempcam "NAME:x,y,z:tx,ty,tz:lens[;...]"   extra throw-away cameras for this run (not saved)
"""
import json
import os
import re
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

import bpy  # noqa: E402

_PEAK = {"mb": 0.0, "last": ""}


def _stats_handler(stats, *a):
    s = str(stats)
    _PEAK["last"] = s
    m = re.search(r"Peak[: ]+([\d.]+)\s*([MG])", s)
    if m:
        v = float(m.group(1)) * (1024 if m.group(2) == "G" else 1)
        _PEAK["mb"] = max(_PEAK["mb"], v)


def _png_text(path):
    """tEXt chunks of a PNG (Blender writes stamp metadata there)."""
    import struct
    import zlib
    out = {}
    try:
        b = open(path, "rb").read()
        i = 8
        while i < len(b):
            n, typ = struct.unpack(">I4s", b[i:i + 8])
            data = b[i + 8:i + 8 + n]
            if typ == b"tEXt":
                k, _, v = data.partition(b"\0")
                out[k.decode("latin1")] = v.decode("latin1")
            elif typ == b"zTXt":
                k, _, v = data.partition(b"\0")
                out[k.decode("latin1")] = zlib.decompress(v[1:]).decode("latin1")
            elif typ == b"IEND":
                break
            i += 12 + n
    except Exception as e:
        print("[render_shot] png meta:", e)
    return out


def _maxrss_mb():
    import resource
    v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return v / 1048576.0 if sys.platform == "darwin" else v / 1024.0


def render_cams(cams, time_preset, res, samples, out_dir, sky_mode=None, suffix="", exr=False, threshold=None):
    import asm_config
    import asm_time
    from pathlib import Path
    out_dir = Path(out_dir)
    if not out_dir.is_absolute():
        out_dir = common.ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    if sky_mode:
        asm_config.SKY_MODE[time_preset] = sky_mode
    asm_time.set_time(time_preset)
    asm_time.render_setup(scene, res=res, samples=samples)
    if threshold:
        scene.cycles.adaptive_threshold = threshold
    log_dir = out_dir
    if exr:
        import film
        film.enable_passes(scene, time=time_preset)
        scene.render.use_compositing = False
        out_dir = common.ROOT / "renders" / "exr"
        out_dir.mkdir(parents=True, exist_ok=True)
    if _stats_handler not in bpy.app.handlers.render_stats:
        bpy.app.handlers.render_stats.append(_stats_handler)
    if cams == ["all"]:
        cams = sorted(o.name for o in bpy.data.objects if o.type == "CAMERA" and o.name.startswith("CAM_"))
    log_path = log_dir / "render_log.json"
    try:
        log = json.load(open(log_path))
    except Exception:
        log = []
    for cam in cams:
        ob = bpy.data.objects.get(cam)
        if ob is None or ob.type != "CAMERA":
            print("[render_shot] no camera", cam)
            continue
        scene.camera = ob
        ov = getattr(asm_config, "CAMERA_TIME_OVERRIDE", {}).get((cam, time_preset))
        saved_rot = ob.rotation_euler.copy()
        if ov and "target" in ov:            # e.g. CAM_C at dusk looks a little further north (afterglow)
            from mathutils import Vector
            ob.rotation_euler = (Vector(ov["target"]) - ob.location).to_track_quat("-Z", "Y").to_euler()
        ext = ".exr" if exr else ".png"
        name = (("layout_map_%s" % time_preset) if cam == "CAM_Map" else ("%s_%s" % (cam, time_preset))) + suffix + ext
        scene.render.filepath = str(out_dir / name)
        _PEAK["mb"] = 0.0
        r = scene.render
        r.use_stamp = False                 # no burn-in; metadata only
        for a in ("use_stamp_memory", "use_stamp_render_time"):
            if hasattr(r, a):
                setattr(r, a, True)
        t = time.time()
        bpy.ops.render.render(write_still=True)
        dt = time.time() - t
        meta = _png_text(out_dir / name) if not exr else {}
        m = re.search(r"([\d.]+)\s*([MG])", meta.get("Memory", ""))
        if m:
            _PEAK["mb"] = float(m.group(1)) * (1024 if m.group(2) == "G" else 1)
        if exr and (out_dir / name).exists():
            print("[render_shot] EXR %s: %.1f MB" % (name, (out_dir / name).stat().st_size / 1e6), flush=True)
        rec = dict(camera=cam, time=time_preset, file=name, seconds=round(dt, 1), samples=scene.cycles.samples,
                   sky=asm_config.SKY_MODE[time_preset], exr_mb=round((out_dir / name).stat().st_size / 1e6, 1) if exr and (out_dir / name).exists() else None,
                   res="%dx%d" % (scene.render.resolution_x, scene.render.resolution_y), device=scene.cycles.device,
                   peak_mb=round(_PEAK["mb"]), process_maxrss_mb=round(_maxrss_mb()))
        print("[render_shot] %s %.1f s render peak %.0f MB, process max RSS %.0f MB (%s)"
              % (name, dt, _PEAK["mb"], _maxrss_mb(), scene.cycles.device), flush=True)
        log.append(rec)
        json.dump(log, open(log_path, "w"), indent=1)
        ob.rotation_euler = saved_rot


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

    def arg(n, d):
        return args[args.index(n) + 1] if n in args and args.index(n) + 1 < len(args) else d

    import asm_config
    cams = arg("--cams", "CAM_A_Aerial").split(",")
    tp = arg("--time", "day")
    final = "--final" in args
    F = asm_config.RENDER_FINAL
    res = tuple(int(v) for v in arg("--res", "%dx%d" % F["res"] if final else "1280x720").lower().split("x"))
    samples = int(arg("--samples", str(F["samples"]) if final else "128"))
    thr = F["adaptive_threshold"] if final else None
    out = arg("--out", "renders/test")
    sky_mode = arg("--sky", None)
    suffix = arg("--suffix", "")
    exr = "--exr" in args
    blend = arg("--blend", str(common.SCENE_DIR / "keys_scene.blend"))
    bpy.ops.wm.open_mainfile(filepath=blend)
    common._no_backups()
    tc = arg("--tempcam", "")
    if tc:
        from mathutils import Vector
        for spec in tc.split(";"):
            nm, p, t, lens = spec.split(":")
            p = Vector([float(v) for v in p.split(",")]); t = Vector([float(v) for v in t.split(",")])
            cd = bpy.data.cameras.new(nm); cd.lens = float(lens); cd.clip_start = 0.05; cd.clip_end = 100000.0
            ob = bpy.data.objects.new(nm, cd); bpy.context.scene.collection.objects.link(ob)
            ob.location = p; ob.rotation_euler = (t - p).to_track_quat("-Z", "Y").to_euler()
    jobs = arg("--jobs", "")
    kw = dict(sky_mode=sky_mode, suffix=suffix, exr=exr, threshold=thr)
    if jobs:   # e.g. "day:all;golden:CAM_C_Sunset,CAM_F_Beach;dusk:CAM_G_ShopDusk" (one file load)
        # job = time[@sky][!exr]:cams  e.g. "golden@baked:CAM_C_Sunset" (-> *_baked.png), "day!exr:CAM_F_Beach"
        for job in jobs.split(";"):
            t, cs = job.split(":")
            k = dict(kw)
            if "!exr" in t:
                t = t.replace("!exr", "")
                k["exr"] = True
            if "@" in t:
                t, sm = t.split("@")
                k["sky_mode"] = sm
                k["suffix"] = (suffix or "") + "_" + sm
            keep = dict(asm_config.SKY_MODE)
            render_cams(cs.split(","), t, res, samples, out, **k)
            asm_config.SKY_MODE.update(keep)
    else:
        render_cams(cams, tp, res, samples, out, **kw)


if __name__ == "__main__":
    try:
        main()
        sys.stdout.flush()
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
