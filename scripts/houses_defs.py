"""The five buildings of build_houses.py. Each builder returns a finished houses_lib.Bld.
Coordinates are building-local (metres, z = 0 = ground, front = +Y, long axis X); every
building is re-centred on its footprint (body + porch) when finished."""
import math

from mathutils import Vector

import houses_lib as HL
import houses_parts as P
from houses_lib import Bld, mat

# ----------------------------------------------------------------------------- palette (linear)
TRIM_WHITE = (0.84, 0.84, 0.80)
ROOF_B = (0.16, 0.30, 0.22)          # faded green painted 5V-crimp roof on house B
TINTS = {
    "A": dict(name="conch pink", siding=(0.88, 0.42, 0.37), accent=(0.13, 0.40, 0.38), door=(0.13, 0.40, 0.38)),
    "B": dict(name="key-lime yellow", siding=(0.80, 0.78, 0.30), accent=TRIM_WHITE, door=(0.55, 0.16, 0.10)),
    "C": dict(name="sky blue", siding=(0.30, 0.55, 0.82), accent=TRIM_WHITE, door=(0.06, 0.12, 0.25)),
    "Cottage": dict(name="seafoam", siding=(0.46, 0.72, 0.60), accent=(0.84, 0.84, 0.80), door=(0.06, 0.36, 0.42)),
}
LEAN = {"A": (0.006, -0.003), "B": (-0.004, 0.005), "C": (0.003, 0.004), "Cottage": (0.002, 0.0), "Shed": (0.012, -0.006)}
SAG = {"A": 0.045, "B": 0.05, "C": 0.06, "Cottage": 0.03, "Shed": 0.09}


def palette(key, siding_mat="Wood_Painted", room=(0.55, 0.47, 0.38)):
    t = TINTS[key]
    return dict(siding=t["siding"], accent=t["accent"], door=t["door"], trim=TRIM_WHITE, ceiling=(0.80, 0.82, 0.80),
                siding_mat=siding_mat, room=room, room_name=key)


def make_deformer(key, zf, xc, Lx, z_sag0):
    lx, ly = LEAN[key]
    sag = SAG[key]

    def f(co):
        x, y, z = co
        if z > zf:
            h = z - zf
            x += lx * h
            y += ly * h
            r = max(0.0, 1.0 - (2.0 * (x - xc) / Lx) ** 2)
            k = min(1.0, max(0.0, (z - z_sag0) / 0.8))
            z -= sag * r * k
        return Vector((x, y, z))
    return f


def siding_walls(B, K, body, zf, plate, t, windows, door_spec=None, gables=None, gable_top=None):
    """Four walls with openings + window/door assemblies. windows: side -> [(a_centre, spec)]."""
    x0, y0, x1, y1 = body
    frames = P.walls_frames(x0, y0, x1, y1, zf, inset=t)
    siding = B.part("Siding", mat(K["siding_mat"]), K["siding"])
    for side, (M, L) in frames.items():
        ops = []
        wl = windows.get(side, [])
        for ac, sp in wl:
            ops.append((ac - sp["w"] / 2, ac + sp["w"] / 2, sp["b0"], sp["b0"] + sp["h"]))
        if door_spec and door_spec[0] == side:
            a0 = door_spec[1]
            ops.append((a0, a0 + 0.9, -0.05, 2.03))
        if gables and side in gables:
            P.gable_end_wall(B, K, siding, M, L, t, plate, gable_top, ops)
        else:
            P.wall(siding, M, L, plate, t, ops)
        for ac, sp in wl:
            P.window(B, K, M, t, ac - sp["w"] / 2, sp["b0"], sp["w"], sp["h"], sp)
        if door_spec and door_spec[0] == side:
            P.door(B, K, M, t, door_spec[1], lit=door_spec[2] if len(door_spec) > 2 else None)
    return frames


def W(w=0.9, h=1.45, b0=0.78, **kw):
    d = dict(w=w, h=h, b0=b0, kind="sash")
    d.update(kw)
    return d


def J(w=0.9, h=1.25, b0=0.9, **kw):
    d = dict(w=w, h=h, b0=b0, kind="jalousie", pitch=0.1)
    d.update(kw)
    return d


CUR_A = ("Cream", (0.75, 0.68, 0.55))
CUR_B = ("Floral", (0.62, 0.35, 0.28))
CUR_C = ("White", (0.82, 0.82, 0.78))


