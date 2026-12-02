"""Fishing-pier furniture and west-end structures for the viaduct: benches, lamps, rod holders,
fish-cleaning table, trash barrels, timber stair, sign arch, chain-link barricade + warning sign."""
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

import common
import viaduct_lib as L
from viaduct_parts import Y0, DECK_TOP, POST_Y, RAIL_Z


def plank(bm, c, size, rng, mat, rot=None, warp=0.006):
    """Timber board: box with slight twist/cup and jittered ends."""
    M = Matrix.Rotation(rng.uniform(-0.01, 0.01), 4, 'X') @ Matrix.Rotation(rng.uniform(-0.008, 0.008), 4, 'Y')
    if rot is not None:
        M = rot @ M
    vs = L.box_bm(bm, c, size, mat=mat, matrix=M)
    for v in vs:
        v.co += Vector((rng.uniform(-warp, warp) * 0.5, rng.uniform(-warp, warp) * 0.5, rng.uniform(-warp, warp) * 0.3))
    return vs


# ----------------------------------------------------------------------------- bench

def bench_bm(rng, i_wood, i_conc, i_rust):
    """Bench in local coords: along X, seat facing -Y (back at +Y), origin at floor centre."""
    bm = bmesh.new()
    for sx in (-0.72, 0.72):
        L.box_bm(bm, (sx, 0.02, 0.21), (0.09, 0.46, 0.42), mat=i_conc,
                 matrix=Matrix.Rotation(rng.uniform(-0.02, 0.02), 4, 'Y'))
        # back uprights (timber), bolted to the concrete ends
        R = Matrix.Rotation(math.radians(-12), 4, 'X')
        L.box_bm(bm, (sx, 0.21, 0.62), (0.05, 0.07, 0.62), mat=i_wood, matrix=R)
        L.cyl_bm(bm, (sx - 0.05, 0.2, 0.33), (sx + 0.05, 0.2, 0.33), 0.012, seg=6, mat=i_rust)
    for k in range(3):
        y = -0.15 + k * 0.14
        plank(bm, (rng.uniform(-0.02, 0.02), y, 0.445 + rng.uniform(-0.004, 0.004)), (1.86 + rng.uniform(-0.03, 0.03), 0.125, 0.045), rng, i_wood)
    R = Matrix.Rotation(math.radians(-12), 4, 'X')
    for k, z in enumerate((0.66, 0.82)):
        plank(bm, (rng.uniform(-0.02, 0.02), 0.255 + (z - 0.62) * 0.21, z), (1.84, 0.03, 0.12), rng, i_wood, rot=R)
    return bm


# ----------------------------------------------------------------------------- lamp post

