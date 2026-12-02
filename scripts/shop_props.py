"""Heron's Bait & Tackle: porch / back / side props, signage, neon, practical lights, weathering decals."""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import shop_lib as L
from shop_lib import part
import shop_body as SB

BLACK = (0.035, 0.035, 0.035)


# ============================================================================ neon

def neon_mat(key, color, C):
    surf = dict(base=tuple(0.35 + 0.5 * c for c in color), rough=0.06, transmission=0.55, ior=1.5)
    return L.emis("Shop_Neon_" + key, color, C.NEON_STRENGTH * C.NEON_GAIN.get(key, 1.0), surface=surf, facing=True)


def neon_tubes(C, prt, strokes, to_world, w, wb, rng, hw, clear):
    """Glass tube strokes at depth w with electrode ends turning back to the backing at wb."""
    r = C.NEON_R
    for s in strokes:
        pts = [to_world(x, y, w) for (x, y) in s]
        closed = len(s) > 3 and (Vector(s[0]) - Vector(s[-1])).length < 1e-4
        if closed:
            pts = pts[:-1]
        prt.tube(pts, r, n=8, closed=closed, caps=not closed)
        if not closed:
            for (x, y) in (s[0], s[-1]):
                a, b = to_world(x, y, w), to_world(x, y, wb)
                hw.cyl(a, b, r * 1.25, n=8)                # black-painted electrode leg
                hw.cyl(b, to_world(x, y, wb + 0.012), 0.012, n=8)  # electrode housing
        # clear standoffs every ~12 cm
        acc = 0.0
        for i in range(1, len(s)):
            acc += (Vector(s[i]) - Vector(s[i - 1])).length
            if acc > 0.12:
                acc = 0.0
                x, y = s[i]
                clear.cyl(to_world(x, y, w - r * 0.6), to_world(x, y, wb), 0.0035, n=5)


def neon_sign(C, M, rng, name, to_world, lines, frame_wh, w, back_off=0.035, border=None, chains_to=None, raceway=False):
    hw = part("Shop_Neon_Hardware", M["mpaint"], BLACK)
    clear = part("Shop_Neon_Clear", M["acrylic"])
    wb = w - back_off
    fw, fh = frame_wh
    for (text, h, yoff, key, color) in lines:
        strokes, total = L.neon_strokes(text, h, tracking=0.24, corner=0.07)
        strokes = [[(x, y - h / 2 + yoff) for (x, y) in s] for s in strokes]
        prt = part("Shop_Neon_%s_%s" % (name, key), neon_mat(key, color, C))
        neon_tubes(C, prt, strokes, to_world, w, wb, rng, hw, clear)
    if border:
        key, color, bw, bh = border
        pts = L.rounded_rect(bw, bh, 0.06, 5)
        pts = pts + [pts[0]]
        prt = part("Shop_Neon_%s_%s" % (name, key), neon_mat(key, color, C))
        neon_tubes(C, prt, [pts], to_world, w, wb, rng, hw, clear)
    # backing: clear panel + black frame (+ transformer)
    if not raceway:
        a, b = to_world(-fw / 2, -fh / 2, wb - 0.004), to_world(fw / 2, fh / 2, wb)
        clear.box(tuple(min(a[i], b[i]) for i in range(3)), tuple(max(a[i], b[i]) for i in range(3)))
        for (x0, y0, x1, y1) in ((-fw / 2, -fh / 2, fw / 2, -fh / 2 + 0.018), (-fw / 2, fh / 2 - 0.018, fw / 2, fh / 2),
                                 (-fw / 2, -fh / 2, -fw / 2 + 0.018, fh / 2), (fw / 2 - 0.018, -fh / 2, fw / 2, fh / 2)):
            a, b = to_world(x0, y0, wb - 0.02), to_world(x1, y1, wb + 0.002)
            hw.box(tuple(min(a[i], b[i]) for i in range(3)), tuple(max(a[i], b[i]) for i in range(3)))
        a, b = to_world(-0.1, -fh / 2 + 0.02, wb - 0.07), to_world(0.1, -fh / 2 + 0.1, wb - 0.004)
        hw.box(tuple(min(a[i], b[i]) for i in range(3)), tuple(max(a[i], b[i]) for i in range(3)))
        if chains_to is not None:
            for sx in (-1, 1):
                p0 = to_world(sx * (fw / 2 - 0.05), fh / 2, wb - 0.01)
                p1 = to_world(sx * (fw / 2 - 0.12), chains_to, wb - 0.01)
                hw.cyl(p0, p1, 0.003, n=4)
    else:
        a, b = to_world(-fw / 2, -fh / 2 - 0.02, wb - 0.06), to_world(fw / 2, -fh / 2 + 0.07, wb + 0.01)
        hw.box(tuple(min(a[i], b[i]) for i in range(3)), tuple(max(a[i], b[i]) for i in range(3)), bevel=0.006)
        a, b = to_world(-fw / 2, -fh / 2, wb - 0.004), to_world(fw / 2, fh / 2, wb)
        clear.box(tuple(min(a[i], b[i]) for i in range(3)), tuple(max(a[i], b[i]) for i in range(3)))


def build_neons(C, M, rng, walls, lights):
    Wf = walls["front"]
    ops = SB.openings(C)["front"]
    winW, winE = ops[0], ops[2]
    wn = -0.19
    # OPEN, red letters + blue border, hanging inside the west window
    uc, vc = 0.5 * (winW["u0"] + winW["u1"]), 1.76
    tw = lambda x, y, w, uc=uc, vc=vc: Wf.to_world(uc + x, vc + y, w)
    neon_sign(C, M, rng, "Open", tw, [("OPEN", 0.22, 0.0, "Red", C.NEON_RED)], (0.98, 0.46), wn,
              border=("Blue", C.NEON_BLUE, 0.88, 0.38), chains_to=winW["v1"] - vc - 0.03)
    p = Wf.to_world(uc, vc - 0.05, 0.25)
    L.area_light("LGT_Shop_Neon_Open", p, Wf.M.to_3x3() @ Vector((0, -0.45, 1)), 0.8, 0.4, C.NEON_SPILL_W, C.NEON_RED, coll=lights)
    L.area_light("LGT_Shop_Neon_Open_In", Wf.to_world(uc, vc, wn - 0.12), Wf.M.to_3x3() @ Vector((0, -0.3, -1)), 0.8, 0.4, C.NEON_SPILL_W * 0.4, C.NEON_RED, coll=lights)
    # COLD BEER in the east window: amber over red
    uc, vc = 0.5 * (winE["u0"] + winE["u1"]), 1.80
    tw = lambda x, y, w, uc=uc, vc=vc: Wf.to_world(uc + x, vc + y, w)
    neon_sign(C, M, rng, "ColdBeer", tw, [("COLD", 0.16, 0.12, "Amber", C.NEON_AMBER), ("BEER", 0.16, -0.12, "Red", C.NEON_RED)],
              (0.86, 0.56), wn, chains_to=winE["v1"] - vc - 0.03)
    p = Wf.to_world(uc, vc - 0.05, 0.25)
    L.area_light("LGT_Shop_Neon_ColdBeer", p, Wf.M.to_3x3() @ Vector((0, -0.45, 1)), 0.8, 0.5, C.NEON_SPILL_W, (1.0, 0.35, 0.08), coll=lights)
    L.area_light("LGT_Shop_Neon_ColdBeer_In", Wf.to_world(uc, vc, wn - 0.12), Wf.M.to_3x3() @ Vector((0, -0.3, -1)), 0.8, 0.5, C.NEON_SPILL_W * 0.4, (1.0, 0.35, 0.08), coll=lights)
    # BAIT, green, outdoors on the wall above the hatch, on a raceway
    h = SB.openings(C)["front"][3]
    uc, vc = 0.5 * (h["u0"] + h["u1"]), h["v1"] + 0.4
    tw = lambda x, y, w, uc=uc, vc=vc: Wf.to_world(uc + x, vc + y, w)
    neon_sign(C, M, rng, "Bait", tw, [("BAIT", 0.24, 0.02, "Green", C.NEON_GREEN)], (0.78, 0.36), 0.105, back_off=0.06, raceway=True)
    L.area_light("LGT_Shop_Neon_Bait", Wf.to_world(uc, vc - 0.05, 0.35), Wf.M.to_3x3() @ Vector((0, -0.7, 1)), 0.7, 0.3, C.NEON_SPILL_W, C.NEON_GREEN, coll=lights)


# ============================================================================ lights

