"""AST_ChannelMarker_Green (square dayboard '3') and AST_ChannelMarker_Red (triangle '4'):
weathered timber pile z=-6..+3.5, 0.9 m dayboard facing +Y, solar lantern, guano. Origin at the waterline."""
import math
from mathutils import Vector

import common
import marine_geo as G
import marine_mats as MM
from marine_geo import MB, T, R

PILE_BOTTOM, PILE_TOP = -6.0, 3.5
PILE_R = 0.155
BOARD = 0.90
BOARD_C = 2.78           # dayboard centre height


def pile_geo(seed, r0=PILE_R):
    rnd = G.rng(seed)
    rows = 60
    n = 22
    zs = [PILE_BOTTOM + (PILE_TOP - PILE_BOTTOM) * i / rows for i in range(rows + 1)]
    verts, faces = [], []
    for i, z in enumerate(zs):
        t = (z - PILE_BOTTOM) / (PILE_TOP - PILE_BOTTOM)
        rr = r0 * (1.06 - 0.10 * t)
        ox = 0.05 * t * t * 0.4 + 0.008 * G.noise1(z * 0.7, seed)
        oy = 0.01 * G.noise1(z * 0.5, seed + 1)
        for j in range(n):
            a = G.TAU * j / n
            # checks (vertical cracks) and lumpy profile
            crack = -0.012 if (j % 7 == 3 and z > -0.3) else 0.0
            lump = 0.006 * G.noise1(j * 1.7 + z * 2.0, seed + 2) + 0.004 * math.sin(3 * a + seed)
            r = rr + lump + crack
            zz = z
            if i == rows:
                zz = z + 0.025 * math.cos(a - 0.6) + 0.006 * G.noise1(j * 3.0, seed)
            verts.append((ox + r * math.cos(a), oy + r * math.sin(a), zz))
    for i in range(rows):
        for j in range(n):
            a, b = i * n + j, i * n + (j + 1) % n
            faces.append((a, b, b + n, a + n))
    top = len(verts)
    tz = sum(verts[rows * n + j][2] for j in range(n)) / n
    verts.append((sum(verts[rows * n + j][0] for j in range(n)) / n, sum(verts[rows * n + j][1] for j in range(n)) / n, tz))
    for j in range(n):
        faces.append((rows * n + j, rows * n + (j + 1) % n, top))
    faces.append(tuple(range(n - 1, -1, -1)))
    return (verts, faces), tz


def guano_strip(seed, angle, z0, length, width, r):
    """strip hugging the pile surface from z0 downward"""
    rnd = G.rng(seed)
    rows = 14
    verts, faces = [], []
    for i in range(rows + 1):
        t = i / rows
        z = z0 - length * t
        w = width * (0.6 + 0.4 * math.sin(math.pi * min(t * 1.3, 1))) * (1 - t ** 3) + 0.004
        a = angle + 0.15 * G.noise1(t * 3, seed)
        da = w / r
        for s in (-1, 1):
            aa = a + s * da * 0.5
            verts.append(((r + 0.0035) * math.cos(aa), (r + 0.0035) * math.sin(aa), z))
    for i in range(rows):
        a = i * 2
        faces.append((a, a + 1, a + 3, a + 2))
    return verts, faces


