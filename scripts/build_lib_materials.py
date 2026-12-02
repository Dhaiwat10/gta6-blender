"""Builds the shared PBR material library (spec section 6) in the CURRENT Blender session.

Prerequisite: the Poly Haven 2k texture sets listed in TEX below are already loaded as images
named <id>_Diffuse / _Rough / _nor_gl / _Displacement / _Metal (MCP import_asset does that),
or the session was opened from assets/lib_materials.blend (images packed there).

Run inside Blender:
    exec(open(ROOT + "/scripts/build_lib_materials.py").read())
then write the library with write_library() (bottom of file).

Every material works on any mesh without UVs: object-space triplanar projection in metres
(NG_TriCoords + 3 FLAT Image Texture samples per map + NG_TriMix / NG_TriNormal).
"""
import bpy, os, numpy as np

_here = os.path.dirname(os.path.abspath(__file__)) if '__file__' in globals() else None
ROOT = globals().get('ROOT') or os.path.dirname(_here)
exec(open(os.path.join(ROOT, 'scripts', 'lib_nodes.py')).read(), globals())

G = build_all_groups()

# Poly Haven id -> real-world tile size used (m)
TEX = {
    'sand_03': 2.0, 'rocks_ground_09': 1.8, 'coral_ground_02': 2.0, 'asphalt_02': 3.0,
    'concrete_wall_009': 1.805, 'concrete_wall_007': 2.16, 'wood_planks_grey': 0.70,
    'weathered_plank_siding': 1.68, 'corrugated_iron': 1.12, 'rusty_metal_05': 1.25,
    'green_metal_rust': 1.0, 'reed_roof_04': 3.2, 'palm_tree_bark': 1.3, 'rough_wood': 0.65,
    'painted_plaster_wall': 2.0,
}

_lum_cache = {}
def lin_lum_mean(img_name):
    """mean linear luminance of an image (sRGB-decoded)"""
    if img_name in _lum_cache:
        return _lum_cache[img_name]
    im = bpy.data.images[img_name]
    w, h = im.size
    a = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(a)
    a = a.reshape(-1, 4)[::7, :3]
    if im.colorspace_settings.name.lower().startswith('srgb') and not im.is_float:
        a = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    l = float((a @ np.array([0.2126, 0.7152, 0.0722], np.float32)).mean())
    _lum_cache[img_name] = l
    return l


def new_mat(name):
    old = bpy.data.materials.get(name)
    if old:
        old.name = name + '__old'
        bpy.data.materials.remove(old)
    m = bpy.data.materials.new(name)
    m.use_fake_user = True
    m.node_tree.nodes.clear()
    for attr, val in (('displacement_method', 'BUMP'),):
        try:
            setattr(m, attr, val)
        except Exception:
            pass
    try:
        m.cycles.displacement_method = 'BUMP'
    except Exception:
        pass
    return m, B(m.node_tree)


def triplanar(b, base, size, rot_top=0.0, rot_side=0.0, sharp=8.0, maps=('Diffuse', 'Rough', 'nor_gl', 'Displacement', 'Metal'),
              nstrength=1.0, interp='Linear', offset=(0.37, 0.53, 0.29)):
    # offset (in tiles) keeps texture borders / sheet laps / formwork joints away from object origins
    tri = b.group(G['tri'], Scale=size, Rot_Top=rot_top, Rot_Side=rot_side, Sharpness=sharp,
                  Offset=tuple(o * size for o in offset))
    out = {'tri': tri}
    for m in maps:
        img = bpy.data.images.get(f'{base}_{m}')
        if img is None:
            continue
        smp = []
        for ax in ('UV X', 'UV Y', 'UV Z'):
            t = b.node('ShaderNodeTexImage', image=img, projection='FLAT', interpolation=interp, extension='REPEAT')
            b.link(tri.outputs[ax], t.inputs['Vector'])
            smp.append(t.outputs['Color'])
        if m == 'nor_gl':
            g = b.group(G['nrm'], Strength=nstrength, Rot_Top=rot_top, Rot_Side=rot_side)
        else:
            g = b.group(G['mix'])
        b.link(tri.outputs['Weights'], g.inputs['Weights'])
        for s, k in zip(smp, ('X', 'Y', 'Z')):
            b.link(s, g.inputs[k])
        out[m] = g.outputs[0]
    return out


def grade(b, col, img_name, target, tint=(1, 1, 1), sat=0.5, con=0.0):
    """desaturate, then scale so the mean linear luminance hits `target`, tinted."""
    L = lin_lum_mean(img_name) if img_name else 0.5
    c = b.hsv(col, 0.5, sat, 1.0)
    if con:
        c = b.contrast(c, 0.0, con)
    tl = 0.2126 * tint[0] + 0.7152 * tint[1] + 0.0722 * tint[2]
    g = target / max(L, 1e-4) / tl
    return b.mixc(1.0, c, (tint[0] * g, tint[1] * g, tint[2] * g, 1), blend='MULTIPLY')


