"""Building components for build_houses.py. All functions take a houses_lib.Bld `B` and a
palette dict `K` (siding / trim / accent colours + material choices) and add geometry to
B's parts. Wall-local frames: a = along the wall, b = up from the floor, c = outward
(c in [-t, 0] is the wall thickness)."""
import math

from mathutils import Matrix, Vector

from houses_lib import frame, mat, interior_material, emissive_room, curtain_material, \
    screen_material, streak_material, emissive_bulb

RISE, GOING = 0.18, 0.28


# ============================================================================ helpers

def W(M, a, b, c):
    return M @ Vector((a, b, c))


def trim(B, K):
    return B.part("Trim", mat("Wood_Painted"), K["trim"])


def walls_frames(x0, y0, x1, y1, zf, inset=0.0):
    """Frames of the four walls of a rectangle (outer faces). Returns dict side -> (M, L).
    inset: wall thickness - side walls then run between the front and back walls instead of
    overlapping them (coplanar overlaps shadow each other in Cycles -> black corner bands)."""
    up = (0, 0, 1)
    return {
        "front": (frame((x0, y1, zf), (1, 0, 0), up, (0, 1, 0)), x1 - x0),
        "right": (frame((x1, y1 - inset, zf), (0, -1, 0), up, (1, 0, 0)), y1 - y0 - 2 * inset),
        "back": (frame((x1, y0, zf), (-1, 0, 0), up, (0, -1, 0)), x1 - x0),
        "left": (frame((x0, y0 + inset, zf), (0, 1, 0), up, (-1, 0, 0)), y1 - y0 - 2 * inset),
    }


def oriented_grid(part, c00, c10, c01, c11, nu, nv, hint):
    """Grid whose normal points along `hint` (flips the ordering if needed)."""
    c00, c10, c01, c11 = map(Vector, (c00, c10, c01, c11))
    n = (c10 - c00).cross(c01 - c00)
    if n.length < 1e-12:
        n = (c11 - c01).cross(c01 - c00)
    if n.dot(Vector(hint)) < 0:
        part.grid(c00, c01, c10, c11, nv, nu)
    else:
        part.grid(c00, c10, c01, c11, nu, nv)


# ============================================================================ walls

def wall(part, M, L, H, t, openings=(), top=None, step=1.0, b_start=0.0):
    """Solid wall with rectangular holes. openings: (a0, a1, b0, b1). top(a) -> wall top
    height (gables); breakpoints every `step` so sag/lean deform smoothly."""
    brk = {0.0, L}
    for (a0, a1, _b0, _b1) in openings:
        brk.add(max(0.0, min(L, a0)))
        brk.add(max(0.0, min(L, a1)))
    n = max(1, int(math.ceil(L / step)))
    for i in range(1, n):
        brk.add(L * i / n)
    if top is not None:
        brk.add(L / 2)
    xs = sorted(brk)
    xs = [x for k, x in enumerate(xs) if k == 0 or x - xs[k - 1] > 1e-4]
    for ua, ub in zip(xs[:-1], xs[1:]):
        um = (ua + ub) / 2
        cuts = sorted((b0, b1) for (a0, a1, b0, b1) in openings if a0 <= um <= a1)
        ranges, v = [], b_start
        for b0, b1 in cuts:
            if b0 > v + 1e-4:
                ranges.append((v, b0))
            v = max(v, b1)
        ta = top(ua) if top else H
        tb = top(ub) if top else H
        ranges.append((v, None))
        for va, vb in ranges:
            if vb is None:
                if min(ta, tb) <= va + 1e-4:
                    continue
                co = [(ua, -t, va), (ub, -t, va), (ub, 0, va), (ua, 0, va),
                      (ua, -t, ta), (ub, -t, tb), (ub, 0, tb), (ua, 0, ta)]
                part.hexa([M @ Vector((p[0], p[2], p[1])) for p in co])
            else:
                part.box((ua, va, -t), (ub, vb, 0), M, div=(1, 1, 1))


def corner_boards(B, K, x0, y0, x1, y1, zb, zt, w=0.13, p=0.025):
    tr = trim(B, K)
    for (x, sx) in ((x0, -1), (x1, 1)):
        for (y, sy) in ((y0, -1), (y1, 1)):
            tr.box((x - sx * w, y, zb), (x + sx * p, y + sy * p, zt), div=(1, 1, 2))   # on the Y-facing wall
            tr.box((x, y - sy * w, zb), (x + sx * p, y, zt), div=(1, 1, 2))           # on the X-facing wall


def band(B, K, x0, y0, x1, y1, z0, z1, p=0.025, key="Trim", color=None):
    """Horizontal trim band around a rectangle (skirt / frieze)."""
    pt = B.part(key, mat("Wood_Painted"), color or K["trim"])
    pt.box((x0 - p, y1, z0), (x1 + p, y1 + p, z1))
    pt.box((x0 - p, y0 - p, z0), (x1 + p, y0, z1))
    pt.box((x1, y0, z0), (x1 + p, y1, z1))
    pt.box((x0 - p, y0, z0), (x0, y1, z1))


# ============================================================================ windows

def _interior_box(part, M, a0, a1, b0, b1, c0, depth):
    A0, A1, B0, B1 = a0 - 0.3, a1 + 0.3, b0 - 0.35, b1 + 0.3
    C0, Cf = c0 - depth, c0
    g = part.grid
    g((A0, B0, C0), (A1, B0, C0), (A0, B1, C0), (A1, B1, C0), 1, 1, M)   # back, faces +c
    g((A0, B0, C0), (A0, B1, C0), (A0, B0, Cf), (A0, B1, Cf), 1, 1, M)   # left side faces +a
    g((A1, B0, C0), (A1, B0, Cf), (A1, B1, C0), (A1, B1, Cf), 1, 1, M)   # right side faces -a
    g((A0, B0, C0), (A0, B0, Cf), (A1, B0, C0), (A1, B0, Cf), 1, 1, M)   # floor faces +b
    g((A0, B1, C0), (A1, B1, C0), (A0, B1, Cf), (A1, B1, Cf), 1, 1, M)   # ceiling faces -b


def room_part(B, K, lit):
    if lit == "warm":
        return B.part("Room_Lit_Warm", emissive_room("House_Warm", (1.0, 0.55, 0.24), 1.1, (0.62, 0.5, 0.38)))
    if lit == "warm2":
        return B.part("Room_Lit_Soft", emissive_room("House_Soft", (1.0, 0.66, 0.38), 0.7, (0.6, 0.55, 0.46)))
    if lit == "tv":
        return B.part("Room_Lit_TV", emissive_room("House_TV", (0.35, 0.55, 1.0), 0.6, (0.35, 0.38, 0.42)))
    return B.part("Room", interior_material(K["room_name"], K["room"]))


def casing(B, K, M, a0, a1, b0, b1, sill=True):
    tr = trim(B, K)
    tr.box((a0 - 0.09, b0, 0), (a0, b1, 0.022), M)
    tr.box((a1, b0, 0), (a1 + 0.09, b1, 0.022), M)
    tr.box((a0 - 0.11, b1, 0), (a1 + 0.11, b1 + 0.13, 0.03), M)
    tr.box((a0 - 0.13, b1 + 0.13, 0), (a1 + 0.13, b1 + 0.16, 0.055), M)
    if sill:
        tr.box((a0 - 0.12, b0 - 0.045, -0.06), (a1 + 0.12, b0, 0.055), M)
        tr.box((a0 - 0.06, b0 - 0.14, 0), (a1 + 0.06, b0 - 0.045, 0.018), M)


def jamb_lining(B, K, M, a0, a1, b0, b1, t):
    tr = trim(B, K)
    tr.box((a0, b0, -t), (a0 + 0.02, b1, 0), M)
    tr.box((a1 - 0.02, b0, -t), (a1, b1, 0), M)
    tr.box((a0, b1 - 0.02, -t), (a1, b1, 0), M)
    tr.box((a0, b0, -t), (a1, b0 + 0.02, 0), M)


