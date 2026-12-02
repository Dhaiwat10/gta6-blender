"""Structural parts of the old railway viaduct: piers, arch spans, abutments, deck, beams,
railing, broken stubs. All dimensions in metres, world frame per SCENE_SPEC 4.3."""
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

import common
import viaduct_lib as L

# ----------------------------------------------------------------------------- geometry constants
Y0 = 30.0                    # centreline
SPAN = 16.0
X0 = -10.0                   # west abutment line; piers at X0 + 16k
N_PIERS = 24                 # k = 0 (west abutment) .. 24 (east abutment)
HALF_CLEAR = 6.5
Z_SPRING, Z_CROWN = 0.6, 4.0
R_IN = (HALF_CLEAR ** 2 + (Z_CROWN - Z_SPRING) ** 2) / (2 * (Z_CROWN - Z_SPRING))   # 7.913
ZC = Z_CROWN - R_IN
RING_T = 0.55
BODY_HW, RING_HW, COPE_HW = 2.30, 2.43, 2.41
PIL_HW = 2.48                # pilaster half width at the top (battered wider below)
Z_COPE_BOT, Z_TOP, PIER_TOP = 4.36, 4.65, 4.68
DECK_TOP, DECK_T, DECK_HW = 5.2, 0.25, 3.0
BEAM_D, BEAM_BOT, BEAM_PITCH, BEAM_X0 = 0.315, 4.64, 1.6, -9.2
POST_PITCH = SPAN / 6.0
POST_H = 1.08
RAIL_Z = (5.68, 6.12)
KERB_W, KERB_H = 0.2, 0.15
POST_Y = DECK_HW - 0.13      # post centre |y - Y0|
GAP_X = (150.0, 182.0)       # missing section (pier at 166 removed)
FRACT_W, FRACT_E = 152.6, 179.4   # nominal fracture faces of the broken stubs


def pier_x(k):
    return X0 + SPAN * k


def span_cx(k):
    return X0 + SPAN * (k + 0.5)


def post_xs(xa, xb):
    j0 = math.ceil((xa - X0) / POST_PITCH - 1e-6)
    out = []
    j = j0
    while X0 + j * POST_PITCH < xb - 1e-6:
        out.append(X0 + j * POST_PITCH)
        j += 1
    return out


# ============================================================================= piers

def pier_levels(top=PIER_TOP, base=-8.6, rng=None, nose=1.35):
    """(z, hx, hy, nl, lift_offset) loops bottom -> top. Stepped base, cutwater, batter, lift lines."""
    rng = rng or random.Random(0)
    lv = []

    def hx(z):
        return 1.5 + 0.035 * max(0.0, PIER_TOP - z) / 4.48

    def hy(z):
        return PIL_HW + 0.08 * max(0.0, PIER_TOP - z) / 4.48
    e1, e2 = 0.55, 0.27
    z_step1, z_step2 = -1.05, 0.2
    if top <= z_step1:
        lv += [(base, hx(base) + e1, hy(base) + e1, nose + e1 * 0.4, 0), (top, hx(top) + e1, hy(top) + e1, nose + e1 * 0.4, 0)]
        return lv
    lv += [(base, hx(base) + e1, hy(base) + e1, nose + e1 * 0.4, 0),
           (z_step1, hx(z_step1) + e1, hy(z_step1) + e1, nose + e1 * 0.4, 0),
           (z_step1, hx(z_step1) + e2, hy(z_step1) + e2, nose + e2 * 0.4, 0),
           (z_step2 - 0.04, hx(z_step2) + e2, hy(z_step2) + e2, nose + e2 * 0.4, 0),
           (z_step2, hx(z_step2) + e2 - 0.03, hy(z_step2) + e2 - 0.03, nose + e2 * 0.4, 0),
           (z_step2, hx(z_step2), hy(z_step2), nose, 0)]
    lifts = [z_step2 + 1.22 * i for i in range(1, 5)]
    offs = [rng.uniform(-0.014, 0.014) for _ in range(6)]
    z_cw, z_cap = 2.2, 2.95
    zs = sorted(set([round(z_step2 + 0.3 * i, 3) for i in range(1, 16)] + [z_cw, z_cap] +
                    [round(z_cap + (z_cw - z_cap) * t, 3) for t in (0.25, 0.5, 0.75)]))
    zs = [z for z in zs if z_step2 < z < top] + [top]
    li = 0
    for z in zs:
        while li < len(lifts) and lifts[li] <= z:
            zl = lifts[li]
            nl = _nose_at(zl, nose, z_cw, z_cap)
            lv.append((zl - 0.002, hx(zl), hy(zl), nl, offs[li]))
            lv.append((zl, hx(zl), hy(zl), nl, offs[li + 1]))
            li += 1
        lv.append((z, hx(z), hy(z), _nose_at(z, nose, z_cw, z_cap), offs[li]))
    return lv


