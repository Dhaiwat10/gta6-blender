"""Roadside props: street light, parking light, picnic table, trash barrel, timber bollards, wheel stop,
mailbox, newspaper box, ice merchandiser, boat trailer, kayak rack, rope fence.
Each is an AST_* collection, origin at the centre of its base at ground level, long axis +X, front +Y."""
import math
import random

import bpy
from mathutils import Matrix, Vector

import common
import rs_geo as G
import rs_lum
import rs_mats

ORDER = ['AST_PicnicTable', 'AST_TrashBarrel', 'AST_Bollard_Timber_A', 'AST_Bollard_Timber_B', 'AST_Bollard_Timber_C',
         'AST_ParkingStop', 'AST_Mailbox', 'AST_NewspaperBox', 'AST_IceMachine', 'AST_KayakRack', 'AST_Fence_Rope']
CLOSE = ['AST_TrashBarrel', 'AST_Bollard_Timber_A', 'AST_Bollard_Timber_B', 'AST_Bollard_Timber_C', 'AST_ParkingStop',
         'AST_Mailbox', 'AST_NewspaperBox']
CLOSE2 = ['AST_IceMachine', 'AST_PicnicTable', 'AST_KayakRack', 'AST_NewspaperBox']
WIDTH = {'AST_PicnicTable': 1.9, 'AST_TrashBarrel': 0.6, 'AST_Bollard_Timber_A': 0.3, 'AST_Bollard_Timber_B': 0.3,
         'AST_Bollard_Timber_C': 0.3, 'AST_ParkingStop': 1.85, 'AST_Mailbox': 0.4, 'AST_NewspaperBox': 0.55,
         'AST_IceMachine': 1.6, 'AST_KayakRack': 2.0, 'AST_Fence_Rope': 6.3, 'AST_BoatTrailer': 6.5,
         'AST_StreetLight': 1.0, 'AST_ParkingLight': 1.0}

L = rs_mats.lib


def lean_coll(coll, deg, bearing=0.0, twist=0.0, pivot=(0, 0, 0)):
    b = math.radians(bearing)
    axis = Vector((-math.sin(b), math.cos(b), 0))
    P = Matrix.Translation(pivot)
    M = P @ Matrix.Rotation(math.radians(deg), 4, axis) @ Matrix.Rotation(math.radians(twist), 4, 'Z') @ P.inverted()
    bpy.context.view_layer.update()
    for o in coll.all_objects:
        if o.parent is None:
            o.matrix_world = M @ o.matrix_world


def lathe_fn(profile, n, fn, cap0=False, cap1=False):
    """Lathe with a per-vertex radius function fn(r, z, angle) -> r."""
    v, f = [], []
    for (r, z) in profile:
        for j in range(n):
            a = G.TAU * j / n
            rr = fn(r, z, a)
            v.append((rr * math.cos(a), rr * math.sin(a), z))
    for i in range(len(profile) - 1):
        for j in range(n):
            j2 = (j + 1) % n
            f.append((i * n + j, i * n + j2, (i + 1) * n + j2, (i + 1) * n + j))
    if cap0:
        f.append(tuple(range(n - 1, -1, -1)))
    if cap1:
        b = (len(profile) - 1) * n
        f.append(tuple(b + j for j in range(n)))
    return v, f


def board(mb, mat, c, size, rng, jit=0.004, rot=0.0):
    M = Matrix.Translation((c[0] + rng.uniform(-jit, jit), c[1] + rng.uniform(-jit, jit), c[2] + rng.uniform(-jit, jit) * 0.5))
    M = M @ G.R('Z', rot + rng.uniform(-0.6, 0.6)) @ G.R('X', rng.uniform(-0.5, 0.5))
    mb.add(G.box(*size), mat, M)


# ----------------------------------------------------------------------------- lights

def street_light(rng, m):
    coll = common.new_collection('AST_StreetLight')
    lgt = common.new_collection('LGT_StreetLight', coll)
    base = G.MB()
    base.add(G.lathe([(0.36, -0.3), (0.36, 0.1), (0.345, 0.12), (0.001, 0.125)], 32, True, True), L('Concrete_Old'))
    base.obj('StreetLight_Foundation', coll, bevel=0.01, bevel_seg=2)
    mbS = G.MB()
    mbS.add(G.box(0.3, 0.3, 0.025, (0, 0, 0.1375)), m['galv'])
    for sx in (-1, 1):
        for sy in (-1, 1):
            p = (sx * 0.115, sy * 0.115, 0.15)
            mbS.add(G.cyl(0.012, 0.012, 0.07, 8, 0.0), m['rust'], G.T(*p))
            mbS.add(G.cyl(0.021, 0.021, 0.022, 6, 0.0), m['rust'], G.T(*p))
    H = 8.65
    prof = [(0.098, 0.15), (0.095, 0.4)] + [(0.095 - 0.034 * (z - 0.4) / (H - 0.4), z) for z in (2.0, 4.0, 6.0, H)]
    mbS.add(G.lathe(prof, 24, False, False), m['galv'])
    mbS.add(G.lathe([(0.11, 0.15), (0.105, 0.22), (0.096, 0.25)], 24, False, False), m['galv'])     # base collar
    # handhole cover (back)
    mbS.add(G.box(0.08, 0.012, 0.18, (0, -0.096, 0.55)), m['galv'])
    # davit arm: up, then a radius-0.9 bend toward +Y, ending nearly level
    pts = [Vector((0, 0, H - 0.4)), Vector((0, 0, H))]
    for k in range(1, 9):
        t = math.radians(90 * k / 8)
        pts.append(Vector((0, 0.9 - 0.9 * math.cos(t), H + 0.9 * math.sin(t) * 0.55)))
    pts += [Vector((0, 1.6, H + 0.55)), Vector((0, 2.3, H + 0.6))]
    rad = [0.062 - 0.03 * i / (len(pts) - 1) for i in range(len(pts))]
    mbS.add(G.tube(pts, rad, 16, True), m['galv'])
    mbS.add(G.lathe([(0.062, H - 0.02), (0.066, H + 0.02), (0.06, H + 0.04)], 24, False, False), m['galv'])
    pole = mbS.obj('StreetLight_Pole', coll)
    mbH, mbL = G.MB(), G.MB()
    M = Matrix.Translation(pts[-1]) @ G.R('Z', 90) @ G.R('Y', -2.0)
    lensmat = rs_lum.lit_material('StreetLED', (1.0, 0.88, 0.72), 10.0)
    lens = rs_lum.cobra(mbH, mbL, M, 1.0, L('Metal_Painted'), lensmat, m['ink'])
    h = mbH.obj('StreetLight_Luminaire', coll)
    h.color = (0.40, 0.42, 0.41, 1)
    mbL.obj('StreetLight_Lens', coll, smooth=False)
    rs_lum.spot('LGT_StreetLight_Spot', lgt, lens + Vector((0, 0, -0.03)), (0, 0.22, -1), 1000.0, 128.0, 0.6, 0.1,
                (1.0, 0.9, 0.78))
    return coll