def _sash(fr, gl, M, a0, a1, b0, b1, c0, c1, mullions=1, bars=0):
    s = 0.05
    fr.box((a0, b0, c0), (a0 + s, b1, c1), M)
    fr.box((a1 - s, b0, c0), (a1, b1, c1), M)
    fr.box((a0, b0, c0), (a1, b0 + 0.065, c1), M)
    fr.box((a0, b1 - 0.045, c0), (a1, b1, c1), M)
    cm = (c0 + c1) / 2
    for k in range(1, mullions + 1):
        a = a0 + (a1 - a0) * k / (mullions + 1)
        fr.box((a - 0.011, b0, cm - 0.012), (a + 0.011, b1, cm + 0.012), M)
    for k in range(1, bars + 1):
        b = b0 + (b1 - b0) * k / (bars + 1)
        fr.box((a0, b - 0.011, cm - 0.012), (a1, b + 0.011, cm + 0.012), M)
    gl.grid((a0 + s, b0 + 0.06, cm), (a1 - s, b0 + 0.06, cm), (a0 + s, b1 - 0.04, cm), (a1 - s, b1 - 0.04, cm), 1, 1, M)


def _louvre_slats(part, P, xa, xb, y0, y1, pitch, z0, z1, ang=38.0, wid=None):
    """Tilted slats in panel space (x across, y down, z out)."""
    wid = wid or pitch * 1.15
    th = 0.008
    ph = math.radians(ang)
    zc = (z0 + z1) / 2
    n = max(1, int((y1 - y0) / pitch))
    for k in range(n):
        yc = y0 + (k + 0.5) * (y1 - y0) / n
        co = []
        for q in (-th / 2, th / 2):
            for x, s in ((xa, -wid / 2), (xb, -wid / 2), (xb, wid / 2), (xa, wid / 2)):
                co.append(P @ Vector((x, yc + s * math.cos(ph) - q * math.sin(ph), zc + s * math.sin(ph) + q * math.cos(ph))))
        part.hexa(co)


def louvre_panel(part, P, w, h, thick=0.04, pitch=0.07, ang=38.0):
    """Panel in local x in [-w/2, w/2], y in [0, h] (downward), z in [0, thick]."""
    st = 0.06
    part.box((-w / 2, 0, 0), (-w / 2 + st, h, thick), P, div=(1, 1, 1))
    part.box((w / 2 - st, 0, 0), (w / 2, h, thick), P, div=(1, 1, 1))
    part.box((-w / 2 + st, 0, 0), (w / 2 - st, 0.07, thick), P, div=(1, 1, 1))
    part.box((-w / 2 + st, h - 0.09, 0), (w / 2 - st, h, thick), P, div=(1, 1, 1))
    _louvre_slats(part, P, -w / 2 + st, w / 2 - st, 0.07, h - 0.09, pitch, 0.0, thick, ang)


def shutter_part(B, K):
    return B.part("Shutters", mat("Wood_Painted"), K["accent"])


def bahama(B, K, M, a0, a1, b0, b1, ang=None):
    sh = shutter_part(B, K)
    rng = B.rng
    ang = ang if ang is not None else rng.uniform(24, 36)
    th = math.radians(ang)
    wpan, hpan = (a1 - a0) + 0.32, (b1 - b0) + 0.24
    ac, bh, ch = (a0 + a1) / 2, b1 + 0.19, 0.06
    P = M @ frame((ac, bh, ch), (1, 0, 0), (0, -math.cos(th), math.sin(th)), (0, math.sin(th), math.cos(th)))
    louvre_panel(sh, P, wpan, hpan, 0.045, 0.075, 30.0)
    # hinge strip on the wall
    sh.box((ac - wpan / 2, bh - 0.02, 0), (ac + wpan / 2, bh + 0.06, ch), M)
    # prop arms
    gal = B.part("Hardware", mat("Metal_Galvanized"))
    for s in (-1, 1):
        x = ac + s * (wpan / 2 - 0.1)
        p_end = P @ Vector((s * (wpan / 2 - 0.1), hpan - 0.05, 0))
        p_wall = W(M, x, b0 - 0.05, 0.03)
        gal.bar(p_wall, p_end, 0.018, 0.018, segs=1)


def colonial(B, K, M, a0, a1, b0, b1):
    sh = shutter_part(B, K)
    wp = (a1 - a0) / 2 + 0.02
    hp = (b1 - b0) + 0.12
    for side in (-1, 1):
        ac = (a0 - 0.1 - wp / 2) if side < 0 else (a1 + 0.1 + wp / 2)
        ang = B.rng.uniform(-4, 4) if B.rng.random() < 0.25 else 0.0
        P = M @ frame((ac, b1 + 0.06, 0.02), (math.cos(math.radians(ang)), 0, math.sin(math.radians(ang))),
                      (0, -1, 0), (-math.sin(math.radians(ang)), 0, math.cos(math.radians(ang))))
        louvre_panel(sh, P, wp, hp, 0.035, 0.06, 40.0)


def storm_panel(B, K, M, a0, a1, b0, b1):
    pn = B.part("StormPanels", mat("Metal_Corrugated"))
    pn.box((a0 - 0.1, b0 - 0.06, 0.03), (a1 + 0.1, b1 + 0.1, 0.045), M)
    gal = B.part("Hardware", mat("Metal_Galvanized"))
    gal.box((a0 - 0.14, b1 + 0.1, 0), (a1 + 0.14, b1 + 0.15, 0.06), M)
    gal.box((a0 - 0.14, b0 - 0.1, 0), (a1 + 0.14, b0 - 0.06, 0.06), M)


def window(B, K, M, t, a0, b0, w, h, spec):
    a1, b1 = a0 + w, b0 + h
    kind = spec.get("kind", "sash")
    casing(B, K, M, a0, a1, b0, b1)
    jamb_lining(B, K, M, a0, a1, b0, b1, t)
    gl = B.part("Glass", mat("Glass_Window"))
    if kind == "sash":
        fr = B.part("Sash", mat("Wood_Painted"), K["trim"])
        raise_ = spec.get("raise", 0.0)
        bm = (b0 + b1) / 2
        fr.box((a0, b0, -0.12), (a1, b0 + 0.04, -0.02), M)   # sill/stool inside frame
        _sash(fr, gl, M, a0 + 0.02, a1 - 0.02, bm - 0.02, b1 - 0.02, -0.12, -0.08, spec.get("mull", 1), spec.get("bars", 0))
        _sash(fr, gl, M, a0 + 0.02, a1 - 0.02, b0 + 0.02 + raise_, bm + 0.02 + raise_, -0.075, -0.035,
              spec.get("mull", 1), spec.get("bars", 0))
    else:   # jalousie / awning: aluminium frame + tilted glass louvres
        al = B.part("Alu", mat("Metal_Galvanized"))
        al.box((a0 + 0.02, b0 + 0.02, -0.1), (a0 + 0.05, b1 - 0.02, -0.03), M)
        al.box((a1 - 0.05, b0 + 0.02, -0.1), (a1 - 0.02, b1 - 0.02, -0.03), M)
        al.box((a0 + 0.02, b0 + 0.02, -0.1), (a1 - 0.02, b0 + 0.05, -0.03), M)
        al.box((a0 + 0.02, b1 - 0.05, -0.1), (a1 - 0.02, b1 - 0.02, -0.03), M)
        pitch = spec.get("pitch", 0.1)
        ang = spec.get("open", B.rng.uniform(10, 40))
        P = M @ frame((0, b1 - 0.05, -0.065), (1, 0, 0), (0, -1, 0), (0, 0, 1))
        _louvre_slats(gl, P, a0 + 0.05, a1 - 0.05, 0.0, (b1 - b0) - 0.1, pitch, -0.004, 0.004, 90 - ang,
                      wid=pitch * 1.18)
        if pitch > 0.15:   # awning sashes have aluminium rails on each pane
            n = max(1, int(((b1 - b0) - 0.1) / pitch))
            for k in range(n):
                yc = (k + 0.5) * ((b1 - b0) - 0.1) / n
                bb = b1 - 0.05 - yc
                al.box((a0 + 0.05, bb - pitch * 0.55, -0.075), (a1 - 0.05, bb - pitch * 0.55 + 0.025, -0.055), M)
    # room behind: never a void
    _interior_box(room_part(B, K, spec.get("lit")), M, a0, a1, b0, b1, -t - 0.01, spec.get("depth", 0.9))
    cur = spec.get("curtain")
    if cur:
        cp = B.part("Curtains_" + cur[0], curtain_material(cur[0], cur[1]))
        cc = -t - 0.05
        f = spec.get("cover", B.rng.uniform(0.18, 0.34))
        if spec.get("blind"):
            cp.grid((a0, b1 - h * f * 1.6, cc), (a1, b1 - h * f * 1.6, cc), (a0, b1, cc), (a1, b1, cc), 1, 1, M)
        else:
            cp.grid((a0 - 0.1, b0 - 0.1, cc), (a0 + w * f, b0 - 0.1, cc), (a0 - 0.1, b1 + 0.1, cc), (a0 + w * f, b1 + 0.1, cc), 1, 1, M)
            cp.grid((a1 - w * f, b0 - 0.1, cc), (a1 + 0.1, b0 - 0.1, cc), (a1 - w * f, b1 + 0.1, cc), (a1 + 0.1, b1 + 0.1, cc), 1, 1, M)
    sh = spec.get("shutter")
    if sh == "bahama":
        bahama(B, K, M, a0, a1, b0, b1)
    elif sh == "colonial":
        colonial(B, K, M, a0, a1, b0, b1)
    elif sh == "storm":
        storm_panel(B, K, M, a0, a1, b0, b1)
    if spec.get("ac"):
        ac_unit(B, M, a0, a1, b0, t)


