"""Geometry helpers for build_marine.py (procedural meshes from Python lists, bmesh output).

Everything returns plain (verts, faces) tuples in local metres; MB (mesh builder) collects
parts with a material per part and writes one bpy object with material slots.
"""
import math
import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

import common

TAU = 2.0 * math.pi


# ------------------------------------------------------------------ small math
def clamp(v, a=0.0, b=1.0):
    return a if v < a else b if v > b else v


def sstep(t):
    t = clamp(t)
    return t * t * (3.0 - 2.0 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def T(x=0.0, y=0.0, z=0.0):
    return Matrix.Translation((x, y, z))


def R(axis, deg):
    return Matrix.Rotation(math.radians(deg), 4, axis)


def S(s):
    return Matrix.Diagonal((s, s, s, 1.0))


def look_m(origin, direction, up=(0, 0, 1)):
    """Matrix whose local +Z points along direction, placed at origin."""
    d = Vector(direction).normalized()
    q = d.to_track_quat('Z', 'Y' if abs(d.dot(Vector(up))) > 0.99 else 'Y')
    return Matrix.Translation(origin) @ q.to_matrix().to_4x4()


def xform(verts, M):
    return [tuple(M @ Vector(p)) for p in verts]


# ------------------------------------------------------------------ mesh builder
class MB:
    """Accumulates parts (verts, faces) with a material each; build() writes one object."""

    def __init__(self):
        self.v, self.f, self.fm, self.fs = [], [], [], []
        self.mats = []

    def _mi(self, mat):
        for i, m in enumerate(self.mats):
            if m == mat:
                return i
        self.mats.append(mat)
        return len(self.mats) - 1

    def add(self, geo, mat, smooth=True, M=None):
        verts, faces = geo
        off = len(self.v)
        mi = self._mi(mat)
        if M is not None:
            verts = xform(verts, M)
        self.v.extend(tuple(p) for p in verts)
        for fc in faces:
            self.f.append(tuple(i + off for i in fc))
            self.fm.append(mi)
            self.fs.append(smooth)
        return self

    def add_tagged(self, verts, faces, ftags, tagmat, flat_tags=(), M=None):
        """faces with a tag each; tagmat maps tag -> material (tags missing from it are skipped)."""
        off = len(self.v)
        if M is not None:
            verts = xform(verts, M)
        self.v.extend(tuple(p) for p in verts)
        for fc, t in zip(faces, ftags):
            if t not in tagmat:
                continue
            self.f.append(tuple(i + off for i in fc))
            self.fm.append(self._mi(tagmat[t]))
            self.fs.append(t not in flat_tags)
        return self

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def build(self, name, coll, smooth_angle=40.0, merge=None, recalc=True, post=None, color=None):
        bm = bmesh.new()
        vs = [bm.verts.new(p) for p in self.v]
        for fc, mi, sm in zip(self.f, self.fm, self.fs):
            idx = []
            for i in fc:
                if not idx or idx[-1] != i:
                    idx.append(i)
            if len(idx) > 1 and idx[0] == idx[-1]:
                idx.pop()
            if len(idx) < 3 or len(set(idx)) != len(idx):
                continue
            try:
                face = bm.faces.new([vs[i] for i in idx])
            except ValueError:
                continue
            face.material_index = mi
            face.smooth = sm
        if merge:
            bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=merge)
            bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=merge * 0.5)
        if post is not None:
            post(bm)
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context='VERTS')
        if recalc:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        for m in self.mats:
            me.materials.append(m)
        if smooth_angle:
            try:
                me.set_sharp_from_angle(angle=math.radians(smooth_angle))
            except Exception as e:  # pragma: no cover
                print("[marine] sharp_from_angle", e)
        me.update()
        obj = bpy.data.objects.new(name, me)
        common.link_obj(obj, coll)
        if color is not None:
            obj.color = (*color[:3], 1.0)
        return obj


def mesh_tris(obj):
    me = obj.data
    return sum(len(p.vertices) - 2 for p in me.polygons)


def instance(src, name, coll, M=None, color=None):
    """Linked duplicate (shares mesh data) with transform M (rotation/translation only)."""
    o = bpy.data.objects.new(name, src.data)
    common.link_obj(o, coll)
    if M is not None:
        o.matrix_world = M
    o.color = tuple(color[:3]) + (1.0,) if color is not None else tuple(src.color)
    return o


