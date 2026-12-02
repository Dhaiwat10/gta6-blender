"""Materials for build_marine.py.

Library materials go through common.get_material (placeholders until lib_materials.blend exists).
Asset-specific materials are prefixed M_Marine_*; emissive ones via common.emissive_material
(M_Emis_Marine_*, strength x LIGHTS_ON). All procedural, object-space, no UVs needed.
"""
import bpy
import common

# placeholder look for library names (only used while the library is missing)
LIB_DEFAULTS = {
    'Fiberglass_White': ((0.80, 0.80, 0.78), 0.18, 0.0),
    'Plastic_Tint': ((0.5, 0.5, 0.5), 0.38, 0.0),
    'Metal_Painted': ((0.5, 0.5, 0.5), 0.4, 0.0),
    'Metal_Galvanized': ((0.56, 0.57, 0.58), 0.45, 1.0),
    'Chrome': ((0.88, 0.88, 0.89), 0.07, 1.0),
    'Rubber': ((0.03, 0.03, 0.03), 0.8, 0.0),
    'Rope': ((0.42, 0.37, 0.27), 0.9, 0.0),
    'Wood_Dock': ((0.36, 0.33, 0.28), 0.8, 0.0),
    'Wood_Painted': ((0.5, 0.5, 0.5), 0.7, 0.0),
    'Wood_Pile': ((0.30, 0.27, 0.22), 0.85, 0.0),
    'Concrete_Old': ((0.50, 0.49, 0.46), 0.9, 0.0),
    'Glass_Window': ((0.05, 0.06, 0.06), 0.03, 0.0),
}

_cache = {}


def lib(name):
    c, r, m = LIB_DEFAULTS.get(name, ((0.5, 0.5, 0.5), 0.6, 0.0))
    return common.get_material(name, color=c, roughness=r, metallic=m)


def emis(name, color, strength):
    return common.emissive_material('Marine_' + name, color, strength)


