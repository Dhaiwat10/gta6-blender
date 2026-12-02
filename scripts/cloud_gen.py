"""Procedural cumulus density grids -> OpenVDB (numpy + openvdb only, no bpy).

Runs inside Blender's Python *or* Blender's bundled interpreter directly:
    "/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13" scripts/cloud_gen.py [name ...]
Writes ROOT/textures/clouds/<name>.vdb with two float grids (saved as half):
    density  0..~1  (multiply by the material's extinction, 1/m)
    ambient  0..1   precomputed sky-visibility (exp(-optical depth) toward up/sides),
                    used by the cloud shader as a cheap multiple-scattering / ambient term
Local frame of every cloud: origin at the centre of its flat base, base at z = 0, metres.

How a cloud is built (the way real cumulus is):
  1. bubbles: a flat layer of base puffs whose spheres are cut by the condensation level,
     rising thermal towers (stacks of shrinking spheres with drift / shear), then two levels
     of cauliflower child bubbles sprouting from the upper hemispheres;
  2. smooth union (log-sum-exp, small k so creases between turrets survive) -> signed distance;
  3. flat base: intersect with the half-space above a barely-rippled condensation level;
  4. displace the distance with Perlin fbm (lumps) + three octaves of squared Worley F1
     (rounded billows with creases), weaker near the base;
  5. distance -> density with a thin crisp falloff, then erode the thin edge region with
     high-frequency billow noise (wisps), density rising with height (adiabatic LWC).
"""
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLOUD_DIR = ROOT / "textures" / "clouds"

NOISE_N = 128          # tileable noise texture size (texels per side)
NOISE_SEED = 7
SIGMA_REF = 0.04       # 1/m, reference extinction used to precompute the ambient grid
AMBIENT_DEPTH_DIRS = ((0, 0, 1, 0.5), (1, 0, 0, 0.125), (-1, 0, 0, 0.125), (0, 1, 0, 0.125), (0, -1, 0, 0.125))
AMBIENT_SOFTEN = 0.12
FEATHER = 0.10        # fringe width as a fraction of the cloud's smaller semi-axis
EROSION = 1.1         # strength of the high-frequency erosion in the fringe  # ambient = exp(-AMBIENT_SOFTEN * tau): multiple scattering diffuses deep

# name: kind, footprint semi-axes (a, b) m, height m, voxel m, seed
CLOUDS = {
    # fair-weather cumulus humilis: wider than tall (2:1 .. 4:1), flat bases; scaled per instance
    "cu_humilis_a":   dict(kind="humilis",   a=260, b=200, h=200,  vs=3.0,  seed=11),
    "cu_humilis_b":   dict(kind="humilis",   a=380, b=270, h=260,  vs=3.5,  seed=23),
    "cu_humilis_c":   dict(kind="humilis",   a=330, b=180, h=150,  vs=3.0,  seed=29),
    "cu_humilis_d":   dict(kind="humilis",   a=450, b=300, h=230,  vs=4.0,  seed=31),
    "cu_humilis_e":   dict(kind="humilis",   a=220, b=170, h=170,  vs=2.5,  seed=43),
    "cu_humilis_f":   dict(kind="humilis",   a=520, b=260, h=280,  vs=4.0,  seed=47),
    "cu_mediocris_a": dict(kind="mediocris", a=600, b=450, h=850,  vs=5.5,  seed=37),
    "cu_mediocris_b": dict(kind="mediocris", a=850, b=560, h=1250, vs=7.0,  seed=41),
    "cu_congestus_a": dict(kind="congestus", a=1450, b=1200, h=3600, vs=12.0, seed=53),
    "cu_congestus_b": dict(kind="congestus", a=2000, b=1500, h=5000, vs=15.0, seed=67),
}


# --------------------------------------------------------------------------- noise textures
def _fade(t):
    return t * t * t * (t * (t * 6 - 15) + 10)


