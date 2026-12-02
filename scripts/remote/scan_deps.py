"""List every external file a .blend reads at render time (Blender script, read-only).

    Blender -b --factory-startup --python scripts/remote/scan_deps.py -- \
        --blend scene/keys_scene.blend --out /tmp/scan.json

Called by scripts/remote/bundle.py (plain Python), which turns the JSON into the upload set.
Opens the file once (load_ui=False), never saves, never renders, exits with os._exit.

Reports, for each datablock that can point at a file on disk:
  images (incl. UDIM tiles / sequences), libraries, volumes (VDB), fonts, cache files (Alembic/USD),
  sounds, movie clips, external IES files in any node tree, text blocks loaded from disk,
  disk caches of modifiers / particle systems / geometry-node bakes,
and for each one: the raw path, whether it is packed, absolute or relative ('//'), the resolved
absolute path, whether it exists and its size. Also flags Python-expression drivers that will
NOT run under --factory-startup (auto-run scripts is off there).

On this Mac it waits for one of the machine-wide Blender slots (scripts/common.py) so it does not
add a process on top of the running renders; set KEYS_SLOT_HELD=1 to skip that (e.g. remote).
"""
import json
import os
import sys
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
ROOT = os.path.dirname(SCRIPTS)


def _args():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

    def get(n, d=None):
        return a[a.index(n) + 1] if n in a and a.index(n) + 1 < len(a) else d
    return get("--blend", os.path.join(ROOT, "scene", "keys_scene.blend")), get("--out", None)


def _file_info(raw, library=None, packed=False):
    rec = {"raw": raw, "packed": bool(packed)}
    if not raw:
        rec.update(kind="empty", abs=None, exists=False, size=None)
        return rec
    if raw.startswith("<builtin>"):
        rec.update(kind="builtin", abs=None, exists=True, size=0)
        return rec
    rec["relative"] = raw.startswith("//")
    try:
        ab = bpy.path.abspath(raw, library=library) if library is not None else bpy.path.abspath(raw)
    except TypeError:
        ab = bpy.path.abspath(raw)
    ab = os.path.normpath(ab)
    rec["abs"] = ab
    rec["exists"] = os.path.exists(ab)
    rec["size"] = os.path.getsize(ab) if os.path.isfile(ab) else None
    rec["kind"] = "relative" if rec["relative"] else "absolute"
    return rec


def _lib(idb):
    return idb.library.filepath if getattr(idb, "library", None) else None


def scan_images():
    out = []
    for img in bpy.data.images:
        if img.source in ("VIEWER",) or img.name in ("Render Result", "Viewer Node"):
            continue
        packed = img.packed_file is not None or (hasattr(img, "packed_files") and len(img.packed_files) > 0)
        rec = dict(name=img.name, source=img.source, users=img.users, fake_user=img.use_fake_user,
                   library=_lib(img), colorspace=getattr(img.colorspace_settings, "name", None))
        if img.source == "GENERATED":
            rec.update(raw="", packed=packed, kind="generated", abs=None, exists=True, size=0)
            out.append(rec)
            continue
        rec.update(_file_info(img.filepath, img.library, packed))
        if img.packed_file is not None:
            rec["packed_size"] = img.packed_file.size
        if img.source == "TILED":
            tiles = []
            for t in img.tiles:
                p = rec["abs"].replace("<UDIM>", str(t.number)) if rec.get("abs") else None
                tiles.append(dict(number=t.number, abs=p, exists=bool(p and os.path.exists(p)),
                                  size=os.path.getsize(p) if p and os.path.isfile(p) else None))
            rec["tiles"] = tiles
        if img.source in ("SEQUENCE", "MOVIE"):
            rec["note"] = "image sequence / movie: every frame file is needed (bundle.py adds the folder)"
        out.append(rec)
    return out


