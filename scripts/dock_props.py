"""Dock fittings, signs and practical lights (world coordinates), for build_dock.py."""
import math
import random

import bpy
from mathutils import Matrix, Vector

import common
from dock_geo import MB, mat_loc_rot, catenary, hand_text, plain_text, instance, sign_frame, light
from dock_mats import M, simple, emis
import dock_structure as S

# ----------------------------------------------------------------------------- parameters
WARM = (1.0, 0.66, 0.36)          # ~2700 K
FESTOON_COL = (1.0, 0.62, 0.30)   # ~2400 K filament
COOL = (0.82, 0.92, 1.0)
GREEN = (0.15, 1.0, 0.35)
FESTOON_SIDE_X = S.PIER_X - S.PIER_HALF - 0.09
FESTOON_POSTS_Y = [59.2, 64.8, 70.4, 76.0, 81.6, 87.2, 91.7]
FESTOON_TOP = 3.55
FESTOON_SAG = 0.32
FESTOON_PITCH = 0.55
FESTOON_W = 16.0                    # W per bulb light
FESTOON_EMIS = 4.0
PEDESTAL_POS = [(-29.02, 70.0), (-29.02, 79.0)]
PEDESTAL_W = 45.0
FISH_POS = (-36.1, 57.85)
FISH_W = 70.0
UW_W = 90.0
CLEATS = (
    [((-31.02, y), 90) for y in (62.9, 74.2, 86.1)] + [((-28.98, y), 90) for y in (63.1, 74.0, 85.9)] +
    [((x, 94.83), 0) for x in (-35.4, -30.9, -27.1, -24.3)] + [((-36.82, 93.5), 90), ((-23.18, 93.5), 90)] +
    [((x, fy + s * 0.36), 0) for (_, _, fy) in S.FINGERS for x in (-26.6, -23.35) for s in (-1, 1)] +
    [((x, 55.78), 0) for x in S.WALL_CLEAT_X]
)


def build_props(coll, lgt, info, rnd):
    galv = M('Metal_Galvanized')
    rope = M('Rope')
    cleat_me = cleat_mesh()
    for i, ((x, y), rz) in enumerate(CLEATS):
        z = S.WALL_TOP if y < 56 else S.DECK_Z
        instance(cleat_me, f'Dock_Cleat.{i:02d}', coll, (x, y, z), (0, 0, math.radians(rz + rnd.uniform(-2, 2))))
    festoon(coll, lgt, rnd)
    pedestals(coll, lgt, rnd)
    fish_station(coll, lgt, rnd)
    fenders(coll, rnd)
    ladder(coll)
    dock_boxes(coll, rnd)
    signs(coll, rnd)
    fuel_pump(coll, rnd)
    small_props(coll, rnd)
    life_ring(coll, rnd)
    underwater_lights(coll, lgt)


# ============================================================================= pieces


def no_shadow(ob):
    """Lamp housings that enclose a real light must not block it."""
    ob.visible_shadow = False
    return ob


def cleat_mesh():
    """Cast galvanised dock cleat, 0.25 m long, along local X, base at z=0."""
    galv = M('Metal_Galvanized')
    mb = MB('Dock_Cleat')
    pts = []
    for i in range(13):
        t = -1 + 2 * i / 12
        pts.append(Vector((t * 0.125, 0, 0.052 + 0.012 * (1 - t * t) - 0.006 * abs(t) ** 3)))
    mb.tube(galv, pts, 0.017, 10, rfn=lambda f: 1.0 - 0.45 * abs(2 * f - 1) ** 2)
    for sx in (-0.045, 0.045):
        mb.cyl(galv, 0.019, 0.055, 10, Matrix.Translation((sx, 0, 0)), r2=0.015)
    mb.box(galv, (0.13, 0.05, 0.01), loc=(0, 0, 0.005), bevel=0.004)
    for sx in (-0.05, 0.05):
        mb.cyl(galv, 0.009, 0.006, 6, Matrix.Translation((sx, 0, 0.01)), smooth=False)
    return mb.mesh(sharp_angle=40)


