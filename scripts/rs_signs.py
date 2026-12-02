"""US-style (MUTCD-sized) traffic signs on galvanised U-channel posts, plus the flexible delineator.

Each sign = AST_Sign_* collection with
  Sign_<n>_Panel : one mesh, origin at the plate centre: front sheeting (own M_Sign_*_Face), legend +
                   border geometry 0.8 mm proud (M_Sign_*_Legend), sticker scraps, aluminium back/edges
                   (M_Sign_Back), galvanised bolts + washers.
  Sign_<n>_Post  : U-channel post(s) with the hole pattern and a breakaway splice at the base.
Sign front faces +Y, base of the post at the origin.
"""
import math
import random

import bpy
from mathutils import Matrix, Vector

import common
import rs_geo as G
import rs_mats

IN = 0.0254
PLATE_T = 0.003
LEG_Z = 0.0008       # legend/border height above the face
STK_Z = 0.0013

# linear colours: (fresh, faded)
GREEN = ((0.0, 0.17, 0.07), (0.05, 0.22, 0.15))
BROWN = ((0.13, 0.045, 0.018), (0.20, 0.10, 0.06))
YELLOW = ((0.86, 0.57, 0.015), (0.83, 0.70, 0.30))
WHITE = ((0.80, 0.80, 0.78), (0.72, 0.71, 0.66))
BLACK = ((0.015, 0.015, 0.015), (0.05, 0.05, 0.052))

ORDER = ['AST_Sign_MileMarker', 'AST_Sign_SpeedLimit45', 'AST_Sign_NoPassing', 'AST_Sign_NarrowBridge',
         'AST_Sign_Wildlife', 'AST_Sign_FishingPier', 'AST_Sign_BridgeName', 'AST_Delineator']
SPACING = {'AST_Sign_MileMarker': 1.3, 'AST_Sign_SpeedLimit45': 1.4, 'AST_Sign_NoPassing': 1.9,
           'AST_Sign_NarrowBridge': 1.6, 'AST_Sign_Wildlife': 1.8, 'AST_Sign_FishingPier': 2.4,
           'AST_Sign_BridgeName': 2.4, 'AST_Delineator': 1.0}

HERON = [  # original wading-bird silhouette (standing heron, folded S-neck), unit box, facing +u
    (0.97, 0.660), (0.80, 0.700), (0.78, 0.715), (0.745, 0.730), (0.71, 0.720), (0.62, 0.700), (0.69, 0.698),
    (0.70, 0.685), (0.66, 0.640), (0.62, 0.580), (0.63, 0.530), (0.67, 0.490), (0.69, 0.450), (0.66, 0.410),
    (0.58, 0.400), (0.46, 0.390), (0.36, 0.370), (0.27, 0.340), (0.17, 0.290), (0.12, 0.260),
    (0.20, 0.255), (0.30, 0.250), (0.40, 0.235), (0.47, 0.230),
    (0.475, 0.22), (0.47, 0.03), (0.40, 0.007), (0.40, 0.0), (0.49, 0.0), (0.492, 0.03), (0.495, 0.22),
    (0.52, 0.228),
    (0.53, 0.22), (0.56, 0.03), (0.53, 0.007), (0.53, 0.0), (0.62, 0.0), (0.58, 0.03), (0.552, 0.22),
    (0.60, 0.245), (0.68, 0.280), (0.735, 0.330), (0.75, 0.380), (0.745, 0.430), (0.725, 0.470), (0.69, 0.510),
    (0.675, 0.550), (0.69, 0.600), (0.725, 0.640), (0.75, 0.665), (0.78, 0.675), (0.80, 0.675),
]
ARROW = [(-0.13, -0.026), (0.02, -0.026), (0.02, -0.085), (0.13, 0.0), (0.02, 0.085), (0.02, 0.026), (-0.13, 0.026)]


# ----------------------------------------------------------------------------- pieces

def uchannel_profile(scale=1.0):
    s = scale
    p = [(-0.022, -0.003), (0.022, -0.003), (0.022, -0.033), (0.036, -0.033), (0.036, -0.037), (0.018, -0.037),
         (0.018, -0.007), (-0.018, -0.007), (-0.018, -0.037), (-0.036, -0.037), (-0.036, -0.033), (-0.022, -0.033)]
    return G.ccw([(x * s, (y + 0.003) * s - 0.003) for x, y in p])


