"""AST_Skiff: Keys flats skiff, 5.3 x 1.9 m, origin amidships on the waterline, bow +X."""
import math
from mathutils import Vector

import marine_geo as G
import marine_mats as MM
import marine_fittings as F
from marine_geo import MB, T, R, sstep, clamp
from marine_hull import Hull

SEAFOAM = (0.60, 0.80, 0.73)
MOTOR_COLOR = (0.045, 0.047, 0.05)
POLE_COLOR = (0.72, 0.74, 0.73)
CUSHION_COLOR = (0.86, 0.85, 0.80)
REG = "FL 4471 HK"
B = 0.92


def beam(u):
    if u < 0.45:
        return B * (0.955 + 0.045 * sstep(u / 0.4))
    v = (u - 0.45) / 0.55
    return B * max(0.0, 1 - v ** 2.1) ** 0.6


def sheer(u):
    w = clamp((u - 0.3) / 0.7)
    z = 0.365 + 0.20 * w ** 2.0
    if u < 0.3:
        z += 0.012 * (1 - u / 0.3) ** 2
    return z


def keel(u):
    z = -0.16 - 0.03 * sstep(u / 0.4)
    if u > 0.55:
        z += 0.31 * sstep((u - 0.55) / 0.45) ** 1.3
    return z


def deck(u):
    if u < 0.16:
        return sheer(u) - 0.03
    if u < 0.58:
        return 0.10
    return min(sheer(u) - 0.03, 0.40 + 0.08 * (u - 0.58) / 0.42)


def make_hull():
    return Hull(L=5.30, x_t=-2.62, beam=beam, sheer=sheer, keel=keel,
                chine_frac=lambda u: 0.86 - 0.05 * u - 0.25 * sstep((u - 0.55) / 0.45),
                deadrise=lambda u: 10 + 4 * sstep(u / 0.5) + 24 * sstep((u - 0.5) / 0.5),
                flare=lambda u: 1.0 + 1.2 * sstep((u - 0.5) / 0.5),
                deck=deck, rake=0.45, rake_u0=0.5, t_rake_deg=12, u_tr=0.03, chine_w=0.035,
                cap_w=0.10, rr=0.02, camber=0.012, n_bot=12, n_top=10, n_deck=10,
                steps=(0.16, 0.58), conv=0.015)


