"""Headless film / post tool: multilayer EXR(s) -> finished PNG (+ stage breakdown), no re-render.

  Blender -b --factory-startup --python scripts/film_post.py -- --exr <file.exr|dir> --time day|golden|dusk
          --out <dir> [--name <stem>] [--breakdown] [--jpg] [--before] [--exposure <stops>]
          [--nodenoise] [--set key=value ...] [--selftest]

--exr        one multilayer EXR written with film.enable_passes(), or a folder (every *.exr in it)
--time       LOOKS row; default = the time stored in the EXR header by enable_passes()
--out        output folder; <stem>.png = finished frame (stem = --name or the EXR file name)
--breakdown  also <out>/<stem>_breakdown/{01..08,iso_*}.png and <out>/<stem>_breakdown_sheet.png
--before     also <stem>_before.png: the raw Combined pass through the scene's own view (no film)
--jpg        also write .jpg next to every .png written for the frame (quality 95)
--exposure   scene exposure the frame should be graded for (default: EXR header, else sky preset)
--set k=v    override one LOOKS value for this run, e.g. --set bloom_strength=0.05 --set flare=0
--neutral    start from film.NEUTRAL (every effect off), then apply --set: isolates one effect
--selftest   synthetic-image measurements (CA px, vignette stops, bloom energy) into --out
"""
import os
import shutil
import sys
import time as _time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402  (first: machine-wide Blender slot)
import bpy  # noqa: E402
import numpy as np  # noqa: E402

import film  # noqa: E402

ARGV = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
try:                                    # used only when an EXR carries no film Note
    import sky
    FALLBACK_EXPOSURE = {t: sky.TIMES[t]["exposure"] for t in sky.TIMES}
except Exception:
    FALLBACK_EXPOSURE = {"day": -4.6, "golden": -4.0, "dusk": 2.4}


def parse_args():
    import argparse
    ap = argparse.ArgumentParser(prog="film_post")
    ap.add_argument("--exr")
    ap.add_argument("--time", choices=list(film.LOOKS))
    ap.add_argument("--out", required=True)
    ap.add_argument("--name")
    ap.add_argument("--breakdown", action="store_true")
    ap.add_argument("--before", action="store_true")
    ap.add_argument("--jpg", action="store_true")
    ap.add_argument("--exposure", type=float)
    ap.add_argument("--nodenoise", action="store_true")
    ap.add_argument("--set", action="append", default=[])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--neutral", action="store_true", help="start from film.NEUTRAL (every effect off)")
    return ap.parse_args(ARGV)


def parse_overrides(items):
    out = {}
    for it in items:
        k, v = it.split("=", 1)
        if k not in film.LOOKS["day"]:
            raise KeyError(f"unknown LOOKS key {k!r}")
        v = v.strip()
        if "," in v:
            out[k] = tuple(float(c) for c in v.split(","))
        elif v.lower() in ("true", "false", "on", "off"):
            out[k] = v.lower() in ("true", "on")
        elif k == "agx_look":
            out[k] = v
        else:
            out[k] = float(v)
            if k == "flare":
                out[k] = bool(out[k])
    return out


# ------------------------------------------------------------------------------ EXR helpers (OIIO)
def exr_info(path):
    import OpenImageIO as oiio
    inp = oiio.ImageInput.open(str(path))
    if inp is None:
        raise RuntimeError(f"cannot open {path}: {oiio.geterror()}")
    spec = inp.spec()
    note = spec.getattribute("Note") or ""
    names = []
    i = 0
    while inp.seek_subimage(i, 0):
        names.append(inp.spec().getattribute("name") or "")
        i += 1
    inp.close()
    return dict(width=spec.width, height=spec.height, meta=film.parse_note(note), parts=names)


def exr_pass(path, part_suffix):
    """numpy float32 HxWxC of one pass (part name 'ViewLayer.<suffix>'), top row first."""
    import OpenImageIO as oiio
    info_parts = exr_info(path)["parts"]
    for i, nm in enumerate(info_parts):
        if nm.split(".", 1)[-1] == part_suffix:
            buf = oiio.ImageBuf(str(path), i, 0)
            return buf.get_pixels(oiio.FLOAT)
    return None