# ------------------------------------------------------------------ node helper
class NB:
    def __init__(self, mat):
        self.t = mat.node_tree
        self.n = self.t.nodes
        self.l = self.t.links
        self.bsdf = next(n for n in self.n if n.type == 'BSDF_PRINCIPLED')
        self.out = next(n for n in self.n if n.type == 'OUTPUT_MATERIAL')
        self.x = -300

    def node(self, typ, **kw):
        nd = self.n.new(typ)
        nd.location = (self.x, (len(self.n) % 8) * -180)
        self.x -= 40
        for k, v in kw.items():
            setattr(nd, k, v)
        return nd

    def link(self, a, b):
        self.l.new(a, b)

    def val(self, sock, v):
        if hasattr(v, 'is_output') or isinstance(v, bpy.types.NodeSocket):
            self.l.new(v, sock)
        else:
            sock.default_value = v

    def math(self, op, a, b=0.0, clamp=False):
        m = self.node('ShaderNodeMath', operation=op, use_clamp=clamp)
        self.val(m.inputs[0], a)
        self.val(m.inputs[1], b)
        return m.outputs[0]

    def mapr(self, v, a, b, c=0.0, d=1.0):
        m = self.node('ShaderNodeMapRange', clamp=True)
        self.val(m.inputs['Value'], v)
        m.inputs['From Min'].default_value = a
        m.inputs['From Max'].default_value = b
        m.inputs['To Min'].default_value = c
        m.inputs['To Max'].default_value = d
        return m.outputs['Result']

    def mix(self, fac, a, b):
        m = self.node('ShaderNodeMix', data_type='RGBA', blend_type='MIX')
        ins = [s for s in m.inputs if s.type == 'RGBA']
        self.val(m.inputs['Factor'], fac)
        self.val(ins[0], a)
        self.val(ins[1], b)
        return [s for s in m.outputs if s.type == 'RGBA'][0]

    def mixf(self, fac, a, b):
        m = self.node('ShaderNodeMix', data_type='FLOAT')
        ins = [s for s in m.inputs if s.type == 'VALUE' and s.name != 'Factor']
        self.val(m.inputs['Factor'], fac)
        self.val(ins[0], a)
        self.val(ins[1], b)
        return [s for s in m.outputs if s.type == 'VALUE'][0]

    def mul_col(self, a, b):
        m = self.node('ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY')
        ins = [s for s in m.inputs if s.type == 'RGBA']
        m.inputs['Factor'].default_value = 1.0
        self.val(ins[0], a)
        self.val(ins[1], b)
        return [s for s in m.outputs if s.type == 'RGBA'][0]

    def noise(self, vec, scale, detail=3.0, rough=0.55, out='Fac'):
        nz = self.node('ShaderNodeTexNoise')
        if vec is not None:
            self.link(vec, nz.inputs['Vector'])
        nz.inputs['Scale'].default_value = scale
        nz.inputs['Detail'].default_value = detail
        nz.inputs['Roughness'].default_value = rough
        return nz.outputs['Fac' if 'Fac' in nz.outputs else 0] if out == 'Fac' else nz.outputs['Color']

    def voronoi(self, vec, scale):
        v = self.node('ShaderNodeTexVoronoi')
        if vec is not None:
            self.link(vec, v.inputs['Vector'])
        v.inputs['Scale'].default_value = scale
        return v.outputs['Distance']

    def obj_coords(self):
        return self.node('ShaderNodeTexCoord').outputs['Object']

    def world_pos(self):
        return self.node('ShaderNodeNewGeometry').outputs['Position']

    def sep_z(self, vec):
        s = self.node('ShaderNodeSeparateXYZ')
        self.link(vec, s.inputs[0])
        return s.outputs

    def scale_vec(self, vec, sx, sy, sz):
        m = self.node('ShaderNodeVectorMath', operation='MULTIPLY')
        self.link(vec, m.inputs[0])
        m.inputs[1].default_value = (sx, sy, sz)
        return m.outputs[0]

    def obj_color(self):
        return self.node('ShaderNodeObjectInfo').outputs['Color']

    def bump(self, height, strength=0.3, distance=0.002):
        b = self.node('ShaderNodeBump')
        b.inputs['Strength'].default_value = strength
        b.inputs['Distance'].default_value = distance
        self.val(b.inputs['Height'], height)
        self.link(b.outputs['Normal'], self.bsdf.inputs['Normal'])
        return b

    def set(self, **kw):
        names = {'base': 'Base Color', 'rough': 'Roughness', 'metal': 'Metallic', 'coat': 'Coat Weight',
                 'coat_rough': 'Coat Roughness', 'trans': 'Transmission Weight', 'ior': 'IOR',
                 'alpha': 'Alpha', 'sheen': 'Sheen Weight', 'spec': 'Specular IOR Level',
                 'sss': 'Subsurface Weight'}
        for k, v in kw.items():
            self.val(self.bsdf.inputs[names.get(k, k)], v)


def new(name):
    m = bpy.data.materials.get(name)
    if m is not None:
        return m, None
    m = bpy.data.materials.new(name)
    return m, NB(m)


def _done(m, col):
    m.diffuse_color = (*col[:3], 1.0)
    return m


