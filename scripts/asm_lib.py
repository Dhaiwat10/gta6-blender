"""Assembly helpers: appending (real / instance sources), placement, GN point scatter,
material + image dedupe, a placement registry used by the audit."""
import math
import os
import re

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

import asm_config as C
import common
import terrain_fn

MISSING = []          # human-readable list of skipped files / collections
REG = []              # placed items: dict(name, cat, x, y, z, mode, flags)
REG_ARR = []          # scatter arrays: dict(name, cat, x, y, z, mode)
FOOTPRINTS = {}       # name -> (x0, x1, y0, y1) world xy bbox of placed structures
_names_cache = {}
_src_cache = {}


def log(*a):
    print("[assemble]", *a, flush=True)


def H(x, y):
    return terrain_fn.height(x, y)


# --------------------------------------------------------------------------- files / collections
def asset_path(key):
    return common.ASSETS / C.FILES[key]


def lib_collections(key):
    p = asset_path(key)
    if not p.exists():
        return None
    k = (str(p), p.stat().st_mtime)
    if k not in _names_cache:
        with bpy.data.libraries.load(str(p), link=False) as (src, _dst):
            _names_cache[k] = set(src.collections)
    return _names_cache[k]


def has(key, coll_name):
    names = lib_collections(key)
    return names is not None and coll_name in names


def _append_raw(key, coll_name):
    names = lib_collections(key)
    if names is None:
        msg = "MISSING file assets/%s (needed for %s)" % (C.FILES[key], coll_name)
        if msg not in MISSING:
            MISSING.append(msg)
            log(msg)
        return None
    if coll_name not in names:
        msg = "MISSING collection %s in assets/%s" % (coll_name, C.FILES[key])
        if msg not in MISSING:
            MISSING.append(msg)
            log(msg)
        return None
    p = str(asset_path(key))
    with bpy.data.libraries.load(p, link=False) as (src, dst):
        dst.collections = [coll_name]
    coll = dst.collections[0]
    common._drop_empty_library(p)
    return coll


def link_child(parent, coll):
    for p in list(bpy.data.collections) + [bpy.context.scene.collection]:
        if p != parent and coll.name in p.children:
            p.children.unlink(coll)
    if coll.name not in parent.children:
        parent.children.link(coll)


def top_collection(name):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
    if c.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(c)
    return c


def sub_collection(name, parent):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if c.name not in parent.children:
        parent.children.link(c)
    return c


# --------------------------------------------------------------------------- instance sources
def src(spec):
    """'file:AST_Coll' -> appended collection inside the excluded SRC_Library (cached), or None."""
    if spec in _src_cache:
        return _src_cache[spec]
    key, name = spec.split(":", 1)
    coll = _append_raw(key, name)
    if coll is not None:
        lib = top_collection("SRC_Library")
        link_child(lib, coll)
        coll.use_fake_user = True
        lc = bpy.context.view_layer.layer_collection.children.get("SRC_Library")
        if lc:
            lc.exclude = True
    _src_cache[spec] = coll
    return coll


def uses_tint(coll):
    for ob in coll.all_objects:
        for slot in getattr(ob, "material_slots", []):
            m = slot.material
            if m and m.node_tree and any(n.type == "OBJECT_INFO" and n.outputs["Color"].is_linked
                                         for n in m.node_tree.nodes):
                return True
    return False


def inst(spec_or_coll, loc, rot=0.0, scale=1.0, coll=None, name=None, cat="prop", ground=True, flags=()):
    s = src(spec_or_coll) if isinstance(spec_or_coll, str) else spec_or_coll
    if s is None:
        return None
    ob = bpy.data.objects.new(name or ("I_" + s.name.replace("AST_", "")), None)
    ob.instance_type = "COLLECTION"
    ob.instance_collection = s
    ob.empty_display_size = 0.5
    ob.location = Vector(loc)
    ob.rotation_euler = (0.0, 0.0, math.radians(rot))
    ob.scale = (scale, scale, scale)
    (coll or bpy.context.scene.collection).objects.link(ob)
    REG.append(dict(name=ob.name, cat=cat, x=loc[0], y=loc[1], z=loc[2], ground=ground, flags=set(flags),
                    src=s.name))
    return ob


