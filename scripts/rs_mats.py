"""Roadside asset materials: own M_* materials (signs, pole concrete overlay, insulators, wires...).
Shared library materials are always fetched through common.get_material."""
import bpy

import common


def lib(name):
    return common.get_material(name)


# ----------------------------------------------------------------------------- node helpers

class NB:
    def __init__(self, mat):
        self.m = mat
        self.nt = mat.node_tree
        self.x = -1400

    def n(self, kind, **props):
        node = self.nt.nodes.new(kind)
        node.location = (self.x, 0)
        self.x += 40
        for k, v in props.items():
            setattr(node, k, v)
        return node

    def link(self, a, b):
        self.nt.links.new(a, b)

    def math(self, op, a, b=None, clamp=False):
        nd = self.n('ShaderNodeMath', operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                nd.inputs[i].default_value = v
            else:
                self.link(v, nd.inputs[i])
        return nd.outputs[0]

    def mrange(self, val, a, b, c=0.0, d=1.0, interp='SMOOTHSTEP', clamp=True):
        nd = self.n('ShaderNodeMapRange', interpolation_type=interp, clamp=clamp)
        self.link(val, nd.inputs['Value'])
        nd.inputs['From Min'].default_value = a
        nd.inputs['From Max'].default_value = b
        nd.inputs['To Min'].default_value = c
        nd.inputs['To Max'].default_value = d
        return nd.outputs['Result']

    def mix(self, fac, a, b):
        nd = self.n('ShaderNodeMix', data_type='RGBA')
        ins = list(nd.inputs)
        fs = next(s for s in ins if s.name == 'Factor')
        sa = next(s for s in ins if s.name == 'A' and s.type == 'RGBA')
        sb = next(s for s in ins if s.name == 'B' and s.type == 'RGBA')
        for sock, v in ((fs, fac), (sa, a), (sb, b)):
            if isinstance(v, (int, float)):
                sock.default_value = v
            elif isinstance(v, tuple):
                sock.default_value = (*v[:3], 1.0)
            else:
                self.link(v, sock)
        return next(s for s in nd.outputs if s.type == 'RGBA')

    def noise(self, vec, scale, detail=3.0, rough=0.55, dim='3D'):
        nd = self.n('ShaderNodeTexNoise', noise_dimensions=dim)
        self.link(vec, nd.inputs['Vector'])
        nd.inputs['Scale'].default_value = scale
        nd.inputs['Detail'].default_value = detail
        nd.inputs['Roughness'].default_value = rough
        return nd

    def voronoi(self, vec, scale, feature='F1'):
        nd = self.n('ShaderNodeTexVoronoi', feature=feature)
        self.link(vec, nd.inputs['Vector'])
        nd.inputs['Scale'].default_value = scale
        return nd

    def mapping(self, vec, loc=(0, 0, 0), scale=(1, 1, 1)):
        nd = self.n('ShaderNodeMapping')
        self.link(vec, nd.inputs['Vector'])
        nd.inputs['Location'].default_value = loc
        nd.inputs['Scale'].default_value = scale
        return nd.outputs[0]

    def bump(self, height, strength, dist, normal=None):
        nd = self.n('ShaderNodeBump')
        self.link(height, nd.inputs['Height'])
        nd.inputs['Strength'].default_value = strength
        nd.inputs['Distance'].default_value = dist
        if normal is not None:
            self.link(normal, nd.inputs['Normal'])
        return nd.outputs['Normal']

    def sep(self, vec):
        nd = self.n('ShaderNodeSeparateXYZ')
        self.link(vec, nd.inputs[0])
        return nd.outputs

    def principled(self):
        return next(x for x in self.nt.nodes if x.type == 'BSDF_PRINCIPLED')


def _new(name):
    m = bpy.data.materials.get(name)
    if m is not None:
        return m, False
    return bpy.data.materials.new(name), True


def simple(name, color, rough=0.5, metal=0.0, coat=0.0, sheen=0.0, spec=0.5, noise_amt=0.0, noise_scale=20.0,
           bump=0.0):
    """Principled with optional value noise in colour/roughness and a fine bump."""
    m, fresh = _new(name)
    if not fresh:
        return m
    nb = NB(m)
    b = nb.principled()
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    b.inputs['Coat Weight'].default_value = coat
    b.inputs['Sheen Weight'].default_value = sheen
    b.inputs['Specular IOR Level'].default_value = spec
    col = (*color[:3], 1.0)
    b.inputs['Base Color'].default_value = col
    m.diffuse_color = col
    if noise_amt > 0 or bump > 0:
        tc = nb.n('ShaderNodeTexCoord')
        nz = nb.noise(tc.outputs['Object'], noise_scale, 6, 0.6)
        if noise_amt > 0:
            dark = tuple(c * (1 - noise_amt) for c in color[:3])
            light = tuple(min(1.0, c * (1 + noise_amt * 0.6)) for c in color[:3])
            nb.link(nb.mix(nz.outputs['Fac'], dark, light), b.inputs['Base Color'])
            nb.link(nb.mrange(nz.outputs['Fac'], 0.3, 0.7, rough * 0.8, min(1.0, rough * 1.25)), b.inputs['Roughness'])
        if bump > 0:
            nb.link(nb.bump(nz.outputs['Fac'], bump, 0.002), b.inputs['Normal'])
    return m


# ----------------------------------------------------------------------------- pole concrete

POLE_HARDWARE_Z = [(12.0, 1.6), (11.25, 2.4), (10.7, 1.8), (9.0, 2.2), (8.2, 1.6), (6.4, 2.0), (1.85, 0.6)]


def pole_concrete():
    """M_Pole_Concrete: library Concrete_New (pale, textured) + rust bleed under every hardware
    height (object-space z = height above the pole base) + vertical weathering streaks + base splash."""
    name = 'M_Pole_Concrete'
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    base = lib('Concrete_New')
    m = base.copy()
    m.name = name
    nb = NB(m)
    b = nb.principled()
    lk_col = b.inputs['Base Color'].links[0].from_socket if b.inputs['Base Color'].is_linked else None
    lk_rgh = b.inputs['Roughness'].links[0].from_socket if b.inputs['Roughness'].is_linked else None
    nb.x = -600
    tc = nb.n('ShaderNodeTexCoord')
    obj = tc.outputs['Object']
    x, y, z = nb.sep(obj)
    # vertical streak field (stretched noise)
    st = nb.noise(nb.mapping(obj, (3.1, 7.7, 0.0), (26, 26, 0.55)), 1.0, 5, 0.6)
    streak = nb.mrange(st.outputs['Fac'], 0.48, 0.72)
    st2 = nb.noise(nb.mapping(obj, (1.3, 2.2, 5.0), (40, 40, 0.9)), 1.0, 4, 0.5)
    streak2 = nb.mrange(st2.outputs['Fac'], 0.45, 0.66)
    rust = None
    for h, L in POLE_HARDWARE_Z:
        w = nb.mrange(z, h - L, h - 0.03)
        cut = nb.math('LESS_THAN', z, h + 0.02)
        w = nb.math('MULTIPLY', w, cut)
        w = nb.math('POWER', w, 1.6)
        rust = w if rust is None else nb.math('MAXIMUM', rust, w)
    rust = nb.math('MULTIPLY', rust, streak)
    rust = nb.math('MULTIPLY', rust, 0.85, clamp=True)
    # general grey weathering streaks from the top, stronger high up; base splash/mildew band
    hi = nb.mrange(z, 3.0, 11.5, 0.1, 0.4)
    grime = nb.math('MULTIPLY', streak2, hi)
    splash = nb.mrange(z, 0.9, 0.0, 0.0, 0.75)
    spn = nb.noise(obj, 9.0, 6, 0.65)
    splash = nb.math('MULTIPLY', splash, nb.mrange(spn.outputs['Fac'], 0.3, 0.65, 0.4, 1.0))
    col = lk_col if lk_col is not None else b.inputs['Base Color'].default_value
    # pale up the library concrete a touch (Keys poles read nearly white in the sun)
    col = nb.mix(0.18, col, (0.62, 0.61, 0.57))
    col = nb.mix(nb.math('MULTIPLY', grime, 0.7), col, (0.33, 0.33, 0.31))
    col = nb.mix(splash, col, (0.17, 0.16, 0.12))
    col = nb.mix(rust, col, (0.30, 0.12, 0.035))
    nb.link(col, b.inputs['Base Color'])
    if lk_rgh is not None:
        r = nb.math('ADD', lk_rgh, nb.math('MULTIPLY', rust, 0.1))
        nb.link(r, b.inputs['Roughness'])
    return m


# ----------------------------------------------------------------------------- signs

def sign_face(name, base, faded, rough=0.40, fade=0.55, craze=0.55, dirt=0.35, seed=0.0, ink=False,
              h=0.8, dents=1.0, bolts=((0.0,),)):
    """Retro-reflective sheeting look: patchy UV fade toward `faded` (stronger near the top), sun
    crazing (fine crack network in patches), vertical grime streaks and a dirty bottom edge,
    dents (sparse bump), micro-prismatic sparkle and a thin laminate coat. Object coords are the
    panel object's (origin at the plate centre). `ink` = screened black legend (matte, no prisms)."""
    m, fresh = _new(name)
    if not fresh:
        return m
    nb = NB(m)
    b = nb.principled()
    tc = nb.n('ShaderNodeTexCoord')
    obj = nb.mapping(tc.outputs['Object'], (seed * 3.7, seed * 1.3, seed * 2.1))
    x, y, z = nb.sep(tc.outputs['Object'])
    n1 = nb.noise(obj, 2.4, 4, 0.6)
    fadef = nb.mrange(n1.outputs['Fac'], 0.38, 0.72)
    top = nb.mrange(z, -h * 0.5, h * 0.5, 0.0, 0.45)
    fadef = nb.math('MULTIPLY', nb.math('ADD', fadef, top), fade, clamp=True)
    col = nb.mix(fadef, base, faded)
    # crazing
    vor = nb.voronoi(nb.mapping(obj, (0, 0, 0), (1.0, 1.0, 1.4)), 55.0, 'DISTANCE_TO_EDGE')
    lines = nb.mrange(vor.outputs['Distance'], 0.0, 0.05, 1.0, 0.0)
    patch = nb.mrange(nb.noise(obj, 3.2, 3, 0.5).outputs['Fac'], 0.47, 0.62)
    crack = nb.math('MULTIPLY', nb.math('MULTIPLY', lines, patch), craze, clamp=True)
    chalk = tuple(min(1.0, c * 0.6 + 0.28) for c in faded)
    col = nb.mix(nb.math('MULTIPLY', crack, 0.7), col, chalk)
    # grime: vertical streaks + bottom gradient + streaks below the bolts
    stn = nb.noise(nb.mapping(obj, (0, 0, 0), (30, 30, 1.1)), 1.0, 6, 0.6)
    streak = nb.mrange(stn.outputs['Fac'], 0.52, 0.75)
    bottom = nb.mrange(z, -h * 0.5, -h * 0.5 + 0.12, 1.0, 0.0)
    bstreak = None
    for bx in bolts[0]:
        dx = nb.math('ABSOLUTE', nb.math('SUBTRACT', x, bx))
        bw = nb.mrange(dx, 0.0, 0.02, 1.0, 0.0)
        below = nb.mrange(z, h * 0.5 - 0.30, h * 0.5 - 0.035, 0.0, 1.0)
        cut = nb.math('LESS_THAN', z, h * 0.5 - 0.03)
        bs = nb.math('MULTIPLY', nb.math('MULTIPLY', bw, below), cut)
        bstreak = bs if bstreak is None else nb.math('MAXIMUM', bstreak, bs)
    dmask = nb.math('ADD', nb.math('MULTIPLY', streak, 0.55), nb.math('MULTIPLY', bottom, 0.6))
    dmask = nb.math('ADD', dmask, nb.math('MULTIPLY', bstreak, 0.8))
    dn = nb.noise(obj, 11.0, 6, 0.6)
    dmask = nb.math('MULTIPLY', dmask, nb.mrange(dn.outputs['Fac'], 0.3, 0.7, 0.4, 1.0))
    dmask = nb.math('MULTIPLY', dmask, dirt, clamp=True)
    col = nb.mix(dmask, col, (0.10, 0.085, 0.06))
    nb.link(col, b.inputs['Base Color'])
    r = nb.math('ADD', rough, nb.math('ADD', nb.math('MULTIPLY', crack, 0.25), nb.math('MULTIPLY', dmask, 0.3)))
    r = nb.math('ADD', r, nb.math('MULTIPLY', fadef, 0.15))
    nb.link(r, b.inputs['Roughness'])
    # bump: sparse dents, crack relief, micro prisms
    dv = nb.voronoi(nb.mapping(obj, (seed, 0.3, seed * 0.5)), 3.2, 'F1')
    keep = nb.math('GREATER_THAN', nb.sep(dv.outputs['Color'])[0], 0.62)
    dent = nb.mrange(dv.outputs['Distance'], 0.0, 0.32, -1.0, 0.0)
    dent = nb.math('MULTIPLY', dent, keep)
    nrm = nb.bump(dent, 0.35 * dents, 0.006)
    nrm = nb.bump(lines, 0.06 * craze, 0.0006, nrm)
    if not ink:
        mv = nb.voronoi(obj, 650.0, 'F1')
        nrm = nb.bump(mv.outputs['Distance'], 0.05, 0.0004, nrm)
        b.inputs['Coat Weight'].default_value = 0.3
        b.inputs['Coat Roughness'].default_value = 0.22
        b.inputs['Specular IOR Level'].default_value = 0.6
    else:
        b.inputs['Specular IOR Level'].default_value = 0.35
    nb.link(nrm, b.inputs['Normal'])
    m.diffuse_color = (*base[:3], 1.0)
    return m


def sign_back():
    m, fresh = _new('M_Sign_Back')
    if not fresh:
        return m
    nb = NB(m)
    b = nb.principled()
    tc = nb.n('ShaderNodeTexCoord')
    obj = tc.outputs['Object']
    mill = nb.noise(nb.mapping(obj, (0, 0, 0), (2, 60, 60)), 1.0, 6, 0.6)
    spots = nb.noise(obj, 14.0, 5, 0.7)
    oxid = nb.mrange(spots.outputs['Fac'], 0.58, 0.72)
    col = nb.mix(nb.mrange(mill.outputs['Fac'], 0.3, 0.7), (0.52, 0.53, 0.53), (0.66, 0.67, 0.66))
    col = nb.mix(oxid, col, (0.78, 0.78, 0.74))
    nb.link(col, b.inputs['Base Color'])
    b.inputs['Metallic'].default_value = 0.85
    nb.link(nb.mrange(mill.outputs['Fac'], 0.2, 0.8, 0.32, 0.55), b.inputs['Roughness'])
    return m


def retroreflector(name, color):
    """Prismatic reflector lens (delineator, trailer reflectors): glossy coloured, faceted bump."""
    m, fresh = _new(name)
    if not fresh:
        return m
    nb = NB(m)
    b = nb.principled()
    tc = nb.n('ShaderNodeTexCoord')
    v = nb.voronoi(tc.outputs['Object'], 220.0, 'F1')
    nb.link(nb.bump(v.outputs['Distance'], 0.5, 0.001), b.inputs['Normal'])
    b.inputs['Base Color'].default_value = (*color, 1.0)
    b.inputs['Roughness'].default_value = 0.12
    b.inputs['Coat Weight'].default_value = 1.0
    b.inputs['Coat Roughness'].default_value = 0.05
    b.inputs['Specular IOR Level'].default_value = 0.8
    m.diffuse_color = (*color, 1.0)
    return m


# ----------------------------------------------------------------------------- misc

def porcelain():
    """Grey glazed porcelain insulator with dust/soot on the upward faces."""
    m, fresh = _new('M_Insulator_Porcelain')
    if not fresh:
        return m
    nb = NB(m)
    b = nb.principled()
    tc = nb.n('ShaderNodeTexCoord')
    nz = nb.noise(tc.outputs['Object'], 30.0, 6, 0.6)
    geo = nb.n('ShaderNodeNewGeometry')
    up = nb.sep(geo.outputs['Normal'])[2]
    dust = nb.math('MULTIPLY', nb.mrange(up, 0.2, 0.9), nb.mrange(nz.outputs['Fac'], 0.35, 0.7, 0.3, 0.9))
    col = nb.mix(dust, (0.36, 0.37, 0.36), (0.20, 0.17, 0.13))
    nb.link(col, b.inputs['Base Color'])
    nb.link(nb.mrange(dust, 0.0, 1.0, 0.08, 0.55), b.inputs['Roughness'])
    b.inputs['Coat Weight'].default_value = 0.5
    b.inputs['Coat Roughness'].default_value = 0.08
    return m


def all_misc():
    d = {}
    d['porcelain'] = porcelain()
    d['polymer'] = simple('M_Insulator_Polymer', (0.22, 0.23, 0.23), 0.55, noise_amt=0.2, noise_scale=25)
    d['fuse'] = simple('M_Fuse_Tube', (0.10, 0.045, 0.02), 0.35, coat=0.3, noise_amt=0.25)
    d['copper'] = simple('M_Wire_Copper', (0.35, 0.20, 0.12), 0.45, metal=1.0, noise_amt=0.35, noise_scale=8)
    d['hole'] = simple('M_Pole_Hole', (0.012, 0.011, 0.01), 0.95, spec=0.1)
    d['carpet'] = simple('M_Carpet_Marine', (0.05, 0.06, 0.075), 0.95, sheen=1.0, noise_amt=0.35, noise_scale=40, bump=0.4)
    d['liner'] = simple('M_Trash_Liner', (0.012, 0.012, 0.013), 0.32, coat=0.2, noise_amt=0.3, noise_scale=6, bump=0.15)
    d['tag'] = simple('M_Pole_Tag', (0.62, 0.63, 0.62), 0.35, metal=1.0, noise_amt=0.2, noise_scale=30)
    d['ink'] = simple('M_Paint_Black', (0.02, 0.02, 0.02), 0.6)
    d['handpaint'] = simple('M_Paint_HandWhite', (0.70, 0.69, 0.64), 0.55, noise_amt=0.25, noise_scale=60, bump=0.2)
    d['sticker'] = simple('M_Sign_StickerPaper', (0.68, 0.67, 0.62), 0.8, noise_amt=0.35, noise_scale=50, bump=0.3)
    d['residue'] = simple('M_Sign_Residue', (0.40, 0.39, 0.35), 0.8, noise_amt=0.45, noise_scale=80)
    d['tyre_tread'] = lib('Rubber')
    d['louver'] = simple('M_Grille_Dark', (0.03, 0.03, 0.03), 0.6)
    d['lamp_reflector'] = simple('M_Lamp_Reflector', (0.8, 0.8, 0.8), 0.15, metal=1.0)
    return d


# ----------------------------------------------------------------------------- baked tints
# Cycles reads Object Info > Color from the INSTANCER for objects inside a collection instance
# (verified: an instanced red-tinted cube renders with the Empty's white). Every roadside asset is
# meant to be instanced, so tinted objects get a copy of the library material (and of the nested
# node group holding the Object Info node) with the colour baked in as an RGB node. obj.color is
# still set to the same value.

def _has_objinfo(nt, seen=None):
    seen = seen or set()
    if nt.name in seen:
        return False
    seen.add(nt.name)
    for n in nt.nodes:
        if n.type == 'OBJECT_INFO' and n.outputs['Color'].is_linked:
            return True
        if n.type == 'GROUP' and n.node_tree is not None and _has_objinfo(n.node_tree, seen):
            return True
    return False


def _bake_tree(nt, color, tag, cache):
    for n in list(nt.nodes):
        if n.type == 'OBJECT_INFO' and n.outputs['Color'].is_linked:
            rgb = nt.nodes.new('ShaderNodeRGB')
            rgb.location = n.location
            rgb.label = 'baked tint'
            rgb.outputs[0].default_value = (*color[:3], 1.0)
            for lk in list(n.outputs['Color'].links):
                nt.links.new(rgb.outputs[0], lk.to_socket)
        elif n.type == 'GROUP' and n.node_tree is not None and _has_objinfo(n.node_tree):
            key = n.node_tree.name
            if key not in cache:
                cp = n.node_tree.copy()
                cp.name = f'{key}_{tag}'
                _bake_tree(cp, color, tag, cache)
                cache[key] = cp
            n.node_tree = cache[key]


_baked = {}


def baked_tint(mat, color):
    """Copy of tintable `mat` with `color` (linear RGB) baked in. Deduplicated per (mat, colour)."""
    key = (mat.name, tuple(round(c, 3) for c in color[:3]))
    if key in _baked:
        return _baked[key]
    tag = 't%02x%02x%02x' % tuple(int(max(0, min(1, c)) ** (1 / 2.2) * 255) for c in color[:3])
    m = mat.copy()
    m.name = f'{mat.name}_{tag}'
    _bake_tree(m.node_tree, color, tag, {})
    m['baked_tint'] = list(color[:3])
    m.diffuse_color = (*color[:3], 1.0)
    _baked[key] = m
    return m


def bake_collection_tints(colls):
    """Swap tintable library materials for baked copies on every object in the given collections."""
    n = 0
    for c in colls:
        for o in c.all_objects:
            if o.type != 'MESH':
                continue
            for slot in o.material_slots:
                m = slot.material
                if m is None or m.name not in common.TINTABLE:
                    continue
                if not _has_objinfo(m.node_tree):
                    continue
                o.data.materials[slot.slot_index] = baked_tint(m, tuple(o.color))
                n += 1
    return n
