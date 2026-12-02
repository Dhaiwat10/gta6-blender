"""Generic helpers for build_viaduct.py (mesh builders, booleans, text, materials overlay).
Belongs to the viaduct asset only. Blender 5.3, headless."""
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector, noise

import common

# =============================================================================== mesh basics


def new_bm():
    return bmesh.new()


def bm_to_obj(bm, name, coll, mats=(), smooth_angle=None, recalc=True, loc=(0, 0, 0), rot_z=0.0):
    """bmesh -> new mesh object. smooth_angle (deg): smooth shading with sharp edges above it."""
    if recalc:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    if smooth_angle is not None:
        set_smooth(me, smooth_angle)
    obj = bpy.data.objects.new(name, me)
    obj.location = loc
    obj.rotation_euler = (0, 0, rot_z)
    common.link_obj(obj, coll)
    return obj


def set_smooth(me, angle_deg):
    try:
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(angle_deg))
    except Exception as e:  # pragma: no cover
        print("[viaduct] smooth failed", e)


def loops_to_bm(bm, loops, closed=True, cap_start=False, cap_end=False, mat=0):
    """Bridge consecutive point loops (equal length) with quads; optional n-gon caps."""
    vs = [[bm.verts.new(tuple(p)) for p in loop] for loop in loops]
    n = len(loops[0])
    faces = []
    for i in range(len(vs) - 1):
        a, b = vs[i], vs[i + 1]
        for j in range(n if closed else n - 1):
            j2 = (j + 1) % n
            try:
                f = bm.faces.new((a[j], a[j2], b[j2], b[j]))
                f.material_index = mat
                faces.append(f)
            except ValueError:
                pass
    for flag, ring in ((cap_start, vs[0]), (cap_end, vs[-1])):
        if flag:
            try:
                f = bm.faces.new(ring)
                f.material_index = mat
                faces.append(f)
            except ValueError:
                pass
    return vs, faces


def box_bm(bm, center, size, mat=0, matrix=None):
    """Axis box (optionally transformed by matrix about its centre)."""
    cx, cy, cz = center
    sx, sy, sz = (s * 0.5 for s in size)
    pts = [Vector((x, y, z)) for z in (-sz, sz) for y in (-sy, sy) for x in (-sx, sx)]
    M = matrix or Matrix.Identity(4)
    vs = [bm.verts.new(M @ p + Vector((cx, cy, cz))) for p in pts]
    idx = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    out = []
    for f in idx:
        try:
            face = bm.faces.new([vs[i] for i in f])
            face.material_index = mat
            out.append(face)
        except ValueError:
            pass
    return vs


def cyl_bm(bm, p0, p1, r0, r1=None, seg=8, mat=0, cap=True):
    r1 = r0 if r1 is None else r1
    p0, p1 = Vector(p0), Vector(p1)
    d = (p1 - p0)
    if d.length < 1e-6:
        return
    t = d.normalized()
    a = t.orthogonal().normalized()
    b = t.cross(a)
    loops = []
    for p, r in ((p0, r0), (p1, r1)):
        loops.append([p + (a * math.cos(2 * math.pi * k / seg) + b * math.sin(2 * math.pi * k / seg)) * r for k in range(seg)])
    loops_to_bm(bm, loops, True, cap, cap, mat)


def frames_along(path, up=Vector((0, 0, 1))):
    """Parallel-transport frames (T, N, B) along a polyline; N starts as `up` projected."""
    P = [Vector(p) for p in path]
    n = len(P)
    T = []
    for i in range(n):
        if i == 0:
            t = P[1] - P[0]
        elif i == n - 1:
            t = P[-1] - P[-2]
        else:
            t = (P[i + 1] - P[i]).normalized() + (P[i] - P[i - 1]).normalized()
        T.append(t.normalized() if t.length > 1e-9 else Vector((1, 0, 0)))
    N0 = Vector(up) - T[0] * Vector(up).dot(T[0])
    if N0.length < 1e-6:
        N0 = T[0].orthogonal()
    N = [N0.normalized()]
    for i in range(1, n):
        q = T[i - 1].rotation_difference(T[i])
        N.append((q @ N[-1]).normalized())
    return P, T, N, [T[i].cross(N[i]) for i in range(n)]