def festoon(coll, lgt, rnd):
    """String lights on posts down the west side of the main pier: sagging wire, sockets, emissive bulbs."""
    wood = M('Wood_Dock')
    galv = M('Metal_Galvanized')
    rubber = M('Rubber')
    em = emis('Dock_Festoon', FESTOON_COL, FESTOON_EMIS)
    posts = MB('Dock_Festoon_Posts')
    wire = MB('Dock_Festoon_Wire')
    bulbs = MB('Dock_Festoon_Bulbs')
    tops = []
    for i, y in enumerate(FESTOON_POSTS_Y):
        x = FESTOON_SIDE_X - 0.02 if y < 91.5 else -31.7
        lean = rnd.uniform(-0.012, 0.012)
        top = FESTOON_TOP + rnd.uniform(-0.06, 0.06)
        if y > 91.5:   # last post stands on the T-head deck
            zb = S.DECK_Z
            x = -31.7
        else:
            zb = S.DECK_Z - 0.3      # bolted to the outside of the fascia
        a = Vector((x, y, zb))
        b = Vector((x + lean, y + rnd.uniform(-0.01, 0.01), top))
        posts.box_between(wood, a, b, 0.09, 0.09, bevel=0.008)
        if y < 91.5:
            for dz in (0.08, 0.2):
                posts.cyl(galv, 0.012, 0.15, 6, Matrix.Translation((x - 0.075, y, zb + dz)) @
                          Matrix.Rotation(math.pi / 2, 4, 'Y'), smooth=False)
        # galvanised eye + hook at the top
        posts.torus(galv, 0.022, 0.005, 12, 6, Matrix.Translation((b.x + 0.06, b.y, top - 0.08)) @
                    Matrix.Rotation(math.pi / 2, 4, 'X'))
        tops.append(Vector((b.x + 0.06, b.y, top - 0.1)))
    nb = 0
    for a, b in zip(tops, tops[1:]):
        span = (b - a).length
        sag = FESTOON_SAG * span / 5.6 * rnd.uniform(0.85, 1.15)
        pts = catenary(a, b, sag, 24)
        wire.tube(rubber, pts, 0.004, 5, caps=False)
        n = max(2, int(span / FESTOON_PITCH))
        for k in range(1, n):
            t = k / n
            p = a.lerp(b, t)
            p.z -= sag * 4 * t * (1 - t)
            # socket + S14 bulb hanging below the wire
            sw = rnd.uniform(-0.08, 0.08)
            M4 = Matrix.Translation(p) @ Matrix.Rotation(sw, 4, 'Y')
            bulbs.cyl(rubber, 0.012, 0.045, 8, M4 @ Matrix.Translation((0, 0, -0.045)))
            bulbs.lathe(em, [(0.010, 0.0), (0.020, -0.012), (0.024, -0.035), (0.022, -0.055), (0.013, -0.07), (0.0, -0.075)],
                        10, M4 @ Matrix.Translation((0, 0, -0.045)), close_top=False)
            c = M4 @ Vector((0, 0, -0.085))
            light(lgt, f'LGT_Dock_Festoon.{nb:03d}', 'POINT', c, FESTOON_W, FESTOON_COL, radius=0.024)
            nb += 1
    posts.build(coll, sharp_angle=35)
    wire.build(coll)
    no_shadow(bulbs.build(coll))


def pedestals(coll, lgt, rnd):
    """Power/water pedestals: grey body, receptacle covers, water bib, warm globe light on top."""
    body_m = M('Plastic_Tint')
    galv = M('Metal_Galvanized')
    rubber = M('Rubber')
    em = emis('Dock_PedestalGlobe', WARM, 3.0)
    lens = simple('M_Dock_Lens_Frosted', (0.9, 0.88, 0.85), 0.4, **{'Transmission Weight': 0.6})
    for i, (x, y) in enumerate(PEDESTAL_POS):
        mb = MB(f'Dock_Pedestal_{i + 1}')
        z0 = S.DECK_Z
        mb.box(body_m, (0.30, 0.24, 0.05), loc=(0, 0, 0.025), bevel=0.01, seg=2)
        mb.box(body_m, (0.24, 0.20, 0.98), loc=(0, 0, 0.53), bevel=0.03, seg=3)
        mb.box(body_m, (0.27, 0.23, 0.05), loc=(0, 0, 1.03), bevel=0.015, seg=2)
        # receptacle covers on both faces (facing W into the pier and E toward the slip)
        for sx in (-1, 1):
            for k, zz in enumerate((0.78, 0.6)):
                mb.box(body_m, (0.035, 0.14, 0.12), loc=(sx * 0.125, 0, zz), rot=(0, sx * 0.12, 0), bevel=0.008, seg=2)
            # breaker window
            mb.box(rubber, (0.01, 0.12, 0.07), loc=(sx * 0.121, 0, 0.92), bevel=0.003)
        # water bib + hose thread
        mb.cyl(galv, 0.012, 0.07, 8, Matrix.Translation((0, 0.1, 0.42)) @ Matrix.Rotation(-math.pi / 2, 4, 'X'))
        mb.cyl(galv, 0.016, 0.04, 8, Matrix.Translation((0, 0.165, 0.42)) @ Matrix.Rotation(math.pi, 4, 'X'))
        mb.torus(galv, 0.03, 0.006, 12, 6, Matrix.Translation((0, 0.15, 0.47)))
        # globe light
        mb.lathe(body_m, [(0.07, 1.055), (0.075, 1.07), (0.06, 1.08)], 16)
        gb = MB(f'Dock_Pedestal_{i + 1}_Globe')
        gb.lathe(em, [(0.058, 1.08), (0.072, 1.12), (0.074, 1.16), (0.06, 1.2), (0.03, 1.225), (0.0, 1.23)], 16)
        gb.lathe(body_m, [(0.0, 1.245), (0.035, 1.24), (0.065, 1.225), (0.07, 1.21)], 16)
        no_shadow(gb.build(coll, loc=(x, y, z0), color=(0.72, 0.73, 0.72)))
        ob = mb.build(coll, sharp_angle=40, loc=(x, y, z0), rot=(0, 0, rnd.uniform(-0.04, 0.04)), color=(0.72, 0.73, 0.72))
        light(lgt, f'LGT_Dock_Pedestal.{i}', 'POINT', (x, y, z0 + 1.15), PEDESTAL_W, WARM, radius=0.065)


