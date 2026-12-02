"""Marine props: cooler, bucket, fishing rod, anchor, mooring ball, buoys (+cluster),
lobster trap (+stack), channel markers, pelican. Props: origin at the centre of the base."""
import math
from mathutils import Vector, Matrix

import common
import marine_geo as G
import marine_mats as MM
import marine_fittings as F
from marine_geo import MB, T, R, sstep, clamp

COOLER_COLOR = (0.86, 0.86, 0.84)
BUCKET_COLOR = (0.95, 0.40, 0.07)
ROD_COLOR = (0.10, 0.10, 0.11)       # reel body paint
BUOY_A_COLORS = ((0.95, 0.33, 0.05), (0.88, 0.88, 0.85))   # lower, upper
BUOY_B_COLORS = ((0.95, 0.74, 0.08), (0.05, 0.20, 0.62))   # outer bands, middle band
BUOY_PAIRS = [((0.95, 0.33, 0.05), (0.88, 0.88, 0.85)), ((0.95, 0.74, 0.08), (0.05, 0.20, 0.62)),
              ((0.10, 0.55, 0.20), (0.92, 0.85, 0.10)), ((0.85, 0.08, 0.06), (0.88, 0.88, 0.85)),
              ((0.05, 0.25, 0.65), (0.95, 0.33, 0.05)), ((0.55, 0.15, 0.55), (0.92, 0.85, 0.10)),
              ((0.03, 0.03, 0.03), (0.95, 0.55, 0.05)), ((0.88, 0.88, 0.85), (0.10, 0.55, 0.20))]
BALL_BAND = (0.04, 0.22, 0.62)
TRAP = (0.80, 0.60, 0.40)


def _merge(parts):
    return F._merge(parts)


# ================================================================== cooler
def cooler(coll):
    tint = MM.lib('Plastic_Tint')
    rub = MM.lib('Rubber')
    chrome = MM.lib('Chrome')
    rope = MM.lib('Rope')
    mb = MB()
    mb.add(G.rbox((0, 0, 0.215), (0.90, 0.45, 0.39), 0.035, 3), tint)
    mb.add(G.rbox((0, 0, 0.412), (0.893, 0.443, 0.012), 0.03, 2), rub)
    mb.add(G.rbox((0, 0, 0.44), (0.91, 0.46, 0.06), 0.028, 3), tint)
    mb.add(G.rbox((0, 0, 0.47), (0.80, 0.35, 0.006), 0.02, 2), tint)
    for sx in (-1, 1):
        mb.add(G.rbox((sx * 0.25, -0.232, 0.415), (0.09, 0.012, 0.05), 0.004, 1), chrome)
        mb.add(G.rbox((sx * 0.25, 0.234, 0.385), (0.04, 0.012, 0.085), 0.005, 1), rub)
        mb.add(G.rbox((sx * 0.25, 0.238, 0.432), (0.075, 0.016, 0.022), 0.007, 2), rub)
        # rope handles with grips
        pts = [(sx * 0.455, -0.10, 0.33), (sx * 0.50, -0.06, 0.29), (sx * 0.51, 0.0, 0.285),
               (sx * 0.50, 0.06, 0.29), (sx * 0.455, 0.10, 0.33)]
        mb.add(G.tube(G.catmull(pts, 5), 0.0055, 8), rope)
        mb.add(G.cyl((sx * 0.508, -0.05, 0.288), (sx * 0.508, 0.05, 0.288), 0.014, 12), rub)
        for sy in (-1, 1):
            mb.add(G.cyl((sx * 0.448, sy * 0.10, 0.33), (sx * 0.46, sy * 0.10, 0.33), 0.012, 10), rub)
        mb.add(G.rbox((0, sx * 0.16, 0.006), (0.80, 0.04, 0.012), 0.004, 1), rub)
    mb.add(G.cyl((0.448, 0.13, 0.045), (0.47, 0.13, 0.045), 0.012, 10), rub)
    o = mb.build('Cooler', coll, smooth_angle=45, color=COOLER_COLOR)
    return o


