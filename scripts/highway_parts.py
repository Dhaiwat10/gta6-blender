"""Road furniture, riprap, fenders, navigation lights, clearance gauges and preview rig for
build_highway.py. Every function takes C = the build_highway module (layout constants)."""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

import common
import highway_geo as G
import highway_mats as HM

rz = common.road_z


# =========================================================================== pavement markers
def build_markers(C, coll, rng):
    m_body, m_lens = HM.marker_materials()
    m_rub = common.get_material("Rubber", color=(0.03, 0.03, 0.03), roughness=0.75)
    mb = G.MB()
    for x in np.arange(C.X_WEST + 4.0, C.X_EAST - 4.0, C.MARKER_PITCH):
        if min(abs(x - j) for j in C.XJ) < 0.5:
            x += 0.7
        x += rng.normal(0, 0.03)
        y0 = rng.normal(0, 0.005)
        z = rz(x)
        a = rng.normal(0, math.radians(1.5))
        ca, sa = math.cos(a), math.sin(a)
        R = lambda px, py, pz: (x + ca * px - sa * py, y0 + sa * px + ca * py, z + pz)
        if rng.random() < 0.08:          # knocked off: butyl pad left behind
            v = [R(-0.055, -0.055, 0.0012), R(0.055, -0.055, 0.0012), R(0.055, 0.055, 0.0012), R(-0.055, 0.055, 0.0012)]
            mb.add(v, [(0, 1, 2, 3)], mat=2)
            continue
        v = [R(-0.05, -0.05, -0.001), R(0.05, -0.05, -0.001), R(0.05, 0.05, -0.001), R(-0.05, 0.05, -0.001),
             R(-0.022, -0.035, 0.018), R(0.022, -0.035, 0.018), R(0.022, 0.035, 0.018), R(-0.022, 0.035, 0.018)]
        mb.add(v, [(4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6)], mat=0)
        mb.add(v, [(1, 2, 6, 5), (3, 0, 4, 7)], mat=1)
    return mb.build("Road_Pavement_Markers", coll, [m_body, m_lens, m_rub])


# =========================================================================== guardrail
WBEAM_HALF = [(0.0, 0.0), (0.018, 0.012), (0.038, 0.050), (0.058, 0.078), (0.080, 0.086), (0.105, 0.084),
              (0.130, 0.072), (0.147, 0.050), (0.155, 0.030)]
WBEAM = [(-v, u) for (v, u) in WBEAM_HALF[:0:-1]] + WBEAM_HALF      # (v vertical, u toward traffic)


def _ipost(cx, cy, ang):
    bf, d, tf, tw = 0.10, 0.15, 0.007, 0.006
    pts = [(-bf / 2, -d / 2), (bf / 2, -d / 2), (bf / 2, -d / 2 + tf), (tw / 2, -d / 2 + tf), (tw / 2, d / 2 - tf),
           (bf / 2, d / 2 - tf), (bf / 2, d / 2), (-bf / 2, d / 2), (-bf / 2, d / 2 - tf), (-tw / 2, d / 2 - tf),
           (-tw / 2, -d / 2 + tf), (-bf / 2, -d / 2 + tf)]
    c, s = math.cos(ang), math.sin(ang)
    return [(cx + c * px - s * py, cy + s * px + c * py) for px, py in pts]


