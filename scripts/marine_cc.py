"""AST_CenterConsole: offshore centre-console fishing boat, 7.6 x 2.6 m deep-V hull,
origin amidships on the waterline, bow +X. Twin outboards on an integrated transom bracket."""
import math
from mathutils import Vector

import marine_geo as G
import marine_mats as MM
import marine_fittings as F
from marine_geo import MB, T, R, sstep, clamp
from marine_hull import Hull, paint_post

MOTOR_COLOR = (0.86, 0.86, 0.84)
CANVAS_COLOR = (0.06, 0.13, 0.26)
CUSHION_COLOR = (0.86, 0.85, 0.80)
FENDER_COLOR = (0.88, 0.88, 0.86)
NAME = "HALCYON RUN"
HOME = "LITTLE HERON KEY FL"
REG = "FL 2093 RT"
B = 1.27
Z_BOTTOM_PAINT = 0.06
Z_BOOT = 0.13


def beam(u):
    if u < 0.42:
        return B * (0.945 + 0.055 * sstep(u / 0.4))
    v = (u - 0.42) / 0.58
    return B * max(0.0, 1 - v ** 2.2) ** 0.58


def sheer(u):
    w = clamp((u - 0.28) / 0.72)
    z = 0.80 + 0.40 * w ** 1.9
    if u < 0.28:
        z += 0.015 * (1 - u / 0.28) ** 2
    return z


def keel(u):
    z = -0.40 - 0.04 * sstep(u / 0.45)
    if u > 0.45:
        z += 0.69 * sstep((u - 0.45) / 0.55) ** 1.35
    return z


def deck(u):
    if u < 0.055:
        return 0.62
    if u < 0.73:
        return 0.30
    return min(sheer(u) - 0.35, 0.58)


def make_hull():
    return Hull(L=7.60, x_t=-3.75, beam=beam, sheer=sheer, keel=keel,
                chine_frac=lambda u: 0.90 - 0.05 * u - 0.25 * sstep((u - 0.5) / 0.5),
                deadrise=lambda u: 21 + 4 * sstep(u / 0.5) + 25 * sstep((u - 0.45) / 0.55),
                flare=lambda u: 1.0 + 1.8 * sstep((u - 0.4) / 0.6),
                deck=deck, rake=1.2, rake_u0=0.45, t_rake_deg=12, u_tr=0.05, chine_w=0.06,
                cap_w=0.15, rr=0.03, camber=0.015, n_bot=14, n_top=12, n_deck=12,
                strakes=(0.33, 0.66), strake_w=0.025, conv=0.01, steps=(0.055, 0.73))


