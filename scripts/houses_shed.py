"""AST_Shed_A: rusty corrugated boat shed / workshop (6 x 4 m) with an east lean-to.
Rusty sheets are modelled with real corrugation (Metal_Rust has no corrugation of its own);
replacement sheets are flat slabs with the library Metal_Corrugated (texture corrugation)."""
import math

from mathutils import Matrix, Vector

import houses_lib as HL
import houses_parts as P
from houses_lib import Bld, frame, mat

AMP, PITCH = 0.0095, 0.068


def corr_sheet(part, M, a0, a1, b0, b1, top=None, amp=AMP, pitch=PITCH, nb=1, lift=0.0, back=True):
    """Corrugated sheet in frame M: profile c = amp*sin(2 pi a / pitch) + lift.
    Vertices are shared so smooth shading reads as round corrugations."""
    bm = part.bm
    n = max(2, int(round((a1 - a0) / (pitch / 4))))
    cols = []
    for k in range(n + 1):
        a = a0 + (a1 - a0) * k / n
        c = amp * math.sin(2 * math.pi * a / pitch) + lift + amp
        bt = top(a) if top else b1
        cols.append([(a, b0 + (bt - b0) * j / nb, c) for j in range(nb + 1)])
    for off, flip in ((0.0, False), (-0.0018, True)) if back else ((0.0, False),):
        vs = [[bm.verts.new(M @ Vector((p[0], p[1], p[2] + off))) for p in col] for col in cols]
        det = M.to_3x3().determinant() < 0
        for k in range(n):
            for j in range(nb):
                q = [vs[k][j], vs[k + 1][j], vs[k + 1][j + 1], vs[k][j + 1]]
                if flip != det:
                    q = q[::-1]
                f = bm.faces.new(q)
                f.smooth = True


