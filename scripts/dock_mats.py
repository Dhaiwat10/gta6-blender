"""Materials for the marina (seawall, dock, tiki hut).

Shared library materials go through common.get_material (placeholder colours below are
only used while assets/lib_materials.blend is missing). Asset-specific materials are
prefixed M_Dock_*.
"""
import bpy

import common

# placeholder look (colour, roughness, metallic) for library materials
LIB = {
    'Wood_Dock': ((0.30, 0.27, 0.23), 0.85, 0.0),
    'Wood_Pile': ((0.22, 0.19, 0.15), 0.9, 0.0),
    'Concrete_Old': ((0.40, 0.39, 0.36), 0.92, 0.0),
    'Concrete_New': ((0.55, 0.54, 0.50), 0.85, 0.0),
    'Coral_Rock': ((0.52, 0.49, 0.42), 0.95, 0.0),
    'Metal_Galvanized': ((0.55, 0.56, 0.56), 0.45, 1.0),
    'Metal_Rust': ((0.24, 0.11, 0.05), 0.85, 0.3),
    'Metal_Painted': ((0.6, 0.6, 0.6), 0.45, 0.0),
    'Plastic_Tint': ((0.6, 0.6, 0.6), 0.4, 0.0),
    'Rubber': ((0.025, 0.025, 0.025), 0.75, 0.0),
    'Rope': ((0.55, 0.50, 0.40), 0.9, 0.0),
    'Thatch': ((0.42, 0.34, 0.21), 0.95, 0.0),
    'Wood_Painted': ((0.6, 0.6, 0.6), 0.6, 0.0),
    'Fiberglass_White': ((0.82, 0.82, 0.80), 0.3, 0.0),
}


def M(name):
    c, r, m = LIB.get(name, ((0.5, 0.5, 0.5), 0.6, 0.0))
    return common.get_material(name, color=c, roughness=r, metallic=m)


def _new(name):
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat, False
    return bpy.data.materials.new(name), True


def _bsdf(mat):
    return next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')


def simple(name, color, rough=0.6, metallic=0.0, **extra):
    mat, new = _new(name)
    if new:
        b = _bsdf(mat)
        b.inputs['Base Color'].default_value = (*color, 1)
        b.inputs['Roughness'].default_value = rough
        b.inputs['Metallic'].default_value = metallic
        for k, v in extra.items():
            b.inputs[k].default_value = v
        mat.diffuse_color = (*color, 1)
    return mat


def streak(name, color, strength=0.85, rough=0.85):
    """Decal: vertical drip streak; UV v=1 at the source (top), fading downwards."""
    mat, new = _new(name)
    if not new:
        return mat
    nt = mat.node_tree
    b = _bsdf(mat)
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Roughness'].default_value = rough
    uv = nt.nodes.new('ShaderNodeUVMap')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(uv.outputs['UV'], sep.inputs[0])

    def m(op, a, bb=None, clamp=False):
        n = nt.nodes.new('ShaderNodeMath')
        n.operation = op
        n.use_clamp = clamp
        for i, x in enumerate((a, bb)):
            if x is None:
                continue
            if isinstance(x, (int, float)):
                n.inputs[i].default_value = x
            else:
                nt.links.new(x, n.inputs[i])
        return n.outputs[0]
    u, v = sep.outputs['X'], sep.outputs['Y']
    # across: soft edges
    edge = m('SINE', m('MULTIPLY', u, 3.14159))
    edge = m('POWER', edge, 0.7)
    # streaky stripes along v
    comb = nt.nodes.new('ShaderNodeCombineXYZ')
    nt.links.new(m('MULTIPLY', u, 9.0), comb.inputs['X'])
    nt.links.new(m('MULTIPLY', v, 0.8), comb.inputs['Y'])
    nz = nt.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 1.0
    nz.inputs['Detail'].default_value = 6.0
    nz.inputs['Roughness'].default_value = 0.65
    nt.links.new(comb.outputs[0], nz.inputs['Vector'])
    stripes = m('MULTIPLY', m('SUBTRACT', nz.outputs['Fac'], 0.3), 2.2, clamp=True)
    fade = m('POWER', v, 1.6)
    a = m('MULTIPLY', m('MULTIPLY', edge, stripes), fade)
    a = m('MULTIPLY', a, strength, clamp=True)
    nt.links.new(a, b.inputs['Alpha'])
    try:
        mat.surface_render_method = 'DITHERED'
    except Exception:
        pass
    mat.diffuse_color = (*color, 1)
    return mat


def copy_tinted(src_name, new_name, mult=(1.0, 1.0, 1.0), fallback=(0.4, 0.36, 0.3)):
    """Copy a (possibly library) material and multiply its base colour, e.g. replaced boards."""
    ex = bpy.data.materials.get(new_name)
    if ex is not None:
        return ex
    src = M(src_name)
    mat = src.copy()
    mat.name = new_name
    if 'placeholder' in mat:
        del mat['placeholder']
    nt = mat.node_tree
    b = _bsdf(mat)
    sock = b.inputs['Base Color']
    if sock.is_linked:
        lk = sock.links[0]
        mix = nt.nodes.new('ShaderNodeMix')
        mix.data_type = 'RGBA'
        mix.blend_type = 'MULTIPLY'
        mix.inputs['Factor'].default_value = 1.0
        nt.links.new(lk.from_socket, mix.inputs[6])
        mix.inputs[7].default_value = (*mult, 1)
        nt.links.new(mix.outputs[2], sock)
    else:
        c = sock.default_value
        sock.default_value = (c[0] * mult[0], c[1] * mult[1], c[2] * mult[2], 1)
    return mat


def emis(name, color, strength):
    return common.emissive_material(name, color=color, strength=strength)


def glass(name='M_Dock_Glass_Lantern', color=(0.95, 0.9, 0.8)):
    return simple(name, color, rough=0.05, **{'Transmission Weight': 1.0, 'IOR': 1.5})


def _has_objinfo(tree, seen=None):
    seen = seen or set()
    for n in tree.nodes:
        if n.type == 'OBJECT_INFO':
            return True
        if n.type == 'GROUP' and n.node_tree and n.node_tree.name not in seen:
            seen.add(n.node_tree.name)
            if _has_objinfo(n.node_tree, seen):
                return True
    return False


def fixed_tint(src_name, new_name, color):
    """Copy of a tintable library material with the Object Info colour baked to `color`.
    Needed inside collections meant for instancing: there Object Info > Color returns the
    instancer's colour, not the object's."""
    ex = bpy.data.materials.get(new_name)
    if ex is not None:
        return ex
    mat = M(src_name).copy()
    mat.name = new_name
    if 'placeholder' in mat:
        del mat['placeholder']

    def fix(tree):
        for n in list(tree.nodes):
            if n.type == 'OBJECT_INFO':
                rgb = tree.nodes.new('ShaderNodeRGB')
                rgb.outputs[0].default_value = (*color[:3], 1.0)
                for lk in list(n.outputs['Color'].links):
                    tree.links.new(rgb.outputs[0], lk.to_socket)
            elif n.type == 'GROUP' and n.node_tree and _has_objinfo(n.node_tree):
                ng = n.node_tree.copy()
                ng.name = f'{n.node_tree.name}_{new_name[2:]}'
                n.node_tree = ng
                fix(ng)
    fix(mat.node_tree)
    mat.diffuse_color = (*color[:3], 1.0)
    return mat
