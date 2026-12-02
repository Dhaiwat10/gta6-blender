"""AST_ShopRoadSign: ~6 m roadside pole sign for Heron's Bait & Tackle. Origin = pole base at ground.
Double-faced (faces toward +Y and -Y), long axis along X."""
import math

from mathutils import Matrix, Vector

import shop_lib as L
from shop_lib import part


def build_roadsign(C, M, rng, lights):
    R = C.RS
    pole = part("RS_Pole", M["mpaint"], R["POLE_COLOR"])
    dark = part("RS_Cabinet", M["mpaint"], R["CABINET_COLOR"])
    hw = part("RS_Hardware", M["galv"])
    conc = part("RS_Footing", M["concrete"])
    streak = part("RS_Streaks", M["streak"])
    # pole + footing + base plate
    conc.cyl((0, 0, -0.1), (0, 0, 0.14), 0.32, n=20)
    hw.box((-0.2, -0.2, 0.14), (0.2, 0.2, 0.165), bevel=0.006)
    for sx in (-1, 1):
        for sy in (-1, 1):
            hw.cyl((sx * 0.15, sy * 0.15, 0.16), (sx * 0.15, sy * 0.15, 0.21), 0.014, n=6)
    ptop = R["CAB_Z0"] + 0.4
    pole.cyl((0, 0, 0.16), (0, 0, ptop), R["POLE_R"], n=20)
    pole.cyl((0, 0, 0.16), (0, 0, 0.45), R["POLE_R"] + 0.012, n=20)   # base sleeve
    # rust streaks running down the pole from the sign hardware
    for k in range(8):
        a = rng.uniform(0, 2 * math.pi)
        z0 = rng.choice([R["CAB_Z0"] - 0.02, R["ARROW_Z"] - 0.3, R["BOARD_Z0"] - 0.05])
        ln = rng.uniform(0.3, 1.2)
        n = Vector((math.cos(a), math.sin(a), 0))
        s = Vector((-n.y, n.x, 0))
        c = n * (R["POLE_R"] + 0.002)
        wd = rng.uniform(0.02, 0.05)
        streak.face([c - s * wd / 2 + Vector((0, 0, z0)), c + s * wd / 2 + Vector((0, 0, z0)), c + s * wd + Vector((0, 0, z0 - ln)), c - s * wd + Vector((0, 0, z0 - ln))],
                    [(0, 0), (1, 0), (1, 1), (0, 1)])

    # ---------------------------------------------------------------- lit cabinet
    W, H, D = R["CAB_W"], R["CAB_H"], R["CAB_D"]
    z0 = R["CAB_Z0"]
    zc = z0 + H / 2
    dark.box((-W / 2, -D / 2, z0), (W / 2, D / 2, z0 + H), bevel=0.03, seg=2)
    dark.box((-W / 2 - 0.04, -D / 2 - 0.03, z0 + H), (W / 2 + 0.04, D / 2 + 0.03, z0 + H + 0.05), bevel=0.012)
    dark.box((-0.25, -D / 2 + 0.02, z0 - 0.12), (0.25, D / 2 - 0.02, z0), bevel=0.01)     # pole saddle
    face_m = L.emis("RS_Face", R["FACE_LIGHT"], R["FACE_STRENGTH"], surface=dict(base=(0.86, 0.85, 0.80), rough=0.3))
    red_m = L.emis("RS_FaceRed", R["RED"], R["FACE_STRENGTH"] * 0.25, surface=dict(base=(0.55, 0.06, 0.04), rough=0.3))
    navy_m = L.emis("RS_FaceNavy", R["NAVY"], R["FACE_STRENGTH"] * 0.04, surface=dict(base=(0.04, 0.09, 0.22), rough=0.3))
    teal_m = L.emis("RS_FaceTeal", R["TEAL"], R["FACE_STRENGTH"] * 0.3, surface=dict(base=(0.08, 0.45, 0.42), rough=0.3))
    face = part("RS_Face", face_m)
    red = part("RS_Face_Red", red_m)
    navy = part("RS_Face_Navy", navy_m)
    teal = part("RS_Face_Teal", teal_m)
    neon_m = L.emis("Shop_Neon_RSPink", R["NEON"], C.NEON_STRENGTH, surface=dict(base=(0.9, 0.6, 0.7), rough=0.06, transmission=0.55), facing=True)
    neon = part("RS_Neon", neon_m)
    fw, fh = W - 0.16, H - 0.16
    for side in (1, -1):
        # face frame: u right as seen by the viewer on that side
        Mf = L.frame((0, side * (D / 2), 0), (-side, 0, 0), (0, 0, 1), (0, side, 0))

        def tw(u, v, w, Mf=Mf):
            return Mf @ Vector((u, v, w))
        face.box((-fw / 2, zc - fh / 2, -0.01), (fw / 2, zc + fh / 2, 0.006), M=Mf)
        # retainer frame
        for (a, b, c, d) in ((-W / 2, -fw / 2, z0, z0 + H), (fw / 2, W / 2, z0, z0 + H), (-fw / 2, fw / 2, z0, zc - fh / 2), (-fw / 2, fw / 2, zc + fh / 2, z0 + H)):
            dark.box((a, c, 0.0), (b, d, 0.03), M=Mf, bevel=0.006)
        # graphics
        teal.box((-fw / 2, zc - 0.09, 0.0065), (fw / 2, zc - 0.03, 0.0075), M=Mf)
        t = L.text_bm("HERON'S", "clarendon", 1.0, res=3, spacing=1.04)
        L.fit_text(t, width=fw * 0.86, height=0.46)
        red.add_bm(t, M=Mf @ L.T(0, zc + 0.03, 0.0075))
        t.free()
        t = L.text_bm("BAIT - TACKLE - ICE - BEER", "din", 1.0, res=2, spacing=1.12)
        L.fit_text(t, width=fw * 0.9, height=0.19)
        navy.add_bm(t, M=Mf @ L.T(0, zc - fh / 2 + 0.12, 0.0075))
        t.free()
        t = L.text_bm("MILE 61  ·  BAYSIDE", "din", 1.0, res=2)
        L.fit_text(t, width=fw * 0.5, height=0.04)
        face.add_bm(t, M=Mf @ L.T(0, zc - 0.06, 0.008))   # knocked out of the teal stripe
        t.free()
        # neon border tube on stand-offs
        pts = L.rounded_rect(W - 0.05, H - 0.05, 0.07, 5)
        neon.tube([tw(x, zc + y, 0.05) for (x, y) in pts], C.NEON_R * 1.1, n=8, closed=True)
        for (x, y) in pts[::4]:
            hw.cyl(tw(x, zc + y, 0.03), tw(x, zc + y, 0.045), 0.004, n=4)
        # light spill from each face
        L.area_light("LGT_ShopRoadSign_Face_%s" % ("N" if side > 0 else "S"), tw(0, zc, 0.12), Vector((0, side, -0.25)),
                     W * 0.9, H * 0.8, R["FACE_SPILL_W"], R["FACE_LIGHT"], coll=lights)
    # ---------------------------------------------------------------- arrow with chaser bulbs
    az = R["ARROW_Z"]
    arrow = part("RS_Arrow", M["mpaint"], R["ARROW_COLOR"])
    arr_edge = part("RS_Arrow_Edge", M["mpaint"], R["CABINET_COLOR"])
    bulbm = L.emis("RS_Bulb", R["BULB_LIGHT"], R["BULB_STRENGTH"], surface=dict(base=(0.9, 0.86, 0.75), rough=0.1, transmission=0.5))
    bulbs = part("RS_Bulbs", bulbm)
    sock = part("RS_Sockets", M["mpaint"], (0.04, 0.04, 0.04))
    shape = [(-1.15, -0.13), (0.45, -0.13), (0.45, -0.32), (1.12, 0.0), (0.45, 0.32), (0.45, 0.13), (-1.15, 0.13)]
    ang = math.radians(-12)
    ca, sa = math.cos(ang), math.sin(ang)
    shape = [(x * ca - y * sa, x * sa + y * ca) for (x, y) in shape]
    Ma = Matrix.Translation((0, 0, az)) @ L.R("X", 90)        # local XY -> world XZ, local Z -> -Y
    arrow.prism(shape, -0.11, 0.11, M=Ma, bevel=0.01)
    # outline bulbs on both faces
    per = []
    for i in range(len(shape)):
        a, b = Vector(shape[i]), Vector(shape[(i + 1) % len(shape)])
        n = max(1, int((b - a).length / 0.13))
        for k in range(n):
            per.append(a.lerp(b, k / n))
    cen = Vector((0.0, 0.0))
    for p in per:
        d = (p - Vector((sum(s[0] for s in shape) / len(shape), sum(s[1] for s in shape) / len(shape)))).normalized()
        q = p - d * 0.07
        for side in (1, -1):
            wpos = Ma @ Vector((q.x, q.y, side * 0.115))
            sock.cyl(Ma @ Vector((q.x, q.y, side * 0.11)), Ma @ Vector((q.x, q.y, side * 0.13)), 0.018, n=8)
            bulbs.sphere(Ma @ Vector((q.x, q.y, side * 0.15)), 0.026, 8, 6)
    for side in (1, -1):
        L.area_light("LGT_ShopRoadSign_Arrow_%s" % ("N" if side > 0 else "S"), (0, -side * -0.4, az), Vector((0, side, -0.3)), 2.0, 0.6,
                     R["ARROW_SPILL_W"], R["BULB_LIGHT"], coll=lights)
    # ---------------------------------------------------------------- changeable-letter board
    bz0, bz1 = R["BOARD_Z0"], R["BOARD_Z0"] + 0.78
    BW = 2.3
    board = part("RS_LetterBoard", M["mpaint"], (0.90, 0.90, 0.86))
    bframe = part("RS_LetterBoard_Frame", M["mpaint"], R["CABINET_COLOR"])
    letters = part("RS_LetterBoard_Letters", M["plastic"], (0.03, 0.03, 0.035))
    bframe.box((-BW / 2 - 0.06, -0.11, bz0 - 0.06), (BW / 2 + 0.06, 0.11, bz1 + 0.06), bevel=0.012)
    for side in (1, -1):
        Mf = L.frame((0, side * 0.11, 0), (-side, 0, 0), (0, 0, 1), (0, side, 0))
        board.box((-BW / 2, bz0, 0.0), (BW / 2, bz1, 0.006), M=Mf)
        for k in range(6):
            v = bz0 + 0.06 + k * 0.125
            board.box((-BW / 2, v, 0.006), (BW / 2, v + 0.012, 0.014), M=Mf)
        for (txt, v) in (("LIVE SHRIMP", bz0 + 0.43), ("COLD BEER", bz0 + 0.08)):
            x = 0.0
            # individual tiles so each letter can sit a little crooked in its track
            t = L.text_bm(txt, "din", 1.0, res=2, spacing=1.25)
            L.fit_text(t, width=BW * 0.78, height=0.25)
            L.jitter_islands(t, rng, 2.0, 0.006, 0.0)
            letters.add_bm(t, M=Mf @ L.T(0, v, 0.0155))
            t.free()
    # arms from pole to board
    for sx in (-0.5, 0.5):
        hw.box((sx - 0.03, -0.12, bz1 + 0.06), (sx + 0.03, 0.12, bz1 + 0.12))
    hw.box((-0.6, -0.04, bz1 + 0.06), (0.6, 0.04, bz1 + 0.12))