# ============================================================================ house A
def house_A():
    """Pink, hip roof over house + wrap-around porch, round concrete piles, teal Bahama shutters."""
    B = Bld("StiltHouse_A", seed=11)
    K = palette("A")
    zf, plate, t = 15 * P.RISE, 2.725, 0.14
    body = (-5.0, -3.5, 5.0, 3.5)
    x0, y0, x1, y1 = body
    pf, ps = 2.4, 2.0                      # front / east porch depth
    fx1, fy1 = x1 + ps, y1 + pf            # outer porch edges
    B.footprint = (x0, y0, fx1, fy1)
    ze = zf + plate + 0.225
    B.deformer = make_deformer("A", zf, (x0 + fx1) / 2, fx1 - x0 + 1.0, zf + plate - 0.3)

    # --- substructure
    cols = [-4.85, -1.65, 1.6, 4.85, 6.85]
    rows = [-3.35, -0.1, 3.3, 5.8]
    P.piles(B, K, [(x, y) for x in cols for y in rows], zf - 0.62, "round", 0.34)
    rim = P.floor_frame(B, K, [(x0, y0, x1, y1), (x0, y1, fx1, fy1), (x1, y0, fx1, y1)], zf,
                        [(y, x0, fx1) for y in rows])
    P.rim_band(rim, x0, y0, fx1, fy1, zf)
    P.deck_floor(B, x0 + 0.02, y1, fx1, fy1, zf, "Y")
    P.deck_floor(B, x1, y0, fx1, y1, zf, "X")

    # --- walls, windows, door
    sh = dict(shutter="bahama")
    win = {
        "front": [(1.6, W(lit="warm", curtain=CUR_A)), (3.6, W(curtain=CUR_A, raise_=0.0)),
                  (8.3, W(lit="warm2", curtain=CUR_A, blind=True))],
        "right": [(1.8, W(curtain=CUR_A)), (5.2, W(lit="warm", curtain=CUR_A))],
        "left": [(1.9, W(lit="warm2", curtain=CUR_A, **sh)), (5.0, W(ac=True, curtain=CUR_A, **sh))],
        "back": [(2.0, W(**sh)), (4.6, J(w=1.0, h=1.0, b0=1.15, lit="warm", curtain=CUR_A, blind=True)),
                 (7.5, W(shutter="storm"))],
    }
    frames = siding_walls(B, K, body, zf, plate, t, win, ("front", 5.75, "warm2"))
    P.band(B, K, x0, y0, x1, y1, zf - 0.03, zf + 0.12)
    P.band(B, K, x0, y0, x1, y1, zf + plate - 0.2, zf + plate)
    P.corner_boards(B, K, x0, y0, x1, y1, zf + 0.12, zf + plate - 0.2)
    M, _ = frames["front"]
    P.porch_lamp(B, K, M, 5.4, 1.75)

    # --- roof (one hip over house and porches)
    ov = 0.5
    rx0, ry0, rx1, ry1 = x0 - ov, y0 - ov, fx1 + ov, fy1 + ov
    spouts = [((rx0 + 0.15, ry1 - 0.06, ze - 0.2), (x0 - 0.09, fy1 - 0.07)),
              ((rx1 - 0.06, ry0 + 0.15, ze - 0.2), (fx1 + 0.1, y0 - 0.05))]
    zr, zc = P.roof_hip(B, K, rx0, ry0, rx1, ry1, ze, 4 / 12, spouts=spouts)

    # --- porch: posts, beam, railings, fans
    tr = P.trim(B, K)
    fposts = [x0 + 0.07, -1.9, 1.1, 4.0, fx1 - 0.07]
    sposts = [fy1 - 0.07, 2.4, -0.6, y0 + 0.07]
    yb, xb = fy1 - 0.07, fx1 - 0.07
    for x in fposts:
        P.post(B, K, x, yb, zf, zc)
    for y in sposts[1:]:
        P.post(B, K, xb, y, zf, zc)
    tr.bar((x0, yb, zc - 0.11), (fx1, yb, zc - 0.11), 0.16, 0.22)
    tr.bar((xb, fy1, zc - 0.11), (xb, y0, zc - 0.11), 0.16, 0.22)
    sx = -3.4                                # stair at the west end of the front porch
    P.railing(B, K, (fposts[0], yb, 0), (sx - 0.55, yb, 0), zf)
    P.railing(B, K, (sx + 0.55, yb, 0), (fposts[1], yb, 0), zf)
    for a, b in zip(fposts[1:-1], fposts[2:]):
        P.railing(B, K, (a, yb, 0), (b, yb, 0), zf)
    for a, b in zip(sposts[:-1], sposts[1:]):
        P.railing(B, K, (xb, a, 0), (xb, b, 0), zf)
    P.railing(B, K, (x0 + 0.07, yb, 0), (x0 + 0.07, y1, 0), zf)
    P.railing(B, K, (xb, y0 + 0.07, 0), (x1, y0 + 0.07, 0), zf)
    for x in (sx - 0.55, sx + 0.55):
        tr.box((x - 0.05, yb - 0.05, zf), (x + 0.05, yb + 0.05, zf + 1.1), div=(1, 1, 1))
    P.ceiling_fan(B, -0.6, (y1 + fy1) / 2, zc, 10)
    P.ceiling_fan(B, 3.6, (y1 + fy1) / 2, zc, 40)
    P.ceiling_fan(B, (x1 + fx1) / 2, -0.5, zc, 75)
    P.chair(B, "PorchChair1", (0.80, 0.80, 0.76), 2.3, 4.5, zf, -10)
    P.chair(B, "PorchChair2", (0.80, 0.80, 0.76), 3.2, 4.45, zf, 15)

    # --- stair (front, 15 risers)
    P.stair(B, K, (sx, fy1, zf), (0, 1), 15, 1.0)

    # --- satellite dish on the back slope
    yd = -2.6
    P.satellite_dish(B, (-2.2, yd, ze + (yd - ry0) * 4 / 12 - 0.02), -110)

    # --- clutter under the house
    for xs in (-3.2, -0.9):
        P.sawhorse(B, xs, -1.85, 90)
    P.kayak(B, "Kayak_Yellow", (0.85, 0.62, 0.06), -2.05, -2.15, 0.85, 0)
    P.kayak(B, "Kayak_Red", (0.65, 0.10, 0.05), -2.0, -1.45, 0.85, 2)
    for i, (dx, dy, dz, a) in enumerate([(0, 0, 0, 3), (0.66, 0.02, 0, -4), (0.02, 0.0, 0.43, 8), (0.3, 0.66, 0, 0)]):
        P.crab_trap(B, 3.2 + dx, -2.4 + dy, dz, a)
    P.buoy(B, "Buoy_A1", (0.9, 0.35, 0.05), 3.35, -2.3, 0.88)
    P.buoy(B, "Buoy_A2", (0.9, 0.85, 0.8), 3.8, -2.2, 0.45)
    P.trash_can(B, "Can_Green", (0.08, 0.2, 0.1), x0 - 0.6, fy1 + 0.6)
    P.trash_can(B, "Can_Grey", (0.25, 0.26, 0.27), x0 - 0.65, fy1 + 1.25)
    P.hose_reel(B, -4.85 - 0.2, -0.1, 0.9, 180)
    P.wash_line(B, (1.6, -3.35 - 0.2, 1.95), (4.85, -3.35 - 0.2, 1.95),
                [(0.18, 0.7, 0.9, (0.75, 0.22, 0.18)), (0.4, 0.55, 0.6, (0.85, 0.82, 0.7)),
                 (0.62, 0.7, 1.0, (0.12, 0.3, 0.55)), (0.82, 0.4, 0.55, (0.9, 0.7, 0.2))])
    P.storage_shelf_clutter(B, -4.6, 2.6, 0)
    P.meter_mast(B, -4.85, 3.3, (-1, 0), zf - 0.65)
    return B, dict(zf=zf, eave=ze, ridge=zr, body=body, porch=(pf, ps))