# --------------------------------------------------------------------------- real placement
def place_real(key, coll_name, parent, loc=(0, 0, 0), rot=0.0, pitch=0.0, cat="structure", ground=False,
               flags=()):
    """Append coll as real objects under `parent`, parent its top-level objects to an empty PLC_<name>
    and move the empty. Returns (collection, root_empty) or (None, None)."""
    coll = _append_raw(key, coll_name)
    if coll is None:
        return None, None
    link_child(parent, coll)
    root = bpy.data.objects.new("PLC_" + coll.name.replace("AST_", ""), None)
    root.empty_display_size = 2.0
    coll.objects.link(root)
    for ob in list(coll.all_objects):
        if ob is root or ob.parent is not None:
            continue
        mw = ob.matrix_world.copy()
        ob.parent = root
        ob.matrix_parent_inverse = Matrix.Identity(4)
        ob.matrix_world = mw
    root.location = Vector(loc)
    root.rotation_euler = Euler((0.0, -math.radians(pitch), math.radians(rot)))
    REG.append(dict(name=root.name, cat=cat, x=loc[0], y=loc[1], z=loc[2], ground=ground, flags=set(flags),
                    src=coll.name))
    return coll, root


def dup_real(coll, root, parent, suffix, loc, rot=0.0, pitch=0.0, cat="structure", ground=False, flags=()):
    """Linked duplicate (shared mesh data) of a real-placed hierarchy."""
    new = bpy.data.collections.new(coll.name + "_" + suffix)
    parent.children.link(new)
    lgt = None
    mapping = {}
    for ob in coll.all_objects:
        c = ob.copy()
        mapping[ob] = c
        if ob.type == "LIGHT":
            if lgt is None:
                lgt = bpy.data.collections.new("LGT_" + new.name.replace("AST_", ""))
                new.children.link(lgt)
            lgt.objects.link(c)
        else:
            new.objects.link(c)
    for ob, c in mapping.items():
        if ob.parent in mapping:
            c.parent = mapping[ob.parent]
    r = mapping[root]
    r.location = Vector(loc)
    r.rotation_euler = Euler((0.0, -math.radians(pitch), math.radians(rot)))
    REG.append(dict(name=r.name, cat=cat, x=loc[0], y=loc[1], z=loc[2], ground=ground, flags=set(flags),
                    src=coll.name))
    return new, r


def world_bbox(objs):
    mn = np.array([1e18, 1e18, 1e18])
    mx = -mn
    bpy.context.view_layer.update()
    for o in objs:
        if o.type != "MESH":
            continue
        M = np.array(o.matrix_world)
        bb = np.array([list(c) + [1.0] for c in o.bound_box])
        w = (M @ bb.T).T[:, :3]
        mn = np.minimum(mn, w.min(0))
        mx = np.maximum(mx, w.max(0))
    return mn, mx


def add_footprint(name, coll, margin=0.0, zmin_above=None):
    mn, mx = world_bbox(coll.all_objects)
    if mn[0] > mx[0]:
        return None
    FOOTPRINTS[name] = (mn[0] - margin, mx[0] + margin, mn[1] - margin, mx[1] + margin)
    return FOOTPRINTS[name]


# --------------------------------------------------------------------------- GN point scatter
def _gn_tree(s):
    name = "GN_Inst_" + s.name
    nt = bpy.data.node_groups.get(name)
    if nt is not None:
        return nt
    nt = bpy.data.node_groups.new(name, "GeometryNodeTree")
    nt.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    nt.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N = nt.nodes
    gi = N.new("NodeGroupInput"); gi.location = (-800, 0)
    go = N.new("NodeGroupOutput"); go.location = (400, 0)
    ci = N.new("GeometryNodeCollectionInfo"); ci.location = (-400, -150)
    ci.inputs["Collection"].default_value = s
    try:
        ci.transform_space = "ORIGINAL"
    except Exception:
        pass
    iop = N.new("GeometryNodeInstanceOnPoints"); iop.location = (150, 0)
    attrs = {}
    for i, a in enumerate(("rx", "ry", "rz", "sc", "sx", "sy", "sz")):
        na = N.new("GeometryNodeInputNamedAttribute"); na.location = (-600, -300 - 120 * i)
        na.data_type = "FLOAT"
        na.inputs["Name"].default_value = a
        attrs[a] = na
    comb = N.new("ShaderNodeCombineXYZ"); comb.location = (-300, -350)
    e2r = N.new("FunctionNodeEulerToRotation"); e2r.location = (-120, -350)
    scomb = N.new("ShaderNodeCombineXYZ"); scomb.location = (-300, -650)       # per-axis scale = sc * (sx, sy, sz)
    smul = N.new("ShaderNodeVectorMath"); smul.location = (-120, -650); smul.operation = "SCALE"
    L = nt.links
    L.new(gi.outputs[0], iop.inputs["Points"])
    L.new(ci.outputs[0], iop.inputs["Instance"])
    L.new(attrs["rx"].outputs["Attribute"], comb.inputs["X"])
    L.new(attrs["ry"].outputs["Attribute"], comb.inputs["Y"])
    L.new(attrs["rz"].outputs["Attribute"], comb.inputs["Z"])
    L.new(comb.outputs[0], e2r.inputs[0])
    L.new(e2r.outputs[0], iop.inputs["Rotation"])
    L.new(attrs["sx"].outputs["Attribute"], scomb.inputs["X"])
    L.new(attrs["sy"].outputs["Attribute"], scomb.inputs["Y"])
    L.new(attrs["sz"].outputs["Attribute"], scomb.inputs["Z"])
    L.new(scomb.outputs[0], smul.inputs[0])
    L.new(attrs["sc"].outputs["Attribute"], smul.inputs["Scale"])
    L.new(smul.outputs[0], iop.inputs["Scale"])
    L.new(iop.outputs[0], go.inputs[0])
    return nt


