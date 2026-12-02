"""Node-building helpers + shared node groups for the material library.

Executed inside Blender (live or headless). Builds:
  NG_TriCoords  object-space triplanar ("box") projection coordinates + blend weights
  NG_TriMix     blends three flat image samples with those weights
  NG_TriNormal  turns three tangent-space (OpenGL) normal-map samples into a world normal (UDN blend)
  NG_Macro      large-scale (5-20 m) value / roughness breakup
  NG_Waterline  world-height waterline: algae/wet band, salt+barnacle band, vertical drip streaks
  NG_Paint      tint from Object Info > Color over a substrate: grain, sun fade, chips
"""
import bpy

# ----------------------------------------------------------------------------- builder
class B:
    def __init__(self, tree):
        self.t = tree
        self.nodes = tree.nodes
        self.links = tree.links

    def node(self, typ, **kw):
        n = self.nodes.new(typ)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def link(self, a, b):
        self.links.new(a, b)

    def set(self, sock, val):
        if val is None:
            return
        if isinstance(val, bpy.types.NodeSocket):
            self.link(val, sock)
            return
        if sock.type == 'RGBA' and isinstance(val, (int, float)):
            val = (val, val, val, 1.0)
        elif sock.type == 'RGBA' and len(val) == 3:
            val = (val[0], val[1], val[2], 1.0)
        elif sock.type == 'VECTOR' and isinstance(val, (int, float)):
            val = (val, val, val)
        sock.default_value = val

    # scalar math -------------------------------------------------------------
    def math(self, op, a, b=None, c=None, clamp=False):
        n = self.node('ShaderNodeMath', operation=op, use_clamp=clamp)
        self.set(n.inputs[0], a)
        if b is not None:
            self.set(n.inputs[1], b)
        if c is not None:
            self.set(n.inputs[2], c)
        return n.outputs[0]

    def add(self, a, b): return self.math('ADD', a, b)
    def sub(self, a, b): return self.math('SUBTRACT', a, b)
    def mul(self, a, b): return self.math('MULTIPLY', a, b)
    def lerp(self, a, b, f):  # a + f*(b-a)
        return self.math('MULTIPLY_ADD', f, self.sub(b, a), a)

    def vmath(self, op, a, b=None, c=None, scale=None):
        n = self.node('ShaderNodeVectorMath', operation=op)
        self.set(n.inputs[0], a)
        if b is not None:
            self.set(n.inputs[1], b)
        if c is not None:
            self.set(n.inputs[2], c)
        if scale is not None:
            self.set(n.inputs['Scale'], scale)
        if op in ('DOT_PRODUCT', 'LENGTH', 'DISTANCE'):
            return n.outputs['Value']
        return n.outputs['Vector']

    def combine(self, x, y, z):
        n = self.node('ShaderNodeCombineXYZ')
        for i, v in enumerate((x, y, z)):
            self.set(n.inputs[i], v)
        return n.outputs[0]

    def separate(self, v):
        n = self.node('ShaderNodeSeparateXYZ')
        self.set(n.inputs[0], v)
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def maprange(self, v, fmin, fmax, tmin=0.0, tmax=1.0, interp='LINEAR', clamp=True):
        n = self.node('ShaderNodeMapRange', interpolation_type=interp, clamp=clamp)
        self.set(n.inputs['Value'], v)
        self.set(n.inputs['From Min'], fmin)
        self.set(n.inputs['From Max'], fmax)
        self.set(n.inputs['To Min'], tmin)
        self.set(n.inputs['To Max'], tmax)
        return n.outputs[0]

    def smooth(self, v, a, b):
        return self.maprange(v, a, b, 0.0, 1.0, 'SMOOTHSTEP')

    # colour ------------------------------------------------------------------
    def mixc(self, fac, a, b, blend='MIX', clamp=False):
        n = self.node('ShaderNodeMix', data_type='RGBA', blend_type=blend, clamp_result=clamp)
        ins = {s.identifier: s for s in n.inputs}
        self.set(ins['Factor_Float'], fac)
        self.set(ins['A_Color'], a)
        self.set(ins['B_Color'], b)
        return [s for s in n.outputs if s.identifier == 'Result_Color'][0]

    def mixf(self, fac, a, b):
        n = self.node('ShaderNodeMix', data_type='FLOAT')
        ins = {s.identifier: s for s in n.inputs}
        self.set(ins['Factor_Float'], fac)
        self.set(ins['A_Float'], a)
        self.set(ins['B_Float'], b)
        return [s for s in n.outputs if s.identifier == 'Result_Float'][0]

    def hsv(self, col, h=0.5, s=1.0, v=1.0):
        n = self.node('ShaderNodeHueSaturation')
        self.set(n.inputs['Hue'], h)
        self.set(n.inputs['Saturation'], s)
        self.set(n.inputs['Value'], v)
        self.set(n.inputs['Color'], col)
        return n.outputs[0]

    def bw(self, col):
        n = self.node('ShaderNodeRGBToBW')
        self.set(n.inputs[0], col)
        return n.outputs[0]

    def contrast(self, col, bright=0.0, con=0.0):
        n = self.node('ShaderNodeBrightContrast')
        self.set(n.inputs['Color'], col)
        self.set(n.inputs['Bright'], bright)
        self.set(n.inputs['Contrast'], con)
        return n.outputs[0]

    # textures ----------------------------------------------------------------
    def noise(self, vec, scale=1.0, detail=2.0, rough=0.5, dist=0.0, dims='3D', out='Factor', lac=2.0):
        n = self.node('ShaderNodeTexNoise')
        n.noise_dimensions = dims
        self.set(n.inputs['Vector'], vec)
        self.set(n.inputs['Scale'], scale)
        self.set(n.inputs['Detail'], detail)
        self.set(n.inputs['Roughness'], rough)
        self.set(n.inputs['Distortion'], dist)
        self.set(n.inputs['Lacunarity'], lac)
        return n.outputs[out]

    def voronoi(self, vec, scale=1.0, feature='F1', out='Distance', rand=1.0, metric='EUCLIDEAN'):
        n = self.node('ShaderNodeTexVoronoi', feature=feature, distance=metric)
        self.set(n.inputs['Vector'], vec)
        self.set(n.inputs['Scale'], scale)
        if 'Randomness' in n.inputs:
            self.set(n.inputs['Randomness'], rand)
        return n.outputs[out]

    def group(self, ng, **inputs):
        n = self.node('ShaderNodeGroup')
        n.node_tree = ng
        for k, v in inputs.items():
            self.set(n.inputs[k.replace('_', ' ')], v)
        return n