def verify_sum(path):
    """07 (sum of light passes) vs the Combined pass. Returns dict of relative errors."""
    P = {k: exr_pass(path, k) for k in (
        "Diffuse Direct", "Diffuse Indirect", "Diffuse Color", "Glossy Direct", "Glossy Indirect", "Glossy Color",
        "Transmission Direct", "Transmission Indirect", "Transmission Color", "Volume Direct", "Volume Indirect",
        "Emission", "Environment", "Combined", "Noisy Image")}
    z = lambda k: P[k][..., :3] if P[k] is not None else 0.0  # noqa: E731
    s = ((z("Diffuse Direct") + z("Diffuse Indirect")) * z("Diffuse Color")
         + (z("Glossy Direct") + z("Glossy Indirect")) * z("Glossy Color")
         + (z("Transmission Direct") + z("Transmission Indirect")) * z("Transmission Color")
         + z("Volume Direct") + z("Volume Indirect") + z("Emission") + z("Environment"))
    out = {}
    for ref in ("Noisy Image", "Combined"):
        if P[ref] is None:
            continue
        r = P[ref][..., :3]
        # the sun disc / glitter (top 0.1 % of pixels) sit near the half-float max and dominate an
        # energy-weighted error, so also report the error with them excluded
        L = r.mean(-1)
        m = L <= np.percentile(L, 99.9)
        out[ref] = dict(
            mean_rel=float(np.abs(s - r).sum() / max(np.abs(r).sum(), 1e-12)),
            mean_signed=float((s - r).sum() / max(np.abs(r).sum(), 1e-12)),
            mean_rel_nohot=float(np.abs(s - r)[m].sum() / max(np.abs(r[m]).sum(), 1e-12)),
            mean_signed_nohot=float((s - r)[m].sum() / max(np.abs(r[m]).sum(), 1e-12)),
            p99_abs_rel=float(np.percentile(np.abs(s - r) / (np.abs(r) + 0.02 * r.mean()), 99)))
    return out


# ------------------------------------------------------------------------------ scene setup
def setup_scene(width, height):
    common.reset_scene()
    scene = bpy.context.scene
    common.enable_gpu(scene)                       # CPU headless
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = width, height, 100
    for prop, val in (("compositor_device", "CPU"), ("compositor_precision", "FULL"),
                      ("compositor_denoise_device", "CPU")):
        film._set_enum(r, prop, val)
    r.use_compositing = True
    r.use_sequencer = False
    r.use_stamp = False
    ims = r.image_settings
    ims.media_type = "IMAGE"
    ims.file_format = "PNG"
    ims.color_mode = "RGB"
    ims.color_depth = "8"
    ims.compression = 15
    film._set_enum(scene.display_settings, "display_device", "sRGB")
    scene.view_settings.gamma = 1.0
    return scene


def ensure_camera(scene):
    if scene.camera is None:          # the compositor-only render still wants a camera on some paths
        cd = bpy.data.cameras.new("FP_Cam")
        cam = bpy.data.objects.new("FP_Cam", cd)
        scene.collection.objects.link(cam)
        scene.camera = cam
    scene.cycles.samples = 1


def add_before(scene, out_dir, look):
    nt = scene.compositing_node_group
    src = nt.nodes["Source"]
    fo = nt.nodes.new("CompositorNodeOutputFile")
    fo.name = fo.label = "Before_Out"
    fo.location = (300, 400)
    fo.directory = str(out_dir).rstrip("/") + "/"
    fo.file_name = ""
    fo.format.media_type = "IMAGE"
    fo.format.file_format = "PNG"
    fo.format.color_mode = "RGB"
    fo.format.color_depth = "8"
    it = fo.file_output_items.new("RGBA", "before")
    it.save_as_render = True
    it.override_node_format = True
    f = it.format
    f.media_type = "IMAGE"
    f.file_format = "PNG"
    f.color_mode = "RGB"
    f.color_depth = "8"
    f.color_management = "OVERRIDE"
    film._set_enum(f.view_settings, "view_transform", "AgX")
    vs_look = look or "None"
    try:
        f.view_settings.look = vs_look
    except TypeError:
        film._set_enum(f.view_settings, "look", "None")
    f.view_settings.exposure = scene.view_settings.exposure
    f.view_settings.gamma = 1.0
    nt.links.new(film.find_output(src, "combined"), fo.inputs["before"])
    return fo


