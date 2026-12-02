"""Write a relocatable COPY of a .blend: external paths inside the project become relative,
files outside the project get packed. Never touches the input unless --overwrite is given.

    Blender -b --factory-startup --python scripts/remote/make_relative.py -- \
        [--blend scene/keys_scene.blend] [--out scene/keys_scene_remote.blend] [--root <project>] \
        [--no-pack] [--overwrite]

Then bundle the copy:  python3 scripts/remote/bundle.py --blend scene/keys_scene_remote.blend
(render_film.py / render_shot.py must then be pointed at the copy, e.g. render_shot.py --blend;
simplest is to keep the copy's name only for the remote run).

Handles images (incl. UDIM / sequences), VDB volumes, fonts, sounds, movie clips, Alembic/USD
cache files, linked libraries and external IES nodes. Paths inside --root (default: the project
root, two levels above this file) are rewritten relative to the OUTPUT file's folder; paths outside
are packed when the datablock supports packing (images, fonts, sounds, volumes), otherwise listed
as 'copy into the project'. Missing files are listed and left alone.
Run when bundle.py reports absolute paths; bundle.py does not need it for relative/packed scenes.
"""
import os
import sys
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))


def _args():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

    def get(n, d=None):
        return a[a.index(n) + 1] if n in a and a.index(n) + 1 < len(a) else d
    root = os.path.abspath(get("--root", os.path.dirname(os.path.dirname(HERE))))
    blend = os.path.abspath(get("--blend", os.path.join(root, "scene", "keys_scene.blend")))
    out = os.path.abspath(get("--out", os.path.splitext(blend)[0] + "_remote.blend"))
    return root, blend, out, "--no-pack" not in a, "--overwrite" in a


def main():
    root, blend, out, do_pack, overwrite = _args()
    if os.path.normpath(out) == os.path.normpath(blend) and not overwrite:
        raise SystemExit("[make_relative] --out equals the input; refusing without --overwrite")
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
    try:
        bpy.context.preferences.filepaths.save_version = 0
    except Exception:
        pass
    out_dir = os.path.dirname(out)
    rel, packed, outside, missing = [], [], [], []

    def handle(label, idb, attr="filepath", lib=None, can_pack=True):
        raw = getattr(idb, attr, "") or ""
        if not raw or raw.startswith("<builtin>") or getattr(idb, "packed_file", None) is not None:
            return
        ab = os.path.normpath(bpy.path.abspath(raw, library=lib) if lib else bpy.path.abspath(raw))
        probe = ab.replace("<UDIM>", "1001")
        if getattr(idb, "source", "") == "SEQUENCE" or label.startswith("cache_dir"):
            probe = os.path.dirname(probe)
        if not os.path.exists(probe):
            missing.append((label, raw))
            return
        if ab.startswith(root + os.sep):
            new = "//" + os.path.relpath(ab, out_dir).replace(os.sep, "/")
            if new != raw:
                setattr(idb, attr, new)
                rel.append((label, raw, new))
        elif do_pack and can_pack and hasattr(idb, "pack"):
            try:
                idb.pack()
                packed.append((label, raw))
            except Exception as e:
                outside.append((label, raw + " (pack failed: %s)" % e))
        else:
            outside.append((label, raw))

    for img in bpy.data.images:
        if img.source in ("FILE", "TILED", "SEQUENCE", "MOVIE") and img.library is None:
            handle("image:" + img.name, img, can_pack=img.source in ("FILE", "TILED"))
    for v in bpy.data.volumes:
        if v.library is None:
            handle("volume:" + v.name, v)
    for f in bpy.data.fonts:
        if f.library is None:
            handle("font:" + f.name, f)
    for s in bpy.data.sounds:
        if s.library is None:
            handle("sound:" + s.name, s)
    for c in bpy.data.movieclips:
        if c.library is None:
            handle("movieclip:" + c.name, c, can_pack=False)
    for c in bpy.data.cache_files:
        if c.library is None:
            handle("cache_file:" + c.name, c, can_pack=False)
    for lib in bpy.data.libraries:
        handle("library:" + lib.name, lib, can_pack=False)
    trees = [m.node_tree for m in bpy.data.materials if m.node_tree and m.library is None]
    trees += [w.node_tree for w in bpy.data.worlds if w.node_tree and w.library is None]
    trees += [l.node_tree for l in bpy.data.lights if getattr(l, "node_tree", None) and l.library is None]
    trees += [g for g in bpy.data.node_groups if g.library is None]
    for nt in trees:
        for n in nt.nodes:
            if n.type == "TEX_IES" and getattr(n, "mode", "") == "EXTERNAL":
                handle("ies:%s/%s" % (nt.name, n.name), n, can_pack=False)

    bpy.ops.wm.save_as_mainfile(filepath=out, copy=True, relative_remap=False, compress=True)
    print("[make_relative] %s -> %s" % (blend, out))
    print("[make_relative] made relative: %d, packed: %d, outside project (copy them in): %d, missing: %d"
          % (len(rel), len(packed), len(outside), len(missing)))
    for lab, a, b in rel:
        print("   rel   %s: %s -> %s" % (lab, a, b))
    for lab, a in packed:
        print("   pack  %s: %s" % (lab, a))
    for lab, a in outside:
        print("   OUTSIDE %s: %s" % (lab, a))
    for lab, a in missing:
        print("   MISSING %s: %s" % (lab, a))


if __name__ == "__main__":
    try:
        main()
        sys.stdout.flush()
        os._exit(0)
    except SystemExit as e:
        print(e)
        sys.stdout.flush()
        os._exit(2)
    except Exception:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