# ================================================================== bucket
def bucket(coll):
    prof = [(0.0, 0.006), (0.118, 0.006), (0.122, 0.0), (0.131, 0.0), (0.133, 0.01), (0.145, 0.25),
            (0.146, 0.258), (0.152, 0.262), (0.152, 0.272), (0.147, 0.276), (0.149, 0.30), (0.155, 0.303),
            (0.155, 0.312), (0.150, 0.316), (0.152, 0.345), (0.162, 0.35), (0.164, 0.362), (0.160, 0.370),
            (0.152, 0.372), (0.146, 0.368), (0.140, 0.36), (0.127, 0.012), (0.0, 0.012)]
    mb = MB()
    tint = MM.lib('Plastic_Tint')
    mb.add(G.lathe(prof, 56), tint)
    for sy in (-1, 1):
        mb.add(G.rbox((0, sy * 0.158, 0.335), (0.04, 0.016, 0.04), 0.006, 1), tint)
    # wire handle, rotated about the ear axis so it lies over the side
    arc = [(0.0, 0.165 * math.cos(math.pi * k / 24), 0.335 + 0.17 * math.sin(math.pi * k / 24)) for k in range(25)]
    Mh = T(0, 0, 0.335) @ R('Y', 62) @ T(0, 0, -0.335)
    mb.add(G.tube(arc, 0.0028, 6), MM.lib('Metal_Galvanized'), M=Mh)
    mb.add(G.cyl((0, -0.055, 0.505), (0, 0.055, 0.505), 0.012, 10), MM.lib('Rubber'), M=Mh)
    return mb.build('Bucket', coll, smooth_angle=40, color=BUCKET_COLOR)


# ================================================================== fishing rod
GUIDES = [(0.95, 0.020), (1.22, 0.013), (1.45, 0.0095), (1.64, 0.0075), (1.80, 0.0063), (1.93, 0.0056), (2.03, 0.005)]


def blank_r(z):
    return 0.0068 + (0.0017 - 0.0068) * clamp((z - 0.62) / (2.10 - 0.62)) ** 0.9