def _nose_at(z, nose, z_cw, z_cap):
    if z <= z_cw:
        return nose
    if z >= z_cap:
        return 0.0
    return nose * (1.0 - (z - z_cw) / (z_cap - z_cw))


def pier_loop(z, hx, hy, nl, off, nface=9, nnose=4):
    hx += off
    hy += off
    pts = []
    for i in range(nface):
        pts.append((hx, -hy + 2 * hy * i / nface))
    for i in range(nnose):
        t = i / nnose
        pts.append((hx * (1 - t), hy + nl * t))
    for i in range(nnose):
        t = i / nnose
        pts.append((-hx * t, hy + nl * (1 - t)))
    for i in range(nface):
        pts.append((-hx, hy - 2 * hy * i / nface))
    for i in range(nnose):
        t = i / nnose
        pts.append((-hx * (1 - t), -hy - nl * t))
    for i in range(nnose):
        t = i / nnose
        pts.append((hx * t, -hy - nl * (1 - t)))
    return [Vector((x, y, z)) for x, y in pts]


def build_pier(name, seed, coll, mats, top=PIER_TOP, spalls=True):
    """Pier module in local coords (origin at pier centre, z world)."""
    rng = random.Random(seed)
    concrete, rust = mats
    lv = pier_levels(top=top, rng=rng)
    loops = [pier_loop(*l) for l in lv]
    bm = bmesh.new()
    L.loops_to_bm(bm, loops, True, True, True)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    s = seed * 0.37

    def disp(co, n):
        d = 0.014 * L._fbm(co * 0.8 + Vector((s, 2 * s, 0)), 3)
        # tidal-zone erosion (necking) on the shaft and noses
        w = max(0.0, 1.0 - abs(co.z - 0.35) / 0.65)
        d -= w * w * (0.035 + 0.04 * max(0.0, L._fbm(co * 2.2 + Vector((0, s, 0)), 2) + 0.5))
        if abs(n.z) < 0.6 and 0.3 < max(abs(n.x), abs(n.y)) < 0.93:   # arrises: worn
            d -= 0.012 + 0.018 * max(0.0, L._fbm(co * 3.0 + Vector((s, 0, 0)), 2) + 0.3)
        return d
    if top > 0:
        L.displace_bm(bm, disp)
    obj = L.bm_to_obj(bm, name, coll, [concrete, rust])
    if spalls and top > 0:
        sp = L.Spaller(rng)
        for _ in range(rng.randint(2, 4)):          # cutwater nose arrises
            z = rng.uniform(0.5, 2.0)
            sgn = rng.choice((-1, 1))
            hy = PIL_HW + 0.08 * (PIER_TOP - z) / 4.48
            sp.spall((0, sgn * (hy + 1.35), z), (0, 0, 1), (0, sgn, 0), rng.uniform(0.3, 0.8), rng.uniform(0.2, 0.4),
                     rng.uniform(0.06, 0.13), rebar_cover=0.06 if rng.random() < 0.25 else None)
        for _ in range(rng.randint(1, 2)):          # pilaster corners
            z = rng.uniform(3.0, 4.4)
            sx, sy = rng.choice((-1, 1)), rng.choice((-1, 1))
            sp.spall((sx * 1.5, sy * (PIL_HW + 0.005), z), (0, 0, 1), (sx, sy, 0), rng.uniform(0.25, 0.7), rng.uniform(0.12, 0.25),
                     rng.uniform(0.05, 0.1), rebar_cover=0.045 if rng.random() < 0.4 else None)
        for _ in range(rng.randint(0, 2)):          # step ledge at the waterline
            sx = rng.choice((-1, 1))
            y = rng.uniform(-2.0, 2.0)
            sp.spall((sx * (1.52 + 0.27), y, 0.2), (0, 1, 0), (sx, 0, 1), rng.uniform(0.3, 0.8), rng.uniform(0.2, 0.3),
                     rng.uniform(0.06, 0.12))
        L.apply_spalls(obj, sp, rust)
    L.set_smooth(obj.data, 32)
    return obj


# ============================================================================= arch spans

def arch_thetas(n, ext=6.62):
    th_end = math.asin(ext / R_IN)
    return [-th_end + 2 * th_end * i / n for i in range(n + 1)]