def applied_window(B, K, M, a0, b0, w, h, spec):
    """Window on a solid surface (gable attic): casing + sash + room plane just behind."""
    a1, b1 = a0 + w, b0 + h
    casing(B, K, M, a0, a1, b0, b1)
    gl = B.part("Glass", mat("Glass_Window"))
    fr = B.part("Sash", mat("Wood_Painted"), K["trim"])
    _sash(fr, gl, M, a0, a1, b0, b1, 0.0, 0.035, spec.get("mull", 1), 1)
    rp = room_part(B, K, spec.get("lit"))
    rp.grid((a0, b0, 0.004), (a1, b0, 0.004), (a0, b1, 0.004), (a1, b1, 0.004), 1, 1, M)
    if spec.get("shutter") == "colonial":
        colonial(B, K, M, a0, a1, b0, b1)


def door(B, K, M, t, a0, w=0.9, h=2.03, lit=None, screen=True, glass=True):
    a1 = a0 + w
    casing(B, K, M, a0, a1, 0.0, h, sill=False)
    jamb_lining(B, K, M, a0, a1, 0.0, h, t)
    dp = B.part("Door", mat("Wood_Painted"), K["door"])
    c0, c1 = -0.1, -0.055
    dp.box((a0 + 0.02, 0.0, c0), (a0 + 0.14, h - 0.01, c1), M)
    dp.box((a1 - 0.14, 0.0, c0), (a1 - 0.02, h - 0.01, c1), M)
    dp.box((a0 + 0.14, 0.0, c0), (a1 - 0.14, 0.24, c1), M)
    dp.box((a0 + 0.14, h - 0.13, c0), (a1 - 0.14, h - 0.01, c1), M)
    dp.box((a0 + 0.14, 0.98, c0), (a1 - 0.14, 1.1, c1), M)
    dp.box((a0 + 0.14, 0.24, c0 - 0.005), (a1 - 0.14, 0.98, c1 - 0.015), M)  # recessed panel
    if glass:
        gl = B.part("Glass", mat("Glass_Window"))
        gl.grid((a0 + 0.14, 1.1, -0.078), (a1 - 0.14, 1.1, -0.078), (a0 + 0.14, h - 0.13, -0.078),
                (a1 - 0.14, h - 0.13, -0.078), 1, 1, M)
        _interior_box(room_part(B, K, lit), M, a0, a1, 1.0, h, -t - 0.01, 1.2)
    else:
        dp.box((a0 + 0.14, 1.1, c0), (a1 - 0.14, h - 0.13, c1 - 0.01), M)
    tr = trim(B, K)
    tr.box((a0, -0.0, -t), (a1, 0.025, 0.03), M)   # threshold
    if screen:
        sp = B.part("ScreenDoor", mat("Wood_Painted"), K["trim"])
        sc = B.part("Screen", screen_material())
        s0, s1 = 0.005, 0.04
        sp.box((a0 + 0.01, 0.0, s0), (a0 + 0.09, h - 0.02, s1), M)
        sp.box((a1 - 0.09, 0.0, s0), (a1 - 0.01, h - 0.02, s1), M)
        sp.box((a0 + 0.09, 0.0, s0), (a1 - 0.09, 0.2, s1), M)
        sp.box((a0 + 0.09, h - 0.12, s0), (a1 - 0.09, h - 0.02, s1), M)
        sp.box((a0 + 0.09, 0.95, s0), (a1 - 0.09, 1.05, s1), M)
        for (bb0, bb1) in ((0.2, 0.95), (1.05, h - 0.12)):
            sc.grid((a0 + 0.09, bb0, 0.022), (a1 - 0.09, bb0, 0.022), (a0 + 0.09, bb1, 0.022), (a1 - 0.09, bb1, 0.022), 1, 1, M)


def porch_lamp(B, K, M, a, b, name="PorchLight", energy=2.5):
    """Wall lantern + emissive bulb + a real area light in LGT_."""
    hw = B.part("Fixtures", mat("Metal_Painted"), (0.04, 0.04, 0.035))
    hw.box((a - 0.06, b - 0.1, 0), (a + 0.06, b + 0.1, 0.03), M)
    hw.box((a - 0.02, b - 0.02, 0.03), (a + 0.02, b + 0.02, 0.12), M)
    hw.box((a - 0.09, b + 0.1, 0.06), (a + 0.09, b + 0.13, 0.24), M)       # cap
    for da in (-0.075, 0.075):
        for dc in (0.075, 0.225):
            hw.box((a + da - 0.008, b - 0.12, dc - 0.008), (a + da + 0.008, b + 0.1, dc + 0.008), M)
    gl = B.part("LampGlass", mat("Glass_Window"))
    gl.box((a - 0.07, b - 0.12, 0.08), (a + 0.07, b + 0.1, 0.22), M, div=(1, 1, 1))
    bulb = B.part("Bulbs", emissive_bulb("House_Bulb", (1.0, 0.72, 0.42), 12.0))
    bulb.sphere(W(M, a, b - 0.01, 0.15), 0.035, 8, 5)
    B.light(name, W(M, a, b - 0.1, 0.3), M.to_3x3() @ Vector((0, -1, 0.35)), energy, (1.0, 0.72, 0.42), 0.1)


def ac_unit(B, M, a0, a1, b0, t):
    """Window air-conditioner sitting on the sill, sticking out 0.45 m."""
    ac = B.part("AC", mat("Metal_Painted"), (0.62, 0.58, 0.5))
    am = (a0 + a1) / 2
    ac.box((am - 0.33, b0 + 0.02, -0.15), (am + 0.33, b0 + 0.42, 0.42), M, div=(1, 1, 1))
    gr = B.part("ACGrille", mat("Metal_Galvanized"))
    for k in range(7):
        bb = b0 + 0.07 + k * 0.045
        gr.box((am - 0.3, bb, 0.42), (am + 0.3, bb + 0.018, 0.435), M, div=(1, 1, 1))
    for s in (-1, 1):
        for k in range(5):
            cc = 0.0 + k * 0.08
            gr.box((am + s * 0.33 - 0.005, b0 + 0.08, cc), (am + s * 0.33 + 0.005, b0 + 0.36, cc + 0.03), M, div=(1, 1, 1))
    # bracket + drip stain under it
    gr.bar(W(M, am, b0 + 0.02, 0.38), W(M, am, b0 - 0.45, 0.0), 0.03, 0.03, segs=1)
    st = B.part("ACStain", streak_material("Drip", (0.12, 0.1, 0.07), "Z", 0.35, 0.8))
    st.grid((am - 0.25, b0 - 1.4, 0.006), (am + 0.25, b0 - 1.4, 0.006), (am - 0.25, b0 - 0.15, 0.006), (am + 0.25, b0 - 0.15, 0.006), 1, 1, M)
    # inner filler panels beside the unit
    tr = B.part("ACFill", mat("Plastic_Tint"), (0.7, 0.68, 0.62))
    tr.box((a0 + 0.02, b0 + 0.02, -0.08), (am - 0.33, b0 + 0.42, -0.06), M)
    tr.box((am + 0.33, b0 + 0.02, -0.08), (a1 - 0.02, b0 + 0.42, -0.06), M)


# ============================================================================ roofs

ROOF_T = 0.035


def corr_top(part, e0, e1, t1, t0, amp=0.009, pitch=0.075, nb=3):
    """Real corrugation over a rectangular roof plane (ridges run e->t, i.e. down the slope)."""
    import houses_shed
    u = (e1 - e0)
    L = u.length
    u.normalize()
    dv = t0 - e0
    S = dv.length
    d = dv.normalized()
    n = u.cross(d)
    if n.z < 0:
        n = -n
    M = frame(e0, u, d, n)
    houses_shed.corr_sheet(part, M, 0.0, L, 0.0, S, amp=amp, pitch=pitch, nb=nb, back=False)