def sweep_bm(bm, path, profile, up=Vector((0, 0, 1)), cap=True, mat=0, closed_profile=True, scale=None):
    """Sweep 2D profile [(a,b)] along path: point = p + B*a + N*b (N follows `up`)."""
    P, T, N, B = frames_along(path, up)
    loops = []
    for i in range(len(P)):
        s = scale[i] if scale else 1.0
        loops.append([P[i] + B[i] * (a * s) + N[i] * (b * s) for a, b in profile])
    return loops_to_bm(bm, loops, closed_profile, cap, cap, mat)


def circle_profile(r, seg=6):
    return [(r * math.cos(2 * math.pi * k / seg), r * math.sin(2 * math.pi * k / seg)) for k in range(seg)]


def displace_bm(bm, fn):
    """Move each vertex along its normal by fn(co, normal) metres."""
    bm.normal_update()
    moves = [(v, fn(v.co.copy(), v.normal.copy())) for v in bm.verts]
    for v, d in moves:
        if d:
            v.co += v.normal * d


def fbm(p, octaves=3, scale=1.0, seed=0.0):
    """Perlin fbm in [-1,1]-ish."""
    q = Vector(p) * scale + Vector((seed * 17.31, seed * 7.77, seed * 3.13))
    return _fbm(q, octaves)


def _fbm(q, octaves):
    s, a, f = 0.0, 1.0, 1.0
    norm = 0.0
    for _ in range(octaves):
        s += a * noise.noise(q * f)
        norm += a
        a *= 0.5
        f *= 2.03
    return s / norm


def tri_count(objs):
    """(unique, rendered) triangle counts for mesh objects."""
    dg = bpy.context.evaluated_depsgraph_get()
    seen, uniq, rend = set(), 0, 0
    for o in objs:
        if o.type != 'MESH':
            continue
        ev = o.evaluated_get(dg)
        me = ev.data
        me.calc_loop_triangles()
        n = len(me.loop_triangles)
        rend += n
        if o.data.name not in seen:
            seen.add(o.data.name)
            uniq += n
    return uniq, rend


# =============================================================================== booleans / spalls

_tmp_i = [0]


def jagged_rock_bm(bm, center, frame, size, rng, jitter=0.28, subdiv=1, mat=0):
    """Irregular faceted blob (spall cutter or rubble). frame = Matrix3 (columns t, b, n)."""
    tmp = bmesh.new()
    bmesh.ops.create_icosphere(tmp, subdivisions=subdiv, radius=1.0)
    for v in tmp.verts:
        v.co *= 1.0 + rng.uniform(-jitter, jitter)
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
        v.co = frame @ v.co + Vector(center)
    me = bpy.data.meshes.new("tmp")
    tmp.to_mesh(me)
    tmp.free()
    off = len(bm.verts)
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)
    if mat:
        bm.faces.ensure_lookup_table()
        bm.verts.ensure_lookup_table()
    return off


def cutter_object(name, build_fn):
    bm = bmesh.new()
    build_fn(bm)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    return ob


def _volume(me):
    bm = bmesh.new()
    bm.from_mesh(me)
    v = bm.calc_volume(signed=False)
    bm.free()
    return v


BOOL_LOG = {'ok': 0, 'retried': 0, 'skipped': 0}


