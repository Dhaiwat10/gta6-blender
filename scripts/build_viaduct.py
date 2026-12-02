"""Old railway viaduct (SCENE_SPEC 4.3): derelict 1910s concrete arch viaduct, later road deck on
steel beams, west part a fishing pier, middle section missing, east part abandoned.

Run:
  "/Applications/Blender.app/Contents/MacOS/Blender" -b --factory-startup --python "<ROOT>/scripts/build_viaduct.py"
  options after `--`:  --noprev (skip renders)   --views=three,arch,walk,gap,aerial,dusk
Output: assets/viaduct.blend (collection AST_Viaduct, lights in LGT_Viaduct), previews/viaduct_*.png
Helpers: viaduct_lib.py (mesh/material utilities), viaduct_parts.py (structure), viaduct_props.py (furniture).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math
import random
import time

import bmesh
import bpy
from mathutils import Matrix, Vector

import common
import viaduct_lib as L
import viaduct_parts as VP
import viaduct_props as PR
from viaduct_parts import Y0, DECK_TOP, POST_Y, RAIL_Z, pier_x, span_cx

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
SEED = 1916                       # Long Key viaduct opened 1907-1916; fixed seed for everything
N_PIER_VARIANTS = 3
N_SPAN_VARIANTS = 4
WEST_SPANS = list(range(0, 10))   # x -10 .. 150
EAST_SPANS = list(range(12, 24))  # x 182 .. 374
LAMP_XS = [(2.0, 1), (30.0, -1), (56.0, 1), (84.0, -1), (110.0, 1), (138.0, -1)]
BENCHES = [(14.0, 1), (44.5, -1), (97.0, 1), (123.5, -1)]
FISH_TABLE = (70.0, 1)
BARRELS = [(19.0, -1), (74.2, 1), (131.0, -1)]
LAMP_COLOR = (1.0, 0.64, 0.34)
LAMP_EMIS = 10.0                  # emissive strength (x LIGHTS_ON)
LAMP_WATTS = 110.0                 # area light per lamp
N_VEG = 16
BARRICADE_X = 147.3
BLEND = common.ASSETS / "viaduct.blend"


# =============================================================================== materials

def fallback_rust(b, P, pz, col, rough):
    n1 = b.noise(P, 4.0, 6.0, 0.65)
    n2 = b.noise(P, 22.0, 3.0, 0.6)
    c = b.mixc(b.mr(n1, 0.3, 0.7), (0.09, 0.035, 0.015), (0.32, 0.13, 0.045))
    c = b.mixc(b.mul(b.mr(n2, 0.55, 0.7), 0.5), c, (0.05, 0.03, 0.02))
    return c, b.mixf(n2, 0.7, 0.95), b.add(n1, b.mul(n2, 0.5))


def paint_material(name, color, wood=(0.22, 0.17, 0.12)):
    """Hand-applied sign paint, chipped and chalky where the sun has worked on it."""
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b = L.NB(nt)
    geo = b.node('ShaderNodeNewGeometry')
    P = geo.outputs['Position']
    chip = b.mr(b.noise(P, 9.0, 5.0, 0.7), 0.6, 0.66)
    chalk = b.mr(b.noise(P, 2.0, 3.0, 0.5), 0.35, 0.7)
    c = b.mixc(b.mul(chalk, 0.35), color, (0.8, 0.8, 0.78))
    c = b.mixc(chip, c, wood)
    b.set(bsdf.inputs['Base Color'], c)
    b.set(bsdf.inputs['Roughness'], b.mixf(chip, 0.62, 0.85))
    return m


def chainlink_material():
    name = "M_Viaduct_ChainLink"
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b = L.NB(nt)
    uvn = b.node('ShaderNodeUVMap', uv_map="UVMap")
    u, v, _ = b.sep(uvn.outputs['UV'])
    pitch = 0.055
    wires = None
    for sgn in (1.0, -1.0):
        a = b.math('DIVIDE', b.add(u, b.mul(v, sgn)), pitch)
        f = b.math('ABSOLUTE', b.sub(b.math('FRACT', a), 0.5))
        w = b.mr(f, 0.44, 0.47)
        wires = w if wires is None else b.math('MAXIMUM', wires, w)
    rust = b.mr(b.noise(uvn.outputs['UV'], 6.0, 4.0, 0.6), 0.6, 0.72)
    c = b.mixc(rust, (0.42, 0.43, 0.44), (0.24, 0.11, 0.05))
    b.set(bsdf.inputs['Base Color'], c)
    b.set(bsdf.inputs['Metallic'], b.mixf(rust, 0.85, 0.2))
    b.set(bsdf.inputs['Roughness'], b.mixf(rust, 0.42, 0.85))
    b.set(bsdf.inputs['Alpha'], wires)
    return m


def materials():
    M = {}
    M['conc'] = L.overlay_material('Concrete_Old', 'M_Viaduct_Concrete', (0.36, 0.35, 0.32), 0.9,
                                   concrete=True, guano=1.0, beam_rust=True, rail_rust=True, soffit=True,
                                   boardform=True, deck=True, fallback=L.fallback_concrete)
    M['rust'] = L.overlay_material('Metal_Rust', 'M_Viaduct_Rust', (0.22, 0.1, 0.05), 0.8, 0.2,
                                   guano=0.7, fallback=fallback_rust)
    M['galv'] = common.get_material('Metal_Galvanized', (0.5, 0.51, 0.52), 0.45, 1.0)
    M['wood'] = common.get_material('Wood_Dock', (0.36, 0.33, 0.29), 0.85)
    M['wood_pt'] = common.get_material('Wood_Painted', (0.6, 0.6, 0.6), 0.7)
    M['metal_pt'] = common.get_material('Metal_Painted', (0.5, 0.5, 0.5), 0.5)
    M['cream'] = paint_material('M_Viaduct_SignPaint_Cream', (0.78, 0.74, 0.62))
    M['red'] = paint_material('M_Viaduct_SignPaint_Red', (0.45, 0.06, 0.04))
    M['chain'] = chainlink_material()
    M['lamp'] = common.emissive_material('Viaduct_Lamp', LAMP_COLOR, LAMP_EMIS)
    return M


# =============================================================================== helpers

def instance(src, name, loc, rot_z, coll):
    o = bpy.data.objects.new(name, src.data)
    o.location = loc
    o.rotation_euler = (0, 0, rot_z)
    common.link_obj(o, coll)
    return o


def no_repeat_sequence(n, combos, rng):
    seq = []
    for i in range(n):
        choices = [c for c in combos if not seq or (c[0] != seq[-1][0])]
        if len(seq) >= 2:
            choices = [c for c in choices if c != seq[-2]] or choices
        seq.append(rng.choice(choices))
    return seq


# =============================================================================== structure

def build_structure(coll, M, rng):
    mats = (M['conc'], M['rust'])
    out = {}
    # ---- piers (instanced variants) ---------------------------------------------------
    pier_ks = [k for k in range(1, VP.N_PIERS) if k != 11]
    variants = []
    for v in range(N_PIER_VARIANTS):
        variants.append(VP.build_pier(f"Viaduct_Pier_V{v}", SEED + 100 + v, coll, mats))
    seq = no_repeat_sequence(len(pier_ks), [(v, r) for v in range(N_PIER_VARIANTS) for r in (0, 1)], rng)
    used = set()
    for k, (v, r) in zip(pier_ks, seq):
        loc = (pier_x(k), Y0, 0.0)
        if v not in used:
            o = variants[v]
            o.name = f"Viaduct_Pier_{k:02d}"
            o.location, o.rotation_euler = loc, (0, 0, math.pi * r)
            used.add(v)
        else:
            instance(variants[v], f"Viaduct_Pier_{k:02d}", loc, math.pi * r, coll)
    for v in range(N_PIER_VARIANTS):
        if v not in used:
            bpy.data.objects.remove(variants[v])
    # submerged stump of the removed pier at x=166
    st = VP.build_pier("Viaduct_Pier_11_Stump", SEED + 166, coll, mats, top=-2.4, spalls=False)
    st.location = (pier_x(11), Y0, 0)

    # ---- arch spans (instanced variants, 180-degree turns, no neighbour repeats) ------
    regular = WEST_SPANS + EAST_SPANS
    spans = [VP.build_span(f"Viaduct_Span_V{v}", SEED + 200 + v, coll, mats) for v in range(N_SPAN_VARIANTS)]
    seq = no_repeat_sequence(len(regular), [(v, r) for v in range(N_SPAN_VARIANTS) for r in (0, 1)], rng)
    used = set()
    for k, (v, r) in zip(regular, seq):
        loc = (span_cx(k), Y0, 0.0)
        if v not in used:
            o = spans[v]
            o.name = f"Viaduct_Span_{k:02d}"
            o.location, o.rotation_euler = loc, (0, 0, math.pi * r)
            used.add(v)
        else:
            instance(spans[v], f"Viaduct_Span_{k:02d}", loc, math.pi * r, coll)

    # ---- broken stubs at the missing section -----------------------------------------
    stubs = []
    for side, k, face, keep_west, seed in (('W', 10, VP.FRACT_W, True, SEED + 310), ('E', 11, VP.FRACT_E, False, SEED + 311)):
        cx = span_cx(k)
        cut, xf = VP.fracture_cutter(face - cx, keep_west, seed, amp=0.42)
        o = VP.build_span(f"Viaduct_Span_Stub{side}", seed, coll, mats, cut=cut)
        o.location = (cx, Y0, 0)
        # rebar out of the fracture face (local coords)
        r2 = random.Random(seed + 1)
        sgn = 1 if keep_west else -1

        def add_rebar(bm, xf=xf, sgn=sgn, r2=r2, cx=cx):
            for _ in range(11):
                y = r2.uniform(-2.1, 2.1)
                lx = face - cx
                zi = VP.ZC + math.sqrt(max(VP.R_IN ** 2 - lx * lx, 0))
                z = r2.choice([r2.uniform(zi + 0.05, zi + 0.2), r2.uniform(zi + 0.4, VP.Z_TOP - 0.1), VP.Z_TOP - 0.08])
                x0 = xf(y, z)
                ln = r2.uniform(0.3, 1.4)
                droop = r2.uniform(0.0, 0.8) * ln
                side = Vector((0, r2.uniform(-0.3, 0.3), 0))
                pts = [Vector((x0 - sgn * 0.3, y, z)), Vector((x0, y, z)),
                       Vector((x0 + sgn * ln * 0.5, y, z - droop * 0.2)) + side * 0.3,
                       Vector((x0 + sgn * ln, y, z - droop)) + side]
                L.sweep_bm(bm, pts, L.circle_profile(r2.uniform(0.011, 0.016), 6), mat=1)
        L.append_bm_to_obj(o, add_rebar)
        stubs.append(o)

    # ---- abutments ----------------------------------------------------------------------
    VP.build_abutment("Viaduct_Abutment_W", -12.65, pier_x(0) + 1.55, SEED + 401, coll, mats)
    VP.build_abutment("Viaduct_Abutment_E", 378.6, pier_x(24) - 1.55, SEED + 402, coll, mats)
    return out


def build_deck(coll, M, rng):
    mats = (M['conc'], M['rust'])
    removed = []
    cracks = []
    for k in WEST_SPANS:
        xa = -12.65 if k == 0 else pier_x(k) + 0.012
        VP.build_deck_intact(f"Viaduct_Deck_{k:02d}", xa, pier_x(k + 1) - 0.012, SEED + 500 + k, coll, mats)
    for k in EAST_SPANS:
        xb = 378.6 if k == EAST_SPANS[-1] else pier_x(k + 1) - 0.012
        o, info = VP.build_deck_cracked(f"Viaduct_Deck_{k:02d}", pier_x(k) + 0.012, xb, SEED + 500 + k, coll, mats, M['rust'])
        removed += info['removed']
        cracks += info['cracks']
    # deck stubs at the gap, with fracture + bars
    for side, xa, xb, face, keep_west, seed in (('W', 150.012, 154.2, VP.FRACT_W + 0.25, True, SEED + 520),
                                                ('E', 177.8, 181.988, VP.FRACT_E - 0.25, False, SEED + 521)):
        cut, xf = VP.fracture_cutter(face, keep_west, seed, amp=0.3, y_c=Y0, z0=4.4, z1=5.7)
        o = VP.build_deck_intact(f"Viaduct_Deck_Stub{side}", xa, xb, seed, coll, mats, cut=cut, n_spalls=(1, 2))
        r2 = random.Random(seed + 1)
        sgn = 1 if keep_west else -1

        def add_rebar(bm):
            for i in range(17):
                if r2.random() < 0.35:
                    continue
                y = -2.8 + 0.35 * i + r2.uniform(-0.04, 0.04)
                for z in (4.99, 5.16):
                    if r2.random() < 0.45:
                        continue
                    x0 = xf(y, z)
                    ln = r2.uniform(0.2, 1.5)
                    droop = r2.uniform(0.1, 1.0) * ln
                    pts = [Vector((x0 - sgn * 0.3, Y0 + y, z)), Vector((x0, Y0 + y, z)),
                           Vector((x0 + sgn * ln * 0.55, Y0 + y + r2.uniform(-0.05, 0.05), z - droop * 0.25)),
                           Vector((x0 + sgn * ln, Y0 + y + r2.uniform(-0.15, 0.15), z - droop))]
                    L.sweep_bm(bm, pts, L.circle_profile(r2.uniform(0.01, 0.014), 6), mat=1)
        L.append_bm_to_obj(o, add_rebar)
    # kerbs
    return removed, cracks


def build_beams(coll, M, rng, removed):
    bm = bmesh.new()
    VP.beams_into(bm, VP.beam_xs(-12.6, 150.0) + VP.beam_xs(150.0, 152.5), rng, mat=0)
    L.bm_to_obj(bm, "Viaduct_Beams_West", coll, [M['rust']])
    bm = bmesh.new()
    VP.beams_into(bm, VP.beam_xs(179.6, 378.5), rng, mat=0, removed=removed)
    L.bm_to_obj(bm, "Viaduct_Beams_East", coll, [M['rust']])


def _in_removed(x, side, removed, pad=0.15):
    return any(s == side and x0 - pad < x < x1 + pad for x0, x1, s in removed)


def kerb_into(bm, x0, x1, side, rng, mat):
    xm, ln = (x0 + x1) / 2, (x1 - x0)
    R = Matrix.Rotation(rng.uniform(-0.01, 0.01), 4, 'Z') @ Matrix.Rotation(rng.uniform(-0.012, 0.012), 4, 'X')
    vs = L.box_bm(bm, (xm, Y0 + side * POST_Y, DECK_TOP + 0.07), (ln, VP.KERB_W, 0.16), mat=mat, matrix=R)
    for v in vs:
        v.co += Vector((rng.uniform(-0.01, 0.01), rng.uniform(-0.008, 0.008), rng.uniform(-0.012, 0.006)))


def build_railing_west(coll, M, rng):
    bm = bmesh.new()
    kb = bmesh.new()
    i_c, i_r = 0, 1
    xs = [-12.5] + VP.post_xs(-10.0, 150.01)
    bounds = [-12.5] + [pier_x(k) for k in range(0, 11)]
    missing_kerb = set(rng.sample(range(len(xs) * 2), 2))
    for side in (-1, 1):
        for j, x in enumerate(xs):
            VP.post_into(bm, (x, Y0 + side * POST_Y, DECK_TOP), rng, mat=i_c,
                         lean=(rng.gauss(0, 0.012), rng.gauss(0, 0.01)), rebar_mat=i_r)
            for z in RAIL_Z:
                VP.bolt_into(bm, x, side, z, i_r)
            if j + 1 < len(xs) and (j + (side > 0) * len(xs)) not in missing_kerb:
                kerb_into(kb, x + 0.006, xs[j + 1] - 0.006, side, rng, i_c)
        for a, b in zip(bounds[:-1], bounds[1:]):
            for z in RAIL_Z:
                path = VP.rail_path_straight(a + 0.004, b - 0.004, Y0 + side * (POST_Y - 0.1 - 0.005), z, rng)
                VP.rail_into(bm, path, side, i_r)
    # west end cross railing with the stair opening
    for y in (-0.85, 0.85):
        VP.post_into(bm, (-12.5, Y0 + y, DECK_TOP), rng, mat=i_c, rebar_mat=i_r)
    for ya, yb in ((-POST_Y, -0.85), (0.85, POST_Y)):
        for z in RAIL_Z:
            path = [Vector((-12.395, Y0 + ya + 0.1, z)), Vector((-12.395, Y0 + yb - 0.1, z))]
            L.sweep_bm(bm, path, VP.rail_profile(1), up=Vector((0, 0, 1)), mat=i_r)
        kerb = Matrix.Rotation(math.pi / 2, 4, 'Z')
        L.box_bm(kb, (-12.52, Y0 + (ya + yb) / 2, DECK_TOP + 0.07), (abs(yb - ya) - 0.2, VP.KERB_W, 0.16), mat=i_c, matrix=kerb)
    # stub beyond the barricade: last post at 150 and a bent rail hanging into the gap
    for side in (-1, 1):
        a = Vector((150.0, Y0 + side * (POST_Y - 0.105), RAIL_Z[side > 0]))
        end = Vector((VP.FRACT_W + rng.uniform(0.3, 0.8), Y0 + side * rng.uniform(2.6, 3.3), rng.uniform(3.6, 4.6)))
        pts = VP.bezier(a, a + Vector((1.0, 0, 0)), end + Vector((0, 0, 0.9)), end, 10)
        L.sweep_bm(bm, pts, VP.rail_profile(side), up=Vector((0, 0, 1)), mat=i_r)
    o = L.bm_to_obj(bm, "Viaduct_Railing_West", coll, [M['conc'], M['rust']], smooth_angle=35)
    L.bm_to_obj(kb, "Viaduct_Kerb_West", coll, [M['conc']], smooth_angle=35)
    return o


def build_railing_east(coll, M, rng, removed):
    bm = bmesh.new()
    kb = bmesh.new()
    i_c, i_r = 0, 1
    xs = VP.post_xs(181.9, 378.0)
    hanging = 0
    for side in (-1, 1):
        mats_ = []
        for j, x in enumerate(xs):
            if _in_removed(x, side, removed):
                mats_.append(None)
                continue
            r = rng.random()
            if r < 0.1:
                mats_.append(None)          # gone
                continue
            if r < 0.25:
                VP.post_into(bm, (x, Y0 + side * POST_Y, DECK_TOP), rng, mat=i_c, broken=True, rebar_mat=i_r,
                             lean=(-side * rng.uniform(0, 0.15), rng.gauss(0, 0.05)))
                mats_.append(None)
                continue
            heavy = rng.random() < 0.25
            ang = rng.uniform(0.12, 0.33) if heavy else abs(rng.gauss(0, 0.04))
            lean = (-side * ang if rng.random() < 0.8 else side * ang * 0.5, rng.gauss(0, 0.04))
            Mx = VP.post_into(bm, (x, Y0 + side * POST_Y, DECK_TOP), rng, mat=i_c, lean=lean, rebar_mat=i_r)
            mats_.append((Mx, abs(lean[0]) + abs(lean[1])))
        # kerb pieces
        for j in range(len(xs) - 1):
            xm = (xs[j] + xs[j + 1]) / 2
            if _in_removed(xm, side, removed, 0.6) or rng.random() < 0.22:
                continue
            kerb_into(kb, xs[j] + 0.006, xs[j + 1] - 0.006, side, rng, i_c)
        # rails: present, missing, or hanging bent off one post
        for j in range(len(xs) - 1):
            A, B = mats_[j], mats_[j + 1]
            for zi, z in enumerate(RAIL_Z):
                local = Vector((0, -side * 0.105, z - DECK_TOP))
                r = rng.random()
                if A and B and A[1] < 0.09 and B[1] < 0.09 and r < 0.42:
                    pa, pb = A[0] @ local, B[0] @ local
                    sag = rng.uniform(0.0, 0.04)
                    pts = [pa.lerp(pb, t) - Vector((0, 0, sag * math.sin(math.pi * t))) for t in (0, 0.25, 0.5, 0.75, 1.0)]
                    VP.rail_into(bm, pts, side, i_r)
                    VP.bolt_into(bm, pa.x, side, pa.z, i_r)
                elif (A or B) and r < 0.56 and hanging < 7:
                    hanging += 1
                    S, d = (A, 1) if A else (B, -1)
                    pa = S[0] @ local
                    if rng.random() < 0.7:       # lying on the deck
                        end = Vector((pa.x + d * rng.uniform(1.5, 2.3), Y0 + side * rng.uniform(1.6, 2.5), DECK_TOP + 0.07))
                        c2 = end + Vector((0, 0, 0.35))
                    else:                        # hanging over the edge
                        end = Vector((pa.x + d * rng.uniform(0.4, 0.9), Y0 + side * rng.uniform(3.15, 3.3), rng.uniform(3.4, 4.2)))
                        c2 = end + Vector((0, 0, 1.2))
                    c1 = pa + Vector((d * 0.6, 0, 0.0)) if end.z > 5.0 else pa + Vector((d * 0.35, side * 0.3, 0.05))
                    pts = VP.bezier(pa, c1, c2, end, 10)
                    L.sweep_bm(bm, pts, VP.rail_profile(side * d), up=Vector((0, 0, 1)), mat=i_r)
                    VP.bolt_into(bm, pa.x, side, pa.z, i_r)
    # east stub: one rail end from the post at 182 drooping into the gap
    a = Vector((182.0, Y0 + POST_Y - 0.105, RAIL_Z[0]))
    end = Vector((VP.FRACT_E - 0.5, Y0 + 3.1, 3.9))
    L.sweep_bm(bm, VP.bezier(a, a + Vector((-0.9, 0, 0)), end + Vector((0, 0, 1.0)), end, 10), VP.rail_profile(-1), mat=i_r)
    o = L.bm_to_obj(bm, "Viaduct_Railing_East", coll, [M['conc'], M['rust']], smooth_angle=35)
    L.bm_to_obj(kb, "Viaduct_Kerb_East", coll, [M['conc']], smooth_angle=35)
    return o


def build_rubble(coll, M, rng):
    for side, x0, sgn in (('W', VP.FRACT_W, 1), ('E', VP.FRACT_E, -1)):
        bm = bmesh.new()
        for i in range(7):
            big = i < 3
            sz = (rng.uniform(0.9, 1.6) if big else rng.uniform(0.35, 0.7), rng.uniform(0.6, 1.1) if big else rng.uniform(0.3, 0.6),
                  rng.uniform(0.7, 1.0) if big else rng.uniform(0.3, 0.5))
            c = (x0 + sgn * rng.uniform(0.6, 4.5), Y0 + rng.uniform(-4.0, 4.0), rng.uniform(-0.25, 0.1) if big else rng.uniform(-0.15, 0.1))
            F = (Matrix.Rotation(rng.uniform(0, 6.28), 3, 'Z') @ Matrix.Rotation(rng.uniform(-0.4, 0.4), 3, 'X'))
            L.jagged_rock_bm(bm, c, F, sz, rng, jitter=0.22, subdiv=2)
        # a slab chunk of the old deck, tilted, with bars
        c = Vector((x0 + sgn * rng.uniform(2.0, 3.5), Y0 + rng.uniform(-1.5, 1.5), 0.05))
        F = Matrix.Rotation(rng.uniform(0, 6.28), 4, 'Z') @ Matrix.Rotation(rng.uniform(0.25, 0.5), 4, 'X')
        L.box_bm(bm, c, (2.2, 1.4, 0.25), matrix=F)
        n_c = len(bm.faces)
        for k in range(4):
            p = F @ Vector((1.1, -0.5 + k * 0.33, 0.05)) + c
            q = F @ Vector((1.1 + rng.uniform(0.2, 0.6), -0.5 + k * 0.33 + rng.uniform(-0.1, 0.1), rng.uniform(-0.3, 0.1))) + c
            L.sweep_bm(bm, [p - (q - p).normalized() * 0.2, p, q], L.circle_profile(0.009, 6), mat=1)
        # a rusted beam fragment half in the water
        bp = [Vector((x0 + sgn * 1.5, Y0 + 3.2, -0.25)), Vector((x0 + sgn * 2.6, Y0 + 1.5, 0.35)), Vector((x0 + sgn * 3.1, Y0 + 0.4, 0.55))]
        L.sweep_bm(bm, bp, VP.BEAM_PROFILE, up=Vector((0, 0, 1)), mat=1)
        o = L.bm_to_obj(bm, f"Viaduct_Rubble_{side}", coll, [M['conc'], M['rust']], smooth_angle=40)
        # stump rubble on the removed pier at 166
    bm = bmesh.new()
    for i in range(5):
        c = (pier_x(11) + rng.uniform(-2.5, 2.5), Y0 + rng.uniform(-3, 3), rng.uniform(-2.4, -2.0))
        L.jagged_rock_bm(bm, c, Matrix.Rotation(rng.uniform(0, 6.28), 3, 'Z'), (rng.uniform(0.5, 1.1), rng.uniform(0.4, 0.9), 0.4), rng, subdiv=1)
    L.bm_to_obj(bm, "Viaduct_Rubble_Stump", coll, [M['conc']], smooth_angle=40)


def build_props(coll, lgt, M, rng):
    font = L.load_font()
    # lamps (instanced mesh, 180-degree turn for the south side) + real lights
    bm, bulb = PR.lamp_bm(0, 1, 2, 3)
    lamp_src = L.bm_to_obj(bm, "Viaduct_Lamp_01", coll, [M['galv'], M['metal_pt'], M['rust'], M['lamp']], smooth_angle=40)
    for i, (x, side) in enumerate(LAMP_XS):
        rot = 0.0 if side > 0 else math.pi
        loc = Vector((x, Y0 + side * 2.5, DECK_TOP))
        o = lamp_src if i == 0 else instance(lamp_src, f"Viaduct_Lamp_{i + 1:02d}", loc, rot, coll)
        o.location, o.rotation_euler = loc, (0, 0, rot)
        o.color = (0.12, 0.2, 0.15, 1)
        ld = bpy.data.lights.new(f"Viaduct_LampLight_{i + 1:02d}", 'AREA')
        ld.shape = 'DISK'
        ld.size = 0.32
        ld.energy = LAMP_WATTS
        ld.color = LAMP_COLOR
        try:
            ld.cycles.cast_shadow = True
        except Exception:
            pass
        lo = bpy.data.objects.new(f"Viaduct_LampLight_{i + 1:02d}", ld)
        lo.location = loc + Matrix.Rotation(rot, 3, 'Z') @ bulb - Vector((0, 0, 0.07))
        common.link_obj(lo, lgt)
    # benches
    srcs = []
    for v in range(2):
        srcs.append(L.bm_to_obj(PR.bench_bm(random.Random(SEED + 700 + v), 0, 1, 2), f"Viaduct_Bench_V{v}", coll,
                                [M['wood'], M['conc'], M['rust']], smooth_angle=40))
    for i, (x, side) in enumerate(BENCHES):
        src = srcs[i % 2]
        loc = (x, Y0 + side * 2.12, DECK_TOP)
        rot = (0.0 if side > 0 else math.pi) + rng.uniform(-0.03, 0.03)
        if i < 2:
            src.name = f"Viaduct_Bench_{i + 1:02d}"
            src.location, src.rotation_euler = loc, (0, 0, rot)
        else:
            instance(src, f"Viaduct_Bench_{i + 1:02d}", loc, rot, coll)
    # fish-cleaning table
    x, side = FISH_TABLE
    t = L.bm_to_obj(PR.fish_table_bm(rng, 0, 1, 2), "Viaduct_FishTable", coll, [M['wood'], M['galv'], M['rust']], smooth_angle=40)
    t.location, t.rotation_euler = (x, Y0 + side * 2.2, DECK_TOP), (0, 0, 0.0 if side > 0 else math.pi)
    # trash barrels
    bsrc = [L.bm_to_obj(PR.barrel_bm(random.Random(SEED + 720 + v), 0), f"Viaduct_Barrel_V{v}", coll, [M['rust']], smooth_angle=50) for v in range(2)]
    for i, (x, side) in enumerate(BARRELS):
        loc = (x, Y0 + side * 2.25, DECK_TOP)
        o = bsrc[i] if i < 2 else instance(bsrc[i % 2], f"Viaduct_Barrel_{i + 1:02d}", loc, 0, coll)
        o.name = f"Viaduct_Barrel_{i + 1:02d}"
        o.location = loc
        o.rotation_euler = (rng.uniform(-0.03, 0.03), rng.uniform(-0.03, 0.03), rng.uniform(0, 6.28))
    # rod holders on the top rail
    bm = bmesh.new()
    xs = VP.post_xs(-10, 147)
    picks = sorted(rng.sample(range(len(xs) - 1), 26))
    for n, j in enumerate(picks):
        side = 1 if (n + j) % 2 else -1
        PR.rod_holder_into(bm, xs[j] + VP.POST_PITCH * rng.uniform(0.3, 0.7), side, rng, 0)
    L.bm_to_obj(bm, "Viaduct_RodHolders", coll, [M['galv']], smooth_angle=40)
    # west stair + sign arch
    bm, x_bot = PR.stair_bm(rng, 0, 1)
    L.bm_to_obj(bm, "Viaduct_Stair_W", coll, [M['wood'], M['rust']], smooth_angle=None)
    PR.sign_arch(coll, (M['wood_pt'], M['wood'], M['cream'], M['red'], M['rust']), x=-12.15, font=font)
    # barricade + warning sign at the west stub
    PR.barricade(coll, (M['galv'], M['chain'], M['wood_pt'], M['red'], M['rust']), x=BARRICADE_X, font=font)


def place_veg(coll, rng, removed, cracks):
    pts = []
    for x0, x1, side in removed:
        pts.append((Vector(((x0 + x1) / 2 + rng.uniform(-0.3, 0.3), Y0 + side * 1.85, DECK_TOP)), 'shrub'))
    cr = [c for c in cracks if VP.GAP_X[1] + 1 < c.x < 372]
    rng.shuffle(cr)
    while len(pts) < 6 and cr:
        c = cr.pop()
        pts.append((c, 'shrub'))
    for c in cr:
        if len(pts) >= N_VEG:
            break
        if all((c - p).length > 3.0 for p, _ in pts):
            pts.append((c, 'grass'))
    pts.sort(key=lambda t: t[0].x)
    out = []
    for i, (p, kind) in enumerate(pts[:N_VEG]):
        e = bpy.data.objects.new(f"VEG_Viaduct_{i + 1:02d}", None)
        e.empty_display_type = 'PLAIN_AXES'
        e.empty_display_size = 0.6 if kind == 'shrub' else 0.3
        e.location = p
        e['veg'] = kind
        common.link_obj(e, coll)
        out.append(e)
    return out


# =============================================================================== previews

def preview_rig():
    coll = common.new_collection(common.PREVIEW_COLLECTION)
    wm = bpy.data.materials.get("M_PRV_Water") or bpy.data.materials.new("M_PRV_Water")
    b = next(n for n in wm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (0.11, 0.17, 0.2, 1)
    b.inputs['Roughness'].default_value = 0.12
    h = 20000
    w = common.mesh_from_pydata("PRV_Water", [(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [(0, 1, 2, 3)], coll)
    w.data.materials.append(wm)
    lm = bpy.data.materials.get("M_PRV_Land") or bpy.data.materials.new("M_PRV_Land")
    b = next(n for n in lm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (0.42, 0.39, 0.33, 1)
    b.inputs['Roughness'].default_value = 0.95
    v = [(-120, -20, 1.25), (30, -20, 1.25), (30, 70, 1.25), (-120, 70, 1.25), (42, -20, -0.6), (42, 70, -0.6)]
    land = common.mesh_from_pydata("PRV_Land", v, [(0, 1, 2, 3), (1, 4, 5, 2)], coll)
    land.data.materials.append(lm)
    lo = bpy.data.objects.new("PRV_LandSide", None)
    return coll


VIEWS = {
    'three': ((60, 90, 6), (40, 30, 3), 30, 'day'),
    'arch': ((72.0, 35.2, 0.45), (150, 30.6, 3.4), 22, 'day'),
    'detail': ((93.0, 39.5, 1.4), (101.5, 31.5, 2.6), 28, 'day'),
    'west': ((-25.0, 21.0, 3.2), (-11.0, 30.5, 6.6), 30, 'day'),
    'barricade': ((141.5, 31.4, 6.75), (148.5, 29.8, 6.1), 35, 'day'),
    'east': ((200.0, 29.3, 6.9), (300.0, 31.0, 5.6), 35, 'day'),
    'walk': ((-8.5, 30.7, 6.85), (60, 30.0, 6.4), 35, 'day'),
    'gap': ((165, 62, 2), (166, 30, 3), 28, 'day'),
    'aerial': ((-60, 140, 45), (150, 30, 0), 24, 'day'),
    'dusk': ((98, 31.6, 6.85), (20, 29.6, 6.3), 32, 'dusk'),
}


def render_previews(views):
    preview_rig()
    cur = None
    times = {}
    for name in views:
        loc, tgt, lens, tod = VIEWS[name]
        if tod != cur:
            common.setup_preview(tod, ground=False)
            cur = tod
        common.add_camera(f"CAM_Viaduct_{name.capitalize()}", loc, tgt, lens)
        times[name] = common.render_preview(common.PREVIEWS / f"viaduct_{name}.png", res=(960, 540), samples=48)
    return times


# =============================================================================== main

def build():
    t0 = time.time()
    common.reset_scene()
    rng = random.Random(SEED)
    ast = common.new_collection("AST_Viaduct")
    lgt = common.new_collection("LGT_Viaduct", ast)
    M = materials()
    print("[viaduct] library materials present:", common.LIB_MATERIALS.exists(),
          "| concrete built on placeholder:", M['conc'].get('built_on_placeholder'))
    build_structure(ast, M, rng)
    print(f"[viaduct] structure {time.time() - t0:.1f}s")
    removed, cracks = build_deck(ast, M, rng)
    build_beams(ast, M, rng, removed)
    build_railing_west(ast, M, rng)
    build_railing_east(ast, M, rng, removed)
    build_rubble(ast, M, rng)
    build_props(ast, lgt, M, rng)
    veg = place_veg(ast, rng, removed, cracks)
    print("[viaduct] booleans", L.BOOL_LOG)
    print(f"[viaduct] built in {time.time() - t0:.1f}s; removed deck pieces {len(removed)}; veg {len(veg)}")
    for o in ast.all_objects:
        if o.type == 'MESH':
            assert tuple(round(s, 6) for s in o.scale) == (1, 1, 1), o.name
    uniq, rend = L.tri_count(list(ast.all_objects))
    print(f"[viaduct] TRIS unique {uniq:,}  rendered (with instances) {rend:,}  objects {len(ast.all_objects)}")
    views = list(VIEWS)
    for a in ARGS:
        if a.startswith("--views="):
            views = a.split("=", 1)[1].split(",")
    if "--noprev" not in ARGS:
        times = render_previews(views)
        print("[viaduct] render times", {k: round(v, 1) for k, v in times.items()})
    common.save_blend(BLEND)
    # verify the saved file opens and holds what we promise
    bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    ast = bpy.data.collections["AST_Viaduct"]
    lgt = bpy.data.collections["LGT_Viaduct"]
    assert lgt.name in ast.children
    veg = [o for o in ast.all_objects if o.name.startswith("VEG_Viaduct_")]
    lights = [o for o in lgt.objects if o.type == 'LIGHT']
    assert 14 <= len(veg) <= 18 and all(o.get('veg') in ('shrub', 'grass') for o in veg)
    assert len(lights) == len(LAMP_XS)
    uniq, rend = L.tri_count(list(ast.all_objects))
    print(f"[viaduct] VERIFY reopened OK: {len(ast.all_objects)} objects, {len(veg)} VEG empties "
          f"({sum(o['veg'] == 'shrub' for o in veg)} shrub), {len(lights)} lights, tris unique {uniq:,} / rendered {rend:,}")
    print(f"[viaduct] DONE in {time.time() - t0:.1f}s")


try:
    build()
except BaseException:
    import traceback
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
