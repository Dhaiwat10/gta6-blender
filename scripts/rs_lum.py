"""Luminaires shared by the utility pole (variant B), the street light and the parking light.
Emissive surfaces come from common.emissive_material (M_Emis_*, strength x LIGHTS_ON) and get a
diffuse/translucent base added so the lens reads as a frosted diffuser in daylight too."""
import math

import bpy
from mathutils import Matrix, Vector

import common
import rs_geo as G


def lit_material(name, color, strength, base=(0.75, 0.75, 0.72), rough=0.3, transl=0.0):
    """common.emissive_material + a Principled base added to the emission (LIGHTS_ON untouched)."""
    m = common.emissive_material(name, color, strength)
    nt = m.node_tree
    if any(n.type == 'BSDF_PRINCIPLED' for n in nt.nodes):
        return m
    em = next(n for n in nt.nodes if n.type == 'EMISSION')
    out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
    b = nt.nodes.new('ShaderNodeBsdfPrincipled')
    b.location = (200, 300)
    b.inputs['Base Color'].default_value = (*base, 1.0)
    b.inputs['Roughness'].default_value = rough
    if transl:
        b.inputs['Transmission Weight'].default_value = transl
    add = nt.nodes.new('ShaderNodeAddShader')
    add.location = (320, 120)
    nt.links.new(b.outputs[0], add.inputs[0])
    nt.links.new(em.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs['Surface'])
    out.location = (520, 100)
    return m


def spot(name, coll, loc, direction=(0, 0, -1), power=400.0, size_deg=130.0, blend=0.6, radius=0.08,
         color=(1.0, 0.92, 0.82)):
    ld = bpy.data.lights.new(name, 'SPOT')
    ld.energy = power
    ld.spot_size = math.radians(size_deg)
    ld.spot_blend = blend
    ld.shadow_soft_size = radius
    ld.color = color
    ob = bpy.data.objects.new(name, ld)
    ob.location = Vector(loc)
    ob.rotation_mode = 'QUATERNION'
    ob.rotation_quaternion = (-Vector(direction)).normalized().to_track_quat('Z', 'Y')
    common.link_obj(ob, coll)
    return ob


COBRA_SECTIONS = [  # x, half width, top z, bottom z
    (0.000, 0.045, 0.040, -0.040),
    (0.060, 0.085, 0.060, -0.055),
    (0.170, 0.150, 0.082, -0.068),
    (0.420, 0.168, 0.080, -0.074),
    (0.620, 0.158, 0.062, -0.075),
    (0.715, 0.130, 0.036, -0.072),
    (0.745, 0.080, 0.008, -0.066),
]


def _superellipse(w, zt, zb, n=20, e=5.0):
    zc, hz = (zt + zb) / 2, (zt - zb) / 2
    pts = []
    for j in range(n):
        a = G.TAU * j / n
        c, s = math.cos(a), math.sin(a)
        y = w * math.copysign(abs(c) ** (2 / e), c)
        z = zc + hz * math.copysign(abs(s) ** (2 / e), s)
        pts.append((y, z))
    return pts


def cobra(mbH, mbL, M, s=1.0, mat_housing=None, mat_lens=None, mat_dark=None):
    """LED cobra-head: lofted housing along local +X (tenon at origin), recessed flat lens below,
    heat-sink fins and a twist-lock photocell on top. Returns the lens centre (local, scaled)."""
    n = 20
    v, f = [], []
    secs = COBRA_SECTIONS
    for (x, w, zt, zb) in secs:
        for (y, z) in _superellipse(w * s, zt * s, zb * s, n):
            v.append((x * s, y, z))
    for i in range(len(secs) - 1):
        for j in range(n):
            j2 = (j + 1) % n
            f.append((i * n + j, i * n + j2, (i + 1) * n + j2, (i + 1) * n + j))
    f.append(tuple(range(n - 1, -1, -1)))
    last = (len(secs) - 1) * n
    f.append(tuple(last + j for j in range(n)))
    mbH.add((v, f), mat_housing, M)
    # door seam ring + hinge lip
    mbH.add(G.box(0.012 * s, 0.30 * s, 0.012 * s, (0.17 * s, 0, -0.07 * s)), mat_housing, M)
    # fins
    for k in range(7):
        y = (-0.09 + 0.03 * k) * s
        mbH.add(G.box(0.30 * s, 0.006 * s, 0.03 * s, (0.43 * s, y, 0.088 * s)), mat_housing, M)
    # photocell
    mbH.add(G.cyl(0.036 * s, 0.033 * s, 0.05 * s, 16, 0.08 * s), mat_dark or mat_housing, M)
    mbH.add(G.lathe([(0.033 * s, 0.13 * s), (0.03 * s, 0.14 * s), (0.001, 0.145 * s)], 16), mat_dark or mat_housing, M)
    # lens: rounded rect slightly recessed in the flat bottom, with a bezel
    outl = G.rounded_outline(G.rect_corners(0.40 * s, 0.24 * s, 0.44 * s, 0.0), 0.04 * s, 0.0, 4)
    lens = G.ngon(outl, -0.0755 * s)
    lv = [(x, y, z) for (x, y, z) in lens[0]]
    mbL.add((lv, [tuple(reversed(lens[1][0]))]), mat_lens, M)
    inner = G.rounded_outline(G.rect_corners(0.40 * s, 0.24 * s, 0.44 * s, 0.0), 0.04 * s, -0.008 * s, 4)
    rv, rf = G.ring2d(inner, outl, -0.0752 * s)
    mbH.add((rv, [tuple(reversed(x)) for x in rf]), mat_dark or mat_housing, M)
    return M @ Vector((0.44 * s, 0.0, -0.08 * s))


def yard_light(mbShade, mbIn, mbLamp, M, mat_out, mat_in, mat_lamp, mat_metal, mbMetal):
    """Barn-style dusk-to-dawn yard light: shallow enamel dome reflector on a gooseneck end,
    socket housing, frosted lamp, photocell. Local origin = arm end, light hangs below at (0,0,-)."""
    prof_out = [(0.035, 0.0), (0.06, -0.03), (0.13, -0.08), (0.19, -0.13), (0.215, -0.17), (0.222, -0.185)]
    prof_in = [(0.218, -0.183), (0.205, -0.165), (0.18, -0.125), (0.12, -0.075), (0.055, -0.035), (0.03, -0.012)]
    mbShade.add(G.lathe(prof_out, 32, False, False), mat_out, M)
    mbIn.add(G.lathe(prof_in, 32, False, False), mat_in, M)
    mbShade.add(G.torus(0.22, 0.006, 32, 6, ), mat_out, M @ G.T(0, 0, -0.184))
    # socket housing + photocell
    mbMetal.add(G.cyl(0.04, 0.045, 0.09, 16, -0.03), mat_metal, M)
    mbMetal.add(G.cyl(0.02, 0.02, 0.04, 12, 0.0), mat_metal, M @ G.T(0.05, 0, 0.02))
    mbLamp.add(G.lathe([(0.025, -0.04), (0.05, -0.07), (0.058, -0.11), (0.045, -0.15), (0.001, -0.16)], 20, False, True),
               mat_lamp, M)
    return M @ Vector((0, 0, -0.12))