def build():
    B = Bld("Shed_A", seed=71)
    K = dict(trim=(0.6, 0.58, 0.52), ceiling=(0.6, 0.6, 0.6), accent=(0.5, 0.5, 0.5), door=(0.3, 0.3, 0.3),
             siding=(0.5, 0.5, 0.5), siding_mat="Metal_Rust", room=(0.3, 0.27, 0.22), room_name="Shed")
    x0, y0, x1, y1 = -3.0, -2.0, 3.0, 2.0
    lx1 = x1 + 2.75
    B.footprint = (x0, y0, lx1, y1)
    zb, ze = 0.08, 2.6
    pitch = 4 / 12
    zw = ze + 0.08
    zr = zw + (y1 - y0) / 2 * pitch
    from houses_defs import make_deformer
    B.deformer = make_deformer("Shed", 0.1, 0.0, 6.6, 1.8)
    rng = B.rng
    rust = B.part("Sheets_Rust", mat("Metal_Rust"), smooth=True, auto=None)
    galv = B.part("Sheets_Galv", mat("Metal_Corrugated"), auto=None)
    galvx = B.part("Sheets_GalvX", mat("Metal_Corrugated_X"), auto=None)
    stre = B.part("SheetStreaks", HL.streak_material("RustStreak_Z", (0.28, 0.11, 0.04), "Z", 0.45, 0.9), auto=None)

    slab = B.part("Slab", mat("Concrete_Old"), deform=False)
    slab.box((x0 - 0.1, y0 - 0.1, -0.12), (x1 + 0.1, y1 + 0.1, 0.1))
    slab.box((x1 + 0.1, y0 - 0.1, -0.12), (lx1, y1 + 0.1, 0.04))

    # ---------------------------------------------------------------- walls (sheets ~0.82 m)
    frames = P.walls_frames(x0, y0, x1, y1, 0.0)

    def gtop(L):
        return lambda a: ze + (zr - 0.05 - ze) * (1 - abs(a - L / 2) / (L / 2))

    def sheet_run(M, a0, a1, b0, b1, top=None, galv_ok=True):
        a = a0
        while a < a1 - 1e-3:
            e = min(a1, a + 0.82)
            lift = rng.uniform(0.0, 0.012)
            if galv_ok and rng.random() < 0.18:
                tb = (lambda q: top(q)) if top else None
                if top:
                    co = [(a, b0, 0.0), (e, b0, 0.0), (e, b0, 0.02), (a, b0, 0.02),
                          (a, top(a), 0.0), (e, top(e), 0.0), (e, top(e), 0.02), (a, top(a), 0.02)]
                    galv.hexa([M @ Vector((p[0], p[1], p[2])) for p in co])
                else:
                    galv.box((a, b0, 0.0), (e, b1, 0.02), M, div=(1, 1, 1))
                stre.grid((a, b0, 0.026), (e, b0, 0.026), (a, (top(a) if top else b1), 0.026),
                          (e, (top(e) if top else b1), 0.026), 1, 1, M)
            else:
                corr_sheet(rust, M, a - 0.03, e, b0, b1, top, lift=lift)
            a = e

    door_a0, door_a1, door_h = 2.2, 4.6, 2.3
    win_a0, win_a1, win_b0, win_b1 = 1.6, 2.4, 1.2, 1.8
    for side, (M, L) in frames.items():
        if side == "front":
            sheet_run(M, 0.0, door_a0, zb, ze)
            sheet_run(M, door_a1, L, zb, ze)
            sheet_run(M, door_a0, door_a1, door_h, ze, galv_ok=False)
        elif side == "right":
            top = gtop(L)
            sheet_run(M, 0.0, win_a0, zb, ze, top)
            sheet_run(M, win_a1, L, zb, ze, top)
            corr_sheet(rust, M, win_a0, win_a1, zb, win_b0)
            corr_sheet(rust, M, win_a0, win_a1, win_b1, ze, top)
        elif side == "left":
            sheet_run(M, 0.0, L, zb, ze, gtop(L))
        else:
            sheet_run(M, 0.0, L, zb, ze)

    # window on the east gable: timber frame, 4 panes
    M, L = frames["right"]
    fr = B.part("WinFrame", mat("Wood_Painted"), (0.55, 0.52, 0.45))
    gl = B.part("Glass", mat("Glass_Window"))
    a0, a1, b0, b1 = win_a0, win_a1, win_b0, win_b1
    fr.box((a0 - 0.06, b0 - 0.06, -0.06), (a0, b1 + 0.06, 0.04), M)
    fr.box((a1, b0 - 0.06, -0.06), (a1 + 0.06, b1 + 0.06, 0.04), M)
    fr.box((a0, b0 - 0.08, -0.06), (a1, b0, 0.06), M)
    fr.box((a0, b1, -0.06), (a1, b1 + 0.06, 0.04), M)
    fr.box(((a0 + a1) / 2 - 0.015, b0, -0.03), ((a0 + a1) / 2 + 0.015, b1, 0.0), M)
    fr.box((a0, (b0 + b1) / 2 - 0.015, -0.03), (a1, (b0 + b1) / 2 + 0.015, 0.0), M)
    gl.grid((a0, b0, -0.015), (a1, b0, -0.015), (a0, b1, -0.015), (a1, b1, -0.015), 1, 1, M)

    # ---------------------------------------------------------------- frame inside
    wd = B.part("Framing", mat("Wood_Dock_Y"))
    for x in (x0 + 0.06, -1.0, 1.0, x1 - 0.06):
        for y in (y0 + 0.06, y1 - 0.06):
            if y > 0 and -0.9 < x < 1.7:
                continue
            wd.box((x - 0.05, y - 0.05, 0.1), (x + 0.05, y + 0.05, ze), div=(1, 1, 1))
    for z in (1.0, 2.0):
        wd.box((x0 + 0.1, y0 + 0.02, z), (x1 - 0.1, y0 + 0.07, z + 0.1))
    wd.box((x0 + 0.1, y1 - 0.07, ze - 0.12), (x1 - 0.1, y1 - 0.02, ze))
    wd.box((x0 + 0.1, y0 + 0.02, ze - 0.12), (x1 - 0.1, y0 + 0.07, ze))
    for k in range(5):
        x = x0 + 0.1 + k * (x1 - x0 - 0.2) / 4
        wd.bar((x, y0 + 0.05, ze - 0.03), (x, 0.0, zr - 0.12), 0.05, 0.14, segs=1)
        wd.bar((x, y1 - 0.05, ze - 0.03), (x, 0.0, zr - 0.12), 0.05, 0.14, segs=1)
        if k in (1, 3):
            wd.box((x - 0.025, y0 + 0.4, ze + 0.05), (x + 0.025, y1 - 0.4, ze + 0.17), div=(1, 1, 1))   # collar tie

    # ---------------------------------------------------------------- roof
    ov, rk = 0.25, 0.2
    rx0, rx1 = x0 - rk, x1 + rk
    yeb, yef = y0 - ov, y1 + ov
    zev = zw - ov * pitch
    for ye in (yef, yeb):
        dv = Vector((0, -ye, zr - zev))
        slope_len = dv.length
        d = dv.normalized()
        u = Vector((1, 0, 0))
        nrm = u.cross(d)
        if nrm.z < 0:
            nrm = -nrm
        Mr = frame((0, ye, zev), u, d, nrm)
        a = rx0
        while a < rx1 - 1e-3:
            e = min(rx1, a + 0.82)
            if rng.random() < 0.2:
                g2 = B.part("Roof_Y", mat("Metal_Corrugated_Y"))
                g2.box((a, 0.0, 0.0), (e, slope_len + 0.03, 0.02), Mr, div=(1, 2, 1))
                st = B.part("RoofRust_Y", HL.streak_material("RustStreak_Y", (0.30, 0.12, 0.045), "Y", 0.5, 0.9))
                st.grid((a, 0.0, 0.026), (e, 0.0, 0.026), (a, slope_len, 0.026), (e, slope_len, 0.026), 1, 2, Mr)
            else:
                corr_sheet(rust, Mr, a - 0.03, e, 0.0, slope_len + 0.03, nb=2, lift=rng.uniform(0, 0.01))
            a = e
    cap = B.part("RidgeCap", mat("Metal_Rust"))
    cap.bar((rx0, 0.0, zr + 0.03), (rx1, 0.0, zr + 0.03), 0.34, 0.03)
    barge = B.part("Barge", mat("Wood_Dock_Y"))
    for x in (rx0 + 0.02, rx1 - 0.02):
        for ye in (yeb, yef):
            barge.bar((x, ye, zev - 0.06), (x, 0.0, zr - 0.06), 0.03, 0.15, segs=2)

    # ---------------------------------------------------------------- sliding doors
    M, L = frames["front"]
    gal = B.part("DoorTrack", mat("Metal_Rust"))
    gal.box((0.6, door_h + 0.02, 0.06), (L - 0.4, door_h + 0.12, 0.1), M)
    dfr = B.part("DoorFrame", mat("Wood_Dock_Y"))
    for (da0, da1) in ((0.95, 2.25), (4.55, 5.85)):
        corr_sheet(rust, M, da0, da1, 0.12, door_h, lift=0.07, back=True)
        dfr.box((da0, 0.12, 0.03), (da1, 0.22, 0.07), M)
        dfr.box((da0, door_h - 0.1, 0.03), (da1, door_h, 0.07), M)
        dfr.bar(P.W(M, da0 + 0.05, 0.2, 0.05), P.W(M, da1 - 0.05, door_h - 0.1, 0.05), 0.04, 0.08, segs=1)
    dfr.box((door_a0 - 0.08, 0.1, -0.06), (door_a0, door_h, 0.0), M)
    dfr.box((door_a1, 0.1, -0.06), (door_a1 + 0.08, door_h, 0.0), M)
    dfr.box((door_a0 - 0.08, door_h, -0.06), (door_a1 + 0.08, door_h + 0.1, 0.0), M)

    # ---------------------------------------------------------------- lean-to (east)
    lz_hi, lz_lo = 2.45, 2.0
    lxe = lx1 + 0.25
    lpitch = (lz_hi - lz_lo) / (lxe - x1)
    for y in (y0 + 0.05, 0.0, y1 - 0.05):
        wd.box((lx1 - 0.25 - 0.05, y - 0.05, 0.04), (lx1 - 0.25 + 0.05, y + 0.05, lz_lo + 0.25 * lpitch - 0.2), div=(1, 1, 2))
    wd.box((lx1 - 0.25 - 0.05, y0 - 0.15, lz_lo + 0.25 * lpitch - 0.2), (lx1 - 0.25 + 0.05, y1 + 0.15, lz_lo + 0.25 * lpitch - 0.04))
    for k in range(5):
        y = y0 - 0.1 + k * (y1 - y0 + 0.2) / 4
        wd.bar((x1 + 0.03, y, lz_hi - 0.08), (lxe - 0.05, y, lz_lo - 0.06), 0.05, 0.12, segs=2)
    wd.box((x1 + 0.03, y0 - 0.15, lz_hi - 0.28), (x1 + 0.1, y1 + 0.15, lz_hi - 0.12))   # ledger
    dd = Vector((lxe - x1, 0, lz_lo - lz_hi)).normalized()
    u = Vector((0, 1, 0))
    nrm = dd.cross(u)
    if nrm.z < 0:
        nrm = -nrm
    llen = math.hypot(lxe - x1, lz_hi - lz_lo)
    Ml = frame((x1 + 0.02, 0, lz_hi), u, dd, nrm)
    a = y0 - 0.15
    while a < y1 + 0.15 - 1e-3:
        e = min(y1 + 0.15, a + 0.82)
        corr_sheet(rust, Ml, a - 0.03, e, 0.0, llen, nb=2, lift=rng.uniform(0, 0.01))
        a = e

    # ---------------------------------------------------------------- lights
    bulb = B.part("Bulbs", HL.emissive_bulb("House_Bulb", (1.0, 0.72, 0.42), 12.0))
    fx = B.part("Fixtures", mat("Metal_Painted"), (0.04, 0.04, 0.035))
    pd = P.W(M, (door_a0 + door_a1) / 2, door_h + 0.35, 0.12)
    bulb.sphere(pd, 0.04, 8, 5)
    fx.cyl(pd + Vector((0, -0.12, 0.08)), pd + Vector((0, 0.0, 0.08)), 0.015, n=6)
    fx.cyl(pd + Vector((0, 0, 0.1)), pd + Vector((0, 0, 0.05)), 0.09, 0.02, n=10)   # shade
    B.light("DoorBulb", pd + Vector((0, 0.06, -0.06)), (0, 0.3, -1), 2.0, (1.0, 0.72, 0.42), 0.08)
    pin = Vector((0.3, 0.0, ze - 0.2))
    fx.cyl(pin + Vector((0, 0, 0.1)), Vector((0.3, 0, ze + 0.17)), 0.006, n=4)
    bulb.sphere(pin, 0.04, 8, 5)
    B.light("ShedInterior", pin + Vector((0, 0, -0.08)), (0, 0, -1), 6.0, (1.0, 0.75, 0.48), 0.1)

    # ---------------------------------------------------------------- contents
    bench = B.part("Bench", mat("Wood_Dock"), deform=False)
    bench.box((x0 + 0.3, y0 + 0.1, 0.85), (x0 + 2.8, y0 + 0.75, 0.92))
    for bx in (x0 + 0.35, x0 + 2.7):
        for by in (y0 + 0.15, y0 + 0.7):
            bench.box((bx - 0.04, by - 0.04, 0.1), (bx + 0.04, by + 0.04, 0.85), div=(1, 1, 1))
    bench.box((x0 + 0.3, y0 + 0.08, 1.3), (x0 + 2.8, y0 + 0.4, 1.33))       # shelf
    bench.box((x0 + 0.3, y0 + 0.08, 1.8), (x0 + 2.8, y0 + 0.4, 1.83))
    P.storage_shelf_clutter(B, x0 + 3.2, y0 + 0.2, 0)
    drum = B.part("Drums", mat("Metal_Painted"), (0.08, 0.18, 0.4), deform=False, auto=None)
    rdr = B.part("DrumRust", mat("Metal_Rust"), deform=False, auto=None)
    drum.cyl((x1 + 0.7, y0 + 0.55, 0.04), (x1 + 0.7, y0 + 0.55, 0.92), 0.29, n=14, smooth=True)
    rdr.cyl((x1 + 1.35, y0 + 0.5, 0.04), (x1 + 1.35, y0 + 0.5, 0.92), 0.29, n=14, smooth=True)
    rdr.cyl((x1 + 1.0, y0 + 1.2, 0.33), (x1 + 1.85, y0 + 1.25, 0.33), 0.29, n=14, smooth=True)   # drum on its side
    lum = B.part("Lumber", mat("Wood_Dock"), deform=False, auto=None)
    for k in range(7):
        lum.box((x1 + 0.4 + rng.uniform(-0.05, 0.05), 0.6 + k * 0.16, 0.06), (x1 + 2.3, 0.74 + k * 0.16, 0.16))
        if k < 5:
            lum.box((x1 + 0.45, 0.65 + k * 0.17, 0.16), (x1 + 2.25 + rng.uniform(-0.1, 0.1), 0.79 + k * 0.17, 0.26))
    for i, (dx, dy, dz, a) in enumerate([(0, 0, 0.04, 0), (0.0, 0.64, 0.04, 4)]):
        P.crab_trap(B, lx1 - 0.7 + dx, -1.2 + dy, dz, a)
    ob = B.part("OldOutboard", mat("Metal_Painted"), (0.55, 0.52, 0.45), deform=False, auto=None)
    ob.box((x0 + 1.4, y0 + 0.25, 0.92), (x0 + 1.85, y0 + 0.65, 1.3), div=(1, 1, 1))
    ob.box((x0 + 1.55, y0 + 0.4, 0.4), (x0 + 1.7, y0 + 0.5, 0.92), div=(1, 1, 1))
    P.kayak(B, "Kayak_Faded", (0.75, 0.55, 0.25), 0.2, 0.3, 0.12, 0, flip=True)   # old kayak on the floor
    return B, dict(zf=0.1, eave=ze, ridge=zr, body=(x0, y0, x1, y1), porch=(0, 0))