def fish_station(coll, lgt, rnd):
    """Fish-cleaning table with sink, faucet, small shed roof, cool-white tube light and a coiled hose."""
    x0, y0 = FISH_POS
    z0 = S.DECK_Z
    fg = M('Fiberglass_White')
    galv = M('Metal_Galvanized')
    wood = M('Wood_Dock')
    hose_m = M('Plastic_Tint')
    em = emis('Dock_CoolTube', COOL, 4.0)
    mb = MB('Dock_FishStation')
    top = z0 + 0.92
    W, D = 0.62, 1.25          # X, Y
    # table top with a sink cut-out (sink at north end)
    mb.box(fg, (W, D - 0.5, 0.05), loc=(x0, y0 - 0.25, top - 0.025), bevel=0.012, seg=2)
    mb.box(fg, (W, 0.08, 0.05), loc=(x0, y0 + D / 2 - 0.04, top - 0.025), bevel=0.01, seg=2)
    for sx in (-1, 1):
        mb.box(fg, (0.08, 0.42, 0.05), loc=(x0 + sx * (W / 2 - 0.04), y0 + 0.39, top - 0.025), bevel=0.01, seg=2)
    # sink basin
    mb.box(fg, (W - 0.16, 0.42, 0.02), loc=(x0, y0 + 0.39, top - 0.24), bevel=0.005)
    for sx in (-1, 1):
        mb.box(fg, (0.015, 0.42, 0.22), loc=(x0 + sx * (W / 2 - 0.085), y0 + 0.39, top - 0.13))
    for sy in (-1, 1):
        mb.box(fg, (W - 0.16, 0.015, 0.22), loc=(x0, y0 + 0.39 + sy * 0.205, top - 0.13))
    mb.cyl(galv, 0.03, 0.4, 10, Matrix.Translation((x0, y0 + 0.39, top - 0.65)))   # drain pipe to the water
    # back splash board
    mb.box(fg, (0.03, D, 0.25), loc=(x0 - W / 2 - 0.015, y0, top + 0.12), bevel=0.008)
    # cutting board
    mb.box(M('Plastic_Tint'), (0.36, 0.5, 0.018), loc=(x0 + 0.03, y0 - 0.25, top + 0.009), rot=(0, 0, 0.04), bevel=0.004)
    # galvanised square-tube legs + rails
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box(galv, (0.04, 0.04, top - z0 - 0.05), loc=(x0 + sx * (W / 2 - 0.05), y0 + sy * (D / 2 - 0.06),
                                                           (top + z0) / 2 - 0.025), bevel=0.004)
        mb.box(galv, (0.03, D - 0.12, 0.03), loc=(x0 + sx * (W / 2 - 0.05), y0, z0 + 0.25), bevel=0.003)
    # roof: two back posts + knee braces + rafters + corrugated sheet
    roof_z = z0 + 2.35
    for sy in (-1, 1):
        py = y0 + sy * 0.7
        mb.box_between(wood, Vector((x0 - W / 2 - 0.1, py, z0)), Vector((x0 - W / 2 - 0.1, py, roof_z + 0.08)), 0.1, 0.1,
                       bevel=0.008)
        a = Vector((x0 - W / 2 - 0.15, py, roof_z + 0.12))
        b = Vector((x0 + W / 2 + 0.25, py, roof_z - 0.06))
        mb.box_between(wood, a, b, 0.05, 0.14, bevel=0.005)
        mb.box_between(wood, Vector((x0 - W / 2 - 0.05, py, roof_z - 0.55)), Vector((x0 + 0.05, py, roof_z + 0.03)), 0.05,
                       0.09, bevel=0.005)
    # purlins
    for fx in (-0.4, 0.05, 0.5):
        zz = roof_z + 0.12 - (fx + 0.45) * 0.18 / 0.9 + 0.085
        mb.box(wood, (0.05, 1.7, 0.05), loc=(x0 + fx, y0, zz), bevel=0.004)
    # corrugated galvanised sheet (sine wave across Y)
    rows = []
    nyc = 64
    slope = -0.2
    for i in range(3):
        fx = -0.62 + 1.32 * i / 2
        row = []
        for j in range(nyc + 1):
            yy = -0.95 + 1.9 * j / nyc
            row.append(Vector((x0 + fx, y0 + yy, roof_z + 0.23 + fx * slope + 0.012 * math.sin(yy * 2 * math.pi / 0.076))))
        rows.append(row)
    mb.quad_strip(galv, rows, smooth=True)
    # cool-white tube fixture under the roof
    fz = roof_z - 0.02
    mb.box(galv, (0.09, 0.7, 0.04), loc=(x0 + 0.1, y0, fz), bevel=0.006)
    mb.cyl(em, 0.013, 0.62, 10, Matrix.Translation((x0 + 0.1, y0 - 0.31, fz - 0.03)) @ Matrix.Rotation(-math.pi / 2, 4, 'X'))
    light(lgt, 'LGT_Dock_FishStation', 'AREA', (x0 + 0.1, y0, fz - 0.05), FISH_W, COOL, size=(0.06, 0.62))
    # faucet on a riser at the back
    mb.cyl(galv, 0.014, 0.42, 8, Matrix.Translation((x0 - W / 2 + 0.06, y0 + 0.39, top)))
    pts = [Vector((x0 - W / 2 + 0.06, y0 + 0.39, top + 0.42))]
    for i in range(1, 9):
        a = math.pi * i / 8
        pts.append(Vector((x0 - W / 2 + 0.06 + 0.09 * (1 - math.cos(a)), y0 + 0.39, top + 0.42 + 0.09 * math.sin(a))))
    pts.append(pts[-1] + Vector((0, 0, -0.06)))
    mb.tube(galv, pts, 0.012, 8)
    mb.cyl(galv, 0.012, 0.05, 6, Matrix.Translation((x0 - W / 2 + 0.06, y0 + 0.39, top + 0.3)) @ Matrix.Rotation(math.pi / 2, 4, 'Y'))
    mb.build(coll, sharp_angle=35)

    # garden hose: hung in loops on a hook on the north post, then running to a spray nozzle on the table
    hb = MB('Dock_FishStation_Hose')
    hx, hy, hz = x0 - W / 2 - 0.1, y0 + 0.7 + 0.07, z0 + 1.45
    hb.cyl(galv, 0.008, 0.1, 6, Matrix.Translation((hx, hy - 0.06, hz)) @ Matrix.Rotation(-math.pi / 2, 4, 'X'))
    for k in range(5):
        R = 0.17 + 0.012 * k
        pts = []
        for i in range(33):
            a = 2 * math.pi * i / 32
            pts.append(Vector((hx + math.sin(a) * R * 0.3 + 0.012 * k, hy + 0.02 + 0.016 * k, hz - R + math.cos(a) * R * 1.05)))
        hb.tube(hose_m, pts, 0.0095, 8, closed=True, caps=False)
    run = [Vector((hx + 0.05, hy + 0.08, hz - 0.33)), Vector((hx + 0.15, hy + 0.12, z0 + 0.35)),
           Vector((hx + 0.35, hy + 0.05, z0 + 0.03)), Vector((x0 + 0.2, y0 + 0.75, z0 + 0.02)),
           Vector((x0 + W / 2 + 0.06, y0 + 0.2, z0 + 0.45)), Vector((x0 + W / 2 - 0.02, y0 - 0.1, top + 0.03)),
           Vector((x0 + 0.1, y0 - 0.45, top + 0.012))]
    hb.tube(hose_m, smooth_path(run, 8), 0.0095, 8)
    hb.cyl(galv, 0.016, 0.16, 10, Matrix.Translation(run[-1]) @ Matrix.Rotation(math.radians(100), 4, 'X') @
           Matrix.Rotation(0.4, 4, 'Y'))
    hb.build(coll, color=(0.08, 0.32, 0.1))


