"""Vegetation scatter for the master scene: mangrove fringes and islets, dune band, road grass,
embankment shrubs, inland scrub, hub ground cover, far key. All instancing (GN point scatter)."""
import math
import zlib

import numpy as np

import asm_config as C
import asm_lib as L
import terrain_fn

TAU = 2.0 * math.pi
MANG = ["veg:AST_Mangrove_A", "veg:AST_Mangrove_B", "veg:AST_Mangrove_C", "veg:AST_Mangrove_D"]
MANG_TALL = ["veg:AST_Mangrove_D", "veg:AST_Mangrove_A"]
MANG_OPEN = ["veg:AST_Mangrove_A", "veg:AST_Mangrove_D"]      # open prop roots: belt ends, creeks, dock, foregrounds
MANG_FILL = ["veg:AST_Mangrove_B", "veg:AST_Mangrove_C"]      # low skirt: continuous belts


def _near_camera(x, y, r=45.0):
    for (name, loc, target, lens, opt) in C.CAMERAS:
        if loc[2] < 0 or loc[2] < 8.0:
            if math.hypot(x - loc[0], y - loc[1]) < r:
                return True
    return False


def mang_pick(rs, x, y, open_roots):
    """B/C fillers for the continuous belt, A/D where roots should read."""
    if open_roots or _near_camera(x, y) or (-75.0 < x < 5.0 and 40.0 < y < 110.0):   # dock / hub water
        return MANG_OPEN[rs.integers(0, 2)] if rs.random() < 0.8 else MANG_FILL[rs.integers(0, 2)]
    return MANG_FILL[rs.integers(0, 2)] if rs.random() < 0.88 else MANG_OPEN[rs.integers(0, 2)]
SEEDL = ["veg:AST_Mangrove_Seedling_A", "veg:AST_Mangrove_Seedling_B"]
SHRUBS = ["veg:AST_SeaGrape_A", "veg:AST_SeaGrape_B", "veg:AST_Buttonwood_A", "veg:AST_Buttonwood_B"]
TUFTS = ["veg:AST_GrassTuft_A", "veg:AST_GrassTuft_B", "veg:AST_GrassTuft_C", "veg:AST_GrassTuft_D"]
OATS = ["veg:AST_SeaOats_A", "veg:AST_SeaOats_B", "veg:AST_SeaOats_C"]


class Bucket:
    """Collects points per source collection, emitted as one GN object per source."""

    def __init__(self, prefix, coll, cat="veg", ground=True):
        self.prefix, self.coll, self.cat, self.ground = prefix, coll, cat, ground
        self.d = {}

    def add(self, spec, x, y, z, rz, sc, rx=0.0, ry=0.0, upright=False):
        self.d.setdefault(spec, []).append((x, y, z, rz, sc, rx, ry, 1.0 if upright else 0.0))

    def add_many(self, spec, X, Y, Z, RZ, SC):
        for t in zip(X, Y, Z, RZ, SC):
            self.add(spec, *t)

    def emit(self):
        n = 0
        O = C.ORGANIC
        for spec, rows in self.d.items():
            a = np.array(rows, dtype=np.float64)
            name = "%s_%s" % (self.prefix, spec.split(":")[1].replace("AST_", ""))
            sxyz = None
            if any(k in spec for k in O["specs"]):
                # break the "broccoli" look: independent X/Y/Z stretch + small tilt (not for upright rows)
                rs = L.rng(zlib.crc32(name.encode()) % 100000)
                m = len(a)
                sxyz = np.stack([rs.uniform(*O["sxy"], m), rs.uniform(*O["sxy"], m), rs.uniform(*O["sz"], m)], 1)
                tilt = np.radians(rs.uniform(0.0, O["tilt_deg"], m)) * (1.0 - a[:, 7])
                ph = rs.uniform(0, TAU, m)
                a[:, 5] += tilt * np.cos(ph)
                a[:, 6] += tilt * np.sin(ph)
            ob = L.gn_scatter(name, spec, a[:, :3], a[:, 3], a[:, 4], self.coll, rx=a[:, 5], ry=a[:, 6],
                              cat=self.cat, ground=self.ground, sxyz=sxyz)
            if ob is not None:
                n += len(a)
        self.d = {}
        return n


def jitter_grid(x0, x1, y0, y1, s, rs):
    xs = np.arange(x0, x1, s)
    ys = np.arange(y0, y1, s)
    X, Y = np.meshgrid(xs, ys)
    X = X.ravel() + rs.uniform(-0.45, 0.45, X.size) * s
    Y = Y.ravel() + rs.uniform(-0.45, 0.45, Y.size) * s
    return X, Y


def choice(rs, items, n, p=None):
    return [items[i] for i in rs.choice(len(items), size=n, p=p)]


# --------------------------------------------------------------------------- mangrove fringes
def _profile_stations(x0, x1, step, rs):
    xs = []
    x = x0 + rs.uniform(0, step[0])
    while x < x1:
        xs.append(x)
        x += rs.uniform(*step)
    return np.array(xs)