def slab(B, part, streak, e0, e1, t1, t0, nu=None, nv=3, th=ROOF_T, axis="Y", corr=None):
    """Roof sheet slab. Corners: eave-left, eave-right, top-right, top-left (any winding).
    Adds a top grid, bottom, edges and an optional rust-streak decal 6 mm above.
    corr: a Part that receives a real-corrugation top instead of the flat top grid."""
    e0, e1, t1, t0 = map(Vector, (e0, e1, t1, t0))
    n = (e1 - e0).cross(t0 - e0)
    if n.length < 1e-9:
        n = (e1 - e0).cross(t1 - e0)
    if n.z < 0:
        e0, e1, t0, t1 = e1, e0, t1, t0
        n = -n
    n.normalize()
    if nu is None:
        nu = max(1, int(math.ceil((e1 - e0).length / 1.0)))
    if corr is not None:
        corr_top(corr, e0, e1, t1, t0)
    else:
        part.grid(e0, e1, t0, t1, nu, nv)
    d = -n * th
    part.grid(e0 + d, t0 + d, e1 + d, t1 + d, nv, nu)
    cen = (e0 + e1 + t0 + t1) / 4
    for a, b in ((e0, e1), (e1, t1), (t1, t0), (t0, e0)):
        if (a - b).length < 1e-6:
            continue
        m = (a + b) / 2
        oriented_grid(part, a + d, b + d, a, b, max(1, int((a - b).length / 1.0)), 1, m - cen)
    if streak is not None:
        o = n * 0.006
        streak.grid(e0 + o, e1 + o, t0 + o, t1 + o, nu, nv)


def roof_parts(B):
    ry = B.part("Roof_Y", mat("Metal_Corrugated_Y"))
    rx = B.part("Roof_X", mat("Metal_Corrugated_X"))
    sy = B.part("RoofRust_Y", streak_material("RustStreak_Y", (0.26, 0.10, 0.04), "Y", 0.5, 0.9))
    sx = B.part("RoofRust_X", streak_material("RustStreak_X", (0.26, 0.10, 0.04), "X", 0.5, 0.9))
    return ry, rx, sy, sx


def fascia(B, K, p0, p1, out, h=0.19, w=0.028, segs=None):
    """Fascia board hung under a roof edge p0-p1 (roof-top points), `out` = outward horizontal."""
    o = Vector(out).normalized()
    tr = trim(B, K)
    off = -o * 0.035 + Vector((0, 0, -ROOF_T - h / 2))
    tr.bar(Vector(p0) + off, Vector(p1) + off, w, h, segs=segs)
    return off


def gutter(B, p0, p1, out, z_top_off=-0.07):
    """Galvanised box gutter along a horizontal eave (roof-top points)."""
    o = Vector(out).normalized()
    g = B.part("Gutters", mat("Metal_Galvanized"))
    base = Vector((0, 0, z_top_off - ROOF_T))
    p0, p1 = Vector(p0) + base, Vector(p1) + base
    g.bar(p0 + o * 0.0 + Vector((0, 0, -0.06)), p1 + Vector((0, 0, -0.06)), 0.012, 0.12)
    g.bar(p0 + o * 0.12 + Vector((0, 0, -0.06)), p1 + o * 0.12 + Vector((0, 0, -0.06)), 0.012, 0.12)
    g.bar(p0 + o * 0.06 + Vector((0, 0, -0.118)), p1 + o * 0.06 + Vector((0, 0, -0.118)), 0.12, 0.012)
    return p0 + o * 0.06 + Vector((0, 0, -0.12)), p1 + o * 0.06 + Vector((0, 0, -0.12))


def downspout(B, top, wall_pt, z_bottom=0.05):
    g = B.part("Downspouts", mat("Metal_Galvanized"), deform=False)
    top, wall_pt = Vector(top), Vector(wall_pt)
    p1 = top + Vector((0, 0, -0.15))
    p2 = Vector((wall_pt.x, wall_pt.y, p1.z - 0.25))
    p3 = Vector((wall_pt.x, wall_pt.y, z_bottom + 0.3))
    d = (p2 - p1)
    d.z = 0
    d = d.normalized() if d.length > 1e-6 else Vector((0, 0, 0))
    p4 = p3 + d * 0.0 + Vector((0, 0, -0.22)) + (-d) * 0.25
    g.tube([top, p1, p2, p3, p4], 0.038, 8, caps=True)


def ridge_cap(B, p0, p1, w=0.26, segs=None, paint=None):
    if paint is not None:
        g = B.part("RidgeCap", mat("Metal_Painted"), paint)
    else:
        g = B.part("RidgeCap", mat("Metal_Corrugated_X"))
    up = Vector((0, 0, 0.012))
    g.bar(Vector(p0) + up, Vector(p1) + up, w, 0.014, segs=segs)


def roof_hip(B, K, x0, y0, x1, y1, ze, pitch, gutters=True, spouts=()):
    """Hip roof over rectangle (overhang included), ridge along X. ze = eave top height."""
    ry, rx, sy, sx = roof_parts(B)
    r = (y1 - y0) / 2
    yc = (y0 + y1) / 2
    zr = ze + r * pitch
    xa, xb = x0 + r, x1 - r
    slab(B, ry, sy, (x0, y1, ze), (x1, y1, ze), (xb, yc, zr), (xa, yc, zr), nv=4)
    slab(B, ry, sy, (x1, y0, ze), (x0, y0, ze), (xa, yc, zr), (xb, yc, zr), nv=4)
    slab(B, rx, sx, (x1, y1, ze), (x1, y0, ze), (xb, yc, zr), (xb, yc, zr), nv=4)
    slab(B, rx, sx, (x0, y0, ze), (x0, y1, ze), (xa, yc, zr), (xa, yc, zr), nv=4)
    ridge_cap(B, (xa, yc, zr), (xb, yc, zr))
    for (cx, cy, ex) in ((x0, y0, xa), (x1, y0, xb), (x1, y1, xb), (x0, y1, xa)):
        ridge_cap(B, (cx, cy, ze), (ex, yc, zr), w=0.22)
    for p0, p1, o in (((x0, y1, ze), (x1, y1, ze), (0, 1, 0)), ((x1, y0, ze), (x0, y0, ze), (0, -1, 0)),
                      ((x1, y1, ze), (x1, y0, ze), (1, 0, 0)), ((x0, y0, ze), (x0, y1, ze), (-1, 0, 0))):
        fascia(B, K, p0, p1, o)
        if gutters:
            gutter(B, p0, p1, o)
    soffit_z = ze - ROOF_T - 0.19
    tr = B.part("Ceiling", mat("Wood_Painted"), K["ceiling"])
    tr.grid((x0 + 0.03, y0 + 0.03, soffit_z), (x0 + 0.03, y1 - 0.03, soffit_z), (x1 - 0.03, y0 + 0.03, soffit_z),
            (x1 - 0.03, y1 - 0.03, soffit_z), 6, 12)
    for top, wp in spouts:
        downspout(B, top, wp)
    return zr, soffit_z


def gable_roof_planes(B, K, x0, x1, segments, streak=True, end_fascia=True, paint=None):
    """Generic roof along X built from a list of (y_a, z_a, y_b, z_b) planes (top-surface lines
    across Y). Rake fascia at x0/x1 ends. paint: colour -> painted roof with real corrugation."""
    if paint is not None:
        pp = B.part("Roof_Painted", mat("Metal_Painted"), paint)
    else:
        ry, rx, sy, sx = roof_parts(B)
    for (ya, za, yb, zb) in segments:
        if paint is not None:
            slab(B, pp, None, (x0, ya, za), (x1, ya, za), (x1, yb, zb), (x0, yb, zb), nv=3, corr=pp)
        else:
            slab(B, ry, sy if streak else None, (x0, ya, za), (x1, ya, za), (x1, yb, zb), (x0, yb, zb), nv=3)
        if end_fascia:
            for x, s in ((x0, -1), (x1, 1)):
                fascia(B, K, (x, ya, za), (x, yb, zb), (s, 0, 0), h=0.17, segs=2)