# ------------------------------------------------------------------ materials
def gelcoat_tint():
    """Tintable gelcoat (obj.color) with clear coat, chalky fade and a world-space scum line at z~0."""
    m, b = new('M_Marine_Gelcoat_Tint')
    if b is None:
        return m
    P = b.obj_coords()
    W = b.world_pos()
    wz = b.sep_z(W)[2]
    col = b.obj_color()
    fade = b.noise(P, 0.8, 4.0, 0.6)
    col = b.mix(b.mapr(fade, 0.35, 0.8, 0.0, 0.25), col, (0.80, 0.80, 0.76, 1))
    edge = b.math('ADD', wz, b.math('MULTIPLY', b.math('SUBTRACT', b.noise(W, 6.0, 3.0), 0.5), 0.04))
    under = b.mapr(edge, 0.03, -0.01)          # 1 below waterline
    scum = b.math('MULTIPLY', b.mapr(edge, -0.01, 0.015), b.mapr(edge, 0.06, 0.025))
    col = b.mix(b.math('MULTIPLY', under, 0.55), col, b.mul_col(col, (0.62, 0.62, 0.48, 1)))
    col = b.mix(b.math('MULTIPLY', scum, 0.55), col, (0.36, 0.30, 0.17, 1))
    b.set(base=col, rough=b.mapr(scum, 0, 1, 0.22, 0.5), coat=b.mapr(scum, 0, 1, 1.0, 0.2), coat_rough=0.04)
    b.bump(b.noise(P, 180.0, 2.0), 0.05, 0.0005)
    return _done(m, (0.7, 0.85, 0.8))


def gelcoat_clean():
    """White interior gelcoat (coamings, bulkheads, skiff console) WITHOUT the library's world-space
    waterline stains, which otherwise mark cockpit surfaces that sit 0.1-0.3 m above the water."""
    m, b = new('M_Marine_Gelcoat_Clean')
    if b is None:
        return m
    P = b.obj_coords()
    yel = b.mapr(b.noise(P, 0.7, 4.0, 0.55), 0.35, 0.75, 0.0, 0.5)
    col = b.mix(yel, (0.80, 0.80, 0.77, 1), (0.78, 0.75, 0.63, 1))
    dirt = b.mapr(b.noise(P, 2.0, 5.0, 0.6), 0.55, 0.8, 0.0, 0.25)
    col = b.mix(dirt, col, (0.55, 0.52, 0.45, 1))
    b.set(base=col, rough=0.25, coat=1.0, coat_rough=0.04, spec=0.5)
    b.bump(b.noise(P, 220.0, 2.0), 0.08, 0.0003)
    return _done(m, (0.8, 0.8, 0.77))


def bottom_paint():
    """Ablative antifouling, blue-black, with slime + scum near its top edge (world z)."""
    m, b = new('M_Marine_Bottom_Paint')
    if b is None:
        return m
    P = b.obj_coords()
    W = b.world_pos()
    wz = b.sep_z(W)[2]
    n1 = b.noise(P, 2.5, 5.0, 0.65)
    col = b.mix(b.mapr(n1, 0.3, 0.7), (0.025, 0.035, 0.07, 1), (0.05, 0.07, 0.11, 1))
    edge = b.math('ADD', wz, b.math('MULTIPLY', b.math('SUBTRACT', b.noise(W, 5.0, 3.0), 0.5), 0.05))
    scum = b.mapr(edge, -0.05, 0.04)
    col = b.mix(b.math('MULTIPLY', scum, 0.6), col, (0.20, 0.19, 0.10, 1))
    slime = b.mapr(b.noise(P, 6.0, 4.0), 0.5, 0.75, 0.0, 0.35)
    col = b.mix(slime, col, (0.06, 0.08, 0.04, 1))
    b.set(base=col, rough=0.78)
    b.bump(b.noise(P, 90.0, 3.0), 0.15, 0.001)
    return _done(m, (0.03, 0.04, 0.08))


def boot_stripe():
    m, b = new('M_Marine_Boot_Stripe')
    if b is None:
        return m
    P = b.obj_coords()
    col = b.mix(b.mapr(b.noise(P, 1.0, 3.0), 0.3, 0.8, 0, 0.3), (0.012, 0.03, 0.09, 1), (0.05, 0.08, 0.15, 1))
    b.set(base=col, rough=0.25, coat=1.0, coat_rough=0.05)
    return _done(m, (0.02, 0.04, 0.1))