def scan_simple(coll, attr="filepath", extra=None):
    out = []
    for idb in coll:
        packed = getattr(idb, "packed_file", None) is not None
        raw = getattr(idb, attr, "") or ""
        rec = dict(name=idb.name, users=idb.users, library=_lib(idb))
        rec.update(_file_info(raw, getattr(idb, "library", None), packed))
        if extra:
            rec.update(extra(idb))
        out.append(rec)
    return out


def scan_libraries():
    out = []
    for lib in bpy.data.libraries:
        rec = dict(name=lib.name, users=lib.users)
        rec.update(_file_info(lib.filepath, None, lib.packed_file is not None))
        out.append(rec)
    return out


def _node_trees():
    for m in bpy.data.materials:
        if m.node_tree:
            yield "material", m.name, m.node_tree, m.library
    for w in bpy.data.worlds:
        if w.node_tree:
            yield "world", w.name, w.node_tree, w.library
    for l in bpy.data.lights:
        if getattr(l, "node_tree", None):
            yield "light", l.name, l.node_tree, l.library
    for g in bpy.data.node_groups:
        yield "node_group", g.name, g, g.library


def scan_ies():
    out = []
    for kind, name, nt, lib in _node_trees():
        for n in nt.nodes:
            if n.type == "TEX_IES":
                mode = getattr(n, "mode", "INTERNAL")
                rec = dict(owner="%s:%s" % (kind, name), node=n.name, mode=mode)
                if mode == "EXTERNAL":
                    rec.update(_file_info(n.filepath, lib, False))
                else:
                    rec.update(kind="internal_text", raw=getattr(n.ies, "name", None) if n.ies else None,
                               packed=True, abs=None, exists=True, size=0)
                out.append(rec)
    return out


def scan_texts():
    out = []
    for t in bpy.data.texts:
        rec = dict(name=t.name, in_memory=t.is_in_memory, use_module=getattr(t, "use_module", False))
        if t.filepath and not t.is_in_memory:
            rec.update(_file_info(t.filepath, t.library, False))
        else:
            rec.update(kind="internal_text", raw=t.filepath, packed=True, abs=None, exists=True, size=0)
        out.append(rec)
    return out


def scan_disk_caches():
    """Modifier / particle / GN-bake caches that live on disk (would need uploading)."""
    out = []

    def pc(owner, cache):
        if cache is None:
            return
        if getattr(cache, "use_disk_cache", False) or getattr(cache, "use_external", False):
            out.append(dict(owner=owner, kind="point_cache", disk=True, raw=getattr(cache, "filepath", ""),
                            name=getattr(cache, "name", ""), external=getattr(cache, "use_external", False)))

    for ob in bpy.data.objects:
        for md in ob.modifiers:
            own = "%s/%s(%s)" % (ob.name, md.name, md.type)
            if md.type == "FLUID" and getattr(md, "fluid_type", "") == "DOMAIN":
                ds = md.domain_settings
                out.append(dict(owner=own, kind="fluid_cache", **_file_info(ds.cache_directory, ob.library)))
            elif md.type == "OCEAN" and getattr(md, "is_cached", False):
                out.append(dict(owner=own, kind="ocean_cache", **_file_info(md.filepath, ob.library)))
            elif md.type == "MESH_SEQUENCE_CACHE" and md.cache_file:
                out.append(dict(owner=own, kind="mesh_sequence_cache", **_file_info(md.cache_file.filepath, ob.library)))
            elif md.type == "NODES":
                bd = getattr(md, "bake_directory", "")
                bakes = getattr(md, "bakes", None)
                disk = []
                if bakes is not None:
                    for b in bakes:
                        tgt = getattr(b, "bake_target", "INHERIT")
                        if tgt == "DISK" or (tgt == "INHERIT" and getattr(md, "bake_target", "PACKED") == "DISK"):
                            disk.append(dict(id=b.bake_id, dir=getattr(b, "directory", "") or bd))
                if disk:
                    out.append(dict(owner=own, kind="gn_bake_disk", bakes=disk, **_file_info(bd, ob.library)))
            elif md.type in ("CLOTH", "SOFT_BODY"):
                pc(own, getattr(md, "point_cache", None))
            elif md.type == "DYNAMIC_PAINT" and md.canvas_settings:
                for s in md.canvas_settings.canvas_surfaces:
                    pc(own + ":" + s.name, s.point_cache)
        for ps in ob.particle_systems:
            pc("%s/particles:%s" % (ob.name, ps.name), ps.point_cache)
    for sc in bpy.data.scenes:
        rbw = sc.rigidbody_world
        if rbw:
            pc("%s/rigidbody" % sc.name, rbw.point_cache)
    return out