def fringe(name, x0, x1, y_land, y_water, step_scale, gaps, B, rs):
    """Mangrove belt along a shore searched in columns: front row standing in the water (z=0, prop
    roots visible), a belt 10-25 m deep of sunk, interlocking clumps behind it, buttonwood/sea grape
    behind the belt, seedlings seaward."""
    M = C.MANGROVE
    sgn = 1.0 if y_water > y_land else -1.0
    xs = _profile_stations(x0, x1, tuple(s * step_scale for s in M["outer_step"]), rs)
    if len(xs) == 0:
        return 0
    dy = 0.25
    ys = np.arange(0.0, abs(y_water - y_land), dy)
    XX = np.repeat(xs[:, None], len(ys), 1)
    YY = y_land + sgn * np.repeat(ys[None, :], len(xs), 0)
    ZZ = L.H(XX, YY)
    depth_noise = terrain_fn.fbm(xs, np.full_like(xs, y_land), 60.0, 2, 611)
    rim_noise = terrain_fn.fbm(xs, np.full_like(xs, y_land + 7.0), M["rim_gap_noise"], 2, 613)
    count = 0
    lo, hi = M["outer_band"]
    creeks = _creeks(x0, x1, gaps, rs)
    c0, c1 = M["canopy_range"]

    def canopy(xq, yq, t):
        """canopy-height multiplier: low-frequency patches, taller toward the back (t 0 rim .. 1 back)."""
        n = float(terrain_fn.fbm(np.array([xq]), np.array([yq]), M["canopy_noise"], 2, 617)[0])
        f = c0 + (c1 - c0) * min(1.0, max(0.0, 0.5 + 0.9 * n))
        return f * (M["canopy_rim"] + (1.0 - M["canopy_rim"] + M["canopy_back_boost"]) * t)
    for i, x in enumerate(xs):
        z = ZZ[i]
        wet = np.nonzero(z < 0.0)[0]
        if len(wet) == 0 or wet[0] == 0:
            continue
        j0 = wet[0]
        y0 = YY[i, j0]
        gf = [g[2] for g in gaps if g[0] <= x <= g[1]]
        in_gap = bool(gf)
        band = np.nonzero((z >= lo) & (z <= hi))[0]
        band = band[np.abs(band - j0) < int(7.0 / dy)]
        jx = x + rs.uniform(-0.8, 0.8)
        rim_gap = rim_noise[i] < M["rim_gap_threshold"]
        if len(band) and not in_gap and not rim_gap and not _in_creek(creeks, jx, 0.0):
            j = rs.choice(band)
            yy = YY[i, j]
            if not L.no_veg_mask(np.array([jx]), np.array([yy]))[0]:
                edge = (jx - x0 < 15.0) or (x1 - jx < 15.0) or _in_creek(creeks, jx - 4.0, 0.0) or \
                    _in_creek(creeks, jx + 4.0, 0.0) or any(abs(jx - g[0]) < 6.0 or abs(jx - g[1]) < 6.0 for g in gaps)
                B.add(mang_pick(rs, jx, yy, edge), jx, yy, 0.0, rs.uniform(0, TAU),
                      rs.uniform(*M["outer_scale"]) * canopy(jx, yy, 0.0), upright=True)
                count += 1
        # belt behind the front row
        d0, d1 = M["belt_depth"]
        depth = d0 + (d1 - d0) * np.clip(0.5 + 0.8 * depth_noise[i], 0, 1)
        if in_gap:
            depth *= gf[0]
        k = 1
        off = 0.5 * (i % 2)
        while (k - 0.5) * M["belt_row"] < depth:
            xi = x + (off - 0.25) * M["outer_step"][0] + rs.uniform(-1.2, 1.2)
            yi = y0 - sgn * ((k - 0.4) * M["belt_row"] + rs.uniform(-1.0, 1.0))
            k += 1
            zi = float(L.H(xi, yi))
            if zi < -0.3 or L.no_veg_mask(np.array([xi]), np.array([yi]), 1.0)[0]:
                continue
            dshore = abs(yi - y0)
            if _in_creek(creeks, xi, dshore):
                continue
            if rim_gap and k <= 2 and rs.random() < 0.5:      # patchy rim continues one row in
                continue
            t = min(1.0, dshore / max(depth, 1.0))
            spec = mang_pick(rs, xi, yi, _in_creek(creeks, xi - 3.0, dshore) or _in_creek(creeks, xi + 3.0, dshore))
            B.add(spec, xi, yi, max(zi, 0.0) - rs.uniform(*M["belt_sink"]), rs.uniform(0, TAU),
                  rs.uniform(*M["belt_scale"]) * canopy(xi, yi, t))
            count += 1
        # back edge: buttonwood / sea grape
        if rs.random() < 0.6 and not (in_gap and gf[0] == 0.0):
            xb = x + rs.uniform(-2.5, 2.5)
            yb = y0 - sgn * (depth + rs.uniform(*M["back_inland_extra"]))
            zb = float(L.H(xb, yb))
            if zb > 0.3 and not L.no_veg_mask(np.array([xb]), np.array([yb]), 1.5)[0]:
                B.add(SHRUBS[rs.integers(0, 4)], xb, yb, zb - 0.05, rs.uniform(0, TAU), rs.uniform(0.85, 1.3))
                count += 1
        # seedlings seaward, in little groups
        if rs.random() < M["seedling_prob"] and not _in_creek(creeks, x, 0.0):
            sea = np.nonzero((z > -0.3) & (z < -0.03))[0]
            sea = sea[(sea > j0 + 4) & (sea < j0 + int(M["seedling_reach"] / dy))]
            if len(sea):
                j = rs.choice(sea)
                cx, cy = x + rs.uniform(-2, 2), YY[i, j]
                for _ in range(rs.integers(3, 8)):
                    B.add(SEEDL[rs.integers(0, 2)], cx + rs.normal(0, 1.2), cy + rs.normal(0, 0.9), 0.0,
                          rs.uniform(0, TAU), rs.uniform(0.8, 1.3))
                    count += 1
    return count


def _creeks(x0, x1, gaps, rs):
    """2-3 narrow wandering tidal creeks per belt, away from the deliberate gaps."""
    M = C.MANGROVE
    out = []
    n = int(rs.integers(M["creeks_per_belt"][0], M["creeks_per_belt"][1] + 1))
    tries = 0
    while len(out) < n and tries < 200:
        tries += 1
        cx = rs.uniform(x0 + 15.0, x1 - 15.0)
        if any(g[0] - 12.0 <= cx <= g[1] + 12.0 for g in gaps) or any(abs(cx - c[0]) < 40.0 for c in out):
            continue
        out.append((cx, rs.uniform(*M["creek_width"]), rs.uniform(*M["creek_wander"]), rs.uniform(0, TAU)))
    return out


def _in_creek(creeks, x, d):
    """True if shore station x at depth d (m inland from the shoreline) lies inside a creek."""
    for (cx, w, amp, ph) in creeks:
        half = 0.5 * w * (1.0 + 0.6 * max(0.0, 1.0 - d / 6.0))      # mouth a bit wider
        if abs(x - (cx + amp * math.sin(d / 7.0 + ph) * min(1.0, d / 5.0))) < half:
            return True
    return False


def mangrove_fringes(coll):
    B = Bucket("VEG_Mangrove", coll, cat="mangrove", ground=False)
    rs = L.rng(101)
    total = 0
    for (name, x0, x1, yl, yw, ss) in C.SHORES:
        n = fringe(name, x0, x1, yl, yw, ss, C.SHORE_GAPS.get(name, []), B, rs)
        L.log("mangrove belt %s: %d plants" % (name, n))
        total += n
    total += islets(B)
    B.emit()
    return total