def gn_scatter(name, spec, P, rz, sc, coll, rx=None, ry=None, cat="veg", ground=True, sxyz=None):
    """One GN object that instances collection `spec` on the points P[N,3] (yaw rz rad, scale sc,
    optional per-axis multipliers sxyz[N,3], tilt rx/ry rad)."""
    s = src(spec) if isinstance(spec, str) else spec
    P = np.asarray(P, dtype=np.float64).reshape(-1, 3)
    n = len(P)
    if s is None or n == 0:
        return None
    me = bpy.data.meshes.new(name + "_pts")
    me.vertices.add(n)
    me.vertices.foreach_set("co", P.astype(np.float32).ravel())
    zeros = np.zeros(n, dtype=np.float32)
    S3 = np.ones((n, 3), dtype=np.float32) if sxyz is None else np.asarray(sxyz, dtype=np.float32).reshape(n, 3)
    for a, arr in (("rx", rx), ("ry", ry), ("rz", rz), ("sc", sc), ("sx", S3[:, 0]), ("sy", S3[:, 1]), ("sz", S3[:, 2])):
        arr = zeros if arr is None else np.broadcast_to(np.asarray(arr, dtype=np.float32), (n,))
        at = me.attributes.new(a, "FLOAT", "POINT")
        at.data.foreach_set("value", np.ascontiguousarray(arr))
    me.update()
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    mod = ob.modifiers.new("Scatter", "NODES")
    mod.node_group = _gn_tree(s)
    REG_ARR.append(dict(name=name, cat=cat, x=P[:, 0].copy(), y=P[:, 1].copy(), z=P[:, 2].copy(), ground=ground,
                        src=s.name))
    return ob


# --------------------------------------------------------------------------- dedupe
PROTECT = (re.compile(r"^M_HW_Concrete"), re.compile(r"^M_Viaduct_"), re.compile(r"^M_Shop_"),
           re.compile(r"_t[0-9a-fA-F]{6}"), re.compile(r"^M_PH_"))
SUFFIX = re.compile(r"^(.*)\.(\d{3})$")


def _img_key(img):
    pf = img.packed_file
    return (tuple(img.size), pf.size if pf else os.path.basename(img.filepath), img.is_float if hasattr(img, "is_float") else 0)


def _mat_sig(m):
    nt = m if isinstance(m, bpy.types.NodeTree) else getattr(m, "node_tree", None)
    if nt is None:
        return None
    sig = []
    for n in sorted(nt.nodes, key=lambda n: n.name):
        item = [n.type, SUFFIX.sub(r"\1", n.name)]
        if n.type == "TEX_IMAGE" and n.image:
            item.append(SUFFIX.sub(r"\1", n.image.name))
        if n.type == "GROUP" and n.node_tree:
            item.append(SUFFIX.sub(r"\1", n.node_tree.name))
        if n.type in ("VALUE", "RGB"):
            item.append(tuple(round(v, 4) for v in np.ravel(n.outputs[0].default_value)))
        for i in n.inputs:
            if not i.is_linked and hasattr(i, "default_value"):
                try:
                    item.append(tuple(round(float(v), 4) for v in np.ravel(i.default_value)))
                except Exception:
                    pass
        sig.append(tuple(item))
    return tuple(sig)


