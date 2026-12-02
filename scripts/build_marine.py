"""Boats and marine props for Little Heron Key -> assets/marine.blend.

Run (headless):
  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_marine.py"
Options after "--":
  --only skiff,cc,dinghy,kayak,markers,traps,props,pelican   build a subset (no save unless --save)
  --previews skiff,cc,...   render only these preview groups ('none' to skip)    --save   force save

Modules: marine_geo (mesh helpers), marine_mats (materials), marine_hull (lofted hull form),
marine_fittings (outboard, cleat, wheel, rope), marine_skiff / marine_cc / marine_small (dinghy,
kayak) / marine_props (markers, traps, buoys, props, pelican).
Each item is its own AST_* collection at the origin (boats: origin amidships at the waterline, bow +X;
props: origin at the centre of the base).
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector, Matrix

import common
import marine_geo as G
import marine_mats as MM

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
SEED = 4471
ALL_PARTS = ['props', 'skiff', 'cc', 'dinghy', 'kayak', 'markers', 'traps']


def _arg(name, default=None):
    if name in ARGS:
        i = ARGS.index(name)
        return ARGS[i + 1] if i + 1 < len(ARGS) else default
    return default


ONLY = _arg('--only')
PARTS = ONLY.split(',') if ONLY else ALL_PARTS
PREV = _arg('--previews')
PREVIEWS = None if PREV is None else ([] if PREV == 'none' else PREV.split(','))
SAVE = ('--save' in ARGS) or not ONLY

PRV = 'PRV_Marine'
TRIS = {}
INFO = {}


# ------------------------------------------------------------------ staging
def ast_colls():
    return [c for c in bpy.data.collections if c.name.startswith('AST_')]


def _layer_coll(name, lc=None):
    lc = lc or bpy.context.view_layer.layer_collection
    if lc.collection.name == name:
        return lc
    for ch in lc.children:
        r = _layer_coll(name, ch)
        if r:
            return r
    return None


def clear_stage():
    coll = bpy.data.collections.get(PRV)
    if coll:
        for o in list(coll.objects):
            if o.get('stage'):
                bpy.data.objects.remove(o)


def stage(visible=(), instances=(), env='water'):
    """Show only `visible` AST collections (at the origin) plus collection instances."""
    clear_stage()
    for c in ast_colls():
        lc = _layer_coll(c.name)
        if lc and lc.collection.name.split('.')[0] in [v for v in visible]:
            lc.exclude = False
        elif lc:
            lc.exclude = True
    prv = common.new_collection(PRV)
    # linked duplicates rather than collection-instance empties: Cycles takes Object Info > Color
    # from the instancer, which would wipe every obj.color tint in the preview
    for i, (cname, M) in enumerate(instances):
        for o in bpy.data.collections[cname].all_objects:
            d = o.copy()
            d.matrix_world = M @ o.matrix_world
            d['stage'] = True
            prv.objects.link(d)
    for o in prv.objects:
        if o.name.startswith('PRV_Env_'):
            show = o.get('env') == env
            o.hide_render = o.hide_viewport = not show


def make_env():
    prv = common.new_collection(PRV)
    h = 60.0
    w = common.mesh_from_pydata('PRV_Env_Water', [(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [(0, 1, 2, 3)], prv)
    w.data.materials.append(MM.prv_water())
    w['env'] = 'water'
    sb = common.mesh_from_pydata('PRV_Env_Seabed', [(-h, -h, -2.2), (h, -h, -2.2), (h, h, -2.2), (-h, h, -2.2)],
                                 [(0, 1, 2, 3)], prv)
    sb.data.materials.append(MM.prv_simple('M_PRV_Seabed', (0.50, 0.46, 0.36), 0.9))
    sb['env'] = 'water'
    fl = common.mesh_from_pydata('PRV_Env_Floor', [(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [(0, 1, 2, 3)], prv)
    fl.data.materials.append(MM.prv_simple('M_PRV_WoodFloor', (0.30, 0.20, 0.12), 0.6))
    fl['env'] = 'floor'


def render(name, cam_loc, target, lens=35, time_='day', samples=48):
    if PREVIEWS is not None and not any(name.startswith(p) for p in PREVIEWS):
        return
    common.setup_preview(time_, ground=False)
    common.add_camera('CAM_Marine_Preview', cam_loc, target, lens)
    for mat in bpy.data.materials:
        if mat.name.startswith('M_Emis_'):
            nd = mat.node_tree.nodes.get('LIGHTS_ON')
            if nd:
                nd.outputs[0].default_value = 1.0
    path = common.PREVIEWS / f'marine_{name}.png'
    if not _CPU[0]:
        try:
            common.render_preview(path, samples=samples)
            return
        except RuntimeError as e:   # shared machine: Metal can run out of memory -> CPU from here on
            print('[marine] GPU render failed, falling back to CPU:', str(e)[:120])
            _CPU[0] = True
    scene = bpy.context.scene
    scene.cycles.device = 'CPU'
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = 960, 540, 100
    scene.cycles.samples = min(samples, 40)
    try:
        scene.cycles.denoising_use_gpu = False
    except Exception:
        pass
    r.image_settings.file_format = 'PNG'
    r.image_settings.color_mode = 'RGB'
    r.image_settings.color_depth = '8'
    r.filepath = str(path)
    t = time.time()
    bpy.ops.render.render(write_still=True)
    print(f'[common] rendered {path.name} (CPU) in {time.time() - t:.1f}s')


_CPU = [False]


def count_tris(coll):
    n = 0
    for o in coll.all_objects:
        if o.type == 'MESH':
            n += G.mesh_tris(o)
        if o.instance_type == 'COLLECTION' and o.instance_collection:
            n += count_tris(o.instance_collection)
    return n


def dims(coll):
    lo = Vector((1e9, 1e9, 1e9))
    hi = -lo
    for o in coll.all_objects:
        if o.type != 'MESH':
            continue
        for c in o.bound_box:
            w = o.matrix_world @ Vector(c)
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    return lo, hi


# ------------------------------------------------------------------ main
def main():
    t0 = time.time()
    common.reset_scene()
    common.enable_gpu()
    print('[marine] library present:', common.LIB_MATERIALS.exists())
    made = {}

    if 'props' in PARTS or 'skiff' in PARTS or 'cc' in PARTS or 'traps' in PARTS:
        import marine_props as P
        made.update(P.build_props(SEED))
    if 'skiff' in PARTS:
        import marine_skiff
        c = common.new_collection('AST_Skiff')
        marine_skiff.build(c, made.get('cooler'))
    if 'cc' in PARTS:
        import marine_cc
        c = common.new_collection('AST_CenterConsole')
        marine_cc.build(c, made.get('rod'))
    if 'dinghy' in PARTS:
        import marine_small
        marine_small.build_dinghy(common.new_collection('AST_Dinghy'))
    if 'kayak' in PARTS:
        import marine_small
        marine_small.build_kayak(common.new_collection('AST_Kayak'))
    if 'markers' in PARTS:
        import marine_props as P
        P.build_markers(SEED)
    if 'traps' in PARTS:
        import marine_props as P
        P.build_traps(SEED, made)
    if 'pelican' in PARTS:
        import marine_props as P
        P.build_pelican(SEED)

    for c in ast_colls():
        TRIS[c.name] = count_tris(c)
        lo, hi = dims(c)
        INFO[c.name] = (lo, hi)
        print(f'[marine] {c.name:28s} tris {TRIS[c.name]:7d}  size {hi.x - lo.x:.2f} x {hi.y - lo.y:.2f} x '
              f'{hi.z - lo.z:.2f}  z {lo.z:+.2f}..{hi.z:+.2f}')
    print('[marine] build time %.1fs' % (time.time() - t0))

    # ---------------- previews
    make_env()
    import marine_previews
    marine_previews.run(stage, render, PARTS)
    clear_stage()

    # ---------------- save
    for c in ast_colls():
        lc = _layer_coll(c.name)
        if lc:
            lc.exclude = False
    prv = bpy.data.collections.get(PRV)
    if prv:
        for o in list(prv.objects):
            bpy.data.objects.remove(o)
        bpy.data.collections.remove(prv)
    cam = bpy.data.objects.get('CAM_Marine_Preview')
    if cam:
        bpy.data.objects.remove(cam)
    for m in list(bpy.data.materials):
        if m.name.startswith('M_PRV_') and m.users == 0:
            bpy.data.materials.remove(m)
    if SAVE:
        common.save_blend(common.ASSETS / 'marine.blend')
    print('[marine] TOTAL_TRIS', sum(TRIS.values()))
    print('[marine] done in %.1fs' % (time.time() - t0))


try:
    main()
except BaseException:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