def nonskid():
    """White moulded non-skid: fine pebble bump + grime in the low spots."""
    m, b = new('M_Marine_Deck_NonSkid')
    if b is None:
        return m
    P = b.obj_coords()
    vor = b.voronoi(P, 260.0)
    peb = b.mapr(vor, 0.0, 0.5, 1.0, 0.0)
    dirt = b.mapr(b.noise(P, 1.6, 5.0, 0.65), 0.45, 0.8, 0.0, 0.5)
    col = b.mix(dirt, (0.80, 0.80, 0.77, 1), (0.58, 0.56, 0.50, 1))
    col = b.mix(b.math('MULTIPLY', peb, 0.15), col, (0.62, 0.61, 0.58, 1))
    b.set(base=col, rough=b.mapr(peb, 0, 1, 0.75, 0.5), spec=0.45)
    b.bump(peb, 0.45, 0.0006)
    return _done(m, (0.78, 0.78, 0.75))


def vinyl_tint():
    """Upholstery vinyl, colour from obj.color, fine grain + soil."""
    m, b = new('M_Marine_Vinyl_Tint')
    if b is None:
        return m
    P = b.obj_coords()
    col = b.obj_color()
    soil = b.mapr(b.noise(P, 3.0, 4.0), 0.5, 0.8, 0.0, 0.35)
    col = b.mix(soil, col, b.mul_col(col, (0.7, 0.66, 0.58, 1)))
    b.set(base=col, rough=0.42, sheen=0.2, spec=0.5)
    b.bump(b.noise(P, 400.0, 2.0), 0.25, 0.0004)
    return _done(m, (0.82, 0.82, 0.8))


def canvas_tint():
    m, b = new('M_Marine_Canvas_Tint')
    if b is None:
        return m
    P = b.obj_coords()
    col = b.obj_color()
    fade = b.mapr(b.noise(P, 0.9, 4.0), 0.35, 0.8, 0.0, 0.18)
    col = b.mix(fade, col, (0.35, 0.38, 0.42, 1))
    w1 = b.node('ShaderNodeTexWave', wave_type='BANDS', bands_direction='X')
    b.link(P, w1.inputs['Vector'])
    w1.inputs['Scale'].default_value = 900.0
    w2 = b.node('ShaderNodeTexWave', wave_type='BANDS', bands_direction='Y')
    b.link(P, w2.inputs['Vector'])
    w2.inputs['Scale'].default_value = 900.0
    weave = b.math('MULTIPLY', w1.outputs['Fac' if 'Fac' in w1.outputs else 1], w2.outputs['Fac' if 'Fac' in w2.outputs else 1])
    b.set(base=col, rough=0.9, sheen=0.12, spec=0.3)
    b.bump(weave, 0.2, 0.0003)
    return _done(m, (0.1, 0.2, 0.35))


def lettering():
    m, b = new('M_Marine_Lettering')
    if b is None:
        return m
    b.set(base=(0.012, 0.012, 0.014, 1), rough=0.35)
    return _done(m, (0.01, 0.01, 0.01))


def aluminium():
    m, b = new('M_Marine_Aluminium')
    if b is None:
        return m
    P = b.obj_coords()
    n = b.noise(P, 5.0, 4.0)
    b.set(base=b.mix(b.mapr(n, 0.3, 0.7), (0.80, 0.81, 0.82, 1), (0.66, 0.67, 0.67, 1)), metal=1.0,
          rough=b.mapr(n, 0.2, 0.8, 0.22, 0.42))
    return _done(m, (0.8, 0.8, 0.8))


def screen():
    m, b = new('M_Marine_Screen')
    if b is None:
        return m
    b.set(base=(0.004, 0.006, 0.008, 1), rough=0.06, spec=0.6)
    return _done(m, (0.0, 0.0, 0.0))


def graphite():
    m, b = new('M_Marine_Graphite')
    if b is None:
        return m
    b.set(base=(0.018, 0.02, 0.025, 1), rough=0.25, coat=0.8, coat_rough=0.08)
    return _done(m, (0.02, 0.02, 0.02))