def build_lights(C, M, rng, lights):
    HW, HD, F = C.HW, C.HD, C.FLOOR_Z
    yb = HD + C.PORCH_DEPTH
    hb = C.BEAM_BOTTOM
    wire = part("Shop_Festoon_Wire", M["rubber"])
    sock = part("Shop_Festoon_Sockets", M["mpaint"], BLACK)
    bulbm = L.emis("Shop_Festoon", C.FESTOON_COLOR, C.FESTOON_STRENGTH, surface=dict(base=(0.9, 0.85, 0.75), rough=0.1, transmission=0.6))
    bulbs = part("Shop_Festoon_Bulbs", bulbm)
    poles = part("Shop_Rail", M["paint"], C.RAIL_COLOR)
    df = C.DECK_FRONT
    ptop = F + 2.75
    pole_xy = [(-HW + 0.06, df - 0.06), (HW - 0.06, df - 0.06)]
    for (x, y) in pole_xy:
        poles.box((x - 0.045, y - 0.045, F + 0.8), (x + 0.045, y + 0.045, ptop), bevel=0.006)
        sock.cyl((x, y, ptop - 0.05), (x, y + 0.05, ptop - 0.05), 0.006, n=5)

    def strand(p0, p1, sag, spacing=0.42):
        pts = L.catenary(p0, p1, sag, n=max(8, int((Vector(p1) - Vector(p0)).length / 0.25)))
        wire.tube(pts, 0.0035, n=5)
        # bulbs evenly along the polyline
        acc, nxt = 0.0, spacing * 0.5
        for i in range(1, len(pts)):
            seg = (pts[i] - pts[i - 1]).length
            while acc + seg >= nxt:
                t = (nxt - acc) / seg
                p = pts[i - 1].lerp(pts[i], t)
                sock.cyl(p, p - Vector((0, 0, 0.045)), 0.009, n=6)
                bulbs.sphere(p - Vector((0, 0, 0.075)), 0.024, 10, 7, scale=(1, 1, 1.2))
                nxt += spacing
            acc += seg
    zf = hb - 0.03
    xs = list(C.POST_X)
    for a, b in zip(xs[:-1], xs[1:]):
        strand((a, yb + 0.09, zf), (b, yb + 0.09, zf), 0.24)
    strand((xs[0], yb + 0.05, zf), (pole_xy[0][0], pole_xy[0][1], ptop - 0.08), 0.35)
    strand((xs[-1], yb + 0.05, zf), (pole_xy[1][0], pole_xy[1][1], ptop - 0.08), 0.35)
    strand((pole_xy[0][0], pole_xy[0][1], ptop - 0.08), (pole_xy[1][0], pole_xy[1][1], ptop - 0.08), 0.8)   # deep sag keeps it under the roof sign from the water
    # a couple of very faint warm fill areas to stand in for the bulb strands' combined glow
    for x in (-3.5, 0.0, 3.5):
        L.area_light("LGT_Shop_Festoon_Fill_%d" % int(x), (x, yb + 0.1, zf - 0.15), (0, 0, -1), 3.0, 0.15,
                     C.FESTOON_FILL_W, C.FESTOON_COLOR, coll=lights)
    # porch ceiling jelly-jar fixtures
    zs = C.PORCH_ZS
    fixm = L.emis("Shop_PorchFixture", C.PORCH_LIGHT, C.PORCH_FIX_STRENGTH, surface=dict(base=(0.9, 0.88, 0.8), rough=0.25, transmission=0.4))
    globe = part("Shop_PorchFixture_Glass", fixm)
    cage = part("Shop_PorchFixture_Metal", M["mpaint"], BLACK)
    for x in C.PORCH_FIX_X:
        y = HD + 1.7
        zc = zs(y) - C.CORR_AMP * 2 - 0.004 - 0.022
        cage.cyl((x, y, zc), (x, y, zc - 0.03), 0.075, n=14)
        globe.lathe([(0.0001, zc - 0.21), (0.04, zc - 0.205), (0.055, zc - 0.17), (0.058, zc - 0.10), (0.05, zc - 0.04), (0.045, zc - 0.03)],
                    n=14, cap_bot=True, M=Matrix.Translation((x, y, 0.0)))   # (was missing: globes sat at x=y=0 inside the shop)
        for k in range(4):
            a = 2 * math.pi * k / 4
            cage.tube([(x + 0.05 * math.cos(a), y + 0.05 * math.sin(a), zc - 0.03), (x + 0.064 * math.cos(a), y + 0.064 * math.sin(a), zc - 0.12),
                       (x + 0.045 * math.cos(a), y + 0.045 * math.sin(a), zc - 0.2), (x, y, zc - 0.215)], 0.003, n=4)
        L.area_light("LGT_Shop_Porch_%d" % int(x * 10), (x, y, zc - 0.23), (0, 0, -1), 0.14, None, C.PORCH_FIX_W, C.PORCH_LIGHT,
                     shape="DISK", coll=lights)
    # interior
    for x in (-3.4, 3.0):
        L.area_light("LGT_Shop_Interior_%d" % int(x * 10), (x, 0, C.WALL_TOP - 0.16), (0, 0, -1), 1.2, 0.3, C.INTERIOR_W,
                     C.INTERIOR_LIGHT, coll=lights)
    L.area_light("LGT_Shop_Cooler", (0.1, -HD + 0.14 + 0.95, F + 1.1), (0, 1, 0), 2.6, 1.6, C.COOLER_W, C.COOLER_LIGHT, coll=lights)


# ============================================================================ roof sign

def build_roof_sign(C, M, rng, lights):
    Y, Z0, SW, SH = C.SIGN_Y, C.SIGN_Z0, C.SIGN_W, C.SIGN_H
    Mf = L.frame((0, Y, 0), (-1, 0, 0), (0, 0, 1), (0, 1, 0))   # u right (as seen from the water), v up, w = +Y

    def tw(u, v, w):
        return Mf @ Vector((u, v, w))
    board = part("Shop_RoofSign_Board", M["paint"], C.SIGN_BOARD_COLOR)
    frame = part("Shop_RoofSign_Frame", M["paint"], C.SIGN_FRAME_COLOR)
    struct = part("Shop_RoofSign_Struct", M["dock"])
    n = 5
    ph = SH / n
    for i in range(n):
        board.box((-SW / 2, Z0 + i * ph + 0.003, 0.0), (SW / 2, Z0 + (i + 1) * ph - 0.003, 0.028), M=Mf, bevel=0.004)
    fwid = 0.09
    frame.box((-SW / 2 - fwid, Z0 - fwid, 0.028), (SW / 2 + fwid, Z0, 0.056), M=Mf, bevel=0.006)
    frame.box((-SW / 2 - fwid, Z0 + SH, 0.028), (SW / 2 + fwid, Z0 + SH + fwid, 0.056), M=Mf, bevel=0.006)
    frame.box((-SW / 2 - fwid, Z0, 0.028), (-SW / 2, Z0 + SH, 0.056), M=Mf, bevel=0.006)
    frame.box((SW / 2, Z0, 0.028), (SW / 2 + fwid, Z0 + SH, 0.056), M=Mf, bevel=0.006)
    frame.box((-SW / 2 - fwid - 0.03, Z0 + SH + fwid, -0.05), (SW / 2 + fwid + 0.03, Z0 + SH + fwid + 0.035, 0.08), M=Mf, bevel=0.006)
    # back structure: posts down to the porch roof, braces back to the main roof
    zs = C.PORCH_ZS
    for u in (-SW / 2 + 0.4, -1.4, 1.4, SW / 2 - 0.4):
        x = -u
        zb = zs(Y - 0.07) - 0.01
        struct.box((x - 0.045, Y - 0.115, zb), (x + 0.045, Y - 0.025, Z0 + SH + 0.05), bevel=0.005)
        ztop = SB.z_rafter_top(C, 3.9) + 0.05
        struct.cyl((x, Y - 0.07, Z0 + SH - 0.15), (x, 3.9, ztop), 0.035, n=4, smooth=False, ang0=math.pi / 4)
        struct.box((x - 0.1, Y - 0.16, zb - 0.01), (x + 0.1, Y + 0.02, zb + 0.015))
    for v in (Z0 + 0.25, Z0 + SH - 0.25):
        struct.box((-SW / 2, v - 0.045, -0.07), (SW / 2, v + 0.045, -0.002), M=Mf)
    # painted lettering (raised enamel, hand-jittered)
    paint_red = part("Shop_RoofSign_Letters_Red", M["signpaint"], C.SIGN_RED)
    paint_navy = part("Shop_RoofSign_Letters_Navy", M["signpaint"], C.SIGN_NAVY)
    paint_shadow = part("Shop_RoofSign_Letters_Shadow", M["signpaint"], C.SIGN_SHADOW)
    t = L.text_bm("HERON'S", "clarendon", 1.0, extrude=0.0008, res=4, spacing=1.04)
    L.fit_text(t, width=SW * 0.80, height=0.70)
    L.jitter_islands(t, rng, 0.9, 0.006, 0.012)
    base_v = Z0 + 0.58
    paint_red.add_bm(t, M=Mf @ L.T(0, base_v, 0.0298))
    paint_shadow.add_bm(t, M=Mf @ L.T(0.035, base_v - 0.03, 0.0292))
    t.free()
    t = L.text_bm("BAIT & TACKLE", "clarendon", 1.0, extrude=0.0008, res=4, spacing=1.12)
    L.fit_text(t, width=SW * 0.70, height=0.34)
    L.jitter_islands(t, rng, 1.2, 0.004, 0.015)
    paint_navy.add_bm(t, M=Mf @ L.T(0, Z0 + 0.13, 0.0298))
    t.free()
    # pinstripe border (red) inset on the board
    outer = L.rounded_rect(SW - 0.16, SH - 0.14, 0.08, 4)
    inner = L.rounded_rect(SW - 0.21, SH - 0.19, 0.06, 4)
    for i in range(len(outer)):
        j = (i + 1) % len(outer)
        q = [outer[i], outer[j], inner[j], inner[i]]
        paint_red.face([tw(x, y + Z0 + SH / 2, 0.0302) for (x, y) in q])
    # little painted diamonds flanking BAIT & TACKLE
    for su in (-1, 1):
        cx, cy = su * (SW * 0.37), Z0 + 0.27
        d = 0.07
        paint_red.face([tw(cx, cy - d, 0.0302), tw(cx + d * 0.7, cy, 0.0302), tw(cx, cy + d, 0.0302), tw(cx - d * 0.7, cy, 0.0302)])
    # gooseneck barn lamps
    gn = part("Shop_Gooseneck", M["mpaint"], C.GOOSENECK_COLOR)
    inner_p = part("Shop_Gooseneck_Inner", M["mpaint"], (0.85, 0.85, 0.80))
    bulbm = L.emis("Shop_GooseBulb", C.GOOSE_LIGHT, C.GOOSE_BULB_STRENGTH, surface=dict(base=(0.9, 0.88, 0.8), rough=0.1, transmission=0.5))
    bulb = part("Shop_Gooseneck_Bulbs", bulbm)
    streak = part("Shop_RoofSign_Streaks", M["streak"])
    ztop = Z0 + SH + fwid + 0.035
    for i, u in enumerate(C.GOOSE_U):
        x = -u
        base = Vector((x, Y - 0.02, ztop))
        gn.cyl(base, base + Vector((0, 0, 0.02)), 0.05, n=12)
        pts = [base, base + Vector((0, 0, 0.18))]
        for k in range(1, 9):
            a = math.pi * k / 8 * 0.62
            pts.append(base + Vector((0, 0.3 * (1 - math.cos(a)) / (1 - math.cos(math.pi * 0.62)) * 0.62, 0.18 + 0.22 * math.sin(a))))
        tip = pts[-1]
        target = Vector((x, Y, Z0 + SH * 0.45))
        d = (target - tip).normalized()
        sh_c = tip + d * 0.04
        pts.append(sh_c)
        gn.tube(pts, 0.014, n=8)
        q = d.to_track_quat("-Z", "Y")
        Ms = Matrix.Translation(sh_c) @ q.to_matrix().to_4x4()
        prof = [(0.03, 0.0), (0.045, -0.03), (0.09, -0.075), (0.16, -0.125), (0.185, -0.15), (0.19, -0.158)]
        gn.lathe(prof, M=Ms, n=20, cap_top=False)
        inner_p.lathe([(r - 0.004, z - 0.003) for (r, z) in prof[:-1]], M=Ms, n=20)
        gn.cyl(Ms @ Vector((0, 0, 0.0)), Ms @ Vector((0, 0, 0.03)), 0.032, n=10)
        bp = Ms @ Vector((0, 0, -0.07))
        bulb.sphere(bp, 0.032, 10, 8)
        L.spot_light("LGT_Shop_SignLamp_%d" % i, Ms @ Vector((0, 0, -0.09)), d, C.GOOSE_W, C.GOOSE_LIGHT, size_deg=95, blend=0.6,
                     radius=0.03, coll=lights)
        # rust streak on the board under the lamp bracket bolts
        for du in (-0.06, 0.06):
            cx = u + du + rng.uniform(-0.02, 0.02)
            ln = rng.uniform(0.25, 0.6)
            streak.face([tw(cx - 0.01, Z0 + SH - 0.02, 0.0304), tw(cx + 0.01, Z0 + SH - 0.02, 0.0304),
                         tw(cx + 0.018, Z0 + SH - 0.02 - ln, 0.0304), tw(cx - 0.018, Z0 + SH - 0.02 - ln, 0.0304)],
                        [(0, 0), (1, 0), (1, 1), (0, 1)])
    # conduit to the lamps along the top cap
    gn.cyl((-SW / 2, Y - 0.06, ztop + 0.02), (SW / 2, Y - 0.06, ztop + 0.02), 0.012, n=6)