def fishing_rod(coll):
    """Spinning rod 2.1 m, upright: butt at the origin, tip at +Z, reel and guides toward +Y."""
    gr, ck, ch, rb = MM.graphite(), MM.cork(), MM.lib('Chrome'), MM.lib('Rubber')
    paint, line = MM.lib('Metal_Painted'), MM.fishing_line()
    mb = MB()
    mb.add(G.lathe([(0.0, 0.0), (0.015, 0.0), (0.017, 0.006), (0.0168, 0.028), (0.0148, 0.034), (0.0, 0.034)], 20), rb)
    mb.add(G.lathe([(0.0145, 0.032), (0.0158, 0.12), (0.016, 0.22), (0.0135, 0.35), (0.0128, 0.36)], 20), ck)
    mb.add(G.lathe([(0.0130, 0.355), (0.0135, 0.365), (0.0135, 0.38), (0.0115, 0.385), (0.0115, 0.47),
                    (0.0135, 0.475), (0.0135, 0.49), (0.0125, 0.495)], 20), gr)
    mb.add(G.lathe([(0.0125, 0.49), (0.0122, 0.50), (0.0108, 0.61), (0.0090, 0.62), (0.0072, 0.625)], 20), ck)
    zs = [0.62 + (2.10 - 0.62) * k / 30 for k in range(31)]
    mb.add(G.lathe([(blank_r(z), z) for z in zs] + [(0.0, 2.101)], 12), gr)
    # hood rings
    for z in (0.375, 0.48):
        mb.add(G.lathe([(0.0118, z - 0.01), (0.0142, z - 0.009), (0.0142, z + 0.009), (0.0118, z + 0.01)], 20), ch)
    # guides: ring + two struts, ring plane horizontal (line runs along Z)
    ring_c = []
    for z, rr in GUIDES:
        br = blank_r(z)
        h = br + rr * 1.5 + 0.008
        ring_c.append((0.0, h, z))
        mb.add(G.torus(rr, max(rr * 0.12, 0.0009), 16, 5), ch, M=T(0, h, z))
        for dz in (-1, 1):
            mb.add(G.cyl((0, br, z + dz * (rr * 1.2 + 0.01)), (0, h - rr * 0.9, z + dz * 0.0015), 0.0011, 5), ch)
        mb.add(G.lathe([(br * 1.02, z - rr * 1.3 - 0.012), (br * 1.25, z - rr * 1.2 - 0.01), (br * 1.25, z + rr * 1.2 + 0.01),
                        (br * 1.02, z + rr * 1.3 + 0.012)], 10), gr)
    mb.add(G.torus(0.0025, 0.0006, 10, 4), ch, M=T(0, 0.0045, 2.098) @ R('X', 90))
    # spinning reel (below the rod = +Y)
    zr = 0.43
    mb.add(G.rbox((0, 0.0125, zr), (0.012, 0.004, 0.07), 0.002, 1), paint)
    mb.add(G.cyl((0, 0.014, zr + 0.005), (0, 0.064, zr - 0.012), 0.006, 10, r1=0.010), paint)
    mb.add(G.loft_z([(zr - 0.06, 0, 0.085, 0.012, 0.016), (zr - 0.04, 0, 0.085, 0.022, 0.030),
                     (zr - 0.005, 0, 0.085, 0.024, 0.032), (zr + 0.01, 0, 0.085, 0.02, 0.026)], 20), paint)
    rotor = G.lathe([(0.0, zr + 0.008), (0.018, zr + 0.008), (0.029, zr + 0.02), (0.031, zr + 0.04), (0.0275, zr + 0.042),
                     (0.0, zr + 0.042)], 24)
    mb.add(rotor, paint, M=T(0, 0.085, 0))
    spool = G.lathe([(0.0, zr + 0.04), (0.024, zr + 0.042), (0.0235, zr + 0.046), (0.0255, zr + 0.047),
                     (0.0255, zr + 0.071), (0.0235, zr + 0.072), (0.029, zr + 0.076), (0.029, zr + 0.079),
                     (0.012, zr + 0.082), (0.0, zr + 0.083)], 28)
    mb.add(spool, ch, M=T(0, 0.085, 0))
    mb.add(G.lathe([(0.0256, zr + 0.047), (0.0262, zr + 0.05), (0.0262, zr + 0.069), (0.0256, zr + 0.071)], 28),
           line, M=T(0, 0.085, 0))
    mb.add(G.torus(0.033, 0.0017, 24, 5, arc=math.radians(200)), ch, M=T(0, 0.085, zr + 0.06) @ R('Z', 100) @ R('X', 14))
    mb.add(G.cyl((0.022, 0.085, zr - 0.02), (0.06, 0.085, zr - 0.045), 0.0035, 8), paint)
    mb.add(G.cyl((0.06, 0.085, zr - 0.045), (0.088, 0.085, zr - 0.045), 0.0075, 12), rb)
    # line from spool through the guides to the tip
    lp = [(0.0, 0.085 + 0.026, zr + 0.06)] + ring_c + [(0, 0.0045, 2.098)]
    mb.add(G.tube(lp, 0.0003, 4), line)
    # jig hooked on the keeper above the fore grip
    jig = G.lathe([(0.0, 0.0), (0.0055, 0.006), (0.0065, 0.02), (0.0035, 0.04), (0.0, 0.045)], 10)
    mb.add(jig, MM.lib('Plastic_Tint'), M=T(0, 0.013, 0.66))
    return mb.build('FishingRod', coll, smooth_angle=50, color=ROD_COLOR)


# ================================================================== anchor
def chain_link_geo(L=0.045, W=0.026, r=0.004, n=16):
    a = (L - W) / 2
    R_ = W / 2 - r
    path = []
    for k in range(n):
        t = k / n
        ang = G.TAU * t
        # stadium: two semicircles joined by straights
        x = math.cos(ang) * R_
        z = math.sin(ang) * R_
        x += a if math.cos(ang) >= 0 else -a
        path.append((x, 0.0, z))
    return G.sweep(path, G.circle2d(r, 6), closed_path=True)