# ------------------------------------------------------------------ generic lofts
def loft(rings, closed=True, cap0=False, cap1=False, fan=True):
    """Quads between consecutive rings (lists of equal length). cap0/cap1 close the ends
    (fan to a centroid vertex when fan=True, else an n-gon)."""
    verts, faces = [], []
    n = len(rings[0])
    for r in rings:
        verts.extend(tuple(p) for p in r)
    m = n if closed else n - 1
    for i in range(len(rings) - 1):
        a, b = i * n, (i + 1) * n
        for j in range(m):
            j2 = (j + 1) % n
            faces.append((a + j, a + j2, b + j2, b + j))
    for which, ring_i in ((cap0, 0), (cap1, len(rings) - 1)):
        if not which or not closed:
            continue
        base = ring_i * n
        if fan:
            c = Vector((0, 0, 0))
            for p in rings[ring_i]:
                c += Vector(p)
            c /= n
            ci = len(verts)
            verts.append(tuple(c))
            for j in range(n):
                f = (base + j, base + (j + 1) % n, ci)
                faces.append(f if ring_i else f[::-1])
        else:
            f = tuple(base + j for j in range(n))
            faces.append(f[::-1] if ring_i == 0 else f)
    return verts, faces


def se(c, s, e):
    """superellipse helper: sign(c)*|c|^(2/e)"""
    return math.copysign(abs(c) ** (2.0 / e), c)


def se_ring_x(x, yc, zc, hw, hh, e=2.0, n=24, phase=0.0):
    out = []
    for j in range(n):
        a = TAU * j / n + phase
        out.append((x, yc + hw * se(math.cos(a), 1, e), zc + hh * se(math.sin(a), 1, e)))
    return out


def se_ring_z(z, xc, yc, hx, hy, e=2.0, n=24, zfun=None):
    out = []
    for j in range(n):
        a = TAU * j / n
        x = xc + hx * se(math.cos(a), 1, e)
        y = yc + hy * se(math.sin(a), 1, e)
        out.append((x, y, zfun(x, y) if zfun else z))
    return out


def loft_x(stations, n=24, caps=True):
    """stations: (x, yc, zc, hw, hh, e). Superellipse sections perpendicular to X."""
    rings = [se_ring_x(*s[:5], e=s[5] if len(s) > 5 else 2.0, n=n) for s in stations]
    return loft(rings, True, caps, caps)


def loft_z(stations, n=24, caps=True):
    """stations: (z, xc, yc, hx, hy, e[, zfun])."""
    rings = []
    for s in stations:
        rings.append(se_ring_z(s[0], s[1], s[2], s[3], s[4], s[5] if len(s) > 5 else 2.0, n,
                               s[6] if len(s) > 6 else None))
    return loft(rings, True, caps, caps)