def post(mb, x, z_top, mats, rng, z_bot=-0.25):
    """U-channel post at x (web front at y = -PLATE_T), with holes and a breakaway splice."""
    prof = [(px + x, py - PLATE_T) for px, py in uchannel_profile()]
    mb.add(G.prism(prof, z_bot, z_top), mats['galv'])
    # hole pattern: 3/8" holes at 2" centres on the web, front and back
    z = 0.12
    while z < z_top - 0.03:
        for (yy, rot) in ((-PLATE_T + 0.0004, -90), (-PLATE_T - 0.0044, 90)):
            M = Matrix.Translation((x, yy, z)) @ G.R('X', rot)
            mb.add(G.disc(0.0048, 6), mats['hole'], M)
        z += 2 * IN
    # breakaway splice: outer stub section over the base, two bolts
    prof2 = [(px * 1.12 + x, (py + PLATE_T) * 1.12 - PLATE_T - 0.004) for px, py in uchannel_profile()]
    mb.add(G.prism(prof2, z_bot, 0.22), mats['galv_dull'])
    for zz in (0.05, 0.17):
        mb.add(G.cyl_between((x, -PLATE_T + 0.004, zz), (x, -0.05, zz), 0.0055, 6), mats['galv'])
        mb.add(G.cyl(0.011, 0.011, 0.008, 6, 0.0), mats['galv'], Matrix.Translation((x, -PLATE_T + 0.004, zz)) @ G.R('X', -90))


def stickers(mb, rng, mats, w, h, n, M):
    """Torn sticker remnants: rectangles with one ragged edge, a few degrees off square."""
    for _ in range(n):
        cx = rng.uniform(-w * 0.3, w * 0.3)
        cy = rng.uniform(-h * 0.33, h * 0.33)
        sw, sh = rng.uniform(0.045, 0.095), rng.uniform(0.028, 0.055)
        torn = rng.uniform(0.3, 1.0)                        # fraction of the width left after tearing
        pts = [(-sw / 2, -sh / 2), (-sw / 2 + sw * torn, -sh / 2)]
        k = 6
        for j in range(1, k):
            t = j / k
            pts.append((-sw / 2 + sw * torn + rng.uniform(-0.008, 0.008), -sh / 2 + sh * t))
        pts += [(-sw / 2 + sw * torn * rng.uniform(0.8, 1.0), sh / 2), (-sw / 2, sh / 2)]
        a = math.radians(rng.uniform(-18, 18))
        ca, sa = math.cos(a), math.sin(a)
        pts = [(cx + x * ca - y * sa, cy + x * sa + y * ca) for (x, y) in pts]
        r = rng.random()
        mat = mats['sticker'] if r < 0.45 else (mats['sticker2'] if r < 0.65 else mats['residue'])
        mb.add(G.ngon(G.ccw(pts), STK_Z), mat, M)


def panel(name, coll, corners, R, w, h, face, legend, rng, mats, border=None, items=(), bolts=(), n_stk=2,
          loc=(0, 0, 2.0), rot=None):
    """Sign plate. corners: convex CCW outline (u, v) about the plate centre. border = (inset, width).
    items: list of (verts, faces) 2D legend geometry (z already set to LEG_Z)."""
    mb = G.MB()
    M = G.FACE
    outl = G.rounded_outline(corners, R, 0.0, 6)
    # plate: back + edges in aluminium, front sheeting face
    mb.add(G.prism(outl, -PLATE_T, 0.0, True, False), mats['back'], M)
    mb.add(G.ngon(outl, 0.0), face, M)
    if border is not None:
        o = G.rounded_outline(corners, R, border[0], 6)
        i = G.rounded_outline(corners, R, border[0] + border[1], 6)
        mb.add(G.ring2d(o, i, LEG_Z), legend, M)
    for it in items:
        mb.add(it, legend, M)
    stickers(mb, rng, mats, w, h, n_stk, M)
    for (bu, bv) in bolts:
        Mb = M @ G.T(bu, bv, 0.0)
        mb.add(G.cyl(0.016, 0.016, 0.0015, 12, 0.0), mats['galv'], Mb)          # washer
        mb.add(G.lathe([(0.0085, 0.0015), (0.0085, 0.004), (0.005, 0.006), (0.001, 0.0065)], 8), mats['galv'], Mb)
    ob = mb.obj(name, coll, sharp=30)
    ob.location = Vector(loc)
    return ob