def islets(B):
    """Every spec islet from instanced clumps: jittered hex packing inside a noise-perturbed outline,
    larger toward the middle (dome profile), creeks cut into the bigger ones, seedlings around."""
    cfg = C.ISLET_PACK
    rs = L.rng(cfg["seed"])
    n = 0
    s = cfg["spacing"]
    for idx, (cx, cy, r, creeks) in enumerate(C.ISLETS):
        R = r * cfg.get("outline_r", 1.08)
        rows = np.arange(-R * 1.4, R * 1.4, s * 0.866)
        pts = []
        for ri, yy in enumerate(rows):
            xs = np.arange(-R * 1.4, R * 1.4, s) + (0.5 * s if ri % 2 else 0.0)
            for xx in xs:
                pts.append((xx + rs.uniform(-0.3, 0.3) * s, yy + rs.uniform(-0.3, 0.3) * s))
        P = np.array(pts)
        ang = np.arctan2(P[:, 1], P[:, 0])
        d = np.hypot(P[:, 0], P[:, 1])
        wob = (1.0 + cfg["outline_noise"] * terrain_fn.fbm(np.cos(ang) * 3 + idx * 17, np.sin(ang) * 3, 1.3, 3, 700 + idx)
               + 0.10 * np.sin(2 * ang + idx))
        Rl = R * wob
        zc = L.H(cx + P[:, 0], cy + P[:, 1])
        keep = (d < Rl) | ((zc > -0.12) & (d < 2.2 * r))   # also cover the terrain's whole mud rim
        Rl = np.maximum(Rl, np.where(keep, d / 0.9, Rl))
        # creeks: thin wandering cuts from the rim inward
        for c in range(creeks):
            a0 = rs.uniform(0, TAU)
            ux, uy = math.cos(a0), math.sin(a0)
            t = P[:, 0] * ux + P[:, 1] * uy
            perp = -P[:, 0] * uy + P[:, 1] * ux - 3.0 * np.sin(t / (0.25 * R))
            keep &= ~((t > 0.25 * R) & (np.abs(perp) < 2.6))
        P, d, Rl = P[keep], d[keep], Rl[keep]
        rho = d / Rl
        X, Y = cx + P[:, 0], cy + P[:, 1]
        Z = L.H(X, Y)
        for x, y, z, q in zip(X, Y, Z, rho):
            rim = q > 0.82
            if rim:
                sc = rs.uniform(*cfg["rim_scale"])
                zz = 0.0
                spec = mang_pick(rs, x, y, rs.random() < 0.25)
            else:
                t = 1.0 - q
                sc = cfg["core_scale"][0] + (cfg["core_scale"][1] - cfg["core_scale"][0]) * min(1.0, t * 1.6) + rs.uniform(-0.08, 0.08)
                zz = max(float(z), 0.0) - rs.uniform(0.15, 0.35)
                spec = mang_pick(rs, x, y, False)
            B.add(spec, x, y, zz, rs.uniform(0, TAU), sc, upright=rim)
            n += 1
        # seedlings in the shallows around
        for _ in range(max(1, int(0.3 * r / 2.5))):
            a = rs.uniform(0, TAU)
            dd = R * (1.0 + cfg["outline_noise"] * 0.5) + rs.uniform(0.5, 5.0)
            gx, gy = cx + math.cos(a) * dd, cy + math.sin(a) * dd
            for _ in range(rs.integers(2, 6)):
                B.add(SEEDL[rs.integers(0, 2)], gx + rs.normal(0, 1.1), gy + rs.normal(0, 1.1), 0.0,
                      rs.uniform(0, TAU), rs.uniform(0.8, 1.3))
                n += 1
    L.log("islets (clumps): %d plants" % n)
    return n


def far_islets(coll):
    rs = L.rng(102)
    native = {"A": 17.0, "B": 35.0, "C": 58.0}
    n = 0
    for (cx, cy, r, which, rot) in C.FAR_ISLETS:
        spec = "veg:AST_MangroveIslet_Far_" + which
        parts = [(cx, cy, r, rot)]
        if r > 75.0:
            k = int(math.ceil((r / 58.0) ** 2 * 0.9))
            parts = []
            for i in range(k):
                a = rs.uniform(0, TAU); d = rs.uniform(0, 0.55 * r) if i else 0.0
                parts.append((cx + math.cos(a) * d, cy + math.sin(a) * d, 58.0 * rs.uniform(1.0, 1.3), rs.uniform(0, 360)))
        for (x, y, rr, rt) in parts:
            ob = L.inst(spec, (x, y, 0.0), rt, 1.0, coll, cat="islet", ground=False)
            if ob is None:
                continue
            s = rr / native[which]
            ob.scale = (s * rs.uniform(0.92, 1.08), s * rs.uniform(0.92, 1.08), rs.uniform(0.95, 1.08))
            n += 1
    L.log("far islets: %d instances" % n)
    return n


# --------------------------------------------------------------------------- beaches
def _tangent_angle(X, Y):
    e = 0.6
    gx = L.H(X + e, Y) - L.H(X - e, Y)
    gy = L.H(X, Y + e) - L.H(X, Y - e)
    return np.arctan2(gy, gx) + math.pi / 2.0