def span_block_loops(xs, cope=True):
    Rb = R_IN + 0.45
    loops = []
    for x in xs:
        zb = ZC + math.sqrt(max(Rb * Rb - x * x, 0.0))
        pts = [(-BODY_HW, zb), (0.0, zb), (BODY_HW, zb)]
        for i in range(1, 8):
            pts.append((BODY_HW, zb + (Z_COPE_BOT - zb) * i / 8))
        pts += [(BODY_HW, Z_COPE_BOT), (COPE_HW, Z_COPE_BOT + 0.035), (COPE_HW, Z_TOP - 0.025), (COPE_HW - 0.02, Z_TOP)]
        for i in range(1, 6):
            pts.append((COPE_HW - 0.02 - 2 * (COPE_HW - 0.02) * i / 6, Z_TOP))
        pts += [(-COPE_HW + 0.02, Z_TOP), (-COPE_HW, Z_TOP - 0.025), (-COPE_HW, Z_COPE_BOT + 0.035), (-BODY_HW, Z_COPE_BOT)]
        for i in range(7, 0, -1):
            pts.append((-BODY_HW, zb + (Z_COPE_BOT - zb) * i / 8))
        loops.append([Vector((x, y, z)) for y, z in pts])
    return loops


def ring_loops(thetas):
    ys = [-RING_HW + 2 * RING_HW * i / 12 for i in range(13)]
    prof = [(R_IN, y) for y in ys]
    prof += [(R_IN + RING_T * t, RING_HW) for t in (0.33, 0.66)]
    prof += [(R_IN + RING_T, RING_HW - 2 * RING_HW * t) for t in (0.0, 0.25, 0.5, 0.75, 1.0)]
    prof += [(R_IN + RING_T * t, -RING_HW) for t in (0.66, 0.33)]
    loops = []
    for th in thetas:
        s, c = math.sin(th), math.cos(th)
        loops.append([Vector((r * s, y, ZC + r * c)) for r, y in prof])
    return loops


def _disp_concrete(seed, amp=0.012):
    s = seed * 0.53

    def disp(co, n):
        d = amp * L._fbm(co * 0.9 + Vector((s, -s, 0.3 * s)), 3)
        if n.z < -0.5:
            d += 0.007 * L._fbm(co * 1.8 + Vector((0, s, 0)), 2)
        ay = abs(n.y)
        if 0.25 < ay < 0.97 or (0.25 < abs(n.x) < 0.97 and abs(n.z) > 0.25):
            d -= 0.012 + 0.022 * max(0.0, L._fbm(co * 2.6 + Vector((s, 0, 0)), 2) + 0.3)
        return d
    return disp


def span_spalls(rng, sp_ring, sp_block, x_lo=-6.2, x_hi=6.2, scale=1.0):
    th0 = math.asin(HALF_CLEAR / R_IN)
    for _ in range(rng.randint(6, 9)):            # ring soffit arrises
        th = rng.uniform(-th0 * 0.92, th0 * 0.92)
        x = R_IN * math.sin(th)
        if not (x_lo < x < x_hi):
            continue
        s = rng.choice((-1, 1))
        p = (x, s * RING_HW, ZC + R_IN * math.cos(th))
        nrm = Vector((-math.sin(th), 0, -math.cos(th))) + Vector((0, s, 0))
        sp_ring.spall(p, (math.cos(th), 0, -math.sin(th)), nrm, rng.uniform(0.4, 1.5) * scale, rng.uniform(0.2, 0.4),
                      rng.uniform(0.07, 0.16), rebar_cover=0.045 if rng.random() < 0.45 else None)
    if rng.random() < 0.8:                         # soffit delamination with rebar grid
        th = rng.uniform(-th0 * 0.6, th0 * 0.6)
        x = R_IN * math.sin(th)
        if x_lo < x < x_hi:
            y = rng.uniform(-1.5, 1.5)
            p = (x, y, ZC + R_IN * math.cos(th))
            nrm = (-math.sin(th), 0, -math.cos(th))
            t = (math.cos(th), 0, -math.sin(th))
            ln, wd = rng.uniform(0.8, 1.6), rng.uniform(0.5, 0.9)
            sp_ring.spall(p, t, nrm, ln, wd, rng.uniform(0.06, 0.085), rebar_cover=0.04, rebar_count=3)
            sp_ring.spall(p, (0, 1, 0), nrm, wd * 0.9, ln * 0.5, 0.075, rebar_cover=0.052, rebar_count=2)
    for _ in range(rng.randint(4, 7)):            # coping top arris
        x = rng.uniform(x_lo, x_hi)
        s = rng.choice((-1, 1))
        sp_block.spall((x, s * COPE_HW, Z_TOP), (1, 0, 0), (0, s, 1), rng.uniform(0.3, 1.1) * scale, rng.uniform(0.15, 0.3),
                       rng.uniform(0.05, 0.11), rebar_cover=0.04 if rng.random() < 0.35 else None)
    for _ in range(rng.randint(2, 4)):            # coping underside arris
        x = rng.uniform(x_lo, x_hi)
        s = rng.choice((-1, 1))
        sp_block.spall((x, s * COPE_HW, Z_COPE_BOT + 0.035), (1, 0, 0), (0, s, -1), rng.uniform(0.3, 0.8), rng.uniform(0.12, 0.2),
                       rng.uniform(0.04, 0.08))
    for _ in range(rng.randint(0, 2)):            # spandrel face pop-outs
        x = rng.uniform(x_lo, x_hi)
        zb = ZC + math.sqrt(max((R_IN + 0.55) ** 2 - x * x, 0))
        if Z_COPE_BOT - 0.4 < zb + 0.3:
            continue
        z = rng.uniform(zb + 0.3, Z_COPE_BOT - 0.4)
        s = rng.choice((-1, 1))
        sp_block.spall((x, s * BODY_HW, z), (1, 0, 0), (0, s, 0), rng.uniform(0.2, 0.5), rng.uniform(0.2, 0.4),
                       rng.uniform(0.03, 0.06))