def shed_ceiling(B, K, x0, x1, ya, za, yb, zb, nu=8):
    """Sloped beadboard ceiling under a shed roof (top-surface line given)."""
    tr = B.part("Ceiling", mat("Wood_Painted"), K["ceiling"])
    d = -(ROOF_T + 0.17)
    oriented_grid(tr, (x0, ya, za + d), (x1, ya, za + d), (x0, yb, zb + d), (x1, yb, zb + d), nu, 3, (0, 0, -1))


def gable_end_wall(B, K, part, M, L, t, z_plate, z_mid_top, openings=()):
    """End wall (rectangle to plate height + gable triangle up to z_mid_top at the centre)."""
    def top(a):
        f = 1.0 - abs(a - L / 2) / (L / 2)
        return z_plate + (z_mid_top - z_plate) * f
    wall(part, M, L, z_plate, t, openings, top=top)


def gable_vent(B, K, M, a, b, w=0.7, h=0.45):
    tr = trim(B, K)
    tr.box((a - w / 2 - 0.07, b - h / 2 - 0.07, 0), (a + w / 2 + 0.07, b + h / 2 + 0.07, 0.025), M)
    P = M @ frame((a, b + h / 2, 0.0), (1, 0, 0), (0, -1, 0), (0, 0, 1))
    sh = B.part("Vents", mat("Wood_Painted"), K["trim"])
    dark = B.part("VentDark", interior_material("Attic", (0.05, 0.045, 0.04)))
    dark.grid((a - w / 2, b - h / 2, -0.02), (a + w / 2, b - h / 2, -0.02), (a - w / 2, b + h / 2, -0.02), (a + w / 2, b + h / 2, -0.02), 1, 1, M)
    _louvre_slats(sh, P, -w / 2, w / 2, 0.0, h, 0.06, -0.01, 0.02, 45)


def rafter_tails(B, K, x0, x1, y_beam, y_eave, z_top_beam, z_top_eave, spacing=0.6):
    tr = B.part("Rafters", mat("Wood_Painted"), K["ceiling"])
    n = int((x1 - x0) / spacing)
    for k in range(n + 1):
        x = x0 + 0.06 + (x1 - x0 - 0.12) * k / n
        d = -(ROOF_T + 0.075)
        tr.bar((x, y_beam, z_top_beam + d), (x, y_eave - 0.04, z_top_eave + d), 0.045, 0.14, segs=1)


# ============================================================================ substructure

def piles(B, K, pts, z_top, kind="round", size=0.34, color=None):
    """Concrete piles / CBS columns from the ground to z_top, with base stain decal."""
    if kind == "cbs":
        pp = B.part("Piles", mat("Stucco_Painted"), color or (0.8, 0.79, 0.74), deform=False, auto=None)
    else:
        pp = B.part("Piles", mat("Concrete_Old"), deform=False, auto=None)
    st = B.part("PileStain", streak_material("GroundStain", (0.10, 0.085, 0.06), "Z", 0.45, 0.7, top_fade=True),
                deform=False, auto=None)
    rng = B.rng
    for (x, y) in pts:
        jx, jy = rng.uniform(-0.03, 0.03), rng.uniform(-0.03, 0.03)
        if kind == "round":
            pp.cyl((x, y, -0.15), (x + jx, y + jy, z_top), size / 2, size / 2 * 0.97, n=12, smooth=True)
            st.cyl((x, y, 0.0), (x + jx * 0.9 / z_top, y + jy * 0.9 / z_top, 0.9), size / 2 + 0.006, size / 2 + 0.005,
                   n=12, caps=False, smooth=True)
            # cast-in footing collar
            pp.cyl((x, y, -0.1), (x, y, 0.08), size / 2 + 0.12, size / 2 + 0.09, n=12)
        else:
            s = size / 2
            co = [(x - s, y - s, -0.15), (x + s, y - s, -0.15), (x + s, y + s, -0.15), (x - s, y + s, -0.15),
                  (x - s + jx, y - s + jy, z_top), (x + s + jx, y - s + jy, z_top),
                  (x + s + jx, y + s + jy, z_top), (x - s + jx, y + s + jy, z_top)]
            pp.hexa(co)
            s2 = s + 0.006
            f = 0.9 / z_top
            co = [(x - s2, y - s2, 0), (x + s2, y - s2, 0), (x + s2, y + s2, 0), (x - s2, y + s2, 0),
                  (x - s2 + jx * f, y - s2 + jy * f, 0.9), (x + s2 + jx * f, y - s2 + jy * f, 0.9),
                  (x + s2 + jx * f, y + s2 + jy * f, 0.9), (x - s2 + jx * f, y + s2 + jy * f, 0.9)]
            st.hexa(co, skip=(0, 1))
            if kind == "cbs":   # cap course
                pp.box((x - s - 0.03 + jx, y - s - 0.03 + jy, z_top - 0.2), (x + s + 0.03 + jx, y + s + 0.03 + jy, z_top))


def floor_frame(B, K, rects, zf, girder_rows, joist_axis="Y", rim_color=None):
    """Girders on the pile rows, joists, subfloor and rim band. rects: list of (x0,y0,x1,y1)."""
    fr = B.part("Framing", mat("Wood_Dock_Y"), deform=False)
    gz0, gz1 = zf - 0.62, zf - 0.32
    for (y, xa, xb) in girder_rows:
        fr.box((xa, y - 0.1, gz0), (xb, y + 0.1, gz1))
    jp = B.part("Joists", mat("Wood_Dock_Y"), deform=False, auto=None)
    sub = B.part("Subfloor", mat("Wood_Dock_Y"), deform=False)
    for (x0, y0, x1, y1) in rects:
        n = int((x1 - x0) / 0.61)
        for k in range(n + 1):
            x = x0 + 0.05 + (x1 - x0 - 0.1) * k / max(n, 1)
            jp.box((x - 0.025, y0 + 0.04, zf - 0.32), (x + 0.025, y1 - 0.04, zf - 0.07), div=(1, 1, 1))
        oriented_grid(sub, (x0, y0, zf - 0.07), (x1, y0, zf - 0.07), (x0, y1, zf - 0.07), (x1, y1, zf - 0.07),
                      max(1, int(x1 - x0)), max(1, int(y1 - y0)), (0, 0, -1))
    rim = B.part("Rim", mat("Wood_Painted"), rim_color or K["trim"], deform=False)
    return rim


def rim_band(rim, x0, y0, x1, y1, zf, sides="fblr"):
    z0, z1 = zf - 0.34, zf - 0.02
    p = 0.04
    if "f" in sides: rim.box((x0 - p, y1, z0), (x1 + p, y1 + p, z1))
    if "b" in sides: rim.box((x0 - p, y0 - p, z0), (x1 + p, y0, z1))
    if "r" in sides: rim.box((x1, y0, z0), (x1 + p, y1, z1))
    if "l" in sides: rim.box((x0 - p, y0, z0), (x0, y1, z1))


def deck_floor(B, x0, y0, x1, y1, zf, axis="Y"):
    d = B.part("Deck_" + axis, mat("Wood_Dock_Y" if axis == "Y" else "Wood_Dock"), deform=False)
    d.box((x0, y0, zf - 0.07), (x1, y1, zf))


# ============================================================================ porch

def post(B, K, x, y, z0, z1, s=0.14):
    tr = trim(B, K)
    tr.box((x - s / 2, y - s / 2, z0), (x + s / 2, y + s / 2, z1), div=(1, 1, 2))
    tr.box((x - s / 2 - 0.025, y - s / 2 - 0.025, z0), (x + s / 2 + 0.025, y + s / 2 + 0.025, z0 + 0.16), div=(1, 1, 1))
    tr.box((x - s / 2 - 0.02, y - s / 2 - 0.02, z1 - 0.1), (x + s / 2 + 0.02, y + s / 2 + 0.02, z1), div=(1, 1, 1))


def railing(B, K, p0, p1, zf, h=0.95, spacing=0.115, skip_from=None):
    """Top rail, bottom rail and square balusters between two post centres (horizontal run)."""
    tr = B.part("Railing", mat("Wood_Painted"), K["trim"])
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    d.z = 0
    L = d.length
    if L < 0.2:
        return
    u = d / L
    a, b = p0 + u * 0.07, p1 - u * 0.07
    a.z = b.z = zf
    tr.bar(a + Vector((0, 0, h - 0.02)), b + Vector((0, 0, h - 0.02)), 0.14, 0.04)
    tr.bar(a + Vector((0, 0, h - 0.08)), b + Vector((0, 0, h - 0.08)), 0.06, 0.07)
    tr.bar(a + Vector((0, 0, 0.12)), b + Vector((0, 0, 0.12)), 0.06, 0.08)
    n = int((L - 0.14) / spacing)
    rng = B.rng
    for k in range(n):
        if rng.random() < 0.012:
            continue   # one missing baluster here and there
        q = a + (b - a) * ((k + 0.5) / n)
        tilt = Vector((rng.uniform(-0.006, 0.006), rng.uniform(-0.006, 0.006), 0))
        tr.bar(q + Vector((0, 0, 0.16)), q + Vector((0, 0, h - 0.115)) + tilt, 0.038, 0.038, segs=1)