def parking_light(rng, m):
    coll = common.new_collection('AST_ParkingLight')
    lgt = common.new_collection('LGT_ParkingLight', coll)
    H = 5.0
    mb = G.MB()
    prof = [(0.125 - 0.035 * (z + 0.3) / (H + 0.3), z) for z in (-0.3, 0.0, 1.0, 2.0, 3.0, 4.0, H - 0.02)]
    prof += [(0.088, H)]
    mb.add(G.lathe(prof, 20, True, True, jitter=0.004, rng=rng), L('Wood_Pile'))
    pole = mb.obj('ParkingLight_Pole', coll)
    mbS = G.MB()
    mbS.add(G.lathe([(0.1, H - 0.005), (0.1, H + 0.008), (0.001, H + 0.012)], 20), m['galv'])       # cap
    r = 0.095
    gpts = [Vector((0, r, H - 0.42)), Vector((0, r + 0.25, H - 0.32)), Vector((0, r + 0.6, H - 0.22)),
            Vector((0, r + 0.86, H - 0.27)), Vector((0, r + 0.98, H - 0.38)), Vector((0, r + 1.0, H - 0.46))]
    mbS.add(G.tube(gpts, 0.021, 12, True), m['galv'])
    mbS.add(G.box(0.1, 0.01, 0.22, (0, r + 0.005, H - 0.42)), m['galv'])                            # mounting plate
    for z in (H - 0.5, H - 0.34):
        mbS.add(G.cyl(0.012, 0.012, 0.012, 6, 0.0), m['galv'], Matrix.Translation((0.03, r + 0.012, z)) @ G.R('X', -90))
        mbS.add(G.cyl(0.012, 0.012, 0.012, 6, 0.0), m['galv'], Matrix.Translation((-0.03, r + 0.012, z)) @ G.R('X', -90))
    # supply cable down the pole into a weatherproof box, stapled
    cpts = [Vector((0.03, r + 0.012, H - 0.3))] + [Vector((0.03, r + 0.01 + 0.035 * (H - z) / H * 0, z)) for z in (H - 0.6, 3.5, 2.5, 1.7)]
    mbC = G.MB()
    mbC.add(G.tube(cpts, 0.007, 6, True), m['ink'])
    mbC.add(G.tube([Vector((0.03, r + 0.012, 1.35)), Vector((0.03, r + 0.02, 0.4)), Vector((0.03, r + 0.04, -0.05))],
                   0.011, 8, True), L('Plastic_Tint'))
    mbS.add(G.box(0.1, 0.06, 0.14, (0.03, r + 0.035, 1.5)), m['galv'])
    z = H - 0.7
    while z > 1.7:
        mbS.add(G.box(0.026, 0.008, 0.008, (0.03, r + 0.019, z)), m['galv'])
        z -= 0.45
    mbS.obj('ParkingLight_Hardware', coll)
    c = mbC.obj('ParkingLight_Cable', coll)
    c.color = (0.3, 0.31, 0.3, 1)
    sh, inn, lamp = G.MB(), G.MB(), G.MB()
    end = gpts[-1]
    lampmat = rs_lum.lit_material('YardLight', (1.0, 0.74, 0.45), 14.0, base=(0.85, 0.82, 0.75), rough=0.25)
    lp = rs_lum.yard_light(sh, inn, lamp, Matrix.Translation(end + Vector((0, 0, -0.02))), L('Metal_Painted'),
                           m['enamel'], lampmat, m['galv'], mbS)
    so = sh.obj('ParkingLight_Shade', coll)
    so.color = (0.04, 0.16, 0.07, 1)
    inn.obj('ParkingLight_Reflector', coll)
    lamp.obj('ParkingLight_Lamp', coll)
    mbS2 = G.MB()
    mbS2.add(G.cyl(0.04, 0.045, 0.09, 16, -0.03), m['galv'], Matrix.Translation(end + Vector((0, 0, -0.02))))
    mbS2.obj('ParkingLight_Socket', coll)
    rs_lum.spot('LGT_ParkingLight_Spot', lgt, lp + Vector((0, 0, -0.06)), (0, 0.05, -1), 320.0, 140.0, 0.45, 0.06,
                (1.0, 0.78, 0.52))
    lean_coll(coll, 1.4, 250)
    return coll


# ----------------------------------------------------------------------------- furniture

def picnic_table(rng, m):
    coll = common.new_collection('AST_PicnicTable')
    boards, frame, bolts = G.MB(), G.MB(), G.MB()
    wd = L('Wood_Dock')
    wy = L('Wood_Dock_Y')
    wp = L('Wood_Pile')
    Lx = 1.83
    for i in range(5):
        y = -0.30 + 0.15 * i
        board(boards, wd, (0, y, 0.76 - 0.019), (Lx, 0.14, 0.038), rng, 0.005)
    for sy in (-1, 1):
        for k in range(2):
            y = sy * (0.52 + 0.125 * k)
            board(boards, wd, (0, y, 0.45 - 0.019), (Lx, 0.12, 0.038), rng, 0.004)
    for fx in (-0.62, 0.62):
        board(frame, wy, (fx, 0, 0.705), (0.038, 0.72, 0.09), rng, 0.002)      # top cleat
        board(frame, wy, (fx, 0, 0.385), (0.038, 1.5, 0.09), rng, 0.002)       # bench support
        for sy in (-1, 1):
            a = Vector((fx + 0.04 * (1 if fx > 0 else -1) * 0, sy * 0.28, 0.70))
            b = Vector((fx, sy * 0.74, 0.0))
            M, Ln = G.align_z(b, a)
            frame.add(G.box(0.038, 0.14, Ln + 0.04, (0, 0, Ln / 2)), wp, Matrix.Translation((0.04 if fx > 0 else -0.04, 0, 0)) @ M)
            for zz in (0.385, 0.70):
                t = (zz - b.z) / (a.z - b.z)
                p = b.lerp(a, t)
                bolts.add(G.lathe([(0.012, 0.0), (0.011, 0.004), (0.001, 0.007)], 8), m['galv'],
                          Matrix.Translation((p.x + (0.06 if fx > 0 else -0.06), p.y, p.z)) @ G.R('Y', 90 if fx > 0 else -90))
        # diagonal brace from bench support to the top centre
        a = Vector((fx * 0.94, 0, 0.36))
        b = Vector((fx * 0.25, 0, 0.72))
        M, Ln = G.align_z(a, b)
        frame.add(G.box(0.09, 0.038, Ln, (0, 0, Ln / 2)), wp, M)
    boards.obj('PicnicTable_Boards', coll, bevel=0.005, bevel_seg=2)
    frame.obj('PicnicTable_Frame', coll, bevel=0.005, bevel_seg=2)
    bolts.obj('PicnicTable_Bolts', coll)
    return coll


