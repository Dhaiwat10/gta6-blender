"""Roadside asset mesh helpers (procedural, no operators): a small mesh builder plus primitives.

All primitives return (verts, faces) in local coordinates; MB.add() places them with a 4x4 Matrix.
2D sign geometry is authored in the XY plane (u right, v up, normal +Z toward the viewer) and placed
with FACE (maps +Z -> +Y so the sign front faces +Y, text reading left->right for a viewer at +Y).
"""
import math
import random

import bpy
from mathutils import Matrix, Vector

import common

TAU = 2.0 * math.pi


# ----------------------------------------------------------------------------- matrices

def T(x=0.0, y=0.0, z=0.0):
    if isinstance(x, (tuple, list, Vector)):
        return Matrix.Translation(Vector(x))
    return Matrix.Translation((x, y, z))


def R(axis, deg):
    return Matrix.Rotation(math.radians(deg), 4, axis)


def Sc(sx, sy=None, sz=None):
    sy = sx if sy is None else sy
    sz = sx if sz is None else sz
    return Matrix.Diagonal((sx, sy, sz, 1.0))


FACE = R('Z', 180) @ R('X', 90)          # 2D (u,v,+Z) -> (-u, +Y, v): sign faces +Y


def align_z(p0, p1):
    """Matrix with origin p0 and local +Z pointing at p1; returns (M, length)."""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    L = d.length
    dn = d.normalized() if L > 1e-9 else Vector((0, 0, 1))
    up = 'Y' if abs(dn.y) < 0.95 else 'X'
    q = dn.to_track_quat('Z', up)
    return Matrix.Translation(p0) @ q.to_matrix().to_4x4(), L


# ----------------------------------------------------------------------------- builder

