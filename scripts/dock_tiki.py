"""Tiki hut (palapa bar) asset for build_dock.py.
Origin = centre of the footprint at ground level, front (open view to the water) toward +Y."""
import math
import random

import bpy
from mathutils import Matrix, Vector, noise

import common
from dock_geo import MB, mat_loc_rot, catenary, hand_text, instance, sign_frame, light
from dock_mats import M, simple, emis, glass, fixed_tint
from dock_structure import add_pile

# ----------------------------------------------------------------------------- parameters
POST_HALF = 2.35          # posts at (+-2.35, +-2.35)
PLATE_Z = 2.80            # top of the eave plates
SLOPE = 1.1               # roof pitch ~47.7 deg
RAFTER_OFF = 0.105        # rafter centre below the thatch shell
PLATE_C = PLATE_Z - 0.09  # centre of the eave-plate logs (r 0.095)
APEX_Z = PLATE_C + 0.095 + 0.045 + RAFTER_OFF + SLOPE * POST_HALF
EAVE_RUN = 3.0            # roof reaches +-3.0
COUNTER_C = 1.95          # counter centre line
COUNTER_TOP = 1.07
STOOL_R = 2.62
BLADE_SPACING = 0.028
EAVE_LAYERS = 3
WARM = (1.0, 0.62, 0.32)
ROPE_COL = (1.0, 0.55, 0.25)
LANTERN_W = 35.0
ROPE_W = 5.0


def roof_z(x, y):
    return APEX_Z - SLOPE * max(abs(x), abs(y))


def build_tiki(coll, lgt, rnd):
    posts_and_beams(coll, rnd)
    rafters(coll, rnd)
    thatch(coll, rnd)
    bar(coll, rnd)
    fittings(coll, lgt, rnd)


# ============================================================================= frame


def log_between(mb, mat, a, b, r, rnd, seg=10):
    """Peeled pole: slightly irregular cylinder via add_pile (bowed, tapered)."""
    add_pile(mb, mat, a, b, r, rnd, cap_angle=rnd.uniform(0, 0.1), seg=seg)