def cork():
    m, b = new('M_Marine_Cork')
    if b is None:
        return m
    P = b.obj_coords()
    v = b.voronoi(P, 500.0)
    n = b.noise(P, 150.0, 3.0)
    col = b.mix(b.mapr(n, 0.3, 0.7), (0.42, 0.28, 0.16, 1), (0.62, 0.47, 0.30, 1))
    col = b.mix(b.mapr(v, 0.0, 0.2, 0.6, 0.0), col, (0.2, 0.13, 0.07, 1))
    b.set(base=col, rough=0.75)
    b.bump(v, 0.4, 0.0005)
    return _done(m, (0.5, 0.37, 0.22))


def fishing_line():
    m, b = new('M_Marine_Line')
    if b is None:
        return m
    b.set(base=(0.75, 0.82, 0.70, 1), rough=0.3)
    return _done(m, (0.75, 0.8, 0.7))


def bilge_water():
    m, b = new('M_Marine_Bilge_Water')
    if b is None:
        return m
    P = b.obj_coords()
    b.set(base=(0.62, 0.52, 0.32, 1), rough=0.02, trans=1.0, ior=1.333)
    b.bump(b.noise(P, 8.0, 2.0), 0.03, 0.002)
    return _done(m, (0.3, 0.25, 0.15))


def buoy_paint():
    """Painted styrofoam: tint from obj.color, chips showing white foam, dirt."""
    m, b = new('M_Marine_Buoy_Paint')
    if b is None:
        return m
    P = b.obj_coords()
    col = b.obj_color()
    big = b.noise(P, 4.0, 2.0)
    chips = b.noise(P, 38.0, 6.0, 0.7)
    thr = b.mapr(big, 0.3, 0.7, 0.80, 0.62)
    chip = b.math('GREATER_THAN', chips, thr)
    fade = b.mapr(b.noise(P, 2.5, 4.0), 0.4, 0.8, 0.0, 0.35)
    col = b.mix(fade, col, (0.75, 0.74, 0.7, 1))
    grime = b.mapr(b.noise(P, 7.0, 5.0), 0.5, 0.8, 0.0, 0.4)
    col = b.mix(grime, col, b.mul_col(col, (0.45, 0.42, 0.33, 1)))
    foam = b.mix(b.mapr(b.voronoi(P, 120.0), 0.0, 0.3, 0.4, 0.0), (0.86, 0.85, 0.79, 1), (0.6, 0.58, 0.5, 1))
    col = b.mix(chip, col, foam)
    b.set(base=col, rough=b.mixf(chip, 0.5, 0.95))
    b.bump(b.math('ADD', b.math('MULTIPLY', chip, -1.0), b.math('MULTIPLY', b.voronoi(P, 120.0), 0.3)), 0.4, 0.002)
    return _done(m, (0.8, 0.4, 0.1))


def trap_lath():
    """Sun-greyed pine lath with dried growth near the bottom (object z) and salt."""
    m, b = new('M_Marine_Trap_Lath')
    if b is None:
        return m
    P = b.obj_coords()
    pz = b.sep_z(P)[2]
    grain = b.noise(b.scale_vec(P, 25.0, 25.0, 25.0), 1.0, 6.0, 0.7)
    streak = b.noise(b.scale_vec(P, 4.0, 4.0, 60.0), 1.0, 4.0)
    col = b.mix(b.mapr(grain, 0.3, 0.7), (0.30, 0.29, 0.26, 1), (0.50, 0.48, 0.44, 1))
    col = b.mix(b.mapr(streak, 0.4, 0.7, 0.0, 0.4), col, (0.22, 0.20, 0.17, 1))
    gn = b.noise(P, 9.0, 5.0, 0.7)
    growth = b.math('MULTIPLY', b.mapr(pz, 0.22, 0.02), b.mapr(gn, 0.35, 0.65))
    col = b.mix(b.math('MULTIPLY', growth, 0.85), col, (0.24, 0.22, 0.12, 1))
    salt = b.mapr(b.noise(P, 14.0, 4.0), 0.62, 0.75, 0.0, 0.6)
    col = b.mix(salt, col, (0.70, 0.69, 0.64, 1))
    b.set(base=col, rough=0.9)
    b.bump(b.math('ADD', grain, b.math('MULTIPLY', growth, 0.5)), 0.35, 0.002)
    return _done(m, (0.4, 0.38, 0.34))