def chain_along(path_pts, L=0.045, W=0.026, r=0.004):
    pts = G.catmull(path_pts, 24)
    # resample at link pitch
    P = [Vector(p) for p in pts]
    pitch = L - 2 * r - 0.004
    out = [P[0]]
    acc = 0.0
    for a, b in zip(P[:-1], P[1:]):
        d = (b - a).length
        while acc + d >= pitch:
            t = (pitch - acc) / d
            a = a.lerp(b, t)
            out.append(a.copy())
            d = (b - a).length
            acc = 0.0
        acc += d
    geo = chain_link_geo(L, W, r)
    parts = []
    for i in range(len(out) - 1):
        c = (out[i] + out[i + 1]) / 2
        d = (out[i + 1] - out[i]).normalized()
        q = d.to_track_quat('X', 'Z')
        Mq = T(*c) @ q.to_matrix().to_4x4() @ R('X', 90 * (i % 2) + 8 * math.sin(i))
        parts.append((G.xform(geo[0], Mq), geo[1]))
    return _merge(parts), out


def fluke_geo(side):
    outline = [(-0.27, 0.035), (-0.27, 0.175), (-0.14, 0.172), (0.04, 0.125), (0.11, 0.085), (0.115, 0.06),
               (-0.06, 0.035)]
    th = 0.006
    top = [(x, side * y, 0.012 + th + 0.01 * sstep((x + 0.27) / 0.4) * (1 - abs(y - 0.1) * 6)) for x, y in outline]
    bot = [(x, y, z - th) for x, y, z in top]
    n = len(outline)
    v = top + bot
    f = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    for i in range(n):
        j = (i + 1) % n
        f.append((i, j, n + j, n + i))
    return v, f


def anchor(coll):
    galv = MM.lib('Metal_Galvanized')
    mb = MB()
    # shank (flat bar on edge), crown tube, stock, flukes
    mb.add(G.sweep([(-0.25, 0, 0.034), (0.42, 0, 0.022)], G.rrect2d(0.042, 0.011, 0.004, 2), up=(0, 0, 1),
                   fixed_up=True), galv)
    mb.add(G.cyl((-0.25, -0.19, 0.022), (-0.25, 0.19, 0.022), 0.018, 16), galv)
    mb.add(G.cyl((-0.272, -0.31, 0.012), (-0.272, 0.31, 0.012), 0.0095, 12), galv)
    for sy in (-1, 1):
        mb.add(G.lathe([(0.0, 0.0), (0.016, 0.0), (0.016, 0.01), (0.0, 0.012)], 12), galv,
               M=T(-0.272, sy * 0.31, 0.012) @ R('X', -90 * sy))
        mb.add(fluke_geo(sy), galv, smooth=False)
        # stiffening rib along the fluke inner edge
        mb.add(G.cyl((-0.26, sy * 0.04, 0.02), (0.10, sy * 0.065, 0.018), 0.006, 8), galv)
    # shackle + ring
    mb.add(G.torus(0.032, 0.0065, 24, 8), galv, M=T(0.455, 0, 0.034) @ R('X', 90))
    mb.add(G.torus(0.022, 0.006, 20, 8, arc=math.radians(200)), galv, M=T(0.50, 0, 0.012) @ R('Z', -100))
    mb.add(G.cyl((0.49, -0.025, 0.012), (0.49, 0.025, 0.012), 0.005, 8), galv)
    (cv, cf), _ = chain_along([(0.52, 0.0, 0.006), (0.70, 0.06, 0.006), (0.86, 0.22, 0.006), (0.80, 0.42, 0.006),
                                (0.62, 0.52, 0.006), (0.48, 0.66, 0.006), (0.55, 0.82, 0.006)], 0.042, 0.025, 0.0038)
    mb.add((cv, cf), galv)
    return mb.build('Anchor', coll, smooth_angle=40)


