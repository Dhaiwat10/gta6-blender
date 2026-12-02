"""Little Heron Key - roadside furniture and the utility line.

Run:
  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_roadside.py"
Options after `--`:
  --parts poles,signs,props   build only these groups (default all; a partial build does not save)
  --views a,b                 render only these previews (default all)   --noprev   no previews
  --nosave                    do not write assets/roadside.blend

Output: assets/roadside.blend, one AST_* collection per item (origin = base centre at ground; the
water pole's origin is the waterline). Modules: rs_geo, rs_mats, rs_lum, rs_poles, rs_signs,
rs_props, and wires.py (importable make_wires).
"""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402  (queues for a machine-wide Blender slot)

for _m in ('rs_geo', 'rs_mats', 'rs_lum', 'rs_poles', 'rs_signs', 'rs_props', 'wires'):
    sys.modules.pop(_m, None)
import math  # noqa: E402
import random  # noqa: E402

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import rs_geo as G  # noqa: E402
import rs_poles  # noqa: E402
import wires  # noqa: E402

# ----------------------------------------------------------------------------- parameters
SEED = 6161
BLEND = common.ASSETS / 'roadside.blend'
PREFIX = 'roadside'
GROUND_Z = 1.5            # preview ground height (land items sit ~1.2-2 m above sea level in the scene)
POLE_SPACING = 45.0
DEMO_ORDER = ['C', 'A', 'C', 'B', 'C']
BUDGET = {'pole': 25_000, 'sign': 5_000, 'light': 12_000, 'trailer': 60_000, 'other': 8_000}

ARGS = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []


def _arg(name, default=''):
    if name in ARGS:
        i = ARGS.index(name)
        return ARGS[i + 1] if i + 1 < len(ARGS) else default
    return default


PARTS = set((_arg('--parts') or 'poles,signs,props').split(','))
VIEWS = set(_arg('--views').split(',')) - {''}
NOPREV = '--noprev' in ARGS
NOSAVE = '--nosave' in ARGS or PARTS != {'poles', 'signs', 'props'}

ASSETS = {}   # collection name -> budget class


# ----------------------------------------------------------------------------- build

def build_poles():
    rng = random.Random(SEED)
    for v in ('A', 'B', 'C'):
        name = f'AST_UtilityPole_{v}'
        coll = common.new_collection(name)
        lgt = common.new_collection(f'LGT_UtilityPole_{v}', coll) if v == 'B' else None
        rs_poles.build_pole(v, coll, rng, 0.0, lgt)
        ASSETS[name] = 'pole'
    coll = common.new_collection('AST_UtilityPole_Water')
    rs_poles.build_water_base(coll, rng)
    rs_poles.build_pole('W', coll, rng, rs_poles.WATER_CAP_TOP)
    ASSETS['AST_UtilityPole_Water'] = 'pole'


def build_signs():
    import rs_signs
    for name, cls in rs_signs.build_all(random.Random(SEED + 1)).items():
        ASSETS[name] = cls


def build_props():
    import rs_props
    for name, cls in rs_props.build_all(random.Random(SEED + 2)).items():
        ASSETS[name] = cls


# ----------------------------------------------------------------------------- previews

def prv_coll():
    return common.new_collection('PRV_Roadside')


def inst(coll_name, loc, rot_deg=0.0, name=None):
    e = bpy.data.objects.new(name or f'PRV_{coll_name}', None)
    e.instance_type = 'COLLECTION'
    e.instance_collection = bpy.data.collections[coll_name]
    e.location = Vector(loc)
    e.rotation_euler = (0, 0, math.radians(rot_deg))
    common.link_obj(e, prv_coll())
    return e


def hide_assets(hide=True):
    lc = bpy.context.view_layer.layer_collection
    for c in lc.children:
        if c.name.startswith('AST_'):
            c.exclude = hide


def set_ground(z, visible=True):
    g = bpy.data.objects.get('PRV_Ground')
    if g is not None:
        g.location.z = z
        g.hide_render = g.hide_viewport = not visible