def posts_and_beams(coll, rnd):
    wood = M('Wood_Pile')
    conc = M('Concrete_New')
    rope = M('Rope')
    mb = MB('Tiki_Posts')
    pad = MB('Tiki_Slab')
    # slab
    pad.box(conc, (6.1, 6.1, 0.18), loc=(0, 0, -0.06), bevel=0.03, seg=2)
    pad.build(coll, sharp_angle=40)
    # corner posts
    tops = {}
    for sx in (-1, 1):
        for sy in (-1, 1):
            base = Vector((sx * POST_HALF + rnd.uniform(-0.03, 0.03), sy * POST_HALF + rnd.uniform(-0.03, 0.03), -0.4))
            top = Vector((sx * POST_HALF + rnd.uniform(-0.04, 0.04), sy * POST_HALF + rnd.uniform(-0.04, 0.04),
                          PLATE_Z - 0.12 + rnd.uniform(0.0, 0.04)))
            log_between(mb, wood, base, top, rnd.uniform(0.115, 0.135), rnd, seg=14)
            tops[(sx, sy)] = top
    # eave plates: logs around the perimeter, ends crossing past the corners
    rl = MB('Tiki_Lashings')
    for sy in (-1, 1):
        a = Vector((-POST_HALF - 0.3, sy * POST_HALF, PLATE_C))
        b = Vector((POST_HALF + 0.3, sy * POST_HALF, PLATE_C + rnd.uniform(-0.02, 0.02)))
        log_between(mb, wood, a, b, 0.095, rnd)
    for sx in (-1, 1):
        a = Vector((sx * POST_HALF, -POST_HALF - 0.3, PLATE_C + 0.01))
        b = Vector((sx * POST_HALF, POST_HALF + 0.3, PLATE_C + rnd.uniform(-0.02, 0.02)))
        log_between(mb, wood, a, b, 0.09, rnd)
    # tie beams crossing in the middle + king post to the apex
    TB = PLATE_C + 0.095 + 0.08
    log_between(mb, wood, Vector((-POST_HALF - 0.05, 0.02, TB)), Vector((POST_HALF + 0.05, -0.02, TB)), 0.085, rnd)
    log_between(mb, wood, Vector((0.02, -POST_HALF - 0.05, TB + 0.01)), Vector((-0.02, POST_HALF + 0.05, TB)), 0.085, rnd)
    log_between(mb, wood, Vector((0, 0, TB)), Vector((0, 0, APEX_Z - 0.25)), 0.1, rnd)
    # knee braces post -> plate
    for (sx, sy), t in tops.items():
        for ax in ('x', 'y'):
            a = t + Vector((0, 0, -0.75))
            if ax == 'x':
                b = Vector((t.x - sx * 0.7, t.y, PLATE_Z - 0.12))
            else:
                b = Vector((t.x, t.y - sy * 0.7, PLATE_Z - 0.12))
            log_between(mb, wood, a - (b - a).normalized() * 0.04, b, 0.045, rnd, seg=8)
    mb.build(coll)
    # rope lashings at the corners and tie-beam ends (bands of rope coils)
    for (sx, sy), t in tops.items():
        for k in range(7):
            rl.torus(rope, 0.135, 0.012, 16, 5, Matrix.Translation((t.x, t.y, PLATE_Z - 0.32 + k * 0.022)) @
                     Matrix.Rotation(rnd.uniform(-0.1, 0.1), 4, 'X'))
        for k in range(5):
            rl.torus(rope, 0.105, 0.011, 14, 5, Matrix.Translation((t.x + sx * (0.2 + k * 0.022), t.y, PLATE_C)) @
                     Matrix.Rotation(math.pi / 2, 4, 'Y'))
            rl.torus(rope, 0.1, 0.011, 14, 5, Matrix.Translation((t.x, t.y + sy * (0.2 + k * 0.022), PLATE_C)) @
                     Matrix.Rotation(math.pi / 2, 4, 'X'))
    for k in range(6):
        rl.torus(rope, 0.115, 0.011, 14, 5, Matrix.Translation((0, 0, PLATE_C + 0.3 + k * 0.022)))
    rl.build(coll)


