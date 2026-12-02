"""Little Heron Key - terrain height and land-cover functions (numpy only, no bpy).

Spec: SCENE_SPEC.md section 4. Sea level is z = 0, +X east, +Y north, metres.

Usage from any script (inside or outside Blender):

    import sys, os
    sys.path.insert(0, "<ROOT>/scripts")          # or os.path.dirname(__file__) from scripts/
    import terrain_fn
    z = terrain_fn.height(x, y)                    # floats or numpy arrays (any shape) -> same shape
    m = terrain_fn.land_cover(x, y)                # dict of float32 masks in [0,1] (same shape)
    d = terrain_fn.water_depth(x, y)               # max(0, -height)

Everything is deterministic (fixed hash seeds), vectorised, and evaluated in chunks so
multi-million-point arrays are fine (~1 s per million points on an M4).
"""

import math
import numpy as np

# ============================================================================ constants
SEED = 61
RIPPLE_GEOM = 0.0        # geometric seabed ripples (0 = off: they moire on a 0.31 m mesh; the shader bumps them)
SEAGRASS_AMOUNT = 0.12   # + = more seagrass cover in the bay flats (threshold offset)
GROUNDCOVER_AMOUNT = 0.28  # + = more weed/grass/creeper mats over the key interiors (threshold offset)

# road (spec 4.1) - duplicated from common.road_z so this module needs no bpy
def road_z(x):
    xa = np.asarray(x, dtype=np.float64)
    z = (2.0 + 2.5 * (_ss((xa + 60.0) / 80.0) - _ss((xa - 340.0) / 80.0))
         + 4.5 * np.sin(np.pi * np.clip((xa - 20.0) / 320.0, 0.0, 1.0)) ** 2)
    return z


ROAD_HALF = 5.5          # asphalt half width on land
ROAD_UNDER = 0.12        # ground sits this far under the road surface
EMB_SLOPE = 1.0 / 2.5    # embankment side slope (vertical / horizontal)
ABUT_W, ABUT_E = 20.0, 340.0   # bridge joint lines
# spill-through slope in front of the abutment seats (matches highway_parts.design_cap):
SEAT_FRONT = 1.4                # seat face at x = 21.4 (west) / 338.6 (east)
SPILL_TOP, SPILL_SLOPE, SPILL_FLOOR = 1.9, 0.5, 1.25
SPILL_HALF = 12.0               # |y| range of the spill slope / riprap
WING_Y = 6.1                    # outer face of the wing walls (x 7.5..20 / 340..352.5)

LAND_Z = 1.15            # mean natural ground
PARK_Z = 1.5             # parking pad
SHOP_PAD_Z = 1.40        # shop pad (shop floor is 1.6)
BULKHEAD_Y, BULKHEAD_TOP = 56.0, 1.10
BULKHEAD_X = (-62.0, -6.0)
BASIN_Z = -1.7
BASIN_CORNER, BASIN_SIDE = 4.0, 2.2   # rounded corner radius, dredged side-slope width (m)
DREDGE_Z, DREDGE_HALF = -2.3, 4.5
CHANNEL_Z, CHANNEL_CORE, CHANNEL_BANK = -6.5, 22.0, 60.0
FLATS_Z = -0.75
BEACH_SLOPE = 1.0 / 12.0
MUD_Z = 0.30

# polygons (spec 4.4 / 4.6), extended beyond the spec ends so the keys stop naturally
HOME_KEY = [(-2650, 30), (-2450, 92), (-1500, 104), (-700, 95), (-420, 100), (-260, 88),
            (-150, 74), (-70, 62), (-20, 58), (10, 50), (30, 36), (40, 14), (36, -8),
            (18, -26), (-20, -40), (-80, -52), (-180, -62), (-320, -66), (-700, -70),
            (-1500, -76), (-2450, -58)]
FAR_KEY = [(332, 5), (350, -25), (450, -55), (700, -65), (1300, -70), (2000, -62),
           (2320, 10), (2000, 92), (1300, 100), (700, 90), (480, 75), (360, 40)]
ISLETS = [(150, 210, 32), (285, 330, 55), (-120, 290, 28), (470, 240, 40), (40, 420, 60),
          (-350, 380, 80), (700, 420, 120),
          # a few more beyond the near patch (background, not in the spec list)
          (1150, 700, 90), (-820, 860, 110), (-1300, 420, 70), (1700, 380, 60)]
N_SPEC_ISLETS = 7        # the first 7 are planted by the vegetation clumps; the rest get terrain canopy
# house yards (light sand / crushed rock): (cx, cy, half_w, half_h)
YARDS = [(-165.0, -34.0, 11.0, 9.0), (-235.0, -37.0, 11.0, 9.0), (-105.0, 42.0, 11.0, 9.0),
         (-75.5, 24.0, 6.5, 5.5), (395.0, 30.0, 11.0, 9.0)]
# low silhouette keys beyond 1.5 km: (cx, cy, rx, ry, angle_deg)
FAR_SILHOUETTES = [(2700, 160, 520, 110, 6), (3700, -60, 720, 150, -8), (4900, 320, 650, 130, 12),
                   (300, 1950, 380, 120, 18), (-950, 2450, 520, 160, -14), (1500, 2850, 680, 170, 28),
                   (-2600, 1750, 620, 150, 3), (650, 4250, 950, 210, 9), (2850, 1650, 420, 140, 38),
                   (-1850, 3950, 720, 170, -22), (3900, 2900, 800, 180, 20), (-3600, 3000, 700, 160, -5)]
SPIT_A, SPIT_B = (36.0, -8.0), (110.0, -50.0)
SPIT_HALF, SPIT_Z0, SPIT_Z1 = 7.0, 0.15, -0.25
DREDGE_PATH = [(-12.0, 98.0), (40.0, 118.0), (125.0, 150.0), (215.0, 152.0)]

