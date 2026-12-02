"""Geometry / material helpers for build_shop.py (Heron's Bait & Tackle).

Everything is built into per-object bmesh accumulators ("parts"); each part becomes ONE mesh
object with its origin at the asset origin (so shared object-space box-projected materials
line up across the whole building and board directions follow the asset axes).
"""
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

import common

FONT_DIR = "/System/Library/Fonts/Supplemental/"
FONT_FILES = {
    "clarendon": FONT_DIR + "SuperClarendon.ttc",
    "script": FONT_DIR + "SignPainter.ttc",
    "rockwell": FONT_DIR + "Rockwell.ttc",
    "chalk": FONT_DIR + "ChalkboardSE.ttc",
    "marker": "/System/Library/Fonts/MarkerFelt.ttc",
    "impact": FONT_DIR + "Impact.ttf",
    "din": FONT_DIR + "DIN Condensed Bold.ttf",
    "typewriter": FONT_DIR + "AmericanTypewriter.ttc",
}
_fonts = {}


def font(key):
    if key in _fonts:
        return _fonts[key]
    f = None
    try:
        f = bpy.data.fonts.load(FONT_FILES[key], check_existing=True)
    except Exception as e:  # font missing on this machine: fall back to Blender's built-in
        print("[shop] font fallback for", key, e)
    _fonts[key] = f
    return f


# ----------------------------------------------------------------------------- transforms

def T(x=0.0, y=0.0, z=0.0):
    return Matrix.Translation((x, y, z))


def R(axis, deg):
    return Matrix.Rotation(math.radians(deg), 4, axis)


def frame(origin, right, up, out):
    """4x4 mapping local (u, v, w) -> origin + u*right + v*up + w*out."""
    r, u, o = Vector(right), Vector(up), Vector(out)
    return Matrix(((r.x, u.x, o.x, origin[0]),
                   (r.y, u.y, o.y, origin[1]),
                   (r.z, u.z, o.z, origin[2]),
                   (0, 0, 0, 1)))


def wall_frame(nx, ny, cx, cy):
    """Frame for a vertical wall with outward normal (nx, ny): u = viewer's right, v = up, w = out."""
    n = Vector((nx, ny, 0.0))
    up = Vector((0, 0, 1))
    right = (-n).cross(up)
    return frame((cx, cy, 0.0), right, up, n)


# ----------------------------------------------------------------------------- parts