# ============================================================================ front porch props

def buoy_meshes(M):
    body = part("_BuoyBody", M["plastic"])
    prof = [(0.0001, -0.2), (0.03, -0.195), (0.055, -0.17), (0.072, -0.11), (0.078, -0.03), (0.076, 0.06), (0.065, 0.13), (0.04, 0.18),
            (0.016, 0.2), (0.0001, 0.205)]
    body.lathe(prof, n=16)
    band = part("_BuoyBand", M["plastic"])
    band.lathe([(0.0782, -0.03), (0.0795, -0.028), (0.0792, 0.03), (0.0778, 0.032)], n=16)
    band2 = part("_BuoyTip", M["plastic"])
    band2.lathe([(0.066, 0.12), (0.0665, 0.13), (0.045, 0.177), (0.042, 0.181)], n=16)
    stick = part("_BuoyStick", M["paint"])
    stick.cyl((0, 0, -0.26), (0, 0, 0.34), 0.012, n=6)
    meshes = {}
    for k, p in (("body", body), ("band", band), ("tip", band2), ("stick", stick)):
        L.PARTS.pop(p.name)
        meshes[k] = L.part_to_mesh(p)
    return meshes


BUOY_SCHEMES = [
    ((0.95, 0.78, 0.10), (0.75, 0.10, 0.06), (0.06, 0.06, 0.06)),
    ((0.90, 0.90, 0.86), (0.08, 0.22, 0.65), (0.95, 0.42, 0.06)),
    ((0.95, 0.40, 0.05), (0.05, 0.05, 0.05), (0.95, 0.40, 0.05)),
    ((0.12, 0.52, 0.22), (0.92, 0.92, 0.88), (0.12, 0.52, 0.22)),
    ((0.80, 0.10, 0.08), (0.92, 0.92, 0.88), (0.08, 0.22, 0.65)),
    ((0.92, 0.45, 0.62), (0.06, 0.06, 0.06), (0.92, 0.92, 0.88)),
    ((0.10, 0.30, 0.75), (0.95, 0.80, 0.12), (0.10, 0.30, 0.75)),
    ((0.92, 0.92, 0.88), (0.80, 0.10, 0.08), (0.12, 0.52, 0.22)),
]


def place_buoy(meshes, coll, M, scheme, idx, fade):
    def f(c):
        return tuple(min(1.0, x * (1 - fade) + 0.85 * fade) for x in c)
    L.instance("Shop_Buoy_%02d_Body" % idx, meshes["body"], M, coll, f(scheme[0]))
    L.instance("Shop_Buoy_%02d_Band" % idx, meshes["band"], M, coll, f(scheme[1]))
    L.instance("Shop_Buoy_%02d_Tip" % idx, meshes["tip"], M, coll, f(scheme[2]))
    L.instance("Shop_Buoy_%02d_Stick" % idx, meshes["stick"], M, coll, (0.55, 0.48, 0.36))


def build_buoys(C, M, rng, walls, coll):
    meshes = buoy_meshes(M)
    rope = part("Shop_Buoy_Ropes", M["rope"])
    nails = part("Shop_Hardware", M["galv"])
    idx = [0]

    def hang(anchor, drop, tilt_axis, tilt):
        a = Vector(anchor)
        top = a - Vector((0, 0, drop))
        Mr = Matrix.Rotation(math.radians(tilt), 4, tilt_axis)
        Mb = Matrix.Translation(top) @ Mr @ Matrix.Translation((0, 0, -0.34)) @ Matrix.Rotation(rng.uniform(0, 6.28), 4, "Z")
        tip = Mb @ Vector((0, 0, 0.34))
        sag_mid = a.lerp(tip, 0.5) + Vector((0, 0, -0.01))
        rope.tube([a, sag_mid, tip], 0.0055, n=5)
        scheme = BUOY_SCHEMES[idx[0] % len(BUOY_SCHEMES)] if rng.random() < 0.7 else rng.choice(BUOY_SCHEMES)
        place_buoy(meshes, coll, Mb, scheme, idx[0], rng.uniform(0.05, 0.3))
        idx[0] += 1
    Wf = walls["front"]
    # wall cluster between east window and hatch
    for k, (du, dv) in enumerate(((-4.6, 3.02), (-4.3, 2.98), (-4.45, 2.4), (-4.15, 2.45))):
        p = Wf.to_world(du, dv, 0.09)
        nails.cyl(Wf.to_world(du, dv, 0.0), p, 0.004, n=4)
        hang(p, rng.uniform(0.02, 0.12), "X", rng.uniform(-14, 4))
    # wall cluster west of the west window (beside the life ring)
    for (du, dv) in ((5.05, 3.0), (5.35, 2.95), (5.2, 2.35)):
        p = Wf.to_world(du, dv, 0.09)
        nails.cyl(Wf.to_world(du, dv, 0.0), p, 0.004, n=4)
        hang(p, rng.uniform(0.02, 0.1), "X", rng.uniform(-14, 4))
    # bunches hanging from the porch beam in the end spans
    yb = C.HD + C.PORCH_DEPTH
    for xc in (-5.55, 5.55):
        a = Vector((xc, yb, C.BEAM_BOTTOM - 0.02))
        nails.cyl(a + Vector((0, 0, 0.02)), a - Vector((0, 0, 0.02)), 0.006, n=6)
        for j in range(5):
            off = Vector((rng.uniform(-0.12, 0.12), rng.uniform(-0.1, 0.1), 0))
            hang(a + off * 0.3, rng.uniform(0.15, 0.75), rng.choice("XY"), rng.uniform(-10, 10))
    # east side wall, near the shower
    We = walls["east"]
    for (du, dv) in ((3.4, 2.9), (3.7, 2.85), (3.55, 2.3)):
        p = We.to_world(du, dv, 0.09)
        nails.cyl(We.to_world(du, dv, 0.0), p, 0.004, n=4)
        hang(p, rng.uniform(0.02, 0.1), "Y", rng.uniform(-12, 12))