# ================================================================== mooring ball
def mooring_ball(coll):
    r, zc = 0.23, 0.06
    tint = MM.lib('Plastic_Tint')
    galv = MM.lib('Metal_Galvanized')
    rows = 28
    prof = [(r * math.sin(math.pi * k / rows), zc - r * math.cos(math.pi * k / rows)) for k in range(rows + 1)]
    prof[0] = (0.0, prof[0][1])
    prof[-1] = (0.0, prof[-1][1])
    # holes for the through-rod
    prof[0] = (0.018, prof[0][1])
    prof[-1] = (0.018, prof[-1][1])
    lo = [p for p in prof if p[1] <= zc - 0.045 + 1e-6]
    band = [p for p in prof if zc - 0.06 <= p[1] <= zc + 0.06]
    hi = [p for p in prof if p[1] >= zc + 0.045 - 1e-6]
    b = [(math.sqrt(max(r * r - (z - zc) ** 2, 0)) + 0.003, z) for z in (zc - 0.045, zc - 0.04, zc + 0.04, zc + 0.045)]
    mb = MB().add(G.lathe(prof, 40), tint)
    shell = mb.build('MooringBall_Shell', coll, smooth_angle=60, color=(0.88, 0.88, 0.86))
    mbb = MB().add(G.lathe([(b[0][0] - 0.003, b[0][1])] + b + [(b[-1][0] - 0.003, b[-1][1])], 40), tint)
    bandobj = mbb.build('MooringBall_Band', coll, smooth_angle=60, color=BALL_BAND)
    mbm = MB()
    mbm.add(G.cyl((0, 0, zc - 0.30), (0, 0, zc + r + 0.03), 0.012, 12), galv)
    mbm.add(G.lathe([(0.0, zc + r - 0.005), (0.05, zc + r - 0.005), (0.05, zc + r + 0.01), (0.0, zc + r + 0.012)], 20), galv)
    mbm.add(G.torus(0.055, 0.009, 28, 8), galv, M=T(0, 0, zc + r + 0.085) @ R('X', 90))
    mbm.add(G.torus(0.03, 0.008, 20, 8), galv, M=T(0, 0, zc - 0.33) @ R('X', 90))
    (cv, cf), _ = chain_along([(0, 0, zc - 0.36), (0.01, 0.0, zc - 0.6), (0.03, 0.01, zc - 0.9)], 0.05, 0.03, 0.005)
    mbm.add((cv, cf), galv)
    hw = mbm.build('MooringBall_Hardware', coll, smooth_angle=40)
    return [shell, bandobj, hw]


# ================================================================== buoys
def buoy_a_parts():
    """bullet buoy: body 0.35 m long, 0.15 m dia, on a 0.62 m stick; split at z=0.21."""
    zs = [0.05 + 0.35 * k / 30 for k in range(31)]

    def rad(z):
        t = (z - 0.05) / 0.35
        if t < 0.12:
            return 0.06 + 0.015 * math.sin(t / 0.12 * math.pi / 2)
        if t < 0.55:
            return 0.075
        s = (t - 0.55) / 0.45
        return 0.075 * math.sqrt(max(1 - s ** 2.2, 0.0)) + 0.006 * (1 - s)
    prof = [(0.014, 0.05)] + [(rad(z), z) for z in zs[1:]]
    prof[-1] = (0.014, 0.40)
    split = 0.21
    lo = [p for p in prof if p[1] <= split + 1e-6]
    hi = [p for p in prof if p[1] >= split - 1e-6]
    if lo[-1][1] < split:
        lo.append((rad(split), split))
        hi.insert(0, (rad(split), split))
    return G.lathe(lo, 28), G.lathe(hi, 28)


def buoy_b_parts():
    """egg/torpedo buoy 0.34 m long, 0.17 m dia, three bands."""
    n = 30
    prof = []
    for k in range(n + 1):
        t = k / n
        z = 0.34 * t
        rr = 0.085 * math.sin(math.pi * t) ** 0.62 * (1 - 0.12 * t)
        prof.append((max(rr, 0.011), z))
    s1, s2 = 0.15, 0.22
    a = [p for p in prof if p[1] <= s1 + 1e-6]
    b = [p for p in prof if s1 - 1e-6 <= p[1] <= s2 + 1e-6]
    c = [p for p in prof if p[1] >= s2 - 1e-6]
    return G.lathe(a, 28), G.lathe(b, 28), G.lathe(c, 28)