def smooth_path(pts, sub=6):
    """Catmull-Rom through pts."""
    P = [Vector(p) for p in pts]
    out = []
    for i in range(len(P) - 1):
        p0 = P[i - 1] if i > 0 else P[i]
        p1, p2 = P[i], P[i + 1]
        p3 = P[i + 2] if i + 2 < len(P) else P[i + 1]
        for k in range(sub):
            t = k / sub
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-1])
    return out


def tyre_mesh():
    mb = MB('Dock_Tyre')
    rub = M('Rubber')
    mb.torus(rub, 0.27, 0.085, 32, 12, squash=1.15, square=0.55)
    # tread blocks as a ring of shallow bumps (cheap): second torus slightly larger, low-res, flattened
    return mb.mesh(sharp_angle=60)


def fender_mesh():
    """Cylindrical vinyl fender 0.2 x 0.6 with eyes, axis along Z, top eye at z=0."""
    mb = MB('Dock_Fender')
    pl = M('Plastic_Tint')
    prof = [(0.0, -0.66), (0.04, -0.655), (0.075, -0.635), (0.095, -0.6), (0.1, -0.55), (0.1, -0.12), (0.095, -0.07),
            (0.075, -0.035), (0.04, -0.015), (0.0, -0.01)]
    mb.lathe(pl, prof, 20)
    mb.torus(pl, 0.025, 0.008, 12, 6, Matrix.Translation((0, 0, 0.012)) @ Matrix.Rotation(math.pi / 2, 4, 'X'))
    return mb.mesh()


def fenders(coll, rnd):
    """Tyres hung on short ropes from the T-head and finger piles; vinyl fenders on the fingers."""
    rope = M('Rope')
    tme = tyre_mesh()
    fme = fender_mesh()
    rb = MB('Dock_Fender_Ropes')
    # tyres on the outer face of the T-head north rub rail and finger rub rails
    spots = [((-35.0, 95.42), (0, 1)), ((-29.0, 95.42), (0, 1)), ((-25.3, 95.42), (0, 1)), ((-31.8, 95.42), (0, 1)),
             ((-24.5, S.FINGERS[0][2] + 0.92), (0, 1)), ((-24.0, S.FINGERS[1][2] - 0.92), (0, -1)),
             ((-37.43, 93.5), (-1, 0))]
    for i, ((x, y), n) in enumerate(spots):
        n = Vector((*n, 0))
        zc = S.DECK_Z - 0.62 + rnd.uniform(-0.05, 0.05)
        c = Vector((x, y, zc)) + n * 0.1
        rz = math.atan2(n.y, n.x) + math.pi / 2
        instance(tme, f'Dock_Tyre.{i}', coll, c, (math.pi / 2 + rnd.uniform(-0.15, 0.05), rnd.uniform(-0.1, 0.1), rz))
        # rope: from the tyre's top through the hole, over the rub rail to the deck edge
        top = c + Vector((0, 0, 0.3))
        a = top - n * 0.0
        pts = [c + Vector((0, 0, 0.2)) - n * 0.03, top + n * 0.01, top + Vector((0, 0, 0.2)) - n * 0.02,
               Vector((x, y, S.DECK_Z + 0.02)) - n * 0.25, Vector((x, y, S.DECK_Z + 0.0)) - n * 0.45]
        rb.tube(rope, smooth_path(pts, 5), 0.011, 6)
    # vinyl fenders hanging from finger cleats
    for i, (x, fi, s) in enumerate([(-23.35, 0, -1), (-26.6, 1, 1), (-23.35, 1, 1)]):
        fy = S.FINGERS[fi][2]
        y = fy + s * (S.FINGER_HALF + 0.52)
        top = Vector((x + 0.2, y, S.DECK_Z - 0.25))
        instance(fme, f'Dock_Fender.{i}', coll, top, (rnd.uniform(-0.05, 0.05), s * 0.05, 0),
                 color=(0.9, 0.9, 0.88) if i != 1 else (0.06, 0.18, 0.45))
        cl = Vector((x, fy + s * 0.36, S.DECK_Z + 0.05))
        pts = [top + Vector((0, 0, 0.02)), top + Vector((0, 0, 0.35)), Vector((x + 0.1, y - s * 0.12, S.DECK_Z + 0.06)),
               Vector((x + 0.05, fy + s * 0.5, S.DECK_Z + 0.04)), cl]
        rb.tube(rope, smooth_path(pts, 5), 0.009, 6)
    rb.build(coll)


