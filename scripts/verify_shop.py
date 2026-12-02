"""Open assets/shop.blend headless and print its collections, object/light counts and triangle counts.
Run: Blender -b --factory-startup --python scripts/verify_shop.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402  (queues for the machine-wide Blender slot)
import bpy  # noqa: E402


def tris(coll, depsgraph):
    n = 0
    for o in coll.all_objects:
        if o.type != "MESH":
            continue
        me = o.evaluated_get(depsgraph).to_mesh()
        me.calc_loop_triangles()
        n += len(me.loop_triangles)
        o.evaluated_get(depsgraph).to_mesh_clear()
    return n


def main():
    path = str(common.ASSETS / "shop.blend")
    bpy.ops.wm.open_mainfile(filepath=path)
    dg = bpy.context.evaluated_depsgraph_get()
    for top, lg in (("AST_Shop", "LGT_Shop"), ("AST_ShopRoadSign", "LGT_ShopRoadSign")):
        c = bpy.data.collections.get(top)
        assert c is not None, top
        assert lg in [ch.name for ch in c.children], lg
        lights = [o for o in bpy.data.collections[lg].all_objects if o.type == "LIGHT"]
        print("VERIFY %s objects=%d lights=%d tris=%d" % (top, len(c.all_objects), len(lights), tris(c, dg)))
    tv = bpy.data.objects["Shop_Trim_Vertical"]
    zmax = max(v.co.z for v in tv.data.vertices)
    rotated = [o.name for o in bpy.data.collections["AST_Shop"].all_objects
               if o.type == "MESH" and o.parent is None and o.matrix_world.to_3x3().to_euler().to_quaternion().angle > 1e-4]
    print("VERIFY Shop_Trim_Vertical local_zmax=%.3f identity=%s  rotated_mesh_objects=%d %s" % (
        zmax, tv.matrix_world == tv.matrix_world.Identity(4), len(rotated), rotated[:8]))
    g = bpy.data.objects["Shop_PorchFixture_Glass"]
    vs = [g.matrix_world @ v.co for v in g.data.vertices]
    print("VERIFY porch globes x %.2f..%.2f y %.2f..%.2f z %.2f..%.2f" % (min(v.x for v in vs), max(v.x for v in vs), min(v.y for v in vs), max(v.y for v in vs), min(v.z for v in vs), max(v.z for v in vs)))
    print("VERIFY blend1_exists=%s tmp_exists=%s" % (os.path.exists(path + "1"), os.path.exists(str(common.ASSETS / "shop_tmp_write.blend"))))
    print("VERIFY_OK")


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