def new_group(name, inputs, outputs):
    """inputs/outputs: list of (name, socket_type, default)"""
    old = bpy.data.node_groups.get(name)
    if old:
        bpy.data.node_groups.remove(old)
    ng = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    for nm, st, dv in inputs:
        s = ng.interface.new_socket(nm, in_out='INPUT', socket_type=st)
        if dv is not None:
            s.default_value = dv
    for nm, st, dv in outputs:
        ng.interface.new_socket(nm, in_out='OUTPUT', socket_type=st)
    b = B(ng)
    gi = b.node('NodeGroupInput')
    go = b.node('NodeGroupOutput')
    return ng, b, gi, go


def layout(tree):
    """cheap auto layout: columns by link depth"""
    nodes = list(tree.nodes)
    depth = {n: 0 for n in nodes}
    for _ in range(60):
        changed = False
        for l in tree.links:
            d = depth[l.from_node] + 1
            if depth[l.to_node] < d:
                depth[l.to_node] = d
                changed = True
        if not changed:
            break
    cols = {}
    for n in nodes:
        cols.setdefault(depth[n], []).append(n)
    for d, ns in cols.items():
        for i, n in enumerate(ns):
            n.location = (d * 230, -i * 190)


F = 'NodeSocketFloat'
V = 'NodeSocketVector'
C = 'NodeSocketColor'


def _signs(b, nrm):
    nx, ny, nz = b.separate(nrm)
    sg = lambda c: b.math('SUBTRACT', b.mul(b.math('GREATER_THAN', c, 0.0), 2.0), 1.0)
    return (nx, ny, nz), (sg(nx), sg(ny), sg(nz))


def _weights(b, nrm, k):
    a = b.vmath('ABSOLUTE', nrm)
    ax, ay, az = b.separate(a)
    px, py, pz = (b.math('POWER', c, k) for c in (ax, ay, az))
    s = b.add(b.add(px, py), b.add(pz, 1e-6))
    return b.combine(b.math('DIVIDE', px, s), b.math('DIVIDE', py, s), b.math('DIVIDE', pz, s))