def ice_chest(C, M, W, u0, u1, F, w0=0.08, w1=0.84, h=0.92):
    """White chest ice freezer standing against wall W (u0..u1 along the wall, base at height F)."""
    Mw = W.M
    fz = part("Shop_IceFreezer", M["mpaint"], (0.86, 0.87, 0.85))
    fzd = part("Shop_IceFreezer_Dark", M["rubber"])
    fz.box((u0, F + 0.07, w0), (u1, F + h, w1), M=Mw, bevel=0.03, seg=2)
    fz.box((u0 - 0.01, F + h, w0 - 0.01), (u1 + 0.01, F + h + 0.07, w1 + 0.015), M=Mw, bevel=0.025, seg=2)
    fzd.box((u0 + 0.03, F, w0 + 0.03), (u1 - 0.03, F + 0.075, w1 - 0.03), M=Mw, bevel=0.01)
    fzd.box((u0 + 0.05, F + h - 0.005, w0 + 0.02), (u1 - 0.05, F + h + 0.005, w1 + 0.0), M=Mw)   # lid gasket line
    hw = part("Shop_Hardware", M["galv"])
    hw.box((0.5 * (u0 + u1) - 0.2, F + h + 0.01, w1 + 0.012), (0.5 * (u0 + u1) + 0.2, F + h + 0.05, w1 + 0.04), M=Mw, bevel=0.008)
    for k in range(9):   # compressor grille slots on the side
        vv = F + 0.12 + k * 0.03
        fzd.box((u1 - 0.002, vv, w0 + 0.12), (u1 + 0.003, vv + 0.014, w0 + 0.4), M=Mw)
    ice = part("Shop_IceFreezer_Letters", M["plastic"], (0.06, 0.28, 0.72))
    t = L.text_bm("ICE", "impact", 1.0)
    L.fit_text(t, width=0.95, height=0.36)
    ice.add_bm(t, M=Mw @ L.T(0.5 * (u0 + u1), F + 0.42, w1 + 0.0015))
    t.free()
    t = L.text_bm("BAGGED  ·  BLOCK  ·  CUBED", "din", 1.0)
    L.fit_text(t, width=0.95, height=0.07)
    ice.add_bm(t, M=Mw @ L.T(0.5 * (u0 + u1), F + 0.27, w1 + 0.0015))
    t.free()
    flake = part("Shop_IceFreezer_Flake", M["plastic"], (0.55, 0.78, 0.95))
    for k in range(3):
        a = math.radians(60 * k)
        cx, cy = 0.5 * (u0 + u1), F + 0.66
        d = Vector((math.cos(a), math.sin(a)))
        n = Vector((-d.y, d.x)) * 0.012
        q = [(cx - d.x * 0.09 - n.x, cy - d.y * 0.09 - n.y), (cx + d.x * 0.09 - n.x, cy + d.y * 0.09 - n.y),
             (cx + d.x * 0.09 + n.x, cy + d.y * 0.09 + n.y), (cx - d.x * 0.09 + n.x, cy - d.y * 0.09 + n.y)]
        flake.face([W.to_world(x, y, w1 + 0.002 + k * 0.0003) for (x, y) in q])


def build_front_props(C, M, rng, walls, coll):
    HW, HD, F = C.HW, C.HD, C.FLOOR_Z
    Wf = walls["front"]
    Mw = Wf.M
    # ---- chest ice freezer beside the door (u = -x)
    ice_chest(C, M, Wf, 1.22, 2.5, F)
    hw = part("Shop_Hardware", M["galv"])
    # ---- bench under the west window
    bench = part("Shop_Bench", M["paint"], C.BENCH_COLOR)
    bu0, bu1 = 2.88, 4.32
    for i in range(3):
        w_a = 0.12 + i * 0.13
        bench.box((bu0, F + 0.42, w_a), (bu1, F + 0.45, w_a + 0.115), M=Mw, bevel=0.006)
    for i in range(2):
        bench.box((bu0, F + 0.6 + i * 0.16, 0.1), (bu1, F + 0.72 + i * 0.16, 0.125), M=Mw, bevel=0.006)
    for uu in (bu0 + 0.05, bu1 - 0.1):
        bench.box((uu, F, 0.48), (uu + 0.05, F + 0.42, 0.53), M=Mw, bevel=0.005)
        bench.box((uu, F, 0.1), (uu + 0.05, F + 0.95, 0.15), M=Mw, bevel=0.005)
        bench.box((uu - 0.01, F + 0.62, 0.1), (uu + 0.06, F + 0.66, 0.56), M=Mw, bevel=0.006)
        bench.box((uu, F + 0.45, 0.5), (uu + 0.05, F + 0.62, 0.54), M=Mw, bevel=0.005)
    # ---- two rocking chairs in front of the east window
    for (x, y, rot) in ((2.35, HD + 1.05, -18), (3.55, HD + 1.15, 12)):
        rocker(C, M, rng, Matrix.Translation((x, y, F)) @ L.R("Z", 180 + rot))
    # ---- life ring on the wall west of the west window
    lr_c = Wf.to_world(6.15, 2.15, 0.07)
    wr = part("Shop_LifeRing_White", M["plastic"], (0.90, 0.89, 0.85))
    orr = part("Shop_LifeRing_Orange", M["plastic"], (0.95, 0.36, 0.06))
    R_, r_ = 0.29, 0.055
    ex, ey = Mw.to_3x3() @ Vector((1, 0, 0)), Vector((0, 0, 1))
    for k in range(8):
        pts = []
        for j in range(7):
            a = 2 * math.pi * (k + j / 6) / 8
            pts.append(lr_c + (ex * math.cos(a) + ey * math.sin(a)) * R_)
        (orr if k % 2 == 0 else wr).tube(pts, r_, n=12, caps=False)
    rope = part("Shop_Buoy_Ropes", M["rope"])
    pts = []
    for j in range(49):
        a = 2 * math.pi * j / 48
        rr = R_ + r_ + 0.004 + 0.012 * abs(math.sin(4 * a))
        pts.append(lr_c + (ex * math.cos(a) + ey * math.sin(a)) * rr + Mw.to_3x3() @ Vector((0, 0, 0.012 * math.cos(4 * a))))
    rope.tube(pts[:-1], 0.006, n=5, closed=True)
    hw.cyl(Wf.to_world(6.15, 2.15 + R_ + r_, 0.0), Wf.to_world(6.15, 2.15 + R_ + r_ + 0.01, 0.1), 0.006, n=5)
    # ---- chalkboard between the door and the east window
    cb = part("Shop_Chalkboard", M["chalkboard"])
    cbf = part("Shop_Chalkboard_Frame", M["dock"])
    cu0, cu1, cv0, cv1 = -1.92, -1.18, 1.22, 2.3
    cb.box((cu0, cv0, 0.03), (cu1, cv1, 0.045), M=Mw)
    for (a, b, c, d) in ((cu0 - 0.05, cu0, cv0 - 0.05, cv1 + 0.05), (cu1, cu1 + 0.05, cv0 - 0.05, cv1 + 0.05),
                         (cu0, cu1, cv0 - 0.05, cv0), (cu0, cu1, cv1, cv1 + 0.05)):
        cbf.box((a, c, 0.028), (b, d, 0.06), M=Mw, bevel=0.006)
    cbf.box((cu0, cv0 - 0.08, 0.05), (cu1, cv0 - 0.05, 0.1), M=Mw, bevel=0.004)   # chalk ledge
    chalk = part("Shop_Chalk", M["chalk"])
    lines = [("TODAY", 0.085, "marker"), ("LIVE SHRIMP", 0.06, "chalk"), ("PINFISH", 0.06, "chalk"), ("SQUID", 0.06, "chalk"),
             ("ICE  &  BEER", 0.06, "chalk"), ("tides 6:12a", 0.05, "chalk")]
    v = cv1 - 0.14
    for (txt, hgt, fk) in lines:
        t = L.text_bm(txt, fk, 1.0, res=2)
        L.fit_text(t, width=(cu1 - cu0) * 0.82, height=hgt)
        L.jitter_islands(t, rng, 2.5, 0.003, 0.05)
        chalk.add_bm(t, M=Mw @ L.T(0.5 * (cu0 + cu1) + rng.uniform(-0.03, 0.03), v, 0.0458) @ L.R("Z", rng.uniform(-2.5, 2.5)))
        t.free()
        v -= hgt + 0.08
    # ---- carved wooden fish over the door
    fish = part("Shop_CarvedFish", M["paint"], C.FISH_COLOR)
    fishd = part("Shop_CarvedFish_Detail", M["paint"], (0.12, 0.2, 0.26))
    pts = []
    Lf = 1.15
    for k in range(25):     # top contour nose -> tail root
        t_ = k / 24
        x = -Lf / 2 + t_ * Lf * 0.78
        y = 0.13 * math.sin(math.pi * min(t_ * 1.05, 1.0)) ** 0.8 + 0.01
        pts.append((x, y))
    xr = -Lf / 2 + Lf * 0.78
    pts += [(xr + 0.12, 0.13), (xr + 0.2, 0.15), (xr + 0.14, 0.0), (xr + 0.2, -0.13), (xr + 0.12, -0.11)]
    for k in range(24, -1, -1):
        t_ = k / 24
        x = -Lf / 2 + t_ * Lf * 0.78
        y = -0.10 * math.sin(math.pi * min(t_ * 1.05, 1.0)) ** 0.9 - 0.005
        pts.append((x, y))
    fishM = Mw @ L.T(0.0, 2.93, 0.03) @ L.R("Z", 3)
    fish.prism(pts, 0.0, 0.045, M=fishM, bevel=0.012)
    fish.prism([(0.0, 0.12), (0.12, 0.2), (0.22, 0.2), (0.16, 0.1)], 0.01, 0.035, M=fishM, bevel=0.006)
    fishd.sphere(fishM @ Vector((-0.43, 0.025, 0.048)), 0.017, 8, 6)
    gill = [(-0.36 + 0.02 * math.sin(a), 0.09 * math.cos(a)) for a in [math.pi * (k / 8 - 0.5) for k in range(9)]]
    fishd.tube([fishM @ Vector((x, y, 0.046)) for (x, y) in gill], 0.004, n=4)
    for k in range(9):   # carved scale rows (raised dots)
        for j in range(3):
            fishd.sphere(fishM @ Vector((-0.25 + k * 0.06, -0.05 + j * 0.05, 0.044)), 0.007, 6, 4)
    # ---- potted plants
    for (x, y, sc) in ((1.2, HD + 0.32, 1.0), (-1.18, HD + 0.32, 0.9), (6.55, HD + 3.2, 1.15), (-6.5, HD + 3.25, 1.0)):
        plant(C, M, rng, Vector((x, y, F)), sc)
    # ---- coiled rope by the hatch, bucket, landing nets in the corner
    rope_coil(C, M, rng, Vector((6.2, HD + 0.7, F)))
    bucket(C, M, rng, Vector((4.95, HD + 0.42, F)), (0.92, 0.47, 0.10))
    bucket(C, M, rng, Vector((-2.75, HD + 0.6, F)), (0.88, 0.88, 0.85))
    for k, (bx, by, tx, ty) in enumerate(((6.82, HD + 0.32, 6.86, HD + 0.06), (6.62, HD + 0.36, 6.74, HD + 0.06))):
        landing_net(C, M, rng, Vector((bx, by, F)), Vector((tx, ty, F + 1.95 - k * 0.15)), k)
    # ---- LIVE BAIT board hanging under the hatch counter
    hinfo = Wf.__dict__["hatch"]
    uc = 0.5 * (hinfo["u0"] + hinfo["u1"])
    bv0, bv1 = hinfo["cv"] - 0.47, hinfo["cv"] - 0.13
    lb = part("Shop_LiveBait_Board", M["paint"], (0.88, 0.85, 0.74))
    lb.box((uc - 0.6, bv0, 0.44), (uc + 0.6, bv1, 0.465), M=Mw, bevel=0.006)
    lbf = part("Shop_LiveBait_Frame", M["paint"], C.SIGN_NAVY)
    for (a, b, c, d) in ((uc - 0.62, uc - 0.58, bv0 - 0.02, bv1 + 0.02), (uc + 0.58, uc + 0.62, bv0 - 0.02, bv1 + 0.02),
                         (uc - 0.6, uc + 0.6, bv0 - 0.02, bv0 + 0.01), (uc - 0.6, uc + 0.6, bv1 - 0.01, bv1 + 0.02)):
        lbf.box((a, c, 0.465), (b, d, 0.475), M=Mw, bevel=0.003)
    for su in (-0.45, 0.45):
        hw.cyl(Wf.to_world(uc + su, bv1, 0.455), Wf.to_world(uc + su, hinfo["cv"], 0.44), 0.004, n=4)
    red = part("Shop_LiveBait_Letters", M["signpaint"], C.SIGN_RED)
    t = L.text_bm("Live Bait", "script", 1.0, extrude=0.0005, res=3)
    L.fit_text(t, width=1.0, height=0.24)
    L.jitter_islands(t, rng, 1.5, 0.003, 0.02)
    red.add_bm(t, M=Mw @ L.T(uc, bv0 + 0.07, 0.4665))
    t.free()
    navy = part("Shop_LiveBait_Small", M["signpaint"], C.SIGN_NAVY)
    t = L.text_bm("SHRIMP · CRABS · PINFISH", "clarendon", 1.0, res=2)
    L.fit_text(t, width=0.9, height=0.045)
    navy.add_bm(t, M=Mw @ L.T(uc, bv0 + 0.03, 0.466))
    t.free()
    # bell + order spike on the counter
    hw.lathe([(0.0001, 0.07), (0.02, 0.068), (0.035, 0.04), (0.045, 0.0), (0.05, -0.005)], M=Mw @ L.T(uc + 0.35, hinfo["cv"] + 0.05 + 0.05, 0.25) @ L.R("X", -90), n=12)