def ladder(coll):
    """Galvanised dock ladder at the west end of the T-head north face, into the water."""
    galv = M('Metal_Galvanized')
    mb = MB('Dock_Ladder')
    x0 = -35.9
    yf = S.THEAD[3] + 0.44
    hw = 0.22
    for sx in (-hw, hw):
        x = x0 + sx
        pts = [Vector((x, yf, -1.3)), Vector((x, yf, S.DECK_Z + 0.7))]
        for i in range(1, 10):
            a = math.pi * i / 10
            pts.append(Vector((x, yf - 0.25 + 0.25 * math.cos(a), S.DECK_Z + 0.7 + 0.25 * math.sin(a))))
        pts += [Vector((x, yf - 0.5, S.DECK_Z + 0.7)), Vector((x, yf - 0.5, S.DECK_Z + 0.01))]
        mb.tube(galv, pts, 0.019, 10)
        mb.cyl(galv, 0.045, 0.01, 10, Matrix.Translation((x, yf - 0.5, S.DECK_Z)))
        for z in (S.DECK_Z - 0.12, -0.5):
            mb.box(galv, (0.035, 0.1, 0.01), loc=(x, yf - 0.05, z), bevel=0.002)
    z = -1.2
    while z < S.DECK_Z:
        mb.box(galv, (2 * hw, 0.06, 0.025), loc=(x0, yf, z), bevel=0.004)
        z += 0.3
    mb.build(coll, sharp_angle=40)


def dock_boxes(coll, rnd):
    """Two white fibreglass dock boxes with lids, handles and hasps."""
    fg = M('Fiberglass_White')
    galv = M('Metal_Galvanized')
    mb = MB('Dock_DockBox')
    L, W, H = 1.45, 0.62, 0.58
    mb.box(fg, (L, W, H - 0.08), loc=(0, 0, (H - 0.08) / 2 + 0.02), bevel=0.04, seg=3)
    mb.box(fg, (L - 0.06, W - 0.06, 0.03), loc=(0, 0, 0.015), bevel=0.01)
    mb.box(fg, (L + 0.04, W + 0.04, 0.09), loc=(0, 0, H - 0.03), bevel=0.035, seg=3)
    for sx in (-1, 1):
        mb.box(galv, (0.012, 0.16, 0.03), loc=(sx * (L / 2 + 0.03), 0, H - 0.2), bevel=0.004)
        mb.box(galv, (0.018, 0.02, 0.05), loc=(sx * (L / 2 + 0.018), -0.07, H - 0.2), bevel=0.003)
        mb.box(galv, (0.018, 0.02, 0.05), loc=(sx * (L / 2 + 0.018), 0.07, H - 0.2), bevel=0.003)
    mb.box(galv, (0.06, 0.012, 0.11), loc=(0, W / 2 + 0.03, H - 0.09), bevel=0.003)
    mb.torus(galv, 0.022, 0.005, 12, 6, Matrix.Translation((0, W / 2 + 0.05, H - 0.15)))
    me = mb.mesh(sharp_angle=40)
    instance(me, 'Dock_DockBox.0', coll, (-34.6, 94.42, S.DECK_Z), (0, 0, math.pi + rnd.uniform(-0.03, 0.03)))
    instance(me, 'Dock_DockBox.1', coll, (-29.65, 56.42, S.DECK_Z), (0, 0, math.pi + rnd.uniform(-0.03, 0.03)))


def board_sign(name, coll, frame, w, h, t, board_mat, board_col, text_lines, rnd, text_col, hand=True, border=None):
    """Sign board + text (separate objects so tintable paints get their own colours)."""
    mb = MB(name + '_Board')
    mb.box(board_mat, (w, h, t), frame @ Matrix.Translation((0, 0, -t / 2)), bevel=0.006, seg=2)
    mb.build(coll, sharp_angle=40, color=board_col)
    if border:
        bm = MB(name + '_Border')
        bw, bcol = border
        for (cx, cy, sw, sh) in ((0, h / 2 - bw / 2, w - 0.02, bw), (0, -h / 2 + bw / 2, w - 0.02, bw),
                                 (w / 2 - bw / 2, 0, bw, h - 0.02), (-w / 2 + bw / 2, 0, bw, h - 0.02)):
            bm.box(M('Metal_Painted'), (sw, sh, 0.002), frame @ Matrix.Translation((cx, cy, 0.001)))
        bm.build(coll, color=bcol)
    tb = MB(name + '_Text')
    tm = M('Wood_Painted') if hand else M('Metal_Painted')
    for (txt, size, dy) in text_lines:
        L = frame @ Matrix.Translation((0, dy, 0.0012))
        if hand:
            hand_text(tb, tm, txt, size, L, rnd, extrude=0.0012)
        else:
            plain_text(tb, tm, txt, size, L, extrude=0.0012)
    tb.build(coll, color=text_col)