# ----------------------------------------------------------------------------- NG_TriCoords
def build_tricoords():
    ng, b, gi, go = new_group('NG_TriCoords',
        [('Scale', F, 1.0), ('Rot Top', F, 0.0), ('Rot Side', F, 0.0), ('Sharpness', F, 8.0), ('Offset', V, None)],
        [('UV X', V, None), ('UV Y', V, None), ('UV Z', V, None), ('Weights', V, None)])
    tc = b.node('ShaderNodeTexCoord')
    p = b.vmath('ADD', tc.outputs['Object'], gi.outputs['Offset'])
    inv = b.math('DIVIDE', 1.0, gi.outputs['Scale'])
    p = b.vmath('SCALE', p, scale=inv)
    px, py, pz = b.separate(p)
    (_, _, _), (sx, sy, sz) = _signs(b, tc.outputs['Normal'])

    def rot(u, v, r):
        u2 = b.lerp(u, v, r)
        v2 = b.lerp(v, b.mul(u, -1.0), r)
        return b.combine(u2, v2, 0.0)

    rs, rt = gi.outputs['Rot Side'], gi.outputs['Rot Top']
    b.link(rot(b.mul(py, sx), pz, rs), go.inputs['UV X'])
    b.link(rot(b.mul(px, b.mul(sy, -1.0)), pz, rs), go.inputs['UV Y'])
    b.link(rot(px, b.mul(py, sz), rt), go.inputs['UV Z'])
    b.link(_weights(b, tc.outputs['Normal'], gi.outputs['Sharpness']), go.inputs['Weights'])
    layout(ng)
    return ng


# ----------------------------------------------------------------------------- NG_TriMix
def build_trimix():
    ng, b, gi, go = new_group('NG_TriMix',
        [('Weights', V, None), ('X', C, (0.5, 0.5, 0.5, 1)), ('Y', C, (0.5, 0.5, 0.5, 1)), ('Z', C, (0.5, 0.5, 0.5, 1))],
        [('Color', C, None)])
    wx, wy, wz = b.separate(gi.outputs['Weights'])
    a = b.vmath('SCALE', gi.outputs['X'], scale=wx)
    a = b.vmath('MULTIPLY_ADD', gi.outputs['Y'], b.combine(wy, wy, wy), a)
    a = b.vmath('MULTIPLY_ADD', gi.outputs['Z'], b.combine(wz, wz, wz), a)
    b.link(a, go.inputs['Color'])
    layout(ng)
    return ng


# ----------------------------------------------------------------------------- NG_TriNormal
def build_trinormal():
    ng, b, gi, go = new_group('NG_TriNormal',
        [('Weights', V, None), ('X', C, (0.5, 0.5, 1, 1)), ('Y', C, (0.5, 0.5, 1, 1)), ('Z', C, (0.5, 0.5, 1, 1)),
         ('Strength', F, 1.0), ('Rot Top', F, 0.0), ('Rot Side', F, 0.0)],
        [('Normal', V, None)])
    tc = b.node('ShaderNodeTexCoord')
    N = tc.outputs['Normal']
    (_, _, _), (sx, sy, sz) = _signs(b, N)
    wx, wy, wz = b.separate(gi.outputs['Weights'])
    rs, rt = gi.outputs['Rot Side'], gi.outputs['Rot Top']
    zero = 0.0
    frames = [
        (gi.outputs['X'], (zero, sx, zero), (zero, zero, 1.0), rs, wx),
        (gi.outputs['Y'], (b.mul(sy, -1.0), zero, zero), (zero, zero, 1.0), rs, wy),
        (gi.outputs['Z'], (1.0, zero, zero), (zero, sz, zero), rt, wz),
    ]
    acc = N
    for col, T, Bt, r, w in frames:
        T = b.combine(*T)
        Bt = b.combine(*Bt)
        T2 = b.vmath('ADD', T, b.vmath('SCALE', b.vmath('SUBTRACT', Bt, T), scale=r))
        B2 = b.vmath('ADD', Bt, b.vmath('SCALE', b.vmath('SUBTRACT', b.vmath('SCALE', T, scale=-1.0), Bt), scale=r))
        n = b.vmath('MULTIPLY_ADD', col, (2.0, 2.0, 2.0), (-1.0, -1.0, -1.0))
        nx, ny, _ = b.separate(n)
        k = b.mul(w, gi.outputs['Strength'])
        pert = b.vmath('ADD', b.vmath('SCALE', T2, scale=nx), b.vmath('SCALE', B2, scale=ny))
        acc = b.vmath('ADD', acc, b.vmath('SCALE', pert, scale=k))
    acc = b.vmath('NORMALIZE', acc)
    vt = b.node('ShaderNodeVectorTransform', vector_type='NORMAL', convert_from='OBJECT', convert_to='WORLD')
    b.link(acc, vt.inputs['Vector'])  # 5.3: inputs[0] is a hidden 'LightIndex' socket
    b.link(b.vmath('NORMALIZE', vt.outputs[0]), go.inputs['Normal'])
    layout(ng)
    return ng