def rocker(C, M, rng, Mbase):
    p = part("Shop_Rockers", M["paint"], C.ROCKER_COLOR)
    w, d = 0.56, 0.56
    s = 0.42
    for sx in (-1, 1):
        x = sx * (w / 2 - 0.03)
        pts = []
        for k in range(13):
            t = -0.5 + k / 12
            y = t * 0.86
            z = 0.06 + 0.25 * (t * t) * 1.2 - 0.0
            pts.append(Mbase @ Vector((x, y, z - 0.03)))
        p.tube(pts, 0.022, n=6)
        for (y, top) in ((-0.22, s), (0.24, s + 0.62)):
            p.box((x - 0.02, y - 0.02, 0.03), (x + 0.02, y + 0.02, top), M=Mbase, bevel=0.005)
        p.box((x - 0.03, -0.3, s + 0.2), (x + 0.03, 0.26, s + 0.23), M=Mbase, bevel=0.008)
        p.box((x - 0.018, -0.24, s), (x + 0.018, -0.2, s + 0.2), M=Mbase, bevel=0.004)
    for k in range(5):
        y = -0.24 + k * 0.1
        p.box((-w / 2, y, s - 0.03), (w / 2, y + 0.085, s), M=Mbase, bevel=0.005)
    Mb = Mbase @ L.T(0, 0.24, s) @ L.R("X", -12)
    for k in range(5):
        x = -0.2 + k * 0.1
        p.box((x - 0.03, -0.012, 0.05), (x + 0.03, 0.012, 0.62), M=Mb, bevel=0.005)
    p.box((-w / 2 + 0.02, -0.02, 0.6), (w / 2 - 0.02, 0.02, 0.68), M=Mb, bevel=0.008)
    p.box((-w / 2 + 0.02, -0.02, 0.05), (w / 2 - 0.02, 0.02, 0.1), M=Mb, bevel=0.006)


def plant(C, M, rng, base, sc):
    pot = part("Shop_Pots", M["terracotta"])
    soil = part("Shop_Pots_Soil", M["rubber"])
    leaf = part("Shop_Plants", M["leaf"])
    r0, r1, h = 0.12 * sc, 0.17 * sc, 0.3 * sc
    Mp = Matrix.Translation(base)
    pot.lathe([(0.0001, 0.0), (r0, 0.0), (r0 + 0.004, 0.01), (r1, h - 0.04), (r1 + 0.02, h - 0.04), (r1 + 0.02, h), (r1 - 0.01, h), (r1 - 0.012, h - 0.03), (r0, 0.03), (0.0001, 0.03)], M=Mp, n=18)
    soil.cyl(base + Vector((0, 0, h - 0.04)), base + Vector((0, 0, h - 0.035)), r1 - 0.012, n=18)
    nl = int(16 * sc) + 6
    for k in range(nl):
        az = 2 * math.pi * k / nl + rng.uniform(-0.2, 0.2)
        el = math.radians(rng.uniform(25, 75))
        ln = rng.uniform(0.3, 0.55) * sc
        wd = rng.uniform(0.035, 0.06) * sc
        d = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        side = Vector((-math.sin(az), math.cos(az), 0))
        o = base + Vector((0, 0, h - 0.04))
        pts = []
        for j in range(6):
            t = j / 5
            p_ = o + d * ln * t + Vector((0, 0, -0.25 * ln * t * t))
            ww = wd * (1 - t) ** 0.7 * (0.6 + 0.4 * math.sin(math.pi * min(t * 2, 1)))
            pts.append((p_ - side * ww, p_ + side * ww))
        for j in range(5):
            a0, b0 = pts[j]; a1, b1 = pts[j + 1]
            mid0 = (a0 + b0) / 2 + Vector((0, 0, 0.006))
            mid1 = (a1 + b1) / 2 + Vector((0, 0, 0.006))
            leaf.face([a0, mid0, mid1, a1], smooth=True)
            leaf.face([mid0, b0, b1, mid1], smooth=True)


def rope_coil(C, M, rng, base):
    rope = part("Shop_Buoy_Ropes", M["rope"])
    pts = []
    turns = 6
    for k in range(turns * 24 + 1):
        a = 2 * math.pi * k / 24
        r = 0.07 + 0.026 * k / 24
        pts.append(base + Vector((r * math.cos(a), r * math.sin(a), 0.013)))
    for k in range(4 * 24 + 1):
        a = 2 * math.pi * k / 24 + 0.4
        r = 0.20 - 0.028 * k / 24
        pts.append(base + Vector((r * math.cos(a), r * math.sin(a), 0.036)))
    pts.append(pts[-1] + Vector((0.3, 0.15, -0.02)))
    pts.append(pts[-1] + Vector((0.35, -0.05, -0.012)))
    rope.tube(pts, 0.012, n=6)


def bucket(C, M, rng, base, color):
    b = part("Shop_Bucket_%d" % int(base.x * 100), M["plastic"], color)
    Mb = Matrix.Translation(base)
    b.lathe([(0.0001, 0.0), (0.135, 0.0), (0.14, 0.01), (0.162, 0.33), (0.172, 0.335), (0.172, 0.36), (0.16, 0.36), (0.152, 0.34), (0.128, 0.02), (0.0001, 0.02)], M=Mb, n=20)
    hw = part("Shop_Hardware", M["galv"])
    pts = [base + Vector((0.165 * math.cos(a), 0.0, 0.34 + 0.16 * math.sin(a) * 0.9)) for a in [math.pi * k / 12 for k in range(13)]]
    hw.tube(pts, 0.003, n=4)


