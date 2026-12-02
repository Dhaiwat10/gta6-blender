"""Little Heron Key - small marina in front of the bait shop: seawall, timber dock, tiki hut.

Run (from anywhere):
  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_dock.py"
Options after `--`:
  --views a,b,...   render only these preview views (default: all)   --noprev  skip previews
  --skip props,tiki,wall   skip parts while iterating (the saved file is then incomplete)

Output: assets/dock.blend with
  AST_Dock     (world coordinates; lights in LGT_Dock)
  AST_TikiHut  (asset at origin = footprint centre at ground; lights in LGT_TikiHut),
               shown in previews through an instance empty at TIKI_POS (collection PRV_Dock_Standins).
Modules: dock_geo.py (mesh builder), dock_mats.py, dock_structure.py, dock_props.py, dock_tiki.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math
import random
import time

import bpy
from mathutils import Vector

import common

for _m in ('dock_geo', 'dock_mats', 'dock_structure', 'dock_props', 'dock_tiki'):
    sys.modules.pop(_m, None)
import dock_geo
import dock_structure
import dock_props
import dock_tiki

# ----------------------------------------------------------------------------- parameters
SEED = 6107
TIKI_POS = (-52.0, 51.0, 1.1)
GROUND_Z = 1.1
BLEND = common.ASSETS / 'dock.blend'
PREFIX = 'dock'
BUDGET = {'AST_Dock': 600_000, 'AST_TikiHut': 250_000}

ARGS = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []


def _arg(name, default=None):
    if name in ARGS:
        i = ARGS.index(name)
        return ARGS[i + 1] if i + 1 < len(ARGS) else default
    return default


SKIP = set((_arg('--skip', '') or '').split(',')) - {''}
VIEWS = set((_arg('--views', '') or '').split(',')) - {''}
NOPREV = '--noprev' in ARGS


# ----------------------------------------------------------------------------- stand-ins


def standins():
    """Temporary context for previews (NOT in AST collections): water, ground, shop box, shop deck."""
    coll = common.new_collection('PRV_Dock_Standins')
    wm = bpy.data.materials.new('M_PRV_Water')
    b = next(n for n in wm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (0.05, 0.11, 0.12, 1)
    b.inputs['Roughness'].default_value = 0.06
    b.inputs['Specular IOR Level'].default_value = 0.5
    h = 400
    w = common.mesh_from_pydata('PRV_Water', [(-h, -h + 100, 0), (h, -h + 100, 0), (h, h, 0), (-h, h, 0)], [(0, 1, 2, 3)], coll)
    w.data.materials.append(wm)

    gm = bpy.data.materials.new('M_PRV_Ground')
    b = next(n for n in gm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (0.36, 0.34, 0.29, 1)
    b.inputs['Roughness'].default_value = 0.9
    # ground slab: south of the wall path, following the rounded returns
    path = dock_structure.wall_path()
    back = [(p.x - n.x * 0.5, p.y - n.y * 0.5) for p, n in zip(path.p, path.n)]
    poly = [(-140.0, back[0][1])] + back + [(80.0, back[-1][1]), (80.0, 10.0), (-140.0, 10.0)]
    nv = len(poly)
    verts = [(x, y, GROUND_Z) for x, y in poly] + [(x, y, -2.0) for x, y in poly]
    faces = [tuple(reversed(range(nv))), tuple(range(nv, 2 * nv))]
    faces += [(i, (i + 1) % nv, nv + (i + 1) % nv, nv + i) for i in range(nv)]
    g = common.mesh_from_pydata('PRV_GroundSlab', verts, faces, coll)
    g.data.materials.append(gm)
    # sea bed in the basin (visible only through the gaps / at the boat view's waterline)
    sm = bpy.data.materials.new('M_PRV_Shop')
    b = next(n for n in sm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (0.62, 0.6, 0.55, 1)
    b.inputs['Roughness'].default_value = 0.8
    mb = dock_geo.MB('PRV_Shop')
    mb.box(sm, (14, 9, 4), loc=(-35, 44, GROUND_Z + 2.0))
    # shop deck stand-in: x -42..-28, y 48.5..55.5, top z 1.6, on posts
    mb.box(sm, (14, 7.0, 0.1), loc=(-35, 52.0, 1.55))
    for x in (-41.8, -38, -32, -28.2):
        mb.box(sm, (0.15, 0.15, 0.5), loc=(x, 55.3, 1.3))
    mb.build(coll)
    # tiki hut instance at its world position
    tk = bpy.data.collections.get('AST_TikiHut')
    if tk is not None:
        e = bpy.data.objects.new('PRV_TikiHut_Instance', None)
        e.instance_type = 'COLLECTION'
        e.instance_collection = tk
        e.location = TIKI_POS
        common.link_obj(e, coll)
    return coll


# ----------------------------------------------------------------------------- previews

VIEWS_DEF = {
    # name: (time, loc, target, lens)
    'aerial': ('day', (-70.0, 36.0, 24.0), (-33.0, 70.0, -1.0), 28),
    'thead': ('day', (-27.6, 94.4, 2.85), (-33.0, 56.0, 1.9), 30),
    'boat': ('day', (-21.5, 63.0, 0.55), (-30.5, 67.5, 0.7), 22),
    'seawall': ('day', (-38.2, 62.5, 1.35), (-43.8, 56.0, 0.45), 32),
    'tiki_ext': ('day', (-42.5, 57.8, 2.4), (-52.0, 51.0, 3.0), 30),
    'tiki_int': ('day', (-53.0, 49.7, 2.62), (-49.6, 56.0, 3.55), 17),
    'deck': ('day', (-30.7, 71.2, 2.75), (-29.6, 75.0, 1.2), 35),
    'dusk_dock': ('dusk', (-13.0, 58.5, 5.5), (-31.0, 76.0, 1.0), 28),
    'dusk_tiki': ('dusk', (-45.0, 57.2, 2.3), (-52.0, 51.0, 2.7), 28),
}


def render_views(views):
    times = {}
    cur = None
    for name, (tod, loc, tgt, lens) in VIEWS_DEF.items():
        if views and name not in views:
            continue
        if tod != cur:
            common.setup_preview(tod, ground=False)
            cur = tod
        common.add_camera(f'CAM_Dock_{name}', loc, tgt, lens)
        times[name] = common.render_preview(common.PREVIEWS / f'{PREFIX}_{name}.png', res=(960, 540), samples=48)
    return times


# ----------------------------------------------------------------------------- main


def main():
    t0 = time.time()
    common.reset_scene()
    rnd = random.Random(SEED)
    ast = common.new_collection('AST_Dock')
    lgt = common.new_collection('LGT_Dock', ast)

    info = {}
    if 'wall' not in SKIP:
        dock_structure.build_seawall(ast, random.Random(SEED + 1))
    info = dock_structure.build_dock(ast, random.Random(SEED + 2))
    if 'props' not in SKIP:
        dock_props.build_props(ast, lgt, info, random.Random(SEED + 3))
    if 'tiki' not in SKIP:
        tk = common.new_collection('AST_TikiHut')
        tl = common.new_collection('LGT_TikiHut', tk)
        dock_tiki.build_tiki(tk, tl, random.Random(SEED + 4))
        # the asset sits at the origin; previews show it through an instance at TIKI_POS
        lc = bpy.context.view_layer.layer_collection.children.get('AST_TikiHut')
        if lc is not None:
            lc.exclude = True
    for ob in bpy.data.objects:
        if ob.type == 'MESH' and (Vector(ob.scale) - Vector((1, 1, 1))).length > 1e-6:
            common.apply_scale(ob)
    standins()
    print(f'[dock] built in {time.time() - t0:.1f}s')

    # triangle counts
    for cname, lim in BUDGET.items():
        c = bpy.data.collections.get(cname)
        if c is None:
            continue
        n = dock_geo.coll_tris(c)
        nl = sum(1 for o in c.all_objects if o.type == 'LIGHT')
        print(f'[dock] TRIS {cname}: {n:,} (budget {lim:,}) objects={len(c.all_objects)} lights={nl}')
    if not NOPREV:
        times = render_views(VIEWS)
        print('[dock] RENDER_TIMES', {k: round(v, 1) for k, v in times.items()})
    common.save_blend(BLEND)
    print(f'[dock] DONE in {time.time() - t0:.1f}s')


try:
    main()
except BaseException:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
