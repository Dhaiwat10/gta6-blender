"""Numeric parity check between two renders of the same frame (e.g. local Metal vs remote OptiX),
and an integrity check for a folder of pulled EXRs. No bpy: run it with Blender's bundled Python,
which has numpy and OpenImageIO:

  macOS : PY=/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13
  Linux : PY=$(ls -d ~/blender/blender-5.3.0-linux-x64/5.3/python/bin/python3* | head -1)

  $PY scripts/remote/compare_frames.py A.exr B.exr                 # one pair (A = reference)
  $PY scripts/remote/compare_frames.py renders/parity/metal renders/parity/optix   # same names in 2 dirs
      [--heatmap DIR]   write <name>_diff.png (|log2 ratio|, 0 = black, >= 1 stop = white)
      [--json FILE]     write the numbers
  $PY scripts/remote/compare_frames.py --check renders/film/exr [--quick]
      every *.exr opens, has a Combined pass, no NaN/Inf (--quick: headers only)

Compared: the beauty (ViewLayer.Combined RGB, scene-linear, before the AgX view transform) of a
multilayer EXR, or RGB of any single-layer image. Numbers per pair:
  mean_abs_rel   mean |A-B| / mean(A)                       overall difference (noise + bias)
  bias_rel R,G,B (mean B - mean A) / mean A, per channel     systematic shift: should be ~0
  p99_abs_rel    99th percentile of |A-B| / mean(A)
  mean_stops / p99_stops   |log2((B+e)/(A+e))| with e = 1% of mean(A) luminance (exposure-fair:
                 dark and bright regions count alike; 0.1 stop is hard to see, 0.5 is obvious)
Verdict MATCH when |bias| <= 1% in every channel, mean_abs_rel <= 3% and p99_stops <= 0.5
(adjust with --max-bias, --max-mean, --max-p99-stops). Different GPUs never give bit-identical
noise; a missing texture, wrong sky, wrong exposure or a different denoiser shows up as bias or a
large p99, while device noise stays small and unbiased.
"""
import argparse
import json
import os
import sys

import numpy as np
import OpenImageIO as oiio


def read_rgb(path):
    """float32 HxWx3 of the Combined pass (multilayer EXR) or the first 3 channels."""
    inp = oiio.ImageInput.open(path)
    if inp is None:
        raise IOError("cannot open %s: %s" % (path, oiio.geterror()))
    try:
        sub = 0
        fallback = None
        while inp.seek_subimage(sub, 0):
            spec = inp.spec()
            names = list(spec.channelnames)
            for pref in ("ViewLayer.Combined.", "Combined.", ""):
                want = [pref + c for c in "RGB"]
                if all(w in names for w in want):
                    idx = [names.index(w) for w in want]
                    if pref or fallback is None:
                        lo, hi = min(idx), max(idx) + 1
                        px = inp.read_image(sub, 0, lo, hi, "float")
                        if px is None:
                            raise IOError("read failed %s: %s" % (path, inp.geterror()))
                        px = np.asarray(px).reshape(spec.height, spec.width, hi - lo)
                        rgb = np.ascontiguousarray(px[..., [i - lo for i in idx]], dtype=np.float32)
                        if pref:
                            return rgb
                        fallback = rgb
            sub += 1
        if fallback is not None:
            return fallback
        inp.seek_subimage(0, 0)
        spec = inp.spec()
        if spec.nchannels >= 3:
            px = np.asarray(inp.read_image(0, 0, 0, 3, "float")).reshape(spec.height, spec.width, 3)
            return np.ascontiguousarray(px, dtype=np.float32)
        raise ValueError("%s: no RGB / Combined channels" % path)
    finally:
        inp.close()


def lum(rgb):
    return rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722