def lamp_bm(i_galv, i_paint, i_rust, i_emis):
    """Old gooseneck lamp post, local coords: base at origin, arm reaching toward -Y.
    Returns (bm, bulb_local_position)."""
    bm = bmesh.new()
    H = 3.7
    # base plate + bolts + rust collar
    L.cyl_bm(bm, (0, 0, 0.0), (0, 0, 0.02), 0.16, seg=10, mat=i_rust)
    for a in range(4):
        ang = math.pi / 4 + a * math.pi / 2
        L.cyl_bm(bm, (0.11 * math.cos(ang), 0.11 * math.sin(ang), 0.0), (0.11 * math.cos(ang), 0.11 * math.sin(ang), 0.06), 0.014, seg=6, mat=i_rust)
    L.cyl_bm(bm, (0, 0, 0.02), (0, 0, 0.35), 0.075, 0.068, seg=14, mat=i_rust)
    L.cyl_bm(bm, (0, 0, 0.35), (0, 0, H), 0.068, 0.05, seg=14, mat=i_galv, cap=False)
    L.cyl_bm(bm, (0, 0, 0.33), (0, 0, 0.42), 0.085, 0.072, seg=14, mat=i_paint)
    L.cyl_bm(bm, (0, 0, 2.4), (0, 0, 2.46), 0.064, 0.064, seg=14, mat=i_paint)
    # small junction box
    L.box_bm(bm, (0, 0.07, 1.1), (0.12, 0.06, 0.18), mat=i_paint)
    # gooseneck arm: up, over and down
    path = []
    for i in range(13):
        t = i / 12
        a = t * math.pi * 0.95
        path.append(Vector((0, -0.45 * (1 - math.cos(a)) * 1.0, H + 0.45 * math.sin(a))))
    path = [Vector((0, 0, H - 0.05))] + path
    end = path[-1]
    path.append(end + Vector((0, -0.06, -0.12)))
    L.sweep_bm(bm, path, L.circle_profile(0.03, 10), up=Vector((1, 0, 0)), mat=i_galv)
    tip = path[-1]
    # enamel shade (cone shell) + bulb
    sh_top, sh_bot = tip + Vector((0, 0, 0.0)), tip + Vector((0, 0, -0.2))
    loops = []
    for r, z in ((0.05, 0.0), (0.12, -0.08), (0.24, -0.19), (0.25, -0.2), (0.235, -0.2), (0.11, -0.09), (0.04, -0.02)):
        loops.append([tip + Vector((r * math.cos(2 * math.pi * k / 16), r * math.sin(2 * math.pi * k / 16), z)) for k in range(16)])
    L.loops_to_bm(bm, loops, True, True, True, i_paint)
    bulb = tip + Vector((0, 0, -0.13))
    tmp = bmesh.new()
    bmesh.ops.create_uvsphere(tmp, u_segments=12, v_segments=8, radius=0.055)
    for v in tmp.verts:
        v.co = Vector((v.co.x, v.co.y, v.co.z * 1.3)) + bulb
    L.merge_bm(bm, tmp, mat=i_emis)
    return bm, bulb


# ----------------------------------------------------------------------------- rod holder

def rod_holder_into(bm, x, side, rng, mat):
    y_head = Y0 + side * (POST_Y - 0.1 - 0.14)
    z = RAIL_Z[1]
    tilt = math.radians(rng.uniform(8, 20))
    d = Vector((rng.uniform(-0.08, 0.08), side * math.sin(tilt), math.cos(tilt))).normalized()
    p0 = Vector((x, y_head - side * 0.035, z - 0.08))
    L.cyl_bm(bm, p0, p0 + d * 0.27, 0.024, seg=10, mat=mat)
    L.cyl_bm(bm, p0 + d * 0.25, p0 + d * 0.27, 0.03, seg=10, mat=mat)
    # U-clamp around the rail
    L.box_bm(bm, (x, y_head + side * 0.03, z + 0.01), (0.035, 0.09, 0.05), mat=mat)


# ----------------------------------------------------------------------------- fish-cleaning table

def fish_table_bm(rng, i_wood, i_galv, i_rust):
    """Local coords: along X, back (+Y) toward the railing, origin floor centre."""
    bm = bmesh.new()
    for sx in (-0.7, 0.7):
        for sy in (-0.24, 0.24):
            L.cyl_bm(bm, (sx, sy, 0), (sx, sy, 0.9), 0.022, seg=8, mat=i_galv)
        L.cyl_bm(bm, (sx, -0.24, 0.25), (sx, 0.24, 0.25), 0.015, seg=6, mat=i_galv)
    L.cyl_bm(bm, (-0.7, 0.24, 0.25), (0.7, 0.24, 0.25), 0.015, seg=6, mat=i_galv)
    for k in range(4):
        plank(bm, (0, -0.21 + k * 0.14, 0.925), (1.62, 0.135, 0.05), rng, i_wood)
    plank(bm, (0, 0.31, 1.07), (1.62, 0.04, 0.26), rng, i_wood)   # backsplash
    # stained cutting board, sink basin, faucet
    plank(bm, (-0.35, -0.05, 0.965), (0.55, 0.38, 0.03), rng, i_wood)
    L.box_bm(bm, (0.42, 0.0, 0.93), (0.45, 0.38, 0.12), mat=i_galv)
    path = [Vector((0.42, 0.29, 0.95)), Vector((0.42, 0.29, 1.25)), Vector((0.42, 0.2, 1.32)), Vector((0.42, 0.1, 1.27)), Vector((0.42, 0.08, 1.18))]
    L.sweep_bm(bm, path, L.circle_profile(0.014, 8), up=Vector((1, 0, 0)), mat=i_galv)
    L.cyl_bm(bm, (0.42, 0.29, 1.2), (0.47, 0.29, 1.2), 0.02, seg=6, mat=i_rust)
    return bm