def trash_barrel(rng, m):
    coll = common.new_collection('AST_TrashBarrel')
    R_ = 0.286
    H = 0.88
    prof = [(R_ - 0.004, 0.0), (R_ + 0.006, 0.01), (R_ + 0.006, 0.03), (R_, 0.04)]
    for zc in (0.29, 0.58):
        prof += [(R_, zc - 0.03), (R_ + 0.009, zc - 0.012), (R_ + 0.009, zc + 0.012), (R_, zc + 0.03)]
    prof += [(R_, H - 0.04), (R_ + 0.006, H - 0.025), (R_ + 0.006, H - 0.008), (R_ - 0.002, H), (R_ - 0.008, H - 0.01),
             (R_ - 0.008, 0.06), (0.001, 0.06)]
    dents = [(rng.uniform(0, G.TAU), rng.uniform(0.15, 0.75), rng.uniform(0.006, 0.014)) for _ in range(3)]

    def dentfn(r, z, a):
        d = 0.0
        for (da, dz, amt) in dents:
            dd = math.hypot((a - da + math.pi) % G.TAU - math.pi, (z - dz) / R_ * 0.9)
            d += amt * math.exp(-(dd / 0.35) ** 2)
        return r - d
    mb = G.MB()
    mb.add(lathe_fn(prof, 40, dentfn, True, False), L('Metal_Painted'))
    # stencil 'TRASH' wrapped on the drum
    tv, tf, _ = G.text_fit('TRASH', 0.07, 0, 0.0, 'narrow', None, 1.15)
    vv = []
    for (u, v, _z) in tv:
        a = math.pi / 2 - u / R_
        vv.append(((R_ + 0.0035) * math.cos(a), (R_ + 0.0035) * math.sin(a), 0.44 + v))
    st = G.MB()
    st.add((vv, tf), m['handpaint'])
    drum = mb.obj('TrashBarrel_Drum', coll, sharp=50)
    drum.color = (0.07, 0.17, 0.10, 1)
    st.obj('TrashBarrel_Stencil', coll, smooth=False)
    rim = G.MB()
    rim.add(G.torus(R_ + 0.002, 0.008, 40, 6), L('Metal_Rust'), G.T(0, 0, H - 0.004))
    rim.add(G.torus(R_ + 0.002, 0.007, 40, 6), L('Metal_Rust'), G.T(0, 0, 0.012))
    rim.obj('TrashBarrel_RustRims', coll)
    # liner: folded over the rim (skirt with folds), slumped inside, knotted puckers
    ph = [rng.uniform(0, G.TAU) for _ in range(3)]

    def folds(r, z, a):
        k = (0.012 * math.sin(7 * a + ph[0]) + 0.007 * math.sin(13 * a + ph[1]) + 0.004 * math.sin(23 * a + ph[2]))
        w = max(0.0, (H + 0.01 - z)) / 0.14 if z > H - 0.2 else (0.3 if z < H else 0.0)
        return r + k * min(1.0, w)
    lp = [(R_ + 0.022, H - 0.13), (R_ + 0.02, H - 0.07), (R_ + 0.014, H - 0.01), (R_ + 0.004, H + 0.012),
          (R_ - 0.012, H + 0.006), (R_ - 0.02, H - 0.05), (R_ - 0.05, H - 0.2), (R_ - 0.06, H - 0.32)]
    liner = G.MB()
    liner.add(lathe_fn(lp, 40, folds), m['liner'])
    # rubbish inside: a lumpy bag bottom
    lump = lathe_fn([(R_ - 0.06, H - 0.32), (0.18, H - 0.30), (0.1, H - 0.27), (0.001, H - 0.26)], 40,
                    lambda r, z, a: r * (1 + 0.12 * math.sin(5 * a + ph[0]) * (z > H - 0.31)))
    liner.add(lump, m['liner'])
    liner.obj('TrashBarrel_Liner', coll, sharp=0)
    return coll


def bollard(rng, m, suffix, h, lean, bearing, square=False):
    coll = common.new_collection(f'AST_Bollard_Timber_{suffix}')
    mb = G.MB()
    wp = L('Wood_Pile')
    if square:
        s = 0.2
        prof = [(-s / 2, -s / 2), (s / 2, -s / 2), (s / 2, s / 2), (-s / 2, s / 2)]
        mb.add(G.prism(prof, -0.3, h - 0.05, True, False), wp)
        v = [(-s / 2, -s / 2, h - 0.05), (s / 2, -s / 2, h - 0.05), (s / 2, s / 2, h - 0.05), (-s / 2, s / 2, h - 0.05), (0, 0, h)]
        mb.add((v, [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]), wp)
        ob = mb.obj(f'Bollard_{suffix}', coll, bevel=0.012, bevel_seg=2)
    else:
        r = 0.125 + rng.uniform(-0.01, 0.015)
        prof = [(r, -0.3), (r, h * 0.5), (r * 0.99, h - 0.03), (r * 0.9, h - 0.005), (r * 0.6, h + 0.004), (0.001, h + 0.008)]
        mb.add(G.lathe(prof, 20, True, False, jitter=0.004, rng=rng), wp)
        ob = mb.obj(f'Bollard_{suffix}', coll, sharp=0)
        # a drying check (split) down one side
        ck = G.MB()
        a0 = rng.uniform(0, G.TAU)
        pts = [Vector(((r + 0.0005) * math.cos(a0 + 0.02 * k), (r + 0.0005) * math.sin(a0 + 0.02 * k), h - 0.02 - 0.09 * k)) for k in range(6)]
        ck.add(G.tube(pts, [0.003, 0.004, 0.0045, 0.004, 0.003, 0.0015], 4, False), m['hole'])
        ck.obj(f'Bollard_{suffix}_Check', coll)
    lean_coll(coll, lean, bearing)
    return coll


