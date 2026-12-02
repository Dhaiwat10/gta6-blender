"""Catenary conductors between utility poles.  Importable, no side effects on import.

    import wires
    objs = wires.make_wires(pole_objects, coll, sag=0.018, seed=1)

pole_objects: poles in order along the line. Each item may be
  * a collection-instance Empty (instance_type 'COLLECTION', e.g. an instanced AST_UtilityPole_A),
  * a bpy.types.Collection placed as-is (identity transform),
  * a real object whose children (recursively) contain the attachment empties, or an attachment
    empty's own pole object list,
and must contain empties named WIRE_phaseA, WIRE_phaseB, WIRE_phaseC, WIRE_neutral, WIRE_comm
(matched on the part of the name before the first '.', or on the custom prop 'wire_point').
World positions are found through the instance transform (and the collection's instance_offset).

sag: midspan sag as a fraction of the horizontal span (0.018 -> 0.81 m on a 45 m span), or a dict
  {'phase': f, 'neutral': f, 'comm': f}. Each span/wire gets +-12 % random variation (seeded), the
  neutral sags 15 % and the comm cable 30 % more than the phases by default, and the midspan is pushed
  sideways by a few cm (wind set). The curve is a true catenary fitted to the sag, with the
  chord tilt for unequal attachment heights.
Geometry: bevelled poly curves (real round geometry in render): phases 18 mm, neutral 14 mm, comm =
  9 mm galvanised messenger + 30 mm black cable hung 32 mm under it + a 2 mm lashing wire spiralled
  around both (pitch 0.4 m). One curve object per wire key; returns the list of created objects.
"""
import math
import random

import bpy
from mathutils import Matrix, Vector

KEYS = ('phaseA', 'phaseB', 'phaseC', 'neutral', 'comm')
RADIUS = {'phase': 0.009, 'neutral': 0.007, 'messenger': 0.0045, 'comm': 0.015, 'lashing': 0.0011}
SAG_MULT = {'phase': 1.0, 'neutral': 1.15, 'comm': 1.3}


def _key_of(ob):
    k = ob.get('wire_point') if hasattr(ob, 'get') else None
    if k in KEYS:
        return k
    base = ob.name.split('.')[0]
    if base.startswith('WIRE_') and base[5:] in KEYS:
        return base[5:]
    return None


def attachment_points(pole):
    """{key: world Vector} for one pole (instance empty, collection, or object hierarchy)."""
    pts = {}
    if isinstance(pole, bpy.types.Collection):
        for o in pole.all_objects:
            k = _key_of(o)
            if k:
                pts[k] = o.matrix_world.translation.copy()
        return pts
    if pole.instance_type == 'COLLECTION' and pole.instance_collection is not None:
        coll = pole.instance_collection
        M = pole.matrix_world @ Matrix.Translation(-Vector(coll.instance_offset))
        for o in coll.all_objects:
            k = _key_of(o)
            if k:
                pts[k] = M @ o.matrix_world.translation
            elif o.instance_type == 'COLLECTION' and o.instance_collection is not None:   # one nesting level
                sub = attachment_points(o)
                for kk, p in sub.items():
                    pts.setdefault(kk, M @ p)
        return pts
    for o in [pole] + list(pole.children_recursive):
        k = _key_of(o)
        if k:
            pts[k] = o.matrix_world.translation.copy()
    return pts


def _solve_a(L, s):
    """Catenary parameter a with a*(cosh(L/2a)-1) = s (level span L, sag s)."""
    if s <= 1e-6:
        return 1e9
    lo, hi = 1e-3, 1e7
    for _ in range(100):
        mid = math.sqrt(lo * hi)
        val = mid * (math.cosh(min(L / (2 * mid), 700)) - 1)
        if val > s:
            lo = mid
        else:
            hi = mid
    return math.sqrt(lo * hi)


def catenary(p0, p1, sag, n=36, sway=0.0):
    """Points from p0 to p1 hanging `sag` metres below the chord at midspan."""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    Lh = Vector((d.x, d.y)).length
    a = _solve_a(max(Lh, 1e-3), sag)
    side = Vector((-d.y, d.x, 0)).normalized() if Lh > 1e-6 else Vector((1, 0, 0))
    pts = []
    for i in range(n + 1):
        t = i / n
        x = (t - 0.5) * Lh
        drop = a * (math.cosh(Lh / (2 * a)) - math.cosh(x / a)) if a < 1e8 else 0.0
        p = p0.lerp(p1, t)
        p.z -= drop
        p += side * sway * math.sin(math.pi * t)
        pts.append(p)
    return pts


def _mat(name, color, rough, metal=0.0):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        b.inputs['Base Color'].default_value = (*color, 1.0)
        b.inputs['Roughness'].default_value = rough
        b.inputs['Metallic'].default_value = metal
        nt = m.node_tree
        tc = nt.nodes.new('ShaderNodeTexCoord')
        nz = nt.nodes.new('ShaderNodeTexNoise')
        nz.inputs['Scale'].default_value = 3.0
        nz.inputs['Detail'].default_value = 4.0
        nt.links.new(tc.outputs['Object'], nz.inputs['Vector'])
        mr = nt.nodes.new('ShaderNodeMapRange')
        nt.links.new(nz.outputs['Fac'], mr.inputs['Value'])
        mr.inputs['To Min'].default_value = rough * 0.8
        mr.inputs['To Max'].default_value = min(1.0, rough * 1.3)
        nt.links.new(mr.outputs['Result'], b.inputs['Roughness'])
        m.diffuse_color = (*color, 1.0)
    return m