def build_guardrail(C, coll, rng, mats):
    rails, posts, blocks, bolts, terms = G.MB(), G.MB(), G.MB(), G.MB(), G.MB()
    m_sheet = HM.sheeting_material()
    V = np.array([p[0] for p in WBEAM])
    U = np.array([p[1] for p in WBEAM])
    ground = lambda x: rz(x) - C.CROWN * C.LAND_HALF - 0.08
    zc = lambda x: ground(x) + 0.63
    runs = [
        # x0, x1, terminal x, transition (x_far, x_near) toward the bridge barrier, post ranges
        (-90.0, C.X_APP_W + 1.2, -90.0, (3.0, 7.0)),
        (C.X_APP_E - 1.2, 450.0, 450.0, (357.0, 353.0)),
    ]
    for x0, x1, xt, (tf, tn) in runs:
        def yb(x):
            t = np.clip((np.asarray(x) - tf) / (tn - tf), 0, 1)
            return 5.975 - 0.215 * common.smoothstep(t)
        # post stations
        if xt < 0:
            px = list(np.arange(x0 + 0.3, 1.0, 1.905)) + list(np.arange(1.0, tn + 0.01, 0.953))
        else:
            px = list(np.arange(tn, 359.0, 0.953)) + list(np.arange(359.0 + 0.953, x1 - 0.2, 1.905))
        xs = G.stations(x0, x1, 1.0, px)
        for sgn in (1, -1):
            Y = sgn * (yb(xs)[:, None] - U[None, :])
            Z = zc(xs)[:, None] + V[None, :]
            rails.add(*G.loft_x(xs, Y, Z))
            # splice bolts every 3.81 m
            for xsp in np.arange(x0 + 3.81, x1 - 0.5, 3.81):
                for dx in (0.1,):
                    for vv in (-0.12, -0.03, 0.03, 0.12):
                        u = np.interp(vv, V, U) + 0.002
                        yy = sgn * (yb(xsp) - u)
                        v, f = G.cylinder((xsp + dx, yy, zc(xsp) + vv), (xsp + dx, yy - sgn * 0.010, zc(xsp) + vv), 0.014, 0.007, n=6)
                        bolts.add(v, f)
            for p in px:
                if not (x0 < p < x1):
                    continue
                ybp = float(yb(p))
                pc = sgn * (ybp + 0.2 + 0.075)
                ang = rng.normal(0, math.radians(1.5))
                v, f = G.prism(_ipost(p, pc, ang), ground(p) - 0.45, zc(p) + 0.09)
                posts.add(v, f)
                y0, y1 = sorted((sgn * ybp, sgn * (ybp + 0.2)))
                v, f = G.box(p - 0.075, p + 0.075, y0, y1, zc(p) - 0.18, zc(p) + 0.18)
                blocks.add(v, f)
                v, f = G.cylinder((p, sgn * (ybp - 0.002), zc(p)), (p, sgn * (ybp - 0.016), zc(p)), 0.017, 0.008, n=6)
                bolts.add(v, f)
            # end terminal (extruder head + feeder chute) at the far end
            ybt = float(yb(xt))
            d = -1 if xt < 0 else 1
            yc = sgn * (ybt - 0.06)
            hx0, hx1 = sorted((xt, xt + d * 0.45))
            v, f = G.box(hx0, hx1, yc - 0.22, yc + 0.22, zc(xt) - 0.34, zc(xt) + 0.30)
            terms.add(v, f, mat=0)
            cx0, cx1 = sorted((xt, xt - d * 1.25))
            v, f = G.box(cx0, cx1, yc - 0.13, yc + 0.13, zc(xt) - 0.21, zc(xt) + 0.21)
            terms.add(v, f, mat=0)
            xf = xt + d * 0.454
            zz0, zz1 = zc(xt) - 0.32, zc(xt) + 0.28
            quad = [(xf, yc - 0.20, zz0), (xf, yc + 0.20, zz0), (xf, yc + 0.20, zz1), (xf, yc - 0.20, zz1)]
            terms.add(quad, [(0, 1, 2, 3) if d > 0 else (3, 2, 1, 0)], mat=1)
    rail = rails.build("Road_Guardrail_Rails", coll, [mats["galv"]])
    G.solidify(rail, 0.003)
    posts.build("Road_Guardrail_Posts", coll, [mats["galv"]])
    blocks.build("Road_Guardrail_Blockouts", coll, [mats["wood"]])
    bolts.build("Road_Guardrail_Bolts", coll, [mats["galv"]])
    terms.build("Road_Guardrail_Terminals", coll, [mats["galv"], m_sheet])