def landing_net(C, M, rng, base, top, k):
    pole = part("Shop_Nets_Pole", M["galv"])
    net = part("Shop_Nets_Mesh", M["netting"])
    pole.cyl(base, top, 0.014, n=8)
    d = (top - base).normalized()
    up = d
    side = up.cross(Vector((0, 1, 0))).normalized()
    fwd = side.cross(up)
    c = top + up * 0.22
    ring = []
    for j in range(25):
        a = 2 * math.pi * j / 24
        ring.append(c + (side * math.cos(a) * 0.22 + up * math.sin(a) * 0.22))
    pole.tube(ring[:-1], 0.008, n=6, closed=True)
    # bag hanging toward the wall
    rows = []
    for i in range(6):
        t = i / 5
        rr = 0.22 * (1 - t * 0.75)
        cc = c + fwd * (-0.25 * t) + Vector((0, 0, -0.18 * t * t))
        rows.append([cc + (side * math.cos(2 * math.pi * j / 16) * rr + up * math.sin(2 * math.pi * j / 16) * rr) for j in range(17)])
    for i in range(5):
        for j in range(16):
            net.face([rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]], [(j / 16, i / 5), ((j + 1) / 16, i / 5), ((j + 1) / 16, (i + 1) / 5), (j / 16, (i + 1) / 5)])
    grip = part("Shop_Nets_Grip", M["rubber"])
    grip.cyl(base + d * 0.02, base + d * 0.3, 0.018, n=8)


# ============================================================================ back + side props

def build_back_props(C, M, rng, walls, coll):
    HW, HD, F = C.HW, C.HD, C.FLOOR_Z
    Wb = walls["back"]
    Mw = Wb.M
    hw = part("Shop_Hardware", M["galv"])
    # ---- air conditioner on wall brackets
    ac = part("Shop_AC", M["mpaint"], (0.74, 0.72, 0.64))
    acd = part("Shop_AC_Dark", M["mpaint"], (0.05, 0.05, 0.05))
    au0, au1, av0, av1, aw0, aw1 = 1.55, 2.4, 1.0, 1.62, 0.1, 0.44
    ac.box((au0, av0, aw0), (au1, av1, aw1), M=Mw, bevel=0.012)
    acd.cyl(Wb.to_world(0.5 * (au0 + au1), 0.5 * (av0 + av1), aw1 - 0.01), Wb.to_world(0.5 * (au0 + au1), 0.5 * (av0 + av1), aw1 + 0.001), 0.26, n=24)
    for r in (0.08, 0.14, 0.2, 0.26):
        pts = [Wb.to_world(0.5 * (au0 + au1) + r * math.cos(a), 0.5 * (av0 + av1) + r * math.sin(a), aw1 + 0.006) for a in [2 * math.pi * k / 32 for k in range(32)]]
        hw.tube(pts, 0.0028, n=4, closed=True)
    for a in range(4):
        ang = a * math.pi / 2 + 0.3
        hw.cyl(Wb.to_world(0.5 * (au0 + au1), 0.5 * (av0 + av1), aw1 + 0.006),
               Wb.to_world(0.5 * (au0 + au1) + 0.27 * math.cos(ang), 0.5 * (av0 + av1) + 0.27 * math.sin(ang), aw1 + 0.006), 0.003, n=4)
    for k in range(12):
        acd.box((au0 - 0.002, av0 + 0.06 + k * 0.042, aw0 + 0.04), (au0 + 0.002, av0 + 0.08 + k * 0.042, aw1 - 0.04), M=Mw)
    for uu in (au0 + 0.12, au1 - 0.12):
        hw.box((uu - 0.02, av0 - 0.04, 0.02), (uu + 0.02, av0, 0.5), M=Mw)
        hw.box((uu - 0.02, av0 - 0.45, 0.02), (uu + 0.02, av0, 0.06), M=Mw)
        hw.cyl(Wb.to_world(uu, av0 - 0.4, 0.04), Wb.to_world(uu, av0 - 0.02, 0.46), 0.012, n=4)
    cu = part("Shop_Copper", M["mpaint"], (0.55, 0.28, 0.14))
    cu.tube([Wb.to_world(au0 + 0.05, av0 + 0.3, aw0 + 0.1), Wb.to_world(au0 - 0.12, av0 + 0.3, aw0 + 0.05), Wb.to_world(au0 - 0.15, av0 + 0.3, 0.03), Wb.to_world(au0 - 0.15, av0 + 0.3, -0.05)], 0.01, n=6)
    ins = part("Shop_AC_Lines", M["rubber"])
    ins.tube([Wb.to_world(au0 + 0.05, av0 + 0.2, aw0 + 0.1), Wb.to_world(au0 - 0.2, av0 + 0.2, aw0 + 0.05), Wb.to_world(au0 - 0.22, av0 + 0.2, -0.05)], 0.016, n=6)
    # condensate drip stain under the unit
    decals_rust(C, M, rng, Wb, [(au0 + 0.12, av0 - 0.45, 0.04, 0.6), (au1 - 0.12, av0 - 0.45, 0.04, 0.55), (0.5 * (au0 + au1), av0, 0.08, 0.5)])
    # ---- electric meter + disconnect + conduit to a roof mast
    mu, mv = -0.3, 1.45
    hw.box((mu - 0.14, mv - 0.2, 0.01), (mu + 0.14, mv + 0.2, 0.12), M=Mw, bevel=0.01)
    glass = part("Shop_Glass", M["glass"])
    glass.cyl(Wb.to_world(mu, mv + 0.04, 0.12), Wb.to_world(mu, mv + 0.04, 0.24), 0.082, n=18)
    glass.sphere(Wb.to_world(mu, mv + 0.04, 0.24), 0.082, 18, 6, scale=(1, 1, 0.3), M=Mw.to_3x3().to_4x4())
    face = part("Shop_Meter_Face", M["mpaint"], (0.85, 0.84, 0.8))
    face.cyl(Wb.to_world(mu, mv + 0.04, 0.13), Wb.to_world(mu, mv + 0.04, 0.17), 0.07, n=16)
    dis = part("Shop_Disconnect", M["mpaint"], (0.55, 0.57, 0.55))
    dis.box((mu + 0.25, mv - 0.25, 0.01), (mu + 0.5, mv + 0.1, 0.13), M=Mw, bevel=0.01)
    hw.tube([Wb.to_world(mu, mv + 0.2, 0.06), Wb.to_world(mu, C.WALL_TOP - 0.25, 0.06), Wb.to_world(mu, C.WALL_TOP - 0.05, 0.25),
             Wb.to_world(mu, 4.55, 0.6)], 0.026, n=8)
    hw.tube([Wb.to_world(mu, 4.55, 0.6), Wb.to_world(mu, 4.75, 0.6), Wb.to_world(mu, 4.82, 0.66), Wb.to_world(mu, 4.8, 0.74)], 0.032, n=8)
    hw.tube([Wb.to_world(mu + 0.12, mv - 0.2, 0.06), Wb.to_world(mu + 0.12, 0.3, 0.06), Wb.to_world(mu + 0.12, -0.2, 0.06)], 0.02, n=8)
    hw.tube([Wb.to_world(mu + 0.14, mv, 0.06), Wb.to_world(mu + 0.3, mv, 0.06)], 0.015, n=6)
    for vv in (2.0, 2.7, 3.2):
        hw.box((mu - 0.04, vv - 0.012, 0.0), (mu + 0.04, vv + 0.012, 0.09), M=Mw)
    decals_rust(C, M, rng, Wb, [(mu - 0.1, mv - 0.2, 0.03, 0.5), (mu + 0.08, mv - 0.2, 0.025, 0.3), (mu, 2.0, 0.02, 0.35), (mu, 2.7, 0.02, 0.3)])
    # ---- propane tank (100 lb) on a paver at the east back corner
    pr = part("Shop_Propane", M["mpaint"], (0.88, 0.88, 0.86))
    px, py = HW - 0.45, -HD - 0.32
    Mp = Matrix.Translation((px, py, 0.05))
    pr.lathe([(0.0001, 0.0), (0.15, 0.0), (0.17, 0.04), (0.185, 0.12), (0.185, 1.02), (0.16, 1.12), (0.09, 1.17), (0.0001, 1.18)], M=Mp, n=24)
    pr.lathe([(0.12, 1.12), (0.125, 1.32), (0.13, 1.32), (0.125, 1.12)], M=Mp, n=24)
    pr.cyl((px, py, 0.0), (px, py, 0.06), 0.19, n=24)
    hw.cyl((px, py, 1.2), (px, py, 1.27), 0.02, n=8)
    hw.cyl((px - 0.05, py, 1.25), (px + 0.05, py, 1.25), 0.025, n=8)
    conc = part("Shop_Concrete", M["concrete"])
    conc.box((px - 0.3, py - 0.3, -0.02), (px + 0.3, py + 0.3, 0.05), bevel=0.01)
    cu.tube([(px, py, 1.25), (px, py + 0.1, 1.3), (px, -HD - 0.05, 1.0), (px - 0.1, -HD - 0.04, 0.55), (px - 0.1, -HD + 0.02, 0.55)], 0.006, n=5)
    hw.tube([(px - 0.2, -HD - 0.01, 0.9), (px - 0.1, py - 0.15, 0.85), (px + 0.1, py - 0.2, 0.85), (px + 0.2, -HD - 0.01, 0.9)], 0.004, n=4)
    # ---- spigot + hose reel cart
    su, sv = -1.4, 0.72
    hw.cyl(Wb.to_world(su, sv, 0.0), Wb.to_world(su, sv, 0.08), 0.012, n=8)
    hw.cyl(Wb.to_world(su, sv, 0.08), Wb.to_world(su, sv - 0.06, 0.09), 0.012, n=8)
    hw.cyl(Wb.to_world(su, sv + 0.02, 0.06), Wb.to_world(su, sv + 0.06, 0.06), 0.025, n=8)
    reel = part("Shop_HoseReel", M["mpaint"], (0.12, 0.30, 0.16))
    hose = part("Shop_Hose", M["plastic"], (0.12, 0.42, 0.15))
    rx, ry, rz = -1.65, -HD - 0.5, 0.42
    for sx in (-1, 1):
        reel.tube([(rx + sx * 0.22, ry + 0.25, 0.0), (rx + sx * 0.22, ry, rz), (rx + sx * 0.22, ry + 0.1, 0.85)], 0.012, n=6)
        reel.cyl((rx + sx * 0.2, ry, rz), (rx + sx * 0.18, ry, rz), 0.2, n=20)
    reel.cyl((rx - 0.22, ry, rz), (rx + 0.22, ry, rz), 0.015, n=6)
    reel.cyl((rx - 0.22, ry + 0.25, 0.06), (rx + 0.22, ry + 0.25, 0.06), 0.06, n=12)
    pts = []
    for k in range(9 * 20 + 1):
        a = 2 * math.pi * k / 20
        xh = rx - 0.16 + 0.32 * k / (9 * 20)
        r = 0.11 + 0.012 * (k % 40) / 40
        pts.append(Vector((xh, ry + r * math.cos(a), rz + r * math.sin(a))))
    pts += [Vector((rx + 0.2, ry - 0.05, rz + 0.12)), Wb.to_world(su - 0.25, 0.2, 0.25), Wb.to_world(su, sv - 0.06, 0.09)]
    hose.tube(pts, 0.009, n=6)
    # ---- big faded painted letters "BAIT" across the siding (white with a red drop shadow)
    lettering_on_siding(C, M, rng, Wb, "BAIT", "clarendon", C.BACK_LETTERS_U, C.BACK_LETTERS_V, C.BACK_LETTERS_W, C.BACK_LETTERS_H)