# ----------------------------------------------------------------------------- NG_Macro
def build_macro():
    ng, b, gi, go = new_group('NG_Macro',
        [('Color', C, (0.5, 0.5, 0.5, 1)), ('Roughness', F, 0.5), ('Value Amount', F, 0.08),
         ('Rough Amount', F, 0.06), ('Scale', F, 10.0), ('Hue Amount', F, 0.02)],
        [('Color', C, None), ('Roughness', F, None), ('Mask', F, None)])
    tc = b.node('ShaderNodeTexCoord')
    geo = b.node('ShaderNodeNewGeometry')
    # world-space so neighbouring objects share the same breakup
    p = b.vmath('SCALE', geo.outputs['Position'], scale=b.math('DIVIDE', 1.0, gi.outputs['Scale']))
    n1 = b.noise(p, 1.0, 4.0, 0.55)
    n2 = b.noise(b.vmath('ADD', p, (13.7, 5.1, 2.3)), 1.7, 3.0, 0.5)
    n3 = b.noise(b.vmath('SCALE', p, scale=4.0), 1.0, 3.0, 0.5)   # 2-5 m mottling
    s1 = b.mul(b.sub(n1, 0.5), 2.0)
    s3 = b.mul(b.sub(n3, 0.5), 2.0)
    s = b.add(b.mul(s1, 0.7), b.mul(s3, 0.3))
    gain = b.add(1.0, b.mul(s, gi.outputs['Value Amount']))
    col = b.vmath('SCALE', gi.outputs['Color'], scale=gain)
    col = b.hsv(col, b.add(0.5, b.mul(b.sub(n2, 0.5), gi.outputs['Hue Amount'])), 1.0, 1.0)
    b.link(col, go.inputs['Color'])
    r = b.math('ADD', gi.outputs['Roughness'], b.mul(b.mul(b.sub(n2, 0.5), 2.0), gi.outputs['Rough Amount']), clamp=True)
    b.link(r, go.inputs['Roughness'])
    b.link(n1, go.inputs['Mask'])
    layout(ng)
    return ng