def dune(coll, cfg, tag, rs_seed, wrack=True):
    rs = L.rng(rs_seed)
    B = Bucket("VEG_Dune_" + tag, coll)
    X, Y = jitter_grid(cfg["x0"], cfg["x1"], cfg["y0"], cfg["y1"], cfg["spacing"], rs)
    lc = terrain_fn.land_cover(X, Y)
    z = lc["z"]
    bad = L.no_veg_mask(X, Y, 0.8) | (lc["path"] > 0.3) | (lc["gravel"] > 0.3)
    beachy = (lc["sand"] > 0.5) & (lc["shore_d"] < 30.0)
    nfield = terrain_fn.fbm(X, Y, 9.0, 3, 501)
    # sea oats drifts on the back beach
    k = beachy & ~bad & (z > 0.62) & (z < 1.6) & (nfield > -0.05)
    k &= rs.random(X.size) < 0.55
    sel = np.nonzero(k)[0]
    for i in sel:
        B.add(OATS[rs.integers(0, 3)], X[i], Y[i], z[i] - 0.03, rs.uniform(0, TAU), rs.uniform(0.8, 1.25))
    # grass between
    k2 = beachy & ~bad & (z > 0.5) & (z < 1.6) & ~k & (rs.random(X.size) < 0.35)
    for i in np.nonzero(k2)[0]:
        B.add(TUFTS[rs.integers(0, 4)], X[i], Y[i], z[i] - 0.02, rs.uniform(0, TAU), rs.uniform(0.8, 1.4))
    # beach vine runners at the dune toe
    k3 = beachy & ~bad & (z > 0.36) & (z < 0.7) & (nfield > 0.1) & (rs.random(X.size) < 0.07)
    for i in np.nonzero(k3)[0]:
        B.add("veg:AST_BeachVine_A", X[i], Y[i], z[i] - 0.02, rs.uniform(0, TAU), rs.uniform(0.7, 1.2))
    n = len(sel) + int(k2.sum()) + int(k3.sum())
    if wrack:
        # wrack as broken lines along two tide marks, aligned with the shore
        W = C.WRACK
        brk = terrain_fn.fbm(X, Y, W["break_noise"], 2, 509) > W["break_min"]
        inband = np.zeros(X.size, dtype=bool)
        for (b0, b1) in W["bands"]:
            inband |= (z > b0) & (z < b1)
        kw = beachy & ~bad & inband & brk & (rs.random(X.size) < W["prob"])
        idx = np.nonzero(kw)[0]
        ang = _tangent_angle(X[idx], Y[idx])
        for i, a in zip(idx, ang):
            B.add("veg:AST_Wrack_A" if rs.random() < 0.6 else "veg:AST_Wrack_B", X[i], Y[i], z[i] - 0.01,
                  a + rs.normal(0, 0.15), rs.uniform(0.8, 1.3))
        n += len(idx)
        kd = beachy & ~bad & (z > 0.25) & (z < 0.6) & (rs.random(X.size) < 0.0035)
        ground_cams = [loc for (_n, loc, _t, _l, _o) in C.CAMERAS if loc[2] < 4.0]
        for i in np.nonzero(kd)[0]:
            spec = "veg:AST_Driftwood_A" if rs.random() < 0.5 else "veg:AST_Driftwood_B"
            rot, sc = rs.uniform(0, TAU), rs.uniform(0.85, 1.15)
            if any(math.hypot(X[i] - c[0], Y[i] - c[1]) < 12.0 for c in ground_cams):
                continue          # no big log right in front of a ground camera (CAM_F)
            B.add(spec, X[i], Y[i], z[i] - 0.03, rot, sc)
            n += 1
    B.emit()
    L.log("dune %s: %d plants/litter" % (tag, n))
    return n


def shells_and_rocks(coll):
    rs = L.rng(201)
    B = Bucket("PROPS_Beach", coll, cat="prop")
    nshell = beach_dress(B)
    # rock scatter at the bulkhead returns and under the west bridge end
    spots = [(-64.5, 54.0, 3.0, 6), (-4.0, 54.0, 3.0, 6), (24.0, 4.0, 6.0, 10), (30.0, -6.0, 5.0, 6), (346.0, 8.0, 5.0, 6)]
    nr = 0
    for (cx, cy, rad, cnt) in spots:
        for _ in range(cnt):
            x, y = cx + rs.normal(0, rad * 0.5), cy + rs.normal(0, rad * 0.5)
            if abs(y) < 6.6:
                continue
            B.add(["veg:AST_RockScatter_A", "veg:AST_RockScatter_B", "veg:AST_RockScatter_C"][rs.integers(0, 3)],
                  x, y, float(L.H(x, y)) - 0.03, rs.uniform(0, TAU), rs.uniform(0.8, 1.3))
            nr += 1
    B.emit()
    L.log("shells %d, rock scatters %d" % (nshell, nr))


def _beach_candidates(rs, z0, z1, step=0.9):
    cfg = C.BEACH_DRESS
    x0, x1, y0, y1 = cfg["region"]
    X, Y = jitter_grid(x0, x1, y0, y1, step, rs)
    lc = terrain_fn.land_cover(X, Y)
    k = (lc["z"] > z0) & (lc["z"] < z1) & (lc["sand"] > 0.4) & ~L.no_veg_mask(X, Y, 0.6) & (lc["path"] < 0.3)
    for (name, loc, target, lens, opt) in C.CAMERAS:      # nothing big right in front of a ground camera
        if loc[2] < 4.0:
            k &= np.hypot(X - loc[0], Y - loc[1]) > 12.0
    return X[k], Y[k], lc["z"][k]


def beach_dress(B):
    """South beach + spit: shells in small groups near the wrack lines, driftwood, coconuts + fronds."""
    cfg = C.BEACH_DRESS
    rs = L.rng(cfg["seed"])
    n = 0
    X, Y, Z = _beach_candidates(rs, 0.14, 0.5)
    if len(X) == 0:
        return 0
    for gi in rs.choice(len(X), size=min(cfg["shell_groups"], len(X)), replace=False):
        for _ in range(rs.integers(cfg["shells_per_group"][0], cfg["shells_per_group"][1] + 1)):
            x, y = X[gi] + rs.normal(0, 0.45), Y[gi] + rs.normal(0, 0.35)
            B.add("props:AST_Prop_ConchShell", x, y, float(L.H(x, y)) - 0.012, rs.uniform(0, TAU),
                  rs.uniform(*cfg["shell_scale"]), rx=rs.normal(0, 0.12), ry=rs.normal(0, 0.12))
            n += 1
    Xd, Yd, Zd = _beach_candidates(rs, 0.22, 0.75)
    for i in rs.choice(len(Xd), size=min(cfg["driftwood"], len(Xd)), replace=False):
        spec = ["props:AST_Prop_Driftwood_Log", "props:AST_Prop_Driftwood_Branches", "veg:AST_Driftwood_A",
                "veg:AST_Driftwood_B"][rs.integers(0, 4)]
        B.add(spec, Xd[i], Yd[i], Zd[i] - 0.04, rs.uniform(0, TAU), rs.uniform(0.85, 1.15))
        n += 1
    Xw, Yw, Zw = _beach_candidates(rs, 0.3, 0.48)          # upper wrack line
    for i in rs.choice(len(Xw), size=min(cfg["coconuts"] + cfg["fronds"], len(Xw)), replace=False)[:cfg["coconuts"]]:
        B.add("palms:AST_Coconuts_Ground", Xw[i], Yw[i], Zw[i], rs.uniform(0, TAU), rs.uniform(0.9, 1.1))
        n += 1
    for i in rs.choice(len(Xw), size=min(cfg["fronds"], len(Xw)), replace=False):
        B.add("palms:AST_Frond_Fallen", Xw[i], Yw[i], Zw[i] + 0.01, rs.uniform(0, TAU), rs.uniform(0.75, 1.0))
        n += 1
    return n


def screen_to_ground(cam_name, u, v):
    """World point where the ray through screen (u, v) (0..1, v from the bottom) of a camera meets the
    terrain (sea level floor). None if it never comes down."""
    import bpy
    from mathutils import Vector
    ob = bpy.data.objects.get(cam_name)
    if ob is None:
        return None
    sc = bpy.context.scene
    fr = ob.data.view_frame(scene=sc)                    # tr, br, bl, tl in camera space
    tr, br, bl, tl = fr
    p = bl + (br - bl) * u + (tl - bl) * v
    d = (ob.matrix_world.to_3x3() @ p).normalized()
    o = ob.matrix_world.translation
    t = 0.0
    for _ in range(4000):
        t += 0.02
        q = o + d * t
        g = max(float(L.H(q.x, q.y)), -2.0)
        if q.z <= g:
            return (q.x, q.y, g)
        if t > 200:
            break
    return None