def macro(b, col, rough, val=0.08, ramt=0.06, scale=10.0, hue=0.015):
    g = b.group(G['macro'], Color=col, Roughness=rough, Value_Amount=val, Rough_Amount=ramt, Scale=scale, Hue_Amount=hue)
    return g.outputs['Color'], g.outputs['Roughness'], g.outputs['Mask']


def finish(b, col, rough, normal=None, height=None, bump_dist=0.005, bump_strength=1.0, metallic=0.0, **extra):
    p = b.node('ShaderNodeBsdfPrincipled')
    b.set(p.inputs['Base Color'], col)
    b.set(p.inputs['Roughness'], rough)
    b.set(p.inputs['Metallic'], metallic)
    nrm = normal
    if height is not None:
        bp = b.node('ShaderNodeBump')
        b.set(bp.inputs['Height'], height)
        b.set(bp.inputs['Distance'], bump_dist)
        b.set(bp.inputs['Strength'], bump_strength)
        if normal is not None:
            b.link(normal, bp.inputs['Normal'])
        nrm = bp.outputs['Normal']
    if nrm is not None:
        b.link(nrm, p.inputs['Normal'])
    for k, v in extra.items():
        b.set(p.inputs[k.replace('_', ' ')], v)
    o = b.node('ShaderNodeOutputMaterial', target='ALL')
    b.link(p.outputs[0], o.inputs['Surface'])
    layout(b.t)
    return p


def rough_remap(b, r, lo, hi):
    return b.maprange(b.bw(r) if r.type == 'RGBA' else r, 0.0, 1.0, lo, hi)


def waterline(b, col, rough, height, **kw):
    g = b.group(G['water'], Color=col, Roughness=rough, Height=height,
                **{k: v for k, v in kw.items()})
    return g.outputs['Color'], g.outputs['Roughness'], g.outputs['Height']