# ----------------------------------------------------------------------------- 55-gal drum

def barrel_bm(rng, i_rust, seg=20):
    bm = bmesh.new()
    r, h = 0.29, 0.88
    prof = [(0.0, 0.0), (r, 0.0), (r, 0.02), (r - 0.004, 0.06), (r, 0.29), (r + 0.012, 0.3), (r, 0.31), (r, 0.58),
            (r + 0.012, 0.59), (r, 0.6), (r - 0.004, 0.84), (r, h - 0.02), (r + 0.006, h), (r - 0.01, h), (r - 0.012, 0.1)]
    dent_k = rng.randrange(seg)
    loops = []
    for rr, z in prof:
        lp = []
        for k in range(seg):
            a = 2 * math.pi * k / seg
            f = 1.0
            dk = min((k - dent_k) % seg, (dent_k - k) % seg)
            if dk < 3 and 0.2 < z < 0.75:
                f -= 0.05 * (1 - dk / 3) * math.sin(math.pi * (z - 0.2) / 0.55)
            f *= 1 + rng.uniform(-0.006, 0.006)
            lp.append(Vector((rr * f * math.cos(a), rr * f * math.sin(a), z)))
        loops.append(lp)
    # profile is open at the axis (first ring has radius 0) -> merge it later
    L.loops_to_bm(bm, loops[1:], True, False, True, i_rust)
    bm.verts.ensure_lookup_table()
    ring0 = [v for v in bm.verts if abs(v.co.z) < 1e-6]
    if ring0:
        c = bm.verts.new((0, 0, 0))
        n = len(ring0)
        ring0.sort(key=lambda v: math.atan2(v.co.y, v.co.x))
        for k in range(n):
            try:
                f = bm.faces.new((c, ring0[(k + 1) % n], ring0[k]))
                f.material_index = i_rust
            except ValueError:
                pass
    return bm


# ----------------------------------------------------------------------------- west stair