def ceiling_fan(B, x, y, zc, rot=0.0):
    hw = B.part("Fans", mat("Metal_Painted"), (0.8, 0.78, 0.72))
    bl = B.part("FanBlades", mat("Wood_Painted"), (0.25, 0.16, 0.09))
    hw.cyl((x, y, zc), (x, y, zc - 0.3), 0.012, n=6)
    hw.cyl((x, y, zc - 0.3), (x, y, zc - 0.44), 0.11, 0.09, n=12, smooth=True)
    hw.cyl((x, y, zc - 0.44), (x, y, zc - 0.5), 0.07, 0.04, n=10, smooth=True)
    for k in range(5):
        ang = math.radians(rot + 72 * k)
        c, s = math.cos(ang), math.sin(ang)
        p0 = Vector((x + c * 0.12, y + s * 0.12, zc - 0.38))
        p1 = Vector((x + c * 0.68, y + s * 0.68, zc - 0.38))
        bl.bar(p0, p1, 0.13, 0.008, segs=1, roll=math.radians(10))


# ============================================================================ stairs

def stair(B, K, top, direction, n_risers, width=1.0, rise=RISE, going=GOING, rails=True, deck_axis=None):
    """Open-riser exterior stair. `top` = centre of the top nosing at floor level; it descends
    along `direction` (horizontal unit vector) with n_risers risers to z = top.z - n*rise."""
    top = Vector(top)
    u = Vector((direction[0], direction[1], 0)).normalized()
    s = Vector((-u.y, u.x, 0))
    z_bot = top.z - n_risers * rise
    axis = deck_axis or ("Y" if abs(u.x) > abs(u.y) else "X")
    tread = B.part("Treads_" + axis, mat("Wood_Dock_Y" if axis == "Y" else "Wood_Dock"), deform=False, auto=None)
    fr = B.part("StairFrame", mat("Wood_Dock_Y"), deform=False, auto=None)
    tr = B.part("StairRail", mat("Wood_Painted"), K["trim"], deform=False, auto=None)
    hw = width / 2
    for k in range(1, n_risers):
        z = top.z - k * rise
        a = top + u * ((k - 1) * going - 0.03)
        b = top + u * (k * going + 0.0)
        c = (a + b) / 2
        c.z = z - 0.02
        tread.obox(c, u, s, Vector((0, 0, 1)), (going + 0.03) / 2, hw, 0.02)
    run = (n_risers - 1) * going
    slope = rise / going
    cosA = 1 / math.sqrt(1 + slope * slope)
    for side in (-1, 1):
        off = s * (side * (hw + 0.03))
        p_top = top + off + Vector((0, 0, -0.04 - 0.14 / cosA))
        p_bot = top + off + u * (run + 0.25) + Vector((0, 0, 0))
        p_bot.z = top.z - slope * (run + 0.25) - 0.04 - 0.14 / cosA
        fr.bar(p_top, p_bot, 0.05, 0.28, segs=1)
    if rails:
        for side in (-1, 1):
            off = s * (side * (hw + 0.09))
            # posts: bottom and middle (top post = porch post / rim)
            for f in (1.0, 0.5):
                d = run * f + (0.1 if f == 1.0 else 0)
                base = top + off + u * d
                zb = top.z - slope * d - 0.3
                zb = max(zb, z_bot - 0.1)
                tr.box((base.x - 0.045, base.y - 0.045, zb), (base.x + 0.045, base.y + 0.045, top.z - slope * d + 1.05), div=(1, 1, 1))
            r0 = top + off + Vector((0, 0, 0.92))
            r1 = top + off + u * (run + 0.1) + Vector((0, 0, 0))
            r1.z = top.z - slope * (run + 0.1) + 0.92
            tr.bar(r0, r1, 0.07, 0.045, segs=1)
            tr.bar(r0 + Vector((0, 0, -0.75)), r1 + Vector((0, 0, -0.75)), 0.04, 0.06, segs=1)
            nb = int(run / 0.14)
            for k in range(1, nb):
                d = run * k / nb
                q = top + off + u * d
                zq = top.z - slope * d
                tr.box((q.x - 0.016, q.y - 0.016, zq + 0.17), (q.x + 0.016, q.y + 0.016, zq + 0.9), div=(1, 1, 1))
    return top + u * run


# ============================================================================ clutter

def sawhorse(B, x, y, ang, z=0.0, L=1.0, h=0.75):
    p = B.part("Sawhorses", mat("Wood_Dock"), deform=False, auto=None)
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    ux, uy = c, s
    vx, vy = -s, c
    p.bar((x - ux * L / 2, y - uy * L / 2, z + h - 0.045), (x + ux * L / 2, y + uy * L / 2, z + h - 0.045), 0.09, 0.09, segs=1)
    for e in (-0.4, 0.4):
        for sp in (-1, 1):
            top = (x + ux * e * L, y + uy * e * L, z + h - 0.09)
            bot = (x + ux * e * L * 1.1 + vx * sp * 0.3, y + uy * e * L * 1.1 + vy * sp * 0.3, z)
            p.bar(top, bot, 0.04, 0.09, segs=1)


def kayak(B, key, color, cx, cy, cz, ang, L=3.9, Wd=0.72, H=0.32, flip=False):
    p = B.part(key, mat("Plastic_Tint"), color, deform=False, auto=None)
    secs = []
    n = 12
    ns = 10
    ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    for i in range(ns + 1):
        t = i / ns
        x = (t - 0.5) * L
        f = math.sin(math.pi * t) ** 0.65
        hw = max(0.012, Wd / 2 * f)
        hh = max(0.02, H * (0.55 + 0.45 * f))
        zoff = 0.06 * (2 * t - 1) ** 2   # rocker
        ring = []
        for k in range(n):
            a = 2 * math.pi * k / n
            yy = hw * math.cos(a)
            zz = (hh * 0.55 * math.sin(a)) if math.sin(a) > 0 else (hh * 0.5 * math.sin(a))
            zz += zoff
            if flip:
                zz = -zz
            ring.append((cx + ca * x - sa * yy, cy + sa * x + ca * yy, cz + zz))
        secs.append(ring)
    p.loft(secs)
    # cockpit rim (dark)
    if not flip:
        ck = B.part("KayakCockpits", mat("Plastic_Tint"), (0.03, 0.03, 0.03), deform=False, auto=None)
        ring = []
        for k in range(12):
            a = 2 * math.pi * k / 12
            x, yy = 0.42 * math.cos(a), 0.22 * math.sin(a)
            ring.append(Vector((cx + ca * x - sa * yy, cy + sa * x + ca * yy, cz + H * 0.55 + 0.01)))
        ck.tube(ring + [ring[0]], 0.02, 5)


def crab_trap(B, x, y, z, ang, w=0.62, d=0.62, h=0.42):
    p = B.part("CrabTraps", mat("Wood_Dock"), deform=False, auto=None)
    cb = B.part("TrapBallast", mat("Concrete_Old"), deform=False, auto=None)
    M = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(ang), 4, "Z")
    hx, hy = w / 2, d / 2
    cb.box((-hx + 0.03, -hy + 0.03, 0), (hx - 0.03, hy - 0.03, 0.05), M, div=(1, 1, 1))
    for sx in (-1, 1):
        for sy in (-1, 1):
            p.box((sx * hx - (0.04 if sx > 0 else 0), sy * hy - (0.04 if sy > 0 else 0), 0),
                  (sx * hx + (0 if sx > 0 else 0.04), sy * hy + (0 if sy > 0 else 0.04), h), M, div=(1, 1, 1))
    for k in range(3):
        zc = 0.07 + k * (h - 0.12) / 2
        for sy in (-1, 1):
            p.box((-hx, sy * hy - 0.012, zc), (hx, sy * hy + 0.012, zc + 0.05), M, div=(1, 1, 1))
        for sx in (-1, 1):
            p.box((sx * hx - 0.012, -hy, zc), (sx * hx + 0.012, hy, zc + 0.05), M, div=(1, 1, 1))
    for k in range(4):
        yc = -hy + 0.06 + k * (d - 0.12) / 3
        p.box((-hx, yc - 0.03, h - 0.02), (hx, yc + 0.03, h), M, div=(1, 1, 1))