def rafters(coll, rnd):
    """Hip rafters on the diagonals, jack rafters perpendicular to each eave, battens (laths) across."""
    wood = M('Wood_Pile')
    rope = M('Rope')
    mb = MB('Tiki_Rafters')
    lash = MB('Tiki_Rafter_Lashings')
    off = RAFTER_OFF
    hip_r = 0.07
    for sx in (-1, 1):
        for sy in (-1, 1):
            a = Vector((sx * (EAVE_RUN - 0.05), sy * (EAVE_RUN - 0.05), roof_z(EAVE_RUN, 0) - off + 0.02))
            b = Vector((sx * 0.06, sy * 0.06, APEX_Z - off - 0.06))
            log_between(mb, wood, a, b, hip_r, rnd, seg=10)
    spacing = 0.42
    for face in range(4):
        R = Matrix.Rotation(face * math.pi / 2, 4, 'Z')
        n = int((2 * EAVE_RUN - 0.4) / spacing)
        for i in range(n + 1):
            u = -EAVE_RUN + 0.2 + i * (2 * EAVE_RUN - 0.4) / n + rnd.uniform(-0.03, 0.03)
            if abs(u) > EAVE_RUN - 0.25:
                continue
            # rafter from the eave up the fall line until it meets the hip (|y| == |u|)
            y0 = -EAVE_RUN + 0.04
            y1 = -max(abs(u), 0.1) - 0.05
            if y1 <= y0 + 0.3:
                continue
            a = R @ Vector((u, y0, roof_z(u, y0) - off))
            b = R @ Vector((u, y1, roof_z(u, y1) - off))
            log_between(mb, wood, a, b, rnd.uniform(0.038, 0.048), rnd, seg=8)
            # lashing where the rafter crosses the plate
            yp = -POST_HALF
            if abs(u) < POST_HALF:
                c = R @ Vector((u, yp, roof_z(u, yp) - off - 0.02))
                for k in range(3):
                    lash.torus(rope, 0.05, 0.008, 10, 4, Matrix.Translation(c + Vector((0, 0, 0.0))) @
                               (R @ Matrix.Rotation(math.pi / 2 + 0.3 * (k - 1), 4, 'Y')))
    # battens: square rings at constant run, resting on the rafters
    run = EAVE_RUN - 0.12
    k = 0
    while run > 0.35:
        z = roof_z(run, 0) - off + 0.065
        c = [Vector((sx * run, sy * run, z)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for i in range(4):
            a, b = c[i], c[(i + 1) % 4]
            jit = Vector((0, 0, rnd.uniform(-0.01, 0.01)))
            mb.cyl_between(wood, a + jit, b - jit, 0.022 + 0.004 * rnd.random(), 6)
        run -= 0.31 + rnd.uniform(-0.02, 0.02)
        k += 1
    mb.build(coll)
    lash.build(coll)


# ============================================================================= thatch


def thatch(coll, rnd):
    mat = M('Thatch')
    shell = MB('Tiki_Thatch_Shell')
    # base shell (pyramid), slightly irregular, single surface
    N = 18
    for face in range(4):
        R = Matrix.Rotation(face * math.pi / 2, 4, 'Z')
        rows = []
        for i in range(N + 1):
            run = EAVE_RUN * (1 - i / N) + 0.001
            row = []
            for j in range(N + 1):
                u = -run + 2 * run * j / N
                p = R @ Vector((u, -run, roof_z(u, run)))
                p.z += 0.02 * noise.noise(Vector((p.x * 0.8, p.y * 0.8, 7.0)))
                row.append(p)
            rows.append(row)
        shell.quad_strip(mat, rows, smooth=True)
    shell.build(coll)

    blades = MB('Tiki_Thatch_Blades')

    def blade(p_top, down, side, nrm, L, w, droop, curl):
        """Strip from p_top running along `down` (in roof plane), width w along `side`, lifted along nrm.
        3 rows -> 4 tris. droop bends the lower end away from the roof (outward + down)."""
        rows = []
        for t in (0.0, 0.55, 1.0):
            c = p_top + down * (L * t) + nrm * (0.012 + droop * t * t) + Vector((0, 0, -droop * 0.8 * t * t))
            ww = w * (1.0 - 0.6 * t)       # taper to a ragged point
            cc = side * (curl * t)
            rows.append([c - side * ww / 2 + cc, c + side * ww / 2 + cc])
        blades.quad_strip(mat, rows, smooth=True)

    # course rows from the ridge (apex) down to the eave
    run_courses = []
    run = 0.35
    while run < EAVE_RUN - 0.05:
        run_courses.append(run)
        run += 0.24
    lift_total = 0.0
    for face in range(4):
        R3 = Matrix.Rotation(face * math.pi / 2, 3, 'Z')
        down = R3 @ Vector((0, -1, -SLOPE)).normalized()
        side = R3 @ Vector((1, 0, 0))
        nrm = R3 @ Vector((0, -SLOPE, 1)).normalized()
        for ci, run in enumerate(run_courses):
            lift = 0.02 + 0.10 * (1 - run / EAVE_RUN)   # higher courses lie over the ones below
            L0 = 0.5
            u = -run
            while u < run:
                du = BLADE_SPACING * rnd.uniform(0.7, 1.3)
                L = L0 * rnd.uniform(0.75, 1.2)
                w = rnd.uniform(0.03, 0.055)
                p = R3 @ Vector((u + rnd.uniform(-0.01, 0.01), -run, 0)) + Vector((0, 0, roof_z(u, run)))
                ang = rnd.uniform(-0.18, 0.18)
                d = (down + side * ang).normalized()
                blade(p + nrm * lift, d, side, nrm, L, w, rnd.uniform(0.0, 0.03), rnd.uniform(-0.02, 0.02))
                u += du
    # shaggy eave: several dense layers hanging past the edge
    for face in range(4):
        R3 = Matrix.Rotation(face * math.pi / 2, 3, 'Z')
        down = R3 @ Vector((0, -1, -SLOPE)).normalized()
        side = R3 @ Vector((1, 0, 0))
        nrm = R3 @ Vector((0, -SLOPE, 1)).normalized()
        for layer in range(EAVE_LAYERS):
            run = EAVE_RUN - 0.45 + layer * 0.08
            u = -run - 0.25
            while u < run + 0.25:
                du = BLADE_SPACING * 0.6 * rnd.uniform(0.6, 1.4)
                L = rnd.uniform(0.55, 0.95) + 0.12 * layer
                if rnd.random() < 0.08:
                    L *= rnd.uniform(1.2, 1.5)      # a few long straggly strands
                w = rnd.uniform(0.025, 0.05)
                uu = max(-run, min(run, u))
                p = R3 @ Vector((u, -run, 0)) + Vector((0, 0, roof_z(uu, run)))
                ang = rnd.uniform(-0.22, 0.22)
                # corners: fan the strands outward around the hip
                if abs(u) > run - 0.3:
                    ang += math.copysign(0.5 * (abs(u) - run + 0.3) / 0.55, u)
                d = (down + side * ang).normalized()
                lift = 0.02 + 0.10 * (1 - run / EAVE_RUN) - 0.006 * layer
                blade(p + nrm * lift, d, side, nrm, L, w, rnd.uniform(0.03, 0.12), rnd.uniform(-0.04, 0.04))
                u += du
    # hip caps: bundles laid across each hip line, bent over onto both faces
    for sx in (-1, 1):
        for sy in (-1, 1):
            a = Vector((sx * (EAVE_RUN + 0.05), sy * (EAVE_RUN + 0.05), roof_z(EAVE_RUN, 0) + 0.1))
            b = Vector((0, 0, APEX_Z + 0.12))
            hip = (b - a)
            Lh = hip.length
            hd = hip.normalized()
            across = Vector((sx, -sy, 0)).normalized()
            t = 0.0
            while t < 1.0:
                c = a + hip * t
                c.z += 0.06 + 0.04 * rnd.random()
                for s in (-1, 1):
                    rows = []
                    L = rnd.uniform(0.3, 0.5)
                    w = rnd.uniform(0.035, 0.06)
                    for k, f in enumerate((0.0, 0.35, 0.7, 1.0)):
                        p = c + across * s * (L * f) + Vector((0, 0, -0.45 * (L * f) ** 1.3)) - hd * (0.12 * f)
                        rows.append([p - hd * w / 2, p + hd * w / 2])
                    blades.quad_strip(mat, rows, smooth=True)
                t += 0.03 / Lh * rnd.uniform(0.6, 1.3)
    # apex crown: radiating bundle + rope binding
    crown_c = Vector((0, 0, APEX_Z + 0.05))
    for i in range(70):
        a = 2 * math.pi * i / 70 + rnd.uniform(-0.05, 0.05)
        dirv = Vector((math.cos(a), math.sin(a), 0))
        rows = []
        L = rnd.uniform(0.45, 0.75)
        w = rnd.uniform(0.04, 0.07)
        side = Vector((-dirv.y, dirv.x, 0))
        for f in (0.0, 0.3, 0.65, 1.0):
            p = crown_c + Vector((0, 0, 0.32 - 0.1 * f)) + dirv * (L * f * 0.9) + Vector((0, 0, -0.8 * (L * f) ** 1.6))
            if f == 0.0:
                p = crown_c + Vector((0, 0, 0.35)) + dirv * 0.02
            rows.append([p - side * w / 2, p + side * w / 2])
        blades.quad_strip(mat, rows, smooth=True)
    blades.build(coll)
    rb = MB('Tiki_Crown_Binding')
    for k in range(6):
        rb.torus(M('Rope'), 0.075 - 0.004 * k, 0.012, 16, 5, Matrix.Translation(crown_c + Vector((0, 0, 0.2 + k * 0.022))))
    rb.build(coll)


# ============================================================================= bar


def stool_mesh():
    wood = M('Wood_Dock')
    pole = M('Wood_Pile')
    mb = MB('Tiki_Stool')
    H = 0.76
    mb.lathe(wood, [(0.0, H), (0.17, H), (0.19, H - 0.01), (0.19, H - 0.045), (0.17, H - 0.055), (0.0, H - 0.055)], 20,
             close_top=False)
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2
        top = Vector((math.cos(a) * 0.11, math.sin(a) * 0.11, H - 0.05))
        bot = Vector((math.cos(a) * 0.2, math.sin(a) * 0.2, 0.0))
        mb.cyl_between(pole, bot, top, 0.022, 8, r2=0.019)
    ring = []
    for i in range(25):
        a = 2 * math.pi * i / 24
        ring.append(Vector((math.cos(a) * 0.168, math.sin(a) * 0.168, 0.27)))
    mb.tube(pole, ring, 0.014, 6, closed=True, caps=False)
    return mb.mesh(sharp_angle=40)


def counter_side(name, coll, length, loc, rot, rnd, front_sign=False):
    """Counter along local X (centred), customer side toward local +Y."""
    wood = M('Wood_Dock')
    galv = M('Metal_Galvanized')
    mb = MB(name)
    W = 0.52
    # top: three thick boards with small gaps
    for k in range(3):
        y = -W / 2 + 0.085 + k * 0.175
        mb.box(wood, (length + rnd.uniform(-0.01, 0.01), 0.17, 0.055), loc=(0, y, COUNTER_TOP - 0.0275 + rnd.uniform(-0.002, 0.002)),
               bevel=0.008, seg=2)
    # front cladding: horizontal lapped boards on the customer side
    z = 0.05
    while z < COUNTER_TOP - 0.12:
        mb.box(wood, (length - 0.06, 0.025, 0.155), loc=(0, W / 2 - 0.16, z + 0.075), rot=(0.06, 0, 0), bevel=0.004)
        z += 0.14
    # frame posts and bartender-side shelf
    for x in (-length / 2 + 0.06, 0.0, length / 2 - 0.06):
        mb.box(wood, (0.09, 0.09, COUNTER_TOP - 0.055), loc=(x, W / 2 - 0.22, (COUNTER_TOP - 0.055) / 2), bevel=0.006)
        mb.box(wood, (0.07, 0.07, COUNTER_TOP - 0.055), loc=(x, -W / 2 + 0.06, (COUNTER_TOP - 0.055) / 2), bevel=0.006)
    mb.box(wood, (length - 0.1, 0.32, 0.03), loc=(0, -0.05, 0.55), bevel=0.004)
    mb.box(wood, (length - 0.1, 0.32, 0.03), loc=(0, -0.05, 0.15), bevel=0.004)
    # foot rail
    mb.cyl_between(galv, (-length / 2 + 0.1, W / 2 + 0.02, 0.24), (length / 2 - 0.1, W / 2 + 0.02, 0.24), 0.022, 12)
    for x in (-length / 2 + 0.15, 0.0, length / 2 - 0.15):
        mb.cyl_between(galv, (x, W / 2 - 0.13, 0.24), (x, W / 2 + 0.02, 0.24), 0.012, 8)
    ob = mb.build(coll, sharp_angle=35, loc=loc, rot=rot)
    return ob


def bar(coll, rnd):
    c = COUNTER_C
    # north (front, along X), west and east (along Y; customer side outward)
    counter_side('Tiki_Bar_North', coll, 2 * c + 0.52, (0, c, 0), (0, 0, 0), rnd)
    counter_side('Tiki_Bar_West', coll, 3.0, (-c, c - 0.26 - 1.5, 0), (0, 0, math.pi / 2), rnd)
    counter_side('Tiki_Bar_East', coll, 3.0, (c, c - 0.26 - 1.5, 0), (0, 0, -math.pi / 2), rnd)
    # stools: 2 per side
    sme = stool_mesh()
    spots = [((-0.75, STOOL_R), 0), ((0.75, STOOL_R), 0), ((-STOOL_R, 0.9), 0), ((-STOOL_R, -0.4), 0),
             ((STOOL_R, 0.9), 0), ((STOOL_R, -0.4), 0)]
    for i, ((x, y), _) in enumerate(spots):
        instance(sme, f'Tiki_Stool.{i}', coll, (x + rnd.uniform(-0.05, 0.05), y + rnd.uniform(-0.05, 0.05), 0.03),
                 (0, 0, rnd.uniform(0, 6.28)))
    # back bar shelf along the south side with bottles
    wood = M('Wood_Dock')
    sh = MB('Tiki_BackShelf')
    y0 = -POST_HALF + 0.35
    for x in (-1.25, 0.0, 1.25):
        sh.box(wood, (0.07, 0.3, 1.95), loc=(x, y0, 0.975 + 0.03), bevel=0.006)
    for z in (0.35, 0.95, 1.4, 1.85):
        sh.box(wood, (2.6, 0.32, 0.035), loc=(0, y0, z), bevel=0.005)
    sh.box(wood, (2.6, 0.02, 1.9), loc=(0, y0 - 0.16, 1.0), bevel=0.004)
    sh.build(coll, sharp_angle=35)
    bottles(coll, rnd, y0)
    # hand-painted sign on the front of the north counter
    fr = sign_frame((0, c + 0.26 - 0.13, 0.66), (0, 1, 0)) @ Matrix.Rotation(math.radians(1.5), 4, 'Z')
    sb = MB('Tiki_Sign_Board')
    sb.box(fixed_tint('Wood_Painted', 'M_Tiki_Paint_Teal', (0.015, 0.11, 0.14)), (2.1, 0.5, 0.03), fr @ Matrix.Translation((0, 0, -0.015 + 0.04)), bevel=0.01, seg=2)
    sb.build(coll, sharp_angle=40)
    st = MB('Tiki_Sign_Text')
    yel = fixed_tint('Wood_Painted', 'M_Tiki_Paint_Yellow', (1.0, 0.62, 0.08))
    hand_text(st, yel, "HERON'S TIKI BAR", 0.19, fr @ Matrix.Translation((0, 0.06, 0.0412)), rnd, extrude=0.001)
    hand_text(st, yel, 'COLD DRINKS - SUNSETS', 0.075, fr @ Matrix.Translation((0, -0.15, 0.0412)), rnd,
              extrude=0.001)
    st.build(coll)


def bottles(coll, rnd, y0):
    mats = [simple('M_Tiki_Glass_Amber', (0.55, 0.22, 0.03), 0.05, **{'Transmission Weight': 1.0, 'IOR': 1.5}),
            simple('M_Tiki_Glass_Green', (0.08, 0.35, 0.12), 0.05, **{'Transmission Weight': 1.0, 'IOR': 1.5}),
            simple('M_Tiki_Glass_Clear', (0.9, 0.92, 0.9), 0.03, **{'Transmission Weight': 1.0, 'IOR': 1.5})]
    caps = [fixed_tint('Metal_Painted', f'M_Tiki_Cap_{k}', c) for k, c in
            enumerate(((0.7, 0.1, 0.05), (0.05, 0.05, 0.05), (0.8, 0.7, 0.3)))]
    profs = [
        [(0.0, 0.0), (0.038, 0.0), (0.04, 0.01), (0.04, 0.2), (0.03, 0.24), (0.014, 0.27), (0.013, 0.31), (0.0, 0.31)],
        [(0.0, 0.0), (0.045, 0.0), (0.046, 0.01), (0.046, 0.16), (0.02, 0.2), (0.016, 0.26), (0.0, 0.26)],
        [(0.0, 0.0), (0.033, 0.0), (0.034, 0.18), (0.028, 0.21), (0.012, 0.25), (0.012, 0.3), (0.0, 0.3)],
        [(0.0, 0.0), (0.05, 0.0), (0.052, 0.012), (0.05, 0.12), (0.022, 0.15), (0.015, 0.2), (0.0, 0.2)],
    ]
    meshes = []
    for i, p in enumerate(profs):
        for j, m in enumerate(mats):
            mb = MB(f'Tiki_Bottle_{i}{j}')
            mb.lathe(m, p, 14, close_bottom=True)
            top = p[-2][1]
            mb.cyl(caps[(i + j) % 3], p[-2][0] + 0.002, 0.03, 10, Matrix.Translation((0, 0, top - 0.01)))
            meshes.append(mb.mesh())
    k = 0
    for z in (0.95, 1.4, 1.85):
        x = -1.2
        while x < 1.2:
            if abs(x) < 0.06 or abs(abs(x) - 1.25) < 0.06:
                x += 0.08
                continue
            if rnd.random() < 0.85:
                me = rnd.choice(meshes)
                instance(me, f'Tiki_Bottle.{k:02d}', coll, (x, y0 + rnd.uniform(-0.06, 0.06), z + 0.0175), (0, 0, rnd.uniform(0, 6)))
                k += 1
            x += rnd.uniform(0.09, 0.13)


# ============================================================================= fittings


def fittings(coll, lgt, rnd):
    galv = M('Metal_Galvanized')
    rust = M('Metal_Rust')
    wood = M('Wood_Dock')
    paint = fixed_tint('Metal_Painted', 'M_Tiki_Paint_Bronze', (0.07, 0.05, 0.035))
    # ---- ceiling fan hanging from the tie-beam crossing
    fan = MB('Tiki_CeilingFan')
    zc = PLATE_C + 0.095 + 0.08 - 0.085
    fan.cyl(paint, 0.05, 0.05, 14, Matrix.Translation((0, 0, zc - 0.05)))       # canopy
    fan.cyl(paint, 0.012, 0.45, 8, Matrix.Translation((0, 0, zc - 0.5)))         # downrod
    fan.lathe(paint, [(0.0, 0.0), (0.06, 0.005), (0.11, 0.03), (0.12, 0.06), (0.1, 0.1), (0.05, 0.12), (0.03, 0.14)], 18,
              Matrix.Translation((0, 0, zc - 0.64)))
    fan.lathe(paint, [(0.0, 0.0), (0.05, 0.0), (0.06, -0.03), (0.03, -0.07), (0.0, -0.075)], 16,
              Matrix.Translation((0, 0, zc - 0.64)))
    fan.build(coll, sharp_angle=50)
    blades = MB('Tiki_CeilingFan_Blades')
    for k in range(5):
        a = 2 * math.pi * k / 5 + 0.3
        R = Matrix.Translation((0, 0, zc - 0.6)) @ Matrix.Rotation(a, 4, 'Z')
        blades.box(galv, (0.18, 0.025, 0.008), R @ Matrix.Translation((0.14, 0, 0.0)), bevel=0.002)
        # palm-leaf shaped blade: tapered board, slightly pitched
        rows = []
        for i in range(7):
            t = i / 6
            r = 0.22 + 0.48 * t
            w = 0.07 + 0.06 * math.sin(math.pi * min(1.0, t * 1.2)) - 0.03 * t
            rows.append([R @ Vector((r, -w, 0.01 * t)), R @ Vector((r, w, -0.02 - 0.01 * t))])
        blades.quad_strip(wood, rows, smooth=True)
    blades.build(coll)
    # ---- lanterns hanging from the tie beams
    em_l = emis('Tiki_Lantern', WARM, 3.5)
    gl = glass('M_Tiki_Lantern_Glass', (0.95, 0.88, 0.75))
    for i, (x, y) in enumerate(((-1.25, 0.0), (1.25, 0.0))):
        lb = MB(f'Tiki_Lantern_{i + 1}')
        top_z = PLATE_C + 0.095
        z0 = 2.05 + 0.08 * i
        # rope from the beam
        lb.tube(M('Rope'), [Vector((x, y, top_z)), Vector((x, y, z0 + 0.36))], 0.008, 6)
        # frame: top cap, bottom base, 4 corner bars, ring handle
        lb.lathe(rust, [(0.0, 0.34), (0.06, 0.33), (0.11, 0.3), (0.11, 0.28), (0.0, 0.28)], 4,
                 Matrix.Translation((x, y, z0)) @ Matrix.Rotation(math.pi / 4, 4, 'Z'))
        lb.box(rust, (0.17, 0.17, 0.03), loc=(x, y, z0 + 0.015), bevel=0.004)
        for sx in (-1, 1):
            for sy in (-1, 1):
                lb.box(rust, (0.012, 0.012, 0.26), loc=(x + sx * 0.075, y + sy * 0.075, z0 + 0.155))
        lb.torus(rust, 0.03, 0.005, 12, 5, Matrix.Translation((x, y, z0 + 0.37)) @ Matrix.Rotation(math.pi / 2, 4, 'X'))
        gb = MB(f'Tiki_Lantern_{i + 1}_Glass')
        gb.box(gl, (0.145, 0.145, 0.25), loc=(x, y, z0 + 0.155))
        gb.lathe(em_l, [(0.0, 0.0), (0.014, 0.005), (0.02, 0.03), (0.016, 0.06), (0.0, 0.08)], 10,
                 Matrix.Translation((x, y, z0 + 0.08)))
        gb.build(coll).visible_shadow = False
        lb.cyl(rust, 0.03, 0.05, 10, Matrix.Translation((x, y, z0 + 0.03)))
        lb.build(coll, sharp_angle=40)
        light(lgt, f'LGT_Tiki_Lantern.{i}', 'POINT', (x, y, z0 + 0.13), LANTERN_W, WARM, radius=0.035)
    # ---- rope lights draped along the inside of the eave plates (sagging between posts)
    em_r = emis('Tiki_RopeLight', ROPE_COL, 3.0)
    rope_l = MB('Tiki_RopeLights')
    clips = MB('Tiki_RopeLight_Clips')
    nl = 0
    for face in range(4):
        R = Matrix.Rotation(face * math.pi / 2, 4, 'Z')
        zp = PLATE_C - 0.12
        pts_all = []
        nseg = 4
        xs = [-POST_HALF + 0.15 + (2 * POST_HALF - 0.3) * k / nseg for k in range(nseg + 1)]
        for a, b in zip(xs, xs[1:]):
            A = R @ Vector((a, -POST_HALF + 0.12, zp))
            B = R @ Vector((b, -POST_HALF + 0.12, zp))
            seg = catenary(A, B, 0.16 + rnd.uniform(-0.03, 0.03), 14)
            pts_all += seg if not pts_all else seg[1:]
            clips.cyl(galv, 0.012, 0.03, 6, Matrix.Translation(A - Vector((0, 0, 0.01))), smooth=False)
            mid = seg[len(seg) // 2]
            light(lgt, f'LGT_Tiki_Rope.{nl:02d}', 'POINT', mid + Vector((0, 0, -0.01)), ROPE_W, ROPE_COL, radius=0.02)
            nl += 1
        rope_l.tube(em_r, pts_all, 0.0065, 6)
    rope_l.build(coll)
    clips.build(coll)
    # ---- hanging glass fishing float & a string of shells from the north plate (bar decor)
    deco = MB('Tiki_Decor')
    flt = glass('M_Tiki_Float_Glass', (0.3, 0.6, 0.55))
    for i, x in enumerate((-1.5, 1.6)):
        p = Vector((x, POST_HALF - 0.05, PLATE_Z - 0.45 - 0.1 * i))
        deco.tube(M('Rope'), [p + Vector((0, 0, 0.36)), p + Vector((0, 0, 0.1))], 0.005, 5)
        deco.lathe(flt, [(0.0, -0.1), (0.06, -0.085), (0.095, -0.03), (0.1, 0.0), (0.09, 0.04), (0.06, 0.08), (0.0, 0.1)], 14,
                   Matrix.Translation(p))
        for k in range(6):
            a = 2 * math.pi * k / 6
            deco.tube(M('Rope'), [p + Vector((math.cos(a) * 0.098, math.sin(a) * 0.098, 0.03)),
                                  p + Vector((math.cos(a) * 0.08, math.sin(a) * 0.08, -0.07))], 0.003, 4, caps=False)
    deco.build(coll)