# =============================================================================== textured, ground
def mat_sand():
    m, b = new_mat('M_Sand_Beach')
    t = triplanar(b, 'sand_03', TEX['sand_03'], nstrength=0.8)
    col = grade(b, t['Diffuse'], 'sand_03_Diffuse', 0.58, (1.0, 0.90, 0.74), sat=0.30, con=0.0)
    r = rough_remap(b, t['Rough'], 0.72, 0.95)
    tc = b.node('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    gc = b.voronoi(P, 380.0, 'F1', 'Color')          # ~2.5 mm grains, random colour per grain
    gr, gg, _ = b.separate(gc)
    col = b.vmath('SCALE', col, scale=b.maprange(gr, 0.0, 1.0, 0.84, 1.12))
    col = b.mixc(b.mul(b.smooth(gg, 0.93, 0.95), 0.6), col, b.vmath('MULTIPLY', col, (0.45, 0.42, 0.38)))  # dark mineral grains
    col = b.mixc(b.mul(b.smooth(gg, 0.02, 0.0), 0.5), col, (0.78, 0.62, 0.55, 1))  # pink coral bits
    mot = b.noise(b.vmath('SCALE', P, scale=4.0), 1.0, 4.0, 0.6)
    col = b.vmath('SCALE', col, scale=b.maprange(mot, 0.3, 0.7, 0.93, 1.06))
    col, r, _ = macro(b, col, r, 0.07, 0.05, 12.0)
    finish(b, col, r, t['nor_gl'], b.bw(t['Displacement']), 0.012, 0.6, Specular_IOR_Level=0.4)


def mat_gravel():
    m, b = new_mat('M_Limestone_Gravel')
    t = triplanar(b, 'rocks_ground_09', TEX['rocks_ground_09'], nstrength=1.0)
    col = grade(b, t['Diffuse'], 'rocks_ground_09_Diffuse', 0.56, (1.0, 0.975, 0.93), sat=0.15, con=-0.05)
    r = rough_remap(b, t['Rough'], 0.8, 1.0)
    col, r, _ = macro(b, col, r, 0.08, 0.04, 9.0)
    finish(b, col, r, t['nor_gl'], b.bw(t['Displacement']), 0.025, 0.8)


def mat_coral():
    m, b = new_mat('M_Coral_Rock')
    t = triplanar(b, 'coral_ground_02', TEX['coral_ground_02'], nstrength=1.2)
    col = grade(b, t['Diffuse'], 'coral_ground_02_Diffuse', 0.36, (1.0, 0.93, 0.82), sat=0.4, con=-0.1)
    r = rough_remap(b, t['Rough'], 0.78, 1.0)
    col, r, _ = macro(b, col, r, 0.12, 0.05, 6.0, 0.02)
    h = b.bw(t['Displacement'])
    col, r, h = waterline(b, col, r, h, Wet_Darken=0.35, Drip_Amount=0.35, Salt_Amount=0.6, Barnacles=1.0)
    finish(b, col, r, t['nor_gl'], h, 0.04, 0.8)


def mat_asphalt():
    m, b = new_mat('M_Asphalt')
    t = triplanar(b, 'asphalt_02', TEX['asphalt_02'], nstrength=1.0)
    col = grade(b, t['Diffuse'], 'asphalt_02_Diffuse', 0.15, (1.0, 0.98, 0.95), sat=0.12, con=-0.05)
    r = rough_remap(b, t['Rough'], 0.72, 0.95)
    col, r, _ = macro(b, col, r, 0.12, 0.06, 8.0, 0.0)
    finish(b, col, r, t['nor_gl'], b.bw(t['Displacement']), 0.006, 0.7)


# =============================================================================== concrete
def mat_concrete_new():
    m, b = new_mat('M_Concrete_New')
    t = triplanar(b, 'concrete_wall_009', TEX['concrete_wall_009'], nstrength=0.7, offset=(0.5, 0.5, 0.31))
    col = grade(b, t['Diffuse'], 'concrete_wall_009_Diffuse', 0.40, (1.0, 0.95, 0.88), sat=0.4)
    r = rough_remap(b, t['Rough'], 0.68, 0.9)
    col, r, _ = macro(b, col, r, 0.08, 0.05, 7.0, 0.01)
    h = b.bw(t['Displacement'])
    col, r, h = waterline(b, col, r, h, Wet_Darken=0.36, Drip_Amount=0.55, Salt_Amount=0.6, Barnacles=0.6)
    finish(b, col, r, t['nor_gl'], h, 0.004, 0.7)


def mat_concrete_old():
    m, b = new_mat('M_Concrete_Old')
    t = triplanar(b, 'concrete_wall_007', TEX['concrete_wall_007'], nstrength=1.3)
    col = grade(b, t['Diffuse'], 'concrete_wall_007_Diffuse', 0.21, (1.0, 0.955, 0.89), sat=0.45, con=0.15)
    r = rough_remap(b, t['Rough'], 0.82, 1.0)
    geo = b.node('ShaderNodeNewGeometry')
    P = geo.outputs['Position']
    px, py, pz = b.separate(P)
    # big patchy weathering stains (dark grey-brown / greenish-black mildew)
    s1 = b.noise(b.vmath('SCALE', P, scale=0.45), 1.0, 6.0, 0.65)
    s2 = b.noise(b.vmath('SCALE', P, scale=1.6), 1.0, 5.0, 0.7)
    stain = b.maprange(b.add(b.mul(s1, 0.65), b.mul(s2, 0.35)), 0.45, 0.72)
    col = b.mixc(b.mul(stain, 0.75), col, b.vmath('MULTIPLY', col, (0.48, 0.47, 0.42)))
    mild = b.maprange(b.noise(b.vmath('SCALE', P, scale=2.2), 1.0, 6.0, 0.7), 0.58, 0.75)
    col = b.mixc(b.mul(mild, 0.6), col, (0.035, 0.04, 0.03, 1))
    # pale efflorescence / lime leaching patches
    eff = b.maprange(b.noise(b.vmath('ADD', b.vmath('SCALE', P, scale=1.1), (7.0, 3.0, 1.0)), 1.0, 5.0, 0.6), 0.62, 0.78)
    col = b.mixc(b.mul(eff, 0.5), col, (0.55, 0.54, 0.5, 1))
    # rust bleed: sparse vertical runs from spalled rebar, stretched in Z
    vcol = b.voronoi(b.combine(b.mul(px, 2.2), b.mul(py, 2.2), b.mul(pz, 0.28)), 1.0, 'F1', 'Color')
    vr, _, _ = b.separate(vcol)
    sel = b.smooth(vr, 0.86, 0.9)
    rn = b.noise(b.combine(b.mul(px, 14.0), b.mul(py, 14.0), b.mul(pz, 0.9)), 1.0, 4.0, 0.6)
    rust = b.mul(sel, b.maprange(rn, 0.42, 0.68))
    rust = b.mul(rust, b.maprange(b.noise(b.vmath('SCALE', P, scale=0.7), 1.0, 2.0, 0.5), 0.35, 0.6))
    rustc = b.mixc(b.maprange(rn, 0.4, 0.8), (0.16, 0.06, 0.02, 1), (0.30, 0.13, 0.05, 1))
    col = b.mixc(b.mul(rust, 0.8), col, rustc)
    # spalls: small exposed-aggregate patches (rougher, darker, bumpier)
    sp = b.maprange(b.noise(b.vmath('SCALE', P, scale=3.5), 1.0, 8.0, 0.7, dist=0.3), 0.66, 0.70)
    col = b.mixc(b.mul(sp, 0.6), col, b.vmath('MULTIPLY', col, (0.7, 0.68, 0.64)))
    col, r, _ = macro(b, col, r, 0.15, 0.04, 6.0, 0.02)
    h = b.sub(b.bw(t['Displacement']), b.mul(sp, 0.8))
    col, r, h = waterline(b, col, r, h, Wet_Darken=0.3, Drip_Amount=1.1, Salt_Amount=0.8, Barnacles=1.0,
                          Drip_Color=(0.12, 0.105, 0.085, 1))
    finish(b, col, r, t['nor_gl'], h, 0.012, 0.8)


# =============================================================================== wood
def plank_variation(b, tri, col, rough, planks_per_tile=5):
    """per-plank value/roughness jitter on top faces (image-u = across planks)."""
    u, v, _ = b.separate(tri.outputs['UV Z'])
    idx = b.add(b.math('FLOOR', b.mul(u, planks_per_tile)), b.mul(b.math('FLOOR', v), 17.0))
    wn = b.node('ShaderNodeTexWhiteNoise', noise_dimensions='1D')
    b.set(wn.inputs['W'], idx)
    rnd = wn.outputs['Value']
    _, _, wz = b.separate(tri.outputs['Weights'])
    amt = b.mul(b.sub(rnd, 0.5), wz)
    col = b.vmath('SCALE', col, scale=b.add(1.0, b.mul(amt, 0.35)))
    rough = b.math('ADD', rough, b.mul(amt, 0.12), clamp=True)
    return col, rough


def mat_wood_dock(name, rot_top):
    m, b = new_mat(name)
    t = triplanar(b, 'wood_planks_grey', TEX['wood_planks_grey'], rot_top=rot_top, rot_side=1.0, nstrength=1.0)
    col = grade(b, t['Diffuse'], 'wood_planks_grey_Diffuse', 0.21, (1.0, 0.975, 0.93), sat=0.35, con=0.05)
    r = rough_remap(b, t['Rough'], 0.7, 0.95)
    col, r = plank_variation(b, t['tri'], col, r, 5)
    col, r, _ = macro(b, col, r, 0.08, 0.04, 8.0, 0.01)
    finish(b, col, r, t['nor_gl'], b.bw(t['Displacement']), 0.004, 0.8)


def mat_wood_pile():
    m, b = new_mat('M_Wood_Pile')
    t = triplanar(b, 'rough_wood', TEX['rough_wood'], nstrength=1.2)
    col = grade(b, t['Diffuse'], 'rough_wood_Diffuse', 0.16, (1.0, 0.94, 0.84), sat=0.4)
    r = rough_remap(b, t['Rough'], 0.75, 1.0)
    col, r, _ = macro(b, col, r, 0.12, 0.04, 4.0, 0.02)
    h = b.bw(t['Displacement'])
    col, r, h = waterline(b, col, r, h, Wet_Darken=0.4, Drip_Amount=0.3, Salt_Amount=0.65, Barnacles=1.0)
    finish(b, col, r, t['nor_gl'], h, 0.01, 0.8)


def mat_bark_palm():
    m, b = new_mat('M_Bark_Palm')
    t = triplanar(b, 'palm_tree_bark', TEX['palm_tree_bark'], nstrength=1.0)
    col = grade(b, t['Diffuse'], 'palm_tree_bark_Diffuse', 0.27, (1.0, 0.95, 0.87), sat=0.5)
    r = rough_remap(b, t['Rough'], 0.78, 1.0)
    col, r, _ = macro(b, col, r, 0.10, 0.03, 3.0, 0.02)
    finish(b, col, r, t['nor_gl'], b.bw(t['Displacement']), 0.012, 0.8)


def mat_thatch():
    m, b = new_mat('M_Thatch')
    t = triplanar(b, 'reed_roof_04', TEX['reed_roof_04'], nstrength=1.3)
    col = grade(b, t['Diffuse'], 'reed_roof_04_Diffuse', 0.24, (1.0, 0.84, 0.60), sat=0.65)
    r = rough_remap(b, t['Rough'], 0.82, 1.0)
    col, r, mask = macro(b, col, r, 0.16, 0.03, 5.0, 0.03)
    # older grey weathered patches
    lum = b.bw(col)
    col = b.mixc(b.mul(b.maprange(mask, 0.5, 0.75), 0.5), col, b.combine(b.mul(lum, 0.85), b.mul(lum, 0.83), b.mul(lum, 0.8)))
    finish(b, col, r, t['nor_gl'], b.bw(t['Displacement']), 0.04, 0.8, Sheen_Weight=0.15)


# =============================================================================== metal
def lap_mask(b, uv, size, pitch_m, width_m, along_period_m):
    """1 near sheet side-laps (lines of constant image-u every pitch_m) and end-laps."""
    u, v, _ = b.separate(uv)
    um = b.mul(u, size)
    vm = b.mul(v, size)
    du = b.math('PINGPONG', um, pitch_m * 0.5)  # distance to nearest lap line (0 at lap)
    side = b.sub(1.0, b.smooth(du, width_m * 0.3, width_m))
    dv = b.math('PINGPONG', vm, along_period_m * 0.5)
    end = b.sub(1.0, b.smooth(dv, width_m * 0.3, width_m * 1.4))
    return b.math('MAXIMUM', side, end)


def mat_metal_corrugated(name, rot_top):
    m, b = new_mat(name)
    size = TEX['corrugated_iron']
    t = triplanar(b, 'corrugated_iron', size, rot_top=rot_top, rot_side=0.0, nstrength=1.0)
    col = grade(b, t['Diffuse'], 'corrugated_iron_Diffuse', 0.50, (0.98, 1.0, 1.0), sat=0.4)
    r = rough_remap(b, t['Rough'], 0.32, 0.72)
    tri = t['tri']
    wx, wy, wz = b.separate(tri.outputs['Weights'])
    lap = b.add(b.add(b.mul(lap_mask(b, tri.outputs['UV X'], size, 0.76, 0.045, 3.6), wx),
                      b.mul(lap_mask(b, tri.outputs['UV Y'], size, 0.76, 0.045, 3.6), wy)),
                b.mul(lap_mask(b, tri.outputs['UV Z'], size, 0.76, 0.045, 3.6), wz))
    tc = b.node('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    rn = b.noise(b.vmath('SCALE', P, scale=9.0), 1.0, 7.0, 0.7, dist=0.2)
    rn2 = b.noise(b.vmath('SCALE', P, scale=0.8), 1.0, 3.0, 0.5)
    rust = b.math('MAXIMUM', b.mul(b.mul(lap, b.maprange(rn, 0.42, 0.6)), b.maprange(rn2, 0.3, 0.65, 0.2, 1.0)),
                  b.mul(b.maprange(rn, 0.64, 0.72), b.maprange(rn2, 0.45, 0.7)))
    # dull white zinc oxide bloom
    zn = b.maprange(b.noise(b.vmath('SCALE', P, scale=2.0), 1.0, 5.0, 0.6), 0.55, 0.75)
    col = b.mixc(b.mul(zn, 0.35), col, (0.55, 0.56, 0.55, 1))
    rustc = b.mixc(b.maprange(rn, 0.3, 0.8), (0.12, 0.04, 0.012, 1), (0.32, 0.12, 0.04, 1))
    col = b.mixc(rust, col, rustc)
    met = b.mul(b.bw(t['Metal']), b.sub(1.0, b.math('MAXIMUM', rust, b.mul(zn, 0.4))))
    r = b.lerp(r, 0.92, rust)
    r = b.lerp(r, 0.7, b.mul(zn, 0.5))
    col, r, _ = macro(b, col, r, 0.08, 0.08, 6.0, 0.0)
    h = b.add(b.bw(t['Displacement']), b.mul(rust, 0.01))
    finish(b, col, r, t['nor_gl'], h, 0.01, 0.4, metallic=met)


def mat_metal_galvanized():
    m, b = new_mat('M_Metal_Galvanized')
    tc = b.node('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    # spangle crystals 1-3 cm
    vc = b.voronoi(P, 45.0, 'F1', 'Color')
    vr, vg, _ = b.separate(vc)
    base = b.vmath('SCALE', (0.60, 0.615, 0.625), scale=b.maprange(vr, 0.0, 1.0, 0.9, 1.06))
    r = b.maprange(vg, 0.0, 1.0, 0.26, 0.42)
    n1 = b.noise(b.vmath('SCALE', P, scale=1.5), 1.0, 6.0, 0.6)
    n2 = b.noise(b.vmath('SCALE', P, scale=6.0), 1.0, 6.0, 0.65)
    patina = b.maprange(b.add(b.mul(n1, 0.6), b.mul(n2, 0.4)), 0.4, 0.75)
    base = b.mixc(b.mul(patina, 0.5), base, (0.42, 0.43, 0.43, 1))
    r = b.lerp(r, 0.55, patina)
    white = b.maprange(n2, 0.66, 0.74)   # white rust
    base = b.mixc(white, base, (0.62, 0.62, 0.6, 1))
    r = b.lerp(r, 0.85, white)
    met = b.sub(1.0, b.mul(white, 0.9))
    col, r, _ = macro(b, base, r, 0.05, 0.05, 5.0, 0.0)
    h = b.add(b.mul(white, 0.4), b.mul(n2, 0.1))
    finish(b, col, r, None, h, 0.001, 0.3, metallic=met)


def mat_metal_rust():
    m, b = new_mat('M_Metal_Rust')
    t = triplanar(b, 'rusty_metal_05', TEX['rusty_metal_05'], nstrength=1.0)
    col = grade(b, t['Diffuse'], 'rusty_metal_05_Diffuse', 0.085, (1.0, 0.92, 0.85), sat=0.7)
    r = rough_remap(b, t['Rough'], 0.6, 1.0)
    col, r, _ = macro(b, col, r, 0.10, 0.04, 5.0, 0.01)
    h = b.bw(t['Displacement'])
    col, r, h = waterline(b, col, r, h, Wet_Darken=0.45, Drip_Amount=0.5, Salt_Amount=0.28, Barnacles=0.8,
                          Drip_Color=(0.2, 0.08, 0.03, 1))
    finish(b, col, r, t['nor_gl'], h, 0.004, 0.8)


# =============================================================================== tintable
def grain_of(b, col, img_name):
    """texture luminance normalised to mean 1 (keeps value variation / AO / grain)"""
    L = lin_lum_mean(img_name)
    return b.math('DIVIDE', b.bw(col), L)


def mat_wood_painted():
    m, b = new_mat('M_Wood_Painted')
    t = triplanar(b, 'weathered_plank_siding', TEX['weathered_plank_siding'], nstrength=1.0)
    bare = grade(b, t['Diffuse'], 'weathered_plank_siding_Diffuse', 0.16, (1.0, 0.97, 0.93), sat=0.18)
    grain = grain_of(b, t['Diffuse'], 'weathered_plank_siding_Diffuse')
    p = b.group(G['paint'], Substrate=bare, Grain=grain, Grain_Amount=0.55, Paint_Albedo=0.82, Fade_Amount=0.5,
                Chip_Amount=0.26, Chip_Scale=5.0, Paint_Roughness=0.62, Substrate_Roughness=0.88, Dirt_Amount=0.3)
    col, r, _ = macro(b, p.outputs['Color'], p.outputs['Roughness'], 0.05, 0.04, 6.0, 0.0)
    h = b.add(b.bw(t['Displacement']), b.mul(p.outputs['Height'], 0.03))
    finish(b, col, r, t['nor_gl'], h, 0.012, 0.8)


def mat_metal_painted():
    m, b = new_mat('M_Metal_Painted')
    t = triplanar(b, 'green_metal_rust', TEX['green_metal_rust'], nstrength=0.8)
    tc = b.node('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    rn = b.noise(b.vmath('SCALE', P, scale=20.0), 1.0, 6.0, 0.65)
    bare = b.mixc(b.maprange(rn, 0.35, 0.65), (0.22, 0.22, 0.21, 1), (0.16, 0.06, 0.02, 1))  # primer -> rust
    grain = b.math('MINIMUM', grain_of(b, t['Diffuse'], 'green_metal_rust_Diffuse'), 1.08)
    p = b.group(G['paint'], Substrate=bare, Grain=grain, Grain_Amount=0.9, Paint_Albedo=0.8, Fade_Amount=0.4,
                Chip_Amount=0.24, Chip_Scale=6.0, Paint_Roughness=0.32, Substrate_Roughness=0.85, Dirt_Amount=0.25)
    px, py, pz = b.separate(P)
    rs = b.noise(b.combine(b.mul(px, 22.0), b.mul(py, 22.0), b.mul(pz, 1.6)), 1.0, 4.0, 0.6)
    rsel = b.noise(b.vmath('SCALE', P, scale=1.2), 1.0, 2.0, 0.5)
    streak = b.mul(b.maprange(rs, 0.5, 0.68), b.maprange(rsel, 0.38, 0.58))
    pc = b.mixc(b.mul(streak, 0.55), p.outputs['Color'], b.vmath('MULTIPLY', p.outputs['Color'], (0.55, 0.36, 0.22)))
    pr = b.lerp(p.outputs['Roughness'], 0.7, b.mul(streak, 0.5))
    col, r, _ = macro(b, pc, pr, 0.05, 0.05, 5.0, 0.0)
    r = b.math('ADD', r, b.mul(b.sub(b.bw(t['Rough']), 0.5), 0.3), clamp=True)
    h = b.add(b.mul(b.bw(t['Displacement']), 0.5), b.mul(p.outputs['Height'], 0.1))
    finish(b, col, r, t['nor_gl'], h, 0.003, 0.7)


def mat_stucco_painted():
    m, b = new_mat('M_Stucco_Painted')
    t = triplanar(b, 'painted_plaster_wall', TEX['painted_plaster_wall'], nstrength=1.0)
    bare = grade(b, t['Diffuse'], 'painted_plaster_wall_Diffuse', 0.30, (1.0, 0.97, 0.92), sat=0.2)
    grain = grain_of(b, t['Diffuse'], 'painted_plaster_wall_Diffuse')
    p = b.group(G['paint'], Substrate=bare, Grain=grain, Grain_Amount=1.0, Paint_Albedo=0.82, Fade_Amount=0.75,
                Chip_Amount=0.3, Chip_Scale=1.8, Paint_Roughness=0.86, Substrate_Roughness=0.92, Dirt_Amount=0.5)
    col, r, h = waterline(b, p.outputs['Color'], p.outputs['Roughness'], p.outputs['Height'],
                          Water_Z=-1000.0, Wet_Top=-999.0, Salt_Top=-998.0, Barnacles=0.0, Drip_Amount=0.85,
                          Drip_Color=(0.36, 0.33, 0.29, 1))
    col, r, _ = macro(b, col, r, 0.05, 0.03, 6.0, 0.0)
    h = b.add(b.bw(t['Displacement']), b.mul(h, 0.05))
    finish(b, col, r, t['nor_gl'], h, 0.006, 0.8)


def mat_plastic_tint():
    m, b = new_mat('M_Plastic_Tint')
    tc = b.node('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    n = b.noise(b.vmath('SCALE', P, scale=3.0), 1.0, 6.0, 0.6)
    grain = b.maprange(n, 0.0, 1.0, 0.93, 1.07)
    p = b.group(G['paint'], Substrate=(0.5, 0.5, 0.5, 1), Grain=grain, Grain_Amount=1.0, Paint_Albedo=0.78,
                Fade_Amount=0.35, Chip_Amount=0.0, Chip_Scale=5.0, Paint_Roughness=0.3, Substrate_Roughness=0.5,
                Dirt_Amount=0.2)
    sc = b.noise(b.combine(*(lambda s: (b.mul(s[0], 60.0), b.mul(s[1], 3.0), b.mul(s[2], 60.0)))(b.separate(P))), 1.0, 2.0, 0.5)
    scratch = b.maprange(sc, 0.62, 0.66)
    r = b.lerp(p.outputs['Roughness'], 0.6, b.mul(scratch, 0.5))
    finish(b, p.outputs['Color'], r, None, b.add(b.mul(n, 0.2), b.mul(scratch, 0.3)), 0.0006, 0.3,
           Specular_IOR_Level=0.5, Subsurface_Weight=0.05)


# =============================================================================== procedural
def mat_chrome():
    m, b = new_mat('M_Chrome')
    tc = b.node('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    n = b.noise(b.vmath('SCALE', P, scale=4.0), 1.0, 5.0, 0.6)
    smudge = b.maprange(n, 0.5, 0.8)
    r = b.lerp(0.03, 0.14, smudge)
    pit = b.maprange(b.noise(b.vmath('SCALE', P, scale=60.0), 1.0, 3.0, 0.5), 0.7, 0.78)
    col = b.mixc(b.mul(pit, 0.5), (0.86, 0.87, 0.88, 1), (0.35, 0.3, 0.27, 1))
    r = b.lerp(r, 0.6, pit)
    finish(b, col, r, None, b.mul(pit, 0.2), 0.0005, 0.3, metallic=1.0)


def mat_glass():
    """thin architectural glass, cheap: reflective dark surface mixed with a transparent BSDF
    (no refraction).  ~40% see-through at normal incidence, fully reflective at grazing angles."""
    m, b = new_mat('M_Glass_Window')
    try:
        m.surface_render_method = 'BLENDED'
    except Exception:
        pass
    lw = b.node('ShaderNodeLayerWeight')
    b.set(lw.inputs['Blend'], 0.3)
    tc = b.node('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    dirt = b.maprange(b.noise(b.vmath('SCALE', P, scale=2.5), 1.0, 6.0, 0.65), 0.5, 0.8)
    r = b.lerp(0.01, 0.1, dirt)
    col = b.mixc(b.mul(dirt, 0.4), (0.008, 0.011, 0.013, 1), (0.06, 0.06, 0.055, 1))
    p = finish(b, col, r, None, None, IOR=1.52, Specular_IOR_Level=0.6)
    out = next(n for n in b.nodes if n.type == 'OUTPUT_MATERIAL')
    tr = b.node('ShaderNodeBsdfTransparent')
    b.set(tr.inputs['Color'], (0.82, 0.86, 0.85, 1))
    see = b.mul(b.sub(1.0, lw.outputs['Fresnel']), b.sub(0.42, b.mul(dirt, 0.15)))
    mx = b.node('ShaderNodeMixShader')
    b.set(mx.inputs[0], see)
    b.link(p.outputs[0], mx.inputs[1])
    b.link(tr.outputs[0], mx.inputs[2])
    b.link(mx.outputs[0], out.inputs['Surface'])
    layout(b.t)


def mat_rubber():
    m, b = new_mat('M_Rubber')
    tc = b.node('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    n = b.noise(b.vmath('SCALE', P, scale=80.0), 1.0, 4.0, 0.6)
    dust = b.maprange(b.noise(b.vmath('SCALE', P, scale=2.0), 1.0, 5.0, 0.6), 0.45, 0.8)
    col = b.mixc(b.mul(dust, 0.3), (0.022, 0.022, 0.023, 1), (0.075, 0.07, 0.065, 1))
    r = b.lerp(0.6, 0.85, dust)
    finish(b, col, r, None, n, 0.0008, 0.4, Sheen_Weight=0.04, Sheen_Roughness=0.4, Specular_IOR_Level=0.4)


def mat_rope():
    m, b = new_mat('M_Rope')
    tc = b.node('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    # 3-strand lay: diagonal bands (x+y+z) give a twist look on a rope along any axis
    w = b.node('ShaderNodeTexWave', wave_type='BANDS', bands_direction='DIAGONAL', wave_profile='SIN')
    b.set(w.inputs['Vector'], P)
    b.set(w.inputs['Scale'], 45.0)
    b.set(w.inputs['Distortion'], 0.6)
    b.set(w.inputs['Detail'], 3.0)
    lay = w.outputs['Factor'] if 'Factor' in w.outputs else w.outputs[1]
    fib = b.noise(b.vmath('SCALE', P, scale=300.0), 1.0, 4.0, 0.7)
    dirt = b.maprange(b.noise(b.vmath('SCALE', P, scale=3.0), 1.0, 4.0, 0.6), 0.45, 0.8)
    col = b.mixc(b.maprange(fib, 0.3, 0.7), (0.22, 0.165, 0.09, 1), (0.40, 0.32, 0.19, 1))
    col = b.vmath('SCALE', col, scale=b.maprange(lay, 0.0, 1.0, 0.35, 1.08))
    col = b.mixc(b.mul(dirt, 0.6), col, b.vmath('MULTIPLY', col, (0.55, 0.52, 0.45)))
    h = b.add(b.mul(lay, 1.0), b.mul(fib, 0.25))
    finish(b, col, 0.9, None, h, 0.004, 0.8, Sheen_Weight=0.35, Sheen_Roughness=0.5)


def mat_fiberglass():
    m, b = new_mat('M_Fiberglass_White')
    geo = b.node('ShaderNodeNewGeometry')
    tc = b.node('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    yel = b.maprange(b.noise(b.vmath('SCALE', P, scale=0.6), 1.0, 4.0, 0.55), 0.35, 0.75)
    col = b.mixc(b.mul(yel, 0.6), (0.80, 0.80, 0.77, 1), (0.78, 0.74, 0.60, 1))
    col, r, h = waterline(b, col, 0.22, 0.0, Wet_Top=0.18, Salt_Top=0.32, Wet_Darken=0.75,
                          Algae_Color=(0.32, 0.26, 0.15, 1), Salt_Color=(0.72, 0.70, 0.62, 1), Salt_Amount=0.35,
                          Barnacles=0.0, Drip_Amount=0.3, Drip_Color=(0.55, 0.47, 0.36, 1))
    peel = b.noise(b.vmath('SCALE', P, scale=220.0), 1.0, 2.0, 0.5)
    pb = b.node('ShaderNodeBump')
    b.set(pb.inputs['Height'], peel)
    b.set(pb.inputs['Distance'], 0.0002)
    b.set(pb.inputs['Strength'], 0.25)
    p = finish(b, col, r, None, b.add(b.mul(peel, 0.3), h), 0.0002, 0.25, Coat_Weight=1.0, Coat_Roughness=0.035,
               Coat_IOR=1.5, Specular_IOR_Level=0.5)
    b.link(pb.outputs['Normal'], p.inputs['Coat Normal'])
    layout(b.t)


# =============================================================================== build
def build_all():
    mat_sand(); mat_gravel(); mat_coral(); mat_asphalt()
    mat_concrete_new(); mat_concrete_old()
    mat_wood_dock('M_Wood_Dock', 1.0); mat_wood_dock('M_Wood_Dock_X', 1.0); mat_wood_dock('M_Wood_Dock_Y', 0.0)
    mat_wood_painted(); mat_wood_pile()
    mat_metal_corrugated('M_Metal_Corrugated', 0.0); mat_metal_corrugated('M_Metal_Corrugated_Y', 0.0)
    mat_metal_corrugated('M_Metal_Corrugated_X', 1.0)
    mat_metal_galvanized(); mat_metal_rust(); mat_metal_painted()
    mat_plastic_tint(); mat_rubber(); mat_glass(); mat_thatch(); mat_rope(); mat_bark_palm()
    mat_fiberglass(); mat_chrome(); mat_stucco_painted()


LIB_MATS = ['M_Sand_Beach', 'M_Limestone_Gravel', 'M_Coral_Rock', 'M_Asphalt', 'M_Concrete_New', 'M_Concrete_Old',
            'M_Wood_Dock', 'M_Wood_Painted', 'M_Wood_Pile', 'M_Metal_Corrugated', 'M_Metal_Galvanized', 'M_Metal_Rust',
            'M_Metal_Painted', 'M_Plastic_Tint', 'M_Rubber', 'M_Glass_Window', 'M_Thatch', 'M_Rope', 'M_Bark_Palm',
            'M_Fiberglass_White', 'M_Chrome', 'M_Stucco_Painted',
            'M_Wood_Dock_X', 'M_Wood_Dock_Y', 'M_Metal_Corrugated_X', 'M_Metal_Corrugated_Y']


def write_library(path=None):
    path = path or os.path.join(ROOT, 'assets', 'lib_materials.blend')
    mats = set()
    for n in LIB_MATS:
        m = bpy.data.materials[n]
        m.use_fake_user = True
        mats.add(m)
    for im in bpy.data.images:
        if im.source == 'FILE' and not im.packed_file:
            im.pack()
    bpy.data.libraries.write(path, mats, fake_user=True, compress=False)
    return path


if __name__ == '__main__' or globals().get('BUILD_NOW', True):
    build_all()
    print('built', len(LIB_MATS), 'materials')