def scan_drivers():
    """Scripted drivers that are not 'simple expressions' need auto-run Python, which
    --factory-startup disables: they would silently evaluate to 0 on the remote machine."""
    bad, n_total = [], 0
    pools = [bpy.data.objects, bpy.data.materials, bpy.data.worlds, bpy.data.node_groups, bpy.data.scenes,
             bpy.data.meshes, bpy.data.lights, bpy.data.cameras, bpy.data.shape_keys, bpy.data.curves]
    seen = set()
    for pool in pools:
        for idb in pool:
            targets = [idb]
            nt = getattr(idb, "node_tree", None)
            if nt is not None:
                targets.append(nt)
            for t in targets:
                if id(t) in seen:
                    continue
                seen.add(id(t))
                ad = getattr(t, "animation_data", None)
                if not ad:
                    continue
                for fc in ad.drivers:
                    n_total += 1
                    d = fc.driver
                    if d.type == "SCRIPTED" and not getattr(d, "is_simple_expression", True):
                        bad.append(dict(owner=t.name, path=fc.data_path, expr=d.expression))
    return dict(total=n_total, needs_autoexec=bad)


def main():
    blend, out = _args()
    if not os.environ.get("KEYS_SLOT_HELD") and os.path.isfile(os.path.join(SCRIPTS, "common.py")):
        sys.path.insert(0, SCRIPTS)
        import common  # noqa: F401  (waits for a machine-wide Blender slot on the shared Mac)
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
    sc = bpy.context.scene
    res = dict(
        blend=os.path.abspath(blend), blend_size=os.path.getsize(blend), root=ROOT,
        blender=bpy.app.version_string, build_hash=bpy.app.build_hash.decode() if isinstance(bpy.app.build_hash, bytes) else str(bpy.app.build_hash),
        use_autopack=bpy.data.use_autopack,
        scene=dict(name=sc.name, engine=sc.render.engine, frame_start=sc.frame_start, frame_end=sc.frame_end,
                   fps=sc.render.fps, res=[sc.render.resolution_x, sc.render.resolution_y],
                   output=sc.render.filepath, cameras=sorted(o.name for o in bpy.data.objects if o.type == "CAMERA"),
                   time=sc.get("keys_time"), sky_mode=sc.get("sky_mode")),
        images=scan_images(),
        libraries=scan_libraries(),
        volumes=scan_simple(bpy.data.volumes, extra=lambda v: dict(is_sequence=getattr(v, "is_sequence", False),
                                                                   rendered_users=[o.name for o in bpy.data.objects if o.data == v and not o.hide_render])),
        fonts=scan_simple(bpy.data.fonts),
        cache_files=scan_simple(bpy.data.cache_files),
        sounds=scan_simple(bpy.data.sounds),
        movieclips=scan_simple(bpy.data.movieclips),
        ies=scan_ies(),
        texts=scan_texts(),
        disk_caches=scan_disk_caches(),
        drivers=scan_drivers(),
        counts=dict(objects=len(bpy.data.objects), materials=len(bpy.data.materials), images=len(bpy.data.images),
                    node_groups=len(bpy.data.node_groups)),
    )
    s = json.dumps(res, indent=1)
    if out:
        with open(out, "w") as f:
            f.write(s)
        print("[scan_deps] wrote", out)
    else:
        print(s)


if __name__ == "__main__":
    try:
        main()
        sys.stdout.flush()
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