def build_span(name, seed, coll, mats, cut=None, spalls=True):
    """Arch span module (ring + spandrels + coping), local coords: origin at span centre.
    cut: optional cutter-building fn(bm) applied as boolean DIFFERENCE (broken stubs)."""
    rng = random.Random(seed)
    concrete, rust = mats
    th = arch_thetas(56)
    xs = [-6.8, -6.66] + [R_IN * math.sin(t) for t in arch_thetas(54, 6.5)] + [6.66, 6.8]
    parts = []
    for kind in ('block', 'ring'):
        bm = bmesh.new()
        if kind == 'block':
            L.loops_to_bm(bm, span_block_loops(xs), True, True, True)
        else:
            L.loops_to_bm(bm, ring_loops(th), True, True, True)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        L.displace_bm(bm, _disp_concrete(seed + (0 if kind == 'block' else 11)))
        parts.append(L.bm_to_obj(bm, f"{name}_{kind}", coll, [concrete, rust]))
    blk, ring = parts
    if spalls:
        sp_r, sp_b = L.Spaller(rng), L.Spaller(rng)
        span_spalls(rng, sp_r, sp_b)
        L.apply_spalls(ring, sp_r, rust)
        L.apply_spalls(blk, sp_b, rust)
    if cut is not None:
        for o in (blk, ring):
            L.apply_boolean(o, [L.cutter_object("TMP_fracture", cut)], check=(0.02, 0.85))
    bm = bmesh.new()
    bm.from_mesh(blk.data)
    bm.from_mesh(ring.data)
    for o in (blk, ring):
        me = o.data
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(me)
    obj = L.bm_to_obj(bm, name, coll, [concrete, rust], recalc=False)
    L.set_smooth(obj.data, 32)
    return obj


# ============================================================================= abutments

def build_abutment(name, x_back, x_face, seed, coll, mats):
    """Blunt solid abutment block between x_back and x_face (world coords, object at origin)."""
    rng = random.Random(seed)
    concrete, rust = mats
    loops = []
    xa, xb = min(x_back, x_face), max(x_back, x_face)
    zs = [(-3.0, 0.3), (0.55, 0.3), (0.55, 0.26), (0.62, 0.22), (0.62, 0.0)] + [(round(0.62 + 0.3 * i, 3), 0.0) for i in range(1, 14)] + [(PIER_TOP, 0.0)]
    zs = [(z, e) for z, e in zs if z <= PIER_TOP]
    for z, e in zs:
        hy = PIL_HW + 0.06 + 0.08 * max(0.0, PIER_TOP - z) / 4.0 + e
        x0, x1 = xa - e, xb + e
        pts = []
        n = 10
        for i in range(n):
            pts.append((x1, -hy + 2 * hy * i / n))
        for i in range(6):
            pts.append((x1 - (x1 - x0) * i / 6, hy))
        for i in range(n):
            pts.append((x0, hy - 2 * hy * i / n))
        for i in range(6):
            pts.append((x0 + (x1 - x0) * i / 6, -hy))
        loops.append([Vector((x, Y0 + y, z)) for x, y in pts])
    bm = bmesh.new()
    L.loops_to_bm(bm, loops, True, True, True)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    L.displace_bm(bm, _disp_concrete(seed, 0.016))
    obj = L.bm_to_obj(bm, name, coll, [concrete, rust])
    sp = L.Spaller(rng)
    xo = x_back
    for _ in range(4):
        z = rng.uniform(1.2, 4.4)
        s = rng.choice((-1, 1))
        sgn = -1 if x_back < x_face else 1
        sp.spall((xo, Y0 + s * (PIL_HW + 0.1), z), (0, 0, 1), (sgn, s, 0), rng.uniform(0.3, 0.8), rng.uniform(0.15, 0.3),
                 rng.uniform(0.05, 0.1), rebar_cover=0.045 if rng.random() < 0.5 else None)
    for _ in range(2):
        y = rng.uniform(-2.0, 2.0)
        sgn = -1 if x_back < x_face else 1
        sp.spall((xo, Y0 + y, PIER_TOP), (0, 1, 0), (sgn, 0, 1), rng.uniform(0.4, 0.9), rng.uniform(0.15, 0.3), rng.uniform(0.05, 0.1))
    L.apply_spalls(obj, sp, rust)
    L.set_smooth(obj.data, 32)
    return obj