# ============================================================================ house B
def house_B():
    """Key-lime yellow, broken-pitch gable over a front porch, white CBS columns, jalousie
    windows, white Bahama shutters, ground-floor storage room, rooftop water tank, TV window."""
    B = Bld("StiltHouse_B", seed=23)
    K = palette("B", room=(0.5, 0.48, 0.42))
    zf, plate, t = 16 * P.RISE, 2.85, 0.14
    body = (-4.75, -3.5, 4.75, 3.5)
    x0, y0, x1, y1 = body
    pf = 2.4
    fy1 = y1 + pf
    lx1, ly0 = x1 + 1.2, y1 + 1.0          # stair landing east of the porch
    B.footprint = (x0, y0, x1, fy1)
    B.deformer = make_deformer("B", zf, 0.0, x1 - x0 + 1.0, zf + plate - 0.3)

    cols = [-4.55, -1.5, 1.5, 4.55]
    rows = [-3.3, 0.0, 3.3, 5.75]
    P.piles(B, K, [(x, y) for x in cols for y in rows], zf - 0.62, "cbs", 0.4)
    P.piles(B, K, [(lx1 - 0.15, ly0 + 0.15), (lx1 - 0.15, fy1 - 0.15)], zf - 0.62, "cbs", 0.3)
    rim = P.floor_frame(B, K, [(x0, y0, x1, y1), (x0, y1, x1, fy1), (x1, ly0, lx1, fy1)], zf,
                        [(y, x0, x1) for y in rows[:3]] + [(rows[3], x0, lx1)])
    P.rim_band(rim, x0, y0, x1, fy1, zf, "fbl")
    P.rim_band(rim, x0, y0, x1, y1, zf, "r")
    P.rim_band(rim, x1, ly0, lx1, fy1, zf, "fbr")
    P.deck_floor(B, x0, y1, x1, fy1, zf, "Y")
    P.deck_floor(B, x1, ly0, lx1, fy1, zf, "X")

    sh = dict(shutter="bahama")
    win = {
        "front": [(1.2, J(lit="warm", curtain=CUR_B)), (5.6, J(lit="tv", curtain=CUR_B, cover=0.2)),
                  (7.9, J(curtain=CUR_B))],
        "right": [(1.8, J(lit="warm2", curtain=CUR_B, **sh)), (5.0, J(**sh))],
        "back": [(2.0, J(curtain=CUR_B, **sh)), (4.75, J(w=0.7, h=0.7, b0=1.35, curtain=CUR_C, blind=True)),
                 (7.5, J(lit="warm", **sh))],
        "left": [(2.0, J(curtain=CUR_B, **sh)), (5.0, J(lit="warm2", curtain=CUR_B, **sh))],
    }
    p1, p2 = 6 / 12, 2.5 / 12
    zw = zf + plate + 0.12
    zr = zw + (y1 - 0) * p1
    gable_top = (zr - zf) - 0.09
    frames = siding_walls(B, K, body, zf, plate, t, win, ("front", 2.55, "warm"), gables=("left", "right"),
                          gable_top=gable_top)
    P.band(B, K, x0, y0, x1, y1, zf - 0.03, zf + 0.12)
    P.band(B, K, x0, y0, x1, y1, zf + plate - 0.3, zf + plate - 0.08)
    P.corner_boards(B, K, x0, y0, x1, y1, zf + 0.12, zf + plate - 0.3)
    M, _ = frames["front"]
    P.porch_lamp(B, K, M, 3.75, 1.75)
    for side in ("left", "right"):
        Mg, L = frames[side]
        P.gable_vent(B, K, Mg, L / 2, plate + 0.75)

    # --- roof: back slope, upper front slope, flatter porch slope (broken pitch)
    ov, rk = 0.5, 0.35
    rx0, rx1 = x0 - rk, x1 + rk
    yb_e, zb_e = y0 - ov, zw - ov * p1
    yp_e = fy1 + 0.35
    zp_e = zw - (yp_e - y1) * p2
    segs = [(yb_e, zb_e, 0.0, zr), (0.0, zr, y1, zw), (y1, zw, yp_e, zp_e)]
    P.gable_roof_planes(B, K, rx0, rx1, segs, paint=ROOF_B)
    P.ridge_cap(B, (rx0, 0.0, zr), (rx1, 0.0, zr), paint=ROOF_B)
    gal = B.part("Hardware", mat("Metal_Galvanized"))
    gal.bar((rx0, y1, zw + 0.012), (rx1, y1, zw + 0.012), 0.22, 0.02)       # kink flashing
    for (ye, ze_, o) in ((yb_e, zb_e, (0, -1, 0)), (yp_e, zp_e, (0, 1, 0))):
        P.fascia(B, K, (rx0, ye, ze_), (rx1, ye, ze_), o)
        a, b = P.gutter(B, (rx0, ye, ze_), (rx1, ye, ze_), o)
    P.downspout(B, (rx1 - 0.1, yp_e + 0.06, zp_e - 0.25), (x1 - 0.05, fy1 + 0.12))
    P.downspout(B, (rx0 + 0.1, yb_e - 0.06, zb_e - 0.25), (x0 - 0.12, y0 - 0.05))
    # soffits / ceilings
    P.shed_ceiling(B, K, rx0, rx1, y0, zw, yb_e, zb_e, 10)
    P.shed_ceiling(B, K, rx0, rx1, y1, zw, yp_e, zp_e, 10)
    for xa, xb_ in ((rx0, x0), (x1, rx1)):
        P.shed_ceiling(B, K, xa, xb_, y0, zw, 0.0, zr, 1)
        P.shed_ceiling(B, K, xa, xb_, 0.0, zr, y1, zw, 1)

    # --- porch
    tr = P.trim(B, K)
    yb = fy1 - 0.07
    zbeam_top = zw - (yb - y1) * p2 - 0.035 - 0.17
    posts = [x0 + 0.07, -1.6, 1.5, x1 - 0.07]
    for x in posts:
        P.post(B, K, x, yb, zf, zbeam_top - 0.2)
    tr.bar((x0, yb, zbeam_top - 0.1), (x1, yb, zbeam_top - 0.1), 0.16, 0.2)
    for a, b in zip(posts[:-1], posts[1:]):
        P.railing(B, K, (a, yb, 0), (b, yb, 0), zf)
    P.railing(B, K, (x0 + 0.07, yb, 0), (x0 + 0.07, y1, 0), zf)
    # landing
    for (px, py) in ((lx1 - 0.05, yb), (lx1 - 0.05, ly0 + 0.05)):
        tr.box((px - 0.05, py - 0.05, zf - 0.3), (px + 0.05, py + 0.05, zf + 1.1), div=(1, 1, 1))
    P.railing(B, K, (x1 - 0.07, yb, 0), (lx1 - 0.05, yb, 0), zf)
    P.railing(B, K, (lx1 - 0.05, yb, 0), (lx1 - 0.05, ly0 + 0.05, 0), zf)
    P.ceiling_fan(B, -2.6, (y1 + fy1) / 2, zw - ((y1 + fy1) / 2 - y1) * p2 - 0.2, 20)
    P.ceiling_fan(B, 2.4, (y1 + fy1) / 2, zw - ((y1 + fy1) / 2 - y1) * p2 - 0.2, 55)
    P.chair(B, "PorchChair1", (0.12, 0.35, 0.45), -3.6, 4.6, zf, 20)
    # stair along the east wall, descending toward -Y
    P.stair(B, K, ((x1 + lx1) / 2 + 0.03, ly0, zf), (0, -1), 16, 1.0)

    # --- rooftop water tank on the back slope (level platform on legs)
    tx, ty = 2.2, -1.7
    def roof_z(y):
        return zr - abs(y) * p1
    st = B.part("TankStand", mat("Wood_Dock"))
    zp = roof_z(ty + 0.6) + 0.35
    for sxx in (-0.55, 0.55):
        for syy in (-0.55, 0.55):
            st.box((tx + sxx - 0.05, ty + syy - 0.05, roof_z(ty + syy) - 0.05), (tx + sxx + 0.05, ty + syy + 0.05, zp), div=(1, 1, 1))
    st.box((tx - 0.65, ty - 0.65, zp), (tx + 0.65, ty + 0.65, zp + 0.08), div=(1, 1, 1))
    tk = B.part("Tank", mat("Plastic_Tint"), (0.03, 0.035, 0.03), smooth=True)
    tk.cyl((tx, ty, zp + 0.08), (tx, ty, zp + 1.3), 0.55, n=18, smooth=True)
    tk.cyl((tx, ty, zp + 1.3), (tx, ty, zp + 1.42), 0.55, 0.16, n=18, smooth=True)
    tk.cyl((tx, ty, zp + 1.42), (tx, ty, zp + 1.48), 0.16, n=10)
    pg = B.part("Pipes", mat("Plastic_Tint"), (0.85, 0.85, 0.82))
    pg.tube([(tx + 0.55, ty, zp + 0.25), (tx + 0.8, ty, zp + 0.25), (tx + 0.8, ty, roof_z(ty))], 0.025, 6)

    # --- ground-floor storage room (CBS, stucco) between the back-west columns
    gx0, gy0, gx1, gy1 = -4.55, -3.3, -1.5, 0.0
    zt = zf - 0.62
    st_part = B.part("GroundRoom", mat("Stucco_Painted"), (0.78, 0.76, 0.62), deform=False)
    gK = dict(K)
    gK["door"] = (0.25, 0.42, 0.40)
    gfr = P.walls_frames(gx0, gy0, gx1, gy1, 0.0, inset=0.2)
    for side, (Mg, L) in gfr.items():
        ops = [(1.0, 1.9, -0.05, 2.0)] if side == "front" else []
        if side == "right":
            ops = [(1.2, 1.8, 1.5, 1.85)]
        P.wall(st_part, Mg, L, zt, 0.2, ops)
        if side == "front":
            P.door(B, gK, Mg, 0.2, 1.0, screen=False, glass=False)
        if side == "right":
            P.window(B, gK, Mg, 0.2, 1.2, 1.5, 0.6, 0.35, J(w=0.6, h=0.35, b0=1.5))
    Mf, _ = gfr["front"]
    bulb = B.part("Bulbs", HL.emissive_bulb("House_Bulb", (1.0, 0.72, 0.42), 12.0), deform=False)
    bulb.sphere(P.W(Mf, 2.3, 2.15, 0.1), 0.04, 8, 5)
    hw = B.part("Fixtures", mat("Metal_Painted"), (0.04, 0.04, 0.035))
    hw.cyl(P.W(Mf, 2.3, 2.2, 0.0), P.W(Mf, 2.3, 2.2, 0.1), 0.04, n=8)
    B.light("UnderHouseBulb", P.W(Mf, 2.3, 2.05, 0.18), (0, 0.2, -1), 2.5, (1.0, 0.72, 0.42), 0.08)
    slab = B.part("ParkingSlab", mat("Concrete_Old"), deform=False)
    slab.box((x0 - 0.3, y0 - 0.3, -0.12), (x1 + 0.3, fy1 + 0.6, 0.04))

    # --- clutter
    for i, (dx, dy, dz, a) in enumerate([(0, 0, 0.04, 0), (0.64, 0.0, 0.04, 5), (0.0, 0.64, 0.04, -3),
                                         (0.64, 0.64, 0.04, 2), (0.05, 0.02, 0.47, 7), (0.66, 0.1, 0.47, -6),
                                         (0.3, 0.6, 0.47, 3), (0.33, 0.3, 0.9, 12)]):
        P.crab_trap(B, 2.3 + dx, 1.0 + dy, dz, a)
    P.buoy(B, "Buoy_B1", (0.95, 0.75, 0.05), 2.5, 1.2, 1.33)
    P.buoy(B, "Buoy_B2", (0.9, 0.3, 0.05), 2.95, 1.3, 1.33)
    P.trash_can(B, "Can_Blue", (0.05, 0.14, 0.35), x1 + 1.5, 0.2)
    P.trash_can(B, "Can_Green", (0.08, 0.2, 0.1), x1 + 1.5, -0.45)
    P.hose_reel(B, 1.5, 3.3 + 0.22, 0.9, 90)
    P.storage_shelf_clutter(B, -1.2, -2.8, 90)
    P.meter_mast(B, 4.55, -3.3, (1, 0), zf - 0.65)
    for xa, xb_ in ((-1.5 + 0.2, 1.5 - 0.2), (1.5 + 0.2, 4.55 - 0.2)):
        P.lattice_panel(B, K, (xa, -3.3, 0), (xb_, -3.3, 0), 0.05, zf - 0.64)
    return B, dict(zf=zf, eave=zp_e, ridge=zr, body=body, porch=(pf, 0))