def parking_stop(rng, m):
    coll = common.new_collection('AST_ParkingStop')
    Lx = 1.83
    prof = [(-0.115, 0.0), (0.115, 0.0), (0.115, 0.035), (0.08, 0.125), (0.065, 0.13), (-0.065, 0.13), (-0.08, 0.125),
            (-0.115, 0.035)]
    nsec = 34
    chips = [(rng.uniform(-0.85, 0.85), rng.choice([2, 3, 4, 5, 6]), rng.uniform(0.012, 0.03), rng.uniform(0.04, 0.1)) for _ in range(5)]
    chips += [(-0.9, 3, 0.03, 0.06), (0.9, 5, 0.025, 0.05)]
    v, f = [], []
    k = len(prof)
    for i in range(nsec + 1):
        x = -Lx / 2 + Lx * i / nsec
        endt = min(1.0, (Lx / 2 - abs(x)) / 0.05)          # chamfered ends
        for j, (py, pz) in enumerate(prof):
            yy, zz = py, pz
            if endt < 1.0 and pz > 0.02:
                yy *= 0.85 + 0.15 * endt
                zz = pz * (0.8 + 0.2 * endt)
            for (cx, cj, depth, w) in chips:
                if j == cj or j == (cj + 1 if cj in (3, 4) else cj):
                    dd = abs(x - cx) / w
                    if dd < 1.0:
                        s = depth * (1 - dd * dd) * rng.uniform(0.7, 1.0)
                        yy -= math.copysign(s * 0.7, py) if abs(py) > 0.01 else 0.0
                        zz -= s * (1.0 if pz > 0.1 else 0.3)
            v.append((x, yy, zz))
    for i in range(nsec):
        for j in range(k):
            j2 = (j + 1) % k
            f.append((i * k + j, i * k + j2, (i + 1) * k + j2, (i + 1) * k + j))
    f.append(tuple(range(k - 1, -1, -1)))
    f.append(tuple(nsec * k + j for j in range(k)))
    mb = G.MB()
    mb.add((v, f), L('Concrete_Old'))
    for px in (-0.6, 0.6):   # rebar pins, rusty, flush in their holes
        mb.add(G.disc(0.016, 8, 0.1305), m['hole'], G.T(px, 0, 0))
        mb.add(G.cyl(0.0095, 0.0095, 0.012, 8, 0.122), L('Metal_Rust'), G.T(px, 0, 0))
    mb.obj('ParkingStop', coll, sharp=35)
    lean_coll(coll, 0.0, 0, 2.5)
    return coll


def mailbox(rng, m):
    coll = common.new_collection('AST_Mailbox')
    wp = L('Wood_Pile')
    post = G.MB()
    post.add(G.box(0.09, 0.09, 1.32, (0, 0, 0.36)), wp)
    post.add(G.box(0.045, 0.5, 0.09, (0, 0.12, 1.06)), L('Wood_Dock_Y'))                  # arm
    post.add(G.box(0.18, 0.5, 0.022, (0, 0.14, 1.115)), L('Wood_Dock_Y'))                 # platform
    M = Matrix.Translation((0, 0.12, 0.92)) @ G.R('X', -45)
    post.add(G.box(0.045, 0.045, 0.3, (0, 0, 0)), wp, M)                                   # brace
    post.obj('Mailbox_Post', coll, bevel=0.006, bevel_seg=2)
    # tunnel-shaped box: flat bottom, sides, half-round top; long axis Y, door toward +Y
    w, hs, rr = 0.165, 0.125, 0.0825
    prof = [(-w / 2, 0.0), (w / 2, 0.0), (w / 2, hs)] + [(rr * math.cos(math.pi * k / 12), hs + rr * math.sin(math.pi * k / 12)) for k in range(1, 12)] + [(-w / 2, hs)]
    prof = G.ccw(prof)
    box = G.MB()
    Mb = Matrix.Translation((0, 0.0, 1.126)) @ G.R('X', 90)
    box.add(G.prism(prof, -0.40, 0.08, True, False), L('Metal_Painted'), Mb)              # y from +0.40 to -0.08
    big = [(x * 1.06, y * 1.04 - 0.004) for (x, y) in prof]
    box.add(G.prism(big, -0.415, -0.40), L('Metal_Painted'), Mb)                          # door
    box.add(G.box(0.03, 0.015, 0.012, (0, 0.418, 1.126 + 0.17)), L('Metal_Painted'))       # latch tab
    for zz in (0.03, 0.09, 0.15):                                                          # stiffening ribs on the roof
        pass
    bo = box.obj('Mailbox_Box', coll, sharp=40)
    bo.color = (0.035, 0.035, 0.035, 1)
    # red flag on +X side, lowered
    fl = G.MB()
    Mf = Matrix.Translation((w / 2 + 0.006, 0.1, 1.126 + 0.08))
    fl.add(G.box(0.004, 0.22, 0.022, (0, 0.0, 0)), L('Metal_Painted'), Mf)
    fl.add(G.box(0.004, 0.08, 0.06, (0, -0.10, 0.03)), L('Metal_Painted'), Mf)
    fl.add(G.cyl(0.008, 0.008, 0.01, 8, 0.0), m['galv'], Mf @ G.R('Y', 90))
    fo = fl.obj('Mailbox_Flag', coll)
    fo.color = (0.55, 0.035, 0.02, 1)
    # hand-painted house number on both sides
    nb = G.MB()
    for sgn in (-1, 1):
        tv, tf, _ = G.text_fit('61', 0.075, 0, 0, 'hand')
        Mt = Matrix.Translation((sgn * (w / 2 + 0.0008), 0.17, 1.126 + 0.065)) @ G.R('Z', 90 * sgn) @ G.R('X', 90)
        nb.add((tv, tf), m['handpaint'], Mt)
    nb.obj('Mailbox_Number', coll, smooth=False)
    lean_coll(coll, 4.5, 60, 6)
    return coll