# ============================================================================= deck slab (intact)

DECK_PROFILE = ([(y, DECK_TOP) for y in (-3.0, -2.9, -2.4, -1.5, -0.5, 0.5, 1.5, 2.4, 2.9, 3.0)] +
                [(3.0, 5.12), (2.99, 4.97), (2.96, DECK_TOP - DECK_T), (2.0, 4.95), (0.0, 4.95), (-2.0, 4.95),
                 (-2.96, 4.95), (-2.99, 4.97), (-3.0, 5.12)])


def deck_loops(xa, xb, rng, seed, step=0.4):
    n = max(2, int(round((xb - xa) / step)))
    loops = []
    s = seed * 0.71
    for i in range(n + 1):
        x = xa + (xb - xa) * i / n
        e_n = 0.018 * L._fbm(Vector((x * 0.6, 1.0 + s, 0)), 2) + rng.uniform(-0.006, 0.006)
        e_s = 0.018 * L._fbm(Vector((x * 0.6, 5.0 + s, 0)), 2) + rng.uniform(-0.006, 0.006)
        pts = []
        for y, z in DECK_PROFILE:
            yy = y
            if y >= 2.9:
                yy = y + e_n * (1.0 if y > 2.95 else 0.4)
            elif y <= -2.9:
                yy = y - e_s * (1.0 if y < -2.95 else 0.4)
            zz = z
            if z == DECK_TOP:
                zz = z + 0.008 * L._fbm(Vector((x * 0.25, y * 0.3, s)), 2) - 0.004 * (1 - abs(y) / 3.0)
            pts.append(Vector((x, Y0 + yy, zz)))
        loops.append(pts)
    return loops


def build_deck_intact(name, xa, xb, seed, coll, mats, cut=None, n_spalls=(4, 8)):
    rng = random.Random(seed)
    concrete, rust = mats
    bm = bmesh.new()
    L.loops_to_bm(bm, deck_loops(xa, xb, rng, seed), True, True, True)
    obj = L.bm_to_obj(bm, name, coll, [concrete, rust])
    sp = L.Spaller(rng)
    for _ in range(rng.randint(*n_spalls)):
        x = rng.uniform(xa + 0.4, xb - 0.4)
        s = rng.choice((-1, 1))
        if rng.random() < 0.55:
            sp.spall((x, Y0 + s * 3.0, DECK_TOP), (1, 0, 0), (0, s, 1), rng.uniform(0.25, 0.9), rng.uniform(0.12, 0.25),
                     rng.uniform(0.04, 0.09), rebar_cover=0.035 if rng.random() < 0.5 else None)
        else:
            sp.spall((x, Y0 + s * 2.98, DECK_TOP - DECK_T + 0.01), (1, 0, 0), (0, s, -1), rng.uniform(0.3, 1.2),
                     rng.uniform(0.12, 0.3), rng.uniform(0.04, 0.1), rebar_cover=0.035 if rng.random() < 0.6 else None)
    L.apply_spalls(obj, sp, rust)
    if cut is not None:
        L.apply_boolean(obj, [L.cutter_object("TMP_fracture", cut)], check=(0.02, 0.85))
    L.set_smooth(obj.data, 30)
    return obj


# ============================================================================= deck slab (cracked, east)

def _jag_line(p0, p1, rng, amp, n):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    perp = Vector((-d.y, d.x)).normalized()
    pts = [p0]
    for i in range(1, n):
        t = i / n + rng.uniform(-0.25, 0.25) / n
        pts.append(p0 + d * t + perp * rng.uniform(-amp, amp))
    pts.append(p1)
    return pts


def _inset(poly, g):
    n = len(poly)
    out = []
    # signed area for orientation
    area = sum(poly[i].x * poly[(i + 1) % n].y - poly[(i + 1) % n].x * poly[i].y for i in range(n))
    sgn = 1.0 if area > 0 else -1.0
    for i in range(n):
        a, b, c = poly[i - 1], poly[i], poly[(i + 1) % n]
        e1 = (b - a)
        e2 = (c - b)
        if e1.length < 1e-6 or e2.length < 1e-6:
            out.append(b.copy())
            continue
        n1 = Vector((-e1.y, e1.x)).normalized() * sgn
        n2 = Vector((-e2.y, e2.x)).normalized() * sgn
        m = (n1 + n2)
        if m.length < 1e-6:
            m = n1
        m.normalize()
        cosh = max(0.35, m.dot(n1))
        out.append(b + m * (g / cosh))
    return out