def buoy(B, key, color, x, y, z, ang=0.0):
    p = B.part(key, mat("Plastic_Tint"), color, deform=False, auto=None)
    p.cyl((x, y, z), (x, y, z + 0.28), 0.075, 0.08, n=10, smooth=True)
    p.cyl((x, y, z + 0.28), (x, y, z + 0.32), 0.08, 0.04, n=10, smooth=True)
    g = B.part("BuoyStick", mat("Wood_Dock"), deform=False, auto=None)
    g.cyl((x, y, z - 0.25), (x, y, z + 0.75), 0.012, n=5)


def trash_can(B, key, color, x, y, ang=0.0):
    p = B.part(key, mat("Plastic_Tint"), color, deform=False, auto=None)
    p.cyl((x, y, 0.0), (x, y, 0.95), 0.25, 0.29, n=14, smooth=True)
    p.cyl((x, y, 0.95), (x, y, 1.0), 0.31, 0.3, n=14, smooth=True)
    p.cyl((x, y, 1.0), (x, y, 1.04), 0.08, 0.06, n=8)


def hose_reel(B, x, y, z, ang):
    p = B.part("Hose", mat("Plastic_Tint"), (0.08, 0.32, 0.1), deform=False, auto=None)
    ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    pts = []
    turns, n = 6, 6 * 14
    for i in range(n + 1):
        a = 2 * math.pi * turns * i / n
        r = 0.2 + 0.012 * math.sin(i * 0.7)
        lx, lz = r * math.cos(a), r * math.sin(a)
        ly = 0.015 * (i / n) * turns
        pts.append((x + ca * lx - sa * ly, y + sa * lx + ca * ly, z + lz))
    # tail hanging to the ground and snaking away
    last = Vector(pts[-1])
    tail = [last + Vector((0.05, 0.02, -0.2)), Vector((last.x + 0.1, last.y + 0.05, 0.03)),
            Vector((last.x + 0.6, last.y + 0.4, 0.02)), Vector((last.x + 1.1, last.y + 0.2, 0.02)),
            Vector((last.x + 1.4, last.y + 0.7, 0.02))]
    p.tube(pts + [tuple(t) for t in tail], 0.012, 5)
    hw = B.part("Hardware_Ground", mat("Metal_Galvanized"), deform=False, auto=None)
    hw.cyl((x - sa * 0.06, y + ca * 0.06, z), (x + sa * 0.14, y - ca * 0.14, z), 0.03, n=6)


def wash_line(B, p0, p1, cloths):
    """Line with sag between two points + hanging cloths [(t, width, drop, color)]."""
    r = B.part("WashLine", mat("Rope"), deform=False, auto=None)
    p0, p1 = Vector(p0), Vector(p1)
    pts = []
    for i in range(13):
        t = i / 12
        q = p0.lerp(p1, t)
        q.z -= 0.18 * 4 * t * (1 - t)
        pts.append(q)
    r.tube(pts, 0.005, 4)
    d = (p1 - p0)
    d.z = 0
    u = d.normalized()
    for k, (t, w, drop, col) in enumerate(cloths):
        c = B.part("Laundry_%d" % k, mat("Plastic_Tint"), col, deform=False, auto=None)
        q = p0.lerp(p1, t)
        q.z -= 0.18 * 4 * t * (1 - t)
        a = q - u * w / 2
        b = q + u * w / 2
        nn = Vector((-u.y, u.x, 0))
        rows = []
        for j in range(3):
            f = j / 2
            sway = nn * (0.04 * f * (1 if k % 2 else -1))
            rows.append((a + Vector((0, 0, -drop * f)) + sway, b + Vector((0, 0, -drop * f)) + sway))
        for j in range(2):
            c.poly([rows[j][0], rows[j][1], rows[j + 1][1], rows[j + 1][0]])
            c.poly([rows[j][0], rows[j + 1][0], rows[j + 1][1], rows[j][1]])


def skiff_on_trailer(B, cx, cy, ang):
    """16 ft flats skiff on a galvanised trailer (low poly)."""
    M = Matrix.Translation((cx, cy, 0)) @ Matrix.Rotation(math.radians(ang), 4, "Z")
    tr = B.part("Trailer", mat("Metal_Galvanized"), deform=False, auto=None)
    rb = B.part("Tyres", mat("Rubber"), deform=False, auto=None)
    hl = B.part("SkiffHull", mat("Fiberglass_White"), deform=False, auto=None, smooth=True)
    L = 4.9
    for s in (-1, 1):
        tr.box((-2.3, s * 0.55 - 0.04, 0.42), (2.0, s * 0.55 + 0.04, 0.5), M)
        tr.box((-2.3, s * 0.42 - 0.04, 0.5), (1.6, s * 0.42 + 0.04, 0.56), M)   # bunks
        rb.cyl(M @ Vector((-0.2, s * 0.78, 0.33)), M @ Vector((-0.2, s * 0.98, 0.33)), 0.33, n=14, smooth=True)
        tr.cyl(M @ Vector((-0.2, s * 0.77, 0.33)), M @ Vector((-0.2, s * 0.99, 0.33)), 0.18, n=10)
        tr.box((-0.75, s * 0.72, 0.62), (0.35, s * 0.98, 0.65), M)   # fender
    tr.box((-0.25, -0.75, 0.3), (-0.15, 0.75, 0.38), M)
    tr.bar(M @ Vector((2.0, -0.55, 0.46)), M @ Vector((3.2, 0, 0.46)), 0.08, 0.08, segs=1)
    tr.bar(M @ Vector((2.0, 0.55, 0.46)), M @ Vector((3.2, 0, 0.46)), 0.08, 0.08, segs=1)
    tr.cyl(M @ Vector((2.9, 0, 0.5)), M @ Vector((2.9, 0, 0.05)), 0.03, n=6)
    rb.cyl(M @ Vector((2.9, -0.04, 0.07)), M @ Vector((2.9, 0.04, 0.07)), 0.07, n=8)
    tr.box((1.75, -0.04, 0.5), (1.85, 0.04, 1.05), M)   # winch post
    # hull loft along x
    secs = []
    for i in range(11):
        t = i / 10
        x = -2.4 + t * L
        bow = max(0.0, (t - 0.72) / 0.28)
        hw = 0.95 * (1 - bow ** 1.8 * 0.92)
        dz = 0.2 * bow ** 1.5   # bow rises
        keel = 0.56 + dz * 0.7
        chine_z = keel + 0.12
        gun = 1.08 + dz * 0.5
        pts = [(x, 0, keel), (x, hw * 0.75, chine_z), (x, hw, chine_z + 0.05), (x, hw * 1.02, gun),
               (x, hw * 0.9, gun + 0.02), (x, -hw * 0.9, gun + 0.02), (x, -hw * 1.02, gun), (x, -hw, chine_z + 0.05),
               (x, -hw * 0.75, chine_z)]
        secs.append([M @ Vector(p) for p in pts])
    hl.loft(secs)
    gr = B.part("SkiffDeck", mat("Plastic_Tint"), (0.75, 0.74, 0.68), deform=False, auto=None)
    gr.box((-1.2, -0.25, 1.09), (-0.6, 0.25, 1.85), M, div=(1, 1, 1))   # console
    gr.box((-1.0, -0.22, 1.09), (-0.75, 0.22, 1.5), M, div=(1, 1, 1))
    mo = B.part("Outboard", mat("Metal_Painted"), (0.05, 0.05, 0.055), deform=False, auto=None)
    mo.box((-2.75, -0.2, 1.1), (-2.3, 0.2, 1.62), M, div=(1, 1, 1))
    mo.box((-2.62, -0.07, 0.45), (-2.45, 0.07, 1.1), M, div=(1, 1, 1))
    mo.box((-2.7, -0.08, 0.4), (-2.4, 0.08, 0.5), M, div=(1, 1, 1))