def perlin_tex(n, f, seed):
    """Tileable 3D gradient noise, n^3 texels, f lattice cells per tile, range ~[-1,1]."""
    rng = np.random.default_rng(seed)
    g = rng.normal(size=(f, f, f, 3)).astype(np.float32)
    g /= np.linalg.norm(g, axis=-1, keepdims=True)
    ax = (np.arange(n, dtype=np.float32) + 0.5) * f / n
    i0 = np.floor(ax).astype(np.int32)
    t = ax - i0
    X, Y, Z = np.meshgrid(np.arange(n), np.arange(n), np.arange(n), indexing="ij")
    ix, iy, iz = i0[X], i0[Y], i0[Z]
    tx, ty, tz = t[X], t[Y], t[Z]
    out = np.zeros((n, n, n), np.float32)
    u, v, w = _fade(tx), _fade(ty), _fade(tz)
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                gg = g[(ix + dx) % f, (iy + dy) % f, (iz + dz) % f]
                dot = gg[..., 0] * (tx - dx) + gg[..., 1] * (ty - dy) + gg[..., 2] * (tz - dz)
                wx = u if dx else 1 - u
                wy = v if dy else 1 - v
                wz = w if dz else 1 - w
                out += wx * wy * wz * dot
    return out * 1.6


def worley_tex(n, f, seed):
    """Tileable Worley F1 distance (in cell units, ~0..1), n^3 texels, f cells per tile."""
    rng = np.random.default_rng(seed)
    pts = rng.random((f, f, f, 3)).astype(np.float32)
    ax = (np.arange(n, dtype=np.float32) + 0.5) * f / n
    X, Y, Z = np.meshgrid(ax, ax, ax, indexing="ij")
    cx, cy, cz = np.floor(X).astype(np.int32), np.floor(Y).astype(np.int32), np.floor(Z).astype(np.int32)
    best = np.full((n, n, n), 9.0, np.float32)
    for ox in (-1, 0, 1):
        for oy in (-1, 0, 1):
            for oz in (-1, 0, 1):
                nx_, ny_, nz_ = cx + ox, cy + oy, cz + oz
                p = pts[nx_ % f, ny_ % f, nz_ % f]
                d2 = (nx_ + p[..., 0] - X) ** 2 + (ny_ + p[..., 1] - Y) ** 2 + (nz_ + p[..., 2] - Z) ** 2
                np.minimum(best, d2, out=best)
    return np.clip(np.sqrt(best), 0.0, 1.0)


class NoiseBank:
    """Precomputed tileable textures sampled trilinearly with wrap (the game-engine approach)."""

    def __init__(self, n=NOISE_N, seed=NOISE_SEED):
        t = time.time()
        self.n = n
        fb = np.zeros((n, n, n), np.float32)
        amp, tot = 1.0, 0.0
        for o, f in enumerate((4, 8, 16, 32)):
            fb += amp * perlin_tex(n, f, seed + o)
            tot += amp
            amp *= 0.5
        self.perlin = fb / tot                       # ~[-0.7, 0.7]
        self.worley = worley_tex(n, 8, seed + 100)   # 16 texels per cell
        self.worley_b = worley_tex(n, 16, seed + 200)  # 8 texels per cell, for wisps
        print(f"[cloud_gen] noise bank {n}^3 in {time.time() - t:.1f}s")

    def sample(self, tex, x, y, z):
        """Trilinear wrap lookup, x/y/z in texel units (same-shaped arrays)."""
        n = self.n
        x0 = np.floor(x); y0 = np.floor(y); z0 = np.floor(z)
        fx = (x - x0).astype(np.float32); fy = (y - y0).astype(np.float32); fz = (z - z0).astype(np.float32)
        x0 = x0.astype(np.int64) % n; y0 = y0.astype(np.int64) % n; z0 = z0.astype(np.int64) % n
        x1 = (x0 + 1) % n; y1 = (y0 + 1) % n; z1 = (z0 + 1) % n
        c00 = tex[x0, y0, z0] * (1 - fx) + tex[x1, y0, z0] * fx
        c10 = tex[x0, y1, z0] * (1 - fx) + tex[x1, y1, z0] * fx
        c01 = tex[x0, y0, z1] * (1 - fx) + tex[x1, y0, z1] * fx
        c11 = tex[x0, y1, z1] * (1 - fx) + tex[x1, y1, z1] * fx
        c0 = c00 * (1 - fy) + c10 * fy
        c1 = c01 * (1 - fy) + c11 * fy
        return c0 * (1 - fz) + c1 * fz