def stair_bm(rng, i_wood, i_rust, x_top=-12.65, z_top=DECK_TOP, z_bot=1.35, width=1.5, y_c=Y0):
    """Straight timber stair down toward -X with a mid landing. World coords."""
    bm = bmesh.new()
    n_r = 21
    rise = (z_top - z_bot) / n_r
    run = 0.27
    n1 = 11
    land = 1.2
    hw = width / 2
    steps = []      # (x_front, x_back, z_top_of_tread)
    x = x_top
    z = z_top
    for i in range(n_r):
        z -= rise
        if i == n1:
            x -= land
            steps.append(('landing', x, x + land, z + rise))
        if i < n_r - 1:
            steps.append(('tread', x - run, x, z))
            x -= run
    x_bot = x
    # treads: two planks each, slight jitter
    for kind, xa, xb, zt in steps:
        if kind == 'tread':
            for k in range(2):
                pc = xa + (xb - xa) * (0.25 + 0.5 * k)
                plank(bm, (pc, y_c + rng.uniform(-0.01, 0.01), zt - 0.02), ((xb - xa) * 0.47, width - 0.02, 0.04), rng, i_wood)
        else:
            n = int((xb - xa) / 0.145)
            for k in range(n):
                pc = xa + (k + 0.5) * (xb - xa) / n
                plank(bm, (pc, y_c, zt - 0.02), ((xb - xa) / n - 0.012, width + 0.1, 0.04), rng, i_wood)
    # stringers (two flights)
    land_x0 = [s for s in steps if s[0] == 'landing'][0]
    flights = [((x_top, z_top), (land_x0[2], land_x0[3])), ((land_x0[1], land_x0[3]), (x_bot, z_bot))]
    for (xa, za), (xb, zb) in flights:
        for sy in (-hw - 0.03, hw + 0.03):
            d = Vector((xb - xa, 0, zb - za))
            path = [Vector((xa, y_c + sy, za - 0.1)), Vector((xb, y_c + sy, zb - 0.1))]
            L.sweep_bm(bm, path, [(-0.025, -0.14), (0.025, -0.14), (0.025, 0.14), (-0.025, 0.14)], up=Vector((0, 0, 1)), mat=i_wood)
    # posts: top, landing corners, bottom; down to the ground
    post_pts = [(x_top - 0.08, z_top), (land_x0[2] - 0.05, land_x0[3]), (land_x0[1] + 0.05, land_x0[3]), (x_bot + 0.1, z_bot)]
    hand = []
    for px, pz in post_pts:
        for sy in (-hw - 0.1, hw + 0.1):
            top = pz + 1.0
            L.box_bm(bm, (px, y_c + sy, (top + 0.8) / 2), (0.13, 0.13, top - 0.8), mat=i_wood,
                     matrix=Matrix.Rotation(rng.uniform(-0.015, 0.015), 4, 'X'))
        hand.append((px, top))
    # handrails + mid rails along each flight
    pairs = [(hand[0], hand[1]), (hand[1], hand[2]), (hand[2], hand[3])]
    for (xa, ta), (xb, tb) in pairs:
        for sy in (-hw - 0.1, hw + 0.1):
            for dz in (0.0, -0.45):
                path = [Vector((xa, y_c + sy, ta + dz)), Vector((xb, y_c + sy, tb + dz))]
                L.sweep_bm(bm, path, [(-0.03, -0.045), (0.03, -0.045), (0.03, 0.045), (-0.03, 0.045)], up=Vector((0, 0, 1)), mat=i_wood)
    # landing beams + rusty hanger brackets on the abutment
    lx = (land_x0[1] + land_x0[2]) / 2
    for sy in (-hw - 0.03, hw + 0.03):
        L.box_bm(bm, (lx, y_c + sy, land_x0[3] - 0.15), (land + 0.1, 0.05, 0.2), mat=i_wood)
    for sy in (-hw, hw):
        L.box_bm(bm, (x_top - 0.02, y_c + sy, z_top - 0.22), (0.04, 0.08, 0.3), mat=i_rust)
    # concrete-less foot: a timber sill on the ground
    L.box_bm(bm, (x_bot - 0.2, y_c, z_bot - 0.08), (0.5, width + 0.4, 0.14), mat=i_wood)
    return bm, x_bot


# ----------------------------------------------------------------------------- sign arch