def satellite_dish(B, base, ang, r=0.42):
    p = B.part("Dish", mat("Metal_Painted"), (0.78, 0.78, 0.75))
    base = Vector(base)
    a = math.radians(ang)
    fwd = Vector((math.cos(a), math.sin(a), 0.55)).normalized()
    c = base + Vector((0, 0, 0.7))
    p.cyl(base, c, 0.025, n=6)
    x = fwd.cross(Vector((0, 0, 1))).normalized()
    y = x.cross(fwd)
    rings = []
    for i in range(1, 5):
        rr = r * i / 4
        dep = 0.12 * (i / 4) ** 2
        rings.append([c + fwd * (0.08 - 0.0 + dep) + (x * math.cos(2 * math.pi * k / 16) + y * math.sin(2 * math.pi * k / 16)) * rr
                      for k in range(16)])
    bm = p.bm
    vr = [[bm.verts.new(q) for q in ring] for ring in rings]
    cen = bm.verts.new(c + fwd * 0.08)
    for k in range(16):
        k2 = (k + 1) % 16
        bm.faces.new((cen, vr[0][k], vr[0][k2]))
    for i in range(3):
        for k in range(16):
            k2 = (k + 1) % 16
            bm.faces.new((vr[i][k], vr[i + 1][k], vr[i + 1][k2], vr[i][k2]))
    lnb = c + fwd * 0.55
    p.bar(c + fwd * 0.05 - y * r * 0.9, lnb, 0.02, 0.02, segs=1)
    p.box(tuple(lnb - Vector((0.04, 0.04, 0.04))), tuple(lnb + Vector((0.04, 0.04, 0.04))), div=(1, 1, 1))


def water_tank(B, cx, cy, z0, r=0.55, h=1.3):
    st = B.part("TankStand", mat("Wood_Dock"))
    for sx in (-1, 1):
        for sy in (-1, 1):
            st.box((cx + sx * 0.5 - 0.05, cy + sy * 0.5 - 0.05, z0 - 0.2), (cx + sx * 0.5 + 0.05, cy + sy * 0.5 + 0.05, z0 + 0.3), div=(1, 1, 1))
    st.box((cx - 0.62, cy - 0.62, z0 + 0.3), (cx + 0.62, cy + 0.62, z0 + 0.38), div=(1, 1, 1))
    tk = B.part("Tank", mat("Plastic_Tint"), (0.03, 0.035, 0.03), smooth=True)
    tk.cyl((cx, cy, z0 + 0.38), (cx, cy, z0 + 0.38 + h), r, n=18, smooth=True)
    tk.cyl((cx, cy, z0 + 0.38 + h), (cx, cy, z0 + 0.5 + h), r, 0.16, n=18, smooth=True)
    tk.cyl((cx, cy, z0 + 0.5 + h), (cx, cy, z0 + 0.56 + h), 0.16, n=10)
    pg = B.part("Pipes", mat("Plastic_Tint"), (0.85, 0.85, 0.82))
    pg.tube([(cx + r, cy, z0 + 0.5), (cx + r + 0.15, cy, z0 + 0.5), (cx + r + 0.15, cy, z0 - 0.4)], 0.025, 6)


def chair(B, key, color, x, y, z, ang):
    p = B.part(key, mat("Plastic_Tint"), color, deform=False, auto=None)
    M = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(ang), 4, "Z")
    p.box((-0.3, -0.3, 0.38), (0.3, 0.25, 0.43), M, div=(1, 1, 1))
    p.hexa([M @ Vector(v) for v in ((-0.3, -0.32, 0.43), (0.3, -0.32, 0.43), (0.3, -0.27, 0.43), (-0.3, -0.27, 0.43),
                                    (-0.3, -0.48, 1.0), (0.3, -0.48, 1.0), (0.3, -0.43, 1.0), (-0.3, -0.43, 1.0))])
    for sx in (-1, 1):
        p.box((sx * 0.3 - 0.03, -0.3, 0.6), (sx * 0.3 + 0.03, 0.3, 0.64), M, div=(1, 1, 1))
        for sy in (-0.28, 0.22):
            p.box((sx * 0.27 - 0.025, sy - 0.025, 0), (sx * 0.27 + 0.025, sy + 0.025, 0.62), M, div=(1, 1, 1))


def meter_mast(B, x, y, face, z_top):
    """Electric meter box on a pile + conduit up to a service mast with a weatherhead.
    face = outward horizontal unit vector of the pile face it is mounted on."""
    f = Vector((face[0], face[1], 0)).normalized()
    s = Vector((-f.y, f.x, 0))
    p = Vector((x, y, 0)) + f * 0.2
    gb = B.part("Meter", mat("Metal_Galvanized"), deform=False, auto=None)
    c = p + Vector((0, 0, 1.5)) + f * 0.08
    gb.obox(c, s, f, Vector((0, 0, 1)), 0.17, 0.08, 0.22)
    gb.cyl(c + f * 0.09, c + f * 0.13, 0.07, n=10)
    gb.obox(c + Vector((0, 0, -0.55)), s, f, Vector((0, 0, 1)), 0.2, 0.07, 0.25)   # disconnect box
    gb.cyl(p + Vector((0, 0, 1.73)) + f * 0.05, p + Vector((0, 0, z_top)) + f * 0.05, 0.03, n=6)
    gb.cyl(p + Vector((0, 0, 0.15)) + f * 0.05, p + Vector((0, 0, 1.0)) + f * 0.05, 0.025, n=6)
    gb.cyl(p + Vector((0, 0, z_top)) + f * 0.05, p + Vector((0, 0, z_top)) + f * 0.05 + Vector((0, 0, 0.12)) + s * 0.12, 0.05, n=8)


def lattice_panel(B, K, p0, p1, z0, z1, pitch=0.11):
    """Diagonal lattice skirt panel between two points (vertical plane), framed."""
    lp = B.part("Lattice", mat("Wood_Painted"), K["trim"], deform=False, auto=None)
    p0, p1 = Vector((p0[0], p0[1], 0)), Vector((p1[0], p1[1], 0))
    u = (p1 - p0)
    L = u.length
    u.normalize()
    n = Vector((-u.y, u.x, 0))
    H = z1 - z0
    lp.bar(p0 + Vector((0, 0, z0 + 0.04)), p1 + Vector((0, 0, z0 + 0.04)), 0.03, 0.08, segs=1)
    lp.bar(p0 + Vector((0, 0, z1 - 0.04)), p1 + Vector((0, 0, z1 - 0.04)), 0.03, 0.08, segs=1)
    # strips at +45 and -45 degrees, clipped to the rectangle
    for sgn, off in ((1, 0.0), (-1, 0.008)):
        k = -int(H / pitch) - 1
        while k * pitch < L + H:
            a0 = k * pitch
            # line: a = a0 + sgn * h   (h in [0, H]); clip a in [0, L]
            pts = []
            for h in (0.0, H):
                pts.append((a0 + (h if sgn > 0 else H - h), h))
            (aA, hA), (aB, hB) = pts
            # clip parametric segment to 0 <= a <= L
            def lerp(t):
                return aA + (aB - aA) * t, hA + (hB - hA) * t
            t0, t1 = 0.0, 1.0
            if abs(aB - aA) > 1e-9:
                ta, tb = (0 - aA) / (aB - aA), (L - aA) / (aB - aA)
                t0, t1 = max(t0, min(ta, tb)), min(t1, max(ta, tb))
            if t1 > t0 + 0.02:
                (qa, ha), (qb, hb) = lerp(t0), lerp(t1)
                A = p0 + u * qa + Vector((0, 0, z0 + ha)) + n * off
                Bp = p0 + u * qb + Vector((0, 0, z0 + hb)) + n * off
                lp.bar(A, Bp, 0.035, 0.008, up=n, segs=1)
            k += 1


def storage_shelf_clutter(B, x, y, ang):
    """A few boxes/buckets/cooler against a pile."""
    rng = B.rng
    M = Matrix.Translation((x, y, 0)) @ Matrix.Rotation(math.radians(ang), 4, "Z")
    cool = B.part("Cooler", mat("Plastic_Tint"), (0.75, 0.74, 0.7), deform=False, auto=None)
    cool.box((0, 0, 0), (0.75, 0.45, 0.45), M, div=(1, 1, 1))
    cool.box((-0.01, -0.01, 0.45), (0.76, 0.46, 0.5), M, div=(1, 1, 1))
    bk = B.part("Buckets", mat("Plastic_Tint"), (0.85, 0.85, 0.82), deform=False, auto=None)
    for k in range(2):
        c = M @ Vector((1.0 + k * 0.38, 0.2, 0))
        bk.cyl(c, c + Vector((0, 0, 0.37)), 0.13, 0.15, n=10, smooth=True)