def cam_details(coll):
    """Small foreground details placed through a camera (CAM_F bottom-right: conch + driftwood)."""
    import bpy
    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y = C.RENDER["res"]
    bpy.context.view_layer.update()          # camera matrix_world is stale right after D.cameras()
    n = 0
    for (spec, u, v, rot, s) in C.CAM_F_DETAIL:
        p = None
        for dv in (0.0, -0.03, -0.06, -0.09):          # nearest screen spot that lands on dry sand
            for du in (0.0, -0.04, -0.08, -0.12, -0.16, -0.2, -0.25):
                q = screen_to_ground("CAM_F_Beach", u + du, max(0.02, v + dv))
                if q is not None and q[2] > 0.04:
                    p = q
                    break
            if p is not None:
                break
        if p is None and n:                              # next to the previous detail, on dry sand
            for (dx, dy) in ((1.2, -0.3), (0.9, 0.5), (1.6, 0.2), (0.6, 0.9), (2.0, 0.6)):
                x, y = last[0] + dx, last[1] + dy
                z = float(L.H(x, y))
                if z > 0.04:
                    p = (x, y, z)
                    break
        if p is None:
            L.log("CAM_F detail %s: no ground hit" % spec)
            continue
        last = p
        if L.inst(spec, (p[0], p[1], p[2] - 0.015), rot, s, coll, cat="prop") is not None:
            n += 1
            L.log("CAM_F detail %s at (%.2f, %.2f, %.2f)" % (spec, *p))
    return n


# --------------------------------------------------------------------------- road / inland
def road_grass(coll):
    cfg = C.GRASS_ROAD
    rs = L.rng(cfg["seed"])
    B = Bucket("VEG_RoadGrass", coll)
    n = 0
    for (x0, x1) in cfg["x_ranges"]:
        for side in (-1.0, 1.0):
            X, Y = jitter_grid(x0, x1, cfg["y0"], cfg["y1"], cfg["spacing"], rs)
            Y = Y * side
            d = np.abs(Y) - cfg["y0"]
            p = np.exp(-np.maximum(d, 0) / cfg["falloff"])
            p *= 0.6 + 0.4 * np.clip(terrain_fn.fbm(X, Y, 6.0, 2, 77) + 0.5, 0, 1)
            k = (rs.random(X.size) < p) & (np.abs(Y) >= 6.55)
            X, Y = X[k], Y[k]
            z = L.H(X, Y)
            k = (z > 0.4) & ~L.no_veg_mask(X, Y)
            X, Y, z = X[k], Y[k], z[k]
            for i in range(len(X)):
                B.add(TUFTS[rs.integers(0, 4)], X[i], Y[i], z[i] - 0.02, rs.uniform(0, TAU), rs.uniform(0.8, 1.45))
            n += len(X)
    B.emit()
    L.log("road grass: %d tufts" % n)
    return n


def toe_shrubs(coll, pole_xy):
    cfg = C.SHRUB_TOE
    rs = L.rng(cfg["seed"])
    B = Bucket("VEG_ToeShrubs", coll)
    import common
    n = 0
    px = np.array([p[0] for p in pole_xy]) if pole_xy else np.array([1e9])
    py = np.array([p[1] for p in pole_xy]) if pole_xy else np.array([1e9])
    for (x0, x1) in cfg["x_ranges"]:
        for side in (-1.0, 1.0):
            for x in np.arange(x0, x1, cfg["spacing"]):
                if rs.random() > cfg["keep"]:
                    continue
                toe = 8.2 + 2.5 * max(0.0, float(common.road_z(x)) - 0.12 - 1.2)
                for _ in range(rs.integers(1, 3)):
                    xx = x + rs.uniform(-2.5, 2.5)
                    yy = side * (toe + rs.uniform(-0.5, 3.5))
                    if abs(yy) < 7.6:
                        continue
                    if np.min(np.hypot(px - xx, py - yy)) < 2.2:
                        continue
                    zz = float(L.H(xx, yy))
                    if zz < 0.35 or L.no_veg_mask(np.array([xx]), np.array([yy]), 1.0)[0]:
                        continue
                    B.add(SHRUBS[rs.integers(0, 4)], xx, yy, zz - 0.03, rs.uniform(0, TAU), rs.uniform(0.75, 1.2))
                    n += 1
    B.emit()
    L.log("embankment toe shrubs: %d" % n)
    return n


def inland(coll, regions, tag, seed, shrubs=True, tuft_keep=1.0):
    """Sea grape / buttonwood clusters + grass tufts on soil areas of the keys' interiors."""
    rs = L.rng(seed)
    B = Bucket("VEG_Inland_" + tag, coll)
    ns = ng = 0
    for (x0, x1, y0, y1) in regions:
        X, Y = jitter_grid(x0, x1, y0, y1, C.INLAND_SCRUB["spacing"], rs)
        lc = terrain_fn.land_cover(X, Y)
        nf = terrain_fn.fbm(X, Y, 40.0, 2, 303)
        cover = lc.get("groundcover", lc["soil"])
        k = (lc["z"] > 0.45) & (cover > 0.3) & (nf > C.INLAND_SCRUB["noise_min"]) & ~L.no_veg_mask(X, Y, 2.0) & (lc["path"] < 0.2)
        k &= np.abs(Y) > C.INLAND_SCRUB["road_clear"]
        if not shrubs:
            k &= False
        for x, y in zip(X[k], Y[k]):
            for _ in range(rs.integers(1, 3)):
                xx, yy = x + rs.normal(0, 1.6), y + rs.normal(0, 1.6)
                zz = float(L.H(xx, yy))
                if zz < 0.4 or L.no_veg_mask(np.array([xx]), np.array([yy]), 1.5)[0]:
                    continue
                B.add(SHRUBS[rs.integers(0, 4)], xx, yy, zz - 0.03, rs.uniform(0, TAU), rs.uniform(0.8, 1.35))
                ns += 1
        # grass on the soil, clumped
        X, Y = jitter_grid(x0, x1, y0, y1, 1.15, rs)
        lc = terrain_fn.land_cover(X, Y)
        nf = terrain_fn.fbm(X, Y, 7.0, 2, 304)
        cover = lc.get("groundcover", lc["soil"]) * (1.0 - lc.get("yard", 0.0))
        p = np.clip(cover * 0.9 + 0.25 * lc["sand"] * (lc["shore_d"] > 12), 0, 1) * np.clip(nf + 0.6, 0, 1) * tuft_keep
        if GLADES:
            p = np.where(_in_glade(X, Y), p * 0.15, p)        # open glades stay open
        k = (rs.random(X.size) < p) & (lc["z"] > 0.45) & ~L.no_veg_mask(X, Y, 0.3) & (lc["path"] < 0.3) & (lc["gravel"] < 0.4)
        for x, y, z in zip(X[k], Y[k], lc["z"][k]):
            B.add(TUFTS[rs.integers(0, 4)], x, y, z - 0.02, rs.uniform(0, TAU), rs.uniform(0.8, 1.5))
            ng += 1
    B.emit()
    L.log("inland %s: %d shrubs, %d tufts" % (tag, ns, ng))