def collect(out_dir, key, dest):
    """File Output writes <key><frame>.png; move it to dest."""
    cands = sorted(f for f in os.listdir(out_dir) if f.startswith(key) and f.endswith(".png")
                   and (f[len(key):-4].isdigit() or f == key + ".png"))
    if not cands:
        print(f"[film_post] WARNING: no output for {key} in {out_dir}")
        return None
    src = os.path.join(out_dir, cands[-1])
    os.replace(src, dest)
    for extra in cands[:-1]:
        os.remove(os.path.join(out_dir, extra))
    return dest


def to_jpg(png):
    import OpenImageIO as oiio
    buf = oiio.ImageBuf(png)
    jpg = os.path.splitext(png)[0] + ".jpg"
    buf.specmod().attribute("Compression", "jpeg:95")
    buf.write(jpg)
    return jpg


# ------------------------------------------------------------------------------ contact sheet
def contact_sheet(bd_dir, out_png, title=""):
    import OpenImageIO as oiio
    from OpenImageIO import ImageBufAlgo as A
    names = film.STAGES + film.ISOS
    tiles = [(n, os.path.join(bd_dir, n + ".png")) for n in names if os.path.exists(os.path.join(bd_dir, n + ".png"))]
    if not tiles:
        return None
    first = oiio.ImageBuf(tiles[0][1])
    w0, h0 = first.spec().width, first.spec().height
    cols = 4
    tw = 480
    th = int(round(tw * h0 / w0))
    pad, lab = 6, 26
    rows = (len(tiles) + cols - 1) // cols
    W = cols * tw + (cols + 1) * pad
    H = rows * (th + lab) + (rows + 1) * pad + (34 if title else 0)
    sheet = oiio.ImageBuf(oiio.ImageSpec(W, H, 3, oiio.UINT8))
    A.fill(sheet, (0.09, 0.09, 0.09))
    y0 = 34 if title else 0
    labels = []
    if title:
        labels.append((pad, H - 24, title, 20))
    for i, (n, p) in enumerate(tiles):
        r, c = divmod(i, cols)
        x = pad + c * (tw + pad)
        y = y0 + pad + r * (th + lab + pad)
        src = oiio.ImageBuf(p)
        small = A.resize(src, roi=oiio.ROI(0, tw, 0, th, 0, 1, 0, 3))
        A.paste(sheet, x, y + lab, 0, 0, small)
        labels.append((x + 3, H - (y + 19), n, 16))
    sheet.write(out_png)
    draw_labels(out_png, labels)
    return out_png


def draw_labels(png, labels):
    """Text onto a PNG with Blender's own font engine (OIIO here has no FreeType).
    labels: (x, y_from_bottom, text, size_px)."""
    try:
        import blf
        import imbuf
        ib = imbuf.load(png)
        fid = 0
        with blf.bind_imbuf(fid, ib):
            blf.color(fid, 0.93, 0.93, 0.93, 1.0)
            for (x, y, text, size) in labels:
                blf.size(fid, size)
                blf.position(fid, x, y, 0)
                blf.draw_buffer(fid, text)
        imbuf.write(ib, filepath=png)
    except Exception as e:
        print("[film_post] labels skipped:", e)