# ============================================================================ house C
def house_C():
    """Sky-blue conch-style house: tall walls, steep 8:12 gable, deep shaded full-width porch with
    exposed rafter tails, tall 6-over-6 sashes with white louvred side shutters, skiff underneath."""
    B = Bld("StiltHouse_C", seed=37)
    K = palette("C", room=(0.6, 0.55, 0.47))
    zf, plate, t = 14 * P.RISE, 3.4, 0.14
    body = (-5.5, -4.0, 5.5, 4.0)
    x0, y0, x1, y1 = body
    pf = 3.0
    fy1 = y1 + pf
    B.footprint = (x0, y0, x1, fy1)
    B.deformer = make_deformer("C", zf, 0.0, x1 - x0 + 1.0, zf + 2.6)

    cols = [-5.3, -1.8, 1.8, 5.3]
    rows = [-3.8, -1.3, 1.3, 3.8, 6.85]
    P.piles(B, K, [(x, y) for x in cols for y in rows], zf - 0.62, "square", 0.36)
    rim = P.floor_frame(B, K, [(x0, y0, x1, y1), (x0, y1, x1, fy1)], zf, [(y, x0, x1) for y in rows])
    P.rim_band(rim, x0, y0, x1, fy1, zf)
    P.deck_floor(B, x0, y1, x1, fy1, zf, "Y")

    tall = dict(w=0.95, h=1.95, b0=0.55, mull=2, bars=1, shutter="colonial")
    win = {
        "front": [(1.4, W(lit="warm", curtain=CUR_C, **tall)), (3.3, W(curtain=CUR_C, **tall)),
                  (7.7, W(lit="warm2", curtain=CUR_C, **tall)), (9.6, W(blind=True, curtain=CUR_C, **tall))],
        "right": [(2.0, W(ac=True, curtain=CUR_C, **tall)), (5.8, W(curtain=CUR_C, **tall))],
        "back": [(1.8, W(**tall)), (4.6, J(w=1.0, h=1.0, b0=1.25, lit="warm", curtain=CUR_A, blind=True)),
                 (7.2, W(curtain=CUR_C, **tall)), (9.4, W(lit="warm2", curtain=CUR_C, **tall))],
        "left": [(2.2, W(curtain=CUR_C, **tall)), (5.8, W(lit="tv", curtain=CUR_C, cover=0.15, **tall))],
    }
    p1, p2 = 8 / 12, 2 / 12
    zw = zf + plate + 0.12
    zr = zw + y1 * p1
    frames = siding_walls(B, K, body, zf, plate, t, win, ("front", 5.05, "warm"), gables=("left", "right"),
                          gable_top=(zr - zf) - 0.09)
    P.band(B, K, x0, y0, x1, y1, zf - 0.03, zf + 0.14)
    P.band(B, K, x0, y0, x1, y1, zf + plate - 0.32, zf + plate - 0.08)
    P.corner_boards(B, K, x0, y0, x1, y1, zf + 0.14, zf + plate - 0.32, w=0.15)
    M, _ = frames["front"]
    P.porch_lamp(B, K, M, 6.25, 1.8)
    for side, lit in (("left", None), ("right", "warm2")):
        Mg, L = frames[side]
        P.applied_window(B, K, Mg, L / 2 - 0.36, plate + 0.25, 0.72, 1.0, dict(lit=lit, shutter="colonial"))
        P.gable_vent(B, K, Mg, L / 2, plate + 1.85, 0.6, 0.4)

    # --- roof
    ov, rk = 0.45, 0.35
    rx0, rx1 = x0 - rk, x1 + rk
    ye_b, ye_f = y0 - ov, y1 + ov
    ze_m = zw - ov * p1
    P.gable_roof_planes(B, K, rx0, rx1, [(ye_b, ze_m, 0.0, zr), (0.0, zr, ye_f, ze_m)])
    P.ridge_cap(B, (rx0, 0.0, zr), (rx1, 0.0, zr))
    for ye, o in ((ye_b, (0, -1, 0)), (ye_f, (0, 1, 0))):
        P.fascia(B, K, (rx0, ye, ze_m), (rx1, ye, ze_m), o)
    P.gutter(B, (rx0, ye_b, ze_m), (rx1, ye_b, ze_m), (0, -1, 0))
    P.downspout(B, (rx1 - 0.1, ye_b - 0.06, ze_m - 0.25), (x1 + 0.05, y0 - 0.12))
    P.shed_ceiling(B, K, rx0, rx1, y0, zw, ye_b, ze_m, 10)
    P.shed_ceiling(B, K, rx0, rx1, y1, zw, ye_f, ze_m, 10)
    for xa, xb_ in ((rx0, x0), (x1, rx1)):
        P.shed_ceiling(B, K, xa, xb_, y0, zw, 0.0, zr, 1)
        P.shed_ceiling(B, K, xa, xb_, 0.0, zr, y1, zw, 1)
    # porch roof: shed roof under the main eave, exposed rafter tails
    zh = zf + 3.0
    yp_e = fy1 + 0.4
    zp_e = zh - (yp_e - y1) * p2
    yb = fy1 - 0.07
    zb_top = zh - (yb - y1) * p2
    P.gable_roof_planes(B, K, rx0, rx1, [(y1, zh, yp_e, zp_e)])
    P.fascia(B, K, (rx0, yp_e, zp_e), (rx1, yp_e, zp_e), (0, 1, 0), h=0.16)
    P.gutter(B, (rx0, yp_e, zp_e), (rx1, yp_e, zp_e), (0, 1, 0))
    P.downspout(B, (rx0 + 0.1, yp_e + 0.06, zp_e - 0.25), (x0 - 0.05, fy1 + 0.12))
    P.shed_ceiling(B, K, rx0, rx1, y1, zh, yb, zb_top, 10)
    P.rafter_tails(B, K, rx0, rx1, yb, yp_e, zb_top, zp_e)
    tr = P.trim(B, K)
    zbt = zb_top - 0.035 - 0.17
    tr.bar((rx0 + 0.05, yb, zbt - 0.11), (rx1 - 0.05, yb, zbt - 0.11), 0.16, 0.22)
    tr.bar((rx0 + 0.05, y1 + 0.05, zh - 0.035 - 0.25), (rx1 - 0.05, y1 + 0.05, zh - 0.035 - 0.25), 0.08, 0.16)  # ledger
    posts = [x0 + 0.07, -1.85, 1.85, x1 - 0.07]
    for x in posts:
        P.post(B, K, x, yb, zf, zbt - 0.22, s=0.16)
    for a, b in zip(posts[:-1], posts[1:]):
        P.railing(B, K, (a, yb, 0), (b, yb, 0), zf)
    sy = 5.9
    P.railing(B, K, (x1 - 0.07, yb, 0), (x1 - 0.07, y1, 0), zf)
    P.railing(B, K, (x0 + 0.07, yb, 0), (x0 + 0.07, sy + 0.55, 0), zf)
    P.railing(B, K, (x0 + 0.07, sy - 0.55, 0), (x0 + 0.07, y1, 0), zf)
    for y in (sy - 0.55, sy + 0.55):
        tr.box((x0 + 0.02, y - 0.05, zf), (x0 + 0.12, y + 0.05, zf + 1.1), div=(1, 1, 1))
    for fx in (-2.9, 2.9):
        yy = (y1 + fy1) / 2
        P.ceiling_fan(B, fx, yy, zh - (yy - y1) * p2 - 0.2, 30 + fx * 5)
    P.chair(B, "PorchChair1", (0.80, 0.80, 0.76), -3.0, 6.0, zf, 160)
    P.chair(B, "PorchChair2", (0.80, 0.80, 0.76), -2.2, 6.1, zf, 195)
    P.chair(B, "PorchChair3", (0.65, 0.30, 0.15), 3.5, 5.0, zf, 200)
    P.stair(B, K, (x0, sy, zf), (-1, 0), 14, 1.0)

    # --- under the house
    P.skiff_on_trailer(B, 0.2, 0.0, 0)
    P.sawhorse(B, 3.0, -2.6, 90)
    P.sawhorse(B, 4.6, -2.6, 90)
    P.kayak(B, "Kayak_Green", (0.12, 0.40, 0.18), 3.8, -2.6, 0.75 + 0.18, 0, flip=True)
    P.wash_line(B, (-5.3 + 0.2, -3.8 - 0.2, 1.95), (-1.8 - 0.2, -3.8 - 0.2, 1.95),
                [(0.2, 0.6, 0.85, (0.82, 0.82, 0.78)), (0.45, 0.8, 1.05, (0.2, 0.55, 0.6)),
                 (0.72, 0.5, 0.5, (0.85, 0.3, 0.45))])
    P.trash_can(B, "Can_Grey", (0.25, 0.26, 0.27), x0 - 0.9, y1 - 0.6)
    P.trash_can(B, "Can_Green", (0.08, 0.2, 0.1), x0 - 1.55, y1 - 0.6)
    P.hose_reel(B, -5.3 - 0.22, 1.3, 0.9, 180)
    for i, (dx, dy, dz, a) in enumerate([(0, 0, 0, 0), (0.0, 0.64, 0, 4), (0.02, 0.3, 0.43, -5)]):
        P.crab_trap(B, -4.4 + dx, 2.2 + dy, dz, a + 90)
    P.meter_mast(B, 5.3, -1.3, (1, 0), zf - 0.65)
    for xa, xb_ in ((1.8 + 0.18, 5.3 - 0.18),):
        P.lattice_panel(B, K, (xa, -3.8, 0), (xb_, -3.8, 0), 0.05, zf - 0.64)
    return B, dict(zf=zf, eave=zp_e, ridge=zr, body=body, porch=(pf, 0))