# =========================================================================== riprap
ROCK_SIZES = [0.42, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
ROCK_WEIGHTS = [0.12, 0.16, 0.18, 0.18, 0.15, 0.12, 0.09]


def shore_w(y):
    return np.interp(y, [-26, -8, 14, 36], [18, 36, 40, 30])


def shore_e(y):
    return np.interp(y, [-25, 5, 40], [350, 332, 360])


def riprap_front(t, L):
    """Blanket surface z vs distance t in front of the abutment seat; L = distance to the shoreline."""
    t = np.asarray(t, float)
    L = np.maximum(np.asarray(L, float), 3.4)
    z1 = 1.35 - 0.45 * common.smoothstep(t / 3.0)
    z2 = 0.9 - 0.75 * np.clip((t - 3.0) / (L - 3.0), 0, 1)
    z3 = 0.15 - 1.45 * np.clip((t - L) / 5.0, 0, 1) ** 0.8
    return np.where(t < 3.0, z1, np.where(t < L, z2, z3))


try:                                    # terrain agent's height field (numpy only); optional
    import terrain_fn as TF
except Exception:                       # pragma: no cover
    TF = None

SPILL_TOP, SPILL_SLOPE, SPILL_FLOOR = 1.9, 0.5, 1.25      # spill-through slope in front of each abutment seat


def design_cap(C, x, y):
    """Max ground height in front of each abutment seat: z = 1.9 - 0.5 * t (t = metres in front
    of the seat face, never below 1.25), for |y| < 12 m and everything channel-side of the joint line."""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    cap = np.full(x.shape, 99.0)
    for xa, s in ((C.ABUT_W, 1), (C.ABUT_E, -1)):
        t = s * (x - (xa + s * C.SEAT_FRONT))
        m = (s * (x - xa) >= -0.02) & (np.abs(y) < 12.0)
        c = np.maximum(SPILL_TOP - SPILL_SLOPE * np.maximum(t, 0.0), SPILL_FLOOR)
        cap = np.where(m, np.minimum(cap, c), cap)
    return cap


def ground(C, x, y):
    """Terrain height (terrain_fn if present, else a local guess) capped by the spill slope."""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if TF is not None:
        z = np.asarray(TF.height(x, y), float)
    else:
        z = np.full(x.shape, 1.15)
        for face, s, sh in ((C.ABUT_W + C.SEAT_FRONT, 1, shore_w(y)), (C.ABUT_E - C.SEAT_FRONT, -1, shore_e(y))):
            t = s * (x - face)
            L = s * (sh - face)
            zz = riprap_front(t, L) - 0.2
            z = np.where((t > -2) & (t < np.maximum(L, 3.4) + 8) & (np.abs(y) < 20), zz, z)
    return np.minimum(z, design_cap(C, x, y))


def riprap_regions(C):
    """Yields (name, sample(x,y)->(z, inside, toe, edge, dense), bbox)."""
    out = []
    for nm, xa, s in (("W", C.ABUT_W, 1), ("E", C.ABUT_E, -1)):
        face = xa + s * C.SEAT_FRONT
        ylo, yhi = (-11.5, 13.5) if s > 0 else (-12.5, 12.5)
        xe = xa - s * C.WING_LEN

        def sample(x, y, face=face, s=s, ylo=ylo, yhi=yhi, xe=xe):
            t = s * (x - face)
            L = (shore_w(y) - face) if s > 0 else (face - shore_e(y))
            Lm = np.maximum(L, 3.4)
            z = ground(C, x, y)
            inf = (t >= -0.05) & (t <= Lm + 6.0) & (y > ylo) & (y < yhi)
            d = np.abs(y) - 6.15                 # beside the seat / last metres of the wing walls
            u = s * (x - xe)
            ins = (d >= -0.1) & (d < 3.5) & (u > C.WING_LEN - 5.0) & (t < 0)
            inside = (inf | ins) & (z > -1.7)
            toe = np.clip(-z / 1.2, 0, 1)
            edge = np.where(inf, np.minimum(y - ylo, yhi - y), np.minimum(3.5 - d, u - (C.WING_LEN - 5.0)))
            dense = (t < 6.0) | (z < 0.55)
            return z, inside, toe, edge, dense

        xs = sorted((xa - s * (C.WING_LEN - 5.5), face + s * 23.0)) if s > 0 else sorted((xa - s * (C.WING_LEN - 5.5), face - 13.0))
        out.append((nm, sample, (xs[0], xs[1])))
    return out


def build_riprap(C, coll, rng, m_coral):
    src = bpy.data.collections.get("SRC_Highway_Rocks") or bpy.data.collections.new("SRC_Highway_Rocks")
    src.use_fake_user = True
    for i, sz in enumerate(ROCK_SIZES):
        me = G.make_rock_mesh(f"Rock_{i}", sz, rng)
        me.materials.append(m_coral)
        ob = bpy.data.objects.new(f"Rock_{i}", me)
        src.objects.link(ob)
    sizes = np.array(ROCK_SIZES)
    w = np.array(ROCK_WEIGHTS) / sum(ROCK_WEIGHTS)
    big = np.arange(len(sizes)) / (len(sizes) - 1)
    print("[highway] riprap ground source:", "terrain_fn" if TF is not None else "local guess")
    for nm, sample, (x0, x1) in riprap_regions(C):
        sp = 0.66
        gx, gy = np.meshgrid(np.arange(x0, x1, sp), np.arange(-13.5, 14.0, sp), indexing="ij")
        px = gx.ravel() + rng.uniform(-0.32, 0.32, gx.size) * sp
        py = gy.ravel() + rng.uniform(-0.32, 0.32, gx.size) * sp
        z, inside, toe, edge, dense = sample(px, py)
        p = np.clip(edge / 1.6, 0.15, 1.0) * np.where(dense, 0.95, 0.4)
        keep = inside & (rng.random(px.size) < p)
        px, py, z, toe = px[keep], py[keep], z[keep], toe[keep]
        n = len(px)
        ids = np.empty(n, int)
        for k in range(n):
            pr = w * (1.0 + 1.6 * toe[k] * big)
            ids[k] = rng.choice(len(sizes), p=pr / pr.sum())
        scl = rng.uniform(0.85, 1.15, n)
        pz = z + 0.2 * sizes[ids] * scl + rng.normal(0, 0.03, n)
        rot = np.c_[rng.normal(0, 0.3, n), rng.normal(0, 0.3, n), rng.uniform(0, 2 * math.pi, n)]
        G.make_instancer(f"Bridge_Riprap_{nm}", coll, src, np.c_[px, py, pz], rot, scl, ids)
        # rock-bed between the boulders (dense core only), ~1 cm above the ground
        bx = np.arange(x0, x1 + 0.01, 0.6)
        by = np.arange(-13.5, 14.01, 0.6)
        BX, BY = np.meshgrid(bx, by, indexing="ij")
        bz, bin_, _, bedge, bdense = sample(BX.ravel(), BY.ravel())
        bz = bz + 0.012 + np.abs(rng.normal(0, 0.015, bz.size))
        nx, ny = len(bx), len(by)
        verts = np.c_[BX.ravel(), BY.ravel(), bz]
        IN = (bin_ & bdense & (bedge > 1.8)).reshape(nx, ny)
        faces = []
        for i in range(nx - 1):
            for j in range(ny - 1):
                if IN[i, j] and IN[i + 1, j] and IN[i, j + 1] and IN[i + 1, j + 1]:
                    a0 = i * ny + j
                    faces.append((a0, a0 + ny, a0 + ny + 1, a0 + 1))
        used = sorted({k for f in faces for k in f})
        remap = {k: n_ for n_, k in enumerate(used)}
        mb = G.MB()
        mb.add(verts[used], [tuple(remap[k] for k in f) for f in faces])
        mb.build(f"Bridge_Riprap_Bed_{nm}", coll, [m_coral], smooth=True)
        print(f"[highway] riprap {nm}: {n} rocks")


# =========================================================================== fenders
def _obox(p0, p1, nrm, w, z0, z1, off=0.0):
    p0, p1, n = np.asarray(p0, float), np.asarray(p1, float), np.asarray(nrm, float)
    c0, c1 = p0 + n * off, p1 + n * off
    poly = [c0 - n * w / 2, c1 - n * w / 2, c1 + n * w / 2, c0 + n * w / 2]
    area = sum(poly[i][0] * poly[(i + 1) % 4][1] - poly[(i + 1) % 4][0] * poly[i][1] for i in range(4))
    if area < 0:
        poly = poly[::-1]
    return G.prism([tuple(p) for p in poly], z0, z1)


def fender_layout(C, xp, s):
    xf = xp + s * 3.7
    path = [(xp + s * 1.2, -21.5), (xf, -15.0), (xf, 15.0), (xp + s * 1.2, 21.5)]
    dolphins = [(xp + s * 0.6, -23.7), (xp + s * 0.6, 23.7)]
    return path, dolphins


def _seg_normal(p0, p1, s):
    d = np.subtract(p1, p0)
    d = d / np.linalg.norm(d)
    n = np.array([d[1], -d[0]])
    if n[0] * s < 0:
        n = -n
    return d, n


def build_fenders(C, coll, rng, mats):
    for xp, s, nm in ((C.NAV_SPAN[0], 1, "W"), (C.NAV_SPAN[1], -1, "E")):
        mb = G.MB()
        path, dolphins = fender_layout(C, xp, s)
        pile_pts = []
        for i in range(len(path) - 1):
            p0, p1 = np.array(path[i]), np.array(path[i + 1])
            L = np.linalg.norm(p1 - p0)
            n = int(math.ceil(L / 2.3))
            for k in range(n + (1 if i == len(path) - 2 else 0)):
                pile_pts.append(p0 + (p1 - p0) * k / n)
        tops = []
        for p in pile_pts:
            topz = 3.1 + rng.uniform(-0.07, 0.07)
            lean = rng.normal(0, 0.03, 2)
            v, f = G.cylinder((p[0], p[1], -5.5), (p[0] + lean[0], p[1] + lean[1], topz), 0.19, 0.17, n=10,
                              phase=rng.uniform(0, 1))
            mb.add(v, f, mat=0)
            tops.append(topz)
        cap_z = min(tops) - 0.02
        for i in range(len(path) - 1):
            p0, p1 = np.array(path[i]), np.array(path[i + 1])
            d, n = _seg_normal(p0, p1, s)
            e0, e1 = p0 - d * 0.25, p1 + d * 0.25
            for zw in (0.55, 1.6, 2.65):
                mb.add(*_obox(e0, e1, n, 0.2, zw - 0.15 + rng.normal(0, 0.01), zw + 0.15, off=0.30), mat=0)
            mb.add(*_obox(e0, e1, n, 0.32, cap_z, cap_z + 0.25), mat=0)
            # vertical rubbing strips on the channel face
            L = np.linalg.norm(p1 - p0)
            for t in np.arange(0.6, L - 0.3, 1.15):
                c = p0 + d * t
                mb.add(*_obox(c - d * 0.1, c + d * 0.1, n, 0.12, -0.3, cap_z + 0.2, off=0.46), mat=0)
        for (dx, dy) in dolphins:
            ctop = 4.35
            mb.add(*G.cylinder((dx, dy, -5.5), (dx, dy, ctop), 0.2, 0.18, n=10), mat=0)
            for k in range(6):
                a = 2 * math.pi * k / 6 + 0.3
                bx, by = dx + 0.43 * math.cos(a), dy + 0.43 * math.sin(a)
                tz = 3.75 + rng.uniform(-0.1, 0.1)
                tx, ty = dx + 0.37 * math.cos(a), dy + 0.37 * math.sin(a)
                mb.add(*G.cylinder((bx + 0.15 * math.cos(a), by + 0.15 * math.sin(a), -5.5), (tx, ty, tz), 0.18, 0.16, n=10), mat=0)
            for zr in (3.05, 3.4):
                mb.add(*G.torus_ring((dx, dy, zr), 0.60, 0.028, 24, 5), mat=1)
        obj = mb.build(f"Bridge_Fender_{nm}", coll, [mats["wood"], mats["rust"]])
        obj["fender_cap_z"] = round(cap_z, 2)


# =========================================================================== navigation lights
def _lantern(mb, x, y, ztop, lens_mat, hang=0.0):
    """Lantern whose top is at ztop (housing material index 0, lens index 1)."""
    z = ztop
    if hang > 0:
        mb.add(*G.cylinder((x, y, z), (x, y, z - hang), 0.025, 0.025, n=8), mat=0)
        z -= hang
    mb.add(*G.cylinder((x, y, z - 0.07), (x, y, z), 0.12, 0.05, n=14), mat=0)       # hood
    mb.add(*G.cylinder((x, y, z - 0.25), (x, y, z - 0.07), 0.085, 0.085, n=14), mat=lens_mat)
    mb.add(*G.cylinder((x, y, z - 0.31), (x, y, z - 0.25), 0.11, 0.11, n=14), mat=0)  # base


def build_nav_lights(C, coll, mats):
    g = common.emissive_material("NavGreen", (0.1, 1.0, 0.35), 4.0)
    r = common.emissive_material("NavRed", (1.0, 0.06, 0.02), 4.0)
    mid = 0.5 * (C.NAV_SPAN[0] + C.NAV_SPAN[1])
    mb = G.MB()
    for sy in (-1, 1):
        y = sy * 5.62
        _lantern(mb, mid, y, rz(mid) - 0.40, 1, hang=0.32)
    ob = mb.build("Bridge_NavLights_Green", coll, [mats["paint"], g])
    ob.color = (0.06, 0.065, 0.06, 1.0)
    mb = G.MB()
    for xp, s in ((C.NAV_SPAN[0], 1), (C.NAV_SPAN[1], -1)):
        _, dolphins = fender_layout(C, xp, s)
        for dx, dy in dolphins:
            mb.add(*G.cylinder((dx, dy, 4.33), (dx, dy, 4.40), 0.16, 0.16, n=12), mat=0)   # mounting plate
            _lantern(mb, dx, dy, 4.40 + 0.31, 1)
    ob = mb.build("Bridge_NavLights_Red", coll, [mats["paint"], r])
    ob.color = (0.06, 0.065, 0.06, 1.0)


# =========================================================================== clearance gauges
def build_gauges(C, coll, rng):
    mid = 0.5 * (C.NAV_SPAN[0] + C.NAV_SPAN[1])
    clear = float(rz(mid) - C.GD)
    m_board, m_num = HM.gauge_materials(clear)
    mb = G.MB()
    z0, z1 = -0.45, 3.35
    # (pier x, channel side, which end segment): south end on the east fender, north end on the west fender
    for xp, s, seg in ((C.NAV_SPAN[1], -1, 0), (C.NAV_SPAN[0], 1, 2)):
        path, _ = fender_layout(C, xp, s)
        p0, p1 = np.array(path[seg]), np.array(path[seg + 1])
        d, n = _seg_normal(p0, p1, s)
        c = 0.5 * (p0 + p1) + n * 0.555
        right = np.array([-n[1], n[0]])
        poly = [c - right * 0.3 - n * 0.02, c + right * 0.3 - n * 0.02, c + right * 0.3 + n * 0.02, c - right * 0.3 + n * 0.02]
        area = sum(poly[i][0] * poly[(i + 1) % 4][1] - poly[(i + 1) % 4][0] * poly[i][1] for i in range(4))
        if area < 0:
            poly = poly[::-1]
        v, f = G.prism([tuple(p) for p in poly], z0, z1)
        v = np.asarray(v)
        u = ((v[:, :2] - (c - right * 0.3)) @ right) / 0.6
        mb.add(v, f, pa=dict(hw_u=u), mat=0)
        Mrot = Matrix(((right[0], 0, n[0]), (right[1], 0, n[1]), (0, 1, 0)))
        for feet in range(int(math.ceil((clear - z1) / 0.3048)), int((clear - z0) / 0.3048) + 1):
            if feet % 2:
                continue
            zf = clear - feet * 0.3048
            if not (z0 + 0.15 < zf < z1 - 0.15):
                continue
            tv, tf = G.text_mesh(str(feet), size=0.24, extrude=0.003)
            pos = Vector((*(c + right * 0.11 + n * 0.024), zf))
            tv = [tuple(Mrot @ Vector(p) + pos) for p in tv]
            mb.add(tv, tf, mat=1)
    mb.build("Bridge_Clearance_Gauges", coll, [m_board, m_num])
    return clear


# =========================================================================== preview rig
VIEWS = {
    "road": ("CAM_D_Road", (-150, -1.8, 3.4), (150, 0, 8), 60, "day", 48),
    "under": ("CAM_E_UnderBridge", (60, -3, 0.9), (300, 8, 3), 24, "day", 48),
    "aerial": ("CAM_A_Aerial", (-185, 165, 46), (120, 5, 2), 28, "day", 48),
    "side": ("CAM_Side_South", (180, -140, 2), (180, 0, 4.5), 16, "day", 48),
    "joint": ("CAM_Close_Joint", None, None, 28, "day", 64),
    "footing": ("CAM_Close_Footing", None, None, 35, "day", 64),
    "abutment": ("CAM_Abutment_W", (44.0, -17.0, 1.6), (22.0, 1.0, 1.8), 30, "day", 48),
    "dusk": ("CAM_Dusk_NavSpan", (180, -48, 1.6), (180, 0, 5.0), 35, "dusk", 64),
}


def preview_rig(C):
    water, land, emb = HM.preview_materials()
    prv = common.new_collection(common.PREVIEW_COLLECTION)
    h = 4000.0
    o = common.mesh_from_pydata("PRV_Water", [(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [(0, 1, 2, 3)], prv)
    o.data.materials.append(water)
    def ax(parts):
        return np.unique(np.round(np.concatenate([np.arange(a0, a1, st) for a0, a1, st in parts]), 3))
    xs = ax([(-260, 0, 2.5), (0, 50, 0.8), (50, 310, 2.5), (310, 362, 0.8), (362, 622, 2.5)])
    ys = ax([(-160, -30, 2.5), (-30, 30, 0.8), (30, 162, 2.5)])
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    Z = ground(C, X.ravel(), Y.ravel())
    # below the road ribbons (keep 4 cm under the asphalt) and inside the wing walls
    nx, ny = len(xs), len(ys)
    verts = np.c_[X.ravel(), Y.ravel(), Z]
    faces = G.loft_faces(nx, ny)
    mb = G.MB()
    mb.add(verts, [f[::-1] for f in faces])
    for xa, s in ((C.ABUT_W, 1), (C.ABUT_E, -1)):
        x0, x1 = sorted((xa - s * C.WING_LEN, xa - s * 1.2))
        mb.add(*G.box(x0, x1, -C.TOE, C.TOE, 0.9, rz(xa) - 0.16))
    o = mb.build("PRV_Ground_Terrain", prv, [land])
    return prv


def previews(C, views=None):
    preview_rig(C)
    xj = C.XJ[6]
    zj = rz(xj)
    VIEWS["joint"] = ("CAM_Close_Joint", (xj - 3.5, 0.5, zj + 1.75), (xj + 0.3, 4.7, zj + 0.15), 28, "day", 64)
    xp = C.XP[2]
    VIEWS["footing"] = ("CAM_Close_Footing", (xp - 4.6, -9.6, 1.35), (xp, -3.2, 0.9), 35, "day", 64)
    cur = None
    for key in (views or list(VIEWS)):
        name, loc, tgt, lens, tod, spp = VIEWS[key]
        if tod != cur:
            common.setup_preview(tod, ground=False)
            cur = tod
        common.add_camera(name, loc, tgt, lens)
        common.render_preview(common.PREVIEWS / f"highway_{key}.png", res=(960, 540), samples=spp)
    common.setup_preview("day", ground=False)