class MB:
    """Accumulates geometry with per-face materials, then makes one mesh object."""

    def __init__(self):
        self.v, self.f, self.fm, self.mats = [], [], [], []

    def _mi(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def add(self, vf, mat, M=None):
        verts, faces = vf[0], vf[1]
        o = len(self.v)
        if M is not None:
            self.v += [tuple(M @ Vector(p)) for p in verts]
            flip = M.to_3x3().determinant() < 0
        else:
            self.v += [tuple(p) for p in verts]
            flip = False
        mi = self._mi(mat)
        for f in faces:
            f = tuple(i + o for i in f)
            self.f.append(f[::-1] if flip else f)
        self.fm += [mi] * len(faces)
        return self

    def empty(self):
        return not self.f

    def obj(self, name, coll, smooth=True, sharp=40.0, bevel=0.0, bevel_seg=2, bevel_angle=35.0, loc=None):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        me.polygons.foreach_set('material_index', self.fm)
        for m in self.mats:
            me.materials.append(m)
        me.validate(clean_customdata=False)
        me.update()
        ob = bpy.data.objects.new(name, me)
        common.link_obj(ob, coll)
        if bevel > 0:
            md = ob.modifiers.new('Bevel', 'BEVEL')
            md.width = bevel
            md.segments = bevel_seg
            md.limit_method = 'ANGLE'
            md.angle_limit = math.radians(bevel_angle)
            md.use_clamp_overlap = True
            apply_modifiers(ob)
            sharp = max(sharp, 50.0)
        if smooth:
            ob.data.shade_smooth()
            if sharp:
                ob.data.set_sharp_from_angle(angle=math.radians(sharp))
        if loc is not None:
            ob.location = Vector(loc)
        return ob


def apply_modifiers(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    old = ob.data
    ob.modifiers.clear()
    ob.data = me
    me.name = old.name
    if old.users == 0:
        bpy.data.meshes.remove(old)
    return ob


def tri_count(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    try:
        me = ev.to_mesh()
    except RuntimeError:
        return 0
    if me is None:
        return 0
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    ev.to_mesh_clear()
    return n


def collection_tris(coll):
    return sum(tri_count(o) for o in coll.all_objects if o.type in ('MESH', 'CURVE', 'FONT'))


def empty(name, coll, loc, size=0.1, kind='PLAIN_AXES', props=None):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = kind
    e.empty_display_size = size
    e.location = Vector(loc)
    common.link_obj(e, coll)
    for k, v in (props or {}).items():
        e[k] = v
    return e


# ----------------------------------------------------------------------------- primitives

def box(sx, sy, sz, c=(0, 0, 0)):
    hx, hy, hz = sx / 2, sy / 2, sz / 2
    cx, cy, cz = c
    v = [(cx + x, cy + y, cz + z) for z in (-hz, hz) for y in (-hy, hy) for x in (-hx, hx)]
    f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return v, f


def lathe(profile, n=16, cap0=True, cap1=True, a0=0.0, arc=TAU, jitter=0.0, rng=None):
    """Revolve a (r, z) profile (bottom -> top) around Z. jitter: random radial noise (m)."""
    full = abs(arc - TAU) < 1e-6
    cols = n if full else n + 1
    v, f = [], []
    for (r, z) in profile:
        for j in range(cols):
            a = a0 + arc * j / n
            rr = r + (rng.uniform(-jitter, jitter) if (jitter and rng) else 0.0)
            v.append((rr * math.cos(a), rr * math.sin(a), z))
    rows = len(profile)
    for i in range(rows - 1):
        for j in range(n):
            j2 = (j + 1) % cols if full else j + 1
            f.append((i * cols + j, i * cols + j2, (i + 1) * cols + j2, (i + 1) * cols + j))
    if full:
        if cap0 and profile[0][0] > 1e-6:
            f.append(tuple(range(n - 1, -1, -1)))
        if cap1 and profile[-1][0] > 1e-6:
            b = (rows - 1) * cols
            f.append(tuple(b + j for j in range(n)))
    return v, f


def cyl(r0, r1, h, n=12, z0=0.0, cap0=True, cap1=True):
    return lathe([(r0, z0), (r1, z0 + h)], n, cap0, cap1)


def cyl_between(p0, p1, r, n=8, r1=None, caps=True):
    M, L = align_z(p0, p1)
    v, f = cyl(r, r if r1 is None else r1, L, n, 0.0, caps, caps)
    return [tuple(M @ Vector(p)) for p in v], f


def frames(points):
    """Parallel-transport frames (tangent, normal, binormal) along a polyline."""
    P = [Vector(p) for p in points]
    n = len(P)
    Ts = []
    for i in range(n):
        if i == 0:
            t = P[1] - P[0]
        elif i == n - 1:
            t = P[-1] - P[-2]
        else:
            t = (P[i + 1] - P[i]).normalized() + (P[i] - P[i - 1]).normalized()
        Ts.append(t.normalized())
    ref = Vector((0, 0, 1)) if abs(Ts[0].z) < 0.9 else Vector((1, 0, 0))
    N = Ts[0].cross(ref).normalized()
    out = []
    for i in range(n):
        if i > 0:
            axis = Ts[i - 1].cross(Ts[i])
            if axis.length > 1e-9:
                ang = Ts[i - 1].angle(Ts[i])
                N = (Matrix.Rotation(ang, 3, axis.normalized()) @ N).normalized()
        B = Ts[i].cross(N).normalized()
        out.append((Ts[i], N, B))
    return P, out


def tube(points, radius, n=8, caps=True, twist=0.0):
    """Sweep a circle along a polyline. radius: float or per-point list."""
    P, F = frames(points)
    v, f = [], []
    for i, (p, (t, N, B)) in enumerate(zip(P, F)):
        r = radius[i] if isinstance(radius, (list, tuple)) else radius
        for j in range(n):
            a = TAU * j / n + twist * i
            v.append(tuple(p + (N * math.cos(a) + B * math.sin(a)) * r))
    m = len(P)
    for i in range(m - 1):
        for j in range(n):
            j2 = (j + 1) % n
            f.append((i * n + j, i * n + j2, (i + 1) * n + j2, (i + 1) * n + j))
    if caps:
        f.append(tuple(range(n - 1, -1, -1)))
        f.append(tuple((m - 1) * n + j for j in range(n)))
    return v, f


def sweep(points, profile, caps=True):
    """Sweep a 2D profile [(a, b)] (a along frame normal, b along binormal) along a polyline."""
    P, F = frames(points)
    v, f = [], []
    k = len(profile)
    for p, (t, N, B) in zip(P, F):
        for (a, b) in profile:
            v.append(tuple(p + N * a + B * b))
    m = len(P)
    for i in range(m - 1):
        for j in range(k):
            j2 = (j + 1) % k
            f.append((i * k + j, i * k + j2, (i + 1) * k + j2, (i + 1) * k + j))
    if caps:
        f.append(tuple(range(k - 1, -1, -1)))
        f.append(tuple((m - 1) * k + j for j in range(k)))
    return v, f


def prism(poly, z0, z1, cap0=True, cap1=True):
    """Extrude a CCW 2D polygon [(x, y)] along Z from z0 to z1 (n-gon caps; concave is fine)."""
    n = len(poly)
    v = [(x, y, z0) for x, y in poly] + [(x, y, z1) for x, y in poly]
    f = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    if cap0:
        f.append(tuple(range(n - 1, -1, -1)))
    if cap1:
        f.append(tuple(n + i for i in range(n)))
    return v, f


def ngon(poly, z=0.0):
    return [(x, y, z) for x, y in poly], [tuple(range(len(poly)))]


def ring2d(outer, inner, z=0.0):
    """Flat band between two 2D outlines with equal point counts (both CCW)."""
    n = len(outer)
    v = [(x, y, z) for x, y in outer] + [(x, y, z) for x, y in inner]
    f = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    return v, f


def torus(R_, r, nu=16, nv=6, arc=TAU, a0=0.0):
    full = abs(arc - TAU) < 1e-6
    cols = nu if full else nu + 1
    v, f = [], []
    for i in range(cols):
        a = a0 + arc * i / nu
        ca, sa = math.cos(a), math.sin(a)
        for j in range(nv):
            b = TAU * j / nv
            rr = R_ + r * math.cos(b)
            v.append((rr * ca, rr * sa, r * math.sin(b)))
    for i in range(nu):
        i2 = (i + 1) % cols if full else i + 1
        for j in range(nv):
            j2 = (j + 1) % nv
            f.append((i * nv + j, i2 * nv + j, i2 * nv + j2, i * nv + j2))
    return v, f


def disc(r, n=8, z=0.0):
    return [(r * math.cos(TAU * j / n), r * math.sin(TAU * j / n), z) for j in range(n)], [tuple(range(n))]


# ----------------------------------------------------------------------------- 2D outlines

def rounded_outline(corners, R_, inset=0.0, seg=5):
    """Convex CCW polygon with rounded corners (radius R_), offset inward by `inset`.
    Same point count for any inset, so two outlines can be bridged into a border band."""
    n = len(corners)
    pts = []
    for i in range(n):
        p = Vector(corners[i])
        a = Vector(corners[i - 1])
        b = Vector(corners[(i + 1) % n])
        d1 = (p - a).normalized()
        d2 = (b - p).normalized()
        n1 = Vector((-d1.y, d1.x))
        n2 = Vector((-d2.y, d2.x))
        bis = (n1 + n2).normalized()
        c = p + bis * (R_ / max(bis.dot(n1), 1e-6))
        r = max(R_ - inset, 0.0008)
        a1 = math.atan2(-n1.y, -n1.x)
        a2 = math.atan2(-n2.y, -n2.x)
        while a2 < a1:
            a2 += TAU
        for k in range(seg + 1):
            t = a1 + (a2 - a1) * k / seg
            pts.append((c.x + r * math.cos(t), c.y + r * math.sin(t)))
    return pts


def rect_corners(w, h, cx=0.0, cy=0.0):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


def smooth_closed(pts, sub=4):
    """Catmull-Rom resample of a closed 2D polyline."""
    P = [Vector(p) for p in pts]
    n = len(P)
    out = []
    for i in range(n):
        p0, p1, p2, p3 = P[i - 1], P[i], P[(i + 1) % n], P[(i + 2) % n]
        for k in range(sub):
            t = k / sub
            t2, t3 = t * t, t * t * t
            q = 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
            out.append((q.x, q.y))
    return out


def poly_area(poly):
    a = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i - 1]
        x1, y1 = poly[i]
        a += x0 * y1 - x1 * y0
    return a / 2


def ccw(poly):
    return poly if poly_area(poly) > 0 else poly[::-1]


# ----------------------------------------------------------------------------- text

FONT_DIR = '/System/Library/Fonts/Supplemental/'
FONTS = {
    'sign': FONT_DIR + 'DIN Alternate Bold.ttf',     # close to the FHWA highway alphabets
    'narrow': FONT_DIR + 'DIN Condensed Bold.ttf',
    'hand': FONT_DIR + 'Bradley Hand Bold.ttf',     # hand-painted mailbox numbers
}
_font_cache = {}
FONT_FALLBACKS = []


def get_font(key):
    if key in _font_cache:
        return _font_cache[key]
    path = FONTS.get(key, key)
    try:
        f = bpy.data.fonts.load(path, check_existing=True)
    except Exception:
        FONT_FALLBACKS.append(key)
        f = None
    _font_cache[key] = f
    return f


def text_vf(body, font='sign', res=3, spacing=1.0, word=1.0):
    """Flat filled text mesh in XY (normal +Z), baseline at y=0, left aligned. Returns (v, f, bbox)."""
    cu = bpy.data.curves.new('tmp_text', 'FONT')
    cu.body = body
    fnt = get_font(font)
    if fnt is not None:
        cu.font = fnt
    cu.size = 1.0
    cu.resolution_u = res
    cu.space_character = spacing
    cu.space_word = word
    cu.fill_mode = 'BOTH'
    ob = bpy.data.objects.new('tmp_text', cu)
    bpy.context.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    v = [tuple(x.co) for x in me.vertices]
    f = [tuple(p.vertices) for p in me.polygons]
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    bpy.data.meshes.remove(me)
    xs = [p[0] for p in v] or [0]
    ys = [p[1] for p in v] or [0]
    return v, f, (min(xs), max(xs), min(ys), max(ys))


def text_fit(body, height, cx=0.0, cy=0.0, font='sign', max_w=None, spacing=1.0, res=3, word=1.0, z=0.0):
    """Text whose glyph bbox is `height` tall (cap height for all caps), centred on (cx, cy).
    If max_w is given and the text is wider, it is condensed horizontally to fit."""
    v, f, (x0, x1, y0, y1) = text_vf(body, font, res, spacing, word)
    h = max(y1 - y0, 1e-6)
    s = height / h
    sx = s
    if max_w is not None and (x1 - x0) * s > max_w:
        sx = max_w / (x1 - x0)
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    out = [((p[0] - mx) * sx + cx, (p[1] - my) * s + cy, z) for p in v]
    return out, f, (x1 - x0) * sx
