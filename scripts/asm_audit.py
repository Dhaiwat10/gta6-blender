"""Post-build audit (grounding, corridors, veg in structures, placeholder / missing materials) and stats."""
import json
import os

import bpy
import numpy as np

import asm_config as C
import asm_lib as L

VEG_CATS = {"veg", "palm", "mangrove", "litter"}


def _corridor_bad(x, y, z, flags_list):
    x, y, z = np.asarray(x), np.asarray(y), np.asarray(z)
    land = (x < 20.0) | (x > 340.0)
    road = land & (np.abs(y) < 6.5)
    bridge = (~land) & (np.abs(y) < 6.5)          # nothing may stand under / on the bridge deck
    via = (x > -10.0) & (x < 374.0) & (np.abs(y - 30.0) < 3.5) & (z > 4.5)
    if flags_list is not None:
        via &= np.array(["viaduct" not in f for f in flags_list], dtype=bool)
        bridge &= np.array(["deck" not in f for f in flags_list], dtype=bool)   # lamps on the barrier
    return road | bridge | via


def audit():
    report = dict(floating=[], buried=[], corridor=[], veg_in_struct=[], placeholder=[], missing_images=[])
    fps = [(a + 0.25, b - 0.25, c + 0.25, d - 0.25) for (a, b, c, d) in L.FOOTPRINTS.values()]
    hard_rects = [r for r in C.NO_VEG[:4]]          # pad, apron, dock, seawall
    # single items
    if L.REG:
        X = np.array([r["x"] for r in L.REG]); Y = np.array([r["y"] for r in L.REG]); Z = np.array([r["z"] for r in L.REG])
        G = L.H(X, Y)
        for r, g in zip(L.REG, G):
            if r["ground"]:
                dz = r["z"] - g
                if dz > 0.05:
                    report["floating"].append("%s (%s) +%.2f m" % (r["name"], r["src"], dz))
                elif dz < -0.15:
                    report["buried"].append("%s (%s) %.2f m" % (r["name"], r["src"], dz))
        bad = _corridor_bad(X, Y, Z, [r["flags"] for r in L.REG])
        for r, b in zip(L.REG, bad):
            if b and r["cat"] not in ("structure",):
                report["corridor"].append("%s (%s) at (%.1f, %.1f)" % (r["name"], r["src"], r["x"], r["y"]))
        for r in L.REG:
            if r["cat"] in VEG_CATS:
                xa, ya = np.array([r["x"]]), np.array([r["y"]])
                if L.in_rects(xa, ya, fps + hard_rects)[0]:
                    report["veg_in_struct"].append("%s (%s) at (%.1f, %.1f)" % (r["name"], r["src"], r["x"], r["y"]))
    # scatter arrays
    for a in L.REG_ARR:
        x, y, z = a["x"], a["y"], a["z"]
        if a["ground"]:
            g = L.H(x, y)
            dz = z - g
            nf, nb = int((dz > 0.05).sum()), int((dz < -0.15).sum())
            if nf:
                report["floating"].append("%s: %d of %d points float (max +%.2f)" % (a["name"], nf, len(x), dz.max()))
            if nb:
                report["buried"].append("%s: %d of %d points buried (min %.2f)" % (a["name"], nb, len(x), dz.min()))
        nc = int(_corridor_bad(x, y, z, None).sum())
        if nc:
            report["corridor"].append("%s: %d points in road/bridge/viaduct corridor" % (a["name"], nc))
        if a["cat"] in VEG_CATS:
            ni = int(L.in_rects(x, y, fps + hard_rects).sum())
            if ni:
                report["veg_in_struct"].append("%s: %d points in buildings/pad/dock" % (a["name"], ni))
    for m in bpy.data.materials:
        if m.users and m.get("placeholder"):
            report["placeholder"].append(m.name)
    for img in bpy.data.images:
        if img.users == 0 or img.source not in ("FILE", "SEQUENCE", "TILED"):
            continue
        if img.packed_file is None and not os.path.exists(bpy.path.abspath(img.filepath)):
            report["missing_images"].append("%s (%s)" % (img.name, img.filepath))
    L.log("================ AUDIT ================")
    for k, v in report.items():
        L.log("%-16s %d" % (k, len(v)))
        for line in v[:40]:
            L.log("    " + line)
        if len(v) > 40:
            L.log("    ... %d more" % (len(v) - 40))
    return report


def stats():
    dg = bpy.context.evaluated_depsgraph_get()
    cache = {}
    tris = 0
    n_inst = 0
    n_obj = 0
    for oi in dg.object_instances:
        ob = oi.object
        if ob.type != "MESH":
            continue
        if oi.is_instance:
            n_inst += 1
        else:
            n_obj += 1
        key = ob.data.name if ob.data else ob.name
        if key not in cache:
            me = ob.data
            try:
                me.calc_loop_triangles()
            except Exception:
                pass
            cache[key] = len(me.loop_triangles)
        tris += cache[key]
    gn_points = sum(len(a["x"]) for a in L.REG_ARR)
    s = dict(rendered_tris=tris, mesh_objects=n_obj, mesh_instances=n_inst, gn_points=gn_points,
             empties_instances=sum(1 for o in bpy.data.objects if o.instance_type == "COLLECTION"),
             objects_total=len(bpy.data.objects), materials=len(bpy.data.materials), images=len(bpy.data.images))
    L.log("================ STATS ================")
    for k, v in s.items():
        L.log("%-18s %s" % (k, "{:,}".format(v)))
    rows, tot = L.texture_table()
    L.log("textures: %d images, %.0f MB uncompressed in memory" % (len(rows), tot))
    for mb, name, w, h, fl in rows[:15]:
        L.log("    %7.1f MB  %4dx%-4d %s %s" % (mb, w, h, "float" if fl else "byte ", name))
    s["texture_images"] = len(rows)
    s["texture_mb"] = round(tot, 1)
    # per-category counts
    cats = {}
    for r in L.REG:
        cats[r["cat"]] = cats.get(r["cat"], 0) + 1
    for a in L.REG_ARR:
        cats[a["cat"]] = cats.get(a["cat"], 0) + len(a["x"])
    s["by_category"] = cats
    L.log("by category: %s" % cats)
    return s


def write_json(path, audit_rep, st):
    def conv(o):
        if isinstance(o, set):
            return sorted(o)
        return str(o)
    with open(path, "w") as f:
        json.dump(dict(audit=audit_rep, stats=st, missing=L.MISSING,
                       scatter=[dict(name=a["name"], src=a["src"], n=len(a["x"])) for a in L.REG_ARR]),
                  f, indent=1, default=conv)