def water_plane():
    m = bpy.data.materials.get('M_PRV_Water') or bpy.data.materials.new('M_PRV_Water')
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (0.09, 0.15, 0.17, 1)
    b.inputs['Roughness'].default_value = 0.08
    nt = m.node_tree
    nz = nt.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 1.6
    nz.inputs['Detail'].default_value = 6
    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.25
    nt.links.new(nz.outputs['Fac'], bump.inputs['Height'])
    nt.links.new(bump.outputs['Normal'], b.inputs['Normal'])
    h = 600
    w = common.mesh_from_pydata('PRV_Water', [(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [(0, 1, 2, 3)], prv_coll())
    w.data.materials.append(m)
    return w


def want(v):
    return not VIEWS or v in VIEWS


def render(view, cam_loc, target, lens=35, samples=48):
    common.add_camera(f'CAM_PRV_{view}', cam_loc, target, lens)
    common.render_preview(common.PREVIEWS / f'{PREFIX}_{view}.png', samples=samples)


def previews():
    hide_assets(True)
    common.setup_preview('day', ground=True)
    set_ground(GROUND_Z)
    gz = GROUND_Z
    def clear(objs):
        for o in objs:
            if o is not None and o.name in bpy.data.objects:
                bpy.data.objects.remove(o, do_unlink=True)

    if 'poles' in PARTS and any(want(v) for v in ('wires_eye', 'wires_far', 'pole_top', 'pole_b')):
        poles = [inst(f'AST_UtilityPole_{v}', (i * POLE_SPACING, 0, gz), 0, f'PRV_Pole_{i}') for i, v in enumerate(DEMO_ORDER)]
        wc = common.new_collection('PRV_Wires', prv_coll())
        wobjs = wires.make_wires(poles, wc, sag=0.018, seed=SEED)
        print('[roadside] wires:', [o.name for o in wobjs])
        if want('wires_eye'):
            render('wires_eye', (-14, 12.5, gz + 1.65), (70, -2, gz + 8.5), 28)
        if want('wires_far'):
            render('wires_far', (100, 40, gz + 2.5), (88, 0, gz + 8.0), 30)
        if want('pole_top'):
            render('pole_top', (45 + 2.6, 3.4, gz + 12.6), (45 + 0.1, 0, gz + 10.9), 40)
        if want('pole_b'):
            render('pole_b', (135 + 3.5, 5.5, gz + 9.6), (135, 0.9, gz + 8.6), 40)
        clear(poles + wobjs)
    if 'poles' in PARTS and want('pole_water'):
        set_ground(gz, False)
        w = water_plane()
        p = inst('AST_UtilityPole_Water', (300, 0, 0), 0)
        p2 = inst('AST_UtilityPole_Water', (364, 0, 0), 0)
        p0 = inst('AST_UtilityPole_C', (236, 0, gz), 0)
        wc = common.new_collection('PRV_Wires2', prv_coll())
        wo = wires.make_wires([p0, p, p2], wc, sag=0.02, seed=SEED + 3)
        render('pole_water', (284, 15, 2.4), (304, 0, 6.5), 26)
        clear([w, p, p2, p0] + wo)
        set_ground(gz, True)
    if 'poles' in PARTS and want('pole_base'):
        p = inst('AST_UtilityPole_C', (0, 0, gz), 0)
        p2 = inst('AST_UtilityPole_A', (-4, 1, gz), 0)
        render('pole_base', (-1.5, 6.5, gz + 1.7), (-1.0, -1.5, gz + 1.3), 28)
        clear([p, p2])
    if 'signs' in PARTS and any(want(v) for v in ('signs', 'sign_close', 'sign_close2')):
        import rs_signs
        x = 0.0
        insts = []
        for i, n in enumerate(rs_signs.ORDER):
            insts.append(inst(n, (-x, 0, gz), 0))      # along -X so the row reads left->right from +Y
            x += rs_signs.SPACING.get(n, 1.6)
        mid = -(x - rs_signs.SPACING[rs_signs.ORDER[-1]]) / 2
        if want('signs'):
            render('signs', (mid, 10.5, gz + 1.9), (mid, 0, gz + 1.55), 24)
        if want('sign_close'):
            sx = insts[rs_signs.ORDER.index('AST_Sign_Wildlife')].location.x
            render('sign_close', (sx + 0.5, 2.0, gz + 2.35), (sx, 0, gz + 2.25), 45)
        if want('sign_close2'):
            sx = insts[rs_signs.ORDER.index('AST_Sign_SpeedLimit45')].location.x
            render('sign_close2', (sx - 0.5, 1.8, gz + 2.05), (sx, 0, gz + 1.95), 50)
        clear(insts)
    if 'props' in PARTS and want('props'):
        import rs_props
        x = 0.0
        insts = []
        for n in rs_props.ORDER:
            w = rs_props.WIDTH.get(n, 1.5)
            insts.append(inst(n, (-(x + w / 2), 0, gz), 0))
            x += w + 0.5
        ref = rs_props.reference_post(prv_coll(), (0.6, 0.6, gz))
        render('props', (-x / 2 + 0.3, 17.0, gz + 2.6), (-x / 2 + 0.3, 0, gz + 0.8), 24)
        clear(insts + [ref])
    if 'props' in PARTS and want('props_close'):
        import rs_props
        x = 0.0
        insts = []
        for n in rs_props.CLOSE:
            w = rs_props.WIDTH.get(n, 1.5)
            insts.append(inst(n, (-(x + w / 2), 0, gz), 0))
            x += w + 0.45
        ref = rs_props.reference_post(prv_coll(), (0.4, 0.5, gz))
        render('props_close', (-x / 2 + 0.2, 5.2, gz + 1.5), (-x / 2 + 0.2, 0, gz + 0.55), 35)
        clear(insts + [ref])
    if 'props' in PARTS and want('props_close2'):
        import rs_props
        x = 0.0
        insts = []
        for n in rs_props.CLOSE2:
            w = rs_props.WIDTH.get(n, 1.5)
            insts.append(inst(n, (-(x + w / 2), 0, gz), 0))
            x += w + 0.6
        ref = rs_props.reference_post(prv_coll(), (0.4, 0.6, gz))
        render('props_close2', (-x / 2 + 0.6, 7.5, gz + 1.9), (-x / 2 + 0.2, 0, gz + 0.8), 32)
        clear(insts + [ref])
    if 'props' in PARTS and want('lights'):
        a = inst('AST_StreetLight', (0, 0, gz), 0)
        b = inst('AST_ParkingLight', (-4.5, 0, gz), 0)
        ref = __import__('rs_props').reference_post(prv_coll(), (-2.2, 0.5, gz))
        render('lights', (8.5, 9.0, gz + 4.0), (-1.4, 0.8, gz + 4.6), 24)
        render('lights_head', (2.2, 4.4, gz + 8.4), (0.0, 2.3, gz + 9.05), 40)
        clear([a, b, ref])
    if 'props' in PARTS and want('trailer'):
        t = inst('AST_BoatTrailer', (0, 0, gz), 0)
        ref = __import__('rs_props').reference_post(prv_coll(), (-1.5, 1.6, gz))
        render('trailer', (4.6, 4.6, gz + 2.0), (0.2, 0, gz + 0.45), 30)
        clear([t, ref])
    if 'props' in PARTS and want('dusk'):
        common.setup_preview('dusk', ground=True)
        set_ground(gz)
        a = inst('AST_StreetLight', (0, -1.0, gz), 0)
        b = inst('AST_ParkingLight', (-9, 2.5, gz), 0)
        c = inst('AST_IceMachine', (-5.0, 3.0, gz), 0)
        d = inst('AST_PicnicTable', (-2.5, 4.0, gz), 15)
        e = inst('AST_TrashBarrel', (-6.8, 3.4, gz), 0)
        render('dusk', (-2.5, 17.5, gz + 1.7), (-3.5, 0, gz + 3.6), 24, 64)
        clear([a, b, c, d, e])
    hide_assets(False)


# ----------------------------------------------------------------------------- report

def stats():
    lines = []
    total = 0
    for name, cls in ASSETS.items():
        c = bpy.data.collections[name]
        n = G.collection_tris(c)
        total += n
        mins, maxs = Vector((1e9,) * 3), Vector((-1e9,) * 3)
        for o in c.all_objects:
            if o.type in ('MESH', 'CURVE'):
                for corner in o.bound_box:
                    p = o.matrix_world @ Vector(corner)
                    mins = Vector(map(min, mins, p))
                    maxs = Vector(map(max, maxs, p))
        d = maxs - mins
        flag = '' if n <= BUDGET[cls] else '  OVER BUDGET'
        lines.append(f'{name:28s} {n:7d} tris  {d.x:5.2f} x {d.y:5.2f} x {d.z:5.2f} m  z {mins.z:+.2f}..{maxs.z:+.2f}{flag}')
    lines.append(f'TOTAL {total} tris')
    print('[roadside] ' + '\n[roadside] '.join(lines))
    return lines


def main():
    t0 = time.time()
    common.reset_scene()
    common.enable_gpu()
    if 'poles' in PARTS:
        build_poles()
    if 'signs' in PARTS:
        build_signs()
    if 'props' in PARTS:
        build_props()
    import rs_mats
    nb = rs_mats.bake_collection_tints([bpy.data.collections[n] for n in ASSETS])
    print(f'[roadside] baked tints on {nb} slots')
    print(f'[roadside] built in {time.time() - t0:.1f}s; font fallbacks: {G.FONT_FALLBACKS}')
    stats()
    if not NOPREV:
        previews()
    # remove leftover preview-only collections (keep PRV_Preview from common)
    pc = bpy.data.collections.get('PRV_Roadside')
    if pc is not None:
        for c in list(pc.children_recursive):
            for o in list(c.objects):
                bpy.data.objects.remove(o, do_unlink=True)
            bpy.data.collections.remove(c)
        for o in list(pc.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.collections.remove(pc)
    for cam in [o for o in bpy.data.objects if o.name.startswith('CAM_PRV_')]:
        bpy.data.objects.remove(cam, do_unlink=True)
    for m in [m for m in bpy.data.materials if m.name.startswith('M_PRV_Water')]:
        bpy.data.materials.remove(m)
    if not NOSAVE:
        common.save_blend(BLEND)
    print(f'[roadside] done in {time.time() - t0:.1f}s')


try:
    main()
except Exception:
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