def buoy_a(coll, name='BuoyA', colors=BUOY_A_COLORS, M=None, src=None):
    if src is not None:
        out = []
        for o in src:
            c = colors[0] if o.name.endswith('Lower') else colors[1] if o.name.endswith('Upper') else None
            out.append(G.instance(o, f'{name}_{o.name.split("_")[-1]}', coll, M or Matrix(), color=c))
        return out
    paint = MM.buoy_paint()
    lo, hi = buoy_a_parts()
    o1 = MB().add(lo, paint).build(f'{name}_Lower', coll, smooth_angle=60, color=colors[0])
    o2 = MB().add(hi, paint).build(f'{name}_Upper', coll, smooth_angle=60, color=colors[1])
    mb = MB()
    mb.add(G.cyl((0, 0, 0.0), (0, 0, 0.62), 0.011, 10), MM.lib('Wood_Dock'))
    mb.add(G.torus(0.025, 0.005, 16, 6), MM.lib('Rope'), M=T(0.0, 0.0, 0.035) @ R('X', 90) @ T(0, 0.012, 0))
    mb.add(G.torus(0.014, 0.006, 12, 6), MM.lib('Rope'), M=T(0, 0, 0.012))
    o3 = mb.build(f'{name}_Stick', coll, smooth_angle=50)
    for o in (o1, o2, o3):
        if M is not None:
            o.matrix_world = M
    return [o1, o2, o3]


def buoy_b(coll, name='BuoyB', colors=BUOY_B_COLORS, M=None, src=None):
    if src is not None:
        out = []
        for o in src:
            nm = o.name.split('_')[-1]
            c = colors[0] if nm in ('Bot', 'Top') else colors[1] if nm == 'Mid' else None
            out.append(G.instance(o, f'{name}_{nm}', coll, M or Matrix(), color=c))
        return out
    paint = MM.buoy_paint()
    a, b, c = buoy_b_parts()
    o1 = MB().add(a, paint).build(f'{name}_Bot', coll, smooth_angle=60, color=colors[0])
    o2 = MB().add(b, paint).build(f'{name}_Mid', coll, smooth_angle=60, color=colors[1])
    o3 = MB().add(c, paint).build(f'{name}_Top', coll, smooth_angle=60, color=colors[0])
    rope = MM.lib('Rope')
    mb = MB()
    loop = [(0, 0, 0.33)] + [(0.045 * math.sin(math.pi * k / 10), 0.0, 0.34 + 0.09 * math.sin(math.pi * k / 20) ** 0.8)
                             for k in range(1, 10)] + [(0, 0, 0.33)]
    mb.add(G.tube(G.catmull([(0, 0, 0.30), (0.012, 0, 0.36), (0.04, 0, 0.42), (0.0, 0, 0.455), (-0.04, 0, 0.42),
                             (-0.012, 0, 0.36), (0, 0, 0.30)], 5), 0.006, 8), rope)
    mb.add(G.lathe([(0.0, -0.012), (0.014, -0.01), (0.016, 0.0), (0.012, 0.012), (0.0, 0.014)], 10), rope)
    mb.add(F.frayed_end((0, 0, -0.01), (0.2, 0, -1), 0.006, 3, 0.03, seed=5), rope)
    o4 = mb.build(f'{name}_Rope', coll, smooth_angle=60)
    for o in (o1, o2, o3, o4):
        if M is not None:
            o.matrix_world = M
    return [o1, o2, o3, o4]