def build_one(kind, seed):
    coll = common.new_collection(f'AST_ChannelMarker_{kind}')
    green = kind == 'Green'
    objs = []
    pg, tz = pile_geo(seed)
    objs.append(MB().add(pg, MM.lib('Wood_Pile')).build(f'Marker{kind}_Pile', coll, smooth_angle=50))
    wood = MM.lib('Wood_Dock')
    galv = MM.lib('Metal_Galvanized')
    refl = MM.reflective_white()
    yb = PILE_R + 0.005
    mb = MB()
    # backer battens bolted across the pile
    for z, ln in ((BOARD_C - 0.27, 1.0 if green else 0.80), (BOARD_C + 0.27, 1.0 if green else 0.34)):
        if not green:
            z -= 0.04
        mb.add(G.rbox((0, yb + 0.022, z), (ln, 0.044, 0.14), 0.006, 1), wood)
        for x in (-0.07, 0.07):
            mb.add(G.cyl((x, -PILE_R + 0.02, z), (x, yb + 0.06, z), 0.008, 8), galv)
            mb.add(G.cyl((x, yb + 0.044, z), (x, yb + 0.052, z), 0.02, 6), galv)
    objs.append(mb.build(f'Marker{kind}_Battens', coll, smooth_angle=40))
    # dayboard
    yf = yb + 0.044
    th = 0.014
    board = MM.dayboard(kind, (0.02, 0.24, 0.09) if green else (0.50, 0.035, 0.025))
    mbd = MB()
    if green:
        h = BOARD / 2
        mbd.add(G.rbox((0, yf + th / 2, BOARD_C), (BOARD, th, BOARD), 0.01, 1), board)
        bw = 0.065
        o, i_ = h, h - bw
        ring = [(-o, -o), (o, -o), (o, o), (-o, o)]
        inner = [(-i_, -i_), (i_, -i_), (i_, i_), (-i_, i_)]
        label = '3'
        cz = BOARD_C - 0.0
        size = 0.62
    else:
        s = BOARD
        ring = [(-s / 2, -s * 0.2887), (s / 2, -s * 0.2887), (0, s * 0.5774)]
        c = Vector((0, 0))
        inner = [tuple(Vector(p) * 0.80) for p in ring]
        vb = [(x, yf, BOARD_C + z) for x, z in ring] + [(x, yf + th, BOARD_C + z) for x, z in ring]
        fb = [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)]
        mbd.add((vb, fb), board, smooth=False)
        label = '4'
        cz = BOARD_C - 0.06
        size = 0.42
    n = len(ring)
    vr = [(x, yf + th + 0.0012, BOARD_C + z) for x, z in ring] + [(x, yf + th + 0.0012, BOARD_C + z) for x, z in inner]
    fr = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    mbd.add((vr, fr), refl, smooth=False)
    tv, tf = G.text_geo(label, size=size, extrude=0.0008, res=6)
    Mt = T(0, yf + th + 0.002, cz) @ R('Z', 180) @ R('X', 90)
    mbd.add((tv, tf), refl, smooth=False, M=Mt)
    objs.append(mbd.build(f'Marker{kind}_Dayboard', coll, smooth_angle=None))
    # solar lantern on the pile top
    mbl = MB()
    rub = MM.lib('Rubber')
    mbl.add(G.cyl((0, 0, tz - 0.02), (0, 0, tz + 0.012), 0.12, 20), galv)
    mbl.add(G.lathe([(0.0, tz + 0.012), (0.075, tz + 0.012), (0.075, tz + 0.07), (0.068, tz + 0.075), (0.0, tz + 0.075)], 20), rub)
    mbl.add(G.lathe([(0.0, tz + 0.185), (0.07, tz + 0.185), (0.072, tz + 0.2), (0.0, tz + 0.205)], 20), rub)
    # solar panel on a tilted mount on top
    mbl.add(G.cyl((0, 0, tz + 0.2), (0, 0, tz + 0.235), 0.012, 8), galv)
    Mp = T(0, 0, tz + 0.245) @ R('X', -20)
    mbl.add(G.rbox((0, 0, 0), (0.22, 0.17, 0.012), 0.003, 1), rub, M=Mp)
    mbl.add(G.rbox((0, 0, 0.0065), (0.20, 0.15, 0.002), 0.001, 1), MM.solar_panel(), M=Mp)
    # bird spikes around the rim
    for k in range(10):
        a = G.TAU * k / 10
        p = Vector((0.10 * math.cos(a), 0.10 * math.sin(a), tz + 0.012))
        mbl.add(G.cyl(p, p + Vector((0.05 * math.cos(a), 0.05 * math.sin(a), 0.12)), 0.0015, 4), galv)
    objs.append(mbl.build(f'Marker{kind}_Lantern', coll, smooth_angle=40))
    lens_col = (0.1, 1.0, 0.3) if green else (1.0, 0.08, 0.04)
    lens = MM.emis('Marker' + kind, lens_col, 2.5)
    ribs = []
    for k in range(9):
        z = tz + 0.075 + 0.11 * k / 8
        ribs.append((0.058 + 0.006 * (k % 2), z))
    lp = [(0.0, tz + 0.075)] + ribs + [(0.0, tz + 0.185)]
    objs.append(MB().add(G.lathe(lp, 24), lens).build(f'Marker{kind}_Lens', coll, smooth_angle=60))
    # guano streaks: pile, battens, board top edge, pile top
    gu = MM.guano()
    mbg = MB()
    rnd = G.rng(seed + 7)
    for k in range(7):
        a = rnd.uniform(0, G.TAU)
        mbg.add(guano_strip(seed + k, a, tz - 0.01, rnd.uniform(0.4, 1.8), rnd.uniform(0.03, 0.09), PILE_R * 0.96), gu)
    for k in range(4):
        x = rnd.uniform(-0.35, 0.3) if green else rnd.uniform(-0.15, 0.15)
        ztop = (BOARD_C + BOARD / 2) if green else (BOARD_C + BOARD * 0.5774 - 0.25 * abs(x) / 0.45 * 0.0)
        if not green:
            ztop = BOARD_C + BOARD * 0.5774 - abs(x) * 1.732
        ln = rnd.uniform(0.15, 0.45)
        w = rnd.uniform(0.02, 0.05)
        vs = []
        for i in range(9):
            t = i / 8
            ww = w * (1 - t ** 2) + 0.003
            xx = x + 0.01 * G.noise1(t * 4, seed + k)
            vs += [(xx - ww / 2, yf + th + 0.003, ztop - 0.005 - ln * t), (xx + ww / 2, yf + th + 0.003, ztop - 0.005 - ln * t)]
        mbg.add((vs, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(8)]), gu)
    mbg.add(G.disk(0.12, 16, tz + 0.016), gu, M=T(0.0, 0.0, 0.0))
    objs.append(mbg.build(f'Marker{kind}_Guano', coll, smooth_angle=None, recalc=False))
    return objs


def build(seed):
    build_one('Green', seed + 31)
    build_one('Red', seed + 37)
