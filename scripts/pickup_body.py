"""Body panels of the procedural pickup: fenders, hood, cab (lower shell + greenhouse),
doors, glass, bed (double-wall sides, floor, tubs, front wall, tailgate).
Panels are separate closed solids so the shut lines are real gaps."""
import math
import random
import zlib

import bmesh
from mathutils import Matrix, Vector

import pickup_geo as G

D = {}
M = {}
FR = {}      # window frames, shared with pickup_trim (wipers) and glass


def sstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def yout(z):
    return D["HALF_W"] + G.lerp_table(D["SIDE"], z)


def ztop(x):
    """Hood / fender top line."""
    return D["Z_HOOD_FRONT"] + (D["X_FRONT"] - x) * D["HOOD_SLOPE"]


def front_taper(x):
    """Plan-view rounding of the fender front corners."""
    t = max(0.0, (x - 2.26) / 0.14)
    return 0.032 * t ** 1.6


def side_cuts(lo, hi):
    return [z for z, _ in D["SIDE"] if lo + 1e-3 < z < hi - 1e-3]


def mirror_y(bm):
    bmesh.ops.scale(bm, vec=(1, -1, 1), verts=bm.verts)
    bmesh.ops.reverse_faces(bm, faces=bm.faces)


def set_props(obj, rust=0.8, oxid=0.5, dirt=1.0, band=1.0):
    obj["rust"], obj["oxid"], obj["dirt"], obj["band"] = rust, oxid, dirt, band


def panel(name, bm, color, props, bev=0.008, segs=3, mat=None, angle=30.0):
    if color is not None and color == D["BODY_COLOR"]:
        rnd = random.Random(zlib.crc32(name.encode()) + D["SEED"])
        k = 1.0 + rnd.uniform(-0.05, 0.05)
        color = tuple(min(1.0, c * k * (1.0 + rnd.uniform(-0.03, 0.03))) for c in color)
    obj = G.bm_obj(name, bm, mat or M["paint"], color, angle=None)
    if bev:
        G.bevel(obj, bev, segs, angle)
    G.bake(obj, 35.0)
    set_props(obj, *props)
    return obj


def fillet_path(pts, radii, seg=6):
    """Open polyline with rounded interior corners."""
    out = [Vector(pts[0])]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = Vector(pts[i - 1]), Vector(pts[i]), Vector(pts[i + 1])
        r = radii[i]
        d1, d2 = (p0 - p1), (p2 - p1)
        l1, l2 = d1.length, d2.length
        d1.normalize(); d2.normalize()
        t = min(r / max(math.tan(d1.angle(d2) / 2), 1e-4), 0.48 * l1, 0.48 * l2)
        a, b = p1 + d1 * t, p1 + d2 * t
        for k in range(seg + 1):
            s = k / seg
            out.append((1 - s) ** 2 * a + 2 * (1 - s) * s * p1 + s * s * b)
    out.append(Vector(pts[-1]))
    return [(p.x, p.y) for p in out]


def arch_corners(cx, zb, hb, ht, za, zb_front=None):
    return [(cx - hb, zb), (cx - ht, za), (cx + ht, za), (cx + hb, zb if zb_front is None else zb_front)]


# --------------------------------------------------------------------------- arch lip + well
LIP = [(-0.003, -0.022), (-0.003, 0.003), (0.005, 0.011), (0.028, 0.010), (0.048, 0.002), (0.048, -0.022)]


def arch_lip(name, arch2d, side, color, props):
    path = fillet_path(arch2d, [0, 0.14, 0.14, 0], 7)
    pts3 = [(x, side * (yout(z) - 0.001), z) for x, z in path]
    if side < 0:
        pts3 = pts3[::-1]
    bm = bmesh.new()
    G.sweep(bm, pts3, LIP, up=(0, side, 0))
    obj = G.bm_obj(name, bm, M["paint"], color, angle=40)
    set_props(obj, *props)
    return obj


