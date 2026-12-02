"""AST_LobsterTrap and AST_TrapStack (12 traps, 4 long x 3 high, ropes and buoys draped over)."""
import math
from mathutils import Vector

import common
import marine_geo as G
import marine_mats as MM
import marine_fittings as F
from marine_geo import MB, T, R

STACK_LONG, STACK_HIGH = 4, 3


def build(seed, made, trap_fn):
    rnd = G.rng(seed + 20)
    tc = common.new_collection('AST_LobsterTrap')
    parts = trap_fn(tc, seed)
    sc = common.new_collection('AST_TrapStack')
    L, W, H = 0.80, 0.60, 0.40
    pitch_x = 0.845
    tops = []
    k = 0
    for iz in range(STACK_HIGH):
        for ix in range(STACK_LONG):
            x = (ix - (STACK_LONG - 1) / 2) * pitch_x + rnd.uniform(-0.02, 0.02)
            y = rnd.uniform(-0.025, 0.025)
            z = iz * (H + 0.012) + (0.0 if iz == 0 else rnd.uniform(0.0, 0.008))
            rz = rnd.uniform(-2.5, 2.5) + (180 if rnd.random() < 0.5 else 0)
            M = T(x, y, z) @ R('Z', rz) @ R('X', rnd.uniform(-0.6, 0.6))
            for p in parts:
                G.instance(p, f'Stack_Trap{k}_{p.name.split("_")[-1]}', sc, M)
            if iz == STACK_HIGH - 1:
                tops.append((x, y, z + H + 0.008))
            k += 1
    ztop = STACK_HIGH * (H + 0.012)
    rope = MM.lib('Rope')
    mb = MB()
    r = 0.0065
    # coiled pot warp on the top
    cx = tops[1][0] + 0.15
    coil = F.coil_path((cx, 0.02, ztop), 0.22, 4.2, r, seed=9, start_angle=1.0)
    mb.add(G.tube(coil, r, 8), rope)
    # a warp running off the coil, over the front edge and down to buoys
    srcA, srcB = made.get('buoyA'), made.get('buoyB')
    hang = [(-1.30, 'A', 0.30, 0), (-0.55, 'B', 0.58, 1), (0.30, 'A', 0.45, 2), (0.95, 'B', 0.28, 4), (1.40, 'A', 0.55, 5)]
    import marine_props as P
    for i, (x, kind, drop, ci) in enumerate(hang):
        edge = Vector((x, W / 2 + 0.02, ztop + 0.004))
        length = 0.62 if kind == 'A' else 0.455
        rad = 0.075 if kind == 'A' else 0.085
        topp = Vector((x + rnd.uniform(-0.03, 0.03), W / 2 + rad + 0.01, ztop - drop))
        Mb = T(topp.x, topp.y, topp.z - length) @ R('Z', rnd.uniform(0, 360)) @ R('X', rnd.uniform(-4, 4))
        cols = P.BUOY_PAIRS[ci % len(P.BUOY_PAIRS)]
        if kind == 'A' and srcA:
            P.buoy_a(sc, f'Stack_Buoy{i}', cols, Mb, src=srcA)
        elif srcB:
            P.buoy_b(sc, f'Stack_Buoy{i}', cols, Mb, src=srcB)
        start = Vector((x * 0.5 + cx * 0.5 + rnd.uniform(-0.2, 0.2), rnd.uniform(-0.15, 0.1), ztop + r))
        pts = [tuple(start), tuple(start.lerp(edge, 0.5) + Vector((0, 0, r))), tuple(edge + Vector((0, 0.0, r + 0.01))),
               tuple(edge + Vector((0, 0.03, -0.06))), tuple(topp + Vector((0, 0.0, 0.03))),
               tuple(topp - Vector((0, 0, 0.005)))]
        mb.add(G.tube(G.catmull(pts, 6), r, 8), rope)
    # rope draped over the end trap and hanging down the side
    xe = tops[-1][0] + 0.42
    pts = [(tops[-1][0] - 0.2, -0.1, ztop + r), (xe - 0.05, -0.12, ztop + r + 0.01), (xe + 0.015, -0.13, ztop - 0.05),
           (xe + 0.02, -0.10, ztop - 0.5), (xe + 0.03, -0.18, ztop - 0.85), (xe + 0.03, -0.25, ztop - 1.05)]
    path = G.catmull(pts, 7)
    mb.add(G.tube(path, r, 8), rope)
    mb.add(F.frayed_end(path[-1], Vector(path[-1]) - Vector(path[-2]), r, 3, 0.05, seed=13), rope)
    mb.build('Stack_Ropes', sc, smooth_angle=60)
    # two buoys lying on top
    if srcB:
        P.buoy_b(sc, 'Stack_BuoyTop0', P.BUOY_PAIRS[1], T(-1.05, -0.05, ztop + 0.085) @ R('Z', 20) @ R('Y', 88))
    if srcA:
        P.buoy_a(sc, 'Stack_BuoyTop1', P.BUOY_PAIRS[3], T(-0.75, 0.12, ztop + 0.077) @ R('Z', -35) @ R('Y', -88))