def hub_ground(coll):
    """Denser grass + low plants around the hub yard (soil, edges of pads, around the tiki hut)."""
    rs = L.rng(C.HUB_GROUND["seed"])
    B = Bucket("VEG_HubGround", coll)
    X, Y = jitter_grid(-72.0, 30.0, -20.0, 56.0, C.HUB_GROUND["spacing"], rs)
    lc = terrain_fn.land_cover(X, Y)
    nf = terrain_fn.fbm(X, Y, 4.0, 3, 305)
    edge = np.clip(lc.get("groundcover", lc["soil"]) + 0.6 * lc["sand"] * (lc["shore_d"] > 6), 0, 1) * (1.0 - lc.get("yard", 0.0))
    p = edge * np.clip(nf + 0.55, 0, 1) * 0.8
    k = (rs.random(X.size) < p) & (lc["z"] > 0.6) & ~L.no_veg_mask(X, Y, 0.25) & (lc["path"] < 0.25) & (lc["gravel"] < 0.35)
    for x, y, z in zip(X[k], Y[k], lc["z"][k]):
        B.add(TUFTS[rs.integers(0, 4)], x, y, z - 0.02, rs.uniform(0, TAU), rs.uniform(0.8, 1.5))
    n = int(k.sum())
    B.emit()
    L.log("hub ground: %d tufts" % n)


def palm_litter(coll, palms):
    rs = L.rng(401)
    B = Bucket("VEG_PalmLitter", coll, cat="litter")
    n = 0
    for (spec, x, y) in palms:
        if "Coco" not in spec:
            continue
        for _ in range(rs.integers(1, 3)):
            a, r = rs.uniform(0, TAU), rs.uniform(1.5, 3.8)
            xx, yy = x + math.cos(a) * r, y + math.sin(a) * r
            if L.in_rects(np.array([xx]), np.array([yy]), list(L.FOOTPRINTS.values()) + C.NO_VEG[2:4])[0] or abs(yy) < 6.6:
                continue
            zz = float(L.H(xx, yy))
            if zz < 0.15:
                continue
            B.add("palms:AST_Frond_Fallen", xx, yy, zz + 0.01, a + rs.normal(0, 0.4), rs.uniform(0.8, 1.1))
            n += 1
        if rs.random() < 0.8:
            a, r = rs.uniform(0, TAU), rs.uniform(0.6, 1.6)
            xx, yy = x + math.cos(a) * r, y + math.sin(a) * r
            zz = float(L.H(xx, yy))
            if zz > 0.15:
                B.add("palms:AST_Coconuts_Ground", xx, yy, zz, rs.uniform(0, TAU), rs.uniform(0.9, 1.1))
                n += 1
    B.emit()
    L.log("palm litter: %d" % n)


def far_key_beach_palms(coll, palm_bucket_add):
    cfg = C.FAR_KEY_PALMS
    rs = L.rng(cfg["seed"])
    xs = np.sort(rs.uniform(cfg["x0"], cfg["x1"], cfg["n"] * 3))
    placed = 0
    out = []
    for x in xs:
        if placed >= cfg["n"]:
            break
        ys = np.linspace(-14.0, -80.0, 140)
        z = L.H(np.full_like(ys, x), ys)
        ok = np.nonzero((z > 0.7) & (z < 1.6))[0]
        if len(ok) == 0:
            continue
        y = ys[ok[-1]] + rs.uniform(0.0, 6.0)
        if abs(y) < 12.0:
            continue
        zz = float(L.H(x, y))
        if zz < 0.5:
            continue
        spec = "palms:AST_Palm_Coco_" + "ABCD"[rs.integers(0, 4)]
        palm_bucket_add(spec, x, y, zz, rs.uniform(0, TAU), rs.uniform(0.9, 1.15))
        out.append((spec, x, y))
        placed += 1
    return out


# --------------------------------------------------------------------------- phase-2 land cover carpet
def _has(spec):
    return L.has("veg", spec.split(":")[1])


def carpet_available():
    names = ["HammockTree_A", "HammockTree_B", "HammockTree_C", "Scrub_A", "Scrub_B", "Scrub_C",
             "GroundCover_A", "GroundCover_B", "GroundCover_C", "GrassClump_A", "GrassClump_B"]
    return {n: "veg:AST_" + n for n in names if _has("veg:AST_" + n)}


def _near_weight(X, Y):
    """True where full density applies (near the hub or a ground camera)."""
    cfg = C.CARPET
    d = np.hypot(X - cfg["hub"][0], Y - cfg["hub"][1])
    for (name, loc, target, lens, opt) in C.CAMERAS:
        if name in ("CAM_Map", "CAM_H_Top", "CAM_A_Aerial"):
            continue
        d = np.minimum(d, np.hypot(X - loc[0], Y - loc[1]))
    return d < cfg["near_dist"]