def text_item(body, h, cx, cy, font='sign', max_w=None, spacing=1.0):
    v, f, _ = G.text_fit(body, h, cx, cy, font, max_w, spacing, 3, z=LEG_Z)
    return (v, f)


def poly_item(poly, z=LEG_Z):
    return G.ngon(G.ccw(poly), z)


def sign_mats(tag, bg, fg, seed, h, bolts_x, ink=False, fade=0.55):
    face = rs_mats.sign_face(f'M_Sign_{tag}_Face', bg[0], bg[1], seed=seed, h=h, bolts=(tuple(bolts_x),), fade=fade)
    leg = rs_mats.sign_face(f'M_Sign_{tag}_Legend', fg[0], fg[1], seed=seed, h=h, bolts=(tuple(bolts_x),), ink=ink,
                            fade=fade * (0.6 if ink else 1.0), dirt=0.3)
    return face, leg


def finish(coll, lean_deg=0.0, lean_dir=0.0, twist=0.0):
    b = math.radians(lean_dir)
    axis = Vector((-math.sin(b), math.cos(b), 0))
    L = Matrix.Rotation(math.radians(lean_deg), 4, axis) @ Matrix.Rotation(math.radians(twist), 4, 'Z')
    bpy.context.view_layer.update()
    for o in coll.objects:
        o.matrix_world = L @ o.matrix_world


# ----------------------------------------------------------------------------- signs

def _common_mats():
    d = rs_mats.all_misc()
    d['galv'] = rs_mats.lib('Metal_Galvanized')
    d['galv_dull'] = d['galv']
    d['back'] = rs_mats.sign_back()
    d['sticker2'] = rs_mats.simple('M_Sign_StickerFaded', (0.42, 0.20, 0.17), 0.7, noise_amt=0.35, noise_scale=50)
    return d


def mile_marker(rng, m):
    name = 'MileMarker'
    coll = common.new_collection('AST_Sign_MileMarker')
    w, h = 12 * IN, 24 * IN
    zc = 1.22 + h / 2
    bolts = [(0, h / 2 - 0.035), (0, -h / 2 + 0.035)]
    face, leg = sign_mats(name, GREEN, WHITE, 1.0, h, [0.0])
    items = [text_item('MILE', 0.072, 0, 0.175, 'sign', w * 0.7, 1.08), text_item('61', 0.19, 0, -0.06, 'sign', w * 0.78)]
    panel(f'Sign_{name}_Panel', coll, G.rect_corners(w, h), 1.5 * IN, w, h, face, leg, rng, m, (0.012, 0.016), items,
          bolts, 1, (0, 0, zc))
    mb = G.MB()
    post(mb, 0.0, zc + h / 2 - 0.04, m, rng)
    mb.obj(f'Sign_{name}_Post', coll, sharp=30)
    finish(coll, 1.6, 200, -4)
    return coll


def speed_limit(rng, m):
    name = 'SpeedLimit45'
    coll = common.new_collection('AST_Sign_SpeedLimit45')
    w, h = 24 * IN, 30 * IN
    zc = 1.52 + h / 2
    bolts = [(0, h / 2 - 0.04), (0, -h / 2 + 0.04)]
    face, leg = sign_mats('SpeedLimit', WHITE, BLACK, 2.0, h, [0.0], ink=True)
    items = [text_item('SPEED', 0.1, 0, 0.255, 'sign', w * 0.8, 1.06), text_item('LIMIT', 0.1, 0, 0.11, 'sign', w * 0.8, 1.06),
             text_item('45', 0.254, 0, -0.145, 'sign', w * 0.8)]
    panel(f'Sign_{name}_Panel', coll, G.rect_corners(w, h), 1.5 * IN, w, h, face, leg, rng, m, (0.0125, 0.019), items,
          bolts, 2, (0, 0, zc))
    mb = G.MB()
    post(mb, 0.0, zc + h / 2 - 0.05, m, rng)
    mb.obj(f'Sign_{name}_Post', coll, sharp=30)
    finish(coll, 0.8, 30, 3)
    return coll