def buoy_cluster(coll, srcA, srcB, seed):
    """8-10 buoys hanging from a rope strung between two wall nails. Wall plane y=0, buoys toward +Y.
    Origin: centre of the base of the bounding box on the wall plane."""
    rnd = G.rng(seed)
    rope = MM.lib('Rope')
    galv = MM.lib('Metal_Galvanized')
    mb = MB()
    nailL, nailR = Vector((-0.62, 0.0, 1.32)), Vector((0.62, 0.0, 1.32))
    for n in (nailL, nailR):
        mb.add(G.cyl(n, n + Vector((0, 0.05, 0)), 0.004, 8), galv)
        mb.add(G.cyl(n + Vector((0, 0.05, 0)), n + Vector((0, 0.054, 0)), 0.008, 10), galv)
    main = G.catenary(nailL + Vector((0, 0.035, 0)), nailR + Vector((0, 0.035, 0)), 0.10, 24)
    mb.add(G.tube(main, 0.006, 8), rope)
    objs = []
    slots = [(-0.50, 'A', 0.30), (-0.30, 'B', 0.12), (-0.12, 'A', 0.50), (0.06, 'B', 0.18), (0.24, 'A', 0.36),
             (0.44, 'B', 0.10), (-0.40, 'B', 0.62), (0.15, 'B', 0.68), (0.50, 'A', 0.70)]
    for i, (x, kind, drop) in enumerate(slots):
        t = (x - nailL.x) / (nailR.x - nailL.x)
        top = Vector((x, 0.035, nailL.z - 0.10 * 4 * t * (1 - t)))
        length = 0.62 if kind == 'A' else 0.455
        rad = 0.075 if kind == 'A' else 0.085
        hang = top - Vector((0, 0, drop))
        tilt = rnd.uniform(-6, 6)
        yb = rad + 0.004 + rnd.uniform(0, 0.03)
        # buoy hangs from its top end; the top sits at `hang`
        Mb = T(x + rnd.uniform(-0.02, 0.02), yb, hang.z - length) @ R('Z', rnd.uniform(0, 360)) @ R('Y', tilt)
        cols = BUOY_PAIRS[i % len(BUOY_PAIRS)]
        if kind == 'A':
            objs += buoy_a(coll, f'Cluster_Buoy{i}', cols, Mb, src=srcA)
        else:
            objs += buoy_b(coll, f'Cluster_Buoy{i}', cols, Mb, src=srcB)
        tp = Mb @ Vector((0, 0, length - 0.01))
        mb.add(G.tube(G.catmull([tuple(top), tuple(top.lerp(tp, 0.5) + Vector((0, 0.01, 0))), tuple(tp)], 4), 0.005, 6), rope)
        mb.add(G.torus(0.012, 0.005, 10, 5), rope, M=T(*top) @ R('Y', 90))
    lowest = min(min((o.matrix_world @ Vector(c)).z for c in o.bound_box) for o in objs)
    objs.append(mb.build('Cluster_Ropes', coll, smooth_angle=60))
    for o in coll.objects:
        o.matrix_world = T(0, 0, -lowest) @ o.matrix_world
    return objs