def newspaper_box(rng, m):
    coll = common.new_collection('AST_NewspaperBox')
    W, D = 0.50, 0.44
    mb = G.MB()
    pt = L('Metal_Painted')
    mb.add(G.box(W, D, 0.62, (0, 0, 0.38 + 0.31)), pt)                                   # cabinet
    v = [(-W / 2, -D / 2, 1.0), (W / 2, -D / 2, 1.0), (W / 2, D / 2, 1.0), (-W / 2, D / 2, 1.0),
         (-W / 2, -D / 2, 1.06), (W / 2, -D / 2, 1.06), (W / 2, D / 2 - 0.12, 1.03), (-W / 2, D / 2 - 0.12, 1.03)]
    mb.add((v, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]), pt)
    mb.add(G.box(W - 0.06, 0.05, 0.08, (0, D / 2 - 0.09, 1.04)), pt)                     # coin box hood
    mb.add(G.box(0.16, 0.06, 0.14, (W / 2 - 0.11, D / 2 + 0.02, 0.9)), pt)               # coin mechanism
    for sx in (-1, 1):                                                                   # pedestal legs
        mb.add(G.box(0.04, D - 0.04, 0.38, (sx * (W / 2 - 0.04), 0, 0.19)), pt)
    mb.add(G.box(W - 0.08, 0.04, 0.04, (0, 0, 0.12)), pt)
    mb.add(G.box(W + 0.01, 0.02, 0.62, (0, D / 2 + 0.008, 0.69)), pt)                    # door frame
    bo = mb.obj('NewspaperBox_Body', coll, bevel=0.006, bevel_seg=2)
    bo.color = (0.05, 0.14, 0.36, 1)
    gl = G.MB()
    win = G.rounded_outline(G.rect_corners(0.36, 0.30), 0.02, 0, 3)
    gl.add(G.ngon(win, 0.0), L('Glass_Window'), Matrix.Translation((0.0, D / 2 + 0.019, 0.79)) @ G.FACE)
    gl.obj('NewspaperBox_Window', coll, smooth=False)
    det = G.MB()
    det.add(G.box(0.36, 0.01, 0.24, (0, D / 2 - 0.05, 0.76)), m['paper'], G.R('X', -8, ) if False else None)  # papers inside
    det.add(G.box(0.12, 0.02, 0.025, (-0.1, D / 2 + 0.028, 0.6)), L('Chrome'))           # pull handle
    det.add(G.box(0.012, 0.008, 0.045, (W / 2 - 0.11, D / 2 + 0.054, 0.93)), m['hole'])  # coin slot
    det.add(G.cyl(0.012, 0.012, 0.01, 12, 0.0), L('Chrome'), Matrix.Translation((W / 2 - 0.11, D / 2 + 0.05, 0.87)) @ G.R('X', -90))
    lbl = G.rounded_outline(G.rect_corners(0.30, 0.07), 0.008, 0, 3)
    det.add(G.ngon(lbl, 0.0), m['label'], Matrix.Translation((0, D / 2 + 0.0195, 0.98 - 0.02)) @ G.FACE)
    tv, tf, _ = G.text_fit('NEWS', 0.04, 0, 0, 'sign', None, 1.1)
    det.add((tv, tf), m['ink'], Matrix.Translation((0, D / 2 + 0.0205, 0.96)) @ G.FACE)
    det.obj('NewspaperBox_Details', coll, sharp=30)
    lean_coll(coll, 1.0, 300, -5)
    return coll


def ice_machine(rng, m):
    coll = common.new_collection('AST_IceMachine')
    W, D, H = 1.52, 0.80, 1.95
    pt = L('Metal_Painted')
    mb = G.MB()
    mb.add(G.box(W - 0.04, D - 0.04, 0.09, (0, 0, 0.045)), m['louver'])                  # plinth
    mb.add(G.box(W, D, 1.53, (0, 0, 0.09 + 0.765)), pt)                                   # cabinet
    mb.add(G.box(W + 0.02, D + 0.04, 0.34, (0, 0.02, 1.62 + 0.17)), pt)                   # header
    mb.add(G.box(W + 0.04, D + 0.06, 0.02, (0, 0.02, H)), pt)                             # lid lip
    for sx in (-1, 1):                                                                    # doors
        mb.add(G.box(0.72, 0.04, 1.30, (sx * 0.375, D / 2 + 0.02, 0.83)), pt)
    body = mb.obj('IceMachine_Body', coll, bevel=0.008, bevel_seg=2)
    body.color = (0.82, 0.84, 0.85, 1)
    # header light box face + letters
    lit = rs_lum.lit_material('IceSign', (0.80, 0.90, 1.0), 2.2, base=(0.82, 0.86, 0.9), rough=0.25)
    let = rs_lum.lit_material('IceLetters', (0.06, 0.25, 1.0), 1.2, base=(0.01, 0.05, 0.35), rough=0.3)
    lb = G.MB()
    face = G.rounded_outline(G.rect_corners(W - 0.12, 0.25), 0.02, 0, 3)
    Mf = Matrix.Translation((0, D / 2 + 0.042, 1.79)) @ G.FACE
    lb.add(G.ngon(face, 0.0), lit, Mf)
    tv, tf, _ = G.text_fit('ICE', 0.17, 0, 0, 'sign', None, 1.25)
    lb.add((tv, tf), let, Mf @ G.T(0, 0, 0.001))
    lb.obj('IceMachine_SignFace', coll, smooth=False)
    # details: handles, hasp + padlock, gaskets, kick grille, door graphics
    det = G.MB()
    for sx in (-1, 1):
        x = sx * 0.06
        det.add(G.box(0.03, 0.05, 0.32, (sx * 0.08, D / 2 + 0.065, 1.0)), L('Chrome'))
        det.add(G.box(0.73, 0.006, 0.006, (sx * 0.375, D / 2 + 0.001, 1.483)), L('Rubber'))
        det.add(G.box(0.006, 0.006, 1.30, (sx * 0.74, D / 2 + 0.001, 0.83)), L('Rubber'))
    det.add(G.box(0.07, 0.02, 0.04, (0, D / 2 + 0.05, 1.3)), L('Metal_Galvanized'))
    det.add(G.box(0.045, 0.025, 0.05, (0, D / 2 + 0.07, 1.26)), L('Metal_Rust'))
    det.add(G.torus(0.016, 0.004, 10, 4), L('Chrome'), Matrix.Translation((0, D / 2 + 0.07, 1.30)) @ G.R('X', 90))
    for k in range(9):                                                                     # kick grille louvers
        det.add(G.box(1.2, 0.012, 0.008, (0, D / 2 + 0.004, 0.16 + 0.012 * k)), m['louver'])
    for k in range(10):                                                                    # header side vents
        det.add(G.box(0.006, 0.4, 0.012, (W / 2 + 0.012, 0.0, 1.66 + 0.022 * k)), m['louver'])
    det.obj('IceMachine_Details', coll, sharp=40)
    gr = G.MB()
    for sx in (-1, 1):                                                                     # blue wave band + text
        pts = []
        for k in range(13):
            u = -0.33 + 0.66 * k / 12
            pts.append((u, 0.03 * math.sin(k * 0.9 + sx)))
        band = pts + [(u, v + 0.09) for (u, v) in reversed(pts)]
        Mg = Matrix.Translation((sx * 0.375, D / 2 + 0.0405, 0.62)) @ G.FACE
        gr.add(G.ngon(G.ccw(band), 0.0), pt, Mg)
        tv, tf, _ = G.text_fit('ICE', 0.13, 0, 0.3, 'sign', None, 1.2)
        gr.add((tv, tf), pt, Mg)
    go = gr.obj('IceMachine_Graphics', coll, smooth=False)
    go.color = (0.02, 0.10, 0.45, 1)
    return coll