def _seg_dist(X, Y, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = np.clip(((X - ax) * dx + (Y - ay) * dy) / (dx * dx + dy * dy), 0.0, 1.0)
    return np.hypot(X - (ax + t * dx), Y - (ay + t * dy))


def _carpet_mask(X, Y, lc, margin=0.0):
    cfg = C.CARPET
    m = (lc["z"] > 0.45) & ~L.no_veg_mask(X, Y, cfg["footprint_margin"] + margin) & (lc["path"] < 0.2)
    m &= lc["gravel"] < 0.3
    m &= np.abs(Y) > cfg["bare_shoulder"]
    m &= ~((lc["sand"] > 0.5) & (lc["shore_d"] < cfg["beach_shore"]))
    m &= lc["shore_d"] > 10.0                                   # leave the mangrove belt / shore to the belt code
    for key, lim in (("yard", 0.3), ("road", 0.05), ("fill", 0.1)):  # terrain round 3 masks
        if key in lc:
            m &= lc[key] < lim
    yards = []
    for name, (a, b, c, d) in L.FOOTPRINTS.items():
        if any(k in name for k in ("StiltHouse", "Cottage", "Shed")):
            y = cfg["yard"]
            yards.append((a - y, b + y, c - y, d + y))
    if yards:
        m &= ~L.in_rects(X, Y, yards)
    return m


GLADES = []


def _glades():
    """3-4 open sandy glades (15-30 m across) that read from the aerial cameras: centres where a whole disc
    is eligible carpet land, nearest the preferred points, spaced apart."""
    cfg = C.CARPET["glades"]
    out = []
    for (px, py, nwant, (x0, x1, y0, y1)) in cfg["areas"]:
        rs = L.rng(cfg["seed"] + len(out))
        X, Y = jitter_grid(x0, x1, y0, y1, 6.0, rs)
        R = rs.uniform(*cfg["radius"], X.size)
        ok = np.ones(X.size, dtype=bool)
        for a in np.linspace(0, TAU, 12, endpoint=False):
            for f in (0.0, 0.6, 1.0):
                xa, ya = X + np.cos(a) * (R + 4.0) * f, Y + np.sin(a) * (R + 4.0) * f
                ok &= _carpet_mask(xa, ya, terrain_fn.land_cover(xa, ya), 0.0)
        for (s0, s1, w) in C.CARPET["sightlines"]:
            ok &= _seg_dist(X, Y, s0, s1) > w + R
        idx = np.nonzero(ok)[0]
        idx = idx[np.argsort(np.hypot(X[idx] - px, Y[idx] - py))]
        got = []
        for i in idx:
            if all(math.hypot(X[i] - g[0], Y[i] - g[1]) > cfg["spacing"] for g in got + out):
                got.append((float(X[i]), float(Y[i]), float(R[i]), float(rs.uniform(0, 100))))
            if len(got) >= nwant:
                break
        out += got
    return out


def _in_glade(X, Y, extra=0.0):
    X, Y = np.asarray(X, dtype=float), np.asarray(Y, dtype=float)
    m = np.zeros(X.shape, dtype=bool)
    for (gx, gy, r, ph) in GLADES:
        a = np.arctan2(Y - gy, X - gx)
        rr = r * (1.0 + 0.22 * np.sin(3 * a + ph) + 0.12 * np.sin(5 * a + 2 * ph)) + extra
        m |= np.hypot(X - gx, Y - gy) < rr
    return m


def carpet(coll, palm_add=None):
    """Noise-clustered land cover (vegetation agent's recipe): hammock groves of 3-6 trees with bay cedar /
    saltbush at their edges, scrub thickets and belts at the embankment toes, sea-grape forms toward the
    beach, ground-cover mats and grass clumps between. None when the assets are not in vegetation.blend."""
    av = carpet_available()
    if len(av) < 4:
        L.log("carpet: phase-2 land-cover assets not in vegetation.blend yet (%d found) - skipped" % len(av))
        return None
    cfg = C.CARPET
    rs = L.rng(cfg["seed"])
    B = Bucket("VEG_Carpet", coll)
    placed = {k: [] for k in ("grove", "scrub", "mats", "grass")}
    global GLADES
    GLADES = _glades()
    L.log("carpet glades: %s" % ", ".join("(%.0f, %.0f) %.0f m" % (g[0], g[1], 2 * g[2]) for g in GLADES))
    groves = []          # (key: 'home' | 'far', [tree xy])
    a0, a1, amax = cfg["density"]

    def pick(*names):
        ok = [av[n] for n in names if n in av]
        return ok[rs.integers(0, len(ok))] if ok else None

    def add(key, spec, x, y, z, s):
        if spec is None:
            return
        B.add(spec, x, y, z - 0.04, rs.uniform(0, TAU), s)
        placed[key].append((x, y, s))

    tree_xy = []
    for (x0, x1, y0, y1) in cfg["regions"]:
        # ---- groves: centres on a jittered grid, 3-6 trees each, scrub packed around the edge
        gsp = 14.0
        X, Y = jitter_grid(x0, x1, y0, y1, gsp, rs)
        lc = terrain_fn.land_cover(X, Y)
        dens = np.clip(a0 + a1 * terrain_fn.fbm(X, Y, cfg["cluster_noise"], 3, 901), 0.0, amax)
        p = cfg["per_1000"]["grove"] / 1000.0 * gsp * gsp / np.mean(cfg["grove_size"]) * dens
        if "green" in lc:
            p = p * (0.35 + 1.1 * lc["green"])                # lush groves where green is high
        k = _carpet_mask(X, Y, lc, 2.0) & (lc["shore_d"] > 18.0) & (rs.random(X.size) < p) & ~_in_glade(X, Y, 3.0)
        for gx, gy, sd in zip(X[k], Y[k], lc["shore_d"][k]):
            beachy = sd < cfg["beachside"]
            n = rs.integers(cfg["grove_size"][0], cfg["grove_size"][1] + 1)
            pts = []
            for _ in range(n * 4):
                if len(pts) >= n:
                    break
                a, r = rs.uniform(0, TAU), rs.uniform(0.0, cfg["grove_radius"][1]) if pts else 0.0
                x, y = gx + math.cos(a) * r, gy + math.sin(a) * r
                if any(math.hypot(x - q[0], y - q[1]) < cfg["grove_min"] for q in pts + tree_xy[-40:]):
                    continue
                xa, ya = np.array([x]), np.array([y])
                lq = terrain_fn.land_cover(xa, ya)
                if not _carpet_mask(xa, ya, lq, 2.0)[0] or _in_glade(xa, ya, 2.0)[0]:
                    continue
                if any(_seg_dist(xa, ya, s0, s1)[0] < w for (s0, s1, w) in cfg["sightlines"]):
                    continue
                pts.append((x, y))
                spec = pick("HammockTree_C") if beachy and rs.random() < 0.7 else pick("HammockTree_A", "HammockTree_B")
                e0, e1, ep = cfg["scale"]["emergent"]
                sc = rs.uniform(e0, e1) if rs.random() < ep else rs.uniform(*cfg["scale"]["grove"])
                add("grove", spec, x, y, float(lq["z"][0]), sc)
            tree_xy += pts
            if pts:
                groves.append(("home" if gx < 100.0 else "far", pts))
            if not pts:
                continue
            for _ in range(rs.integers(cfg["grove_edge_scrub"][0], cfg["grove_edge_scrub"][1] + 1)):
                q = pts[rs.integers(0, len(pts))]
                a, r = rs.uniform(0, TAU), rs.uniform(2.6, 4.5)
                x, y = q[0] + math.cos(a) * r, q[1] + math.sin(a) * r
                xa, ya = np.array([x]), np.array([y])
                lq = terrain_fn.land_cover(xa, ya)
                if _carpet_mask(xa, ya, lq, 0.8)[0] and not _in_glade(xa, ya)[0]:
                    spec = pick("Scrub_C") if beachy and rs.random() < 0.6 else pick("Scrub_A", "Scrub_B")
                    add("scrub", spec, x, y, float(lq["z"][0]), rs.uniform(*cfg["scale"]["scrub"]))
        # ---- scrub, mats, grass on min-spacing grids with noise-modulated probability
        for key in ("scrub", "mats", "grass"):
            sp = cfg["min_spacing"][key]
            X, Y = jitter_grid(x0, x1, y0, y1, sp, rs)
            lc = terrain_fn.land_cover(X, Y)
            near = _near_weight(X, Y)
            dens = np.clip(a0 + a1 * terrain_fn.fbm(X, Y, cfg["cluster_noise"], 3, 901), 0.0, amax)
            p = cfg["per_1000"][key] / 1000.0 * sp * sp * dens
            m = _carpet_mask(X, Y, lc, {"scrub": 0.8}.get(key, 0.3))
            beachy = lc["shore_d"] < cfg["beachside"]
            green = lc.get("green", np.full(X.shape, 0.5))
            gc = lc.get("groundcover", np.full(X.shape, 0.5))
            if key == "scrub":
                toe = (np.abs(Y) > cfg["toe_band"][0]) & (np.abs(Y) < cfg["toe_band"][1])
                p = np.where(toe, p * cfg["toe_boost"], p) * (0.45 + 0.9 * green)   # sparse where dry
            elif key == "mats":
                p = np.where(near, p, p * cfg["far_mats"]) * (0.5 + gc)
            else:
                m &= near                                   # grass clumps only near cameras / hub
                p = p * (1.35 - 0.7 * green)                # straw grass clumps where dry
            gl = _in_glade(X, Y)
            k = m & (rs.random(X.size) < np.where(gl, p * (0.3 if key == "grass" else 0.0), p))
            for x, y, z, b, yy in zip(X[k], Y[k], lc["z"][k], beachy[k], Y[k]):
                if key == "scrub":
                    spec = pick("Scrub_C") if b and rs.random() < 0.6 else pick("Scrub_A", "Scrub_B", "Scrub_C")
                elif key == "mats":
                    low = z < 0.85 or abs(yy) < 16.0
                    spec = pick("GroundCover_A") if (low and rs.random() < 0.6) else (
                        pick("GroundCover_B", "GroundCover_C") if b else pick("GroundCover_A", "GroundCover_B", "GroundCover_C"))
                else:
                    spec = pick("GrassClump_A", "GrassClump_B")
                add(key, spec, x, y, float(z), rs.uniform(*cfg["scale"][key]))
    palms = _grove_palms(rs, groves, tree_xy, palm_add)
    n = B.emit()
    counts = {k: len(v) for k, v in placed.items()}
    cov = carpet_coverage(placed)
    L.log("carpet: %s instances, coverage of eligible land %.0f %%, palms in groves %d" % (counts, 100.0 * cov, len(palms)))
    return n, cov, palms


def _grove_palms(rs, groves, tree_xy, palm_add):
    """Sabal + coconut palms in twos and threes rising out of the inland groves."""
    if palm_add is None:
        return []
    cfg = C.CARPET["grove_palms"]
    out = []
    for key in ("home", "far"):
        cand = [g for g in groves if g[0] == key]
        if not cand:
            continue
        rs.shuffle(cand)
        want = int(rs.integers(cfg[key][0], cfg[key][1] + 1))
        got = 0
        for (_k, pts) in cand:
            if got >= want:
                break
            cx, cy = pts[rs.integers(0, len(pts))]
            if any(math.hypot(cx - q[1], cy - q[2]) < 25.0 for q in out):
                continue
            for _ in range(min(int(rs.integers(2, 4)), want - got)):
                for _try in range(12):
                    a, r = rs.uniform(0, TAU), rs.uniform(1.5, 5.0)
                    x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
                    xa, ya = np.array([x]), np.array([y])
                    if not _carpet_mask(xa, ya, terrain_fn.land_cover(xa, ya), 1.0)[0] or _in_glade(xa, ya, 2.0)[0]:
                        continue
                    if any(math.hypot(x - q[1], y - q[2]) < 2.2 for q in out):
                        continue
                    spec = cfg["sabal"][rs.integers(0, len(cfg["sabal"]))] if rs.random() < cfg["sabal_share"] else \
                        cfg["coco"][rs.integers(0, len(cfg["coco"]))]
                    palm_add(spec, x, y, float(L.H(x, y)) - 0.05, rs.uniform(0, TAU), rs.uniform(*cfg["scale"]))
                    out.append((spec, x, y))
                    got += 1
                    break
    return out


def carpet_coverage(placed, cell=1.0):
    """Fraction of eligible (non-built, non-beach) land in 1 m cells under an instance footprint."""
    cfg = C.CARPET
    tot = cov = 0
    for (x0, x1, y0, y1) in cfg["regions"]:
        xs = np.arange(x0, x1, cell) + 0.5 * cell
        ys = np.arange(y0, y1, cell) + 0.5 * cell
        X, Y = np.meshgrid(xs, ys)
        lc = terrain_fn.land_cover(X.ravel(), Y.ravel())
        el = _carpet_mask(X.ravel(), Y.ravel(), lc).reshape(X.shape)
        hit = np.zeros(X.shape, dtype=bool)
        for key, pts in placed.items():
            r0 = cfg["radii"][key]
            for (px, py, s) in pts:
                if not (x0 <= px < x1 and y0 <= py < y1):
                    continue
                r = r0 * s
                i0, i1 = max(int((py - r - y0) / cell), 0), int((py + r - y0) / cell) + 1
                j0, j1 = max(int((px - r - x0) / cell), 0), int((px + r - x0) / cell) + 1
                sub = hit[i0:i1, j0:j1]
                if sub.size == 0:
                    continue
                yy = ys[i0:i1][:, None] - py
                xx = xs[j0:j1][None, :] - px
                sub |= (xx * xx + yy * yy) <= r * r
        tot += int(el.sum())
        cov += int((hit & el).sum())
    return cov / max(tot, 1)