# ================================================================== lobster trap
def trap(coll, seed):
    """Florida wood-slat spiny-lobster trap 0.8 x 0.6 x 0.4 m (x, y, z)."""
    rnd = G.rng(seed)
    lath = MM.trap_lath()
    L, W, H = TRAP
    sw, st = 0.038, 0.010
    mb = MB()

    def slat(c, s, rz=0.0, ry=0.0, rx=0.0):
        g = G.box((0, 0, 0), s)
        M = T(*c) @ R('Z', rz) @ R('Y', ry) @ R('X', rx)
        mb.add(g, lath, smooth=False, M=M)

    j = lambda a: rnd.uniform(-a, a)
    # corner posts & top/bottom runners (frame)
    for sx in (-1, 1):
        for sy in (-1, 1):
            slat((sx * (L / 2 - 0.025), sy * (W / 2 - 0.025), H / 2), (0.032, 0.032, H - 0.02))
        for z in (0.016, H - 0.016):
            slat((sx * (L / 2 - 0.025), 0, z), (0.032, W - 0.02, 0.022))
    for sy in (-1, 1):
        for z in (0.016, H - 0.016):
            slat((0, sy * (W / 2 - 0.025), z), (L - 0.02, 0.032, 0.022))
    # long sides (y faces): horizontal slats along x
    for sy in (-1, 1):
        n = 5
        for k in range(n):
            z = 0.04 + k * (H - 0.08) / (n - 1)
            if rnd.random() < 0.06:
                continue
            slat((j(0.006), sy * (W / 2 - 0.004), z + j(0.004)), (L + j(0.01), st, sw + j(0.003)), rx=j(1.0), rz=j(0.6))
    # ends (x faces): horizontal slats along y
    for sx in (-1, 1):
        for k in range(5):
            z = 0.04 + k * (H - 0.08) / 4
            slat((sx * (L / 2 - 0.004), j(0.005), z + j(0.004)), (st, W + j(0.008), sw + j(0.003)), ry=j(1.0))
    # bottom slats across y
    for k in range(11):
        x = -L / 2 + 0.04 + k * (L - 0.08) / 10
        slat((x + j(0.004), 0, 0.005), (sw, W, st), rz=j(0.8))
    # top slats along x with the entrance throat opening in the middle
    hole_x, hole_y = 0.22, 0.17
    ys = [-W / 2 + 0.035 + k * (W - 0.07) / 7 for k in range(8)]
    for y in ys:
        if abs(y) < hole_y / 2 + 0.01:
            for sx in (-1, 1):
                ln = L / 2 - hole_x / 2
                slat((sx * (hole_x / 2 + ln / 2), y + j(0.003), H - 0.004), (ln, sw, st), rz=j(0.6))
        else:
            slat((j(0.005), y + j(0.003), H - 0.004), (L + j(0.01), sw, st), rz=j(0.6), rx=j(1.5))
    for sx in (-1, 1):
        slat((sx * (hole_x / 2 + 0.012), 0, H + 0.005), (0.024, hole_y + 0.05, 0.012))
    o = mb.build('LobsterTrap_Wood', coll, smooth_angle=None)
    # concrete ballast slab + mesh funnel
    mb2 = MB()
    v, f = G.rbox((0, 0, 0.012 + 0.025), (L - 0.07, W - 0.07, 0.05), 0.012, 2)
    v = [(x + 0.004 * math.sin(y * 40 + x * 13), y, z + (0.004 * math.sin(x * 30) if z > 0.05 else 0)) for x, y, z in v]
    mb2.add((v, f), MM.lib('Concrete_Old'))
    slab = mb2.build('LobsterTrap_Ballast', coll, smooth_angle=50)
    net = MM.netting()
    rings = []
    for k, (hx, hy, z) in enumerate(((hole_x / 2, hole_y / 2, H - 0.004), (0.085, 0.06, H - 0.10), (0.06, 0.05, H - 0.17))):
        rings.append(G.se_ring_z(z, 0, 0, hx, hy, 8.0, 24))
    v, f = G.loft(rings, True, False, False)
    mb3 = MB().add((v, f), net)
    mb3.add(G.tube(rings[-1] + [rings[-1][0]], 0.004, 5), MM.lib('Plastic_Tint'))
    funnel = mb3.build('LobsterTrap_Funnel', coll, smooth_angle=60, recalc=False, color=(0.05, 0.06, 0.05))
    return [o, slab, funnel]


# ================================================================== build entry points
def build_props(seed):
    made = {}
    made['cooler'] = cooler(common.new_collection('AST_Cooler'))
    bucket(common.new_collection('AST_Bucket'))
    made['rod'] = fishing_rod(common.new_collection('AST_FishingRod'))
    anchor(common.new_collection('AST_Anchor'))
    mooring_ball(common.new_collection('AST_MooringBall'))
    made['buoyA'] = buoy_a(common.new_collection('AST_Buoy_A'))
    made['buoyB'] = buoy_b(common.new_collection('AST_Buoy_B'))
    buoy_cluster(common.new_collection('AST_BuoyCluster'), made['buoyA'], made['buoyB'], seed + 1)
    return made


def build_traps(seed, made):
    import marine_traps
    marine_traps.build(seed, made, trap)


def build_markers(seed):
    import marine_markers
    marine_markers.build(seed)


def build_pelican(seed):
    import marine_pelican
    marine_pelican.build(seed)