# near-patch extent of the exported height map
HMAP_EXTENT = (-330.0, 470.0, -270.0, 380.0)   # xmin, xmax, ymin, ymax


# ============================================================================ helpers
def _ss(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _sstep(a, b, x):
    return _ss((x - a) / (b - a))


def _smax(a, b, k):
    h = np.clip(0.5 + 0.5 * (a - b) / k, 0.0, 1.0)
    return b + (a - b) * h + k * h * (1.0 - h)


def _smin(a, b, k):
    return -_smax(-a, -b, k)


# --------------------------------------------------------------------------- noise
_M32 = np.uint64(0xFFFFFFFF)
_GRAD = np.stack([np.cos(np.arange(256) * 2 * np.pi / 256 + 0.37),
                  np.sin(np.arange(256) * 2 * np.pi / 256 + 0.37)], 1)


def _hash(ix, iy, seed):
    a = ix.astype(np.int64).view(np.uint64)
    b = iy.astype(np.int64).view(np.uint64)
    h = (a * np.uint64(0x27D4EB2D)) ^ (b * np.uint64(0x165667B1)) ^ np.uint64((seed * 0x9E3779B1) & 0xFFFFFFFF)
    h &= _M32
    h ^= h >> np.uint64(15)
    h = (h * np.uint64(0x85EBCA6B)) & _M32
    h ^= h >> np.uint64(13)
    h = (h * np.uint64(0xC2B2AE35)) & _M32
    h ^= h >> np.uint64(16)
    return h


def hash01(ix, iy, seed=0):
    return _hash(np.asarray(ix), np.asarray(iy), seed).astype(np.float64) / 4294967296.0


def gnoise(x, y, seed=0):
    """2D gradient noise, roughly in [-1, 1]."""
    xf = np.floor(x)
    yf = np.floor(y)
    fx = x - xf
    fy = y - yf
    xi = xf.astype(np.int64)
    yi = yf.astype(np.int64)

    def g(ox, oy):
        h = _hash(xi + ox, yi + oy, seed) & np.uint64(255)
        gr = _GRAD[h.astype(np.intp)]
        return gr[..., 0] * (fx - ox) + gr[..., 1] * (fy - oy)

    u = fx * fx * fx * (fx * (fx * 6 - 15) + 10)
    v = fy * fy * fy * (fy * (fy * 6 - 15) + 10)
    n0 = g(0, 0) + u * (g(1, 0) - g(0, 0))
    n1 = g(0, 1) + u * (g(1, 1) - g(0, 1))
    return 1.45 * (n0 + v * (n1 - n0))


def fbm(x, y, scale, octaves=4, seed=0, gain=0.5, lac=2.03):
    """Fractal gradient noise; `scale` = feature size in metres. ~[-1, 1]."""
    s = 1.0 / scale
    amp, tot, acc = 1.0, 0.0, 0.0
    ca, sa = math.cos(0.61), math.sin(0.61)
    px, py = x * s, y * s
    for o in range(octaves):
        acc = acc + amp * gnoise(px, py, seed + 17 * o)
        tot += amp
        px, py = px * ca - py * sa, px * sa + py * ca
        px = px * lac + 11.3
        py = py * lac + 5.7
        amp *= gain
    return acc / tot * 1.6


# --------------------------------------------------------------------------- geometry
def _chaikin(pts, it=2, closed=True):
    p = np.asarray(pts, dtype=np.float64)
    for _ in range(it):
        q = np.roll(p, -1, 0) if closed else p[1:]
        a = p if closed else p[:-1]
        new = np.empty((len(a) * 2, 2))
        new[0::2] = 0.75 * a + 0.25 * q
        new[1::2] = 0.25 * a + 0.75 * q
        p = new
    return p


def poly_sd(x, y, poly):
    """Signed distance to a closed polygon, positive inside."""
    P = np.asarray(poly, dtype=np.float64)
    Q = np.roll(P, -1, 0)
    d2 = np.full(np.shape(x), np.inf)
    inside = np.zeros(np.shape(x), dtype=bool)
    xmin, xmax = P[:, 0].min(), P[:, 0].max()
    for (ax, ay), (bx, by) in zip(P, Q):
        ex, ey = bx - ax, by - ay
        wx, wy = x - ax, y - ay
        t = np.clip((wx * ex + wy * ey) / (ex * ex + ey * ey), 0.0, 1.0)
        dx, dy = wx - ex * t, wy - ey * t
        np.minimum(d2, dx * dx + dy * dy, out=d2)
        if ay != by:
            c = (ay > y) != (by > y)
            xc = ax + (y - ay) * ex / ey
            inside ^= c & (x < xc)
    return np.where(inside, 1.0, -1.0) * np.sqrt(d2)


def seg_dist(x, y, a, b):
    """Distance to segment ab and the clamped parameter t."""
    ax, ay = a
    bx, by = b
    ex, ey = bx - ax, by - ay
    t = np.clip(((x - ax) * ex + (y - ay) * ey) / (ex * ex + ey * ey), 0.0, 1.0)
    return np.hypot(x - ax - ex * t, y - ay - ey * t), t


def polyline_dist(x, y, pts):
    d = np.full(np.shape(x), np.inf)
    for a, b in zip(pts[:-1], pts[1:]):
        d = np.minimum(d, seg_dist(x, y, a, b)[0])
    return d


def rbox_sd(x, y, x0, x1, y0, y1, r):
    """Signed distance to a rounded rectangle (negative inside)."""
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    qx = np.abs(x - cx) - (0.5 * (x1 - x0) - r)
    qy = np.abs(y - cy) - (0.5 * (y1 - y0) - r)
    return np.hypot(np.maximum(qx, 0.0), np.maximum(qy, 0.0)) + np.minimum(np.maximum(qx, qy), 0.0) - r


def box_mask(x, y, x0, x1, y0, y1, soft):
    """1 inside the box, smooth falloff to 0 over `soft` metres outside."""
    dx = np.maximum(np.maximum(x0 - x, x - x1), 0.0)
    dy = np.maximum(np.maximum(y0 - y, y - y1), 0.0)
    return 1.0 - _ss(np.hypot(dx, dy) / soft)


_HOME = _chaikin(HOME_KEY, 2)
_FAR = _chaikin(FAR_KEY, 2)


def channel_center(y):
    """Main channel (Heron Cut) centreline x for a given y: centred 180 with a slight curve."""
    y = np.asarray(y, dtype=np.float64)
    return (180.0 + 30.0 * np.sin(2.0 * np.pi * np.clip(y, 0.0, 600.0) / 600.0)
            - 12.0 * np.sin(np.pi * np.clip(-y, 0.0, 500.0) / 500.0))


def ocean_profile(y):
    """Ocean-side seabed by y (spec 4.5): -0.8 near shore, -3 at y=-200, -9 at y=-600."""
    yy = np.asarray(y, dtype=np.float64)
    ys = [-40000, -6000, -1500, -600, -200, -60]
    zs = [-40.0, -26.0, -15.0, -9.0, -3.0, -0.85]
    z = np.interp(yy, ys, zs)
    return np.where(yy > -60, -0.85 + (yy + 60) * 0.03, z)


# ============================================================================ core
CHUNK = 400_000


def _fields(x, y, want_cover=False):
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    r = np.hypot(x - 100.0, y - 60.0)
    near = r < 3000.0
    F = {}

    # ---------------------------------------------------------------- open water base
    big = fbm(x, y, 260.0, 3, SEED + 1)
    mid = fbm(x, y, 70.0, 3, SEED + 2)
    z_flats = FLATS_Z + 0.20 * big + 0.12 * mid
    # sand bars: ridged, elongated WSW-ENE in the bay
    bx, by = x * 0.94 + y * 0.34, -x * 0.34 + y * 0.94
    ridge = 1.0 - np.abs(fbm(bx * 0.45, by * 1.4, 60.0, 3, SEED + 3))
    z_flats += 0.16 * ridge ** 4 - 0.05
    # tidal runnels: thin sinuous channels
    wx = x + 25 * fbm(x, y, 90.0, 2, SEED + 4)
    wy = y + 25 * fbm(x, y, 90.0, 2, SEED + 5)
    rn = np.abs(fbm(wx, wy, 150.0, 3, SEED + 6))
    runnel = (1.0 - _ss(rn / 0.055)) ** 1.5
    z_flats -= 0.38 * runnel * _sstep(-40, 20, y)
    # gentle seabed ripples (wavelength ~0.9 m bay, 1.4 m ocean) only near the hero area
    if near.any():
        ph = 2.2 * fbm(x, y, 6.0, 2, SEED + 7)
        rip_b = np.sin(2 * np.pi * (x * 0.31 + y * 0.95) / 0.9 + ph)
        rip_o = np.sin(2 * np.pi * (x * 0.42 - y * 0.91) / 1.4 + ph)
        wb = _sstep(-30, 10, y)
        rip = (wb * 0.018 * rip_b + (1 - wb) * 0.03 * rip_o) * (0.5 + 0.5 * fbm(x, y, 14.0, 2, SEED + 8))
        z_flats += np.where(near, RIPPLE_GEOM * rip, 0.0)
    yw = y + 70.0 * fbm(x, y, 420.0, 3, SEED + 23) * _sstep(-60, -250, y)
    z_ocean = ocean_profile(yw) + 0.8 * fbm(x, y, 400.0, 2, SEED + 9) * _sstep(-80, -400, y)
    z = _smin(z_flats, z_ocean, 0.4)
    # bay far field deepens slowly toward the open Gulf
    z = np.minimum(z, np.interp(y, [800, 3000, 8000, 40000], [0.0, -1.6, -3.5, -12.0]) + 0.4 * big)
    # far east and west (no modelled seabed detail) also deepen gently
    z = np.minimum(z, -0.6 - 2.5 * _sstep(4000, 9000, np.abs(x)))

    # ---------------------------------------------------------------- main channel
    xc = channel_center(y)
    dxc = np.abs(x - xc) + 6.0 * fbm(x, y, 40.0, 2, SEED + 10)
    f_ch = 1.0 - _sstep(CHANNEL_CORE, CHANNEL_BANK, dxc)
    f_ch *= 1.0 - _sstep(600.0, 1100.0, y)
    z_chb = CHANNEL_Z + 0.35 * fbm(x, y, 35.0, 3, SEED + 11)
    z_ch = z + (z_chb - z) * f_ch
    z = np.minimum(z, z_ch)
    F["channel"] = f_ch

    # ---------------------------------------------------------------- mangrove islets
    mud_ring = np.zeros_like(x)
    isl_land = np.zeros_like(x)
    isl_bg = np.full(x.shape, -1e9)        # inward distance on background islets (terrain canopy)
    for i, (cx, cy, rr) in enumerate(ISLETS):
        dd = np.hypot(x - cx, y - cy)
        m = dd < rr * 1.7 + 60
        if not m.any():
            continue
        di = rr - dd + 0.33 * rr * fbm(x, y, 0.8 * rr, 4, SEED + 40 + i) + 1.8 * fbm(x, y, 7.0, 2, SEED + 60 + i)
        z_i = np.where(di > 0, _smin(MUD_Z + 0.02 * di, MUD_Z + 0.08, 0.1) + 0.05 * fbm(x, y, 5.0, 2, SEED + 70),
                       MUD_Z + 0.04 * di - 0.16 * np.maximum(-di - 12.0, 0.0))
        z = np.where(m, _smax(z, z_i, 0.2), z)
        mud_ring = np.maximum(mud_ring, np.where(m, 1.0 - _sstep(6.0, 16.0, -di), 0.0))
        isl_land = np.maximum(isl_land, np.where(m, _sstep(-2.0, 2.0, di), 0.0))
        if i >= N_SPEC_ISLETS:
            isl_bg = np.maximum(isl_bg, np.where(m, di, -1e9))
    F["mud_ring"] = mud_ring
    F["islet"] = isl_land
    F["isl_bg"] = isl_bg

    # ---------------------------------------------------------------- sandbar spit
    ax, ay = SPIT_A
    bx_, by_ = SPIT_B
    ex, ey = bx_ - ax, by_ - ay
    L = math.hypot(ex, ey)
    t = ((x - ax) * ex + (y - ay) * ey) / (L * L)
    tc = np.clip(t, 0.0, 1.0)
    nxp, nyp = -ey / L, ex / L
    bend = 6.0 * np.sin(np.pi * tc)
    px_, py_ = ax + ex * tc + nxp * bend, ay + ey * tc + nyp * bend
    ds = np.hypot(x - px_, y - py_) + 1.5 * fbm(x, y, 12.0, 2, SEED + 12)
    crest = SPIT_Z0 + (SPIT_Z1 - SPIT_Z0) * _ss(tc) + 0.04 * fbm(x, y, 9.0, 2, SEED + 13)
    z_sp = crest - np.maximum(ds - (SPIT_HALF - 3.0), 0.0) / 11.0 - 0.06 * (ds / SPIT_HALF) ** 2
    z = _smax(z, z_sp, 0.15)
    F["spit"] = 1.0 - _sstep(SPIT_HALF - 1, SPIT_HALF + 6, ds)

    # ---------------------------------------------------------------- the two keys
    d_home = poly_sd(x, y, _HOME)
    d_far = poly_sd(x, y, _FAR)
    # shoreline irregularity
    n_sh = fbm(x, y, 34.0, 3, SEED + 14)
    n_fine = fbm(x, y, 6.0, 2, SEED + 15)
    w_beach = _sstep(-104.0, -80.0, x) * (1.0 - _sstep(36.0, 44.0, x)) * (1.0 - _sstep(-6.0, 6.0, y))
    w_mang = (_sstep(15.0, 35.0, y) * (1.0 - _sstep(-80.0, -66.0, x))) \
        + (_sstep(15.0, 35.0, y) * _sstep(352.0, 380.0, x))
    w_mang = np.clip(w_mang, 0.0, 1.0) * (1.0 - w_beach)
    wl, wr = BULKHEAD_X
    w_wx = _sstep(wl - 3.0, wl, x) * (1.0 - _sstep(wr, wr + 3.0, x))
    w_wall = w_wx * _sstep(40.0, 48.0, y) * (1.0 - _sstep(58.5, 62.0, y))      # vertical-wall profile
    w_wd = w_wx * _sstep(36.0, 46.0, y) * (1.0 - _sstep(66.0, 76.0, y))        # shoreline = wall line
    cusp = 0.7 * np.sin(2 * np.pi * x / 23.0 + 1.5 * fbm(x, y, 40.0, 2, SEED + 16))
    amp = 2.2 + 1.8 * w_mang - 1.4 * w_beach
    d_home_n = d_home + amp * n_sh + (0.5 + 0.8 * w_mang) * n_fine + w_beach * cusp
    d_far_n = d_far + amp * n_sh + 0.6 * n_fine
    d_wall = BULKHEAD_Y - y
    d_key = np.maximum(d_home_n, d_far_n)
    d_key = d_key + (d_wall - d_key) * w_wd
    F["d_key"] = d_key

    # natural interior ground
    z_nat = (LAND_Z + 0.20 * fbm(x, y, 70.0, 3, SEED + 17) + 0.07 * fbm(x, y, 9.0, 2, SEED + 18)
             + 0.015 * fbm(x, y, 1.6, 2, SEED + 19))
    # profiles by shore type
    z_beach = _smin(d_key * BEACH_SLOPE, z_nat - 0.05, 0.35)
    z_mang = np.where(d_key > 0, _smin(0.28 + d_key * 0.035, z_nat, 0.3), 0.28 + d_key * 0.045)
    z_gen = _smin(0.2 + d_key / 7.0, z_nat, 0.3)
    w_gen = np.clip(1.0 - w_beach - w_mang, 0.0, 1.0)
    z_key = w_beach * z_beach + w_mang * z_mang + w_gen * z_gen
    z_wall = np.where(d_key > 0.0, BULKHEAD_TOP + 0.02 * n_fine, BASIN_Z)
    z_wall = np.where((d_key <= 0) & (d_key > -0.35), BULKHEAD_TOP + (BASIN_Z - BULKHEAD_TOP) * (-d_key / 0.35), z_wall)
    z_key = z_key + (z_wall - z_key) * w_wall
    z = np.where(w_wall > 0.5, z_key, _smax(z, z_key, 0.25))
    F["w_beach"], F["w_mang"], F["w_wall"] = w_beach, w_mang, w_wall

    # ---------------------------------------------------------------- far silhouette keys
    sil = np.full(x.shape, -1e9)          # inward distance on silhouette keys (-1e9 = none)
    for i, (cx, cy, rx, ry, ang) in enumerate(FAR_SILHOUETTES):
        ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        lx = (x - cx) * ca + (y - cy) * sa
        ly = -(x - cx) * sa + (y - cy) * ca
        e = np.sqrt((lx / rx) ** 2 + (ly / ry) ** 2)
        m = e < 2.0
        if not m.any():
            continue
        ds_ = (1.0 - e) * ry + 0.25 * ry * fbm(x, y, 0.5 * ry, 3, SEED + 80 + i)
        z_s = _smin(0.25 + ds_ * 0.03, 0.9, 0.3)
        z = np.where(m, _smax(z, z_s, 0.3), z)
        sil = np.maximum(sil, np.where(m, ds_, -1e9))
    F["sil_d"] = sil

    # ---------------------------------------------------------------- dredged basin + channel
    sd_b = np.minimum(rbox_sd(x, y, -52.0, -6.0, 50.0, 102.0, BASIN_CORNER),
                      rbox_sd(x, y, -62.0, -6.0, 50.0, 64.0, BASIN_CORNER))
    sd_b = sd_b + 0.6 * fbm(x, y, 7.0, 2, SEED + 24)
    basin = 1.0 - _sstep(-0.3, BASIN_SIDE, sd_b)           # dredged side slopes ~2 m wide
    basin *= _sstep(55.6, 56.4, y)                           # never behind the wall
    z_bas = BASIN_Z + 0.10 * fbm(x, y, 18.0, 2, SEED + 20) + 0.08 * _sstep(-6.0, 0.0, sd_b)
    z = np.where(basin > 0, np.minimum(z, z + (z_bas - z) * basin), z)
    dd = polyline_dist(x, y, DREDGE_PATH) + 1.6 * fbm(x, y, 15.0, 2, SEED + 21) + 0.5 * fbm(x, y, 4.0, 2, SEED + 25)
    f_dr = 1.0 - _sstep(DREDGE_HALF, DREDGE_HALF + 4.0, dd)
    z_dr = DREDGE_Z + 0.06 * fbm(x, y, 10.0, 2, SEED + 22)
    wet_cut = z < 0.2
    z = np.minimum(z, z + (z_dr - z) * f_dr * wet_cut)
    # spoil margins: low, irregular berms of dredged sand just outside the cut
    spoil = np.exp(-((dd - DREDGE_HALF - 7.0) / 2.5) ** 2) * (0.5 + 0.5 * fbm(x, y, 20.0, 2, SEED + 26))
    z = z + 0.12 * spoil * wet_cut * (1.0 - f_dr)
    F["dredge"] = np.maximum(basin, f_dr)
    edge_b = 1.0 - _sstep(0.0, 7.0, -sd_b)                   # corners / sides of the basin
    wall_b = 1.0 - _sstep(56.0, 61.0, y)                     # along the bulkhead
    F["dredge_silt"] = np.clip(np.maximum(
        basin * (0.30 + 0.22 * fbm(x, y, 22.0, 3, SEED + 27) + 0.45 * np.maximum(edge_b, wall_b)),
        f_dr * (0.45 + 0.25 * fbm(x, y, 18.0, 2, SEED + 28))), 0.0, 1.0)
    F["spoil"] = spoil * wet_cut

    # ---------------------------------------------------------------- built ground
    # parking pad + apron
    park = box_mask(x, y, -62.0, -16.0, 9.0, 37.0, 2.5)
    z = z + (PARK_Z - z) * park
    # shop pad and the yard falling toward the bulkhead top
    shop = box_mask(x, y, -46.0, -24.0, 37.0, 50.0, 2.0)
    z = z + (SHOP_PAD_Z - z) * shop
    yard = box_mask(x, y, -62.0, -6.0, 46.0, 55.6, 1.5) * (1 - shop) * (y < BULKHEAD_Y)
    z_yard = SHOP_PAD_Z + (BULKHEAD_TOP + 0.02 - SHOP_PAD_Z) * _sstep(48.0, 55.5, y)
    z = z + (z_yard - z) * yard
    # road embankment (only on land, x < 20 and x > 340) and spill slopes at the abutments
    rz = road_z(x)
    xin = np.where(x < 180.0, np.minimum(x, ABUT_W), np.maximum(x, ABUT_E))
    z_top = road_z(xin) - ROAD_UNDER
    u = np.where(x < 180.0, x - ABUT_W, ABUT_E - x)          # > 0: channel side of the joint
    t_sp = u - SEAT_FRONT                                    # distance in front of the seat face
    ay = np.abs(y)
    side = np.maximum(ay - ROAD_HALF, 0.0)
    spill = SPILL_TOP - SPILL_SLOPE * t_sp                   # spill plane (rises behind the seat)
    z_emb = z_top - side * EMB_SLOPE
    # outside the wing walls the side fill is also cut back by the spill plane
    spill_back = SPILL_TOP + SPILL_SLOPE * np.maximum(-u, 0.0)   # continuous with seat level at the joint
    z_emb = np.where(ay > WING_Y, np.minimum(z_emb, spill_back - np.maximum(ay - SPILL_HALF, 0.0) * EMB_SLOPE), z_emb)
    # channel side of the joint: seat level, then the 1:2 spill slope
    z_front = np.minimum(spill, SPILL_TOP) - np.maximum(ay - SPILL_HALF, 0.0) * EMB_SLOPE
    z_emb = np.where(u > 0.0, z_front, z_emb)
    on_corr = (ay < 60.0) & ((x < 120.0) | (x > 240.0))
    z = np.where(on_corr, np.maximum(z, z_emb), z)
    road_core = (ay <= ROAD_HALF) & (u <= 0.0) & on_corr
    z = np.where(road_core, z_top, z)
    # design cap (identical to highway_parts.design_cap): never above the spill slope in front of the seat
    cap_m = on_corr & (u >= -0.02) & (ay < SPILL_HALF)
    z = np.where(cap_m, np.minimum(z, np.maximum(SPILL_TOP - SPILL_SLOPE * np.maximum(t_sp, 0.0), SPILL_FLOOR)), z)
    end_run = np.maximum(u, 0.0)
    F["spill"] = (on_corr & (u >= -0.02) & (ay < SPILL_HALF + 2.0) & (t_sp < 5.0)).astype(np.float64)
    # apron: ramp from the road edge into the parking pad
    apron = box_mask(x, y, -56.0, -30.0, ROAD_HALF, 14.0, 3.0) * (np.abs(y) > ROAD_HALF)
    t_ap = _ss((y - ROAD_HALF) / (14.0 - ROAD_HALF))
    z_ap = (rz - ROAD_UNDER) + (PARK_Z - (rz - ROAD_UNDER)) * t_ap
    z = z + (z_ap - z) * apron * (y > 0)
    F["park"] = np.maximum(park, apron * (y > 0))
    F["shop"] = np.maximum(shop, yard)
    F["road"] = road_core.astype(np.float64)
    F["shoulder"] = on_corr * (np.abs(y) > ROAD_HALF) * (1.0 - _sstep(7.6, 8.4, np.abs(y))) * (z_emb > z - 0.05) \
        * ((x < ABUT_W + 3) | (x > ABUT_E - 3))
    F["emb"] = on_corr * (z_emb >= z - 0.01) * (np.abs(y) > ROAD_HALF)
    F["z"] = z
    F["z_nat"] = z_nat
    return F


def _chunked(fn, x, y):
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    x, y = np.broadcast_arrays(x, y)
    shape = x.shape
    xf, yf = x.ravel(), y.ravel()
    if xf.size <= CHUNK:
        return fn(xf, yf), shape
    parts = [fn(xf[i:i + CHUNK], yf[i:i + CHUNK]) for i in range(0, xf.size, CHUNK)]
    if isinstance(parts[0], dict):
        return {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}, shape
    return np.concatenate(parts), shape


def height(x, y):
    """Ground / seabed elevation in metres (sea level 0). Floats or arrays (broadcast)."""
    out, shape = _chunked(lambda a, b: _fields(a, b)["z"], x, y)
    out = out.reshape(shape)
    return float(out) if out.ndim == 0 else out


def water_depth(x, y):
    z = height(x, y)
    return np.maximum(-np.asarray(z), 0.0) if np.ndim(z) else max(-z, 0.0)


def _cover(x, y):
    F = _fields(x, y)
    z = F["z"]
    depth = -z
    d_key = F["d_key"]
    land = _sstep(-0.05, 0.05, z)
    # ---- gravel: parking pad, apron, road shoulders
    gravel = np.clip(np.maximum(F["park"], F["shoulder"]), 0, 1)
    gravel = np.maximum(gravel, 0.5 * F["shop"] * (1 - box_mask(x, y, -43.0, -27.0, 38.5, 49.5, 0.5)))
    # ---- fill: limerock / riprap-coloured embankment faces and abutment spill slopes
    fill = np.clip(np.maximum(np.maximum(F["emb"] * (1 - F["shoulder"]), F["spill"]), F["road"]) * land, 0, 1)
    # ---- paths: compacted sand/limerock tracks (lot -> tiki hut, lot -> beach, shop -> dock)
    dpath = np.full(x.shape, np.inf)
    for pl in PATHS:
        dpath = np.minimum(dpath, polyline_dist(x, y, pl))
    dpath = dpath + 0.35 * fbm(x, y, 3.0, 2, SEED + 38)
    path = (1.0 - _sstep(0.55, 1.25, dpath)) * land * (1 - F["road"]) * (1 - gravel)
    # ---- house yards: light sand / crushed rock around the houses
    yard = np.zeros_like(x)
    ny_ = 1.5 * fbm(x, y, 6.0, 2, SEED + 41)
    for (hx, hy, hw, hh) in YARDS:
        sd_y = rbox_sd(x, y, hx - hw, hx + hw, hy - hh, hy + hh, 4.0) + ny_
        yard = np.maximum(yard, 1.0 - _sstep(-1.0, 3.0, sd_y))
    yard *= land
    # ---- mud: mangrove shores and the islet mud flats
    mud_sh = F["w_mang"] * (1.0 - _sstep(4.0, 16.0, d_key)) * _sstep(-30.0, -10.0, d_key)
    mud = np.clip(np.maximum(F["mud_ring"], mud_sh), 0, 1)
    mud *= 1 - _sstep(1.2, 2.0, depth)
    # ---- soil / scrub: nearly the whole key interior. Sand stays on the ocean beach (wide),
    # a narrow strand on the other ocean-facing shores, and a thin rim on the bay side.
    ocean_side = 1.0 - _sstep(-25.0, 5.0, y)
    d0 = 3.0 + 9.0 * ocean_side * (1 - F["w_beach"]) + 17.0 * F["w_beach"]
    n = fbm(x, y, 18.0, 3, SEED + 30)
    soil = _sstep(d0, d0 + 8.0, d_key + 4.0 * n) * land
    soil *= (1 - gravel) * (1 - F["road"]) * (1 - fill) * (1 - 0.8 * path) * (1 - 0.9 * yard) * (1 - mud)
    # ---- natural shoreline band (tide-line wrack on every shore except the bulkhead / pads)
    shore = _sstep(-4.0, 0.0, d_key) * (1.0 - _sstep(9.0, 16.0, d_key)) * (1 - F["w_wall"]) * (1 - gravel) * (1 - fill)
    # ---- ground cover mats (weeds / grass / creepers), 3-20 m patches over the soil:
    # greener + denser toward the mangrove edge and in low spots, drier + thinner by paths / road
    g1 = fbm(x, y, 14.0, 4, SEED + 42)
    g2 = fbm(x, y, 4.0, 3, SEED + 43)
    low = np.clip((LAND_Z + 0.04 - F["z_nat"]) / 0.22, 0.0, 1.0)
    mang = F["w_mang"] * (1.0 - _sstep(10.0, 45.0, d_key))
    on_corr = (x < ABUT_W + 2.0) | (x > ABUT_E - 2.0)
    dry = np.maximum(1.0 - _sstep(1.0, 5.0, dpath), on_corr * (1.0 - _sstep(8.0, 17.0, np.abs(y))))
    sd_lot = rbox_sd(x, y, -62.0, -16.0, 9.0, 37.0, 2.0)          # parking pad edge
    dry = np.maximum(dry, np.maximum(F["emb"], 0.7 * (1.0 - _sstep(0.0, 6.0, sd_lot))))
    dry = np.clip(dry, 0.0, 1.0)
    green = np.clip(0.42 + 0.30 * fbm(x, y, 40.0, 2, SEED + 44) + 0.7 * low + 0.6 * mang - 0.8 * dry, 0.0, 1.0)
    gc = _sstep(-0.30, 0.12, g1 + 0.35 * g2 + 0.25 * green - 0.40 * dry + GROUNDCOVER_AMOUNT)
    gc *= soil
    # embankment side slopes (not the abutment spill slopes): thin dry straw grass over the limerock
    emb_face = F["emb"] * (1 - F["spill"]) * land * (1 - F["road"]) * (1 - F["shoulder"])
    gc = np.maximum(gc, emb_face * 0.6 * _sstep(-0.2, 0.3, g1 + 0.5 * g2))
    gc *= 1.0 - 0.85 * yard
    # ---- silt: dredged cuts (varied, darker in corners / along the wall) + channel floor
    silt = np.clip(np.maximum(F["dredge_silt"], _sstep(2.8, 5.5, depth) * F["channel"]), 0, 1)
    silt = np.maximum(silt, 0.6 * _sstep(4.0, 8.0, depth))
    # ---- seagrass density: feathered ragged beds, satellites, speckle, blow-outs
    wx = x + 7 * fbm(x, y, 30.0, 2, SEED + 31)
    wy = y + 7 * fbm(x, y, 30.0, 2, SEED + 32)
    g = fbm(wx, wy, 30.0, 6, SEED + 33, gain=0.6)
    g += 0.3 * fbm(x, y, 160.0, 2, SEED + 34)
    bay = _sstep(-30.0, 40.0, y)
    gm = g + SEAGRASS_AMOUNT * bay - 0.05 + 0.11 * fbm(x, y, 4.0, 3, SEED + 39)   # ragged edge
    dens = _sstep(-0.11, 0.13, gm)                                                # ~1.5-4 m feather
    near_bed = _sstep(-0.45, -0.08, gm)
    sat = _sstep(0.42, 0.62, fbm(x, y, 9.0, 3, SEED + 36)) * near_bed
    spk = _sstep(0.58, 0.74, fbm(x, y, 2.0, 2, SEED + 37)) * _sstep(-0.6, -0.15, gm)
    dens = np.maximum(dens, np.maximum(0.75 * sat, 0.5 * spk))
    dens *= 0.72 + 0.28 * _sstep(-0.35, 0.35, fbm(x, y, 7.0, 3, SEED + 40))      # interior thinning
    hole = np.zeros_like(x)
    for cs, rmin, rmax, prob, sd_ in ((26.0, 2.0, 6.0, 0.5, 1), (11.0, 0.5, 2.5, 0.35, 11)):
        cx, cy = np.floor(x / cs), np.floor(y / cs)
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                hx, hy = cx + ox, cy + oy
                px = (hx + hash01(hx, hy, SEED + sd_)) * cs
                py = (hy + hash01(hx, hy, SEED + sd_ + 1)) * cs
                rad = rmin + (rmax - rmin) * hash01(hx, hy, SEED + sd_ + 2) ** 2
                on = hash01(hx, hy, SEED + sd_ + 3) < prob
                dh = np.hypot(x - px, y - py) + 0.25 * rad * fbm(x, y, 2.5, 2, SEED + 35 + sd_)
                hole = np.maximum(hole, on * (1.0 - _sstep(rad * 0.6, rad, dh)))
    dens *= 1.0 - hole
    # propeller scars: three thin, slightly curved, soft-edged lines
    scar = np.zeros_like(x)
    for k, (p0, p1, bend) in enumerate(PROP_SCARS):
        d0, tt = seg_dist(x, y, p0, p1)
        ex, ey = p1[0] - p0[0], p1[1] - p0[1]
        L = math.hypot(ex, ey)
        off = bend * np.sin(np.pi * tt) + 0.5 * fbm(x, y, 9.0, 2, SEED + 90 + k)
        sd = ((x - p0[0]) * (-ey) + (y - p0[1]) * ex) / L - off
        w = 0.2 + 0.15 * np.sin(np.pi * tt)                  # half width 0.2..0.35 m
        inside = (tt > 0.0) & (tt < 1.0)
        scar = np.maximum(scar, inside * (1.0 - _sstep(w, w + 0.3, np.abs(sd))) * _sstep(0.0, 0.08, tt) * _sstep(1.0, 0.85, tt))
    dens *= 1.0 - 0.9 * scar
    # thin toward the shoreline and toward channel / cut edges
    dens *= _sstep(0.3, 0.95, depth) * (1.0 - _sstep(2.2, 4.2, depth)) * (1 - silt) * (1 - mud * 0.8)
    dens *= 1.0 - 0.85 * _sstep(0.1, 0.5, F["channel"])
    dens *= 1.0 - F["spit"] * 0.9
    dens *= 0.35 + 0.65 * bay                                 # ocean side: sparser beds
    # ---- far canopy: silhouette keys, far ends of the two keys, background islets
    canopy = _canopy_mask(x, y, F)
    return dict(
        sand=np.clip(1 - gravel - soil - mud, 0, 1).astype(np.float32),
        groundcover=np.clip(gc, 0, 1).astype(np.float32),
        green=green.astype(np.float32),
        yard=yard.astype(np.float32),
        gravel=gravel.astype(np.float32),
        soil=soil.astype(np.float32),
        mud=mud.astype(np.float32),
        silt=silt.astype(np.float32),
        seagrass=np.clip(dens, 0, 1).astype(np.float32),
        scar=scar.astype(np.float32),
        road=F["road"].astype(np.float32),
        beach=(F["w_beach"] * (1 - _sstep(8, 20, d_key))).astype(np.float32),
        path=path.astype(np.float32),
        shore=shore.astype(np.float32),
        fill=fill.astype(np.float32),
        canopy=canopy.astype(np.float32),
        shore_d=d_key.astype(np.float32),
        z=z.astype(np.float32),
    )


# propeller scars: (start, end, bend in metres)
PROP_SCARS = [((-60.0, 118.0), (60.0, 160.0), 6.0), ((70.0, 70.0), (150.0, 128.0), -8.0),
              ((95.0, 40.0), (118.0, 108.0), 3.0)]
# compacted foot/vehicle paths (polylines)
PATHS = [[(-44.0, 37.0), (-49.0, 44.0), (-52.0, 48.5)],                 # parking lot -> tiki hut
         [(-22.0, 9.5), (-25.0, 6.0)], [(-27.0, -6.0), (-29.0, -18.0), (-31.0, -30.0), (-32.5, -36.0)],  # lot -> beach
         [(-58.0, 38.0), (-60.0, 47.0), (-56.0, 54.0)]]                 # lot -> bay-side yard


def _canopy_mask(x, y, F):
    """0..1 tree canopy (dark) on far silhouette keys, the far ends of both keys and the
    background islets; reaches almost to the waterline so distant keys silhouette dark."""
    e = 4.0 * fbm(x, y, 25.0, 2, SEED + 97)
    c = _sstep(-3.0, 6.0, F["sil_d"] + e)
    far_end = _sstep(1500.0, 1900.0, np.abs(x - 200.0))
    c = np.maximum(c, far_end * _sstep(2.0, 10.0, F["d_key"] + e))
    c = np.maximum(c, _sstep(-1.0, 5.0, F["isl_bg"] + 0.5 * e))
    return c


def land_cover(x, y):
    """Masks (float32 arrays, same shape as the input) in [0, 1]:
    groundcover (weed/grass/creeper mats over the soil, 0..1 density), green (0 dry straw ..
    1 lush green, meaningful where groundcover > 0), yard (house yards, light ground),
    sand, gravel (limestone pad / road shoulders), soil (sandy soil + scrub), mud (mangrove),
    fill (limerock embankment faces / abutment spill slopes), path (compacted tracks),
    shore (natural shoreline band, tide-line wrack),
    silt (dredged cuts / deep channel), seagrass (density), scar (prop scars), road (under
    the highway), beach (ocean beach weight), canopy (far-key tree canopy),
    plus shore_d (signed distance to the key shorelines, + inland) and z (= height)."""
    out, shape = _chunked(_cover, x, y)
    return {k: v.reshape(shape) for k, v in out.items()}


def canopy_height(x, y):
    """Tree-canopy height above ground for the far silhouette keys, the far ends of both keys
    and the background islets (used only by Terrain_Far). Bumpy tree line (12-60 m)."""
    def f(a, b):
        F = _fields(a, b)
        e = 4.0 * fbm(a, b, 25.0, 2, SEED + 97)
        bumps = 1.0 * fbm(a, b, 14.0, 2, SEED + 98) + 0.5 * fbm(a, b, 6.0, 1, SEED + 99)
        c = _sstep(-3.0, 16.0, F["sil_d"] + e) * (4.5 + 1.5 * fbm(a, b, 60.0, 2, SEED + 95) + bumps)
        # the far ends of the two keys get scrub/mangrove canopy too
        far_end = _sstep(1500.0, 1900.0, np.abs(a - 200.0))
        c = np.maximum(c, far_end * _sstep(2.0, 18.0, F["d_key"] + e) * (3.8 + 1.2 * fbm(a, b, 50.0, 2, SEED + 96) + bumps))
        # background islets (no vegetation clumps there): low mangrove dome
        c = np.maximum(c, _sstep(-1.0, 12.0, F["isl_bg"] + 0.5 * e) * (3.8 + 0.8 * bumps))
        return np.maximum(c, 0.0)
    out, shape = _chunked(f, x, y)
    return out.reshape(shape)


def height_grid(extent=HMAP_EXTENT, res=0.5):
    """Regular grid of heights: returns (z[ny, nx] float32, xs, ys); row 0 = ymin."""
    x0, x1, y0, y1 = extent
    xs = np.arange(x0, x1 + 1e-6, res)
    ys = np.arange(y0, y1 + 1e-6, res)
    X, Y = np.meshgrid(xs, ys)
    return height(X, Y).astype(np.float32), xs, ys


if __name__ == "__main__":
    import time
    pts = {"road x=-100": (-100, 0), "road x=0": (0, 0), "abut x=20": (20, 0), "park": (-40, 25),
           "shop": (-35, 44), "bulkhead land": (-30, 55.5), "basin": (-30, 70), "beach mid": (-30, -44),
           "spit root": (40, -10), "spit end": (105, -47), "flats": (60, 90), "channel": (180, 0),
           "channel n": (205, 200), "ocean -200": (0, -200), "ocean -600": (0, -600), "islet": (150, 210),
           "far key": (500, 0), "dredge": (60, 128), "far road": (420, 0), "interior": (-200, 30)}
    for k, (a, b) in pts.items():
        print(f"{k:16s} z={height(a, b):7.3f}")
    X, Y = np.meshgrid(np.linspace(-330, 470, 1000), np.linspace(-270, 380, 1000))
    t = time.time(); z = height(X, Y); print("1M pts", round(time.time() - t, 2), "s", z.min(), z.max())
    t = time.time(); m = land_cover(X[::2, ::2], Y[::2, ::2]); print("cover 250k", round(time.time() - t, 2), "s")