def lathe(profile, n=24, phase=0.0):
    """profile [(r, z)] revolved about Z. r==0 entries become poles."""
    verts, faces, rows = [], [], []
    for r, z in profile:
        if r < 1e-7:
            rows.append([len(verts)])
            verts.append((0.0, 0.0, z))
        else:
            row = []
            for j in range(n):
                a = TAU * j / n + phase
                row.append(len(verts))
                verts.append((r * math.cos(a), r * math.sin(a), z))
            rows.append(row)
    for a, b in zip(rows[:-1], rows[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        if len(a) == 1:
            for j in range(n):
                faces.append((a[0], b[(j + 1) % n], b[j]))
        elif len(b) == 1:
            for j in range(n):
                faces.append((a[j], a[(j + 1) % n], b[0]))
        else:
            for j in range(n):
                faces.append((a[j], a[(j + 1) % n], b[(j + 1) % n], b[j]))
    return verts, faces


# ------------------------------------------------------------------ sweeps
def frames(path, up=None, fixed_up=False):
    P = [Vector(p) for p in path]
    n = len(P)
    Tn = []
    for i in range(n):
        if i == 0:
            t = P[1] - P[0]
        elif i == n - 1:
            t = P[-1] - P[-2]
        else:
            t = (P[i + 1] - P[i]).normalized() + (P[i] - P[i - 1]).normalized()
        if t.length < 1e-12:
            t = Tn[-1] if Tn else Vector((1, 0, 0))
        Tn.append(t.normalized())
    ref = Vector(up) if up is not None else Vector((0, 0, 1))
    if fixed_up:
        N = []
        for t in Tn:
            r = ref if abs(t.dot(ref)) < 0.98 else Vector((1, 0, 0))
            N.append((r - t * t.dot(r)).normalized())
    else:
        r = ref
        if abs(Tn[0].dot(r)) > 0.95:
            r = Vector((1, 0, 0)) if abs(Tn[0].x) < 0.9 else Vector((0, 1, 0))
        N = [(r - Tn[0] * Tn[0].dot(r)).normalized()]
        for i in range(1, n):
            q = Tn[i - 1].rotation_difference(Tn[i])
            v = q @ N[-1]
            v = (v - Tn[i] * Tn[i].dot(v))
            N.append(v.normalized() if v.length > 1e-9 else N[-1])
    B = [Tn[i].cross(N[i]) for i in range(n)]
    return P, Tn, N, B


def sweep(path, profile, closed_path=False, caps=True, up=None, fixed_up=False, scale=None, twist=None):
    """Sweep closed 2D profile [(a, b)] (a along frame normal ~ up, b along binormal)."""
    P, Tn, N, B = frames(path, up, fixed_up)
    rings = []
    for i, p in enumerate(P):
        s = scale[i] if scale is not None else 1.0
        n_, b_ = N[i], B[i]
        if twist is not None:
            a = twist[i]
            n_, b_ = n_ * math.cos(a) + b_ * math.sin(a), -n_ * math.sin(a) + b_ * math.cos(a)
        rings.append([tuple(p + n_ * (a * s) + b_ * (b * s)) for a, b in profile])
    if closed_path:
        rings.append(rings[0])
        v, f = loft(rings, True, False, False)
        # weld last ring onto first
        n = len(profile)
        cnt = len(rings) - 1
        remap = lambda k: k - cnt * n if k >= cnt * n else k
        f = [tuple(remap(k) for k in fc) for fc in f]
        return v[:cnt * n], f
    return loft(rings, True, caps, caps)


def circle2d(r, n=12, phase=0.0):
    return [(r * math.cos(TAU * j / n + phase), r * math.sin(TAU * j / n + phase)) for j in range(n)]


def rrect2d(w, h, r, seg=3):
    """rounded rectangle profile centred at 0 (w along a, h along b)."""
    pts = []
    r = min(r, w / 2 - 1e-4, h / 2 - 1e-4)
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90),
                       (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for k in range(seg + 1):
            a = math.radians(a0 + 90 * k / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def tube(path, r, n=12, closed=False, caps=True, rl=None, up=None, fixed_up=False):
    sc = rl if rl is not None else None
    return sweep(path, circle2d(r if rl is None else 1.0, n), closed, caps, up, fixed_up, scale=sc)


def cyl(p0, p1, r, n=16, caps=True, r1=None):
    p0, p1 = Vector(p0), Vector(p1)
    if r1 is None:
        return tube([p0, p1], r, n, caps=caps)
    return sweep([p0, p1], circle2d(1.0, n), caps=caps, scale=[r, r1])


def bezier(p0, p1, p2, p3, n=16):
    P = [Vector(p) for p in (p0, p1, p2, p3)]
    out = []
    for i in range(n + 1):
        t = i / n
        a = (1 - t) ** 3 * P[0] + 3 * (1 - t) ** 2 * t * P[1] + 3 * (1 - t) * t * t * P[2] + t ** 3 * P[3]
        out.append(tuple(a))
    return out


def catmull(points, n_per=8, closed=False):
    P = [Vector(p) for p in points]
    if closed:
        P = [P[-1]] + P + [P[0], P[1]]
    else:
        P = [P[0] * 2 - P[1]] + P + [P[-1] * 2 - P[-2]]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for k in range(n_per):
            t = k / n_per
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                                    + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)))
    if not closed:
        out.append(tuple(P[-2]))
    return out


def catenary(p0, p1, sag, n=16):
    p0, p1 = Vector(p0), Vector(p1)
    out = []
    for i in range(n + 1):
        t = i / n
        p = p0.lerp(p1, t)
        p.z -= sag * 4 * t * (1 - t)
        out.append(tuple(p))
    return out


# ------------------------------------------------------------------ boxes
def box(c, s):
    cx, cy, cz = c
    hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
    v = [(cx + x * hx, cy + y * hy, cz + z * hz) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)]
    f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return v, f