def kayak_rack(rng, m):
    coll = common.new_collection('AST_KayakRack')
    fr, arms, pads = G.MB(), G.MB(), G.MB()
    wp = L('Wood_Pile')
    wd = L('Wood_Dock')
    wy = L('Wood_Dock_Y')
    for fx in (-0.95, 0.95):
        for py in (-0.42, 0.42):
            board(fr, wp, (fx, py, 0.72), (0.09, 0.09, 2.04), rng, 0.003)
        for z in (0.45, 0.98, 1.51):
            board(arms, wy, (fx, 0.0, z), (0.045, 1.08, 0.14), rng, 0.003)
            pads.add(G.box(0.07, 0.86, 0.014, (fx, 0.0, z + 0.077)), m['carpet'])
    for py in (-0.42, 0.42):
        board(fr, wd, (0.0, py, 1.66), (2.05, 0.045, 0.14), rng, 0.003)
    a, b = Vector((-0.95, -0.47, 0.15)), Vector((0.95, -0.47, 1.35))
    M, Ln = G.align_z(a, b)
    fr.add(G.box(0.09, 0.038, Ln, (0, 0, Ln / 2)), wp, M)
    a, b = Vector((0.95, -0.47, 0.15)), Vector((-0.95, -0.47, 1.35))
    M, Ln = G.align_z(a, b)
    fr.add(G.box(0.09, 0.038, Ln, (0, 0, Ln / 2)), wp, Matrix.Translation((0, -0.04, 0)) @ M)
    fr.obj('KayakRack_Frame', coll, bevel=0.006, bevel_seg=2)
    arms.obj('KayakRack_Arms', coll, bevel=0.006, bevel_seg=2)
    pads.obj('KayakRack_Pads', coll, bevel=0.004, bevel_seg=1)
    return coll


def rope_fence(rng, m):
    coll = common.new_collection('AST_Fence_Rope')
    posts, rope = G.MB(), G.MB()
    wp = L('Wood_Pile')
    rm = L('Rope')
    xs = [-3.0, -1.0, 1.0, 3.0]
    tops = []
    for x in xs:
        h = 0.82 + rng.uniform(-0.04, 0.04)
        r = 0.1 + rng.uniform(-0.01, 0.012)
        lx, ly = rng.uniform(-2.5, 2.5), rng.uniform(-2.5, 2.5)
        M = Matrix.Translation((x, 0, 0)) @ G.R('X', ly) @ G.R('Y', lx)
        prof = [(r, -0.4), (r, h - 0.03), (r * 0.92, h), (r * 0.5, h + 0.012), (0.001, h + 0.016)]
        posts.add(G.lathe(prof, 18, True, False, jitter=0.004, rng=rng), wp, M)
        tops.append((M @ Vector((0, 0, h - 0.17)), r))
    posts.obj('Fence_Posts', coll, sharp=0)
    rr = 0.019
    for i in range(len(tops) - 1):
        p0, p1 = tops[i][0], tops[i + 1][0]
        sag = 0.13 + rng.uniform(-0.03, 0.03)
        pts = []
        for k in range(21):
            t = k / 20
            p = p0.lerp(p1, t)
            p.z -= sag * 4 * t * (1 - t)
            pts.append(p)
        rope.add(G.tube(pts, rr, 10, False, twist=0.0), rm)
    # end wraps: a turn around each end post and a short frayed tail
    for (c, r), sgn in ((tops[0], -1), (tops[-1], 1)):
        rope.add(G.torus(r + rr * 0.9, rr, 20, 8), rm, Matrix.Translation(c + Vector((0, 0, 0.03))))
        tail = [c + Vector((sgn * 0.02, r + rr, 0.02)), c + Vector((sgn * 0.06, r + 0.03, -0.08)), c + Vector((sgn * 0.07, r + 0.04, -0.2))]
        rope.add(G.tube(tail, [rr, rr * 0.95, rr * 0.7], 10, True), rm)
    rope.obj('Fence_Rope', coll, sharp=0)
    return coll


# ----------------------------------------------------------------------------- boat trailer