# ------------------------------------------------------------------------------ main work
def process(exr, args, overrides):
    t0 = _time.time()
    info = exr_info(exr)
    meta = info["meta"]
    tm = args.time or meta.get("time") or None
    if tm not in film.LOOKS:
        raise ValueError(f"{exr}: no --time given and none stored in the EXR header (meta={meta})")
    exposure = args.exposure if args.exposure is not None else meta.get("exposure", FALLBACK_EXPOSURE[tm])
    stem = args.name if (args.name and not os.path.isdir(args.exr)) else os.path.splitext(os.path.basename(exr))[0]
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    scene = setup_scene(info["width"], info["height"])
    film.build_film(scene, tm, source=os.path.abspath(exr), overrides=overrides, exposure=exposure)
    if str(meta.get("frame", "")).isdigit():      # film frame (render_film): grain seeded per frame
        film.set_grain_seed(int(meta["frame"]))
    src = scene.compositing_node_group.nodes["Source"]
    print("[film_post] passes:", [s.name for s in src.outputs if s.enabled])
    bd_dir = os.path.join(out, stem + "_breakdown")
    tmp = os.path.join(out, "_film_tmp_" + stem)
    os.makedirs(tmp, exist_ok=True)
    if args.breakdown:
        os.makedirs(bd_dir, exist_ok=True)
        film.build_breakdown(scene, exr, tmp, tm, exposure, denoise=not args.nodenoise)
    if args.before:
        add_before(scene, tmp, meta.get("look", "None"))
    ensure_camera(scene)
    png = os.path.join(out, stem + ".png")
    scene.render.filepath = png
    t1 = _time.time()
    bpy.ops.render.render(write_still=True)
    t_comp = _time.time() - t1
    written = [png]
    if args.before:
        p = collect(tmp, "before", os.path.join(out, stem + "_before.png"))
        if p:
            written.append(p)
    if args.breakdown:
        for k in film.STAGES[:-1] + film.ISOS:
            collect(tmp, k, os.path.join(bd_dir, k + ".png"))
        shutil.copyfile(png, os.path.join(bd_dir, "08_final_film.png"))
        sheet = contact_sheet(bd_dir, os.path.join(out, stem + "_breakdown_sheet.png"),
                              title=f"{stem}  -  frame breakdown ({tm})")
        written.append(sheet)
        try:
            v = verify_sum(exr)
            for ref, d in v.items():
                print(f"[film_post] 07 sum-of-passes vs {ref}: mean |err| {100 * d['mean_rel']:.3f} %, "
                      f"signed {100 * d['mean_signed']:+.3f} %; without top 0.1 % px: "
                      f"{100 * d['mean_rel_nohot']:.2f} % / {100 * d['mean_signed_nohot']:+.2f} %")
        except Exception as e:
            print("[film_post] verify failed:", e)
    shutil.rmtree(tmp, ignore_errors=True)
    if args.jpg:
        for p in list(written):
            if p and p.endswith(".png"):
                written.append(to_jpg(p))
    print(f"[film_post] {os.path.basename(exr)} ({info['width']}x{info['height']}, time={tm}, "
          f"exposure={exposure:+.2f}): compositor {t_comp:.1f}s, total {_time.time() - t0:.1f}s")
    for p in written:
        print("   ->", p)
    return written