# ============================================================================ cottage
def cottage():
    """1950s CBS fishing cottage: stucco, low hip metal roof, awning windows, carport."""
    B = Bld("Cottage_A", seed=51)
    K = palette("Cottage", siding_mat="Stucco_Painted", room=(0.55, 0.5, 0.42))
    zf, plate, t = 2 * P.RISE, 2.6, 0.2
    body = (-3.5, -3.0, 3.5, 3.0)
    x0, y0, x1, y1 = body
    cx1 = x1 + 3.3
    B.footprint = (x0, y0, cx1, y1)
    B.deformer = make_deformer("Cottage", zf, 0.0, 9.0, zf + plate - 0.2)
    sl = B.part("Slab", mat("Concrete_Old"), deform=False)
    sl.box((x0 - 0.06, y0 - 0.06, -0.15), (x1 + 0.06, y1 + 0.06, zf))
    aw = dict(kind="jalousie", pitch=0.34)
    win = {
        "front": [(1.25, dict(w=1.0, h=1.1, b0=0.85, lit="warm", curtain=CUR_A, **aw)),
                  (5.1, dict(w=1.0, h=1.1, b0=0.85, curtain=CUR_A, **aw))],
        "right": [(3.0, dict(w=1.0, h=1.1, b0=0.85, lit="warm2", curtain=CUR_C, blind=True, **aw))],
        "back": [(1.4, J(w=0.6, h=0.6, b0=1.4)), (3.8, dict(w=1.0, h=1.1, b0=0.85, ac=True, **aw)),
                 (5.8, dict(w=0.8, h=1.1, b0=0.85, lit="tv", **aw))],
        "left": [(1.8, dict(w=1.0, h=1.1, b0=0.85, shutter="bahama", curtain=CUR_B, **aw)),
                 (4.4, dict(w=1.0, h=1.1, b0=0.85, shutter="bahama", lit="warm2", curtain=CUR_B, **aw))],
    }
    frames = siding_walls(B, K, body, zf, plate, t, win, ("front", 2.45, "warm"))
    P.band(B, K, x0, y0, x1, y1, zf + plate - 0.16, zf + plate, p=0.02, key="Fascia_Band")
    M, _ = frames["front"]
    P.porch_lamp(B, K, M, 3.65, 1.8, energy=2.0)
    # door canopy (aluminium) and stoop
    gal = B.part("Hardware", mat("Metal_Galvanized"))
    gal.box((2.1, 2.2, 0.0), (3.7, 2.24, 1.0), M, div=(2, 1, 1))
    for a in (2.2, 3.6):
        gal.bar(P.W(M, a, 2.22, 0.95), P.W(M, a, 1.75, 0.0), 0.025, 0.025, segs=1)
    stp = B.part("Stoop", mat("Concrete_New"), deform=False)
    dx0 = x0 + 2.15
    stp.box((dx0, y1, 0.0), (dx0 + 1.5, y1 + 1.2, zf - 0.005))
    stp.box((dx0 + 0.1, y1 + 1.2, 0.0), (dx0 + 1.4, y1 + 1.2 + P.GOING, P.RISE))
    # roof: low hip
    ov = 0.55
    ze = zf + plate + 0.225
    zr, zc = P.roof_hip(B, K, x0 - ov, y0 - ov, x1 + ov, y1 + ov, ze, 3 / 12,
                        spouts=[((x0 - ov + 0.15, y1 + ov - 0.06, ze - 0.2), (x0 - 0.05, y1 + 0.1))])
    # carport: slab, galvanised posts, shed roof sloping to +X
    cp = B.part("CarportSlab", mat("Concrete_Old"), deform=False)
    cp.box((x1 + 0.0, y0 - 0.2, -0.12), (cx1 + 0.15, y1 + 0.4, 0.06))
    zh, zl = zf + plate - 0.05, zf + plate - 0.05 - (cx1 + 0.3 - x1) * 0.1
    ry, rx, sy, sx = P.roof_parts(B)
    P.slab(B, rx, sx, (cx1 + 0.3, y1 + 0.35, zl), (cx1 + 0.3, y0 - 0.35, zl), (x1 + 0.02, y0 - 0.35, zh), (x1 + 0.02, y1 + 0.35, zh), nv=3)
    for yy in (y0 - 0.35, y1 + 0.35):
        P.fascia(B, K, (x1, yy, zh), (cx1 + 0.3, yy, zl), (0, 1 if yy > 0 else -1, 0), h=0.15, segs=2)
    P.fascia(B, K, (cx1 + 0.3, y0 - 0.35, zl), (cx1 + 0.3, y1 + 0.35, zl), (1, 0, 0), h=0.15)
    pg = B.part("CarportSteel", mat("Metal_Galvanized"))
    zbeam = zl + (0.3) * 0.1 - 0.035 - 0.08
    for yy in (y0 - 0.15, 0.0, y1 + 0.15):
        pg.box((cx1 - 0.05, yy - 0.05, 0.06), (cx1 + 0.05, yy + 0.05, zbeam - 0.08), div=(1, 1, 2))
    pg.box((cx1 - 0.06, y0 - 0.3, zbeam - 0.16), (cx1 + 0.06, y1 + 0.3, zbeam), div=(5, 1, 1))
    for k in range(6):
        yy = y0 - 0.2 + k * (y1 - y0 + 0.4) / 5
        pg.bar((x1 + 0.02, yy, zh - 0.08), (cx1 + 0.25, yy, zl - 0.08 + 0.02), 0.04, 0.09, segs=2)
    # carport clutter
    P.trash_can(B, "Can_Grey", (0.25, 0.26, 0.27), cx1 - 0.4, y0 + 0.4)
    P.trash_can(B, "Can_Blue", (0.05, 0.14, 0.35), cx1 - 1.05, y0 + 0.35)
    for i, (dx, dy, dz, a) in enumerate([(0, 0, 0.06, 0), (0.0, 0.64, 0.06, 3), (0.02, 0.3, 0.49, -5)]):
        P.crab_trap(B, x1 + 0.6 + dx, -2.1 + dy, dz, a)
    P.storage_shelf_clutter(B, x1 + 0.3, 1.6, -90)
    P.hose_reel(B, x0 - 0.12, 1.0, 0.75, 180)
    P.kayak(B, "Kayak_Blue", (0.10, 0.30, 0.55), x1 + 1.9, 0.2, 2.15, 90)   # kayak stored on the carport beams
    return B, dict(zf=zf, eave=ze, ridge=zr, body=body, porch=(0, 0))


# ============================================================================ shed
def shed():
    """Rusty corrugated boat shed / workshop with an east lean-to."""
    import houses_shed
    return houses_shed.build()