def apply_boolean(obj, cutter_objs, op='DIFFERENCE', check=True):
    """Boolean obj against a temporary collection of cutters; bakes result into obj.data.
    check=True: the result volume must stay within 80..100.2 % of the original (spalls only remove
    a little), otherwise it retries with self-intersection handling and finally skips the cut."""
    if not cutter_objs:
        return obj
    _tmp_i[0] += 1
    coll = bpy.data.collections.new(f"TMP_CUT_{_tmp_i[0]}")
    bpy.context.scene.collection.children.link(coll)
    for c in cutter_objs:
        coll.objects.link(c)
    obj_was_linked = obj.name in bpy.context.scene.objects
    if not obj_was_linked:
        bpy.context.scene.collection.objects.link(obj)
    v0 = _volume(obj.data) if check else 0.0
    result = None
    for attempt, (use_self, hole) in enumerate(((False, True), (True, False), (True, True))):
        mod = obj.modifiers.new("cut", 'BOOLEAN')
        mod.operation = op
        mod.operand_type = 'COLLECTION'
        mod.collection = coll
        mod.solver = 'EXACT'
        mod.use_self = use_self
        mod.use_hole_tolerant = hole
        try:
            mod.material_mode = 'INDEX'
        except Exception:
            pass
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
        obj.modifiers.remove(mod)
        if not check:
            result = me
            break
        v1 = _volume(me)
        lo, hi = check if isinstance(check, tuple) else (0.8, 1.002)
        if lo * v0 < v1 <= hi * v0 and len(me.polygons) > 0:
            result = me
            BOOL_LOG['ok' if attempt == 0 else 'retried'] += 1
            break
        print(f"[viaduct] boolean on {obj.name} attempt {attempt}: volume {v0:.3f} -> {v1:.3f}, retrying")
        bpy.data.meshes.remove(me)
    if result is None:
        BOOL_LOG['skipped'] += 1
        print(f"[viaduct] boolean on {obj.name} skipped")
    else:
        old = obj.data
        result.name = old.name
        obj.data = result
        if old.users == 0:
            bpy.data.meshes.remove(old)
    if not obj_was_linked:
        bpy.context.scene.collection.objects.unlink(obj)
    for c in cutter_objs:
        m = c.data
        bpy.data.objects.remove(c)
        if m and m.users == 0:
            bpy.data.meshes.remove(m)
    bpy.data.collections.remove(coll)
    return obj


def edge_frame(t, n):
    """Matrix3 with columns (t, b, n) from tangent t and outward normal n."""
    t = Vector(t).normalized()
    n = Vector(n)
    n = (n - t * n.dot(t)).normalized()
    b = n.cross(t)
    return Matrix((t, b, n)).transposed()


class Spaller:
    """Collects spall cutters (jagged blobs) and rebar for one mesh."""

    def __init__(self, rng):
        self.rng = rng
        self.cut_bms = []
        self.rebar = []          # list of polylines (list of Vector), radius

    def spall(self, p, t, n, length, width, depth, rebar_cover=None, rebar_count=1, rebar_dir=None):
        """Spall centred on surface/arris point p, tangent t, outward normal n (bisector at arrises).
        depth = removal depth along n. Optional rebar parallel to t at rebar_cover below p."""
        rng = self.rng
        F = edge_frame(t, n)
        c_depth = max(depth * 2.2, 0.06)
        center = Vector(p) + F.col[2] * (c_depth - depth)
        cb = bmesh.new()
        jagged_rock_bm(cb, center, F, (length * 0.5, width * 0.5, c_depth), rng, jitter=0.3)
        self.cut_bms.append(cb)
        if rebar_cover is not None and rebar_cover < depth:
            tt = F.col[0]
            bb = F.col[1]
            nn = F.col[2]
            for k in range(rebar_count):
                if rebar_dir == 'cross':
                    tt, bb = bb, tt
                off = (k - (rebar_count - 1) * 0.5) * 0.16
                base = Vector(p) - nn * rebar_cover + bb * off
                L = length * rng.uniform(0.75, 1.1)
                pts = [base + tt * (L * (s - 0.5)) + nn * (rng.uniform(-0.006, 0.01) if 0 < s < 1 else -0.01)
                       for s in (0.0, 0.33, 0.66, 1.0)]
                self.rebar.append((pts, rng.uniform(0.0075, 0.0105)))

    def has_cuts(self):
        return len(self.cut_bms) > 0

    def cutters(self, name="TMP_spall"):
        out = []
        for cb in self.cut_bms:
            me = bpy.data.meshes.new(name)
            cb.to_mesh(me)
            cb.free()
            out.append(bpy.data.objects.new(name, me))
        self.cut_bms = []
        return out

    def rebar_into(self, bm, mat_index):
        for pts, r in self.rebar:
            sweep_bm(bm, pts, circle_profile(r, 6), up=Vector((0, 0, 1)) if abs((pts[-1] - pts[0]).normalized().z) < 0.9 else Vector((1, 0, 0)), cap=True, mat=mat_index)
        self.rebar = []