def netting():
    """Plastic mesh with real holes (alpha), 25 mm squares in object space."""
    m, b = new('M_Marine_Netting')
    if b is None:
        return m
    P = b.obj_coords()
    s = b.sep_z(b.scale_vec(P, 40.0, 40.0, 40.0))
    lines = []
    for k in range(3):
        fr = b.math('FRACT', s[k])
        d = b.math('ABSOLUTE', b.math('SUBTRACT', fr, 0.5))
        lines.append(b.mapr(d, 0.38, 0.44))
    a = b.math('MAXIMUM', b.math('MAXIMUM', lines[0], lines[1]), lines[2])
    b.set(base=(0.05, 0.07, 0.05, 1), rough=0.6, alpha=a)
    try:
        m.surface_render_method = 'DITHERED'
    except Exception:
        pass
    return _done(m, (0.05, 0.07, 0.05))


def guano():
    """Chalky bird droppings: streaky alpha so strips read as irregular runs."""
    m, b = new('M_Marine_Guano')
    if b is None:
        return m
    P = b.obj_coords()
    st = b.noise(b.scale_vec(P, 22.0, 22.0, 1.6), 1.0, 4.0, 0.6)
    fine = b.noise(P, 60.0, 3.0)
    a = b.mapr(b.math('ADD', st, b.math('MULTIPLY', fine, 0.3)), 0.52, 0.62)
    col = b.mix(b.mapr(fine, 0.3, 0.7), (0.62, 0.61, 0.55, 1), (0.88, 0.87, 0.82, 1))
    b.set(base=col, rough=0.95, alpha=a)
    b.bump(fine, 0.4, 0.002)
    return _done(m, (0.85, 0.85, 0.8))


def dayboard(colour_name, rgb):
    m, b = new('M_Marine_Dayboard_' + colour_name)
    if b is None:
        return m
    P = b.obj_coords()
    n = b.noise(P, 3.0, 4.0)
    col = b.mix(b.mapr(n, 0.35, 0.8, 0.0, 0.35), (*rgb, 1), (0.45, 0.45, 0.42, 1))
    dirt = b.mapr(b.noise(b.scale_vec(P, 8.0, 8.0, 1.0), 1.0, 4.0), 0.5, 0.75, 0.0, 0.5)
    col = b.mix(dirt, col, b.mul_col(col, (0.5, 0.45, 0.38, 1)))
    b.set(base=col, rough=0.45, spec=0.6)
    return _done(m, rgb)


def reflective_white():
    m, b = new('M_Marine_Reflective_White')
    if b is None:
        return m
    P = b.obj_coords()
    n = b.noise(P, 4.0, 4.0)
    col = b.mix(b.mapr(n, 0.4, 0.8, 0.0, 0.4), (0.86, 0.86, 0.84, 1), (0.6, 0.58, 0.52, 1))
    b.set(base=col, rough=0.25, spec=0.8)
    b.bump(b.voronoi(P, 900.0), 0.1, 0.0003)
    return _done(m, (0.86, 0.86, 0.84))


def solar_panel():
    m, b = new('M_Marine_Solar_Panel')
    if b is None:
        return m
    P = b.obj_coords()
    s = b.sep_z(b.scale_vec(P, 16.0, 16.0, 16.0))
    lx = b.mapr(b.math('ABSOLUTE', b.math('SUBTRACT', b.math('FRACT', s[0]), 0.5)), 0.44, 0.48)
    ly = b.mapr(b.math('ABSOLUTE', b.math('SUBTRACT', b.math('FRACT', s[1]), 0.5)), 0.44, 0.48)
    g = b.math('MAXIMUM', lx, ly)
    b.set(base=b.mix(g, (0.01, 0.015, 0.04, 1), (0.5, 0.5, 0.52, 1)), rough=0.08, spec=0.7)
    return _done(m, (0.02, 0.02, 0.05))