def signs(coll, rnd):
    wood = M('Wood_Dock')
    galv = M('Metal_Galvanized')
    # ---- hand-lettered BAIT - ICE - FUEL on two posts at the landing's north edge, facing the water
    posts = MB('Dock_Sign_Bait_Posts')
    y = S.LANDING[3] - 0.08
    for x in (-34.75, -32.45):
        posts.box_between(wood, Vector((x, y, S.DECK_Z - 0.35)), Vector((x + rnd.uniform(-.01, .01), y, 2.95)), 0.09, 0.09,
                          bevel=0.008)
    posts.build(coll, sharp_angle=35)
    fr = sign_frame((-33.6, y + 0.07, 2.55), (0, 1, 0)) @ Matrix.Rotation(math.radians(-1.2), 4, 'Z')
    board_sign('Dock_Sign_Bait', coll, fr, 2.5, 0.52, 0.025, M('Wood_Painted'), (0.86, 0.84, 0.76),
               [('BAIT - ICE - FUEL', 0.24, 0.0)], rnd, (0.55, 0.06, 0.04), hand=True)
    # ---- NO WAKE regulatory sign on the T-head's east corner pile, facing east (toward the channel)
    fr = sign_frame((-23.15 + 0.2, 95.18, 2.35), (1, 0, 0))
    bm = MB('Dock_Sign_NoWake_Bracket')
    for dz in (-0.15, 0.15):
        bm.box(galv, (0.18, 0.05, 0.01), loc=(-23.15 + 0.1, 95.18, 2.35 + dz), bevel=0.002)
        bm.torus(galv, 0.165, 0.008, 20, 6, Matrix.Translation((-23.15, 95.18, 2.35 + dz)))
    bm.build(coll, sharp_angle=40)
    board_sign('Dock_Sign_NoWake', coll, fr, 0.62, 0.46, 0.012, M('Metal_Painted'), (0.86, 0.86, 0.84),
               [('NO WAKE', 0.13, 0.04), ('IDLE SPEED', 0.06, -0.12)], rnd, (0.02, 0.02, 0.02), hand=False,
               border=(0.035, (0.95, 0.38, 0.03)))


def fuel_pump(coll, rnd):
    """Generic marine fuel dispenser (no brand) with hose and nozzle on the T-head."""
    x0, y0 = -25.3, 94.32
    z0 = S.DECK_Z
    paint = M('Metal_Painted')
    galv = M('Metal_Galvanized')
    rub = M('Rubber')
    W, D, H = 0.62, 0.42, 1.42
    body = MB('Dock_FuelPump_Body')
    body.box(paint, (W + 0.08, D + 0.08, 0.1), loc=(0, 0, 0.05), bevel=0.01)          # plinth
    body.box(paint, (W, D, H - 0.42), loc=(0, 0, 0.1 + (H - 0.42) / 2), bevel=0.02, seg=2)
    body.box(paint, (W + 0.02, D + 0.02, 0.04), loc=(0, 0, H - 0.3), bevel=0.01)
    body.build(coll, sharp_angle=40, loc=(x0, y0, z0), color=(0.82, 0.83, 0.82))
    head = MB('Dock_FuelPump_Head')
    head.box(paint, (W - 0.02, D - 0.04, 0.32), loc=(0, 0, H - 0.12), bevel=0.03, seg=3)
    head.build(coll, sharp_angle=40, loc=(x0, y0, z0), color=(0.05, 0.2, 0.42))
    # display windows, buttons, holster
    det = MB('Dock_FuelPump_Detail')
    dark = simple('M_Dock_Display', (0.01, 0.012, 0.012), 0.08)
    red = simple('M_Dock_Red_Button', (0.6, 0.02, 0.02), 0.35)
    for sy in (-1, 1):
        det.box(dark, (0.36, 0.006, 0.2), loc=(0, sy * (D / 2 + 0.003), 0.95), bevel=0.003)
        det.box(dark, (0.22, 0.006, 0.05), loc=(0, sy * (D / 2 + 0.003), 0.78), bevel=0.002)
    det.cyl(red, 0.03, 0.02, 12, Matrix.Translation((W / 2 - 0.1, D / 2, 0.6)) @ Matrix.Rotation(-math.pi / 2, 4, 'X'))
    det.box(galv, (0.04, 0.12, 0.2), loc=(W / 2 + 0.02, 0, 0.75), bevel=0.008)
    # nozzle in holster
    noz = [Vector((W / 2 + 0.05, 0.0, 0.84)), Vector((W / 2 + 0.06, 0.0, 0.7)), Vector((W / 2 + 0.09, 0.0, 0.62)),
           Vector((W / 2 + 0.06, 0.0, 0.5))]
    det.tube(galv, noz, 0.015, 8)
    det.box(M('Rubber'), (0.04, 0.035, 0.14), loc=(W / 2 + 0.06, 0, 0.9), bevel=0.01)
    # hose from the head down in a loop to the nozzle
    pts = [Vector((W / 2 - 0.02, 0.1, 1.15)), Vector((W / 2 + 0.12, 0.15, 1.05)), Vector((W / 2 + 0.25, 0.22, 0.5)),
           Vector((W / 2 + 0.22, 0.12, 0.08)), Vector((W / 2 + 0.12, 0.0, 0.25)), Vector((W / 2 + 0.07, 0.0, 0.84)),
           Vector((W / 2 + 0.06, 0.0, 0.97))]
    det.tube(rub, smooth_path(pts, 8), 0.016, 8)
    det.build(coll, sharp_angle=40, loc=(x0, y0, z0))
    # MARINE FUEL lettering front (north) and back (south), white on the blue head
    tx = MB('Dock_FuelPump_Text')
    for n in ((0, 1, 0), (0, -1, 0)):
        fr = sign_frame((0, n[1] * (D / 2 - 0.02 + 0.001), H - 0.1), n)
        plain_text(tx, M('Metal_Painted'), 'MARINE FUEL', 0.075, fr, extrude=0.001)
        fr2 = sign_frame((0, n[1] * (D / 2 + 0.007), 0.32), n)
        plain_text(tx, M('Metal_Painted'), 'GASOLINE  -  DIESEL', 0.035, fr2, extrude=0.001)
    tx.build(coll, loc=(x0, y0, z0), color=(0.9, 0.9, 0.88))