def sign_arch(coll, mats, x=-12.0, font=None, seed=7):
    """Painted timber sign arch spanning the deck entrance, text facing -X (and +X)."""
    rng = random.Random(seed)
    m_wood_pt, m_wood, m_cream, m_red, m_rust = mats
    objs = []
    # posts (painted white, weathered)
    bm = bmesh.new()
    H = 3.5
    for sy in (-2.72, 2.72):
        L.box_bm(bm, (x, Y0 + sy, DECK_TOP + H / 2 - 0.05), (0.16, 0.16, H + 0.1), mat=0,
                 matrix=Matrix.Rotation(rng.uniform(-0.012, 0.012), 4, 'X'))
        L.box_bm(bm, (x, Y0 + sy, DECK_TOP + H + 0.03), (0.2, 0.2, 0.05), mat=0)
        # diagonal braces
        L.sweep_bm(bm, [Vector((x, Y0 + sy, DECK_TOP + H - 0.9)), Vector((x, Y0 + sy * 0.78, DECK_TOP + H - 0.42))],
                   [(-0.03, -0.045), (0.03, -0.045), (0.03, 0.045), (-0.03, 0.045)], up=Vector((1, 0, 0)))
    posts = L.bm_to_obj(bm, "Viaduct_SignArch_Posts", coll, [m_wood_pt], smooth_angle=None)
    posts.color = (0.82, 0.8, 0.74, 1)
    objs.append(posts)

    # arched top board: along Y, curved, faded teal
    def arch_board(z_base, rise, half, height, thick, name, color):
        bm = bmesh.new()
        n = 24
        loops = []
        prof = [(-thick / 2, 0), (thick / 2, 0), (thick / 2, height), (-thick / 2, height)]
        path = []
        for i in range(n + 1):
            t = -1 + 2 * i / n
            y = half * t
            z = z_base + rise * (1 - t * t)
            path.append(Vector((x, Y0 + y, z)))
        # vertical extrusion of a curved strip: build loops per path point
        for p in path:
            loops.append([p + Vector((a, 0, b)) for a, b in prof])
        L.loops_to_bm(bm, loops, True, True, True, 0)
        o = L.bm_to_obj(bm, name, coll, [m_wood_pt])
        o.color = color
        return o, path
    top, tpath = arch_board(DECK_TOP + H - 0.62, 0.32, 2.72, 0.5, 0.045, "Viaduct_SignArch_Board", (0.10, 0.30, 0.33, 1))
    low, _ = arch_board(DECK_TOP + H - 1.12, 0.0, 2.2, 0.36, 0.045, "Viaduct_SignArch_Board_Low", (0.78, 0.76, 0.68, 1))
    objs += [top, low]

    # letters
    def letters(text, size, z_mid, rise, half, mat, name, face=-1, max_h=0.3, arc_half=2.72):
        bm, w, h = L.text_bm(text, size, 0.0025, font=font, rng=rng, jitter_rot=3.0, jitter_off=0.008)
        # scale to fill ~84 % of the board width, limited by the board height
        sc = min(2 * half * 0.84 / max(w, 1e-3), max_h / max(h, 1e-3))
        for v in bm.verts:
            v.co.x *= sc
            v.co.y *= sc
        print(f"[viaduct] sign text {text!r}: {w * sc:.2f} x {h * sc:.2f} m, font {font.name if font else None}")
        # bend along the arch (text x -> -Y for face -X), then lift onto the board
        for v in bm.verts:
            tx, ty, tz = v.co.x, v.co.y, v.co.z
            yy = tx * face
            t = yy / arc_half
            zz = z_mid + ty + rise * (1 - t * t)
            v.co = Vector((x + face * (0.0235 + tz), Y0 + yy, zz))
        o = L.bm_to_obj(bm, name, coll, [mat])
        return o
    for face in (-1, 1):
        objs.append(letters("HERON CUT", 0.34, DECK_TOP + H - 0.62 + 0.25, 0.32, 2.3, m_cream, f"Viaduct_SignArch_Text_A{'W' if face < 0 else 'E'}", face, 0.36))
        objs.append(letters("FISHING PIER", 0.24, DECK_TOP + H - 1.12 + 0.18, 0.0, 2.15, m_red, f"Viaduct_SignArch_Text_B{'W' if face < 0 else 'E'}", face, 0.25))
    # rusty hanging chains/brackets for the low board
    bm = bmesh.new()
    for sy in (-1.6, 1.6):
        L.cyl_bm(bm, (x, Y0 + sy, DECK_TOP + H - 0.76), (x, Y0 + sy, DECK_TOP + H - 0.4), 0.008, seg=6, mat=0)
    objs.append(L.bm_to_obj(bm, "Viaduct_SignArch_Hangers", coll, [m_rust]))
    return objs


# ----------------------------------------------------------------------------- barricade + sign