def rbox(c, s, r=0.01, seg=2):
    """Bevelled box via bmesh."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * s[0] + c[0], v.co.y * s[1] + c[1], v.co.z * s[2] + c[2]))
    r = min(r, min(s) * 0.49)
    if r > 1e-5:
        bmesh.ops.bevel(bm, geom=bm.verts[:] + bm.edges[:], offset=r, segments=seg, affect='EDGES',
                        profile=0.5, clamp_overlap=True)
    verts = [tuple(v.co) for v in bm.verts]
    idx = {v: i for i, v in enumerate(bm.verts)}
    faces = [tuple(idx[v] for v in f.verts) for f in bm.faces]
    bm.free()
    return verts, faces


def bm_geo(bm):
    verts = [tuple(v.co) for v in bm.verts]
    idx = {v: i for i, v in enumerate(bm.verts)}
    faces = [tuple(idx[v] for v in f.verts) for f in bm.faces]
    return verts, faces


def torus(R_, r, n1=24, n2=8, arc=TAU):
    """torus in XY plane around Z. arc < TAU gives an open partial torus (capped)."""
    closed = arc >= TAU - 1e-6
    m = n1 if closed else n1 + 1
    path = [(R_ * math.cos(arc * i / n1), R_ * math.sin(arc * i / n1), 0.0) for i in range(m)]
    return sweep(path, circle2d(r, n2), closed_path=closed, caps=not closed, up=(0, 0, 1), fixed_up=True)


def disk(r, n=16, z=0.0):
    v = [(0, 0, z)] + [(r * math.cos(TAU * j / n), r * math.sin(TAU * j / n), z) for j in range(n)]
    f = [(0, 1 + j, 1 + (j + 1) % n) for j in range(n)]
    return v, f


def grid_surface(fn, nu, nv, thick=None, closed_u=False):
    """Surface P = fn(u, v) on a grid; optional thickness along normal (two sheets + rim)."""
    rows = [[fn(i / nu, j / nv) for j in range(nv + 1)] for i in range(nu + 1)]
    verts, faces = [], []
    for r in rows:
        verts.extend(tuple(p) for p in r)
    W = nv + 1
    for i in range(nu):
        for j in range(nv):
            a = i * W + j
            faces.append((a, a + 1, a + W + 1, a + W))
    if thick is None:
        return verts, faces
    # second sheet offset along approximate normal
    V = [Vector(p) for p in verts]
    nrm = []
    for i in range(nu + 1):
        for j in range(nv + 1):
            i0, i1 = max(i - 1, 0), min(i + 1, nu)
            j0, j1 = max(j - 1, 0), min(j + 1, nv)
            du = V[i1 * W + j] - V[i0 * W + j]
            dv = V[i * W + j1] - V[i * W + j0]
            n = du.cross(dv)
            nrm.append(n.normalized() if n.length > 1e-12 else Vector((0, 0, 1)))
    off = len(verts)
    tk = thick if callable(thick) else (lambda u, v: thick)
    for i in range(nu + 1):
        for j in range(nv + 1):
            k = i * W + j
            verts.append(tuple(V[k] - nrm[k] * tk(i / nu, j / nv)))
    for i in range(nu):
        for j in range(nv):
            a = off + i * W + j
            faces.append((a, a + W, a + W + 1, a + 1))
    # rim
    border = [(0, j) for j in range(nv)] + [(i, nv) for i in range(nu)] + \
             [(nu, j) for j in range(nv, 0, -1)] + [(i, 0) for i in range(nu, 0, -1)]
    for k in range(len(border)):
        i0, j0 = border[k]
        i1, j1 = border[(k + 1) % len(border)]
        a, b = i0 * W + j0, i1 * W + j1
        faces.append((b, a, off + a, off + b))
    return verts, faces


# ------------------------------------------------------------------ text
def text_geo(text, size=0.1, extrude=0.0006, align='CENTER', res=4, font_bold=False):
    """Text as mesh in the XY plane (baseline centred), +Z thickness extrude*2."""
    cu = bpy.data.curves.new("tmp_txt", "FONT")
    cu.body = text
    cu.size = size
    cu.extrude = extrude
    cu.resolution_u = res
    cu.align_x = align
    cu.align_y = 'CENTER'
    try:
        cu.space_character = 1.05
    except Exception:
        pass
    ob = bpy.data.objects.new("tmp_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    verts = [tuple(v.co) for v in me.vertices]
    faces = [tuple(p.vertices) for p in me.polygons]
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    bpy.data.meshes.remove(me)
    return verts, faces


# ------------------------------------------------------------------ misc
def rng(seed):
    return np.random.default_rng(seed)


def noise1(x, seed=0):
    """cheap smooth 1D value noise in [-1, 1]"""
    i = math.floor(x)
    f = x - i

    def h(k):
        n = (k * 374761393 + seed * 668265263) & 0xffffffff
        n = (n ^ (n >> 13)) * 1274126177 & 0xffffffff
        return ((n ^ (n >> 16)) & 0xffff) / 32767.5 - 1.0
    t = f * f * (3 - 2 * f)
    return h(i) * (1 - t) + h(i + 1) * t