def build_deck_cracked(name, xa, xb, seed, coll, mats, rust_mat):
    """Cracked east deck: slab broken into tilted pieces with gaps, some cantilever edge pieces
    fallen away (rebar sticking out). Returns (obj, info) with removed pieces and crack points."""
    rng = random.Random(seed)
    concrete, rust = mats
    xs = [xa]
    x = xa
    while True:
        x += rng.uniform(1.4, 3.6)
        if x > xb - 1.0:
            break
        xs.append(x)
    xs.append(xb)
    ys = [-DECK_HW, -2.05 + rng.uniform(-0.2, 0.2), 1.95 + rng.uniform(-0.2, 0.2), DECK_HW]
    nx = len(xs)
    node = {}
    for i in range(nx):
        for j in range(4):
            jx = rng.uniform(-0.3, 0.3) if 0 < i < nx - 1 else 0.0
            jy = rng.uniform(-0.15, 0.15) if 0 < j < 3 else 0.0
            node[i, j] = Vector((xs[i] + jx, ys[j] + jy))
    hedge, vedge = {}, {}
    for i in range(nx - 1):
        for j in range(4):
            a, b = node[i, j], node[i + 1, j]
            n = max(3, int((b - a).length / 0.35))
            hedge[i, j] = _jag_line(a, b, rng, 0.012 if j in (0, 3) else 0.07, n)
    for i in range(nx):
        for j in range(3):
            a, b = node[i, j], node[i, j + 1]
            n = max(3, int((b - a).length / 0.3))
            vedge[i, j] = [a, b] if i in (0, nx - 1) else _jag_line(a, b, rng, 0.08, n)

    def poly(i0, i1, j):
        pts = []
        for i in range(i0, i1 + 1):
            pts += hedge[i, j][:-1]
        pts += vedge[i1 + 1, j][:-1]
        for i in range(i1, i0 - 1, -1):
            pts += list(reversed(hedge[i, j + 1]))[:-1]
        pts += list(reversed(vedge[i0, j]))[:-1]
        return pts
    groups = []
    for j in range(3):
        i = 0
        while i < nx - 1:
            span = 1
            if rng.random() < (0.45 if j != 1 else 0.25) and i + 1 < nx - 1:
                span = 2
            groups.append((i, min(i + span - 1, nx - 2), j))
            i += span
    removed = []
    bm = bmesh.new()
    crack_pts = []
    n_removed = 0
    rebar_paths = []
    for (i0, i1, j) in groups:
        edge_row = j in (0, 2)
        x_lo, x_hi = node[i0, j].x, node[i1 + 1, j].x
        if edge_row and n_removed < 1 and rng.random() < 0.16 and x_hi - x_lo > 1.2:
            side = -1 if j == 0 else 1
            removed.append((x_lo, x_hi, side))
            n_removed += 1
            # rebar left hanging out of the broken inner edge
            jj = 1 if j == 0 else 2
            edge = []
            for i in range(i0, i1 + 1):
                edge += hedge[i, jj]
            for _ in range(rng.randint(4, 8)):
                p = rng.choice(edge)
                y_in = p.y
                out = rng.uniform(0.12, 0.6)
                droop = rng.uniform(0.05, 0.4)
                z0 = rng.choice((4.99, 5.15))
                a = Vector((p.x + rng.uniform(-0.05, 0.05), Y0 + y_in - side * 0.25, z0))
                b = Vector((a.x, Y0 + y_in + side * 0.02, z0))
                c = Vector((a.x + rng.uniform(-0.08, 0.08), Y0 + y_in + side * out * 0.6, z0 - droop * 0.3))
                d = Vector((c.x + rng.uniform(-0.1, 0.1), Y0 + y_in + side * out, z0 - droop))
                rebar_paths.append([a, b, c, d])
            continue
        P = poly(i0, i1, j)
        g = rng.uniform(0.01, 0.028)
        P = _inset(P, g)
        cx = sum(p.x for p in P) / len(P)
        cy = sum(p.y for p in P) / len(P)
        ta, tb = rng.uniform(-0.006, 0.006), rng.uniform(-0.006, 0.006)
        c0 = rng.uniform(-0.025, 0.004)
        if edge_row:
            tb = (0.012 + rng.uniform(0, 0.02)) * (1 if j == 2 else -1) * -1
            c0 -= 0.01

        def zof(p):
            return ta * (p.x - cx) + tb * (p.y - cy) + c0
        top = [bm.verts.new((p.x, Y0 + p.y, DECK_TOP + zof(p))) for p in P]
        bot = [bm.verts.new((p.x, Y0 + p.y, DECK_TOP - DECK_T + zof(p))) for p in P]
        try:
            bm.faces.new(top)
            bm.faces.new(list(reversed(bot)))
        except ValueError:
            pass
        n = len(P)
        for k in range(n):
            try:
                bm.faces.new((top[k], bot[k], bot[(k + 1) % n], top[(k + 1) % n]))
            except ValueError:
                pass
        crack_pts.append(Vector((cx, Y0 + cy, DECK_TOP + c0)))
    obj = L.bm_to_obj(bm, name, coll, [concrete, rust])
    if rebar_paths:
        def add_rebar(b):
            for pts in rebar_paths:
                L.sweep_bm(b, pts, L.circle_profile(0.009, 6), up=Vector((0, 0, 1)), mat=1)
        L.append_bm_to_obj(obj, add_rebar)
    # crack candidates for vegetation: interior jagged edge midpoints
    cracks = []
    for (i, j), pts in hedge.items():
        if j in (1, 2):
            cracks.append(Vector((pts[len(pts) // 2].x, Y0 + pts[len(pts) // 2].y, DECK_TOP - 0.03)))
    for (i, j), pts in vedge.items():
        if 0 < i < nx - 1:
            m = pts[len(pts) // 2]
            cracks.append(Vector((m.x, Y0 + m.y, DECK_TOP - 0.03)))
    L.set_smooth(obj.data, 30)
    return obj, dict(removed=removed, cracks=cracks)


# ============================================================================= steel beams

BEAM_PROFILE = [(-0.07, -BEAM_D / 2), (0.07, -BEAM_D / 2), (0.07, -BEAM_D / 2 + 0.014), (0.0045, -BEAM_D / 2 + 0.014),
                (0.0045, BEAM_D / 2 - 0.014), (0.07, BEAM_D / 2 - 0.014), (0.07, BEAM_D / 2), (-0.07, BEAM_D / 2),
                (-0.07, BEAM_D / 2 - 0.014), (-0.0045, BEAM_D / 2 - 0.014), (-0.0045, -BEAM_D / 2 + 0.014),
                (-0.07, -BEAM_D / 2 + 0.014)]


def beam_xs(xa, xb):
    j0 = math.ceil((xa - BEAM_X0) / BEAM_PITCH)
    out = []
    j = j0
    while BEAM_X0 + j * BEAM_PITCH < xb:
        out.append(BEAM_X0 + j * BEAM_PITCH)
        j += 1
    return out


def beams_into(bm, xs, rng, mat=0, removed=(), y_ends=(-2.97, 2.97)):
    zc = BEAM_BOT + BEAM_D / 2
    for x in xs:
        x += rng.uniform(-0.03, 0.03)
        ends = {}
        for side in (-1, 1):
            st = 'ok'
            for (x0, x1, s) in removed:
                if s == side and x0 - 0.05 < x < x1 + 0.05:
                    r = rng.random()
                    st = 'bent' if r < 0.5 else ('cut' if r < 0.8 else 'ok')
            ends[side] = st
        path = []
        ys = [y_ends[0], -2.35, -1.2, 0.0, 1.2, 2.35, y_ends[1]]
        for y in ys:
            side = 1 if y > 0 else -1
            yy, zz = y, zc
            if abs(y) > 2.9:
                if ends[side] == 'cut':
                    yy = side * rng.uniform(2.4, 2.75)
                elif ends[side] == 'bent':
                    zz -= rng.uniform(0.12, 0.45)
                    yy = side * 2.85
            path.append(Vector((x, Y0 + yy, zz + rng.uniform(-0.004, 0.004))))
        scale = [rng.uniform(0.97, 1.02) for _ in path]
        L.sweep_bm(bm, path, BEAM_PROFILE, up=Vector((0, 0, 1)), mat=mat, scale=scale)


# ============================================================================= railing

RAIL_PROFILE_UV = [(0.0, -0.065), (0.0, 0.065), (0.011, 0.065), (0.024, 0.0095), (0.090, 0.0085), (0.098, 0.031),
                   (0.130, 0.032), (0.132, 0.02), (0.132, -0.02), (0.130, -0.032), (0.098, -0.031), (0.090, -0.0085),
                   (0.024, -0.0095), (0.011, -0.065)]


def rail_profile(side):
    """Profile for a rail swept along +X with up=Z: frame B = -Y. Foot against the post, head inward."""
    if side > 0:      # north: inward = -Y = +B
        return [(u, v) for u, v in RAIL_PROFILE_UV]
    return [(-u, v) for u, v in reversed(RAIL_PROFILE_UV)]


def post_into(bm, base, rng, mat=0, lean=(0.0, 0.0), broken=False, rebar_mat=1):
    """Concrete railing post (0.2 x 0.2, chamfered, pyramid cap), base = deck-top point."""
    hw, ch = 0.1, 0.022
    oct_ = [(hw, -hw + ch), (hw, hw - ch), (hw - ch, hw), (-hw + ch, hw), (-hw, hw - ch), (-hw, -hw + ch), (-hw + ch, -hw), (hw - ch, -hw)]
    M = Matrix.Translation(Vector(base)) @ Matrix.Rotation(lean[0], 4, 'X') @ Matrix.Rotation(lean[1], 4, 'Y') @ \
        Matrix.Rotation(rng.uniform(-0.04, 0.04), 4, 'Z')
    loops = []
    if broken:
        zt = rng.uniform(0.25, 0.7)
        levels = [(-0.05, 0), (zt * 0.5, 0)]
        for z, inset in levels:
            loops.append([Vector((x + rng.uniform(-0.005, 0.005), y + rng.uniform(-0.005, 0.005), z)) for x, y in oct_])
        loops.append([Vector((x * 0.97, y * 0.97, zt + rng.uniform(-0.12, 0.08))) for x, y in oct_])
        L.loops_to_bm(bm, [[M @ p for p in lp] for lp in loops], True, True, True, mat)
        for cx, cy in ((0.055, 0.055), (-0.055, 0.055), (0.055, -0.055), (-0.055, -0.055)):
            if rng.random() < 0.8:
                h = rng.uniform(0.15, 0.45)
                bend = Vector((rng.uniform(-0.15, 0.15), rng.uniform(-0.15, 0.15), 0))
                pts = [Vector((cx, cy, zt - 0.1)), Vector((cx, cy, zt + h * 0.4)), Vector((cx, cy, zt + h * 0.75)) + bend * 0.4,
                       Vector((cx, cy, zt + h)) + bend]
                L.sweep_bm(bm, [M @ p for p in pts], L.circle_profile(0.007, 6), up=Vector((1, 0, 0)), mat=rebar_mat)
        return M
    top = POST_H + rng.uniform(-0.02, 0.015)
    for z in (-0.05, 0.4, top - 0.06):
        loops.append([Vector((x + rng.uniform(-0.006, 0.006), y + rng.uniform(-0.006, 0.006), z + rng.uniform(-0.004, 0.004))) for x, y in oct_])
    loops.append([Vector((x * 0.62, y * 0.62, top + rng.uniform(-0.01, 0.005))) for x, y in oct_])
    # chipped cap
    for _ in range(rng.randint(0, 2)):
        k = rng.randrange(8)
        loops[2][k] = loops[2][k] * 0.86 + Vector((0, 0, -rng.uniform(0.0, 0.05)))
        loops[3][k] = loops[3][k] * 0.8 + Vector((0, 0, -rng.uniform(0.0, 0.04)))
    L.loops_to_bm(bm, [[M @ p for p in lp] for lp in loops], True, True, True, mat)
    return M


def rail_path_straight(x0, x1, y, z, rng, step=1.3333):
    n = max(1, int(round((x1 - x0) / step)))
    return [Vector((x0 + (x1 - x0) * i / n, y + rng.uniform(-0.004, 0.004), z + rng.uniform(-0.005, 0.003)))
            for i in range(n + 1)]


def rail_into(bm, path, side, mat):
    L.sweep_bm(bm, path, rail_profile(side), up=Vector((0, 0, 1)), mat=mat)


def bolt_into(bm, x, side, z, mat):
    y_in = Y0 + side * (POST_Y - 0.1)
    L.cyl_bm(bm, (x, y_in, z), (x, y_in - side * 0.07, z), 0.013, seg=6, mat=mat)
    L.box_bm(bm, (x, y_in - side * 0.028, z), (0.05, 0.012, 0.06), mat=mat)


def bezier(p0, p1, p2, p3, n):
    out = []
    for i in range(n + 1):
        t = i / n
        a = (1 - t) ** 3
        b = 3 * (1 - t) ** 2 * t
        c = 3 * (1 - t) * t * t
        d = t ** 3
        out.append(p0 * a + p1 * b + p2 * c + p3 * d)
    return out


# ============================================================================= fracture cutters

def fracture_cutter(x_face, keep_west, seed, amp=0.45, y_half=4.0, z0=-1.0, z1=6.2, y_c=0.0):
    """Builder fn for a boolean cutter: removes everything beyond a jagged face at ~x_face.
    keep_west=True keeps x < face. Coordinates in the target object's local frame."""
    rng = random.Random(seed)
    s = seed * 0.29

    def xf(y, z):
        return x_face + amp * L._fbm(Vector((y * 0.8 + s, z * 0.8, s)), 3) + 0.12 * L._fbm(Vector((y * 3.1, z * 3.1, s + 4)), 2) \
            + (0.18 * (z - 3.0) / 3.0) * (1 if keep_west else -1)

    far = x_face + (25 if keep_west else -25)

    def build(bm):
        ny, nz = 22, 26
        loops = []
        for j in range(nz + 1):
            z = z0 + (z1 - z0) * j / nz
            pts = []
            for i in range(ny + 1):
                y = -y_half + 2 * y_half * i / ny
                pts.append(Vector((xf(y, z) + rng.uniform(-0.02, 0.02), y_c + y, z)))
            pts += [Vector((far, y_c + y_half, z)), Vector((far, y_c - y_half, z))]
            loops.append(pts)
        L.loops_to_bm(bm, loops, True, True, True)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return build, xf
