"""Clean copies of the Poly Haven skies for sky.py's 'hdri' mode (no Blender needed):

    "/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13" scripts/hdri_prep.py

For each time in textures/hdri_info.json:
  * the photographed sun (pixels within SUN_MASK_DEG of the sun centre) is replaced by the
    surrounding sky (Laplace fill), so Sun_Key alone carries direct light - no double sun;
  * golden: the moon (compact disc at ~20 deg elevation, east) is painted out the same way;
  * writes textures/hdri_<time>_clean.exr (half float, same orientation as the source) and prints
    the photometry used to calibrate sky.HDRI (all values x suggested_strength, HDRI units).
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import OpenImageIO as oiio

ROOT = Path(__file__).resolve().parent.parent
TEX = ROOT / "textures"
SUN_MASK_DEG = 2.5
MOON_MASK_DEG = 1.2
LUM = np.array([0.2126, 0.7152, 0.0722], np.float32)


def read(p):
    inp = oiio.ImageInput.open(str(p))
    spec = inp.spec()
    px = inp.read_image(0, 0, 0, 3, oiio.FLOAT)
    inp.close()
    return np.asarray(px, np.float32).reshape(spec.height, spec.width, 3)


def write(p, px):
    H, W, _ = px.shape
    spec = oiio.ImageSpec(W, H, 3, oiio.HALF)
    spec.attribute("compression", "zip")
    tmp = str(p) + ".tmp.exr"
    out = oiio.ImageOutput.create(tmp)
    out.open(tmp, spec)
    out.write_image(px.astype(np.float32))
    out.close()
    Path(tmp).replace(p)


def dirs(H, W):
    el = (90.0 - (np.arange(H) + 0.5) / H * 180.0)[:, None] * np.ones((1, W))   # row 0 = zenith
    az = ((np.arange(W) + 0.5) / W * 360.0)[None, :] * np.ones((H, 1))           # image azimuth
    e, a = np.radians(el), np.radians(az)
    return el, np.stack([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)], -1)


def vec(az_deg, el_deg):
    e, a = math.radians(el_deg), math.radians(az_deg)
    return np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])


def laplace_fill(px, mask, iters=600):
    """Fill px[mask] smoothly from its border (Jacobi on the bounding crop, wraps in u)."""
    rows, cols = np.nonzero(mask)
    r0, r1 = max(rows.min() - 3, 1), min(rows.max() + 4, px.shape[0] - 1)
    cols_u = np.unique(cols)
    W = px.shape[1]
    if cols_u.max() - cols_u.min() > W / 2:      # wraps around u = 0
        shift = W // 2
        px = np.roll(px, shift, 1); mask = np.roll(mask, shift, 1)
        out = laplace_fill(px, mask, iters)
        return np.roll(out, -shift, 1)
    c0, c1 = max(cols.min() - 3, 1), min(cols.max() + 4, W - 1)
    sub = px[r0 - 1:r1 + 1, c0 - 1:c1 + 1].copy()
    m = mask[r0 - 1:r1 + 1, c0 - 1:c1 + 1]
    ring = (~m) & (np.roll(m, 1, 0) | np.roll(m, -1, 0) | np.roll(m, 1, 1) | np.roll(m, -1, 1))
    sub[m] = np.median(sub[ring], 0)
    for _ in range(iters):
        avg = 0.25 * (np.roll(sub, 1, 0) + np.roll(sub, -1, 0) + np.roll(sub, 1, 1) + np.roll(sub, -1, 1))
        sub[m] = avg[m]
    out = px.copy()
    out[r0 - 1:r1 + 1, c0 - 1:c1 + 1] = sub
    return out


def box(img, k):
    """Separable box blur (wrapping) of a 2-D array."""
    c = np.cumsum(np.pad(img, ((k, k), (0, 0)), mode="edge"), 0)
    img = (c[2 * k:] - np.vstack([np.zeros((1, img.shape[1])), c[:-2 * k - 1]])) / (2 * k + 1)
    c = np.cumsum(np.pad(img, ((0, 0), (k, k)), mode="wrap"), 1)
    return (c[:, 2 * k:] - np.hstack([np.zeros((img.shape[0], 1)), c[:, :-2 * k - 1]])) / (2 * k + 1)


def find_moon(px, el, D, sun):
    lum = px @ LUM
    bg = box(lum, 20)
    ratio = lum / np.maximum(bg, 1e-6)
    cand = (el > 8) & (el < 45) & (D @ sun < math.cos(math.radians(20)))
    ratio[~cand] = 0
    i = np.unravel_index(np.argmax(ratio), ratio.shape)
    return i, float(ratio[i]), float(lum[i])


def photometry(px, el, D, sun, st):
    H, W, _ = px.shape
    dOm = (2 * math.pi / W) * (math.pi / H) * np.cos(np.radians(el))
    up = el > 0
    lum = px @ LUM * st
    E_h = float((lum * np.maximum(D[..., 2], 0) * up * dOm).sum())
    cs = D @ sun
    far = cs < math.cos(math.radians(8))
    cloud = float(np.percentile(lum[up & far & (el > 3)], 99.7))
    band = (el > 40) & (el < 50)
    blue = band & (px[..., 2] > 1.15 * px[..., 0])
    sky45 = float(np.median(lum[blue])) if blue.sum() > 100 else float(np.median(lum[band]))
    below = float(np.mean(lum[(el < -2) & (el > -20)]))
    return dict(E_sky_h=E_h, cloud_top=cloud, sky45=sky45, blue_frac45=float(blue.sum() / band.sum()), below=below)


def main(times=("day", "golden", "dusk")):
    info = json.load(open(TEX / "hdri_info.json"))
    res = {}
    for tm in times:
        h = info[tm]
        src = ROOT / h["file"]
        px = read(src)
        H, W, _ = px.shape
        el, D = dirs(H, W)
        st = h["suggested_strength"]
        sun = vec(h["sun_u"] * 360.0, h["sun_elevation_deg"])
        lum0 = px @ LUM
        cs = D @ sun
        smask = cs > math.cos(math.radians(SUN_MASK_DEG))
        peak = float(lum0[smask].max())
        clean = px
        if h["sun_elevation_deg"] > 0 and tm != "dusk":
            clean = laplace_fill(px, smask)
        dOm = (2 * math.pi / W) * (math.pi / H) * np.cos(np.radians(el))
        sun_px = (px - clean) * (np.maximum(cs, 0) * dOm)[..., None]
        E_sun_n = sun_px.sum((0, 1)) * st
        moon = None
        if tm == "golden":
            (r, c), ratio, ml = find_moon(clean, el, D, sun)
            m_el, m_az = el[r, c], (c + 0.5) / W * 360.0
            bearing = (m_az - 90.0 + h["mapping_z_rotation_deg"]) % 360.0
            moon = dict(row=int(r), col=int(c), elev=round(float(m_el), 2), bearing=round(bearing, 1), contrast=round(ratio, 2), lum=round(ml * st, 3))
            if ratio > 1.3:
                mmask = (D @ D[r, c]) > math.cos(math.radians(MOON_MASK_DEG))
                clean = laplace_fill(clean, mmask)
        ph = photometry(clean, el, D, sun, st)
        out = TEX / f"hdri_{tm}_clean.exr"
        write(out, clean)
        res[tm] = dict(sun_peak=round(peak * st, 1), sun_irr_hdri=round(float(E_sun_n @ LUM), 3),
                       sun_col_hdri=tuple(round(float(x), 3) for x in E_sun_n / max(E_sun_n.max(), 1e-9)),
                       moon=moon, **{k: round(v, 4) for k, v in ph.items()})
        print(f"[hdri_prep] {tm}: wrote {out.name}  {json.dumps(res[tm])}", flush=True)
    return res


if __name__ == "__main__":
    main(tuple(sys.argv[1:]) or ("day", "golden", "dusk"))