def small_props(coll, rnd):
    """5-gallon buckets, cooler, fishing rods in holders, coiled mooring lines."""
    pl = M('Plastic_Tint')
    galv = M('Metal_Galvanized')
    rope = M('Rope')
    # ---- bucket mesh (open, hollow, rim, wire handle)
    bk = MB('Dock_Bucket')
    outer = [(0.142, 0.0), (0.148, 0.01), (0.16, 0.30), (0.165, 0.31), (0.165, 0.335), (0.17, 0.34), (0.17, 0.365),
             (0.162, 0.37)]
    inner = [(0.155, 0.37), (0.155, 0.34), (0.15, 0.31), (0.137, 0.02), (0.0, 0.015)]
    bk.lathe(pl, outer + inner, 24, close_bottom=True)
    # wire handle lying folded to one side
    hpts = [Vector((0.172 * math.cos(math.pi * i / 16), 0.0, 0.33))
            for i in range(17)]
    for i, p in enumerate(hpts):
        t = i / 16
        p.y = -0.1 * math.sin(math.pi * t)
        p.z = 0.33 + 0.045 * math.sin(math.pi * t) - 0.06 * math.sin(math.pi * t) ** 2
    bk.tube(galv, hpts, 0.0028, 5)
    bme = bk.mesh()
    buckets = [((-35.35, 57.25, S.DECK_Z), 0.3, (0.9, 0.9, 0.86)), ((-35.15, 57.6, S.DECK_Z), 1.4, (0.95, 0.42, 0.06)),
               ((-31.6, 94.55, S.DECK_Z), 2.0, (0.92, 0.92, 0.88)), ((-23.7, 78.25, S.DECK_Z), 0.8, (0.92, 0.92, 0.88))]
    for i, (p, rz, col) in enumerate(buckets):
        instance(bme, f'Dock_Bucket.{i}', coll, p, (0, 0, rz), color=col)
    # ---- cooler
    cb = MB('Dock_Cooler')
    Lc, Wc, Hc = 0.72, 0.42, 0.42
    cb.box(pl, (Lc, Wc, Hc - 0.06), loc=(0, 0, (Hc - 0.06) / 2), bevel=0.035, seg=3)
    cb.build(coll, sharp_angle=40, loc=(-32.5, 94.42, S.DECK_Z), rot=(0, 0, 0.12), color=(0.85, 0.86, 0.84))
    cl = MB('Dock_Cooler_Lid')
    cl.box(pl, (Lc + 0.01, Wc + 0.01, 0.07), loc=(0, 0, Hc - 0.03), bevel=0.03, seg=3)
    for sx in (-1, 1):
        cl.box(pl, (0.05, 0.16, 0.035), loc=(sx * (Lc / 2 + 0.015), 0, Hc - 0.12), bevel=0.012, seg=2)
    cl.build(coll, sharp_angle=40, loc=(-32.5, 94.42, S.DECK_Z), rot=(0, 0, 0.12), color=(0.05, 0.28, 0.55))
    # ---- fishing rods in galvanised holders on the T-head north rim
    rods = MB('Dock_FishingRods')
    blank = simple('M_Dock_RodBlank', (0.02, 0.025, 0.03), 0.25)
    cork = simple('M_Dock_Cork', (0.42, 0.3, 0.18), 0.8)
    reel_m = M('Metal_Painted')
    for i, x in enumerate((-32.15, -31.35)):
        y = S.THEAD[3] + 0.06
        tilt = math.radians(28 + 6 * i)
        az = math.radians(8 - 18 * i)
        d = Vector((math.sin(az) * math.sin(tilt), math.cos(az) * math.sin(tilt), math.cos(tilt)))
        base = Vector((x, y + 0.02, S.DECK_Z - 0.18))
        # holder tube + clamp
        rods.cyl_between(galv, base, base + d * 0.25, 0.024, 12)
        rods.box(galv, (0.08, 0.04, 0.06), loc=(x, y - 0.0, S.DECK_Z - 0.1), bevel=0.004)
        b0 = base + d * 0.04
        b1 = b0 + d * 0.42
        rods.cyl_between(cork, b0, b1, 0.016, 10)
        rods.cyl_between(blank, b1, b0 + d * 2.15, 0.009, 8, r2=0.0016)
        # spinning reel under the rod, just above the holder
        rp = b0 + d * 0.48
        side = d.cross(Vector((1, 0, 0))).normalized()
        dn = (d.cross(side)).normalized()
        if dn.z > 0:
            dn = -dn
        rods.cyl_between(reel_m, rp, rp + dn * 0.07, 0.006, 6)
        rods.cyl_between(reel_m, rp + dn * 0.07 - d * 0.04, rp + dn * 0.07 + d * 0.05, 0.03, 14)
        rods.cyl_between(galv, rp + dn * 0.07 + d * 0.05, rp + dn * 0.07 + d * 0.075, 0.026, 14)
        # line guides
        for k, f in enumerate((0.75, 1.1, 1.4, 1.65, 1.85)):
            gp = b0 + d * f
            rods.torus(galv, 0.012 - 0.0015 * k, 0.0012, 10, 4, Matrix.Translation(gp + dn * 0.016) @
                       d.to_track_quat('Z', 'Y').to_matrix().to_4x4())
    rods.build(coll, color=(0.1, 0.1, 0.12))
    # ---- coiled mooring lines (flat Flemish coils) with tails to cleats
    coils = MB('Dock_RopeCoils')
    for (cx, cy, r1, turns, cleat) in ((-30.5, 94.45, 0.2, 9, (-30.9, 94.83)), (-24.3, 93.75, 0.17, 8, (-24.3, 94.83)),
                                       (-23.75, 77.9, 0.15, 7, (-23.35, 78.31))):
        pts = []
        steps = turns * 20
        for k in range(steps + 1):
            t = k / steps
            a = 2 * math.pi * turns * t + rnd.uniform(-0.01, 0.01)
            r = 0.035 + (r1 - 0.035) * t
            pts.append(Vector((cx + math.cos(a) * r, cy + math.sin(a) * r, S.DECK_Z + 0.0095 + 0.002 * math.sin(a * 3))))
        end = pts[-1]
        cl = Vector((*cleat, S.DECK_Z + 0.06))
        tail = [end, end.lerp(cl, 0.5) + Vector((0, 0, 0.0)), cl + Vector((0.0, 0, -0.01))]
        tail[1].z = S.DECK_Z + 0.01
        coils.tube(rope, pts + smooth_path(tail, 6)[1:], 0.0095, 6)
        # a few figure-eight turns around the cleat horns
        for k in range(3):
            q = []
            for i in range(25):
                a = 2 * math.pi * i / 24
                q.append(cl + Vector((0.1 * math.sin(a), 0.03 * math.sin(2 * a) * (1 if k % 2 else -1), 0.004 + 0.008 * k)))
            if abs(cleat[1] - 94.83) < 0.01 or abs(cleat[1] - 78.31) < 0.01:
                coils.tube(rope, q, 0.0095, 6, closed=True, caps=False)
    coils.build(coll)