def materials():
    return {
        'phase': _mat('M_Wire_Conductor', (0.42, 0.43, 0.44), 0.42, 1.0),     # weathered aluminium (ACSR)
        'neutral': _mat('M_Wire_Conductor', (0.42, 0.43, 0.44), 0.42, 1.0),
        'messenger': _mat('M_Wire_Messenger', (0.36, 0.36, 0.35), 0.5, 1.0),  # dull galvanised strand
        'comm': _mat('M_Wire_Comm', (0.018, 0.018, 0.019), 0.52),             # UV-aged black PE jacket
        'lashing': _mat('M_Wire_Lashing', (0.5, 0.5, 0.49), 0.38, 1.0),
    }


def _curve_obj(name, coll, splines, radius, mat, res=1):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_mode = 'ROUND'
    cu.bevel_depth = radius
    cu.bevel_resolution = res
    cu.use_fill_caps = True
    cu.twist_mode = 'MINIMUM'
    for pts in splines:
        sp = cu.splines.new('POLY')
        sp.points.add(len(pts) - 1)
        for i, p in enumerate(pts):
            sp.points[i].co = (p.x, p.y, p.z, 1.0)
    cu.materials.append(mat)
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
    return ob


def _lash(pts, r, pitch=0.4, steps_per_turn=6, below=0.032):
    """Helix around the messenger+cable bundle (centre half-way between them)."""
    out = []
    L = sum((pts[i + 1] - pts[i]).length for i in range(len(pts) - 1))
    nturn = max(1, int(L / pitch))
    N = nturn * steps_per_turn
    # resample the span by arc length
    cum = [0.0]
    for i in range(len(pts) - 1):
        cum.append(cum[-1] + (pts[i + 1] - pts[i]).length)
    j = 0
    for k in range(N + 1):
        s = L * k / N
        while j < len(pts) - 2 and cum[j + 1] < s:
            j += 1
        seg = max(cum[j + 1] - cum[j], 1e-9)
        t = (s - cum[j]) / seg
        p = pts[j].lerp(pts[j + 1], t)
        tan = (pts[j + 1] - pts[j]).normalized()
        side = tan.cross(Vector((0, 0, 1))).normalized()
        up = side.cross(tan).normalized()
        a = 2 * math.pi * k / steps_per_turn
        c = p - up * (below * 0.5)
        out.append(c + side * math.cos(a) * r + up * math.sin(a) * (r + below * 0.25))
    return out


def make_wires(pole_objects, coll, sag=0.018, seed=1, segments=36, keys=KEYS, lashing=True, name='Wire'):
    """Build catenary wires between consecutive poles. Returns the created curve objects."""
    if isinstance(sag, dict):
        sagf = {k: sag.get(k, sag.get('phase', 0.018) * SAG_MULT[k]) for k in ('phase', 'neutral', 'comm')}
    else:
        sagf = {k: float(sag) * SAG_MULT[k] for k in ('phase', 'neutral', 'comm')}
    rng = random.Random(seed)
    mats = materials()
    try:
        bpy.context.view_layer.update()     # freshly placed instances have a stale matrix_world
    except Exception:
        pass
    P = [attachment_points(p) for p in pole_objects]
    splines = {k: [] for k in keys}
    cable, lash = [], []
    for i in range(len(P) - 1):
        a, b = P[i], P[i + 1]
        span_jit = rng.uniform(0.9, 1.1)              # whole span (temperature/tension) variation
        sway = rng.uniform(-0.06, 0.06)
        for k in keys:
            if k not in a or k not in b:
                continue
            kind = 'phase' if k.startswith('phase') else k
            Lh = (Vector((b[k].x, b[k].y)) - Vector((a[k].x, a[k].y))).length
            s = sagf[kind] * Lh * span_jit * rng.uniform(0.92, 1.08)
            pts = catenary(a[k], b[k], s, segments, sway * rng.uniform(0.7, 1.3))
            splines[k].append(pts)
            if k == 'comm':
                # cable lashed under the messenger: dips below it away from the clamps
                cpts = []
                for j, p in enumerate(pts):
                    t = j / segments
                    dz = 0.012 + 0.022 * min(1.0, 6 * t * (1 - t))
                    cpts.append(p - Vector((0, 0, RADIUS['messenger'] + RADIUS['comm'] + dz - 0.012)))
                cable.append(cpts)
                if lashing:
                    lash.append(_lash(pts, RADIUS['comm'] + 0.004, below=RADIUS['comm'] + 0.012))
    out = []
    for k in keys:
        if not splines[k]:
            continue
        if k == 'comm':
            out.append(_curve_obj(f'{name}_comm_messenger', coll, splines[k], RADIUS['messenger'], mats['messenger']))
            out.append(_curve_obj(f'{name}_comm_cable', coll, cable, RADIUS['comm'], mats['comm'], 2))
            if lash:
                out.append(_curve_obj(f'{name}_comm_lashing', coll, lash, RADIUS['lashing'], mats['lashing'], 0))
        else:
            kind = 'phase' if k.startswith('phase') else k
            out.append(_curve_obj(f'{name}_{k}', coll, splines[k], RADIUS[kind], mats[kind]))
    return out