def dedupe(lib_names=()):
    """Merge X.00N datablocks into X: images (same size + packed size), node groups and materials
    (library names, or identical node signature). Deliberate copies (PROTECT) are left alone."""
    stats = dict(images=0, groups=0, materials=0)
    # images
    for img in list(bpy.data.images):
        m = SUFFIX.match(img.name)
        if not m:
            continue
        base = bpy.data.images.get(m.group(1))
        if base is None or base == img:
            continue
        if _img_key(base) == _img_key(img):
            img.user_remap(base)
            bpy.data.images.remove(img)
            stats["images"] += 1
    # node groups (repeat: nested groups)
    for _ in range(3):
        for ng in list(bpy.data.node_groups):
            m = SUFFIX.match(ng.name)
            if not m or ng.name.startswith("GN_Inst_"):
                continue
            base = bpy.data.node_groups.get(m.group(1))
            if base is None or base == ng or base.bl_idname != ng.bl_idname:
                continue
            if base.name.startswith("NG_") or _mat_sig(base) == _mat_sig(ng):
                ng.user_remap(base)
                bpy.data.node_groups.remove(ng)
                stats["groups"] += 1
    for mat in list(bpy.data.materials):
        m = SUFFIX.match(mat.name)
        if not m:
            continue
        bname = m.group(1)
        if any(p.search(bname) for p in PROTECT) and bname not in lib_names:
            # deliberate copies: only merge exact re-appends of the same asset material
            if _mat_sig(bpy.data.materials.get(bname) or mat) != _mat_sig(mat):
                continue
        base = bpy.data.materials.get(bname)
        if base is None or base == mat:
            continue
        if base.get("placeholder") and not mat.get("placeholder"):
            # keep the real one: swap roles
            base.user_remap(mat)
            bpy.data.materials.remove(base)
            mat.name = bname
            stats["materials"] += 1
            continue
        if bname in lib_names or _mat_sig(base) == _mat_sig(mat):
            mat.user_remap(base)
            bpy.data.materials.remove(mat)
            stats["materials"] += 1
    # orphan purge
    try:
        bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    except Exception as e:
        log("orphans_purge:", e)
    return stats


def texture_table():
    rows = []
    tot = 0.0
    for img in bpy.data.images:
        if img.users == 0 or img.name in ("Render Result", "Viewer Node"):
            continue
        w, h = img.size
        ch = max(img.channels, 1)
        bpp = 4 * ch if img.is_float else ch
        mb = w * h * bpp / 1048576.0
        tot += mb
        rows.append((mb, img.name, w, h, img.is_float))
    rows.sort(reverse=True)
    return rows, tot


def halve_images(specs, min_size=2048):
    """Halve (and pack, so the smaller copy is what the .blend keeps) the image maps of the given sources."""
    imgs = set()
    for spec in specs:
        s = _src_cache.get(spec)
        if s is None:
            continue
        for ob in s.all_objects:
            for slot in getattr(ob, "material_slots", []):
                m = slot.material
                if m is None or m.node_tree is None:
                    continue
                for nd in m.node_tree.nodes:
                    if nd.type == "TEX_IMAGE" and nd.image is not None:
                        imgs.add(nd.image)
    saved = 0.0
    for img in imgs:
        w, h = img.size
        if max(w, h) < min_size:
            continue
        before = w * h * (16 if img.is_float else 4) / 1048576.0
        try:
            img.scale(max(1, w // 2), max(1, h // 2))
            img.pack()
        except Exception as e:
            log("halve %s failed: %s" % (img.name, e))
            continue
        saved += before * 0.75
        log("halved %s %dx%d -> %dx%d (packed)" % (img.name, w, h, img.size[0], img.size[1]))
    log("halve_images: ~%.0f MB saved" % saved)


# --------------------------------------------------------------------------- misc
def rng(seed):
    return np.random.default_rng(C.SEED + seed)


def in_rects(x, y, rects):
    x = np.asarray(x); y = np.asarray(y)
    m = np.zeros(x.shape, dtype=bool)
    for (x0, x1, y0, y1) in rects:
        m |= (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
    return m


def no_veg_mask(x, y, margin=0.0):
    """True where vegetation must not go (pads, decks, structures, road corridor on land)."""
    x = np.asarray(x, dtype=np.float64); y = np.asarray(y, dtype=np.float64)
    rects = [(a - margin, b + margin, c - margin, d + margin) for (a, b, c, d) in C.NO_VEG]
    rects += [(a - margin, b + margin, c - margin, d + margin) for (a, b, c, d) in FOOTPRINTS.values()]
    m = in_rects(x, y, rects)
    m |= np.abs(y) < 6.5 + margin               # road + 1 m shoulder (land and bridge)
    return m