def apply_spalls(obj, spaller, rust_mat):
    """Boolean the collected spalls out of obj, then append rebar (rust material slot)."""
    if spaller.has_cuts():
        apply_boolean(obj, spaller.cutters())
    if spaller.rebar:
        me = obj.data
        if rust_mat.name not in [m.name for m in me.materials if m]:
            me.materials.append(rust_mat)
        idx = [m.name if m else None for m in me.materials].index(rust_mat.name)
        bm = bmesh.new()
        bm.from_mesh(me)
        spaller.rebar_into(bm, idx)
        bm.to_mesh(me)
        bm.free()
    return obj


def append_bm_to_obj(obj, build_fn):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    build_fn(bm)
    bm.to_mesh(obj.data)
    bm.free()


def mat_index(obj, mat):
    me = obj.data
    names = [m.name if m else None for m in me.materials]
    if mat.name not in names:
        me.materials.append(mat)
        names.append(mat.name)
    return names.index(mat.name)


# =============================================================================== text

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf",
    "/System/Library/Fonts/MarkerFelt.ttc",
    "/System/Library/Fonts/Supplemental/Chalkduster.ttf",
]


def load_font(prefer=None):
    for p in ([prefer] if prefer else []) + FONT_CANDIDATES:
        try:
            f = bpy.data.fonts.load(p, check_existing=True)
            return f
        except Exception:
            continue
    return None