def no_passing(rng, m):
    name = 'NoPassing'
    coll = common.new_collection('AST_Sign_NoPassing')
    base, side = 36 * IN, 48 * IN
    L = math.sqrt(side ** 2 - (base / 2) ** 2)
    pu = -0.24                       # post position along u (plate centre at u = 0)
    corners = [(-L / 2, -base / 2), (L / 2, 0.0), (-L / 2, base / 2)]
    zc = 1.52 + base / 2
    face, leg = sign_mats(name, YELLOW, BLACK, 3.0, base, [-pu], ink=True)
    tx = -0.20
    items = [text_item('NO', 0.105, tx - 0.02, 0.165, 'sign', None, 1.06), text_item('PASSING', 0.105, tx, 0.0, 'sign', 0.50, 1.04),
             text_item('ZONE', 0.105, tx - 0.02, -0.165, 'sign', None, 1.06)]
    bolts = [(pu, 0.27), (pu, -0.27)]
    pan = panel(f'Sign_{name}_Panel', coll, corners, 2.0 * IN, L, base, face, leg, rng, m, (0.012, 0.02), items, bolts, 2,
                (0, 0, zc))
    pan.location.x = pu                       # FACE maps u -> -x
    mb = G.MB()
    post(mb, 0.0, zc + 0.24, m, rng)
    mb.obj(f'Sign_{name}_Post', coll, sharp=30)
    finish(coll, 0.6, 120, -2)
    return coll


def diamond(name, coll_name, rng, m, items_fn, zc, seed, extra=None, plaque=None):
    coll = common.new_collection(coll_name)
    s = 30 * IN
    d = s / math.sqrt(2)
    corners = [(0, -d), (d, 0), (0, d), (-d, 0)]
    face, leg = sign_mats(name, YELLOW, BLACK, seed, 2 * d, [0.0], ink=True)
    bolts = [(0, d - 0.06), (0, -d + 0.06)]
    panel(f'Sign_{name}_Panel', coll, corners, 2.25 * IN, 2 * d, 2 * d, face, leg, rng, m, (0.012, 0.02), items_fn(d), bolts,
          2, (0, 0, zc))
    top = zc + d - 0.07
    if plaque is not None:
        pw, ph, lines = plaque
        pz = zc - d - 0.05 - ph / 2
        pf, pl = sign_mats(name + 'Plaque', YELLOW, BLACK, seed + 0.5, ph, [0.0], ink=True)
        its = [text_item(t, hh, 0, vv, 'sign', pw * 0.8, 1.05) for (t, hh, vv) in lines]
        panel(f'Sign_{name}_Plaque', coll, G.rect_corners(pw, ph), 1.5 * IN, pw, ph, pf, pl, rng, m, (0.01, 0.016), its,
              [(0, ph / 2 - 0.035), (0, -ph / 2 + 0.035)], 1, (0, 0, pz))
    mb = G.MB()
    post(mb, 0.0, top, m, rng)
    mb.obj(f'Sign_{name}_Post', coll, sharp=30)
    return coll


def narrow_bridge(rng, m):
    d = 30 * IN / math.sqrt(2)
    c = diamond('NarrowBridge', 'AST_Sign_NarrowBridge', rng, m,
                lambda d: [text_item('NARROW', 0.1, 0, 0.075, 'sign', 0.52, 1.05), text_item('BRIDGE', 0.1, 0, -0.075, 'sign', 0.52, 1.05)],
                1.52 + d, 4.0)
    finish(c, 1.2, 300, 5)
    return c


def wildlife(rng, m):
    d = 30 * IN / math.sqrt(2)
    ph = 18 * IN
    zc = 1.37 + ph + 0.05 + d

    def items(d):
        H = 0.60
        pts = [((u - 0.55) * H, (v - 0.37) * H) for (u, v) in HERON]
        return [poly_item(pts)]

    c = diamond('Wildlife', 'AST_Sign_Wildlife', rng, m, items, zc, 5.0,
                plaque=(24 * IN, ph, [('NEXT', 0.1, 0.09), ('3 MILES', 0.1, -0.09)]))
    finish(c, 0.5, 90, -3)
    return c