def boat_trailer(rng, m):
    coll = common.new_collection('AST_BoatTrailer')
    gv = m['galv']
    rust = L('Metal_Rust')
    fr, rs, wh, ty, bk, misc = G.MB(), G.MB(), G.MB(), G.MB(), G.MB(), G.MB()
    zr = 0.52                                    # rail centre height
    chan = [(-0.025, -0.05), (0.025, -0.05), (0.025, -0.044), (-0.019, -0.044), (-0.019, 0.044), (0.025, 0.044),
            (0.025, 0.05), (-0.025, 0.05)]

    def channel(p0, p1, flip=False):
        M, Ln = G.align_z(Vector(p0), Vector(p1))
        prof = [(-x if flip else x, y) for (x, y) in chan]
        prof = G.ccw(prof)
        d = (Vector(p1) - Vector(p0)).normalized()
        # orient: profile y = world up
        up = Vector((0, 0, 1))
        side = d.cross(up).normalized()
        R3 = Matrix((side, up, d)).transposed()
        Mx = Matrix.Translation(p0) @ R3.to_4x4()
        fr.add(G.prism(prof, 0.0, Ln), gv, Mx)

    for sy in (-1, 1):
        channel((-2.85, sy * 0.48, zr), (0.9, sy * 0.48, zr), sy > 0)
        channel((0.9, sy * 0.48, zr), (2.45, sy * 0.05, zr), sy > 0)
    fr.add(G.box(0.95, 0.1, 0.1, (2.85, 0, zr)), gv)                                         # tongue tube
    for x in (-2.8, -1.75, -0.45, 0.65):
        channel((x, -0.5, zr - 0.005), (x, 0.5, zr - 0.005))
    # coupler
    fr.add(G.box(0.3, 0.11, 0.08, (3.42, 0, zr + 0.01)), gv)
    fr.add(G.lathe([(0.06, 0.0), (0.058, 0.03), (0.04, 0.055), (0.001, 0.064)], 16), gv, G.T(3.5, 0, zr + 0.03))
    fr.add(G.box(0.16, 0.025, 0.03, (3.36, 0, zr + 0.07)), rust)
    # winch post + brace + winch
    fr.add(G.box(0.08, 0.08, 0.76, (1.85, 0, zr + 0.43)), gv)
    M, Ln = G.align_z(Vector((1.4, 0, zr + 0.05)), Vector((1.83, 0, zr + 0.62)))
    fr.add(G.box(0.06, 0.06, Ln, (0, 0, Ln / 2)), gv, M)
    misc.add(G.cyl_between((1.72, -0.07, zr + 0.62), (1.72, 0.07, zr + 0.62), 0.045, 16), m['winch'])
    for sy in (-0.075, 0.075):
        misc.add(G.box(0.16, 0.006, 0.14, (1.75, sy, zr + 0.62)), m['winch'])
    misc.add(G.cyl_between((1.72, 0.08, zr + 0.62), (1.72, 0.25, zr + 0.62), 0.008, 6), m['winch'])
    misc.add(G.box(0.14, 0.012, 0.02, (1.66, 0.25, zr + 0.6)), m['winch'])
    misc.add(G.cyl_between((1.6, 0.25, zr + 0.58), (1.6, 0.33, zr + 0.58), 0.014, 8), m['winch'])
    misc.add(G.cyl(0.05, 0.05, 0.08, 16, 0.0), m['strap'], Matrix.Translation((1.72, -0.04, zr + 0.62)) @ G.R('X', -90))
    misc.add(G.tube([Vector((1.72, 0, zr + 0.57)), Vector((1.78, 0, zr + 0.5)), Vector((1.8, 0, zr + 0.25))], 0.006, 4), m['strap'])
    misc.add(G.cyl_between((1.95, -0.12, zr + 0.86), (1.95, 0.12, zr + 0.86), 0.05, 16), L('Rubber'))   # bow stop roller
    fr.add(G.box(0.04, 0.3, 0.04, (1.9, 0, zr + 0.86)), gv)
    # tongue jack with caster
    fr.add(G.cyl(0.028, 0.028, 0.72, 12, zr - 0.3), gv, G.T(3.0, 0.11, 0))
    fr.add(G.cyl_between((3.0, 0.11, zr + 0.44), (3.0, 0.3, zr + 0.44), 0.008, 6), gv)
    misc.add(G.cyl_between((3.0, 0.07, 0.07), (3.0, 0.15, 0.07), 0.07, 16), L('Rubber'))
    fr.add(G.box(0.03, 0.12, 0.12, (3.0, 0.11, 0.14)), gv)
    # axle, hubs, springs (rusty)
    ax = -0.95
    rs.add(G.box(0.065, 1.66, 0.065, (ax, 0, 0.30)), rust)
    for sy in (-1, 1):
        pts = [Vector((ax + 0.45 * math.sin(t), sy * 0.48, 0.38 - 0.06 * math.cos(t) + 0.0)) for t in [math.radians(-90 + 15 * k) for k in range(13)]]
        for lv in range(3):
            lpts = [p + Vector((0, 0, -0.012 * lv)) for p in pts[lv:len(pts) - lv]]
            rs.add(G.sweep(lpts, [(-0.03, -0.0045), (0.03, -0.0045), (0.03, 0.0045), (-0.03, 0.0045)]), rust)
        for hx in (ax - 0.45, ax + 0.45):
            fr.add(G.box(0.07, 0.07, 0.1, (hx, sy * 0.48, zr - 0.09)), gv)
        rs.add(G.box(0.08, 0.07, 0.1, (ax, sy * 0.48, 0.35)), rust)        # U-bolt plate
        hub = Vector((ax, sy * 0.86, 0.30))
        # wheel: tyre with tread grooves + galvanised rim + lug nuts + hub cap
        prof = [(0.17, -0.07), (0.25, -0.088), (0.285, -0.082), (0.3, -0.06), (0.302, -0.035), (0.296, -0.03), (0.296, -0.02),
                (0.303, -0.015), (0.303, 0.015), (0.296, 0.02), (0.296, 0.03), (0.302, 0.035), (0.3, 0.06), (0.285, 0.082),
                (0.25, 0.088), (0.17, 0.07)]
        Mw = Matrix.Translation(hub) @ G.R('X', 90)
        ty.add(G.lathe(prof, 48, False, False), L('Rubber'), Mw)
        rim = [(0.172, 0.068), (0.165, 0.05), (0.16, 0.0), (0.16, -0.04), (0.17, -0.068), (0.165, -0.07), (0.15, -0.045),
               (0.14, -0.04), (0.06, -0.035), (0.05, -0.05), (0.001, -0.052)]
        wh.add(G.lathe([(r, z * (1 if sy < 0 else -1)) for (r, z) in rim][::(1 if sy < 0 else -1)], 32, False, False), gv, Mw)
        for k in range(5):
            a = G.TAU * k / 5
            pz = (-0.052 if sy < 0 else 0.052)
            wh.add(G.cyl(0.009, 0.009, 0.014, 6, 0.0), gv, Mw @ G.T(0.07 * math.cos(a), 0.07 * math.sin(a), pz) @ (G.R('X', 180) if sy < 0 else Matrix()))
        # fender
        fpts = [hub + Vector((0.37 * math.cos(t), 0, 0.37 * math.sin(t))) for t in [math.radians(25 + 13 * k) for k in range(11)]]
        fr.add(G.sweep(fpts, [(-0.0015, -0.13), (-0.0015, 0.13), (0.0015, 0.13), (0.0015, -0.13)]), gv)
        fr.add(G.box(0.5, 0.02, 0.05, (ax, sy * 0.55, zr - 0.03)), gv)          # fender bracket
        fr.add(G.box(0.3, 0.26, 0.004, (ax, hub.y, 0.30 + 0.372)), gv)          # step plate
        # lights: rear tail lamps on the light bar, amber side markers on the fenders
        misc.add(G.box(0.05, 0.15, 0.1, (-2.92, sy * 0.72, zr + 0.02)), m['red'])
        misc.add(G.box(0.03, 0.03, 0.05, (ax + 0.36, sy * (0.86 + 0.13), 0.55)), m['amber'])
        misc.add(G.box(0.006, 0.05, 0.05, (-2.95, sy * 0.6, zr + 0.02)), m['retro_red'])
    fr.add(G.box(0.05, 1.6, 0.05, (-2.88, 0, zr + 0.0)), gv)                    # light bar
    # bunks: 2x6, carpeted, rolled 15 deg inward, on brackets
    for sy in (-1, 1):
        M = Matrix.Translation((-1.25, sy * 0.36, zr + 0.17)) @ G.R('X', sy * 15)
        bk.add(G.box(3.3, 0.14, 0.045, (0, 0, 0)), m['carpet'], M)
        for x in (-2.8, -1.75, -0.45):
            fr.add(G.box(0.05, 0.05, 0.14, (x, sy * 0.36, zr + 0.08)), gv)
            fr.add(G.box(0.07, 0.1, 0.008, (x, sy * 0.36, zr + 0.145)), gv)
    # safety chains, crossed under the coupler, hooks
    for sy in (-1, 1):
        a = Vector((3.25, sy * 0.05, zr - 0.04))
        b = Vector((3.62, -sy * 0.08, zr - 0.08))
        for k in range(12):
            t = k / 11
            p = a.lerp(b, t)
            p.z -= 0.12 * math.sin(math.pi * t)
            Mk = Matrix.Translation(p) @ G.R('Z', math.degrees(math.atan2((b - a).y, (b - a).x))) @ G.R('X', 90 * (k % 2))
            misc.add(G.torus(0.016, 0.004, 8, 4), gv, Mk @ G.Sc(1.6, 1, 1))
    # wiring harness along the left rail to a plug at the tongue
    hp = [Vector((-2.9, 0.75, zr + 0.02)), Vector((-2.85, 0.5, zr + 0.06)), Vector((0.9, 0.5, zr + 0.06)),
          Vector((2.45, 0.08, zr + 0.06)), Vector((3.2, 0.06, zr + 0.06)), Vector((3.35, 0.15, zr - 0.08))]
    misc.add(G.tube(hp, 0.005, 6, True), m['ink'])
    fo = fr.obj('Trailer_Frame', coll, bevel=0.003, bevel_seg=1)
    rs.obj('Trailer_Running', coll, bevel=0.003, bevel_seg=1)
    wh.obj('Trailer_Wheels', coll, sharp=50)
    ty.obj('Trailer_Tyres', coll, sharp=60)
    bk.obj('Trailer_Bunks', coll, bevel=0.008, bevel_seg=2)
    mo = misc.obj('Trailer_Fittings', coll, sharp=40)
    return coll