# ------------------------------------------------------------------------------ self-test
def selftest(out):
    """Synthetic 2560x1440 frames through single film stages; prints measured numbers."""
    import OpenImageIO as oiio
    os.makedirs(out, exist_ok=True)
    W, H = 2560, 1440

    def make(path, img):
        spec = oiio.ImageSpec(W, H, 4, oiio.FLOAT)
        buf = oiio.ImageBuf(spec)
        rgba = np.concatenate([img, np.ones((H, W, 1), np.float32)], axis=2)
        buf.set_pixels(oiio.ROI(), rgba)
        buf.specmod().attribute("Note", "film:time=day;exposure=0.0;look=None")
        buf.write(path)

    def run(src, overrides, tag):
        scene = setup_scene(W, H)
        film.build_film(scene, "day", source=src, overrides=dict(film.NEUTRAL, **overrides), exposure=0.0)
        ensure_camera(scene)
        ims = scene.render.image_settings
        ims.media_type = "IMAGE"
        ims.file_format = "OPEN_EXR"
        ims.color_depth = "32"
        ims.exr_codec = "ZIP"
        ims.color_mode = "RGBA"
        p = os.path.join(out, f"selftest_{tag}.exr")
        scene.render.filepath = p
        bpy.ops.render.render(write_still=True)
        return oiio.ImageBuf(p).get_pixels(oiio.FLOAT)[..., :3]

    def centroid(img, x0, x1, y0, y1, c):
        a = img[y0:y1, x0:x1, c]
        a = a - np.median(a)
        a = np.clip(a, 0, None)
        ys, xs = np.mgrid[y0:y1, x0:x1]
        s = a.sum()
        return (xs * a).sum() / s, (ys * a).sum() / s

    # 1) CA + vignette: grey field with 3x3 white dots in the centre and at the corners
    img = np.full((H, W, 3), 0.18, np.float32)
    dots = [(W // 2, H // 2), (40, 40), (W - 41, H - 41)]
    for (x, y) in dots:
        img[y - 1:y + 2, x - 1:x + 2] = 2.0
    p = os.path.join(out, "selftest_dots.exr")
    make(p, img)
    o = run(p, dict(ca_px=film.LOOKS["day"]["ca_px"]), "ca")
    res = {}
    for (x, y) in dots:
        cr = centroid(o, x - 8, x + 9, y - 8, y + 9, 0)
        cb = centroid(o, x - 8, x + 9, y - 8, y + 9, 2)
        res[(x, y)] = float(np.hypot(cr[0] - cb[0], cr[1] - cb[1]))
    print("[selftest] CA R-B split px (centre, corner, corner):", ["%.3f" % v for v in res.values()],
          "target", film.LOOKS["day"]["ca_px"], "x corner-dot radius ratio",
          "%.3f" % (np.hypot(W / 2 - 40, H / 2 - 40) / np.hypot(W / 2, H / 2)))
    for t in film.LOOKS:
        o = run(p, dict(vignette_stops=film.LOOKS[t]["vignette_stops"],
                        vignette_power=film.LOOKS[t]["vignette_power"]), "vig_" + t)
        c = o[H // 2 + 20, W // 2 + 20, 1]
        k = o[3, 3, 1]
        e = o[H // 2, 3, 1]
        print(f"[selftest] vignette {t}: corner {np.log2(k / c):+.3f} stops, mid-edge {np.log2(e / c):+.3f} stops "
              f"(target -{film.LOOKS[t]['vignette_stops']})")
    # 2) bloom energy: black field, one 9x9 block of 100 (norm)
    img = np.zeros((H, W, 3), np.float32)
    img[H // 2 - 4:H // 2 + 5, W // 2 - 4:W // 2 + 5] = 100.0
    p2 = os.path.join(out, "selftest_spot.exr")
    make(p2, img)
    for kind, key in (("Fog Glow", "bloom"), ("Bloom", "halo")):
        s = 0.5
        ov = {f"{key}_strength": s, f"{key}_threshold": 5.0, f"{key}_max": 1e6, f"{key}_size": 0.5}
        o = run(p2, ov, "energy_" + key)
        ratio = o.sum() / img.sum()
        core = o[H // 2, W // 2, 1] / 100.0
        # out = in + s*(G/gain - Hl); Hl = (in - threshold-ish) ; infer measured G/Hl
        print(f"[selftest] {kind}: energy out/in {ratio:.4f} (1 = conserving), core kept {core:.3f}, "
              f"implied glare gain {1 + (ratio - 1) / s * (100.0 / 95.0):.4f} x GLARE_GAIN[{kind!r}]="
              f"{film.GLARE_GAIN[kind]}")
    for f in os.listdir(out):
        if f.startswith("selftest_") and f.endswith(".exr"):
            os.remove(os.path.join(out, f))


def main():
    args = parse_args()
    overrides = parse_overrides(args.set)
    if args.neutral:
        overrides = dict(film.NEUTRAL, **overrides)
    if args.selftest:
        selftest(os.path.abspath(args.out))
        return
    if not args.exr:
        raise SystemExit("--exr is required")
    if os.path.isdir(args.exr):
        exrs = sorted(os.path.join(args.exr, f) for f in os.listdir(args.exr) if f.lower().endswith(".exr"))
    else:
        exrs = [args.exr]
    if not exrs:
        raise SystemExit(f"no EXR in {args.exr}")
    for exr in exrs:
        process(exr, args, overrides)


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        print(e)
        sys.stdout.flush()
        os._exit(2)
    except Exception:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
    sys.stdout.flush()
    os._exit(0)