def lettering_on_siding(C, M, rng, W, text, fontkey, uc, v0, width, height):
    t = L.text_bm(text, fontkey, 1.0, res=4, spacing=1.06)
    L.fit_text(t, width=width, height=height)
    L.jitter_islands(t, rng, 0.8, 0.012, 0.01)
    tris = []
    bmesh.ops.triangulate(t, faces=t.faces[:])
    for f in t.faces:
        tris.append([(uc + v.co.x, v0 + v.co.y) for v in f.verts])
    t.free()
    let = part("Shop_WallLetters", M["wallpaint"], C.BACK_LETTER_COLOR)
    sh = part("Shop_WallLetters_Shadow", M["wallpaint"], C.BACK_SHADOW_COLOR)
    W.project(let, [[(u, v) for (u, v) in tri] for tri in tris], eps=0.0026)
    W.project(sh, [[(u + 0.06, v - 0.06) for (u, v) in tri] for tri in tris], eps=0.0018)


def build_side_props(C, M, rng, walls, coll):
    HW, HD, F = C.HW, C.HD, C.FLOOR_Z
    We = walls["east"]
    hw = part("Shop_Hardware", M["galv"])
    # ---- outdoor shower on the east wall (u = +y)
    su = 2.6
    hw.tube([We.to_world(su, 0.25, 0.05), We.to_world(su, 2.3, 0.05), We.to_world(su, 2.4, 0.12), We.to_world(su, 2.4, 0.45)], 0.014, n=8)
    hw.lathe([(0.012, 0.0), (0.02, -0.02), (0.075, -0.05), (0.08, -0.06), (0.0001, -0.062)], M=Matrix.Translation(We.to_world(su, 2.4, 0.47)), n=16)
    for vv in (0.6, 1.3, 2.0):
        hw.box((su - 0.03, vv - 0.01, 0.0), (su + 0.03, vv + 0.01, 0.07), M=We.M)
    valve = part("Shop_Shower_Valve", M["mpaint"], (0.75, 0.08, 0.06))
    valve.cyl(We.to_world(su, 1.2, 0.07), We.to_world(su, 1.2, 0.11), 0.045, n=12)
    pal = part("Shop_Shower_Pallet", M["dock"])
    for k in range(6):
        pal.box((HW + 0.12, su - 0.42 + k * 0.145, 0.06), (HW + 0.92, su - 0.42 + k * 0.145 + 0.12, 0.09), bevel=0.004)
    for yy in (su - 0.4, su + 0.38):
        pal.box((HW + 0.12, yy - 0.04, 0.0), (HW + 0.92, yy + 0.04, 0.06))
    # ---- galvanised rain cistern on a timber stand at the east back corner (fed by the downpipe)
    tx, ty = C.TANK_POS
    stand = part("Shop_Tank_Stand", M["dock"])
    stand.box((tx - 0.6, ty - 0.6, 0.62), (tx + 0.6, ty + 0.6, 0.68), bevel=0.005)
    for sx in (-1, 1):
        for sy in (-1, 1):
            stand.box((tx + sx * 0.52 - 0.05, ty + sy * 0.52 - 0.05, 0.0), (tx + sx * 0.52 + 0.05, ty + sy * 0.52 + 0.05, 0.62), bevel=0.005)
    tank = part("Shop_Tank", M["galv"])
    Mt = Matrix.Translation((tx, ty, 0.68))
    prof = [(0.0001, 0.0), (0.54, 0.0)]
    for k in range(9):
        z = 0.02 + k * 0.17
        prof += [(0.54, z), (0.555, z + 0.04), (0.54, z + 0.08)]
    prof += [(0.54, 1.52), (0.5, 1.56), (0.08, 1.7), (0.0001, 1.71)]
    tank.lathe(prof, M=Mt, n=32)
    hw.cyl((tx + 0.5, ty, 0.82), (tx + 0.64, ty, 0.82), 0.015, n=8)
    hw.cyl((tx + 0.64, ty, 0.82), (tx + 0.64, ty, 0.75), 0.015, n=8)
    st = part("Shop_Tank_Streaks", M["streak"])
    for k in range(10):
        a = rng.uniform(0, 6.28)
        z0 = rng.uniform(0.9, 2.1)
        ln = rng.uniform(0.2, 0.7)
        wd = rng.uniform(0.02, 0.05)
        n = Vector((math.cos(a), math.sin(a), 0))
        s = Vector((-n.y, n.x, 0))
        c = Vector((tx, ty, 0)) + n * 0.558
        st.face([c - s * wd / 2 + Vector((0, 0, z0)), c + s * wd / 2 + Vector((0, 0, z0)), c + s * wd + Vector((0, 0, z0 - ln)), c - s * wd + Vector((0, 0, z0 - ln))],
                [(0, 0), (1, 0), (1, 1), (0, 1)])


# ============================================================================ weathering decals

def decals_rust(C, M, rng, W, items):
    p = part("Shop_Wall_Streaks", M["streak"])
    for (u, v, wd, ln) in items:
        ln *= rng.uniform(0.8, 1.2)
        tris = [[(u - wd / 2, v), (u + wd / 2, v), (u + wd * 0.9, v - ln)], [(u - wd / 2, v), (u + wd * 0.9, v - ln), (u - wd * 0.9, v - ln)]]

        def uvf(uu, vv, u=u, v=v, wd=wd, ln=ln):
            return ((uu - (u - wd)) / (2 * wd), (v - vv) / ln)
        W.project(p, tris, eps=0.0032, uv_fn=uvf)


def build_weathering(C, M, rng, walls):
    dirt = part("Shop_Wall_Dirt", M["dirt"])
    peel = part("Shop_Wall_Peel", M["bare"])
    for key, W in walls.items():
        hl = W.hl
        ivs = [(-hl, hl)]
        for o in W.ops:
            if o["kind"] in ("door", "screendoor"):
                ivs = SB.subtract(ivs, o["u0"] - SB.CW, o["u1"] + SB.CW)
        h = 0.75 if key != "front" else 0.35
        for (a, b) in ivs:
            x = a
            while x < b - 0.01:
                xb = min(x + 1.0, b)
                v0, v1 = C.SKIRT[0], C.SKIRT[0] + h * rng.uniform(0.8, 1.2)
                tris = [[(x, v0), (xb, v0), (xb, v1)], [(x, v0), (xb, v1), (x, v1)]]
                W.project(dirt, tris, eps=0.0034, uv_fn=lambda uu, vv, v0=v0, v1=v1: (uu, (vv - v0) / (v1 - v0)))
                x = xb
        # peeling patches on the weather side
        npatch = C.PEEL_WEATHER if key in C.WEATHER_WALLS else C.PEEL_OTHER
        rects = W.cut_rects()
        top = SB.siding_top(C, key)
        made, tries = 0, 0
        while made < npatch and tries < 200:
            tries += 1
            cu = rng.uniform(-hl + 0.3, hl - 0.3)
            cv = rng.uniform(0.6, top - 0.2)
            r = rng.uniform(0.04, 0.12)
            if any(a - r < cu < b + r and v0 - r < cv < v1 + r for (a, b, v0, v1) in rects):
                continue
            poly = L.blob(cu, cv, r, rng, n=20, rough=0.55, aspect=rng.uniform(2.0, 4.0))
            tris = [[(cu, cv), poly[i], poly[(i + 1) % len(poly)]] for i in range(len(poly))]
            W.project(peel, tris, eps=0.0022)
            made += 1
    # rust streaks under shutter hinges + window sills
    for key, W in walls.items():
        for o in W.ops:
            if o["kind"] == "window":
                items = [(o["u0"] - SB.CW - 0.03, o["v0"] - 0.05, 0.03, rng.uniform(0.2, 0.6)),
                         (o["u1"] + SB.CW + 0.03, o["v0"] - 0.05, 0.03, rng.uniform(0.2, 0.5))]
                if o.get("shutter"):
                    uc = 0.5 * (o["u0"] + o["u1"])
                    sw = (o["u1"] - o["u0"]) + 2 * SB.CW + 0.06
                    items += [(uc + s * sw * 0.3, o["v1"] + 0.12, 0.025, rng.uniform(0.15, 0.35)) for s in (-1, 1)]
                decals_rust(C, M, rng, W, items)