# ----------------------------------------------------------------------------- NG_Waterline
def build_waterline():
    ng, b, gi, go = new_group('NG_Waterline',
        [('Color', C, (0.5, 0.5, 0.5, 1)), ('Roughness', F, 0.7), ('Height', F, 0.0),
         ('Algae Color', C, (0.022, 0.03, 0.012, 1)), ('Salt Color', C, (0.72, 0.71, 0.66, 1)),
         ('Wet Darken', F, 0.4), ('Salt Amount', F, 0.7), ('Drip Amount', F, 0.5), ('Drip Color', C, (0.16, 0.14, 0.11, 1)),
         ('Water Z', F, 0.0), ('Wet Top', F, 0.5), ('Salt Top', F, 1.2), ('Barnacles', F, 1.0)],
        [('Color', C, None), ('Roughness', F, None), ('Height', F, None), ('Wet', F, None)])
    geo = b.node('ShaderNodeNewGeometry')
    P = geo.outputs['Position']
    px, py, pz = b.separate(P)
    z = b.sub(pz, gi.outputs['Water Z'])
    # noisy band edges
    e1 = b.noise(b.vmath('SCALE', P, scale=0.9), 1.0, 3.0, 0.6)
    e2 = b.noise(b.vmath('SCALE', P, scale=14.0), 1.0, 3.0, 0.65)
    zn = b.add(z, b.add(b.mul(b.sub(e1, 0.5), 0.35), b.mul(b.sub(e2, 0.5), 0.16)))
    wt = gi.outputs['Wet Top']
    st = gi.outputs['Salt Top']
    wet = b.math('SUBTRACT', 1.0, b.smooth(zn, b.sub(wt, 0.025), b.add(wt, 0.025)))
    # algae: patchy, strongest in the intertidal zone, dark below
    an = b.noise(b.vmath('SCALE', P, scale=3.0), 1.0, 5.0, 0.65)
    algae = b.mul(wet, b.maprange(an, 0.35, 0.62, 0.35, 1.0))
    base = gi.outputs['Color']
    dark = b.vmath('SCALE', base, scale=gi.outputs['Wet Darken'])
    algc = b.vmath('MULTIPLY', gi.outputs['Algae Color'], b.combine(*(b.maprange(an, 0.2, 0.8, 0.6, 1.5),) * 3))
    wetc = b.mixc(b.mul(algae, 0.85), dark, algc)
    # thin darker line right at the top of the wet zone (fresh wet)
    col = b.mixc(wet, base, wetc)
    # salt / barnacle band
    salt_band = b.mul(b.smooth(zn, b.sub(wt, 0.02), b.add(wt, 0.06)),
                      b.math('SUBTRACT', 1.0, b.smooth(zn, b.sub(st, 0.3), b.add(st, 0.1))))
    sn = b.noise(b.vmath('SCALE', P, scale=2.5), 1.0, 6.0, 0.7)
    sfine = b.noise(b.vmath('SCALE', P, scale=25.0), 1.0, 4.0, 0.6)
    salt = b.mul(b.mul(salt_band, b.maprange(b.add(b.mul(sn, 0.7), b.mul(sfine, 0.3)), 0.32, 0.6, 0.3, 1.0)),
                 gi.outputs['Salt Amount'])
    col = b.mixc(salt, col, gi.outputs['Salt Color'])
    # barnacles: small crusty spots in the lower salt band
    vor = b.voronoi(b.vmath('SCALE', P, scale=1.0), 55.0, 'F1', 'Distance')
    spot = b.math('SUBTRACT', 1.0, b.smooth(vor, 0.12, 0.38))
    barn_band = b.mul(b.smooth(zn, b.sub(wt, 0.05), b.add(wt, 0.08)),
                      b.math('SUBTRACT', 1.0, b.smooth(zn, b.add(wt, 0.18), b.add(wt, 0.45))))
    bmask = b.mul(b.mul(spot, barn_band), b.mul(b.maprange(sn, 0.35, 0.6), gi.outputs['Barnacles']))
    col = b.mixc(b.mul(bmask, 0.85), col, (0.55, 0.53, 0.47, 1))
    # vertical drip streaks: noise stretched strongly along Z
    sp = b.combine(b.mul(px, 9.0), b.mul(py, 9.0), b.mul(pz, 0.35))
    dn = b.noise(sp, 1.0, 4.0, 0.6)
    dn2 = b.noise(b.combine(b.mul(px, 2.5), b.mul(py, 2.5), b.mul(pz, 0.12)), 1.0, 2.0, 0.5)
    drip = b.mul(b.mul(b.maprange(dn, 0.46, 0.68), b.maprange(dn2, 0.3, 0.6, 0.25, 1.0)), gi.outputs['Drip Amount'])
    drip = b.math('MINIMUM', b.mul(drip, b.math('SUBTRACT', 1.0, wet)), 1.0)
    col = b.mixc(b.mul(drip, 0.7), col, b.vmath('MULTIPLY', col, b.vmath('ADD', gi.outputs['Drip Color'], (0.25, 0.25, 0.25))))
    col = b.mixc(b.mul(drip, 0.3), col, gi.outputs['Drip Color'])
    b.link(col, go.inputs['Color'])
    # roughness: wet zone glossy, salt crust chalky
    r = gi.outputs['Roughness']
    r = b.lerp(r, b.maprange(an, 0.3, 0.7, 0.22, 0.45), wet)
    r = b.lerp(r, 0.92, salt)
    r = b.lerp(r, 0.85, bmask)
    b.link(r, go.inputs['Roughness'])
    h = b.add(gi.outputs['Height'], b.add(b.mul(bmask, 0.6), b.mul(algae, b.mul(an, 0.3))))
    b.link(h, go.inputs['Height'])
    b.link(wet, go.inputs['Wet'])
    layout(ng)
    return ng