def compare(a_path, b_path, heatmap_dir=None):
    a, b = read_rgb(a_path), read_rgb(b_path)
    if a.shape != b.shape:
        raise ValueError("size differs: %s %s vs %s %s" % (a_path, a.shape[:2], b_path, b.shape[:2]))
    fin = np.isfinite(a).all(-1) & np.isfinite(b).all(-1)
    a, b = np.where(fin[..., None], a, 0), np.where(fin[..., None], b, 0)
    ma = float(lum(a).mean()) or 1e-12
    d = np.abs(a - b)
    dl = d.mean(-1)
    eps = 0.01 * ma
    stops = np.abs(np.log2((np.maximum(lum(b), 0) + eps) / (np.maximum(lum(a), 0) + eps)))
    chan_mean_a = a.reshape(-1, 3).mean(0)
    chan_mean_b = b.reshape(-1, 3).mean(0)
    res = dict(a=a_path, b=b_path, size="%dx%d" % (a.shape[1], a.shape[0]),
               nonfinite_pixels=int((~fin).sum()),
               mean_lum_a=ma, mean_lum_b=float(lum(b).mean()),
               mean_abs_rel=float(dl.mean() / ma),
               p99_abs_rel=float(np.percentile(dl, 99) / ma),
               max_abs=float(d.max()),
               bias_rel=[float((chan_mean_b[c] - chan_mean_a[c]) / (chan_mean_a[c] or 1e-12)) for c in range(3)],
               mean_stops=float(stops.mean()), p99_stops=float(np.percentile(stops, 99)),
               frac_over_quarter_stop=float((stops > 0.25).mean()))
    if heatmap_dir:
        os.makedirs(heatmap_dir, exist_ok=True)
        img = np.ascontiguousarray(np.clip(stops, 0, 1)[..., None].repeat(3, -1), dtype=np.float32)
        out = os.path.join(heatmap_dir, os.path.splitext(os.path.basename(a_path))[0] + "_diff.png")
        spec = oiio.ImageSpec(img.shape[1], img.shape[0], 3, "uint8")
        o = oiio.ImageOutput.create(out)
        o.open(out, spec)
        o.write_image(img)
        o.close()
        res["heatmap"] = out
    return res


def verdict(r, a):
    bad = []
    if max(abs(x) for x in r["bias_rel"]) > a.max_bias:
        bad.append("bias %s" % ", ".join("%+.2f%%" % (100 * x) for x in r["bias_rel"]))
    if r["mean_abs_rel"] > a.max_mean:
        bad.append("mean %.2f%%" % (100 * r["mean_abs_rel"]))
    if r["p99_stops"] > a.max_p99_stops:
        bad.append("p99 %.2f stops" % r["p99_stops"])
    if r["nonfinite_pixels"]:
        bad.append("%d NaN/Inf pixels" % r["nonfinite_pixels"])
    return ("MATCH", []) if not bad else ("DIFFERENT", bad)


def check_dir(d, quick):
    files = sorted(f for f in os.listdir(d) if f.lower().endswith(".exr"))
    bad = []
    for f in files:
        p = os.path.join(d, f)
        try:
            if quick:
                i = oiio.ImageInput.open(p)
                if i is None:
                    raise IOError(oiio.geterror())
                i.close()
            else:
                rgb = read_rgb(p)
                if not np.isfinite(rgb).all():
                    raise ValueError("%d non-finite values" % int((~np.isfinite(rgb)).sum()))
        except Exception as e:
            bad.append((f, str(e)))
            print("BAD  %s: %s" % (f, e))
    print("checked %d EXR in %s: %d OK, %d bad%s" % (len(files), d, len(files) - len(bad), len(bad),
                                                     " (headers only)" if quick else ""))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a", nargs="?")
    ap.add_argument("b", nargs="?")
    ap.add_argument("--check", default=None, help="integrity check of every EXR in this folder")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--heatmap", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--max-bias", type=float, default=0.01)
    ap.add_argument("--max-mean", type=float, default=0.03)
    ap.add_argument("--max-p99-stops", type=float, default=0.5)
    a = ap.parse_args()
    if a.check:
        return check_dir(a.check, a.quick)
    if not (a.a and a.b):
        ap.error("give two images, two folders, or --check DIR")
    if os.path.isdir(a.a):
        names = sorted(set(f for f in os.listdir(a.a) if f.lower().endswith((".exr", ".png")))
                       & set(os.listdir(a.b)))
        if not names:
            raise SystemExit("no common image names in %s and %s" % (a.a, a.b))
        pairs = [(os.path.join(a.a, n), os.path.join(a.b, n)) for n in names]
    else:
        pairs = [(a.a, a.b)]
    results, worst = [], 0
    print("%-28s %10s %9s %9s %9s %9s  %-26s %s" % ("frame", "size", "mean%", "p99%", "meanStop", "p99Stop",
                                                    "bias R/G/B %", "verdict"))
    for pa, pb in pairs:
        r = compare(pa, pb, a.heatmap)
        v, why = verdict(r, a)
        r["verdict"], r["why"] = v, why
        results.append(r)
        worst = max(worst, 0 if v == "MATCH" else 1)
        print("%-28s %10s %9.3f %9.3f %9.3f %9.3f  %-26s %s%s" % (
            os.path.basename(pa)[:28], r["size"], 100 * r["mean_abs_rel"], 100 * r["p99_abs_rel"], r["mean_stops"],
            r["p99_stops"], "/".join("%+.2f" % (100 * x) for x in r["bias_rel"]), v,
            (" (" + "; ".join(why) + ")") if why else ""))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(results, f, indent=1)
    return worst


if __name__ == "__main__":
    sys.exit(main())