def life_ring(coll, rnd):
    """Orange life ring with white bands and grab line on a post at the T-head's west end."""
    wood = M('Wood_Dock')
    galv = M('Metal_Galvanized')
    pl = M('Plastic_Tint')
    rope = M('Rope')
    px, py = -36.62, 92.35
    post = MB('Dock_LifeRing_Post')
    post.box_between(wood, Vector((px, py, S.DECK_Z - 0.3)), Vector((px, py, S.DECK_Z + 1.55)), 0.09, 0.09, bevel=0.008)
    post.box_between(wood, Vector((px - 0.045, py, S.DECK_Z + 1.55)), Vector((px + 0.045, py, S.DECK_Z + 1.55)), 0.12, 0.03,
                     bevel=0.004)
    post.cyl(galv, 0.008, 0.1, 6, Matrix.Translation((px, py + 0.04, S.DECK_Z + 1.35)) @ Matrix.Rotation(-1.35, 4, 'X'))
    post.build(coll, sharp_angle=40)
    c = Vector((px, py + 0.135, S.DECK_Z + 1.06))
    Mr = Matrix.Translation(c) @ Matrix.Rotation(math.pi / 2 - 0.12, 4, 'X')
    ring = MB('Dock_LifeRing')
    ring.torus(pl, 0.305, 0.072, 36, 12, Mr)
    ring.build(coll, color=(0.95, 0.28, 0.04))
    bands = MB('Dock_LifeRing_Bands')
    for k in range(4):
        a0 = k * math.pi / 2 + math.pi / 4
        pts = []
        for i in range(7):
            a = a0 - 0.12 + 0.24 * i / 6
            pts.append(Mr @ Vector((math.cos(a) * 0.305, math.sin(a) * 0.305, 0)))
        bands.tube(pl, pts, 0.0745, 12, caps=False)
    bands.build(coll, color=(0.9, 0.9, 0.88))
    # grab line around the outer edge, sagging between 4 tie points
    gl = MB('Dock_LifeRing_Line')
    pts = []
    for i in range(65):
        a = 2 * math.pi * i / 64
        seg = (a % (math.pi / 2)) / (math.pi / 2)
        r = 0.385 + 0.05 * math.sin(math.pi * seg)
        pts.append(Mr @ Vector((math.cos(a) * r, math.sin(a) * r, 0.0)))
    gl.tube(rope, pts, 0.006, 6, closed=True, caps=False)
    gl.build(coll)


def underwater_lights(coll, lgt):
    """Two green underwater dock lights on T-head piles, pointing down/out into the water."""
    bronze = simple('M_Dock_Bronze', (0.45, 0.3, 0.16), 0.35, 1.0)
    em = emis('Dock_UnderwaterGreen', GREEN, 6.0)
    for i, x in enumerate((-33.45, -26.55)):
        mb = MB(f'Dock_UnderwaterLight_{i + 1}')
        p = Vector((x, S.THEAD[3] + 0.18 + S.PILE_R + 0.03, -0.45))
        d = Vector((0, 0.55, -0.83)).normalized()
        mb.box(bronze, (0.12, 0.02, 0.12), loc=(x, p.y - 0.03, p.z + 0.03), bevel=0.004)
        mb.cyl_between(bronze, p, p + d * 0.22, 0.05, 16)
        mb.cyl(em, 0.042, 0.004, 16, Matrix.Translation(p + d * 0.222) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4())
        # cable up the pile to the deck
        mb.tube(M('Rubber'), [p - d * 0.02, Vector((x, p.y - 0.02, p.z + 0.2)), Vector((x, p.y - 0.02, S.DECK_Z - 0.15))],
                0.007, 6)
        mb.build(coll, sharp_angle=40)
        rot = d.to_track_quat('-Z', 'Y').to_euler()
        light(lgt, f'LGT_Dock_Underwater.{i}', 'SPOT', p + d * 0.25, UW_W, GREEN, radius=0.04, rot=rot,
              spot=(math.radians(70), 0.6))