# ============================================================================ lot-side practicals (back wall)

def gooseneck(C, gn, inner, bulb, W, u, v, reach, rise, target, name, energy, color, lights, size_deg=100):
    """Wall-mounted barn gooseneck on wall W at (u, v): arm rises, arcs out by `reach`, shade aims at `target`."""
    R3 = W.M.to_3x3()
    up, out = Vector((0, 0, 1)), (R3 @ Vector((0, 0, 1))).normalized()
    base = W.to_world(u, v, 0.0)
    gn.cyl(base, base + out * 0.03, 0.055, n=14)                     # wall flange
    p0 = base + out * 0.03
    pts = [p0, p0 + out * 0.05]
    for k in range(1, 9):
        a = math.pi * k / 8 * 0.62
        f = (1 - math.cos(a)) / (1 - math.cos(math.pi * 0.62))
        pts.append(p0 + out * (0.05 + (reach - 0.05) * f) + up * (rise * math.sin(a) / math.sin(math.pi * 0.62) if k < 8 else rise * 0.85))
    tip = pts[-1]
    d = (Vector(target) - tip).normalized()
    sh_c = tip + d * 0.04
    pts.append(sh_c)
    gn.tube(pts, 0.013, n=8)
    q = d.to_track_quat("-Z", "Y")
    Ms = Matrix.Translation(sh_c) @ q.to_matrix().to_4x4()
    prof = [(0.03, 0.0), (0.045, -0.03), (0.08, -0.07), (0.14, -0.11), (0.165, -0.135), (0.17, -0.142)]
    gn.lathe(prof, M=Ms, n=20, cap_top=False)
    inner.lathe([(r - 0.004, z - 0.003) for (r, z) in prof[:-1]], M=Ms, n=20)
    gn.cyl(Ms @ Vector((0, 0, 0.0)), Ms @ Vector((0, 0, 0.03)), 0.032, n=10)
    bulb.sphere(Ms @ Vector((0, 0, -0.065)), 0.03, 10, 8)
    L.spot_light(name, Ms @ Vector((0, 0, -0.085)), d, energy, color, size_deg=size_deg, blend=0.7, radius=0.04, coll=lights)


def build_lot_lights(C, M, rng, walls, lights):
    """Modest practicals on the car-park (back) wall so the shop reads from the lot and the highway at dusk:
    a caged jelly-jar beside the service door, a gooseneck over a second ice chest, and a small DOCK neon arrow (pointing east, toward the dock)."""
    Wb = walls["back"]
    R3 = Wb.M.to_3x3()
    out = (R3 @ Vector((0, 0, 1))).normalized()
    # ---- second ice chest on the gravel under the back window
    iu0, iu1 = C.LOT_ICE_U
    ice_chest(C, M, Wb, iu0, iu1, 0.035)
    pal = part("Shop_Steps", M["dock"])      # it sits on two scrap boards so it doesn't rock on the gravel
    for dw in (0.12, 0.66):
        pal.box((iu0 - 0.04, 0.0, dw), (iu1 + 0.05, 0.035, dw + 0.11), M=Wb.M, bevel=0.003)
    # ---- caged jelly-jar wall light beside the service door
    lu, lv = C.LOT_DOOR_LAMP
    glm = L.emis("Shop_LotLamp", C.LOT_LIGHT, C.LOT_GLOBE_STRENGTH, surface=dict(base=(0.9, 0.88, 0.8), rough=0.25, transmission=0.4))
    globe = part("Shop_LotLamp_Glass", glm)
    cage = part("Shop_LotLamp_Metal", M["mpaint"], BLACK)
    cage.box((lu - 0.06, lv - 0.02, 0.0), (lu + 0.06, lv + 0.16, 0.03), M=Wb.M, bevel=0.008)      # wall box
    c = Wb.to_world(lu, lv + 0.07, 0.14)
    cage.cyl(Wb.to_world(lu, lv + 0.07, 0.03), c, 0.03, n=10)                                       # arm
    cage.cyl(c + Vector((0, 0, 0.03)), c - Vector((0, 0, 0.0)), 0.06, n=14)                        # holder cap
    zc = c.z
    globe.lathe([(0.0001, zc - 0.19), (0.035, zc - 0.185), (0.05, zc - 0.15), (0.053, zc - 0.09), (0.046, zc - 0.03), (0.042, zc - 0.005)],
                n=14, cap_bot=True, M=Matrix.Translation((c.x, c.y, 0.0)))
    for k in range(4):
        a = 2 * math.pi * k / 4 + 0.4
        ca, sa = math.cos(a), math.sin(a)
        cage.tube([(c.x + 0.045 * ca, c.y + 0.045 * sa, zc - 0.005), (c.x + 0.06 * ca, c.y + 0.06 * sa, zc - 0.1),
                   (c.x + 0.042 * ca, c.y + 0.042 * sa, zc - 0.18), (c.x, c.y, zc - 0.198)], 0.003, n=4)
    for zz in (zc - 0.06, zc - 0.13):
        rr = 0.058 if zz > zc - 0.1 else 0.054
        cage.tube([(c.x + rr * math.cos(t), c.y + rr * math.sin(t), zz) for t in [2 * math.pi * j / 16 for j in range(16)]], 0.0025, n=4, closed=True)
    L.area_light("LGT_Shop_Lot_DoorLamp", Vector((c.x, c.y, zc - 0.21)), (0, 0, -1), 0.12, None, C.LOT_DOOR_W, C.LOT_LIGHT,
                 shape="DISK", coll=lights)
    L.area_light("LGT_Shop_Lot_DoorLamp_Up", Vector((c.x, c.y, zc + 0.04)) + out * 0.02, (0, 0, 1), 0.08, None, C.LOT_DOOR_W * 0.15,
                 C.LOT_LIGHT, shape="DISK", coll=lights)                                               # faint scallop above
    # ---- gooseneck over the ice chest
    gn = part("Shop_Gooseneck", M["mpaint"], C.GOOSENECK_COLOR)
    inner = part("Shop_Gooseneck_Inner", M["mpaint"], (0.85, 0.85, 0.80))
    gbm = L.emis("Shop_LotGooseBulb", C.LOT_LIGHT, C.LOT_GLOBE_STRENGTH * 2.0, surface=dict(base=(0.9, 0.88, 0.8), rough=0.1, transmission=0.5))
    gbulb = part("Shop_LotGoose_Bulb", gbm)
    gu = 0.5 * (iu0 + iu1)
    gooseneck(C, gn, inner, gbulb, Wb, gu, C.LOT_GOOSE_V, 0.5, 0.2, Wb.to_world(gu, 0.55, 1.0), "LGT_Shop_Lot_Gooseneck",
              C.LOT_GOOSE_W, C.LOT_LIGHT, lights, size_deg=120)
    # ---- small neon "DOCK" with an arrow, on a raceway
    nu, nv = C.LOT_NEON
    tw = lambda x, y, w, nu=nu, nv=nv: Wb.to_world(nu + x, nv + y, w)
    neon_sign(C, M, rng, "Dock", tw, [("DOCK", 0.22, 0.09, "Blue", C.NEON_BLUE)], (1.06, 0.54), 0.105, back_off=0.06, raceway=True)
    hw = part("Shop_Neon_Hardware", M["mpaint"], BLACK)
    clear = part("Shop_Neon_Clear", M["acrylic"])
    prt = part("Shop_Neon_Dock_Amber", neon_mat("Amber", C.NEON_AMBER, C))
    ay = -0.15
    # the dock (deck opening at x=+5) is reached round the east end: +x is the viewer's right on the back wall (u = +x)
    arrow = [[(-0.42, ay), (0.37, ay)], L.round_corners([(0.26, ay + 0.085), (0.4, ay), (0.26, ay - 0.085)], 0.01)]
    neon_tubes(C, prt, arrow, tw, 0.105, 0.045, rng, hw, clear)
    L.area_light("LGT_Shop_Lot_Neon", Wb.to_world(nu, nv - 0.05, 0.4), R3 @ Vector((0, -0.6, 1)), 0.8, 0.35, C.LOT_NEON_W,
                 (0.35, 0.45, 1.0), coll=lights)