# ----------------------------------------------------------------------------- build all

def _mats():
    d = rs_mats.all_misc()
    d['galv'] = L('Metal_Galvanized')
    d['rust'] = L('Metal_Rust')
    d['enamel'] = rs_mats.simple('M_Enamel_White', (0.78, 0.78, 0.75), 0.22, coat=0.4, noise_amt=0.15)
    d['winch'] = rs_mats.simple('M_Winch_Black', (0.02, 0.02, 0.02), 0.45, coat=0.2, noise_amt=0.3)
    d['strap'] = rs_mats.simple('M_Winch_Strap', (0.08, 0.10, 0.16), 0.75, sheen=0.5, noise_amt=0.3)
    d['red'] = rs_mats.simple('M_Lens_Red', (0.45, 0.01, 0.01), 0.15, coat=1.0)
    d['amber'] = rs_mats.simple('M_Lens_Amber', (0.8, 0.3, 0.0), 0.15, coat=1.0)
    d['retro_red'] = rs_mats.retroreflector('M_Retro_Red', (0.5, 0.01, 0.01))
    d['paper'] = rs_mats.simple('M_Newsprint', (0.55, 0.54, 0.5), 0.85, noise_amt=0.4, noise_scale=90)
    d['label'] = rs_mats.simple('M_Label_Faded', (0.62, 0.62, 0.58), 0.6, noise_amt=0.25, noise_scale=30)
    return d


def build_all(rng):
    m = _mats()
    out = {}
    out[street_light(rng, m).name] = 'light'
    out[parking_light(rng, m).name] = 'light'
    out[picnic_table(rng, m).name] = 'other'
    out[trash_barrel(rng, m).name] = 'other'
    out[bollard(rng, m, 'A', 0.75, 2.0, 30).name] = 'other'
    out[bollard(rng, m, 'B', 0.60, 6.0, 200).name] = 'other'
    out[bollard(rng, m, 'C', 0.90, 1.0, 110, square=True).name] = 'other'
    out[parking_stop(rng, m).name] = 'other'
    out[mailbox(rng, m).name] = 'other'
    out[newspaper_box(rng, m).name] = 'other'
    out[ice_machine(rng, m).name] = 'other'
    out[kayak_rack(rng, m).name] = 'other'
    out[rope_fence(rng, m).name] = 'other'
    out[boat_trailer(rng, m).name] = 'trailer'
    return out


def reference_post(coll, loc):
    """1.8 m black/white banded reference post (preview only)."""
    mb = G.MB()
    w = simple_bw()
    for i in range(18):
        mb.add(G.box(0.04, 0.04, 0.1, (0, 0, 0.05 + 0.1 * i)), w[i % 2])
    o = mb.obj('PRV_RefPost_1m8', coll, smooth=False)
    o.location = Vector(loc)
    return o


def simple_bw():
    return (rs_mats.simple('M_PRV_Black', (0.02, 0.02, 0.02), 0.5), rs_mats.simple('M_PRV_White', (0.8, 0.8, 0.8), 0.5))