def wheel_well(name, arch2d, side, y_in, zb):
    path = fillet_path(arch2d, [0, 0.14, 0.14, 0], 7)
    P = [Vector(p) for p in path]
    off = []
    for i, p in enumerate(P):
        t = (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized()
        n = Vector((-t.y, t.x))
        off.append(p + n * 0.012)
    off = [Vector((off[0].x, zb - 0.06))] + off + [Vector((off[-1].x, zb - 0.06))]
    y_out = yout(0.7) - 0.008
    bm = bmesh.new()
    ring_in = [bm.verts.new((p.x, y_in, p.y)) for p in off]
    ring_out = [bm.verts.new((p.x, y_out, p.y)) for p in off]
    for i in range(len(off) - 1):
        bm.faces.new((ring_in[i], ring_in[i + 1], ring_out[i + 1], ring_out[i]))
    bm.faces.new(ring_in[::-1])
    if side < 0:
        mirror_y(bm)
    obj = G.bm_obj(name, bm, M["under"], None, angle=50)
    return obj


# --------------------------------------------------------------------------- front clip
def fender(side, primer=False):
    cx, zb = D["XF"], 0.505
    xr, xf = D["X_FENDER_R"], D["X_FRONT"]
    hb, ht, za = D["ARCH_HB"], D["ARCH_HT"], D["ARCH_ZF"]
    arch = arch_corners(cx, zb, hb, ht, za, zb + 0.02)
    pts = [(xr, zb)] + arch + [(2.29, 0.57), (xf, 0.615), (xf, ztop(xf)), (xr, ztop(xr))]
    rad = [0.0, 0.025, 0.14, 0.14, 0.025, 0.03, 0.02, 0.012, 0.0]
    poly = G.fillet_poly(pts, rad, 6)
    bm = bmesh.new()
    G.prism(bm, poly, "Y", 0.788, 1.0)
    G.bisect(bm, "Z", side_cuts(zb, 1.25))
    G.bisect(bm, "X", [2.26, 2.30, 2.34, 2.37])
    for v in bm.verts:
        if v.co.y > 0.9:
            v.co.y = yout(v.co.z) - front_taper(v.co.x)
    if side < 0:
        mirror_y(bm)
    nm = "Pickup_Fender_%s" % ("L" if side > 0 else "R")
    col = D["PRIMER_COLOR"] if primer else D["BODY_COLOR"]
    obj = panel(nm, bm, col, (0.9, 0.12 if primer else 0.6, 0.8 if primer else 1.0, 0.0 if primer else 1.0), 0.009,
                mat=M["primer"] if primer else M["paint"])
    lip = arch_lip(nm + "_Lip", arch, side, col, (1.2, 0.3, 1.2, 0.0))
    if primer:
        G.set_mat(lip, M["primer"])
    wheel_well(nm + "_Well", arch, side, 0.60, zb)
    return obj


def hood():
    x0, x1 = D["X_COWL_GAP"], D["X_FRONT"] - 0.002
    hw = 0.776
    xs = [x0 + (x1 - x0) * i / 24 for i in range(25)]
    ys = [-hw + 2 * hw * j / 32 for j in range(33)]
    th = 0.035

    def zf(x, y):
        a = abs(y) / hw
        crown = D["HOOD_CROWN"] * (1 - a) - 0.006 * a ** 4
        roll = -0.010 * sstep((x - (x1 - 0.05)) / 0.05)
        return ztop(x) + crown + roll

    bm = bmesh.new()
    top = [[bm.verts.new((x, y, zf(x, y))) for y in ys] for x in xs]
    bot = [[bm.verts.new((x, y, zf(x, y) - th)) for y in ys] for x in xs]
    nx, ny = len(xs), len(ys)
    for i in range(nx - 1):
        for j in range(ny - 1):
            bm.faces.new((top[i][j], top[i + 1][j], top[i + 1][j + 1], top[i][j + 1]))
            bm.faces.new((bot[i][j], bot[i][j + 1], bot[i + 1][j + 1], bot[i + 1][j]))
    ring = [(i, 0) for i in range(nx)] + [(nx - 1, j) for j in range(1, ny)] + \
           [(i, ny - 1) for i in range(nx - 2, -1, -1)] + [(0, j) for j in range(ny - 2, 0, -1)]
    for k in range(len(ring)):
        a, b = ring[k], ring[(k + 1) % len(ring)]
        bm.faces.new((top[a[0]][a[1]], top[b[0]][b[1]], bot[b[0]][b[1]], bot[a[0]][a[1]]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    obj = panel("Pickup_Hood", bm, D["BODY_COLOR"], (0.5, 1.0, 0.45, 0.0), 0.007)
    # crisp centre crease
    me = obj.data
    sharp = me.attributes.get("sharp_edge") or me.attributes.new("sharp_edge", "BOOLEAN", "EDGE")
    for e in me.edges:
        a, b = me.vertices[e.vertices[0]].co, me.vertices[e.vertices[1]].co
        if abs(a.y) < 1e-4 and abs(b.y) < 1e-4 and a.z > 1.1:
            sharp.data[e.index].value = True
    return obj


# --------------------------------------------------------------------------- cab
DOOR = [(1.122, 0.548), (-0.052, 0.548), (-0.052, 1.268), (1.040, 1.268), (1.122, 1.190)]
DOOR_CUT = [(1.122, 0.548), (-0.052, 0.548), (-0.052, 1.30), (1.006, 1.30), (1.122, 1.190)]
DOOR_R = [0.04, 0.06, 0.0, 0.0, 0.0]


def cab_lower():
    xb, xf, zr, zb = D["X_CAB_BACK"], D["X_CAB_FRONT"], 0.50, D["Z_BELT"]
    pts = [(xb, zr), (xf, zr), (xf, 1.212), (D["X_WS_BASE"], zb), (xb, zb)]
    poly = G.fillet_poly(pts, [0.03, 0.03, 0.0, 0.0, 0.0], 5)
    bm = bmesh.new()
    G.prism(bm, poly, "Y", -1.0, 1.0)
    G.bisect(bm, "Z", side_cuts(zr, zb))
    for v in bm.verts:
        v.co.y = math.copysign(yout(v.co.z), v.co.y)
    bm.normal_update()
    kill = [f for f in bm.faces if (f.normal.z > 0.9 and f.calc_center_median().z > zb - 0.01)
            or f.normal.z < -0.9]
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    obj = G.bm_obj("Pickup_Cab", bm, M["paint"], D["BODY_COLOR"], angle=None)
    G.bevel(obj, 0.010, 3, 30)
    G.solidify(obj, 0.02)
    G.bake(obj, None)
    cut = bmesh.new()
    for s in (1, -1):
        st = len(cut.verts)
        G.prism(cut, G.offset_poly(G.fillet_poly(DOOR_CUT, DOOR_R, 5), 0.0025), "Y", 0.90, 1.10)
        if s < 0:
            for v in G.new_verts(cut, st):
                v.co.y = -v.co.y
    bmesh.ops.recalc_face_normals(cut, faces=cut.faces)
    G.boolean(obj, cut)
    set_props(obj, 1.0, 0.6, 1.0, 1.0)
    return obj


def door(side):
    poly = G.offset_poly(G.fillet_poly(DOOR, DOOR_R, 5), -0.0025)
    bm = bmesh.new()
    G.prism(bm, poly, "Y", 0.945, 1.0)
    G.bisect(bm, "Z", side_cuts(0.5, 1.27))
    for v in bm.verts:
        if v.co.y > 0.97:
            v.co.y = yout(v.co.z)
    if side < 0:
        mirror_y(bm)
    return panel("Pickup_Door_%s" % ("L" if side > 0 else "R"), bm, D["BODY_COLOR"], (0.75, 0.6, 1.0, 1.0),
                 0.006)


def greenhouse():
    zb, zt = D["Z_BELT"] - 0.002, D["Z_ROOF"]
    xfb, xbb, xft, xbt = D["X_WS_BASE"], D["X_CAB_BACK"], D["X_ROOF_F"], D["X_ROOF_B"]
    yb, yt = yout(zb) - 0.003, D["ROOF_HALF_W"]
    bm = bmesh.new()
    B = [bm.verts.new(c) for c in ((xfb, -yb, zb), (xfb, yb, zb), (xbb, yb, zb), (xbb, -yb, zb))]
    T = [bm.verts.new(c) for c in ((xft, -yt, zt), (xft, yt, zt), (xbt, yt, zt), (xbt, -yt, zt))]
    for q in ((B[0], B[1], T[1], T[0]), (B[1], B[2], T[2], T[1]), (B[2], B[3], T[3], T[2]),
              (B[3], B[0], T[0], T[3]), (T[0], T[1], T[2], T[3])):
        bm.faces.new(q)
    G.bisect(bm, "X", [xbt + (xft - xbt) * k / 6 for k in range(1, 6)])
    G.bisect(bm, "Y", [-0.6, -0.3, 0.0, 0.3, 0.6])
    xc, hx = 0.5 * (xft + xbt), 0.5 * (xft - xbt)
    for v in bm.verts:
        if v.co.z > zt - 1e-3:
            v.co.z += D["ROOF_CROWN"] * (1 - (v.co.y / yt) ** 2) * (1 - 0.35 * ((v.co.x - xc) / hx) ** 2)
    obj = G.bm_obj("Pickup_Cab_Roof", bm, M["paint"], D["ROOF_COLOR"], angle=None)
    G.bevel(obj, 0.032, 4, 20)
    G.solidify(obj, 0.022)
    G.bake(obj, None)

    # window frames (origin, u, v, poly)
    Lws = math.hypot(xft - xfb, zt - zb)
    vws = Vector(((xft - xfb) / Lws, 0, (zt - zb) / Lws))
    Ows = Vector((xfb, 0, zb))
    hw = lambda v: yb - (yb - yt) * v / Lws - 0.078
    v0, v1 = 0.065, Lws - 0.058
    FR["ws"] = (Ows, Vector((0, 1, 0)), vws,
                G.fillet_poly([(-hw(v0), v0), (hw(v0), v0), (hw(v1), v1), (-hw(v1), v1)], 0.07, 6))
    Ls = math.hypot(yb - yt, zt - zb)
    xe = lambda v: xfb - (xfb - xft) * v / Ls
    sv0, sv1 = 0.038, Ls - 0.05
    side_x = [(-0.035, sv0), (xe(sv0) - 0.080, sv0), (xe(sv1) - 0.080, sv1), (-0.035, sv1)]
    side_x = G.fillet_poly(side_x, [0.03, 0.04, 0.08, 0.06], 6)
    for s, key in ((1, "sl"), (-1, "sr")):
        O = Vector((0, s * yb, zb))
        u = Vector((-s, 0, 0))
        v = Vector((0, -s * (yb - yt) / Ls, (zt - zb) / Ls))
        FR[key] = (O, u, v, [(-s * x, vv) for x, vv in side_x])
    Lr = math.hypot(xbt - xbb, zt - zb)
    FR["rear"] = (Vector((xbb, 0, zb)), Vector((0, -1, 0)), Vector(((xbt - xbb) / Lr, 0, (zt - zb) / Lr)),
                  G.rrect(0.0, 0.265, 1.20, 0.35, 0.07, 6))
    FR["Ls"], FR["xe"] = Ls, xe

    cut = bmesh.new()
    for key in ("ws", "sl", "sr", "rear"):
        O, u, v, poly = FR[key]
        G.planar_prism(cut, poly, O, u, v, -0.12, 0.12)
    # door-frame shut lines on the greenhouse sides
    st_ = 0.512
    for s, key in ((1, "sl"), (-1, "sr")):
        O, u, v, _ = FR[key]
        for seg in (
                [(-0.060, -0.01), (-0.056, -0.01), (-0.056, st_ + 0.002), (-0.060, st_ + 0.002)],
                [(xe(-0.01) - 0.030, -0.01), (xe(-0.01) - 0.026, -0.01), (xe(st_) - 0.026, st_ + 0.002),
                 (xe(st_) - 0.030, st_ + 0.002)],
                [(-0.060, st_ - 0.002), (xe(st_) - 0.028, st_ - 0.002), (xe(st_) - 0.028, st_ + 0.002),
                 (-0.060, st_ + 0.002)]):
            G.planar_prism(cut, [(-s * x, vv) for x, vv in seg], O, u, v, -0.012, 0.02)
    G.boolean(obj, cut, check=lambda o: G.top_area(o, zt - 0.02) > 0.8)
    print("[pickup] roof top area %.2f m2" % G.top_area(obj, zt - 0.02))
    set_props(obj, 0.7, 0.95, 0.5, 0.0)

    # glass + gaskets
    for key, mat in (("ws", M["windscreen"]), ("sl", M["glass"]), ("sr", M["glass"]), ("rear", M["glass"])):
        O, u, v, poly = FR[key]
        bm = bmesh.new()
        G.planar_face(bm, G.offset_poly(poly, 0.010), O, u, v, -0.011)
        g = G.bm_obj("Pickup_Glass_%s" % key.upper(), bm, mat, None, angle=None)
        g.visible_shadow = True
        bm = bmesh.new()
        n = u.cross(v).normalized()
        G.tube(bm, [p + n * 0.0005 for p in G.planar_poly_verts(poly, O, u, v)], 0.0075, 6, closed=True)
        G.bm_obj("Pickup_Gasket_%s" % key.upper(), bm, M["rubber"], None, angle=60)

    # drip rails
    for s in (1, -1):
        y = s * (yt + 0.010)
        pts = [(xft + 0.075, s * (yt + 0.031), zt - 0.095), (xft + 0.035, s * (yt + 0.016), zt - 0.04),
               (xft - 0.01, y, zt - 0.015)]
        pts += [(xft - 0.01 + (xbt + 0.02 - xft + 0.01) * k / 10, y, zt - 0.015) for k in range(1, 11)]
        pts += [(xbt + 0.005, s * (yt + 0.013), zt - 0.045)]
        bm = bmesh.new()
        G.tube(bm, pts, 0.0055, 6)
        r = G.bm_obj("Pickup_DripRail_%s" % ("L" if s > 0 else "R"), bm, M["paint"], D["ROOF_COLOR"], angle=60)
        set_props(r, 1.0, 0.6, 0.4, 0.0)
    return obj


# --------------------------------------------------------------------------- bed
def bed_side(side):
    cx, zb = D["XR"], D["BED_Z0"]
    x0, x1, top = D["X_BED_FRONT"], D["X_TAIL"], D["BED_TOP"]
    hb, ht, za = D["ARCH_HB"], D["ARCH_HT"] + 0.005, D["ARCH_ZR"]
    arch = arch_corners(cx, zb, hb, ht, za)
    pts = [(x1, zb)] + arch + [(x0, zb), (x0, top), (x1, top)]
    rad = [0.02, 0.025, 0.14, 0.14, 0.025, 0.03, 0.012, 0.012]
    poly = G.fillet_poly(pts, rad, 6)
    bm = bmesh.new()
    G.prism(bm, poly, "Y", D["BED_IN"], 1.0)
    G.bisect(bm, "Z", side_cuts(zb, top))
    dent = D["DENT"] if side > 0 else None
    if dent:
        dx0, dz0, rx, rz, depth = dent
        G.bisect(bm, "X", [dx0 - 2.2 * rx + 4.4 * rx * k / 16 for k in range(17)])
        G.bisect(bm, "Z", [z for z in [dz0 - 2.2 * rz + 4.4 * rz * k / 12 for k in range(13)]
                           if zb + 0.02 < z < top - 0.02])
    for v in bm.verts:
        if v.co.y > 0.9:
            y = yout(v.co.z)
            if dent:
                ex, ez = (v.co.x - dent[0]) / dent[2], (v.co.z - dent[1]) / dent[3]
                y -= dent[4] * math.exp(-(ex * ex + ez * ez)) + 0.006 * math.exp(-((ez - 0.5 * ex) / 0.35) ** 2 - ex * ex / 1.5)
            v.co.y = y
    if side < 0:
        mirror_y(bm)
    nm = "Pickup_BedSide_%s" % ("L" if side > 0 else "R")
    obj = G.bm_obj(nm, bm, M["paint"], D["BODY_COLOR"], angle=None)
    G.bevel(obj, 0.008, 3, 30)
    G.bake(obj, None)
    cut = bmesh.new()
    yc = side * (D["BED_IN"] + 0.035)
    for x in D["STAKE_X"]:
        G.box(cut, (x, yc, top), (0.05, 0.036, 0.30))
    if side > 0:   # fuel filler door outline on the driver side
        fx0, fx1, fz0, fz1 = -0.81, -0.62, 0.925, 1.045
        for c, s in (((0.5 * (fx0 + fx1), 1.0, fz1), (fx1 - fx0 + 0.004, 0.03, 0.004)),
                     ((0.5 * (fx0 + fx1), 1.0, fz0), (fx1 - fx0 + 0.004, 0.03, 0.004)),
                     ((fx0, 1.0, 0.5 * (fz0 + fz1)), (0.004, 0.03, fz1 - fz0 - 0.006)),
                     ((fx1, 1.0, 0.5 * (fz0 + fz1)), (0.004, 0.03, fz1 - fz0 - 0.006))):
            G.box(cut, c, s)
    G.boolean(obj, cut)
    set_props(obj, 1.1, 0.6, 1.0, 1.0)
    lip = arch_lip(nm + "_Lip", arch, side, D["BODY_COLOR"], (1.4, 0.5, 1.2, 0.0))
    wheel_well(nm + "_Well", arch, side, D["BED_IN"] - 0.26, zb)
    return obj


def bed_inner():
    x0, x1 = D["X_BED_FRONT"] - 0.05, D["X_TAIL"] + 0.055
    yi, fz = D["BED_IN"], D["BED_FLOOR"]
    col = D["BODY_COLOR"]
    bm = bmesh.new()
    G.box(bm, ((x0 + x1) / 2, 0, fz - 0.02), (x0 - x1, 2 * yi, 0.04))
    panel("Pickup_Bed_Floor", bm, col, (1.7, 1.0, 1.1, 0.0), 0.004)["wear"] = 0.55
    bm = bmesh.new()
    for y in (-0.525, -0.35, -0.175, 0.0, 0.175, 0.35, 0.525):
        G.box(bm, ((x0 + x1) / 2, y, fz + 0.005), (x0 - x1 - 0.02, 0.032, 0.012))
    panel("Pickup_Bed_Ribs", bm, col, (1.5, 1.0, 1.2, 0.0), 0.004, 2)["wear"] = 0.45
    # wheel tubs
    bm = bmesh.new()
    for s in (1, -1):
        st = len(bm.verts)
        poly = G.fillet_poly([(D["XR"] - 0.50, fz - 0.01), (D["XR"] + 0.50, fz - 0.01),
                              (D["XR"] + 0.47, fz + 0.27), (D["XR"] - 0.47, fz + 0.27)], [0, 0, 0.16, 0.16], 6)
        G.prism(bm, poly, "Y", yi - 0.25, yi + 0.01)
        if s < 0:
            for v in G.new_verts(bm, st):
                v.co.y = -v.co.y
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    panel("Pickup_Bed_Tubs", bm, col, (1.3, 0.8, 1.2, 0.0), 0.01)["wear"] = 0.3
    # front wall + rolled cap
    bm = bmesh.new()
    G.box(bm, (D["X_BED_FRONT"] - 0.025, 0, (D["BED_Z0"] + 0.06 + D["BED_TOP"]) / 2),
          (0.04, 2 * yi, D["BED_TOP"] - D["BED_Z0"] - 0.06))
    G.box(bm, (D["X_BED_FRONT"] - 0.04, 0, D["BED_TOP"] - 0.016), (0.075, 2 * yi + 0.004, 0.034))
    panel("Pickup_Bed_Front", bm, col, (0.9, 0.8, 0.8, 0.0), 0.008)
    # underside: sills + pan
    bm = bmesh.new()
    G.box(bm, ((x0 + x1) / 2, 0, fz - 0.07), (x0 - x1, 2 * yi + 0.16, 0.01))
    for k in range(7):
        x = x0 - 0.1 - (x0 - x1 - 0.2) * k / 6
        G.box(bm, (x, 0, fz - 0.06), (0.05, 2 * yi + 0.1, 0.06))
    G.bm_obj("Pickup_Bed_Under", bm, M["under"], None, angle=40)


def tailgate():
    x1 = D["X_TAIL"]
    yi = D["BED_IN"] - 0.004
    bm = bmesh.new()
    G.box(bm, (x1 + 0.0275, 0, 0.905), (0.055, 2 * yi, 0.61))
    obj = panel("Pickup_Tailgate", bm, D["BODY_COLOR"], (1.2, 0.7, 1.1, 0.0), 0.009)
    cut = bmesh.new()
    G.box(cut, (x1, 0, 1.125), (0.03, 0.24, 0.055))
    G.boolean(obj, cut)
    bm = bmesh.new()
    G.box(bm, (x1 + 0.0275, 0, 1.2), (0.068, 2 * yi, 0.026))
    cap = panel("Pickup_Tailgate_Cap", bm, D["BODY_COLOR"], (1.0, 0.9, 0.8, 0.0), 0.008)
    # recess + handle
    bm = bmesh.new()
    G.box(bm, (x1 + 0.013, 0, 1.125), (0.004, 0.236, 0.052))
    G.bm_obj("Pickup_Tailgate_Recess", bm, M["black"], None, angle=None)
    bm = bmesh.new()
    G.box(bm, (x1 + 0.004, 0, 1.118), (0.012, 0.19, 0.022))
    h = G.bm_obj("Pickup_Tailgate_Handle", bm, M["chrome"], None, angle=None)
    G.bevel(h, 0.004, 2, 30); G.bake(h, 35)
    # stamped lettering
    bm = bmesh.new()
    me = G.text_mesh(D["TAILGATE_TEXT"], 0.088, 0.0022)
    R = Matrix(((0, 0, -1, x1 - 0.0008), (-1, 0, 0, 0.0), (0, 1, 0, 0.965), (0, 0, 0, 1)))
    G.mesh_into_bm(bm, me, R)
    import bpy
    bpy.data.meshes.remove(me)
    t = G.bm_obj("Pickup_Tailgate_Letters", bm, M["paint"], D["BODY_COLOR"], angle=30)
    set_props(t, 1.0, 0.8, 1.0, 0.0)
    return obj


def build(d, m):
    D.update(d)
    M.update(m)
    fender(1)
    fender(-1, primer=True)
    hood()
    cab_lower()
    door(1)
    door(-1)
    greenhouse()
    bed_side(1)
    bed_side(-1)
    bed_inner()
    tailgate()