def build(coll, cooler_obj=None):
    H = make_hull()
    gel = MM.gelcoat_tint()
    white = MM.gelcoat_clean()
    ns = MM.nonskid()
    chrome = MM.lib('Chrome')
    alu = MM.aluminium()
    rub = MM.lib('Rubber')
    rope = MM.lib('Rope')
    objs = []

    # ---------------- hull + decks
    v, f, t = H.geo(140)
    mb = MB().add_tagged(v, f, t, {'hull': gel, 'cap': white, 'deck': ns, 'bulkhead': white, 'transom': gel},
                         flat_tags=('transom',))
    objs.append(mb.build('Skiff_Hull', coll, smooth_angle=32, merge=1e-5, color=SEAFOAM))

    # ---------------- rub rail (vinyl D-section with stainless insert)
    pa = H.sheer_path(-1, inset=-0.004, dz=-0.016, n=70)
    pb = H.sheer_path(+1, inset=-0.004, dz=-0.016, n=70)
    path = pa + pb[::-1][1:]
    mbr = MB()
    mbr.add(G.sweep(path, G.rrect2d(0.034, 0.030, 0.012, 3), up=(0, 0, 1), fixed_up=True), MM.lib('Plastic_Tint'))
    mbr.add(G.tube(F.offset_h(path, 0.015), 0.0045, 6, up=(0, 0, 1), fixed_up=True), chrome)
    objs.append(mbr.build('Skiff_RubRail', coll, smooth_angle=60, color=(0.85, 0.85, 0.83)))

    # ---------------- registration numbers
    mbt = MB()
    for side in (-1, 1):
        mbt.add(F.hull_text(H, REG, 1.62, 0.335, 0.105, side), MM.lettering(), smooth=False)
    objs.append(mbt.build('Skiff_Registration', coll, smooth_angle=None, recalc=False))

    # ---------------- hatches (lids + gaskets)
    mbh = MB()
    for (hx, hy, sx, sy) in ((1.45, 0.0, 0.70, 0.62), (-2.18, 0.38, 0.42, 0.50), (-2.18, -0.38, 0.42, 0.50),
                             (0.55, 0.0, 0.55, 0.45)):
        u = H.u_of_x(hx)
        zd = H.deck(u) + H.camber * (1 - (hy / max(H.deck_at(hx)[0], 0.1)) ** 2)
        mbh.add(G.rbox((hx, hy, zd + 0.001), (sx + 0.03, sy + 0.03, 0.004), 0.015, 2), rub)
        mbh.add(G.rbox((hx, hy, zd + 0.006), (sx, sy, 0.012), 0.02, 2), ns)
        mbh.add(G.cyl((hx + sx / 2 - 0.06, hy, zd + 0.011), (hx + sx / 2 - 0.06, hy, zd + 0.0135), 0.022, 16), chrome)
    objs.append(mbh.build('Skiff_Hatches', coll, smooth_angle=50))

    # ---------------- console
    xc = -0.35
    z0 = H.deck_at(xc)[1] + H.camber - 0.004
    hx, hy = 0.25, 0.29
    ztop = lambda x, y: z0 + 0.78 + 0.20 * (x - xc) / (2 * hx)
    mbc = MB()
    rings = [(z0, xc, 0, hx + 0.01, hy + 0.01, 6), (z0 + 0.04, xc, 0, hx, hy, 6), (z0 + 0.5, xc, 0, hx - 0.008, hy - 0.008, 6),
             (0, xc, 0, hx - 0.01, hy - 0.01, 6, lambda x, y: ztop(x, y) - 0.025),
             (0, xc, 0, hx - 0.025, hy - 0.025, 6, ztop)]
    mbc.add(G.loft_z(rings, n=48), white)
    # dash: chartplotter / fish finder, compass, key switch
    dash_n = Vector((-0.20, 0, 2 * hx)).normalized()
    pdash = Vector((xc - 0.02, 0.0, ztop(xc - 0.02, 0)))
    Md = G.look_m(pdash, dash_n)
    mbc.add(G.rbox((0, 0, 0.035), (0.24, 0.16, 0.07), 0.01, 2), MM.lib('Plastic_Tint'), M=Md)
    mbc.add(G.rbox((0, 0, 0.0705), (0.20, 0.12, 0.002), 0.004, 1), MM.screen(), M=Md)
    mbc.add(G.lathe([(0.0, 0), (0.045, 0), (0.045, 0.012), (0.04, 0.03), (0.022, 0.045), (0, 0.05)], 20),
            MM.lib('Glass_Window'), M=G.look_m(pdash + Vector((0.16, 0.0, 0.03)), (0, 0, 1)))
    # wheel on the aft face
    axis = Vector((-math.cos(math.radians(25)), 0, math.sin(math.radians(25))))
    pw = Vector((xc - hx - 0.11, 0.0, z0 + 0.62))
    Mw = G.look_m(pw, axis)
    wg = F.wheel_geo(0.165, 3)
    mbc.add(wg['Rubber'], rub, M=Mw)
    mbc.add(wg['Chrome'], chrome, M=Mw)
    mbc.add(G.cyl(pw - axis * 0.07, pw - axis * 0.16, 0.022, 14), chrome)
    # grab rail over the console top
    zt = z0 + 0.78
    gp = [(xc - 0.06, 0.315, zt - 0.12), (xc - 0.06, 0.33, zt + 0.02), (xc + 0.06, 0.335, zt + 0.12),
          (xc + 0.24, 0.27, zt + 0.17), (xc + 0.31, 0.12, zt + 0.19), (xc + 0.32, 0.0, zt + 0.195),
          (xc + 0.31, -0.12, zt + 0.19), (xc + 0.24, -0.27, zt + 0.17), (xc + 0.06, -0.335, zt + 0.12),
          (xc - 0.06, -0.33, zt + 0.02), (xc - 0.06, -0.315, zt - 0.12)]
    mbc.add(G.tube(G.catmull(gp, 6), 0.0125, 12), chrome)
    for p in (gp[0], gp[-1]):
        mbc.add(G.cyl((p[0], p[1] * 0.93, p[2]), (p[0], p[1] * 1.02, p[2]), 0.02, 12), chrome)
    # throttle (side mount, starboard)
    mbc.add(G.rbox((xc - 0.10, -hy - 0.035, z0 + 0.62), (0.15, 0.07, 0.16), 0.02, 2), MM.lib('Plastic_Tint'))
    lever = G.bezier((xc - 0.10, -hy - 0.075, z0 + 0.63), (xc - 0.10, -hy - 0.09, z0 + 0.72),
                     (xc - 0.04, -hy - 0.09, z0 + 0.80), (xc - 0.01, -hy - 0.09, z0 + 0.84), 8)
    mbc.add(G.tube(lever, 0.009, 10), chrome)
    mbc.add(G.rbox((xc - 0.01, -hy - 0.09, z0 + 0.85), (0.04, 0.09, 0.035), 0.014, 2), MM.lib('Plastic_Tint'),)
    objs.append(mbc.build('Skiff_Console', coll, smooth_angle=40, color=(0.03, 0.03, 0.035)))

    # ---------------- cooler seat (shared AST_Cooler mesh) + cushion
    xs = xc + hx + 0.30
    if cooler_obj is not None:
        objs.append(G.instance(cooler_obj, 'Skiff_CoolerSeat', coll, T(xs, 0, z0) @ R('Z', 90)))
    mbs = MB()
    mbs.add(G.rbox((xs, 0, z0 + 0.475 + 0.035), (0.40, 0.82, 0.07), 0.03, 3), MM.vinyl_tint())
    objs.append(mbs.build('Skiff_SeatCushion', coll, smooth_angle=50, color=CUSHION_COLOR))

    # ---------------- outboard
    zs0 = sheer(0.0)
    x_tt = H.xmap(0.0, 0.0, zs0)
    objs.append(F.outboard('Skiff_Outboard', coll, T(x_tt, 0, zs0), 1.0, MOTOR_COLOR))

    # ---------------- poling platform (welded aluminium tube)
    za = H.deck(0.05)
    zp = za + 1.0
    mbp = MB()
    top = [(-2.70, 0.30), (-2.16, 0.30), (-2.16, -0.30), (-2.70, -0.30)]
    frame = []
    for i in range(4):
        a, b = Vector(top[i]), Vector(top[(i + 1) % 4])
        for k in range(8):
            p = a.lerp(b, k / 8)
            frame.append((p.x, p.y, zp))
    mbp.add(G.tube(G.catmull(frame, 2, closed=True), 0.019, 10, closed=True), alu)
    mbp.add(G.rbox((-2.43, 0, zp + 0.025), (0.58, 0.64, 0.03), 0.012, 2), ns)
    legs = [((-2.33, 0.60, za), (-2.66, 0.29, zp - 0.01)), ((-2.33, -0.60, za), (-2.66, -0.29, zp - 0.01)),
            ((-1.86, 0.52, za), (-2.20, 0.29, zp - 0.01)), ((-1.86, -0.52, za), (-2.20, -0.29, zp - 0.01))]
    for a, b in legs:
        mbp.add(G.cyl(a, b, 0.019, 12), alu)
        mbp.add(G.rbox((a[0], a[1], a[2] + 0.004), (0.10, 0.08, 0.008), 0.003, 1), alu)
    for sy in (1, -1):
        # side braces
        a = Vector(legs[0 if sy > 0 else 1][0]).lerp(Vector(legs[0 if sy > 0 else 1][1]), 0.5)
        b = Vector(legs[2 if sy > 0 else 3][0]).lerp(Vector(legs[2 if sy > 0 else 3][1]), 0.5)
        mbp.add(G.cyl(a, b, 0.014, 10), alu)
    # step rung between the front legs
    a = Vector(legs[2][0]).lerp(Vector(legs[2][1]), 0.42)
    b = Vector(legs[3][0]).lerp(Vector(legs[3][1]), 0.42)
    mbp.add(G.cyl(a, b, 0.019, 12), alu)
    mbp.add(G.rbox(tuple((a + b) / 2 + Vector((0, 0, 0.02))), (0.09, (a - b).length - 0.06, 0.012), 0.004, 1), ns)
    objs.append(mbp.build('Skiff_PolingPlatform', coll, smooth_angle=45))

    # ---------------- push pole in gunwale clips (starboard)
    yp = -(B - 0.035)
    x1, x2 = -1.5, 0.3
    z1 = sheer(H.u_of_x(x1)) + 0.024
    z2 = sheer(H.u_of_x(x2)) + 0.024
    p1, p2 = Vector((x1, yp, z1)), Vector((x2, yp, z2))
    d = (p2 - p1).normalized()
    pa_, pb_ = p1 - d * 1.45, p1 + d * 3.95
    mbq = MB()
    mbq.add(G.cyl(pa_, pb_, 0.019, 14, caps=True), MM.lib('Plastic_Tint'))
    mbq.add(G.cyl(pb_, pb_ + d * 0.10, 0.019, 14, r1=0.004), MM.lib('Plastic_Tint'))
    # duckbill foot
    for sy in (-1, 1):
        mbq.add(G.rbox(tuple(pa_ - d * 0.07 + Vector((0, 0, sy * 0.025))), (0.16, 0.012, 0.03), 0.006, 1), rub)
    mbq.add(G.cyl(pa_, pa_ - d * 0.03, 0.024, 12), rub)
    objs.append(mbq.build('Skiff_PushPole', coll, smooth_angle=50, color=POLE_COLOR))
    mbk = MB()
    for p in (p1, p2):
        mbk.add(G.torus(0.024, 0.005, 16, 6, arc=math.radians(230)), rub,
                M=T(p.x, p.y, p.z) @ R('Y', 90) @ R('Z', 155))
        mbk.add(G.rbox((p.x, p.y, p.z - 0.024), (0.05, 0.03, 0.008), 0.003, 1), rub)
    objs.append(mbk.build('Skiff_PoleClips', coll, smooth_angle=50))

    # ---------------- cleats (shared mesh)
    cmb = MB().add(F.cleat_geo(0.15), chrome)
    cleat = cmb.build('Skiff_Cleat_Bow', coll, smooth_angle=50)
    xb = 2.22
    cleat.matrix_world = T(xb, 0, H.deck(H.u_of_x(xb)) + H.camber)
    objs.append(cleat)
    for name, x, y, z in (('Skiff_Cleat_SternP', -2.40, 0.58, za), ('Skiff_Cleat_SternS', -2.40, -0.58, za),
                          ('Skiff_Cleat_MidP', -0.6, B - 0.05, sheer(H.u_of_x(-0.6))),
                          ('Skiff_Cleat_MidS', -0.6, -(B - 0.05), sheer(H.u_of_x(-0.6)))):
        objs.append(G.instance(cleat, name, coll, T(x, y, z)))

    # ---------------- bow line: from the bow cleat into a loose coil on the casting deck
    zdk = H.deck(H.u_of_x(1.75)) + H.camber
    r_rope = 0.0065
    lead = [(xb + 0.06, 0.0, zdk + 0.035), (xb + 0.02, 0.02, zdk + 0.04), (xb - 0.05, 0.05, zdk + 0.02),
            (xb - 0.15, 0.09, zdk + r_rope), (1.95, 0.18, zdk + r_rope)]
    coil = F.coil_path((1.78, 0.22, zdk), 0.15, 3.3, r_rope, seed=4, start_angle=0.3)
    tail_s = Vector(coil[-1])
    tail = [tuple(tail_s + Vector((-0.06 * k, -0.05 * k + 0.01 * math.sin(k), 0))) for k in range(1, 5)]
    path = G.catmull(lead, 6) + coil[1:] + tail
    mbl = MB()
    mbl.add(G.tube(path, r_rope, 8), rope)
    tdir = Vector(path[-1]) - Vector(path[-2])
    mbl.add(F.frayed_end(path[-1], tdir, r_rope, 3, 0.04, seed=7), rope)
    objs.append(mbl.build('Skiff_BowLine', coll, smooth_angle=60))
    return objs, H
