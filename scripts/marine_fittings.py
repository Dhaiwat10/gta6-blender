"""Shared boat fittings: outboard motor, cleat, wheel, rope coil, rod holder, text decals."""
import math
from mathutils import Vector, Matrix

import marine_geo as G
import marine_mats as MM
from marine_geo import MB, T, R, S


# ------------------------------------------------------------------ outboard
def outboard(name, coll, M, s=1.0, color=(0.05, 0.05, 0.055)):
    """Generic ~90 hp outboard at s=1 (1.51 m tall, cowl 0.66 m long).
    Local frame: origin on the transom top centre, outer face; +X toward the boat, motor aft (-X)."""
    cowl_m = MM.lib('Plastic_Tint')
    leg_m = MM.lib('Plastic_Tint')
    chrome = MM.lib('Chrome')
    rub = MM.lib('Rubber')
    galv = MM.lib('Metal_Galvanized')
    mb = MB()
    # upper cowl
    st = [(0.05, 0, 0.335, 0.09, 0.10, 2.6), (0.035, 0, 0.35, 0.15, 0.165, 3.2),
          (0.0, 0, 0.37, 0.185, 0.195, 3.8), (-0.10, 0, 0.39, 0.205, 0.212, 4.2),
          (-0.30, 0, 0.405, 0.21, 0.226, 4.4), (-0.48, 0, 0.405, 0.205, 0.226, 4.4),
          (-0.57, 0, 0.395, 0.185, 0.212, 3.8), (-0.615, 0, 0.385, 0.15, 0.18, 3.2),
          (-0.637, 0, 0.38, 0.08, 0.11, 2.6)]
    mb.add(G.loft_x(st, n=40), cowl_m)
    # top sculpt ridge / air intake (dark) at the rear top
    mb.add(G.rbox((-0.47, 0, 0.615), (0.16, 0.20, 0.03), 0.012, 2), rub)
    # seam gasket + lower cowl (chaps)
    mb.add(G.loft_z([(0.178, -0.29, 0, 0.326, 0.211, 3.2), (0.198, -0.29, 0, 0.326, 0.211, 3.2)], n=40, caps=False), rub)
    mb.add(G.loft_z([(0.03, -0.27, 0, 0.24, 0.15, 2.8), (0.07, -0.28, 0, 0.30, 0.19, 3.2),
                     (0.13, -0.29, 0, 0.322, 0.205, 3.4), (0.18, -0.29, 0, 0.325, 0.208, 3.4)], n=40), cowl_m)
    # midsection / driveshaft housing
    mb.add(G.loft_z([(-0.50, -0.25, 0, 0.17, 0.072), (-0.30, -0.245, 0, 0.165, 0.078),
                     (-0.05, -0.24, 0, 0.17, 0.088), (0.05, -0.25, 0, 0.19, 0.10)], n=28), leg_m)
    # anti-ventilation plate
    mb.add(G.loft_x([(-0.08, 0, -0.51, 0.04, 0.008, 2.5), (-0.12, 0, -0.51, 0.12, 0.008, 2.5),
                     (-0.30, 0, -0.51, 0.155, 0.008, 2.5), (-0.50, 0, -0.51, 0.14, 0.008, 2.5),
                     (-0.58, 0, -0.51, 0.10, 0.008, 2.5), (-0.60, 0, -0.51, 0.05, 0.008, 2.5)], n=20), leg_m)
    # strut, torpedo gearcase, skeg
    mb.add(G.loft_z([(-0.515, -0.31, 0, 0.19, 0.05), (-0.60, -0.31, 0, 0.17, 0.042),
                     (-0.66, -0.32, 0, 0.15, 0.035)], n=24), leg_m)
    mb.add(G.loft_x([(-0.10, 0, -0.64, 0.015, 0.015), (-0.13, 0, -0.64, 0.045, 0.045),
                     (-0.20, 0, -0.64, 0.062, 0.062), (-0.35, 0, -0.64, 0.066, 0.066),
                     (-0.48, 0, -0.64, 0.06, 0.06), (-0.52, 0, -0.64, 0.052, 0.052)], n=24), leg_m)
    mb.add(G.loft_z([(-0.86, -0.43, 0, 0.05, 0.008), (-0.80, -0.42, 0, 0.085, 0.012),
                     (-0.66, -0.40, 0, 0.12, 0.018)], n=16), leg_m)
    # water intake grille (dark slots) on the strut
    for sy in (-1, 1):
        mb.add(G.rbox((-0.27, sy * 0.034, -0.58), (0.08, 0.008, 0.035), 0.003, 1), rub)
    # trim-tab anode
    mb.add(G.rbox((-0.50, 0, -0.528), (0.10, 0.014, 0.03), 0.004, 1), galv)
    # prop hub (lathe along -X)
    hub = G.lathe([(0.0, -0.002), (0.040, 0.0), (0.050, 0.02), (0.050, 0.10), (0.042, 0.14), (0.030, 0.16),
                   (0.0, 0.168)], n=24)
    Mh = T(-0.515, 0, -0.64) @ R('Y', -90)
    mb.add(hub, chrome, M=Mh)
    # 3 blades
    pitch = 0.48
    for k in range(3):
        th0 = k * G.TAU / 3

        def blade(a, b, th0=th0):
            r = 0.046 + a * 0.128
            chord = (0.075 + 0.07 * math.sin(math.pi * min(a * 0.85, 1))) * math.sqrt(max(1 - a ** 4, 0.0)) + 0.004
            phi = math.atan(pitch / (G.TAU * r))
            sarc = (b - 0.5) * chord
            th = th0 + sarc * math.cos(phi) / r + 0.15 * a
            x = -0.58 + sarc * math.sin(phi) - 0.02 * a
            return Vector((x, r * math.cos(th), -0.64 + r * math.sin(th)))
        mb.add(G.grid_surface(blade, 8, 6, thick=lambda a, b: 0.007 * (1 - a) + 0.0015), chrome)
    # clamp / swivel / tilt bracket
    for sy in (-1, 1):
        mb.add(G.rbox((-0.035, sy * 0.115, -0.09), (0.07, 0.024, 0.28), 0.006, 1), leg_m)
        mb.add(G.rbox((0.035, sy * 0.115, 0.012), (0.15, 0.03, 0.04), 0.008, 1), leg_m)
        mb.add(G.cyl((0.09, sy * 0.115, -0.11), (0.15, sy * 0.115, -0.11), 0.009, 10), galv)
        mb.add(G.cyl((0.15, sy * 0.115 - 0.04, -0.11), (0.15, sy * 0.115 + 0.04, -0.11), 0.008, 8), galv)
        mb.add(G.cyl((-0.06, sy * 0.05, -0.30), (-0.13, sy * 0.05, -0.06), 0.026, 14), leg_m)
        mb.add(G.cyl((-0.13, sy * 0.05, -0.06), (-0.16, sy * 0.05, 0.02), 0.012, 10), chrome)
    mb.add(G.rbox((-0.10, 0, -0.06), (0.08, 0.17, 0.30), 0.012, 2), leg_m)
    mb.add(G.cyl((-0.05, -0.16, 0.03), (-0.05, 0.16, 0.03), 0.018, 14), galv)
    # steering arm + link
    mb.add(G.rbox((0.05, 0, 0.125), (0.34, 0.035, 0.03), 0.01, 2), leg_m)
    mb.add(G.cyl((0.21, 0.0, 0.125), (0.24, 0.30, 0.10), 0.007, 8), chrome)
    # rigging hose
    hose = G.bezier((-0.03, 0.08, 0.12), (0.12, 0.10, 0.13), (0.22, 0.14, 0.02), (0.30, 0.17, -0.05), 14)
    mb.add(G.tube(hose, 0.022, 12), rub)
    return _finish(mb, name, coll, M, s, color)