def build(coll, rod_obj=None):
    H = make_hull()
    white = MM.lib('Fiberglass_White')
    ns = MM.nonskid()
    bp = MM.bottom_paint()
    boot = MM.boot_stripe()
    chrome = MM.lib('Chrome')
    alu = MM.aluminium()
    rub = MM.lib('Rubber')
    rope = MM.lib('Rope')
    vin = MM.vinyl_tint()
    glass = MM.lib('Glass_Window')
    objs = []
    zs = lambda x: sheer(H.u_of_x(x))

    # ---------------- hull: white topsides, navy boot stripe, antifouling below z=0.06
    v, f, t = H.geo(150)
    mb = MB()
    i_w, i_bp, i_boot = mb._mi(white), mb._mi(bp), mb._mi(boot)
    mb.add_tagged(v, f, t, {'hull': white, 'cap': MM.gelcoat_clean(), 'deck': ns, 'bulkhead': MM.gelcoat_clean(), 'transom': white},
                  flat_tags=('transom',))
    post = paint_post((Z_BOTTOM_PAINT, Z_BOOT), i_w,
                      lambda z: i_bp if z < Z_BOTTOM_PAINT else i_boot if z < Z_BOOT else i_w)
    objs.append(mb.build('CC_Hull', coll, smooth_angle=30, merge=1e-5, post=post))

    # ---------------- rub rail
    pa = H.sheer_path(-1, inset=-0.006, dz=-0.028, n=80)
    pb = H.sheer_path(+1, inset=-0.006, dz=-0.028, n=80)
    path = pa + pb[::-1][1:]
    mbr = MB()
    mbr.add(G.sweep(path, G.rrect2d(0.05, 0.04, 0.016, 3), up=(0, 0, 1), fixed_up=True), MM.lib('Plastic_Tint'))
    mbr.add(G.tube(F.offset_h(path, 0.02), 0.006, 6, up=(0, 0, 1), fixed_up=True), chrome)
    objs.append(mbr.build('CC_RubRail', coll, smooth_angle=60, color=(0.82, 0.82, 0.80)))

    # ---------------- lettering
    mbt = MB()
    for side in (-1, 1):
        mbt.add(F.hull_text(H, REG, 2.35, 0.86, 0.13, side), MM.lettering(), smooth=False)
    mbt.add(F.transom_text(H, NAME, 0.0, 0.64, 0.15), MM.lettering(), smooth=False)
    mbt.add(F.transom_text(H, HOME, 0.0, 0.50, 0.06), MM.lettering(), smooth=False)
    objs.append(mbt.build('CC_Lettering', coll, smooth_angle=None, recalc=False))

    # ---------------- transom engine bracket with swim platform + ladder
    xt = H.x_t
    zk0 = H.zk0
    tr = math.tan(H.t_rake)
    xin = lambda z: xt + (z - zk0) * tr + 0.06
    prof = [(xin(0.40), 0.40), (xt - 0.64, 0.40), (xt - 0.64, 0.02), (xt - 0.30, -0.20), (xin(-0.20), -0.20)]
    hw = 0.78
    ring_a = [(x, -hw, z) for x, z in prof]
    ring_b = [(x, hw, z) for x, z in prof]
    n = len(prof)
    vb = ring_a + ring_b
    fb = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    bev = G.bm_geo(_bevel(vb, fb, 0.03))
    mbk = MB()
    i_bw, i_bbp = mbk._mi(white), mbk._mi(bp)
    mbk.add(bev, white, smooth=False)
    mbk.add(G.rbox(((xin(0.4) + xt - 0.64) / 2 - 0.02, 0, 0.405), (abs(xt - 0.64 - xin(0.4)) - 0.08, 2 * hw - 0.08, 0.012),
                   0.02, 2), ns)
    # folding swim ladder (stowed on the platform)
    lx = xt - 0.38
    for sy in (-0.17, 0.17):
        mbk.add(G.cyl((lx + 0.22, sy, 0.43), (lx - 0.22, sy, 0.43), 0.012, 10), chrome)
    for k in range(4):
        x = lx - 0.18 + k * 0.12
        mbk.add(G.cyl((x, -0.17, 0.43), (x, 0.17, 0.43), 0.011, 10), chrome)
    post_b = paint_post((Z_BOTTOM_PAINT,), i_bw, lambda z: i_bbp if z < Z_BOTTOM_PAINT else i_bw)
    objs.append(mbk.build('CC_EngineBracket', coll, smooth_angle=35, post=post_b))

    # ---------------- twin outboards (1.25 x the 90 hp generic = ~250 hp class)
    for k, sy in enumerate((-0.38, 0.38)):
        objs.append(F.outboard(f'CC_Outboard_{"S" if sy < 0 else "P"}', coll, T(xt - 0.64, sy, 0.40), 1.25, MOTOR_COLOR))

    # ---------------- console
    xc, hx, hy = 0.30, 0.42, 0.48
    z0 = H.deck_at(xc)[1] + H.camber - 0.006
    ztop = lambda x, y: z0 + 1.15 + 0.20 * (x - xc) / (2 * hx)
    mbc = MB()
    rings = [(z0, xc, 0, hx + 0.015, hy + 0.015, 5), (z0 + 0.05, xc, 0, hx, hy, 5),
             (z0 + 0.8, xc, 0, hx - 0.012, hy - 0.012, 5),
             (0, xc, 0, hx - 0.015, hy - 0.015, 5, lambda x, y: ztop(x, y) - 0.035),
             (0, xc, 0, hx - 0.035, hy - 0.035, 5, ztop)]
    mbc.add(G.loft_z(rings, n=56), white)
    # windscreen: front + sides of the dash, leaning aft
    ws = []
    for k in range(25):
        a = math.pi * (-0.62 + 1.24 * k / 24)
        x = xc + (hx - 0.05) * G.se(math.cos(a), 1, 5)
        y = (hy - 0.05) * G.se(math.sin(a), 1, 5)
        ws.append((x, y, ztop(x, y) - 0.005))

    def wsf(u, v):
        p = Vector(G.catmull(ws, 1)[min(int(u * (len(ws) - 1)), len(ws) - 1)]) if False else None
        i = u * (len(ws) - 1)
        i0 = min(int(i), len(ws) - 2)
        q = Vector(ws[i0]).lerp(Vector(ws[i0 + 1]), i - i0)
        back = Vector((xc - q.x, -q.y * 0.25, 0)).normalized()
        return q + Vector((0, 0, 0.40 * v)) + back * (0.12 * v * v + 0.05 * v)
    mbc.add(G.grid_surface(wsf, 24, 4, thick=0.006), glass)
    top_edge = [tuple(wsf(i / 24, 1.0) + Vector((0, 0, 0.012))) for i in range(25)]
    mbc.add(G.tube(top_edge, 0.0125, 10), chrome)
    for i in (0, 24):
        mbc.add(G.cyl(top_edge[i], ws[i], 0.0125, 10), chrome)
    # MFD + compass on the dash
    dash_n = Vector((-0.20, 0, 2 * hx)).normalized()
    pd = Vector((xc - 0.06, 0.0, ztop(xc - 0.06, 0)))
    Md = G.look_m(pd, dash_n)
    mbc.add(G.rbox((0, 0, 0.02), (0.26, 0.40, 0.045), 0.012, 2), MM.lib('Plastic_Tint'), M=Md)
    mbc.add(G.rbox((0, 0, 0.0425), (0.21, 0.34, 0.002), 0.004, 1), MM.screen(), M=Md)
    mbc.add(G.lathe([(0.0, 0), (0.055, 0), (0.055, 0.015), (0.05, 0.035), (0.028, 0.055), (0, 0.06)], 20), glass,
            M=G.look_m(Vector((xc + 0.22, 0, ztop(xc + 0.22, 0))), (0, 0, 1)))
    # wheel
    axis = Vector((-math.cos(math.radians(22)), 0, math.sin(math.radians(22))))
    pw = Vector((xc - hx - 0.12, -0.05, z0 + 0.92))
    Mw = G.look_m(pw, axis)
    wg = F.wheel_geo(0.18, 5)
    mbc.add(wg['Rubber'], rub, M=Mw)
    mbc.add(wg['Chrome'], chrome, M=Mw)
    mbc.add(G.cyl(pw - axis * 0.07, pw - axis * 0.15, 0.03, 14), chrome)
    # twin binnacle throttle (starboard, aft face top)
    tb = Vector((xc - hx + 0.02, -hy + 0.16, ztop(xc - hx, 0) + 0.02))
    mbc.add(G.rbox(tuple(tb + Vector((0, 0, 0.04))), (0.14, 0.16, 0.10), 0.03, 2), MM.lib('Plastic_Tint'))
    for dy in (-0.035, 0.035):
        lv = G.bezier(tuple(tb + Vector((0, dy, 0.08))), tuple(tb + Vector((-0.02, dy, 0.17))),
                      tuple(tb + Vector((-0.08, dy, 0.22))), tuple(tb + Vector((-0.11, dy, 0.24))), 8)
        mbc.add(G.tube(lv, 0.008, 8), chrome)
        mbc.add(G.rbox(tuple(Vector(lv[-1]) + Vector((-0.01, 0, 0.005))), (0.035, 0.03, 0.05), 0.012, 2), MM.lib('Plastic_Tint'))
    # switch panel
    mbc.add(G.rbox((xc - hx - 0.005, 0.25, z0 + 0.95), (0.012, 0.22, 0.12), 0.004, 1), MM.screen())
    # console front seat box + cushions
    xs = xc + hx + 0.22
    mbc.add(G.rbox((xs, 0, z0 + 0.22), (0.42, 0.86, 0.44), 0.03, 2), white)
    objs.append(mbc.build('CC_Console', coll, smooth_angle=38, color=(0.03, 0.03, 0.035)))
    mbs = MB()
    mbs.add(G.rbox((xs + 0.01, 0, z0 + 0.48), (0.44, 0.86, 0.09), 0.035, 3), vin)
    mbs.add(G.rbox((xc + hx + 0.04, 0, z0 + 0.80), (0.08, 0.76, 0.40), 0.03, 3), vin)
    # leaning post
    xl = -0.85
    mbs.add(G.rbox((xl, 0, z0 + 0.80), (0.32, 0.86, 0.15), 0.05, 3), vin)
    mbs.add(G.rbox((xl - 0.17, 0, z0 + 1.10), (0.10, 0.80, 0.28), 0.04, 3), vin)
    # bow seating
    for side in (-1, 1):
        pth, back = [], []
        for k in range(14):
            x = 1.95 + (3.15 - 1.95) * k / 13
            yb, zd = H.deck_at(x)
            pth.append((x, side * max(yb - 0.20, 0.12), zd + H.camber * 0.3 + 0.048))
            back.append((x, side * max(yb - 0.04, 0.1), zd + 0.29))
        mbs.add(G.sweep(pth, G.rrect2d(0.09, 0.38, 0.035, 3), up=(0, 0, 1), fixed_up=True), vin)
        mbs.add(G.sweep(back, G.rrect2d(0.30, 0.07, 0.03, 3), up=(0, 0, 1), fixed_up=True), vin)
    objs.append(mbs.build('CC_Cushions', coll, smooth_angle=50, color=CUSHION_COLOR))

    # leaning post frame / base / rod holders
    mbl = MB()
    mbl.add(G.rbox((xl + 0.02, 0, z0 + 0.29), (0.50, 0.76, 0.56), 0.03, 2), white)
    for sy in (-0.36, 0.36):
        fr = [(xl + 0.14, sy, z0), (xl + 0.14, sy, z0 + 0.72), (xl + 0.10, sy, z0 + 0.76), (xl - 0.12, sy, z0 + 0.76),
              (xl - 0.16, sy, z0 + 0.72), (xl - 0.16, sy, z0)]
        mbl.add(G.tube(G.catmull(fr, 4), 0.019, 10), alu)
    mbl.add(G.cyl((xl + 0.30, -0.33, z0 + 0.22), (xl + 0.30, 0.33, z0 + 0.22), 0.019, 10), alu)
    for sy in (-0.36, 0.36):
        mbl.add(G.cyl((xl + 0.14, sy, z0 + 0.22), (xl + 0.30, sy * 0.92, z0 + 0.22), 0.016, 10), alu)
    for sy in (-0.30, -0.10, 0.10, 0.30):
        a = Vector((xl - 0.26, sy, z0 + 0.62))
        b = a + Vector((-0.05, 0, 0.30))
        mbl.add(G.cyl(a, b, 0.024, 12), alu)
        mbl.add(G.cyl(b - Vector((0, 0, 0.005)), b + Vector((0, 0, 0.001)), 0.019, 12), rub)
        mbl.add(G.cyl(a + Vector((0.03, 0, 0.1)), (xl - 0.17, sy, z0 + 0.75), 0.008, 6), alu)
    objs.append(mbl.build('CC_LeaningPost', coll, smooth_angle=45))

    # ---------------- T-top
    zT = z0 + 2.05
    x0, x1, yT = -1.25, 0.95, 0.82
    mbT = MB()
    legs = [((xc + 0.30, 0.53), (x1 - 0.32, yT)), ((xc - 0.33, 0.53), (x0 + 0.62, yT))]
    for (fx, fy), (tx, ty) in legs:
        for side in (-1, 1):
            p = [(fx, side * fy, z0), (fx, side * fy, z0 + 1.15), (fx + (tx - fx) * 0.35, side * (fy + (ty - fy) * 0.45), z0 + 1.62),
                 (tx, side * ty, zT - 0.08), (tx, side * ty, zT)]
            mbT.add(G.tube(G.catmull(p, 6), 0.025, 12), alu)
            mbT.add(G.rbox((fx, side * fy, z0 + 0.005), (0.12, 0.12, 0.01), 0.004, 1), alu)
    corners = [(x1, yT), (x0, yT), (x0, -yT), (x1, -yT)]
    frame = []
    for i in range(4):
        a, b = Vector(corners[i]), Vector(corners[(i + 1) % 4])
        for k in range(8):
            q = a.lerp(b, k / 8)
            frame.append((q.x, q.y, zT))
    mbT.add(G.tube(G.catmull(frame, 2, closed=True), 0.025, 12, closed=True), alu)
    for x in (x1 - 0.32, x0 + 0.62):
        mbT.add(G.cyl((x, -yT, zT), (x, yT, zT), 0.02, 10), alu)
    # rocket launchers on the aft frame member
    launch = []
    for sy in (-0.6, -0.3, 0.0, 0.3, 0.6):
        base = Vector((x0 - 0.03, sy, zT - 0.05))
        d = Vector((-math.sin(math.radians(15)), 0, math.cos(math.radians(15))))
        mbT.add(G.cyl(base, base + d * 0.30, 0.028, 14), alu)
        mbT.add(G.cyl(base + d * 0.299, base + d * 0.302, 0.022, 14), rub)
        launch.append((base, d))
    # electronics box under the front cross member
    eb = Vector((xc - 0.10, 0.0, zT - 0.15))
    mbT.add(G.rbox(tuple(eb), (0.30, 0.56, 0.22), 0.025, 2), white)
    mbT.add(G.rbox((eb.x - 0.151, -0.12, eb.z), (0.006, 0.20, 0.07), 0.004, 1), MM.screen())
    mbT.add(G.rbox((eb.x - 0.151, 0.13, eb.z + 0.01), (0.006, 0.18, 0.06), 0.004, 1), MM.screen())
    for k in range(4):
        mbT.add(G.cyl((eb.x - 0.152, -0.20 + k * 0.05, eb.z - 0.06), (eb.x - 0.162, -0.20 + k * 0.05, eb.z - 0.06),
                      0.009, 10), rub)
    # all-round white light mast + VHF antenna (fibreglass whip)
    mbT.add(G.cyl((x0 + 0.25, 0, zT + 0.06), (x0 + 0.25, 0, zT + 0.62), 0.014, 10), chrome)
    mbT.add(G.cyl((x0 + 0.25, 0, zT + 0.62), (x0 + 0.25, 0, zT + 0.64), 0.030, 14), chrome)
    av = Vector((x0 + 0.05, yT, zT + 0.02))
    mbT.add(G.rbox(tuple(av + Vector((0, 0, 0.03))), (0.06, 0.05, 0.06), 0.01, 2), chrome)
    tip = av + Vector((-0.12, 0.03, 2.45))
    mbT.add(G.sweep([av + Vector((0, 0, 0.06)), av.lerp(tip, 0.5) + Vector((0, 0, 0.06)), tip], G.circle2d(1.0, 8),
                    scale=[0.013, 0.009, 0.0035]), white)
    objs.append(mbT.build('CC_TTop_Frame', coll, smooth_angle=45))
    mbe = MB()
    mbe.add(G.lathe([(0.0, 0.0), (0.03, 0.0), (0.033, 0.03), (0.03, 0.07), (0.018, 0.085), (0.0, 0.09)], 16),
            MM.emis('NavWhite', (1.0, 0.95, 0.85), 2.5), M=T(x0 + 0.25, 0, zT + 0.64))
    # bow combination light (port red +Y, starboard green -Y)
    xb = H.xmap(0.985, 0.0, sheer(0.985)) - 0.10
    zb = sheer(0.985) + 0.005
    mbe.add(G.rbox((xb, 0.03, zb + 0.025), (0.07, 0.035, 0.035), 0.008, 1), MM.emis('NavRed', (1.0, 0.05, 0.03), 2.5))
    mbe.add(G.rbox((xb, -0.03, zb + 0.025), (0.07, 0.035, 0.035), 0.008, 1), MM.emis('NavGreen', (0.05, 1.0, 0.25), 2.5))
    objs.append(mbe.build('CC_NavLights', coll, smooth_angle=50))
    mbn = MB().add(G.rbox((xb - 0.045, 0, zb + 0.022), (0.03, 0.10, 0.045), 0.008, 1), chrome)
    mbn.add(G.rbox((xb, 0, zb + 0.046), (0.09, 0.09, 0.008), 0.003, 1), chrome)
    objs.append(mbn.build('CC_NavLight_Housing', coll, smooth_angle=50))

    # canvas top with valance
    def can(u, v):
        x = x0 - 0.07 + (x1 - x0 + 0.14) * u
        y = -(yT + 0.07) + 2 * (yT + 0.07) * v
        crown = 0.05 * (1 - (2 * v - 1) ** 2) + 0.015 * (1 - (2 * u - 1) ** 2)
        sag = -0.012 * math.sin(math.pi * ((u * 2.2) % 1)) * (1 - (2 * v - 1) ** 4)
        return Vector((x, y, zT + 0.03 + crown + sag))
    mbv = MB().add(G.grid_surface(can, 30, 24, thick=0.004), MM.canvas_tint())
    edge = []
    for x, y in [(x1 + 0.07, -(yT + 0.07)), (x1 + 0.07, yT + 0.07), (x0 - 0.07, yT + 0.07), (x0 - 0.07, -(yT + 0.07))]:
        edge.append((x, y))
    per = []
    for i in range(4):
        a, b = Vector(edge[i]), Vector(edge[(i + 1) % 4])
        for k in range(12):
            q = a.lerp(b, k / 12)
            per.append((q.x, q.y, zT + 0.032))
    mbv.add(G.sweep(per, [(0.0, -0.003), (0.0, 0.003), (-0.085, 0.003), (-0.085, -0.003)], closed_path=True,
                    up=(0, 0, 1), fixed_up=True), MM.canvas_tint())
    objs.append(mbv.build('CC_TTop_Canvas', coll, smooth_angle=60, color=CANVAS_COLOR))

    # ---------------- bow rail on stanchions
    def rail_pt(u, side, dz=0.52):
        ys, z = beam(u), sheer(u)
        return (H.xmap(u, ys, z), side * max(ys - 0.07, 0.0), z + dz)
    us = [0.64 + (0.985 - 0.64) * k / 14 for k in range(15)]
    rp = [rail_pt(0.60, -1, 0.02), rail_pt(0.615, -1, 0.40)] + [rail_pt(u, -1) for u in us] + \
         [(H.xmap(1.0, 0, sheer(1.0)) - 0.16, 0.0, sheer(1.0) + 0.50)] + \
         [rail_pt(u, 1) for u in us[::-1]] + [rail_pt(0.615, 1, 0.40), rail_pt(0.60, 1, 0.02)]
    mbb = MB().add(G.tube(G.catmull(rp, 4), 0.0127, 12), chrome)
    for u in (0.70, 0.80, 0.89):
        for side in (-1, 1):
            a = Vector(rail_pt(u, side, 0.0))
            b = Vector(rail_pt(u, side))
            mbb.add(G.cyl(a, b, 0.0127, 10), chrome)
            mbb.add(G.cyl(a, a + Vector((0, 0, 0.02)), 0.03, 14), chrome)
    # flush rod holders in the gunwales (chrome flange + dark bore)
    holders = []
    for x in (-2.75, -2.15, -1.55):
        for side in (-1, 1):
            u = H.u_of_x(x)
            p = Vector((x, side * (beam(u) - 0.075), sheer(u) + 0.002))
            d = Vector((-math.sin(math.radians(12)), side * math.sin(math.radians(25)), 1.0)).normalized()
            mbb.add(G.torus(0.027, 0.006, 20, 6), chrome, M=G.look_m(p, d))
            mbb.add(G.cyl(p, p - d * 0.03, 0.022, 14, caps=True), rub)
            holders.append((p, d))
    objs.append(mbb.build('CC_BowRail_RodHolders', coll, smooth_angle=45))

    # ---------------- cleats
    cmb = MB().add(F.cleat_geo(0.25), chrome)
    cleat = cmb.build('CC_Cleat_Bow', coll, smooth_angle=50)
    xbc = 3.05
    cleat.matrix_world = T(xbc, 0.0, H.deck(H.u_of_x(xbc)) + H.camber) if False else T(xbc, 0, sheer(H.u_of_x(xbc)) + 0.0) @ T(0, 0, 0)
    cleat.matrix_world = T(xbc, -0.0, H.deck_at(xbc)[1] + H.camber)
    objs.append(cleat)
    for nm, x in (('Mid', -0.3), ('Stern', -3.35)):
        for side, sn in ((1, 'P'), (-1, 'S')):
            u = H.u_of_x(x)
            objs.append(G.instance(cleat, f'CC_Cleat_{nm}{sn}', coll, T(x, side * (beam(u) - 0.075), sheer(u))))

    # ---------------- hatches
    mbh = MB()
    for (hx_, hy_, sx, sy) in ((2.55, 0.0, 0.60, 0.48), (-1.95, 0.0, 0.95, 0.70), (-3.5, 0.0, 0.18, 0.80)):
        yb, zd = H.deck_at(hx_)
        zd += H.camber
        mbh.add(G.rbox((hx_, hy_, zd + 0.001), (sx + 0.03, sy + 0.03, 0.004), 0.015, 2), rub)
        mbh.add(G.rbox((hx_, hy_, zd + 0.007), (sx, sy, 0.014), 0.02, 2), ns)
        mbh.add(G.cyl((hx_ - sx / 2 + 0.07, hy_, zd + 0.013), (hx_ - sx / 2 + 0.07, hy_, zd + 0.016), 0.03, 16), chrome)
    objs.append(mbh.build('CC_Hatches', coll, smooth_angle=50))

    # ---------------- fenders hanging over the starboard side
    mbf, mbfl = MB(), MB()
    prof = [(0.0, 0.0), (0.02, 0.0), (0.025, 0.02), (0.06, 0.035), (0.085, 0.07), (0.09, 0.10), (0.093, 0.15),
            (0.09, 0.16), (0.093, 0.17), (0.093, 0.39), (0.09, 0.40), (0.093, 0.41), (0.09, 0.46), (0.085, 0.49),
            (0.06, 0.525), (0.025, 0.54), (0.02, 0.56), (0.0, 0.56)]
    fgeo = G.lathe(prof, 24)
    for x in (-1.7, 1.05):
        ztop_ = 0.78
        zb_ = ztop_ - 0.56
        yb_ = H.y_at(x, zb_ + 0.09) or 1.2
        yt_ = H.y_at(x, ztop_ - 0.09) or 1.25
        pb_ = Vector((x, -(yb_ + 0.095), zb_))
        pt_ = Vector((x, -(yt_ + 0.095), ztop_))
        d = (pt_ - pb_).normalized()
        mbf.add(fgeo, vin, M=G.look_m(pb_, d))
        u = H.u_of_x(x + 0.25)
        cl = Vector((x + 0.25, -(beam(u) - 0.075), sheer(u) + 0.03))
        line = [tuple(pt_ + d * 0.005), tuple(pt_ + d * 0.06 + Vector((0, -0.01, 0))),
                (x + 0.05, -(beam(H.u_of_x(x)) + 0.045), sheer(H.u_of_x(x)) + 0.02),
                (x + 0.15, -(beam(u) - 0.02), sheer(u) + 0.03), tuple(cl)]
        mbfl.add(G.tube(G.catmull(line, 5), 0.006, 8), rope)
        mbfl.add(G.torus(0.03, 0.007, 16, 6), rope, M=T(*cl))
    objs.append(mbf.build('CC_Fenders', coll, smooth_angle=50, color=FENDER_COLOR))
    objs.append(mbfl.build('CC_FenderLines', coll, smooth_angle=60))

    # ---------------- fishing rods (instances of AST_FishingRod): 2 in the launchers, 2 in gunwale holders
    if rod_obj is not None:
        for i, k in enumerate((1, 3)):
            base, d = launch[k]
            objs.append(G.instance(rod_obj, f'CC_Rod_Launcher{i}', coll,
                                   T(*(base + d * 0.02)) @ R('Y', -15) @ R('Z', 90 + 20 * i)))
        for i, k in enumerate((0, 1)):
            p, d = holders[k]
            Mr = G.look_m(p - d * 0.25, d) @ R('Z', 90 * i)
            objs.append(G.instance(rod_obj, f'CC_Rod_Gunwale{i}', coll, Mr))
    return objs, H


def _bevel(verts, faces, r):
    import bmesh
    bm = bmesh.new()
    vs = [bm.verts.new(v) for v in verts]
    for f in faces:
        bm.faces.new([vs[i] for i in f])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=r, segments=2, affect='EDGES', profile=0.5, clamp_overlap=True)
    return bm