class Part:
    def __init__(self, name, mats, color=None, coll="main"):
        self.name = name
        self.mats = mats if isinstance(mats, (list, tuple)) else [mats]
        self.color = color
        self.coll = coll
        self.bm = bmesh.new()
        self._uv = None
        self.deformers = []
        self.basis = None      # optional object transform (geometry is still authored in asset space)

    # -- low level
    def uvl(self):
        if self._uv is None:
            self._uv = self.bm.loops.layers.uv.new("UVMap")
        return self._uv

    def face(self, cos, uvs=None, mi=0, smooth=False):
        vs = [self.bm.verts.new(c) for c in cos]
        try:
            f = self.bm.faces.new(vs)
        except ValueError:
            return None
        f.material_index = mi
        f.smooth = smooth
        if uvs is not None:
            lay = self.uvl()
            for loop, uv in zip(f.loops, uvs):
                loop[lay].uv = uv
        return f

    # -- primitives
    def box(self, mn, mx, M=None, bevel=0.0, seg=1, mi=0):
        (x0, y0, z0), (x1, y1, z1) = mn, mx
        if x0 > x1: x0, x1 = x1, x0
        if y0 > y1: y0, y1 = y1, y0
        if z0 > z1: z0, z1 = z1, z0
        co = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
              (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        return self.hexa(co, M, bevel, seg, mi)

    def hexa(self, co, M=None, bevel=0.0, seg=1, mi=0):
        """8 corners in box order (bottom ccw from -x-y, then top)."""
        bm = self.bm
        if M is not None:
            co = [M @ Vector(c) for c in co]
            flip = M.to_3x3().determinant() < 0
        else:
            flip = False
        vs = [bm.verts.new(c) for c in co]
        fidx = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        fs = []
        for f in fidx:
            if flip:
                f = f[::-1]
            try:
                fa = bm.faces.new([vs[i] for i in f])
                fa.material_index = mi
                fs.append(fa)
            except ValueError:
                pass
        if bevel > 0 and fs:
            edges = list({e for f in fs for e in f.edges})
            try:
                bmesh.ops.bevel(bm, geom=vs + edges, offset=bevel, segments=seg, profile=0.5,
                                affect="EDGES", clamp_overlap=True)
            except Exception as e:
                print("[shop] bevel failed", e)
        return fs

    def cyl(self, p0, p1, r0, r1=None, n=12, caps=True, smooth=True, mi=0, ang0=0.0):
        bm = self.bm
        p0, p1 = Vector(p0), Vector(p1)
        r1 = r0 if r1 is None else r1
        ax = p1 - p0
        if ax.length < 1e-9:
            return
        z = ax.normalized()
        x = z.orthogonal().normalized()
        y = z.cross(x)
        a = [ang0 + 2 * math.pi * i / n for i in range(n)]
        ring0 = [bm.verts.new(p0 + (x * math.cos(t) + y * math.sin(t)) * r0) for t in a]
        ring1 = [bm.verts.new(p1 + (x * math.cos(t) + y * math.sin(t)) * r1) for t in a]
        for i in range(n):
            j = (i + 1) % n
            f = bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))
            f.smooth = smooth
            f.material_index = mi
        if caps:
            if r0 > 0:
                f = bm.faces.new(ring0[::-1]); f.material_index = mi
            if r1 > 0:
                f = bm.faces.new(ring1); f.material_index = mi

    def sphere(self, c, r, nu=12, nv=8, scale=(1, 1, 1), M=None, mi=0, smooth=True):
        bm = self.bm
        c = Vector(c)
        sx, sy, sz = scale
        verts = []
        top = Vector((0, 0, r * sz))
        bot = Vector((0, 0, -r * sz))
        rows = []
        for i in range(1, nv):
            th = math.pi * i / nv
            row = []
            for j in range(nu):
                ph = 2 * math.pi * j / nu
                p = Vector((r * sx * math.sin(th) * math.cos(ph), r * sy * math.sin(th) * math.sin(ph), r * sz * math.cos(th)))
                row.append(p)
            rows.append(row)

        def mk(p):
            q = (M @ p) if M is not None else p
            return bm.verts.new(q + c)
        vt = mk(top); vb = mk(bot)
        vrows = [[mk(p) for p in row] for row in rows]
        for j in range(nu):
            k = (j + 1) % nu
            f = bm.faces.new((vt, vrows[0][j], vrows[0][k])); f.smooth = smooth; f.material_index = mi
            f = bm.faces.new((vb, vrows[-1][k], vrows[-1][j])); f.smooth = smooth; f.material_index = mi
        for i in range(len(vrows) - 1):
            for j in range(nu):
                k = (j + 1) % nu
                f = bm.faces.new((vrows[i][j], vrows[i + 1][j], vrows[i + 1][k], vrows[i][k]))
                f.smooth = smooth; f.material_index = mi

    def tube(self, pts, r, n=8, closed=False, caps=True, smooth=True, mi=0):
        """Sweep a circle along a polyline (parallel-transport frames). r may be a list."""
        bm = self.bm
        pts = [Vector(p) for p in pts]
        m = len(pts)
        if m < 2:
            return
        rs = r if isinstance(r, (list, tuple)) else [r] * m
        tang = []
        for i in range(m):
            if closed:
                a, b = pts[i - 1], pts[(i + 1) % m]
            else:
                a, b = pts[max(i - 1, 0)], pts[min(i + 1, m - 1)]
            t = b - a
            tang.append(t.normalized() if t.length > 1e-12 else Vector((0, 0, 1)))
        nrm = tang[0].orthogonal().normalized()
        rings = []
        for i in range(m):
            if i > 0:
                q = tang[i - 1].rotation_difference(tang[i])
                nrm = (q @ nrm)
                nrm = (nrm - tang[i] * nrm.dot(tang[i])).normalized()
            bn = tang[i].cross(nrm)
            ring = [bm.verts.new(pts[i] + (nrm * math.cos(2 * math.pi * k / n) + bn * math.sin(2 * math.pi * k / n)) * rs[i])
                    for k in range(n)]
            rings.append(ring)
        segs = m if closed else m - 1
        for i in range(segs):
            a, b = rings[i], rings[(i + 1) % m]
            for k in range(n):
                kk = (k + 1) % n
                try:
                    f = bm.faces.new((a[k], a[kk], b[kk], b[k]))
                    f.smooth = smooth; f.material_index = mi
                except ValueError:
                    pass
        if caps and not closed:
            try:
                f = bm.faces.new(rings[0][::-1]); f.material_index = mi
                f = bm.faces.new(rings[-1]); f.material_index = mi
            except ValueError:
                pass

    def lathe(self, profile, M=None, n=16, mi=0, smooth=True, cap_top=False, cap_bot=False):
        """Revolve profile [(r, z), ...] around local Z."""
        bm = self.bm
        rings = []
        for (r, z) in profile:
            ring = []
            for k in range(n):
                a = 2 * math.pi * k / n
                p = Vector((r * math.cos(a), r * math.sin(a), z))
                ring.append(bm.verts.new(M @ p if M is not None else p))
            rings.append(ring)
        for i in range(len(rings) - 1):
            for k in range(n):
                kk = (k + 1) % n
                try:
                    f = bm.faces.new((rings[i][k], rings[i][kk], rings[i + 1][kk], rings[i + 1][k]))
                    f.smooth = smooth; f.material_index = mi
                except ValueError:
                    pass
        if cap_bot:
            try:
                f = bm.faces.new(rings[0][::-1]); f.material_index = mi
            except ValueError:
                pass
        if cap_top:
            try:
                f = bm.faces.new(rings[-1]); f.material_index = mi
            except ValueError:
                pass

    def prism(self, poly2d, z0, z1, M=None, mi=0, bevel=0.0):
        """Extrude a 2D polygon (ccw, local XY) from z0 to z1."""
        bm = self.bm
        def tr(p):
            v = Vector(p)
            return M @ v if M is not None else v
        b = [bm.verts.new(tr((x, y, z0))) for x, y in poly2d]
        t = [bm.verts.new(tr((x, y, z1))) for x, y in poly2d]
        fs = []
        flip = M is not None and M.to_3x3().determinant() < 0
        def nf(vs):
            try:
                f = bm.faces.new(vs[::-1] if flip else vs)
                f.material_index = mi
                fs.append(f)
            except ValueError:
                pass
        nf(b[::-1]); nf(t)
        n = len(poly2d)
        for i in range(n):
            j = (i + 1) % n
            nf([b[i], b[j], t[j], t[i]])
        if bevel > 0:
            edges = list({e for f in fs for e in f.edges})
            try:
                bmesh.ops.bevel(bm, geom=b + t + edges, offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
            except Exception:
                pass
        return fs

    def add_bm(self, src, M=None, mi=None, smooth=None):
        src.verts.ensure_lookup_table()
        src.verts.index_update()
        vm = [self.bm.verts.new((M @ v.co) if M is not None else v.co) for v in src.verts]
        flip = M is not None and M.to_3x3().determinant() < 0
        for f in src.faces:
            vs = [vm[v.index] for v in f.verts]
            if flip:
                vs = vs[::-1]
            try:
                nf = self.bm.faces.new(vs)
            except ValueError:
                continue
            nf.material_index = f.material_index if mi is None else mi
            nf.smooth = f.smooth if smooth is None else smooth

    def deform(self, fn):
        self.deformers.append(fn)

    def tris(self):
        return sum(len(f.verts) - 2 for f in self.bm.faces)


PARTS = {}
COLLS = {}


def part(name, mat, color=None, coll="main", basis=None):
    p = PARTS.get(name)
    if p is None:
        p = Part(name, mat, color, coll)
        p.basis = basis
        PARTS[name] = p
    return p


# object basis that turns the library's horizontal board pattern vertical (for posts / vertical trim)
VERTICAL_GRAIN = Matrix.Rotation(math.radians(90.0), 4, "Y")


def vertical_grain(base, new_name):
    """Copy of a library triplanar material with its side projections turned 90 degrees (the library's
    'Rot Side' input on NG_TriCoords / NG_TriNormal), so boards run vertically on X/Y-facing faces.
    Replaces the old object-rotation trick: objects keep an identity transform (local == asset space)."""
    m = bpy.data.materials.get(new_name)
    if m is not None:
        return m
    m = base.copy()
    m.name = new_name
    if "placeholder" in m:
        del m["placeholder"]
    n_set = 0
    for n in m.node_tree.nodes:
        if n.type == "GROUP" and n.node_tree is not None and n.node_tree.name.split(".")[0] in ("NG_TriCoords", "NG_TriNormal"):
            sock = n.inputs.get("Rot Side")
            if sock is not None and not sock.is_linked:
                sock.default_value = 1.0 - sock.default_value
                n_set += 1
    print("[shop] %s: turned %d triplanar side projections" % (new_name, n_set))
    return m


def reset_parts():
    PARTS.clear()


def finalize(coll_map, autosmooth_deg=None):
    """Turn all parts into objects. coll_map: part.coll -> bpy collection."""
    objs = []
    for name, p in PARTS.items():
        if not p.bm.faces:
            p.bm.free()
            continue
        for fn in p.deformers:
            for v in p.bm.verts:
                v.co = fn(v.co)
        if p.basis is not None:
            bmesh.ops.transform(p.bm, matrix=p.basis.inverted(), verts=p.bm.verts[:])
        me = bpy.data.meshes.new(name)
        p.bm.normal_update()
        p.bm.to_mesh(me)
        p.bm.free()
        for m in p.mats:
            me.materials.append(m)
        obj = bpy.data.objects.new(name, me)
        if p.basis is not None:
            obj.matrix_world = p.basis
        if p.color is not None:
            c = tuple(p.color)
            obj.color = (c[0], c[1], c[2], 1.0)
        common.link_obj(obj, coll_map[p.coll])
        objs.append(obj)
    PARTS.clear()
    return objs


def instance(name, mesh, M, coll, color=None):
    obj = bpy.data.objects.new(name, mesh)
    obj.matrix_world = M
    if color is not None:
        obj.color = (color[0], color[1], color[2], 1.0)
    common.link_obj(obj, coll)
    return obj


def part_to_mesh(p):
    """Bake a Part into a standalone mesh datablock (for linked-duplicate instancing)."""
    me = bpy.data.meshes.new(p.name)
    p.bm.normal_update()
    p.bm.to_mesh(me)
    p.bm.free()
    for m in p.mats:
        me.materials.append(m)
    return me


# ----------------------------------------------------------------------------- text

def text_bm(body, fontkey, size=1.0, extrude=0.0, align_x="CENTER", align_y="BOTTOM_BASELINE",
            res=3, spacing=1.0, bevel=0.0):
    """Blender text converted to a bmesh (local XY plane, reading along +X, +Z = front)."""
    cu = bpy.data.curves.new("tmp_txt", "FONT")
    cu.body = body
    f = font(fontkey)
    if f is not None:
        cu.font = f
    cu.size = size
    cu.extrude = extrude
    cu.bevel_depth = bevel
    cu.resolution_u = res
    cu.align_x = align_x
    cu.align_y = align_y
    cu.space_character = spacing
    o = bpy.data.objects.new("tmp_txt", cu)
    bpy.context.scene.collection.objects.link(o)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
    bm = bmesh.new()
    bm.from_mesh(me)
    bpy.data.objects.remove(o)
    bpy.data.curves.remove(cu)
    bpy.data.meshes.remove(me)
    if extrude == 0.0:
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
    return bm


def bm_bounds(bm):
    xs = [v.co.x for v in bm.verts]; ys = [v.co.y for v in bm.verts]
    return min(xs), max(xs), min(ys), max(ys)


def fit_text(bm, width=None, height=None):
    """Uniformly scale a text bmesh so it fits width x height; recentre x on 0, baseline kept."""
    x0, x1, y0, y1 = bm_bounds(bm)
    s = 1e9
    if width:
        s = min(s, width / max(x1 - x0, 1e-6))
    if height:
        s = min(s, height / max(y1 - y0, 1e-6))
    if s == 1e9:
        s = 1.0
    cx = 0.5 * (x0 + x1)
    for v in bm.verts:
        v.co.x = (v.co.x - cx) * s
        v.co.y = (v.co.y - y0) * s
        v.co.z *= 1.0
    return s


def jitter_islands(bm, rng, rot_deg=1.0, shift=0.004, scale=0.02):
    """Hand-painted irregularity: rotate / shift / scale each connected letter island a little."""
    bm.verts.ensure_lookup_table()
    seen = set()
    for v in bm.verts:
        if v.index in seen:
            continue
        stack = [v]; isl = []
        seen.add(v.index)
        while stack:
            a = stack.pop(); isl.append(a)
            for e in a.link_edges:
                b = e.other_vert(a)
                if b.index not in seen:
                    seen.add(b.index); stack.append(b)
        c = sum((a.co for a in isl), Vector()) / len(isl)
        ang = math.radians(rng.uniform(-rot_deg, rot_deg))
        s = 1.0 + rng.uniform(-scale, scale)
        dx, dy = rng.uniform(-shift, shift), rng.uniform(-shift, shift)
        ca, sa = math.cos(ang), math.sin(ang)
        for a in isl:
            x, y = (a.co.x - c.x) * s, (a.co.y - c.y) * s
            a.co.x = c.x + ca * x - sa * y + dx
            a.co.y = c.y + sa * x + ca * y + dy


# ----------------------------------------------------------------------------- neon stroke font
# Single-stroke letters on a cap-height-1 grid (x, y). Each letter: list of strokes (polylines).

def _arc(cx, cy, rx, ry, a0, a1, n=10):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


NEON = {
    "O": ([_arc(0.32, 0.5, 0.32, 0.5, 90, 450, 24)], 0.64),
    "P": ([[(0, 0), (0, 1)] + _arc(0.28, 0.75, 0.25, 0.25, 90, -90, 10)[0:] + [(0, 0.5)]], 0.55),
    "E": ([[(0.52, 1), (0, 1), (0, 0), (0.52, 0)], [(0, 0.52), (0.42, 0.52)]], 0.55),
    "N": ([[(0, 0), (0, 1), (0.58, 0), (0.58, 1)]], 0.58),
    "B": ([[(0, 0.52), (0.28, 0.52)] + _arc(0.28, 0.76, 0.22, 0.24, -90, 90, 8)[1:] + [(0, 1), (0, 0), (0.3, 0)]
           + _arc(0.3, 0.26, 0.25, 0.26, -90, 90, 8)[1:] + [(0.26, 0.52)]], 0.56),
    "A": ([[(0, 0), (0.3, 1), (0.6, 0)], [(0.12, 0.38), (0.48, 0.38)]], 0.6),
    "I": ([[(0, 0), (0, 1)]], 0.0),
    "T": ([[(0, 1), (0.6, 1)], [(0.3, 1), (0.3, 0)]], 0.6),
    "C": ([_arc(0.34, 0.5, 0.34, 0.5, 45, 315, 18)], 0.6),
    "L": ([[(0, 1), (0, 0), (0.48, 0)]], 0.48),
    "D": ([[(0, 0), (0, 1), (0.22, 1)] + _arc(0.22, 0.5, 0.34, 0.5, 90, -90, 14)[1:] + [(0, 0)]], 0.56),
    "R": ([[(0, 0), (0, 1)] + _arc(0.28, 0.75, 0.25, 0.25, 90, -90, 10) + [(0, 0.5)], [(0.22, 0.5), (0.55, 0)]], 0.55),
    "S": ([_arc(0.28, 0.75, 0.27, 0.25, 20, 270, 12) + _arc(0.28, 0.25, 0.28, 0.25, 90, -160, 12)[1:]], 0.56),
    "H": ([[(0, 0), (0, 1)], [(0.56, 0), (0.56, 1)], [(0, 0.52), (0.56, 0.52)]], 0.56),
    "K": ([[(0, 0), (0, 1)], [(0.52, 1), (0.02, 0.42)], [(0.16, 0.56), (0.55, 0)]], 0.55),
    "Y": ([[(0, 1), (0.3, 0.5), (0.6, 1)], [(0.3, 0.5), (0.3, 0)]], 0.6),
    "W": ([[(0, 1), (0.18, 0), (0.38, 0.75), (0.58, 0), (0.76, 1)]], 0.76),
    "M": ([[(0, 0), (0, 1), (0.33, 0.35), (0.66, 1), (0.66, 0)]], 0.66),
    "U": ([[(0, 1), (0, 0.3)] + _arc(0.28, 0.3, 0.28, 0.3, 180, 360, 10)[1:] + [(0.56, 1)]], 0.56),
    "V": ([[(0, 1), (0.3, 0), (0.6, 1)]], 0.6),
    "G": ([_arc(0.34, 0.5, 0.34, 0.5, 40, 340, 18) + [(0.68, 0.42), (0.4, 0.42)]], 0.66),
    "F": ([[(0.52, 1), (0, 1), (0, 0)], [(0, 0.52), (0.42, 0.52)]], 0.52),
    " ": ([], 0.35),
    "-": ([[(0.05, 0.5), (0.35, 0.5)]], 0.4),
}


def round_corners(pts, r):
    """Replace sharp interior corners of a polyline by small arcs (glass-bender style)."""
    if len(pts) < 3 or r <= 0:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = Vector(pts[i - 1]), Vector(pts[i]), Vector(pts[i + 1])
        a, b = (p0 - p1), (p2 - p1)
        la, lb = a.length, b.length
        if la < 1e-6 or lb < 1e-6:
            continue
        cosang = a.normalized().dot(b.normalized())
        if cosang < -0.97:          # nearly straight: keep
            out.append(tuple(p1)); continue
        d = min(r, 0.45 * la, 0.45 * lb)
        q0 = p1 + a.normalized() * d
        q2 = p1 + b.normalized() * d
        for k in range(5):
            t = k / 4
            q = (1 - t) ** 2 * q0 + 2 * (1 - t) * t * p1 + t * t * q2
            out.append(tuple(q))
    out.append(pts[-1])
    return out


def neon_strokes(text, height, tracking=0.22, corner=0.06):
    """Return (list of 2D polylines scaled to cap height, total width), centred on x=0."""
    strokes = []
    x = 0.0
    for ch in text.upper():
        if ch not in NEON:
            x += 0.4 * height
            continue
        sl, w = NEON[ch]
        for s in sl:
            pts = [(x + px * height, py * height) for px, py in s]
            strokes.append(round_corners(pts, corner * height))
        x += (w + tracking) * height
    total = x - tracking * height
    return [[(px - total / 2, py) for px, py in s] for s in strokes], total


def rounded_rect(w, h, r, n=6):
    pts = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


# ----------------------------------------------------------------------------- 2D clipping

def clip_band(poly, lo, hi, axis=1):
    """Sutherland-Hodgman clip of a 2D polygon to lo <= p[axis] <= hi."""
    def clip(pl, keep, inter):
        out = []
        n = len(pl)
        for i in range(n):
            a, b = pl[i], pl[(i + 1) % n]
            ka, kb = keep(a), keep(b)
            if ka:
                out.append(a)
            if ka != kb:
                out.append(inter(a, b))
        return out

    def mk(level):
        def inter(a, b):
            t = (level - a[axis]) / (b[axis] - a[axis])
            return tuple(a[k] + t * (b[k] - a[k]) for k in range(len(a)))
        return inter
    p = clip(poly, lambda q: q[axis] >= lo, mk(lo))
    if len(p) < 3:
        return []
    p = clip(p, lambda q: q[axis] <= hi, mk(hi))
    return p if len(p) >= 3 else []


def blob(cx, cy, r, rng, n=18, rough=0.35, aspect=1.0):
    pts = []
    ph = [rng.uniform(0, 6.28) for _ in range(4)]
    for k in range(n):
        a = 2 * math.pi * k / n
        rr = r * (1 + rough * (0.5 * math.sin(2 * a + ph[0]) + 0.3 * math.sin(3 * a + ph[1])
                               + 0.2 * math.sin(5 * a + ph[2])) + rng.uniform(-0.12, 0.12) * r)
        pts.append((cx + rr * math.cos(a) * aspect, cy + rr * math.sin(a)))
    return pts


# ----------------------------------------------------------------------------- materials

def mat(name, color=(.5, .5, .5), rough=.6, metal=0.0):
    return common.get_material(name, color=color, roughness=rough, metallic=metal)


def _nodes(m):
    return m.node_tree.nodes, m.node_tree.links


def emis(name, color, strength, surface=None, facing=False):
    """common.emissive_material + optional real surface underneath (so it reads by day / when off).
    surface: dict(base=(r,g,b), rough=, transmission=, alpha=) ; facing: brighter core, softer rim."""
    m = common.emissive_material(name, color=color, strength=strength)
    if m.get("shop_built"):
        return m
    nt = m.node_tree
    nodes, links = nt.nodes, nt.links
    em = next(n for n in nodes if n.type == "EMISSION")
    out = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
    mul = next(n for n in nodes if n.type == "MATH")
    if facing:
        lw = nodes.new("ShaderNodeLayerWeight"); lw.location = (-200, -350)
        lw.inputs["Blend"].default_value = 0.35
        inv = nodes.new("ShaderNodeMapRange"); inv.location = (0, -350)
        links.new(lw.outputs["Facing"], inv.inputs["Value"])
        inv.inputs["From Min"].default_value = 0.0
        inv.inputs["From Max"].default_value = 1.0
        inv.inputs["To Min"].default_value = 1.6
        inv.inputs["To Max"].default_value = 0.35
        mul2 = nodes.new("ShaderNodeMath"); mul2.operation = "MULTIPLY"; mul2.location = (150, -250)
        links.new(mul.outputs[0], mul2.inputs[0])
        links.new(inv.outputs["Result"], mul2.inputs[1])
        links.new(mul2.outputs[0], em.inputs["Strength"])
    if surface:
        b = nodes.new("ShaderNodeBsdfPrincipled"); b.location = (150, 300)
        b.inputs["Base Color"].default_value = (*surface.get("base", (0.8, 0.8, 0.8)), 1)
        b.inputs["Roughness"].default_value = surface.get("rough", 0.3)
        if "transmission" in surface:
            b.inputs["Transmission Weight"].default_value = surface["transmission"]
        if "ior" in surface:
            b.inputs["IOR"].default_value = surface["ior"]
        add = nodes.new("ShaderNodeAddShader"); add.location = (320, 100)
        links.new(b.outputs[0], add.inputs[0])
        links.new(em.outputs[0], add.inputs[1])
        out.location = (520, 100)
        links.new(add.outputs[0], out.inputs["Surface"])
    m["shop_built"] = True
    return m


def derived(base, new_name, tint=(1, 1, 1), sat=None, bright=1.0):
    """Copy of a (library or placeholder) material with its Base Color multiplied by tint."""
    m = bpy.data.materials.get(new_name)
    if m is not None:
        return m
    m = base.copy()
    m.name = new_name
    if "placeholder" in m:
        del m["placeholder"]
    nt = m.node_tree
    b = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if b is None:
        return m
    sock = b.inputs["Base Color"]
    src = sock.links[0].from_socket if sock.is_linked else None
    hsv = nt.nodes.new("ShaderNodeHueSaturation"); hsv.location = (b.location.x - 400, b.location.y - 300)
    hsv.inputs["Saturation"].default_value = 1.0 if sat is None else sat
    hsv.inputs["Value"].default_value = bright
    mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.blend_type = "MULTIPLY"
    mix.location = (b.location.x - 200, b.location.y - 300)
    mix.inputs["Factor"].default_value = 1.0
    if src is not None:
        nt.links.new(src, hsv.inputs["Color"])
    else:
        hsv.inputs["Color"].default_value = tuple(sock.default_value)
    nt.links.new(hsv.outputs["Color"], mix.inputs[6])
    mix.inputs[7].default_value = (*tint, 1.0)
    nt.links.new(mix.outputs[2], sock)
    m.diffuse_color = (*[c * t for c, t in zip(m.diffuse_color[:3], tint)], 1)
    return m


class NB:
    """Tiny node builder for the shop's own procedural materials."""
    def __init__(self, m):
        self.nt = m.node_tree
        self.n = self.nt.nodes
        self.l = self.nt.links
        for x in list(self.n):
            self.n.remove(x)
        self.out = self.n.new("ShaderNodeOutputMaterial")
        self.bsdf = self.n.new("ShaderNodeBsdfPrincipled")
        self.l.new(self.bsdf.outputs[0], self.out.inputs["Surface"])

    def node(self, t, **kw):
        x = self.n.new(t)
        for k, v in kw.items():
            setattr(x, k, v)
        return x

    def link(self, a, b):
        self.l.new(a, b)

    def val(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.l.new(v, sock)
        else:
            sock.default_value = v

    def math(self, op, a, b=0.0, clamp=False):
        x = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.val(x.inputs[0], a); self.val(x.inputs[1], b)
        return x.outputs[0]

    def maprange(self, v, a, b, c=0.0, d=1.0):
        x = self.node("ShaderNodeMapRange")
        self.val(x.inputs["Value"], v)
        x.inputs["From Min"].default_value = a; x.inputs["From Max"].default_value = b
        x.inputs["To Min"].default_value = c; x.inputs["To Max"].default_value = d
        return x.outputs["Result"]

    def noise(self, vec, scale, detail=4.0, rough=0.6, dim="3D"):
        x = self.node("ShaderNodeTexNoise")
        try:
            x.noise_dimensions = dim
        except Exception:
            pass
        if vec is not None:
            self.val(x.inputs["Vector"], vec)
        x.inputs["Scale"].default_value = scale
        x.inputs["Detail"].default_value = detail
        x.inputs["Roughness"].default_value = rough
        return x.outputs["Fac"]

    def mixc(self, f, a, b):
        x = self.node("ShaderNodeMix", data_type="RGBA")
        self.val(x.inputs["Factor"], f)
        self.val(x.inputs[6], a if not isinstance(a, tuple) else (*a[:3], 1.0))
        self.val(x.inputs[7], b if not isinstance(b, tuple) else (*b[:3], 1.0))
        return x.outputs[2]

    def coord(self, kind="Object"):
        if not hasattr(self, "_tc"):
            self._tc = self.node("ShaderNodeTexCoord")
        return self._tc.outputs[kind]

    def objcolor(self):
        if not hasattr(self, "_oi"):
            self._oi = self.node("ShaderNodeObjectInfo")
        return self._oi.outputs["Color"]

    def sepxyz(self, v):
        x = self.node("ShaderNodeSeparateXYZ")
        self.val(x.inputs[0], v)
        return x.outputs

    def bump(self, h, dist=0.001, strength=0.5):
        x = self.node("ShaderNodeBump")
        self.val(x.inputs["Height"], h)
        x.inputs["Distance"].default_value = dist
        x.inputs["Strength"].default_value = strength
        self.l.new(x.outputs["Normal"], self.bsdf.inputs["Normal"])


def own_material(name, builder):
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = bpy.data.materials.new(name)
    b = NB(m)
    builder(b)
    try:
        m.surface_render_method = "DITHERED"
    except Exception:
        pass
    return m


# ----------------------------------------------------------------------------- lights

def area_light(name, loc, direction, size, size_y=None, energy=10.0, color=(1, 0.8, 0.6), shape="RECTANGLE",
               coll=None, spread=180.0, up=(0, 0, 1)):
    ld = bpy.data.lights.new(name, "AREA")
    ld.shape = shape
    ld.size = size
    if size_y is not None:
        ld.size_y = size_y
    ld.energy = energy
    ld.color = color
    try:
        ld.spread = math.radians(spread)
    except Exception:
        pass
    o = bpy.data.objects.new(name, ld)
    o.location = loc
    o.visible_camera = False   # stand-in emitter: the visible glow comes from the emissive geometry
    d = Vector(direction).normalized()
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = (-d).to_track_quat("Z", "Y")
    common.link_obj(o, coll)
    return o


def spot_light(name, loc, direction, energy, color, size_deg=90, blend=0.5, radius=0.03, coll=None):
    ld = bpy.data.lights.new(name, "SPOT")
    ld.energy = energy
    ld.color = color
    ld.spot_size = math.radians(size_deg)
    ld.spot_blend = blend
    ld.shadow_soft_size = radius
    o = bpy.data.objects.new(name, ld)
    o.location = loc
    o.visible_camera = False   # stand-in emitter: the visible glow comes from the emissive geometry
    d = Vector(direction).normalized()
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = (-d).to_track_quat("Z", "Y")
    common.link_obj(o, coll)
    return o


def catenary(p0, p1, sag, n=16):
    p0, p1 = Vector(p0), Vector(p1)
    pts = []
    for i in range(n + 1):
        t = i / n
        p = p0.lerp(p1, t)
        p.z -= sag * 4 * t * (1 - t)
        pts.append(p)
    return pts