# ----------------------------------------------------------------------------- NG_Paint
def build_paint():
    ng, b, gi, go = new_group('NG_Paint',
        [('Substrate', C, (0.3, 0.3, 0.3, 1)), ('Grain', F, 1.0), ('Grain Amount', F, 0.6),
         ('Paint Albedo', F, 0.84), ('Fade Amount', F, 0.5), ('Chip Amount', F, 0.25),
         ('Chip Scale', F, 6.0), ('Paint Roughness', F, 0.55), ('Substrate Roughness', F, 0.8),
         ('Dirt Amount', F, 0.3)],
        [('Color', C, None), ('Roughness', F, None), ('Paint', F, None), ('Height', F, None)])
    oi = b.node('ShaderNodeObjectInfo')
    geo = b.node('ShaderNodeNewGeometry')
    P = geo.outputs['Position']  # world space: weathering continuous across split meshes, different per instance
    tint = oi.outputs['Color']
    # base paint: tint * albedo, modulated by the texture's own value variation (grain/AO)
    g = b.lerp(1.0, gi.outputs['Grain'], gi.outputs['Grain Amount'])
    paint = b.vmath('SCALE', tint, scale=b.mul(gi.outputs['Paint Albedo'], g))
    # sun fade -> chalky: desaturate + lift toward pale, patchy at ~1-3 m with fine streaks
    fn = b.noise(b.vmath('SCALE', P, scale=0.6), 1.0, 4.0, 0.6)
    fn2 = b.noise(b.combine(*(lambda s: (b.mul(s[0], 3.0), b.mul(s[1], 3.0), b.mul(s[2], 0.8)))(b.separate(P))), 1.0, 3.0, 0.6)
    fade = b.mul(b.maprange(b.add(b.mul(fn, 0.7), b.mul(fn2, 0.3)), 0.3, 0.75, 0.25, 1.0), gi.outputs['Fade Amount'])
    lum = b.bw(paint)
    chalk = b.mixc(0.4, b.combine(lum, lum, lum), (0.8, 0.79, 0.76, 1))
    chalk = b.mixc(0.45, paint, chalk)
    paint = b.mixc(fade, paint, chalk)
    # dirt: slight darkening in large patches + lower parts get grime (object-space z)
    dn = b.noise(b.vmath('SCALE', P, scale=1.3), 1.0, 5.0, 0.65)
    dirt = b.mul(b.maprange(dn, 0.45, 0.75), gi.outputs['Dirt Amount'])
    paint = b.mixc(b.mul(dirt, 0.5), paint, b.vmath('MULTIPLY', paint, (0.62, 0.58, 0.52)))
    # chips: fine noise thresholded, clustered by a large noise
    cs = gi.outputs['Chip Scale']
    cn = b.noise(b.vmath('SCALE', P, scale=cs), 1.0, 8.0, 0.68, dist=0.15)
    cl = b.noise(b.vmath('SCALE', P, scale=b.mul(cs, 0.12)), 1.0, 3.0, 0.5)
    thr = b.sub(0.74, b.mul(b.mul(gi.outputs['Chip Amount'], 0.7), b.maprange(cl, 0.3, 0.7, 0.0, 1.25)))
    chip = b.smooth(cn, thr, b.add(thr, 0.02))
    chip = b.math('MINIMUM', chip, 1.0)
    paint_mask = b.sub(1.0, chip)
    col = b.mixc(chip, paint, gi.outputs['Substrate'])
    b.link(col, go.inputs['Color'])
    r = b.lerp(gi.outputs['Paint Roughness'], 0.85, b.mul(fade, 0.7))
    r = b.lerp(r, gi.outputs['Substrate Roughness'], chip)
    b.link(r, go.inputs['Roughness'])
    b.link(paint_mask, go.inputs['Paint'])
    b.link(b.mul(paint_mask, 1.0), go.inputs['Height'])
    layout(ng)
    return ng


def build_all_groups():
    return dict(tri=build_tricoords(), mix=build_trimix(), nrm=build_trinormal(),
                macro=build_macro(), water=build_waterline(), paint=build_paint())