def _finish(mb, name, coll, M, s, color):
    obj = mb.build(name, coll, smooth_angle=35, color=color)
    # bake scale into the mesh so the object keeps scale 1
    obj.data.transform(S(s))
    obj.data.update()
    obj.matrix_world = M
    return obj


# ------------------------------------------------------------------ cleat
def cleat_geo(L=0.15):
    h = L * 0.24
    w = L * 0.08
    st = [(-L / 2, 0, h, 0.004, 0.004, 2), (-L / 2 + 0.008, 0, h + 0.002, w * 0.55, w * 0.5, 2),
          (-L * 0.25, 0, h - 0.001, w * 0.62, w * 0.5, 2), (0, 0, h - 0.003, w * 0.6, w * 0.48, 2),
          (L * 0.25, 0, h - 0.001, w * 0.62, w * 0.5, 2), (L / 2 - 0.008, 0, h + 0.002, w * 0.55, w * 0.5, 2),
          (L / 2, 0, h, 0.004, 0.004, 2)]
    v, f = G.loft_x(st, n=12)
    parts = [(v, f)]
    for sx in (-1, 1):
        parts.append(G.loft_z([(0.0, sx * L * 0.2, 0, L * 0.07, w * 0.75), (h - 0.004, sx * L * 0.19, 0, L * 0.045, w * 0.5)], n=12))
    parts.append(G.rbox((0, 0, 0.002), (L * 0.62, w * 1.6, 0.004), 0.002, 1))
    return _merge(parts)


def _merge(parts):
    V, F = [], []
    for v, f in parts:
        o = len(V)
        V += list(v)
        F += [tuple(i + o for i in fc) for fc in f]
    return V, F