def barricade(coll, mats, x=147.3, font=None, seed=11):
    rng = random.Random(seed)
    m_galv, m_chain, m_wood_pt, m_red, m_rust = mats
    objs = []
    bm = bmesh.new()
    H = 1.85
    ys = (-2.7, -0.9, 0.9, 2.7)
    for y in ys:
        lean = rng.uniform(-0.03, 0.03)
        L.cyl_bm(bm, (x, Y0 + y, DECK_TOP - 0.05), (x + lean * H, Y0 + y, DECK_TOP + H), 0.03, seg=10, mat=0)
        L.cyl_bm(bm, (x + lean * H, Y0 + y, DECK_TOP + H), (x + lean * H, Y0 + y, DECK_TOP + H + 0.03), 0.036, seg=10, mat=0)
        # clamp foot plate bolted to the deck
        L.box_bm(bm, (x, Y0 + y, DECK_TOP + 0.005), (0.18, 0.18, 0.012), mat=1)
    L.cyl_bm(bm, (x + 0.02, Y0 - 2.7, DECK_TOP + H - 0.05), (x + 0.02, Y0 + 2.7, DECK_TOP + H - 0.05), 0.02, seg=8, mat=0)
    L.cyl_bm(bm, (x + 0.02, Y0 - 2.7, DECK_TOP + 0.15), (x + 0.02, Y0 + 2.7, DECK_TOP + 0.12), 0.012, seg=6, mat=0)
    frame = L.bm_to_obj(bm, "Viaduct_Barricade_Frame", coll, [m_galv, m_rust])
    objs.append(frame)
    # chain-link fabric: a gently bulging sheet with a torn, peeled-back corner (UV in metres)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    ny, nz = 28, 9
    grid = []
    for j in range(nz + 1):
        row = []
        for i in range(ny + 1):
            y = -2.68 + 5.36 * i / ny
            z = DECK_TOP + 0.1 + (H - 0.18) * j / nz
            bulge = 0.04 * math.sin(math.pi * j / nz) * math.sin(math.pi * ((y + 2.68) % 1.8) / 1.8)
            # torn lower corner near the north post, curled back
            if y > 1.6 and j < 4:
                t = (y - 1.6) / 1.1 * (1 - j / 4)
                bulge += 0.35 * t * t
                z += 0.12 * t
            row.append(bm.verts.new((x + 0.04 + bulge, Y0 + y, z)))
        grid.append(row)
    for j in range(nz):
        for i in range(ny):
            f = bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
            for lp in f.loops:
                lp[uv].uv = (lp.vert.co.y - Y0, lp.vert.co.z)
    fab = L.bm_to_obj(bm, "Viaduct_Barricade_ChainLink", coll, [m_chain], recalc=False)
    objs.append(fab)
    # warning sign: plywood, hand-lettered "END OF PIER", wired to the fence
    bm = bmesh.new()
    sx, sz = x - 0.03, DECK_TOP + 1.25
    L.box_bm(bm, (sx, Y0 - 0.3, sz), (0.018, 0.82, 0.5), mat=0, matrix=Matrix.Rotation(math.radians(-3), 4, 'X'))
    board = L.bm_to_obj(bm, "Viaduct_Barricade_Sign", coll, [m_wood_pt])
    board.color = (0.86, 0.84, 0.78, 1)
    objs.append(board)
    bmt, w, h = L.text_bm("END OF\nPIER", 0.17, 0.0015, font=font, rng=rng, jitter_rot=6.0, jitter_off=0.012)
    s = min(0.68 / max(w, 1e-3), 0.4 / max(h, 1e-3))
    R = Matrix.Rotation(math.radians(-3), 4, 'X')
    for v in bmt.verts:
        tx, ty, tz = v.co.x * s, v.co.y * s, v.co.z
        p = R @ Vector((0, -tx, ty))
        v.co = Vector((sx - 0.0095 - tz, Y0 - 0.3, sz)) + p
    # paint drips under a few letters
    for _ in range(6):
        dy = rng.uniform(-0.3, 0.3)
        dz = rng.uniform(-0.17, 0.05)
        ln = rng.uniform(0.02, 0.07)
        p0 = Vector((sx - 0.0098, Y0 - 0.3 + dy, sz + dz))
        L.box_bm(bmt, (p0.x, p0.y, p0.z - ln / 2), (0.001, 0.006, ln), mat=0)
    objs.append(L.bm_to_obj(bmt, "Viaduct_Barricade_Sign_Text", coll, [m_red]))
    # wire ties
    bm = bmesh.new()
    for dy in (-0.62, 0.02):
        L.cyl_bm(bm, (sx, Y0 + dy, sz + 0.2), (x + 0.05, Y0 + dy, sz + 0.24), 0.003, seg=4, mat=0)
    objs.append(L.bm_to_obj(bm, "Viaduct_Barricade_Wire", coll, [m_galv]))
    return objs