# --------------------------------------------------------------------------- bubbles
# Massing: a height envelope (broad base dome + rising thermal towers) is filled with big
# bubbles hanging from it (column-filled down to the base), then two levels of cauliflower
# child bubbles are budded onto the exterior surface only.
KIND = {
    #   base dome height frac, towers (n range), tower radius frac of m, tower height frac,
    #   big-bubble radius frac of min(m, H), children per parent, child size ratio
    "humilis":   dict(hbase=0.70, ntow=(4, 7), rtow=(0.30, 0.50), htow=(0.55, 1.0), rA=(0.28, 0.46), lump=0.12, nch=(7, 10), ratio=(0.38, 0.52), shear=0.0),
    "mediocris": dict(lump=0.09, hbase=0.45, ntow=(2, 4), rtow=(0.40, 0.60), htow=(0.65, 1.0), rA=(0.26, 0.36), nch=(7, 10), ratio=(0.36, 0.50), shear=0.06),
    "congestus": dict(lump=0.07, hbase=0.20, ntow=(9, 13), rtow=(0.24, 0.36), htow=(0.30, 0.85), rA=(0.20, 0.28), nch=(7, 10), ratio=(0.34, 0.48), shear=0.08, cap=True),
}


def _union_sdf(points, S):
    """min_i |p - c_i| - r_i for points (N,3) against spheres S (M,4)."""
    S = np.asarray(S)
    d = np.linalg.norm(points[:, None, :] - S[None, :, :3], axis=-1) - S[None, :, 3]
    return d.min(1)