# ------------------------------------------------------------------ wheel
def wheel_geo(R_=0.165, spokes=3):
    """Steering wheel in the XY plane, axis +Z (dish toward -Z). Returns dict mat->geo."""
    rim = G.torus(R_, 0.014, 40, 10)
    sp = []
    for k in range(spokes):
        a = G.TAU * k / spokes + math.pi / 2
        sp.append(G.cyl((0.03 * math.cos(a), 0.03 * math.sin(a), -0.04),
                        ((R_ - 0.01) * math.cos(a), (R_ - 0.01) * math.sin(a), 0.0), 0.007, 8))
    hub = G.lathe([(0.0, -0.08), (0.035, -0.08), (0.04, -0.05), (0.032, -0.02), (0.02, -0.01), (0.0, -0.005)], 20)
    return {'Rubber': rim, 'Chrome': _merge(sp + [hub])}


# ------------------------------------------------------------------ rope helpers
def coil_path(c, R_, loops, r_rope, seed=1, start_angle=0.0, pts_per_loop=28, flat=True):
    rnd = G.rng(seed)
    out = []
    n = int(loops * pts_per_loop)
    for i in range(n + 1):
        t = i / pts_per_loop
        a = start_angle + G.TAU * t
        rr = R_ * (1 + 0.06 * G.noise1(t * 3.1, seed) + 0.04 * math.sin(3 * a + seed))
        z = c[2] + r_rope + (t * r_rope * 1.7 if flat else 0) + 0.004 * G.noise1(t * 5, seed + 3)
        out.append((c[0] + rr * math.cos(a), c[1] + rr * math.sin(a), z))
    return out


def rope_tube(path, r, n=8, smooth_n=0):
    if smooth_n:
        path = G.catmull(path, smooth_n)
    return G.tube(path, r, n)


def frayed_end(p, d, r, strands=4, length=0.06, seed=3):
    """splayed strands from point p along direction d"""
    rnd = G.rng(seed)
    d = Vector(d).normalized()
    side = d.orthogonal().normalized()
    parts = []
    for k in range(strands):
        a = G.TAU * k / strands + rnd.uniform(-0.3, 0.3)
        q = Matrix.Rotation(a, 3, d)
        o = q @ side
        pts = []
        for i in range(6):
            t = i / 5
            pts.append(tuple(Vector(p) + d * (length * t) + o * (r * 0.6 + length * 0.45 * t * t)
                             + Vector((0, 0, -0.01 * t * t))))
        parts.append(G.tube(pts, r * 0.42 * (1 - 0.0), 5))
        # a few loose fibres
        for f in range(2):
            o2 = Matrix.Rotation(a + rnd.uniform(-0.6, 0.6), 3, d) @ side
            pts = [tuple(Vector(p) + d * (length * 0.5 * t) + o2 * (r * 0.4 + length * 0.6 * t * t) +
                         Vector((0, 0, rnd.uniform(-0.01, 0.0) * t))) for t in (0, 0.33, 0.66, 1.0)]
            parts.append(G.tube(pts, r * 0.12, 3))
    return _merge(parts)


# ------------------------------------------------------------------ text decal projected on a hull side
def hull_text(hull, text, cx, cz, size, side, extrude=0.0006, gap=0.0009):
    v, f = G.text_geo(text, size=size, extrude=extrude)
    out = []
    for (tx, ty, tz) in v:
        x = cx - tx if side > 0 else cx + tx
        z = cz + ty
        y0 = hull.y_at(x, z)
        if y0 is None:
            y0 = 0.0
        out.append((x, side * (y0 + gap + extrude + tz), z))
    return out, f


def transom_text(hull, text, cy, cz, size, extrude=0.0006):
    """text on the (raked) transom face, readable from astern (viewer looks toward +X)."""
    v, f = G.text_geo(text, size=size, extrude=extrude)
    out = []
    tr = hull.t_rake
    for (tx, ty, tz) in v:
        z = cz + ty
        y = cy - tx          # viewer at -X looking +X: right hand is -Y
        x = hull.x_t + (z - hull.zk0) * math.tan(tr) - 0.0015 - extrude - tz
        out.append((x, y, z))
    return out, f


def offset_h(path, d):
    """offset a roughly horizontal path sideways (outward from the centre line) by d."""
    P = [Vector(p) for p in path]
    out = []
    for i, p in enumerate(P):
        a = P[max(i - 1, 0)]
        b = P[min(i + 1, len(P) - 1)]
        t = (b - a)
        t.z = 0
        t = t.normalized()
        n = Vector((t.y, -t.x, 0))
        ref = Vector((0.0, p.y, 0.0)) if abs(p.y) > 0.02 else Vector((1, 0, 0))
        if n.dot(ref) < 0:
            n = -n
        out.append(tuple(p + n * d))
    return out