def text_bm(body, size, extrude, font=None, rng=None, jitter_rot=4.0, jitter_off=0.012, align='CENTER', spacing=1.0):
    """Text -> bmesh (in XY, facing +Z, centred). Each letter gets a small random rotation/offset
    for a hand-lettered look. Returns (bm, width, height)."""
    cu = bpy.data.curves.new("TMP_text", 'FONT')
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = align
    cu.align_y = 'CENTER'
    cu.space_character = spacing
    if font:
        cu.font = font
    ob = bpy.data.objects.new("TMP_text", cu)
    bpy.context.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    bm = bmesh.new()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)
    if rng is not None and len(bm.verts):
        # islands -> letters (merge islands whose x ranges overlap: i-dots, holes)
        bm.verts.ensure_lookup_table()
        parent = list(range(len(bm.verts)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for e in bm.edges:
            a, b = find(e.verts[0].index), find(e.verts[1].index)
            if a != b:
                parent[a] = b
        isl = {}
        for v in bm.verts:
            isl.setdefault(find(v.index), []).append(v)
        groups = []
        for vs in sorted(isl.values(), key=lambda vs: min(v.co.x for v in vs)):
            x0, x1 = min(v.co.x for v in vs), max(v.co.x for v in vs)
            for g in groups:
                if min(x1, g[1]) - max(x0, g[0]) > 0.4 * min(x1 - x0, g[1] - g[0]):
                    g[0], g[1] = min(x0, g[0]), max(x1, g[1])
                    g[2].extend(vs)
                    break
            else:
                groups.append([x0, x1, list(vs)])
        for x0, x1, vs in groups:
            c = sum((v.co for v in vs), Vector()) / len(vs)
            R = Matrix.Rotation(math.radians(rng.uniform(-jitter_rot, jitter_rot)), 3, 'Z')
            s = rng.uniform(0.95, 1.06)
            off = Vector((rng.uniform(-0.3, 0.3) * jitter_off, rng.uniform(-1, 1) * jitter_off, 0))
            for v in vs:
                v.co = c + (R @ (v.co - c)) * s + off
    xs = [v.co.x for v in bm.verts] or [0]
    ys = [v.co.y for v in bm.verts] or [0]
    return bm, max(xs) - min(xs), max(ys) - min(ys)


def merge_bm(dst, src, matrix=None, mat=0):
    me = bpy.data.meshes.new("tmp_merge")
    if matrix is not None:
        src.transform(matrix)
    for f in src.faces:
        f.material_index = mat
    src.to_mesh(me)
    src.free()
    dst.from_mesh(me)
    bpy.data.meshes.remove(me)


# =============================================================================== material node builder


class NB:
    def __init__(self, nt, x0=-1600):
        self.nt = nt
        self.x = x0
        self.y = 600

    def node(self, t, **kw):
        n = self.nt.nodes.new(t)
        n.location = (self.x, self.y)
        self.y -= 160
        if self.y < -1400:
            self.y = 600
            self.x += 200
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def set(self, sock, v):
        if v is None:
            return
        if isinstance(v, bpy.types.NodeSocket):
            self.nt.links.new(v, sock)
        else:
            if sock.type == 'RGBA' and not hasattr(v, '__len__'):
                v = (v, v, v, 1.0)
            elif sock.type == 'RGBA' and len(v) == 3:
                v = (*v, 1.0)
            elif sock.type == 'VECTOR' and not hasattr(v, '__len__'):
                v = (v, v, v)
            sock.default_value = v

    def math(self, op, a, b=None, c=None, clamp=False):
        n = self.node('ShaderNodeMath', operation=op, use_clamp=clamp)
        self.set(n.inputs[0], a)
        if b is not None:
            self.set(n.inputs[1], b)
        if c is not None:
            self.set(n.inputs[2], c)
        return n.outputs[0]

    def add(self, a, b, clamp=False):
        return self.math('ADD', a, b, clamp=clamp)

    def mul(self, a, b, clamp=False):
        return self.math('MULTIPLY', a, b, clamp=clamp)

    def sub(self, a, b):
        return self.math('SUBTRACT', a, b)

    def vmath(self, op, a, b=None, scale=None):
        n = self.node('ShaderNodeVectorMath', operation=op)
        self.set(n.inputs[0], a)
        if b is not None:
            self.set(n.inputs[1], b)
        if scale is not None:
            self.set(n.inputs['Scale'], scale)
        return n.outputs[0] if op not in ('DOT_PRODUCT', 'LENGTH', 'DISTANCE') else n.outputs[1]

    def sep(self, v):
        n = self.node('ShaderNodeSeparateXYZ')
        self.set(n.inputs[0], v)
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def comb(self, x, y, z):
        n = self.node('ShaderNodeCombineXYZ')
        self.set(n.inputs[0], x)
        self.set(n.inputs[1], y)
        self.set(n.inputs[2], z)
        return n.outputs[0]

    def noise(self, vec, scale=1.0, detail=3.0, rough=0.55, distortion=0.0):
        n = self.node('ShaderNodeTexNoise')
        self.set(n.inputs['Vector'], vec)
        self.set(n.inputs['Scale'], scale)
        self.set(n.inputs['Detail'], detail)
        self.set(n.inputs['Roughness'], rough)
        self.set(n.inputs['Distortion'], distortion)
        return n.outputs[0]

    def white(self, w):
        n = self.node('ShaderNodeTexWhiteNoise', noise_dimensions='1D')
        self.set(n.inputs['W'], w)
        return n.outputs['Value']

    def mr(self, v, fmin, fmax, tmin=0.0, tmax=1.0, smooth=True):
        n = self.node('ShaderNodeMapRange', interpolation_type='SMOOTHSTEP' if smooth else 'LINEAR', clamp=True)
        self.set(n.inputs['Value'], v)
        self.set(n.inputs[1], fmin)
        self.set(n.inputs[2], fmax)
        self.set(n.inputs[3], tmin)
        self.set(n.inputs[4], tmax)
        return n.outputs[0]

    def mixc(self, fac, a, b, blend='MIX'):
        n = self.node('ShaderNodeMix', data_type='RGBA', blend_type=blend, clamp_factor=True)
        self.set(n.inputs[0], fac)
        self.set(n.inputs[6], a)
        self.set(n.inputs[7], b)
        return n.outputs[2]

    def mixf(self, fac, a, b):
        n = self.node('ShaderNodeMix', data_type='FLOAT', clamp_factor=True)
        self.set(n.inputs[0], fac)
        self.set(n.inputs[2], a)
        self.set(n.inputs[3], b)
        return n.outputs[0]

    def link(self, a, b):
        self.nt.links.new(a, b)


def _incoming(nt, sock):
    for l in nt.links:
        if l.to_socket == sock:
            return l.from_socket
    return None


def overlay_material(base_name, new_name, base_color=(.5, .5, .5), base_rough=.6, metallic=0.0,
                     concrete=False, guano=0.0, beam_rust=False, rail_rust=False, soffit=False,
                     boardform=False, deck=False, fallback=None):
    """Copy library material M_<base_name> into `new_name` and add asset-specific weathering on top
    (world-space: soffit darkening, rust bleed below beams / rail fixings, guano, board-form marks).
    If the library material is a placeholder, a procedural fallback base is used underneath."""
    m = bpy.data.materials.get(new_name)
    if m is not None:
        return m
    base = common.get_material(base_name, base_color, base_rough, metallic)
    m = base.copy()
    m.name = new_name
    m['base_material'] = base.name
    from_placeholder = bool(base.get('placeholder'))
    if 'placeholder' in m.keys():
        del m['placeholder']
    m['built_on_placeholder'] = from_placeholder
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b = NB(nt)
    geo = b.node('ShaderNodeNewGeometry')
    P, N = geo.outputs['Position'], geo.outputs['Normal']
    px, py, pz = b.sep(P)
    nx, ny, nz = b.sep(N)

    col = _incoming(nt, bsdf.inputs['Base Color']) or tuple(bsdf.inputs['Base Color'].default_value)
    rough = _incoming(nt, bsdf.inputs['Roughness']) or bsdf.inputs['Roughness'].default_value
    nrm = _incoming(nt, bsdf.inputs['Normal'])
    height = None

    if from_placeholder and fallback:
        col, rough, height = fallback(b, P, pz, col, rough)

    vert = b.mr(b.math('ABSOLUTE', nz), 0.55, 0.3)          # 1 on vertical faces
    ay = b.math('ABSOLUTE', b.sub(py, 30.0))                 # distance from viaduct centreline

    if concrete:
        # broad tonal variation per pour so neighbouring spans differ in world space
        big = b.noise(P, 0.06, 2.0, 0.5)
        col = b.mixc(b.mr(big, 0.35, 0.65, 0.0, 0.35), col, b.mixc(1.0, col, (0.72, 0.70, 0.64), 'MULTIPLY'))
    if deck:
        # deck top: fish/bait/oil stains, hairline cracks, foot-worn paler middle, tar-sealed patches
        top = b.mul(b.mr(nz, 0.8, 0.95), b.mr(pz, 5.0, 5.15))
        st = b.mr(b.noise(P, 0.9, 4.0, 0.6), 0.58, 0.7)
        st2 = b.mr(b.noise(b.add(P, 9.0), 3.5, 3.0, 0.6), 0.64, 0.72)
        col = b.mixc(b.mul(top, b.math('MAXIMUM', b.mul(st, 0.55), b.mul(st2, 0.4))), col,
                     b.mixc(1.0, col, (0.5, 0.46, 0.4), 'MULTIPLY'))
        crn = b.noise(b.comb(px, b.mul(py, 1.3), 0.0), 0.45, 2.0, 0.5, 0.2)
        crk = b.mr(b.math('ABSOLUTE', b.sub(crn, 0.5)), 0.007, 0.0)
        crk = b.mul(crk, b.mr(b.noise(b.add(P, 77.0), 0.3, 2.0), 0.45, 0.6))
        col = b.mixc(b.mul(top, b.mul(crk, 0.45)), col, (0.08, 0.075, 0.07))
        wear = b.mul(top, b.mul(b.mr(ay, 1.6, 0.3), b.mr(b.noise(P, 0.25, 2.0), 0.3, 0.7)))
        col = b.mixc(b.mul(wear, 0.35), col, b.mixc(1.0, col, (1.25, 1.22, 1.15), 'MULTIPLY'))
        tar = b.mul(top, b.mr(b.noise(b.add(P, 31.0), 0.45, 2.0, 0.4), 0.69, 0.71))
        col = b.mixc(b.mul(tar, 0.85), col, (0.05, 0.05, 0.05))
        rough = b.mixf(b.mul(tar, 0.8), rough, 0.55)
        hcr = b.mul(top, crk)
        height = hcr if height is None else b.sub(height, b.mul(hcr, 0.5))
    if soffit:
        s = b.mr(b.math('MULTIPLY', nz, -1.0), 0.3, 0.85)
        s = b.mul(s, b.mr(pz, 5.3, 4.9))     # all downward faces below the deck top
        dark = b.mixc(1.0, col, (0.50, 0.53, 0.49), 'MULTIPLY')
        col = b.mixc(b.mul(s, 0.85), col, dark)
        # white lime / calcite runs along soffit cracks
        cr = b.noise(b.comb(b.mul(px, 0.35), b.mul(py, 2.2), b.mul(pz, 0.35)), 1.0, 1.0, 0.4, 0.0)
        line = b.mr(b.math('ABSOLUTE', b.sub(cr, 0.5)), 0.006, 0.0)
        soft = b.mr(b.math('ABSOLUTE', b.sub(cr, 0.5)), 0.05, 0.0)
        patch = b.mr(b.noise(P, 0.35, 2.0), 0.55, 0.66)
        col = b.mixc(b.mul(b.mul(soft, patch), b.mul(s, 0.25)), col, (0.5, 0.49, 0.45))
        col = b.mixc(b.mul(b.mul(line, patch), b.mul(s, 0.45)), col, (0.58, 0.57, 0.52))
        rough = b.add(rough, b.mul(s, 0.05), clamp=True)
    if beam_rust:
        # steel I-beams every 1.6 m from x=-9.2 sit on the coping at z~4.65: rust runs down the faces
        u = b.math('DIVIDE', b.add(px, 9.2), 1.6)
        idx = b.math('FLOOR', b.add(u, 0.5))
        d = b.mul(b.math('ABSOLUTE', b.sub(u, idx)), 1.6)
        w1 = b.white(idx)
        w2 = b.white(b.add(idx, 13.7))
        width = b.add(0.025, b.mul(w1, 0.07))
        hprof = b.mr(b.math('DIVIDE', d, width), 1.0, 0.0)
        fine = b.mr(b.noise(b.comb(b.mul(px, 14.0), b.mul(py, 14.0), b.mul(pz, 0.9)), 1.0, 4.0, 0.6), 0.4, 0.66)
        L = b.add(0.35, b.mul(w2, 1.3))
        fv = b.mul(b.mr(pz, b.sub(4.66, L), 4.62), b.mr(pz, 4.75, 4.68))
        side = b.mul(b.mr(ay, 2.15, 2.28), vert)
        r = b.mul(b.mul(hprof, fine), b.mul(fv, side))
        r = b.mul(r, b.add(0.35, b.mul(w2, 0.65)))
        rcol = b.mixc(fine, (0.13, 0.05, 0.02), (0.30, 0.13, 0.05))
        col = b.mixc(b.mul(r, 0.9), col, rcol)
    if rail_rust:
        # railing posts every 16/6 m from x=-10; rail fixings at z 5.68 / 6.12, post bases at 5.2
        u = b.math('DIVIDE', b.add(px, 10.0), 16.0 / 6.0)
        idx = b.math('FLOOR', b.add(u, 0.5))
        d = b.mul(b.math('ABSOLUTE', b.sub(u, idx)), 16.0 / 6.0)
        w1 = b.white(b.add(idx, 3.3))
        hprof = b.mr(d, b.add(0.04, b.mul(w1, 0.06)), 0.0)
        fine = b.mr(b.noise(b.comb(b.mul(px, 12.0), b.mul(py, 12.0), b.mul(pz, 1.0)), 1.0, 3.0, 0.6), 0.32, 0.6)
        f1 = b.mul(b.mr(pz, 5.25, 5.66), b.mr(pz, 5.72, 5.66))
        f2 = b.mul(b.mr(pz, 5.75, 6.10), b.mr(pz, 6.16, 6.10))
        f3 = b.mul(b.mr(pz, b.sub(5.2, b.add(0.2, b.mul(w1, 0.8))), 5.19), b.mr(pz, 5.36, 5.2))
        fz = b.math('MAXIMUM', b.math('MAXIMUM', f1, f2), f3)
        r = b.mul(b.mul(hprof, fine), b.mul(fz, b.mr(ay, 2.55, 2.7)))
        col = b.mixc(b.mul(r, 0.8), col, (0.24, 0.10, 0.04))
    if guano > 0:
        up = b.mr(nz, 0.55, 0.9)
        region = b.mr(b.noise(P, 0.08, 2.0, 0.5), 0.42, 0.62)
        spots = b.mr(b.noise(P, 3.2, 4.0, 0.65), 0.6, 0.68)
        splat = b.mr(b.noise(P, 11.0, 2.0, 0.5), 0.62, 0.7)
        on_deck = b.mul(b.mul(b.mr(pz, 5.1, 5.16), b.mr(pz, 5.3, 5.24)), b.mr(ay, 2.62, 2.5))
        g = b.mul(b.mul(up, b.math('MAXIMUM', spots, splat)), b.sub(1.0, b.mul(on_deck, 0.85)))
        st = b.mr(b.noise(b.comb(b.mul(px, 6.0), b.mul(py, 6.0), b.mul(pz, 0.35)), 1.0, 3.0, 0.6), 0.58, 0.68)
        bands = None
        for H, L in ((2.98, 1.7), (4.65, 2.3), (6.27, 0.8), (5.19, 0.6)):
            f = b.mul(b.mr(pz, H - L, H - 0.02), b.mr(pz, H + 0.03, H))
            bands = f if bands is None else b.math('MAXIMUM', bands, f)
        g = b.math('MAXIMUM', g, b.mul(b.mul(st, bands), vert))
        g = b.mul(b.mul(g, region), guano)
        gcol = b.mixc(b.noise(P, 30.0, 2.0), (0.62, 0.61, 0.56), (0.80, 0.79, 0.74))
        col = b.mixc(g, col, gcol)
        rough = b.mixf(g, rough, 0.92)
    hsum = height
    if boardform:
        # board-formed concrete: 150 mm boards, each a slightly different plane; lift lines every 1.22 m
        zb = b.add(pz, b.mul(b.noise(P, 0.9, 1.0), 0.03))
        bu = b.math('DIVIDE', zb, 0.152)
        bi = b.math('FLOOR', bu)
        bf = b.sub(bu, bi)
        joint = b.mr(b.math('MINIMUM', bf, b.sub(1.0, bf)), 0.07, 0.0)
        plane = b.mul(b.white(bi), 0.5)
        lu = b.math('DIVIDE', b.sub(pz, 0.18), 1.22)
        lf = b.sub(lu, b.math('FLOOR', lu))
        lift = b.mr(b.math('MINIMUM', lf, b.sub(1.0, lf)), 0.022, 0.0)
        h = b.sub(b.sub(plane, joint), b.mul(lift, 1.5))
        h = b.mul(h, vert)
        hsum = h if hsum is None else b.add(hsum, b.mul(h, 0.5))
        col = b.mixc(b.mul(b.mul(lift, vert), 0.55), col, b.mixc(1.0, col, (0.62, 0.6, 0.55), 'MULTIPLY'))
        col = b.mixc(b.mul(b.mul(joint, vert), 0.25), col, b.mixc(1.0, col, (0.8, 0.79, 0.76), 'MULTIPLY'))

    b.set(bsdf.inputs['Base Color'], col)
    b.set(bsdf.inputs['Roughness'], rough)
    if hsum is not None:
        bump = b.node('ShaderNodeBump')
        b.set(bump.inputs['Strength'], 0.35)
        b.set(bump.inputs['Distance'], 0.004)
        b.set(bump.inputs['Height'], hsum)
        if nrm is not None:
            b.link(nrm, bump.inputs['Normal'])
        b.link(bump.outputs['Normal'], bsdf.inputs['Normal'])
    return m


def fallback_concrete(b, P, pz, col, rough):
    """Procedural stand-in when M_Concrete_Old is still a placeholder (no library yet)."""
    n1 = b.noise(P, 1.3, 6.0, 0.6)
    n2 = b.noise(P, 7.0, 4.0, 0.6)
    c = b.mixc(b.mr(n1, 0.35, 0.7), (0.20, 0.195, 0.18), (0.36, 0.35, 0.32))
    c = b.mixc(b.mul(b.mr(n2, 0.55, 0.7), 0.4), c, (0.13, 0.13, 0.12))
    # waterline: wet dark + green algae below ~0.5, salt crust band above
    wet = b.mr(pz, 0.9, 0.15)
    alg = b.mr(pz, 0.45, -0.1)
    c = b.mixc(b.mul(wet, 0.6), c, b.mixc(1.0, c, (0.55, 0.55, 0.52), 'MULTIPLY'))
    c = b.mixc(b.mul(alg, b.mr(n2, 0.3, 0.6)), c, (0.05, 0.07, 0.035))
    salt = b.mul(b.mr(pz, 0.6, 1.0), b.mr(pz, 1.6, 1.0))
    c = b.mixc(b.mul(salt, b.mul(b.mr(n1, 0.4, 0.6), 0.45)), c, (0.55, 0.54, 0.5))
    r = b.mixf(wet, 0.92, 0.55)
    h = b.add(b.mul(n2, 0.6), b.mul(n1, 0.4))
    return c, r, h