def gen_bubbles(spec):
    rng = np.random.default_rng(spec["seed"])
    k = KIND[spec["kind"]]
    a, b, H = spec["a"], spec["b"], spec["h"]
    m = min(a, b)
    shear_dir = rng.uniform(0, 2 * math.pi)

    towers = []
    for t in range(rng.integers(*k["ntow"])):
        ang = rng.uniform(0, 2 * math.pi)
        if k.get("cap"):
            # towering: central main tower, satellites stepping down outward (pyramid of turrets)
            rad = 0.0 if t == 0 else rng.uniform(0.3, 0.9)
            ht = H if t == 0 else H * float(np.clip(rng.uniform(0.75, 1.0) - 0.75 * rad, 0.22, 0.8))
            R = m * rng.uniform(*k["rtow"]) * (1.3 if t == 0 else rng.uniform(0.75, 1.0))
        else:
            rad = 0.0 if t == 0 else rng.uniform(0.2, 0.62)
            ht = H if t == 0 else H * rng.uniform(*k["htow"])
            R = m * rng.uniform(*k["rtow"]) * (1.0 if t == 0 else rng.uniform(0.75, 1.0))
        cx, cy = math.cos(ang) * rad * a, math.sin(ang) * rad * b
        towers.append((cx, cy, R, ht))
    hb = H * k["hbase"]

    def env(x, y):
        s = np.sqrt((x / a) ** 2 + (y / b) ** 2)
        h = hb * np.clip(1 - s ** 2, 0, None) ** 0.5
        for (cx, cy, R, ht) in towers:
            # shear: tower axis leans downwind with height (approximate by shifting the dome)
            st = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / R
            if k.get("cap"):   # towering: cylinder with a domed cap, slight flare toward the base
                rc = min(R, ht)
                ht_s = (ht - rc) + rc * np.sqrt(np.clip(1 - st ** 2, 0, None))
                skirt = (ht - rc) * np.clip(1 - (st - 1) / 0.7, 0, None) ** 1.6
                h = np.maximum(h, np.where(st < 1, ht_s, skirt))
            else:
                h = np.maximum(h, ht * np.clip(1 - st ** 2.5, 0, None) ** 0.4)
        return h

    S = []
    rbase = min(m, H)
    # level A: big bubbles hanging from the envelope, columns filled down to the base
    nA = int(3.0 * (a * b) / (rbase * np.mean(k["rA"])) ** 2) + 6
    tries = 0
    while len(S) < nA * 4 and tries < nA * 6:
        tries += 1
        u, v = rng.uniform(-1, 1, 2)
        if u * u + v * v > 1:
            continue
        x, y = u * a * 0.92, v * b * 0.92
        e = float(env(x, y))
        if e < 0.15 * rbase:
            continue
        r = rbase * rng.uniform(*k["rA"])
        r = min(r, 0.5 * e + 0.3 * r)
        z = e - r * rng.uniform(0.85, 1.0)
        while True:
            lean = k["shear"] * z
            S.append((x + lean * math.cos(shear_dir), y + lean * math.sin(shear_dir), max(z, 0.35 * r), r))
            z -= r * rng.uniform(0.9, 1.3)
            if z < 0.0:
                break
    S = np.array(S)
    # cauliflower: three levels of children budded on the exterior surface
    allS = [S]
    parents = S
    for lev in (1, 2, 3):
        cand = []
        for (px, py, pz, pr) in parents:
            n = rng.integers(*k["nch"])
            v = rng.normal(size=(n, 3))
            v[:, 2] = np.abs(v[:, 2]) * 1.15 + 0.05
            v /= np.linalg.norm(v, axis=1, keepdims=True)
            cr = pr * rng.uniform(*k["ratio"], size=n)
            c = np.array((px, py, pz)) + v * (pr + cr * rng.uniform(-0.55, -0.15, size=n))[:, None]
            cand.append(np.concatenate([c, cr[:, None]], 1))
        cand = np.concatenate(cand)
        cand = cand[cand[:, 2] - 0.3 * cand[:, 3] > 0]   # nothing hanging below the base
        cur = np.concatenate(allS)
        D = np.concatenate([_union_sdf(cand[i:i + 300, :3], cur) for i in range(0, len(cand), 300)])
        keep = (D > -0.6 * cand[:, 3]) & (D < 0.05 * cand[:, 3])  # sits on the surface, bulging out
        new = cand[keep]
        new = new[new[:, 3] >= 2.2 * spec["vs"]]       # nothing below the grid resolution
        allS.append(new)
        parents = new
    arr = np.concatenate(allS).astype(np.float64)
    keep = np.ones(len(arr), bool)
    order = np.argsort(-arr[:, 3])
    idx = np.arange(len(arr))
    for i in order:
        if not keep[i]:
            continue
        d = np.linalg.norm(arr[:, :3] - arr[i, :3], axis=1)
        keep &= ~((d + arr[:, 3] <= arr[i, 3] * 0.97) & (idx != i))
    return arr[keep]