def bridge_name(rng, m):
    name = 'BridgeName'
    coll = common.new_collection('AST_Sign_BridgeName')
    w, h = 72 * IN, 24 * IN
    zc = 1.52 + h / 2
    px = 0.55
    face, leg = sign_mats(name, GREEN, WHITE, 6.0, h, [px, -px])
    items = [text_item('HERON CUT', 0.2, 0, 0.0, 'sign', w * 0.82, 1.05)]
    bolts = [(px, h / 2 - 0.05), (px, -h / 2 + 0.05), (-px, h / 2 - 0.05), (-px, -h / 2 + 0.05)]
    pan = panel(f'Sign_{name}_Panel', coll, G.rect_corners(w, h), 2 * IN, w, h, face, leg, rng, m, (0.015, 0.02), items,
                bolts, 3, (0, 0, zc))
    # horizontal stiffeners on the back
    mb = G.MB()
    for vz in (h / 2 - 0.08, -h / 2 + 0.08):
        mb.add(G.box(w - 0.12, 0.03, 0.04, (0, -PLATE_T - 0.015, zc + vz)), m['back'])
    for x in (px, -px):
        post(mb, x, zc + h / 2 - 0.06, m, rng)
    for x in (px, -px):   # posts sit behind the stiffeners
        pass
    po = mb.obj(f'Sign_{name}_Post', coll, sharp=30)
    for o in (po,):
        o.location.y = -0.03
    finish(coll, 0.4, 0, 1.5)
    return coll


def fishing_pier(rng, m):
    name = 'FishingPier'
    coll = common.new_collection('AST_Sign_FishingPier')
    w, h = 48 * IN, 24 * IN
    zc = 1.52 + h / 2
    px = 0.33
    face, leg = sign_mats(name, BROWN, WHITE, 7.0, h, [px, -px], fade=0.65)
    items = [text_item('FISHING', 0.1, -0.13, 0.085, 'sign', 0.62, 1.05), text_item('PIER', 0.1, -0.13, -0.085, 'sign', None, 1.05),
             poly_item([(x * 1.25 + 0.39, y * 1.25) for (x, y) in ARROW])]
    bolts = [(px, h / 2 - 0.045), (px, -h / 2 + 0.045), (-px, h / 2 - 0.045), (-px, -h / 2 + 0.045)]
    panel(f'Sign_{name}_Panel', coll, G.rect_corners(w, h), 1.5 * IN, w, h, face, leg, rng, m, (0.012, 0.018), items,
          bolts, 2, (0, 0, zc))
    mb = G.MB()
    for x in (px, -px):
        post(mb, x, zc + h / 2 - 0.05, m, rng)
    mb.obj(f'Sign_{name}_Post', coll, sharp=30)
    finish(coll, 0.9, 250, -6)
    return coll


def delineator(rng, m):
    """Flexible white delineator post (oval tube, slightly bent) with a prismatic reflector."""
    coll = common.new_collection('AST_Delineator')
    mb = G.MB()
    white = rs_mats.lib('Plastic_Tint')
    pts = []
    H = 1.22
    for i in range(13):
        t = i / 12
        pts.append(Vector((0.0, -0.03 * t * t, -0.2 + (H + 0.2) * t)))
    prof = [(0.045 * math.cos(G.TAU * j / 16), 0.018 * math.sin(G.TAU * j / 16)) for j in range(16)]
    prof = [(b, a) for (a, b) in prof]   # frame normal ~ +-Y, binormal ~ X
    mb.add(G.sweep(pts, prof, True), white)
    pb = G.MB()
    pb.add(G.box(0.1, 0.05, 0.12, (0, 0, -0.02)), rs_mats.lib('Rubber'))   # ground anchor collar
    pb.add(G.lathe([(0.0, 0.0), (0.06, 0.0), (0.075, 0.012), (0.09, 0.018), (0.001, 0.02)], 16, False, False),
           rs_mats.lib('Limestone_Gravel'), G.T(0, 0, -0.01))
    # reflector near the top (front face), bent post: sample the curve there
    top = pts[-2]
    refl = rs_mats.retroreflector('M_Retro_White', (0.75, 0.75, 0.72))
    rb = G.MB()
    M = Matrix.Translation(top + Vector((0, 0.021, -0.05))) @ G.R('X', -2) @ G.FACE
    rb.add(G.prism(G.rounded_outline(G.rect_corners(0.075, 0.2), 0.01, 0, 3), 0.0, 0.003), refl, M)
    o = mb.obj('Delineator_Post', coll, sharp=0)
    o.color = (0.85, 0.85, 0.82, 1)
    pb.obj('Delineator_Base', coll, sharp=40)
    rb.obj('Delineator_Reflector', coll, sharp=30)
    finish(coll, 2.5, 160, 4)
    return coll


def build_all(rng):
    m = _common_mats()
    out = {}
    for fn in (mile_marker, speed_limit, no_passing, narrow_bridge, wildlife, fishing_pier, bridge_name, delineator):
        c = fn(rng, m)
        out[c.name] = 'sign'
    return out