def prv_water():
    """Preview-only water stand-in: blue-grey, glossy, partly see-through (shadow rays pass)."""
    m, b = new('M_PRV_Water')
    if b is None:
        return m
    t = b.t
    for nd in list(t.nodes):
        t.nodes.remove(nd)
    out = t.nodes.new('ShaderNodeOutputMaterial')
    fr = t.nodes.new('ShaderNodeFresnel')
    fr.inputs['IOR'].default_value = 1.333
    gl = t.nodes.new('ShaderNodeBsdfGlossy')
    gl.inputs['Roughness'].default_value = 0.04
    gl.inputs['Color'].default_value = (1, 1, 1, 1)
    tr = t.nodes.new('ShaderNodeBsdfTransparent')
    tr.inputs['Color'].default_value = (0.40, 0.55, 0.58, 1)
    df = t.nodes.new('ShaderNodeBsdfDiffuse')
    df.inputs['Color'].default_value = (0.05, 0.09, 0.11, 1)
    mx1 = t.nodes.new('ShaderNodeMixShader')
    mx1.inputs[0].default_value = 0.45
    t.links.new(tr.outputs[0], mx1.inputs[1])
    t.links.new(df.outputs[0], mx1.inputs[2])
    mx2 = t.nodes.new('ShaderNodeMixShader')
    t.links.new(fr.outputs[0], mx2.inputs[0])
    t.links.new(mx1.outputs[0], mx2.inputs[1])
    t.links.new(gl.outputs[0], mx2.inputs[2])
    t.links.new(mx2.outputs[0], out.inputs['Surface'])
    # gentle ripples
    nz = t.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 2.5
    bp = t.nodes.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value = 0.08
    t.links.new(nz.outputs[0], bp.inputs['Height'])
    t.links.new(bp.outputs['Normal'], gl.inputs['Normal'])
    return _done(m, (0.2, 0.3, 0.35))


def prv_simple(name, rgb, rough=0.7):
    m, b = new(name)
    if b is None:
        return m
    P = b.obj_coords()
    n = b.noise(b.scale_vec(P, 1.0, 12.0, 1.0), 1.0, 4.0)
    b.set(base=b.mix(b.mapr(n, 0.3, 0.7, 0.0, 0.5), (*rgb, 1), (rgb[0] * 0.7, rgb[1] * 0.7, rgb[2] * 0.7, 1)),
          rough=rough)
    return _done(m, rgb)


def pelican(part):
    cols = {
        'Body': ((0.21, 0.185, 0.155), 0.85),     # grey-brown back/wings
        'Neck': ((0.32, 0.18, 0.10), 0.8),      # chestnut hind-neck (breeding)
        'Head': ((0.82, 0.78, 0.62), 0.75),     # straw/white head
        'Bill': ((0.42, 0.36, 0.28), 0.5),
        'Pouch': ((0.12, 0.11, 0.10), 0.55),
        'Dark': ((0.085, 0.075, 0.065), 0.8),     # primaries / tail
        'Feet': ((0.10, 0.10, 0.09), 0.6),
        'Eye': ((0.85, 0.85, 0.8), 0.1),
    }
    rgb, r = cols[part]
    m, b = new('M_Marine_Pelican_' + part)
    if b is None:
        return m
    P = b.obj_coords()
    n = b.noise(b.scale_vec(P, 30.0, 30.0, 12.0), 1.0, 4.0, 0.6)
    col = b.mix(b.mapr(n, 0.3, 0.7, 0.0, 0.35), (*rgb, 1), (rgb[0] * 1.35, rgb[1] * 1.3, rgb[2] * 1.25, 1))
    b.set(base=col, rough=r, sheen=0.5 if part in ('Body', 'Neck', 'Head', 'Dark') else 0.0)
    b.bump(n, 0.25, 0.002)
    return _done(m, rgb)