# --------------------------------------------------------------------------- density grid
def build_density(spec, nb, verbose=True):
    t0 = time.time()
    bub = gen_bubbles(spec)
    a, b, H, vs = spec["a"], spec["b"], spec["h"], spec["vs"]
    m = min(a, b)
    W = 2 * max(a, b)
    rmin = bub[:, 3].min()
    k_smooth = max(0.22 * rmin, 1.0 * vs)
    # displacement amplitudes (m) and cell sizes (m)
    amp_lump, cell_lump = KIND[spec["kind"]]["lump"] * m, 0.9 * m
    oct_ = [(0.11 * m, 0.05 * m), (0.05 * m, 0.025 * m), (max(0.022 * m, 3.0 * vs), 0.012 * m)]  # (cell, amp)
    edge_w = max(2.5 * vs, FEATHER * m)    # feathered fringe instead of a hard iso-surface
    margin = amp_lump + sum(o[1] for o in oct_) + 2 * edge_w
    lo = (bub[:, :3] - bub[:, 3:4]).min(0) - margin
    hi = (bub[:, :3] + bub[:, 3:4]).max(0) + margin
    lo[2] = -2 * vs
    i0 = np.floor(lo / vs).astype(int)
    i1 = np.ceil(hi / vs).astype(int)
    nx, ny, nz = (i1 - i0 + 1)
    if verbose:
        print(f"[cloud_gen] {spec['kind']}: {len(bub)} bubbles, grid {nx}x{ny}x{nz} @ {vs} m, k={k_smooth:.1f}")
    dens = np.zeros((nx, ny, nz), np.float32)
    xs = (np.arange(nx) + i0[0]) * vs
    ys = (np.arange(ny) + i0[1]) * vs
    zs = (np.arange(nz) + i0[2]) * vs
    rng = np.random.default_rng(spec["seed"] + 999)
    offs = rng.uniform(0, NOISE_N, size=(8, 3))
    slab = max(4, int(4e6 // (nx * ny)))
    for z0 in range(0, nz, slab):
        z1 = min(nz, z0 + slab)
        X, Y, Z = np.meshgrid(xs, ys, zs[z0:z1], indexing="ij")
        X = X.astype(np.float32); Y = Y.astype(np.float32); Z = Z.astype(np.float32)
        S = np.zeros(X.shape, np.float32)
        zlo, zhi = zs[z0], zs[z1 - 1]
        reach = 7 * k_smooth
        for (cx, cy, cz, r) in bub:
            if cz + r + reach < zlo or cz - r - reach > zhi:
                continue
            ia = max(0, int((cx - r - reach) / vs) - i0[0]); ib = min(nx, int((cx + r + reach) / vs) - i0[0] + 2)
            ja = max(0, int((cy - r - reach) / vs) - i0[1]); jb = min(ny, int((cy + r + reach) / vs) - i0[1] + 2)
            ka = max(0, int((cz - r - reach) / vs) - i0[2] - z0); kb = min(z1 - z0, int((cz + r + reach) / vs) - i0[2] - z0 + 2)
            if ia >= ib or ja >= jb or ka >= kb:
                continue
            sx, sy, sz = X[ia:ib, ja:jb, ka:kb], Y[ia:ib, ja:jb, ka:kb], Z[ia:ib, ja:jb, ka:kb]
            d = np.sqrt((sx - cx) ** 2 + (sy - cy) ** 2 + (sz - cz) ** 2) - r
            S[ia:ib, ja:jb, ka:kb] += np.exp(np.clip(-d / k_smooth, -30.0, 60.0))
        d = -k_smooth * np.log(S + 1e-20)
        d = np.minimum(d, 1e4)
        h = np.clip(Z / H, 0, 1)
        # flat base at a barely rippled condensation level
        base_ripple = nb.sample(nb.perlin, X / (0.6 * m) * 32 + offs[0, 0], Y / (0.6 * m) * 32 + offs[0, 1], offs[0, 2] + 0 * X) * (0.9 * vs)
        d = np.maximum(d, (base_ripple - Z))
        # displacement: large lumps + billows (squared Worley F1 -> rounded lobes, creased edges)
        wgt = 0.55 + 0.45 * np.clip(Z / (0.10 * H + 1e-6), 0, 1)
        d += amp_lump * nb.sample(nb.perlin, X / cell_lump * 32 + offs[1, 0], Y / cell_lump * 32 + offs[1, 1], Z / cell_lump * 32 + offs[1, 2]) * wgt
        for o, (cell, amp) in enumerate(oct_):
            s = 16.0 / cell
            f1 = nb.sample(nb.worley, X * s + offs[2 + o, 0], Y * s + offs[2 + o, 1], Z * s + offs[2 + o, 2])
            d += amp * (f1 * f1 * 2.0 - 0.6) * wgt
        core = np.clip(-d / edge_w, 0.0, 1.0)
        core = core * core * (3.0 - 2.0 * core)
        # wisps: erode the fringe with two octaves of fine billow noise (stronger on top/sides than the base)
        s1 = 8.0 / max(0.03 * m, 3.0 * vs)
        wf = 0.65 * (1.0 - nb.sample(nb.worley_b, X * s1 + offs[6, 0], Y * s1 + offs[6, 1], Z * s1 + offs[6, 2]))
        s2 = s1 * 2.3
        wf += 0.35 * (1.0 - nb.sample(nb.worley_b, X * s2 + offs[7, 0], Y * s2 + offs[7, 1], Z * s2 + offs[7, 2]))
        ero = EROSION * (0.45 + 0.55 * np.clip(Z / (0.15 * H + 1e-6), 0, 1)) * wf
        dd = np.clip((core - ero * (1.0 - core)) / np.maximum(1.0 - ero * (1.0 - core), 1e-3), 0, 1)
        dd = dd ** 1.3                                                # dense core, thin fringe
        dd = dd * (0.65 + 0.35 * h)                                   # liquid water grows with height
        dd *= np.clip((Z - base_ripple) / (1.5 * vs) + 0.5, 0, 1)     # crisp flat base
        dens[:, :, z0:z1] = dd
    if verbose:
        print(f"[cloud_gen]   density in {time.time() - t0:.1f}s, occupancy {np.mean(dens > 0.01) * 100:.1f}%")
    return dens, i0, vs


def ambient_grid(dens, vs):
    """Sky visibility: weighted exp(-soft*tau) toward +z and the four horizontal directions."""
    amb = np.zeros_like(dens)
    sig = dens * (SIGMA_REF * vs)
    for dx, dy, dz, w in AMBIENT_DEPTH_DIRS:
        axis = 0 if dx else (1 if dy else 2)
        sgn = dx + dy + dz
        a = sig if sgn < 0 else np.flip(sig, axis)
        tau = np.cumsum(a, axis=axis) - 0.5 * a
        if sgn > 0:
            tau = np.flip(tau, axis)
        amb += w * np.exp(-AMBIENT_SOFTEN * tau)
    amb[dens < 1e-3] = 0.0
    return amb


def write_vdb(path, grids, i0, vs):
    import openvdb as vdb
    out = []
    for name, arr in grids.items():
        g = vdb.FloatGrid()
        g.copyFromArray(arr, ijk=tuple(int(v) for v in i0), tolerance=1e-3)
        g.transform = vdb.createLinearTransform(voxelSize=vs)
        g.name = name
        g.gridClass = vdb.GridClass.FOG_VOLUME
        g.saveFloatAsHalf = True
        g.prune(tolerance=1e-3)
        out.append(g)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.vdb")
    vdb.write(str(tmp), grids=out)
    os.replace(tmp, path)        # atomic: a renderer never sees a half-written file
    return out[0].activeVoxelCount()


def build(names=None, nb=None):
    nb = nb or NoiseBank()
    names = names or list(CLOUDS)
    info = {}
    for nm in names:
        spec = CLOUDS[nm]
        t = time.time()
        dens, i0, vs = build_density(spec, nb)
        amb = ambient_grid(dens, vs)
        p = CLOUD_DIR / f"{nm}.vdb"
        nact = write_vdb(p, {"density": dens, "ambient": amb}, i0, vs)
        sz = p.stat().st_size / 1e6
        info[nm] = dict(shape=dens.shape, active=nact, mb=sz)
        print(f"[cloud_gen] wrote {p.name}: {dens.shape}, {nact / 1e6:.2f} M active, {sz:.1f} MB, {time.time() - t:.1f}s")
        del dens, amb
    return info


# --------------------------------------------------------------------------- sky layout
# Trade-wind cumulus field: loose streets along the wind, constant condensation level, log-normal
# sizes, perspective stacking into a band on the horizon; a few mediocris; 2-4 distant congestus.
LAYOUT_SEED = 2026
CLOUD_BASE = 800.0          # m, condensation level (spec cloud base ~700-900 m)
WIND_BEARING = 100.0        # trade wind from ESE: streets run 100 <-> 280 deg
FIELD_RADIUS = 42000.0      # m
NEAR_RADIUS = 12000.0       # individual small clouds inside, bigger/sparser outside
ROW_SPACING = 700.0         # m between streets (near field)
WIDTH_MEDIAN = 600.0        # m, log-normal humilis width (clipped 150 .. 1200 m)
WIDTH_SIGMA = 0.5
GAP_MEAN = 0.40             # mean gap along a street, in cloud widths (exponential)
CONGESTUS = [  # name, bearing, distance, rotation, scale (only far away, on the horizon)
    ("cu_congestus_b", 343, 41000, 20, 1.15),
    ("cu_congestus_a", 302, 47000, 140, 1.25),
    ("cu_congestus_a", 266, 33000, 250, 1.0),     # golden: beside the sun (285)
    ("cu_congestus_b", 72, 52000, 300, 1.1),
]
MEDIOCRIS_COUNT = 9


def make_layout(seed=LAYOUT_SEED):
    """Returns [(cloud, x, y, z, rot_deg, sx, sz)], base z at the condensation level."""
    rng = np.random.default_rng(seed)
    w = math.radians(WIND_BEARING)
    ua = np.array([math.sin(w), math.cos(w)])        # along the street
    va = np.array([math.cos(w), -math.sin(w)])       # across
    hum = [n for n in CLOUDS if CLOUDS[n]["kind"] == "humilis"]
    out = []
    off = -FIELD_RADIUS
    row = 0
    while off < FIELD_RADIUS:
        row += 1
        o = off + rng.normal(0, 0.12 * ROW_SPACING)
        half = math.sqrt(max(FIELD_RADIUS ** 2 - o ** 2, 0))
        t = -half + rng.uniform(0, 2000)
        phase, wl = rng.uniform(0, 2 * math.pi), rng.uniform(5000, 11000)
        while t < half:
            pos = ua * t + va * (o + rng.normal(0, 0.2 * ROW_SPACING))
            r = float(np.hypot(*pos))
            far = max(1.0, r / NEAR_RADIUS)
            width = float(np.clip(math.exp(rng.normal(math.log(WIDTH_MEDIAN), WIDTH_SIGMA)), 150, 1200)) * far ** 0.55
            street = 0.5 + 0.5 * math.sin(t / wl + phase)          # patchy streets
            keep = rng.random() < (0.5 + 0.5 * street) * (1.0 if far == 1.0 else (0.5 if row % 2 else 0.0) + 0.5 / far)
            if keep:
                nm = hum[rng.integers(len(hum))]
                W0 = 2 * CLOUDS[nm]["a"]
                sx = width / W0
                sz = sx * rng.uniform(0.75, 1.1)
                rot = WIND_BEARING + rng.normal(0, 25) + (180 if rng.random() < 0.5 else 0)
                out.append((nm, float(pos[0]), float(pos[1]), CLOUD_BASE + rng.normal(0, 15), float(rot), sx, sz))
            t += width * (1.0 + rng.exponential(GAP_MEAN)) * (far ** 0.3)
        off += ROW_SPACING * rng.uniform(0.85, 1.15)
    for i in range(MEDIOCRIS_COUNT):
        b = math.radians(rng.uniform(0, 360)); d = rng.uniform(9000, 22000)
        nm = "cu_mediocris_a" if i % 2 else "cu_mediocris_b"
        sc = rng.uniform(0.7, 1.1)
        out.append((nm, math.sin(b) * d, math.cos(b) * d, CLOUD_BASE + rng.normal(0, 15), float(rng.uniform(0, 360)), sc, sc * rng.uniform(0.8, 1.0)))
    for nm, brg, d, rot, sc in CONGESTUS:
        b = math.radians(brg)
        out.append((nm, math.sin(b) * d, math.cos(b) * d, CLOUD_BASE, float(rot), sc, sc))
    return out


def layout_stats(L):
    near = [c for c in L if math.hypot(c[1], c[2]) < 10000]
    area = sum(math.pi * CLOUDS[c[0]]["a"] * CLOUDS[c[0]]["b"] * c[5] ** 2 * 0.8 for c in near)
    return dict(n=len(L), cover10km=area / (math.pi * 10000 ** 2))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    build(args or None)
