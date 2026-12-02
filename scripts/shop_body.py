"""Heron's Bait & Tackle: building shell (walls, siding, trim, openings, roofs, porch, deck, interior).
Called from build_shop.py. Coordinates: asset space, z=0 ground, front (+Y) = water side."""
import math

from mathutils import Matrix, Vector

import shop_lib as L
from shop_lib import part

CW = 0.09      # casing width
CB = 0.10      # corner board width
WALL_T = 0.14  # stud wall thickness (interior face at w = -WALL_T)


# ============================================================================ materials

def materials(C):
    M = {}
    M["paint"] = L.mat("Wood_Painted", (0.6, 0.6, 0.6), 0.6)
    M["paint_v"] = L.vertical_grain(M["paint"], "M_Shop_Wood_Painted_VGrain")   # vertical trim + posts
    M["dock"] = L.mat("Wood_Dock", (0.40, 0.37, 0.33), 0.8)
    M["dockY"] = L.mat("Wood_Dock_Y", (0.40, 0.37, 0.33), 0.8)
    M["dock_bleach"] = L.derived(M["dock"], "M_Shop_Wood_Bleached", (1.0, 0.98, 0.95), sat=0.55, bright=1.35)
    M["dock_new"] = L.derived(M["dock"], "M_Shop_Wood_Replaced", (1.25, 0.98, 0.70), sat=1.0, bright=1.15)
    M["dockY_bleach"] = L.derived(M["dockY"], "M_Shop_WoodY_Bleached", (1.0, 0.98, 0.95), sat=0.55, bright=1.35)
    M["dockY_new"] = L.derived(M["dockY"], "M_Shop_WoodY_Replaced", (1.25, 0.98, 0.70), sat=1.0, bright=1.15)
    M["bare"] = L.derived(M["dock"], "M_Shop_Wood_Bare", (1.0, 0.97, 0.92), sat=0.4, bright=2.1)
    M["corr"] = L.mat("Metal_Corrugated", (0.55, 0.56, 0.57), 0.45, 1.0)
    M["galv"] = L.mat("Metal_Galvanized", (0.60, 0.61, 0.62), 0.35, 1.0)
    M["rust"] = L.mat("Metal_Rust", (0.30, 0.13, 0.05), 0.85)
    M["mpaint"] = L.mat("Metal_Painted", (0.5, 0.5, 0.5), 0.45)
    M["plastic"] = L.mat("Plastic_Tint", (0.5, 0.5, 0.5), 0.3)
    M["glass"] = L.mat("Glass_Window", (0.85, 0.88, 0.88), 0.03)
    M["rope"] = L.mat("Rope", (0.55, 0.48, 0.36), 0.9)
    M["rubber"] = L.mat("Rubber", (0.03, 0.03, 0.03), 0.8)
    M["concrete"] = L.mat("Concrete_New", (0.55, 0.54, 0.50), 0.85)
    M["stucco"] = L.mat("Stucco_Painted", (0.8, 0.8, 0.78), 0.9)
    # placeholders: make glass actually transmissive so the interior reads even before the library lands
    if M["glass"].get("placeholder"):
        b = L.common._principled(M["glass"])
        b.inputs["Transmission Weight"].default_value = 1.0
        b.inputs["IOR"].default_value = 1.5

    def screen(b):
        b.bsdf.inputs["Base Color"].default_value = (0.02, 0.022, 0.022, 1)
        b.bsdf.inputs["Metallic"].default_value = 0.6
        b.bsdf.inputs["Roughness"].default_value = 0.55
        n = b.noise(b.coord("Object"), 900.0, 1.0, 0.5)
        b.val(b.bsdf.inputs["Alpha"], b.maprange(n, 0.3, 0.7, 0.2, 0.32))
    M["screen"] = L.own_material("M_Shop_Screen", screen)

    def ruststreak(b):
        uv = b.sepxyz(b.coord("UV"))
        across = b.math("SUBTRACT", 1.0, b.math("ABSOLUTE", b.math("SUBTRACT", b.math("MULTIPLY", uv[0], 2.0), 1.0)))
        along = b.math("POWER", b.math("SUBTRACT", 1.0, uv[1], clamp=True), 1.6)
        n = b.noise(b.coord("Object"), 35.0, 6.0, 0.7)
        a = b.math("MULTIPLY", b.math("MULTIPLY", b.math("POWER", across, 0.8), along), b.maprange(n, 0.25, 0.7, 0.2, 1.0))
        b.val(b.bsdf.inputs["Alpha"], b.math("MULTIPLY", a, 0.9, clamp=True))
        col = b.mixc(b.maprange(n, 0.3, 0.7), (0.16, 0.055, 0.02), (0.36, 0.14, 0.05))
        b.val(b.bsdf.inputs["Base Color"], col)
        b.bsdf.inputs["Roughness"].default_value = 0.9
    M["streak"] = L.own_material("M_Shop_RustStreak", ruststreak)

    def dirt(b):
        uv = b.sepxyz(b.coord("UV"))
        n1 = b.noise(b.coord("Object"), 7.0, 6.0, 0.65)
        n2 = b.noise(b.coord("Object"), 60.0, 3.0, 0.5)
        h = b.math("SUBTRACT", 1.0, uv[1], clamp=True)
        a = b.math("MULTIPLY", b.math("POWER", h, 1.8), b.maprange(n1, 0.3, 0.7, 0.35, 1.0))
        a = b.math("MULTIPLY", a, b.maprange(n2, 0.2, 0.8, 0.6, 1.0))
        b.val(b.bsdf.inputs["Alpha"], b.math("MULTIPLY", a, 0.85, clamp=True))
        b.val(b.bsdf.inputs["Base Color"], b.mixc(n2, (0.20, 0.17, 0.13), (0.34, 0.30, 0.24)))
        b.bsdf.inputs["Roughness"].default_value = 0.95
    M["dirt"] = L.own_material("M_Shop_DirtSplash", dirt)

    def wallpaint(b):  # big faded hand-painted letters on siding (tint via obj.color)
        n1 = b.noise(b.coord("Object"), 2.2, 5.0, 0.6)
        n2 = b.noise(b.coord("Object"), 38.0, 4.0, 0.6)
        cov = b.math("MULTIPLY", b.maprange(n1, 0.28, 0.62, 0.35, 0.92), b.maprange(n2, 0.25, 0.55, 0.0, 1.0))
        b.val(b.bsdf.inputs["Alpha"], cov)
        b.val(b.bsdf.inputs["Base Color"], b.mixc(b.maprange(n1, 0.3, 0.7, 0.0, 0.5), b.objcolor(), (0.80, 0.80, 0.76)))
        b.bsdf.inputs["Roughness"].default_value = 0.85
    M["wallpaint"] = L.own_material("M_Shop_WallPaint", wallpaint)

    def signpaint(b):  # chalky sun-faded sign-writer's enamel (tint via obj.color)
        n1 = b.noise(b.coord("Object"), 4.0, 5.0, 0.6)
        n2 = b.noise(b.coord("Object"), 140.0, 2.0, 0.5)
        fade = b.maprange(n1, 0.3, 0.75, 0.10, 0.38)
        b.val(b.bsdf.inputs["Base Color"], b.mixc(fade, b.objcolor(), (0.86, 0.84, 0.78)))
        b.val(b.bsdf.inputs["Alpha"], b.maprange(n2, 0.62, 0.7, 1.0, 0.0))
        b.bsdf.inputs["Roughness"].default_value = 0.82
        b.bump(n2, 0.0004, 0.3)
    M["signpaint"] = L.own_material("M_Shop_SignPaint", signpaint)

    def chalk(b):
        n = b.noise(b.coord("Object"), 400.0, 2.0, 0.6)
        b.val(b.bsdf.inputs["Alpha"], b.maprange(n, 0.3, 0.65, 0.25, 0.95))
        b.bsdf.inputs["Base Color"].default_value = (0.82, 0.82, 0.78, 1)
        b.bsdf.inputs["Roughness"].default_value = 1.0
    M["chalk"] = L.own_material("M_Shop_Chalk", chalk)

    def chalkboard(b):
        n = b.noise(b.coord("Object"), 6.0, 5.0, 0.65)
        b.val(b.bsdf.inputs["Base Color"], b.mixc(b.maprange(n, 0.4, 0.75), (0.025, 0.035, 0.032), (0.09, 0.10, 0.095)))
        b.bsdf.inputs["Roughness"].default_value = 0.92
    M["chalkboard"] = L.own_material("M_Shop_Chalkboard", chalkboard)

    def terracotta(b):
        n = b.noise(b.coord("Object"), 9.0, 5.0, 0.6)
        z = b.sepxyz(b.coord("Object"))[2]
        salt = b.maprange(z, 0.0, 0.12, 0.45, 0.0)
        c = b.mixc(b.maprange(n, 0.3, 0.7), (0.45, 0.19, 0.10), (0.60, 0.29, 0.16))
        b.val(b.bsdf.inputs["Base Color"], b.mixc(salt, c, (0.62, 0.58, 0.52)))
        b.bsdf.inputs["Roughness"].default_value = 0.9
    M["terracotta"] = L.own_material("M_Shop_Terracotta", terracotta)

    def leaf(b):
        n = b.noise(b.coord("Object"), 5.0, 4.0, 0.6)
        b.val(b.bsdf.inputs["Base Color"], b.mixc(n, (0.05, 0.16, 0.035), (0.16, 0.30, 0.07)))
        b.bsdf.inputs["Roughness"].default_value = 0.45
        b.bsdf.inputs["Subsurface Weight"].default_value = 0.15
    M["leaf"] = L.own_material("M_Shop_Leaf", leaf)

    def netting(b):
        uv = b.sepxyz(b.coord("UV"))
        fu = b.math("ABSOLUTE", b.math("SUBTRACT", b.math("FRACT", b.math("MULTIPLY", uv[0], 40.0)), 0.5))
        fv = b.math("ABSOLUTE", b.math("SUBTRACT", b.math("FRACT", b.math("MULTIPLY", uv[1], 14.0)), 0.5))
        line = b.math("MAXIMUM", b.maprange(fu, 0.36, 0.45), b.maprange(fv, 0.36, 0.45))
        b.val(b.bsdf.inputs["Alpha"], line)
        b.bsdf.inputs["Base Color"].default_value = (0.04, 0.07, 0.05, 1)
        b.bsdf.inputs["Roughness"].default_value = 0.8
    M["netting"] = L.own_material("M_Shop_Netting", netting)

    def merch(b):  # interior product shelves: object-space colour cells
        v = b.node("ShaderNodeTexVoronoi")
        b.link(b.coord("Object"), v.inputs["Vector"])
        v.inputs["Scale"].default_value = 9.0
        hsv = b.node("ShaderNodeHueSaturation")
        hsv.inputs["Saturation"].default_value = 0.75
        hsv.inputs["Value"].default_value = 0.55
        b.link(v.outputs["Color"], hsv.inputs["Color"])
        b.link(hsv.outputs["Color"], b.bsdf.inputs["Base Color"])
        b.bsdf.inputs["Roughness"].default_value = 0.45
    M["merch"] = L.own_material("M_Shop_Merch", merch)

    def water(b):
        b.bsdf.inputs["Base Color"].default_value = (0.55, 0.78, 0.72, 1)
        b.bsdf.inputs["Transmission Weight"].default_value = 1.0
        b.bsdf.inputs["Roughness"].default_value = 0.04
        b.bsdf.inputs["IOR"].default_value = 1.33
        b.bump(b.noise(b.coord("Object"), 30.0, 2.0, 0.5), 0.002, 0.2)
    M["water"] = L.own_material("M_Shop_Water", water)

    def acrylic(b):  # clear backing panels for neon signs
        b.bsdf.inputs["Base Color"].default_value = (0.9, 0.9, 0.9, 1)
        b.bsdf.inputs["Transmission Weight"].default_value = 1.0
        b.bsdf.inputs["Roughness"].default_value = 0.08
    M["acrylic"] = L.own_material("M_Shop_Acrylic", acrylic)
    return M


# ============================================================================ helpers

def wall_defs(C):
    HW, HD = C.HW, C.HD
    return {
        "front": dict(n=(0, 1), c=(0, HD), hl=HW, gable=False),
        "back": dict(n=(0, -1), c=(0, -HD), hl=HW, gable=False),
        "east": dict(n=(1, 0), c=(HW, 0), hl=HD, gable=True),
        "west": dict(n=(-1, 0), c=(-HW, 0), hl=HD, gable=True),
    }


def openings(C):
    """Openings per wall in wall coords (u = viewer's right, v = up). Front u = -x, back u = +x,
    east u = +y, west u = -y."""
    F = C.FLOOR_Z
    return {
        "front": [
            dict(kind="window", u0=2.75, u1=4.45, v0=1.35, v1=2.80, cols=3, rows=1, shutter=True, neon="OPEN", open=0.0),
            dict(kind="screendoor", u0=-0.9, u1=0.9, v0=F, v1=2.62),
            dict(kind="window", u0=-3.85, u1=-2.15, v0=1.35, v1=2.80, cols=3, rows=1, shutter=True, neon="COLD BEER", open=0.0),
            dict(kind="hatch", u0=-6.2, u1=-5.0, v0=1.45, v1=2.35),
        ],
        "back": [
            dict(kind="door", u0=3.0, u1=3.9, v0=F, v1=2.55),
            dict(kind="window", u0=5.0, u1=6.0, v0=1.35, v1=2.60, cols=2, rows=1, shutter=False, open=0.0),
        ],
        "east": [dict(kind="window", u0=-0.8, u1=0.8, v0=1.35, v1=2.75, cols=2, rows=1, shutter=True, open=0.18)],
        "west": [dict(kind="window", u0=-0.8, u1=0.8, v0=1.35, v1=2.75, cols=2, rows=1, shutter=True, open=0.0)],
    }


def front_ceiling_at_wall(C):
    # underside of porch rafters at the wall (ledger zone)
    return C.PORCH_TOP_AT_WALL - 0.012 - 0.022 - 0.14


def siding_top(C, key):
    if key == "front":
        return front_ceiling_at_wall(C) - 0.17
    return C.WALL_TOP - 0.22


class Wall:
    def __init__(self, C, key, d, ops):
        self.C = C
        self.key = key
        self.M = L.wall_frame(d["n"][0], d["n"][1], d["c"][0], d["c"][1])
        self.hl = d["hl"]
        self.gable = d["gable"]
        self.ops = ops
        self.courses = []

    def to_world(self, u, v, w):
        return self.M @ Vector((u, v, w))

    def siding_w(self, v, k=None):
        C = self.C
        if v < C.SIDING_Z0 or not self.courses:
            return C.SKIRT_T
        if k is None:
            k = 0
            for i, (zb, zt, jw) in enumerate(self.courses):
                if zb <= v:
                    k = i
        zb, zt, jw = self.courses[k]
        return jw + C.T_BOT - (C.T_BOT - C.T_TOP) * (v - zb) / (zt - zb)

    def bands(self):
        """visible height band of each course + the skirt band: list of (lo, hi, k)."""
        out = [(-10.0, self.C.SIDING_Z0, None)]
        for k, (zb, zt, jw) in enumerate(self.courses):
            hi = self.courses[k + 1][0] if k + 1 < len(self.courses) else zt
            out.append((zb, hi, k))
        return out

    def project(self, prt, tris, eps=0.0018, uv_fn=None, mi=0):
        """Paint flat 2D triangles (u, v) onto the lapped siding surface (decals, letters, peel)."""
        bands = self.bands()
        for tri in tris:
            vs = [t[1] for t in tri]
            lo, hi = min(vs), max(vs)
            for (blo, bhi, k) in bands:
                if bhi <= lo or blo >= hi:
                    continue
                pts = [(t[0], t[1]) for t in tri]
                pc = L.clip_band(pts, blo, bhi, axis=1)
                if not pc:
                    continue
                cos = []
                uvs = []
                for (u, v) in pc:
                    w = (self.C.SKIRT_T if k is None else self.siding_w(v, k)) + eps
                    cos.append(self.to_world(u, v, w))
                    if uv_fn:
                        uvs.append(uv_fn(u, v))
                prt.face(cos, uvs if uv_fn else None, mi=mi)

    def cut_rects(self):
        rs = []
        for o in self.ops:
            if o["kind"] in ("window", "hatch"):
                rs.append((o["u0"] - CW - 0.004, o["u1"] + CW + 0.004, o["v0"] - 0.05, o["v1"] + 0.17))
            else:
                rs.append((o["u0"] - CW - 0.004, o["u1"] + CW + 0.004, -1.0, o["v1"] + 0.17))
        return rs


def subtract(intervals, a, b):
    out = []
    for (x0, x1) in intervals:
        if b <= x0 or a >= x1:
            out.append((x0, x1))
            continue
        if a > x0:
            out.append((x0, a))
        if b < x1:
            out.append((b, x1))
    return out


# ============================================================================ walls

def build_walls(C, M, rng):
    walls = {}
    defs = wall_defs(C)
    ops = openings(C)
    trim = part("Shop_Trim", M["paint"], C.TRIM_COLOR)
    core = part("Shop_Interior_Walls", M["paint"], C.INTERIOR_WALL_COLOR)
    sid = {
        "main": part("Shop_Siding", M["paint"], C.SIDING_COLOR),
        "faded": part("Shop_Siding_Faded", M["paint"], C.SIDING_FADED),
        "repaint": part("Shop_Siding_Repaint", M["paint"], C.SIDING_REPAINT),
    }
    for key, d in defs.items():
        W = Wall(C, key, d, ops[key])
        walls[key] = W
        hl = W.hl
        top = siding_top(C, key)
        weather = key in C.WEATHER_WALLS
        wts = (0.55, 0.33, 0.12) if weather else (0.76, 0.12, 0.12)
        # rake clip for gables: siding tucks under the rake frieze
        rake0 = C.WALL_TOP - 0.17
        k = 0
        rects = W.cut_rects()
        while True:
            zb = C.SIDING_Z0 + k * C.LAP + rng.uniform(-0.0015, 0.0015)
            zt = zb + C.LAP + 0.03
            vmax = (rake0 + C.PITCH * hl) if W.gable else top
            if zb >= vmax - 0.01:
                break
            if not W.gable:
                zt = min(zt, top + 0.03)
            jw = rng.uniform(0.0, 0.0012)
            W.courses.append((zb, zt, jw))
            k += 1
            heff = hl - CB + 0.006
            if W.gable:
                ub = min(heff, hl - (zb - rake0) / C.PITCH)
                ut = min(heff, hl - (zt - rake0) / C.PITCH)
            else:
                ub = ut = heff
            if ub <= 0.02:
                continue
            ut = max(ut, 0.0)
            ivs = [(-ub, ub)]
            for (a, b, v0, v1) in rects:
                if v1 > zb and v0 < zb + C.LAP:
                    ivs = subtract(ivs, a, b)
            # butt joints
            segs = []
            for (a, b) in ivs:
                x = a
                while b - x > 0.05:
                    ln = rng.uniform(2.2, 4.6)
                    if b - x - ln < 0.6:
                        ln = b - x
                    segs.append((x, min(x + ln, b)))
                    x += ln + 0.003
            for (a, b) in segs:
                if b - a < 0.03:
                    continue
                a_b, b_b, a_t, b_t = a, b, a, b
                if abs(a + ub) < 1e-6:
                    a_t = -ut
                if abs(b - ub) < 1e-6:
                    b_t = ut
                if b_t - a_t < 0.01:
                    a_t = b_t = 0.5 * (a + b)
                tilt = rng.uniform(-0.0015, 0.0015)
                r = rng.random()
                var = "main" if r < wts[0] else ("faded" if r < wts[0] + wts[1] else "repaint")
                co = [(a_b, zb, jw), (b_b, zb + tilt, jw), (b_t, zt + tilt, jw), (a_t, zt, jw),
                      (a_b, zb, jw + C.T_BOT), (b_b, zb + tilt, jw + C.T_BOT), (b_t, zt + tilt, jw + C.T_TOP), (a_t, zt, jw + C.T_TOP)]
                sid[var].hexa(co, M=W.M)
        # skirt board + drip cap
        ext = 0.034 if not W.gable else 0.0
        trim.box((-hl - ext, C.SKIRT[0], 0.0), (hl + ext, C.SKIRT[1], C.SKIRT_T), M=W.M, bevel=0.004)
        trim.box((-hl - ext - 0.01, C.SKIRT[1] - 0.012, 0.0), (hl + ext + 0.01, C.SKIRT[1] + 0.012, 0.042), M=W.M, bevel=0.005)
        # corner boards
        cb_top = top + 0.02 if not W.gable else C.WALL_TOP - 0.18
        trim_v = part("Shop_Trim_Vertical", M["paint_v"], C.TRIM_COLOR)
        for s in (-1, 1):
            u_in, u_out = s * (hl - CB), s * (hl + ext)
            trim_v.box((min(u_in, u_out), C.SKIRT[1], 0.0), (max(u_in, u_out), cb_top, 0.032), M=W.M, bevel=0.005)
        # frieze
        if not W.gable:
            if key == "front":
                fz0, fz1 = top, front_ceiling_at_wall(C) + 0.02
            else:
                fz0, fz1 = top, C.WALL_TOP + 0.03
            trim.box((-hl - ext, fz0, 0.0), (hl + ext, fz1, 0.03), M=W.M, bevel=0.004)
            trim.box((-hl - ext, fz0 - 0.022, 0.0), (hl + ext, fz0 + 0.012, 0.045), M=W.M, bevel=0.008)
        else:
            # rake frieze along both slopes
            for s in (-1, 1):
                p0u, p1u = s * (hl + 0.0), 0.0
                v0b = C.WALL_TOP - 0.20
                pts = []
                co = [(p0u, v0b, 0.0), (p1u, v0b + C.PITCH * hl, 0.0), (p1u, v0b + C.PITCH * hl + 0.22, 0.0), (p0u, v0b + 0.22, 0.0)]
                co2 = [(u, v, 0.03) for (u, v, _) in co]
                if s < 0:
                    co, co2 = co, co2
                hexa = co + co2
                trim.hexa(hexa if s > 0 else [hexa[1], hexa[0], hexa[3], hexa[2], hexa[5], hexa[4], hexa[7], hexa[6]], M=W.M)
            # gable vent (louvred triangle) near the peak
            vtop = C.WALL_TOP - 0.20 + C.PITCH * hl - 0.25
            vb = vtop - 0.55
            trim.box((-0.5, vb - 0.06, 0.0), (0.5, vb, 0.036), M=W.M, bevel=0.004)
            for i in range(7):
                vv = vb + 0.02 + i * 0.07
                half = 0.48 * (1 - (vv - vb) / 0.6)
                if half < 0.05:
                    continue
                trim.box((-half, vv, 0.01), (half, vv + 0.012, 0.05), M=W.M)
        # wall core with openings (interior face visible through windows)
        ub = sorted({-hl, hl, *[o["u0"] for o in W.ops], *[o["u1"] for o in W.ops]})
        vb_ = sorted({C.SKIRT[0], C.WALL_TOP, *[o["v0"] for o in W.ops], *[o["v1"] for o in W.ops]})
        for i in range(len(ub) - 1):
            for j in range(len(vb_) - 1):
                uc, vc = 0.5 * (ub[i] + ub[i + 1]), 0.5 * (vb_[j] + vb_[j + 1])
                if any(o["u0"] < uc < o["u1"] and o["v0"] < vc < o["v1"] for o in W.ops):
                    continue
                core.box((ub[i], vb_[j], -WALL_T), (ub[i + 1], vb_[j + 1], -0.0005), M=W.M)
        for o in W.ops:
            build_opening(C, M, rng, W, o, trim)
    return walls


# ============================================================================ openings

def build_opening(C, M, rng, W, o, trim):
    u0, u1, v0, v1 = o["u0"], o["u1"], o["v0"], o["v1"]
    Mw = W.M
    kind = o["kind"]
    # jamb liners
    trim.box((u0, v0, -WALL_T - 0.01), (u0 + 0.022, v1, 0.012), M=Mw)
    trim.box((u1 - 0.022, v0, -WALL_T - 0.01), (u1, v1, 0.012), M=Mw)
    trim.box((u0, v1 - 0.022, -WALL_T - 0.01), (u1, v1, 0.012), M=Mw)
    # casings
    vb = v0 - 0.045 if kind in ("window", "hatch") else C.SKIRT[1] - 0.01
    trim_v = part("Shop_Trim_Vertical", M["paint_v"], C.TRIM_COLOR)
    trim_v.box((u0 - CW, vb, 0.0), (u0, v1, 0.032), M=Mw, bevel=0.004)
    trim_v.box((u1, vb, 0.0), (u1 + CW, v1, 0.032), M=Mw, bevel=0.004)
    trim.box((u0 - CW - 0.02, v1, 0.0), (u1 + CW + 0.02, v1 + 0.13, 0.034), M=Mw, bevel=0.004)
    trim.box((u0 - CW - 0.035, v1 + 0.13, 0.0), (u1 + CW + 0.035, v1 + 0.155, 0.055), M=Mw, bevel=0.006)
    if kind in ("window", "hatch"):
        # sloped sill + apron
        co = [(u0 - CW - 0.045, v0 - 0.05, -WALL_T - 0.02), (u1 + CW + 0.045, v0 - 0.05, -WALL_T - 0.02),
              (u1 + CW + 0.045, v0 + 0.012, -WALL_T - 0.02), (u0 - CW - 0.045, v0 + 0.012, -WALL_T - 0.02),
              (u0 - CW - 0.045, v0 - 0.05, 0.065), (u1 + CW + 0.045, v0 - 0.05, 0.065),
              (u1 + CW + 0.045, v0 - 0.012, 0.065), (u0 - CW - 0.045, v0 - 0.012, 0.065)]
        trim.hexa(co, M=Mw, bevel=0.004)
        trim.box((u0 - CW + 0.01, v0 - 0.15, 0.008), (u1 + CW - 0.01, v0 - 0.05, 0.034), M=Mw, bevel=0.004)
    if kind == "window":
        build_window(C, M, rng, W, o)
    elif kind == "screendoor":
        build_screendoor(C, M, rng, W, o)
    elif kind == "door":
        build_backdoor(C, M, rng, W, o)
    elif kind == "hatch":
        build_hatch(C, M, rng, W, o)


def build_window(C, M, rng, W, o):
    u0, u1, v0, v1 = o["u0"] + 0.022, o["u1"] - 0.022, o["v0"], o["v1"] - 0.022
    Mw = W.M
    sash = part("Shop_Sash", M["paint"], C.SASH_COLOR)
    glass = part("Shop_Glass", M["glass"])
    mid = 0.5 * (v0 + v1)
    lift = o.get("open", 0.0) * (v1 - v0) * 0.5
    for (sv0, sv1, w0, w1, br) in ((mid - 0.02, v1, -0.055, -0.02, 0.035), (v0 + lift, mid + 0.02 + lift, -0.10, -0.065, 0.07)):
        st = 0.052
        sash.box((u0, sv0, w0), (u0 + st, sv1, w1), M=Mw, bevel=0.003)
        sash.box((u1 - st, sv0, w0), (u1, sv1, w1), M=Mw, bevel=0.003)
        top_r = 0.052 if sv1 >= v1 - 1e-6 else 0.03
        bot_r = 0.07 if sv0 <= v0 + lift + 1e-6 and w0 < -0.06 else 0.03
        sash.box((u0, sv1 - top_r, w0), (u1, sv1, w1), M=Mw, bevel=0.003)
        sash.box((u0, sv0, w0), (u1, sv0 + bot_r, w1), M=Mw, bevel=0.003)
        gu0, gu1, gv0, gv1 = u0 + st, u1 - st, sv0 + bot_r, sv1 - top_r
        wc = 0.5 * (w0 + w1)
        glass.box((gu0 - 0.008, gv0 - 0.008, wc - 0.002), (gu1 + 0.008, gv1 + 0.008, wc + 0.002), M=Mw)
        cols, rows = o.get("cols", 2), o.get("rows", 1)
        for c in range(1, cols):
            uu = gu0 + (gu1 - gu0) * c / cols
            sash.box((uu - 0.011, gv0, w0 + 0.006), (uu + 0.011, gv1, w1 - 0.006), M=Mw, bevel=0.002)
        for r in range(1, rows):
            vv = gv0 + (gv1 - gv0) * r / rows
            sash.box((gu0, vv - 0.011, w0 + 0.006), (gu1, vv + 0.011, w1 - 0.006), M=Mw, bevel=0.002)
    # sash lock
    hw = part("Shop_Hardware", M["galv"])
    hw.box((0.5 * (u0 + u1) - 0.03, mid + 0.02, -0.07), (0.5 * (u0 + u1) + 0.03, mid + 0.035, -0.055), M=Mw)
    if o.get("shutter"):
        bahama(C, M, rng, W, o)


def bahama(C, M, rng, W, o):
    """Top-hinged Bahama shutter propped open at an angle."""
    shut = part("Shop_Shutters", M["paint"], C.SHUTTER_COLOR)
    hw = part("Shop_ShutterHW", M["mpaint"], (0.05, 0.05, 0.05))
    u0, u1, v0, v1 = o["u0"], o["u1"], o["v0"], o["v1"]
    uc = 0.5 * (u0 + u1)
    sw = (u1 - u0) + 2 * CW + 0.06
    sh = (v1 - v0) + 0.30
    vh = v1 + 0.17
    wh = 0.06
    ang = math.radians(o.get("shutter_angle", rng.uniform(52, 58)))
    ca, sa = math.cos(ang), math.sin(ang)
    Ms = W.M @ L.frame((uc, vh, wh), (1, 0, 0), (0, ca, -sa), (0, sa, ca))
    fw = 0.065
    shut.box((-sw / 2, -sh, 0), (-sw / 2 + fw, 0, 0.034), M=Ms, bevel=0.004)
    shut.box((sw / 2 - fw, -sh, 0), (sw / 2, 0, 0.034), M=Ms, bevel=0.004)
    shut.box((-sw / 2, -0.085, 0), (sw / 2, 0, 0.034), M=Ms, bevel=0.004)
    shut.box((-sw / 2, -sh, 0), (sw / 2, -sh + 0.085, 0.034), M=Ms, bevel=0.004)
    shut.box((-sw / 2, -sh / 2 - 0.035, 0), (sw / 2, -sh / 2 + 0.035, 0.034), M=Ms, bevel=0.004)
    y = -0.11
    while y > -sh + 0.1:
        if abs(y + sh / 2) > 0.05:
            Mm = Ms @ L.T(0, y, 0.017) @ L.R("X", -42)
            shut.box((-sw / 2 + fw - 0.005, -0.028, -0.0045), (sw / 2 - fw + 0.005, 0.028, 0.0045), M=Mm)
        y -= 0.05
    # strap hinges
    for s in (-1, 1):
        hw.box((s * sw * 0.3 - 0.02, -0.25, 0.034), (s * sw * 0.3 + 0.02, 0.0, 0.039), M=Ms)
        hw.cyl(Ms @ Vector((s * sw * 0.3 - 0.03, 0.005, 0.02)), Ms @ Vector((s * sw * 0.3 + 0.03, 0.005, 0.02)), 0.009, n=8)
    # prop sticks (painted shutter colour, from bottom rail to the sill ends)
    for s in (-1, 1):
        a = Ms @ Vector((s * (sw / 2 - 0.1), -sh + 0.04, -0.005))
        b = W.to_world(s * 0 + (u0 - 0.05 if s < 0 else u1 + 0.05), v0 - 0.03, 0.06)
        shut.cyl(a, b, 0.013, n=6, smooth=False)
    W.__dict__.setdefault("shutters", []).append((Ms, sw, sh))


def build_screendoor(C, M, rng, W, o):
    Mw = W.M
    u0, u1, v0, v1 = o["u0"] + 0.022, o["u1"] - 0.022, o["v0"], o["v1"] - 0.022
    sd = part("Shop_ScreenDoors", M["paint"], C.SCREENDOOR_COLOR)
    scr = part("Shop_Screen", M["screen"])
    hw = part("Shop_Hardware", M["galv"])
    um = 0.5 * (u0 + u1)
    w0, w1 = -0.035, -0.003
    for (a, b, hinge) in ((u0, um - 0.004, u0), (um + 0.004, u1, u1)):
        st, tr, mr, br = 0.085, 0.09, 0.13, 0.2
        sd.box((a, v0 + 0.01, w0), (a + st, v1, w1), M=Mw, bevel=0.004)
        sd.box((b - st, v0 + 0.01, w0), (b, v1, w1), M=Mw, bevel=0.004)
        sd.box((a, v1 - tr, w0), (b, v1, w1), M=Mw, bevel=0.004)
        vm = v0 + 0.95
        sd.box((a, vm - mr / 2, w0), (b, vm + mr / 2, w1), M=Mw, bevel=0.004)
        sd.box((a, v0 + 0.01, w0), (b, v0 + br, w1), M=Mw, bevel=0.004)
        # decorative corner brackets (small solid triangles in each panel corner)
        for (cu, cv, du, dv) in ((a + st, v1 - tr, 1, -1), (b - st, v1 - tr, -1, -1), (a + st, vm + mr / 2, 1, 1), (b - st, vm + mr / 2, -1, 1)):
            poly = [(cu, cv), (cu + du * 0.15, cv), (cu, cv + dv * 0.15)]
            if du * dv < 0:
                poly = poly[::-1]
            sd.prism(poly, w0 + 0.006, w1 - 0.006, M=Mw)
        # screens
        scr.box((a + st - 0.01, vm + mr / 2 - 0.01, -0.02), (b - st + 0.01, v1 - tr + 0.01, -0.018), M=Mw)
        scr.box((a + st - 0.01, v0 + br - 0.01, -0.02), (b - st + 0.01, vm - mr / 2 + 0.01, -0.018), M=Mw)
        # push bar / pull handle near the meeting stiles
        side = 1 if hinge == u0 else -1
        hu = (b - 0.05) if side > 0 else (a + 0.05)
        hw.cyl(W.to_world(hu, vm - 0.12, 0.03), W.to_world(hu, vm + 0.12, 0.03), 0.009, n=8)
        for dv in (-0.12, 0.12):
            hw.cyl(W.to_world(hu, vm + dv, w1), W.to_world(hu, vm + dv, 0.035), 0.008, n=6)
        # hinges
        for vv in (v0 + 0.25, v1 - 0.25, vm):
            hw.box((hinge - 0.02, vv - 0.05, -0.002), (hinge + 0.02, vv + 0.05, 0.004), M=Mw)
        # door closer spring
        hw.cyl(W.to_world(hinge + side * 0.03, v1 - 0.35, 0.01), W.to_world(hinge + side * 0.25, v1 - 0.12, 0.01), 0.006, n=6)
    # inner doors swung open (into the shop)
    door = part("Shop_InnerDoors", M["paint"], C.INNER_DOOR_COLOR)
    for (hu, sgn) in ((u0, 1), (u1, -1)):
        th = math.radians(rng.uniform(92, 104))
        d = Vector((sgn * math.cos(th), 0, -math.sin(th)))
        Md = Mw @ L.frame((hu + sgn * 0.02, v0 + 0.01, -WALL_T - 0.03), d, (0, 1, 0), d.cross(Vector((0, 1, 0))))
        lw = (u1 - u0) / 2 - 0.01
        door.box((0, 0, -0.022), (lw, 2.06, 0.022), M=Md, bevel=0.004)
        glass_p = part("Shop_Glass", M["glass"])
        glass_p.box((0.12, 1.15, -0.003), (lw - 0.12, 1.9, 0.003), M=Md)
        # make the glass panel read by removing paint behind: panel frame proud
        door.box((0.1, 1.13, 0.022), (lw - 0.1, 1.16, 0.03), M=Md)
        door.box((0.1, 1.89, 0.022), (lw - 0.1, 1.92, 0.03), M=Md)


def build_backdoor(C, M, rng, W, o):
    Mw = W.M
    u0, u1, v0, v1 = o["u0"] + 0.022, o["u1"] - 0.022, o["v0"], o["v1"] - 0.022
    d = part("Shop_Shutters", M["paint"], C.SHUTTER_COLOR)
    glass = part("Shop_Glass", M["glass"])
    hw = part("Shop_Hardware", M["galv"])
    d.box((u0, v0 + 0.01, -0.06), (u1, v1, -0.02), M=Mw, bevel=0.003)
    # raised panels (two lower) + 4-lite window
    for (a, b, c, e) in ((u0 + 0.1, 0.5 * (u0 + u1) - 0.04, v0 + 0.15, v0 + 0.95), (0.5 * (u0 + u1) + 0.04, u1 - 0.1, v0 + 0.15, v0 + 0.95)):
        d.box((a, c, -0.02), (b, e, -0.012), M=Mw, bevel=0.006)
    glass.box((u0 + 0.12, v0 + 1.25, -0.03), (u1 - 0.12, v1 - 0.12, -0.026), M=Mw)
    d.box((u0 + 0.1, v0 + 1.23, -0.02), (u1 - 0.1, v0 + 1.25, -0.01), M=Mw)
    d.box((u0 + 0.1, v1 - 0.12, -0.02), (u1 - 0.1, v1 - 0.1, -0.01), M=Mw)
    d.box((0.5 * (u0 + u1) - 0.012, v0 + 1.25, -0.026), (0.5 * (u0 + u1) + 0.012, v1 - 0.12, -0.012), M=Mw)
    d.box((u0 + 0.12, 0.5 * (v0 + 1.25 + v1 - 0.12) - 0.012 + v0 * 0, -0.026), (u1 - 0.12, 0.5 * (v0 + 1.25 + v1 - 0.12) + 0.012, -0.012), M=Mw)
    d.box((u0 + 0.12, v0 + 1.25 - 0.0, -0.026), (u1 - 0.12, v0 + 1.25 + 0.0, -0.012), M=Mw)
    # knob + deadbolt + kick plate
    hw.sphere(W.to_world(u1 - 0.08, v0 + 0.95, 0.005), 0.03, 10, 6)
    hw.cyl(W.to_world(u1 - 0.08, v0 + 0.95, -0.02), W.to_world(u1 - 0.08, v0 + 0.95, 0.0), 0.012, n=8)
    hw.cyl(W.to_world(u1 - 0.08, v0 + 1.12, -0.02), W.to_world(u1 - 0.08, v0 + 1.12, -0.005), 0.025, n=10)
    hw.box((u0 + 0.02, v0 + 0.02, -0.02), (u1 - 0.02, v0 + 0.22, -0.016), M=Mw)


def build_hatch(C, M, rng, W, o):
    Mw = W.M
    u0, u1, v0, v1 = o["u0"], o["u1"], o["v0"], o["v1"]
    shut = part("Shop_Shutters", M["paint"], C.SHUTTER_COLOR)
    trim = part("Shop_Trim", M["paint"], C.TRIM_COLOR)
    counter = part("Shop_Counter_Top", M["dock"])
    hw = part("Shop_ShutterHW", M["mpaint"], (0.05, 0.05, 0.05))
    # flap: board-and-batten panel hinged above the head casing, propped up almost level
    uc = 0.5 * (u0 + u1)
    fw = (u1 - u0) + 2 * CW + 0.06
    fh = (v1 - v0) + 0.25
    ang = math.radians(72)
    ca, sa = math.cos(ang), math.sin(ang)
    Ms = W.M @ L.frame((uc, v1 + 0.17, 0.06), (1, 0, 0), (0, ca, -sa), (0, sa, ca))
    n = 8
    for i in range(n):
        a = -fw / 2 + fw * i / n
        shut.box((a + 0.003, -fh, 0.0), (a + fw / n - 0.003, 0.0, 0.022), M=Ms, bevel=0.003)
    for t in (-0.12, -fh + 0.12):
        shut.box((-fw / 2 + 0.05, t - 0.05, -0.024), (fw / 2 - 0.05, t + 0.05, 0.0), M=Ms, bevel=0.004)
    for s in (-1, 1):
        hw.box((s * fw * 0.32 - 0.02, -0.3, 0.022), (s * fw * 0.32 + 0.02, 0.0, 0.027), M=Ms)
    # counter shelf + brackets
    cv = v0 - 0.05
    counter.box((u0 - CW - 0.12, cv, -0.05), (u1 + CW + 0.12, cv + 0.045, 0.46), M=Mw, bevel=0.006)
    for uu in (u0 - CW * 0.5, u1 + CW * 0.5):
        trim.box((uu - 0.025, cv - 0.38, 0.02), (uu + 0.025, cv, 0.07), M=Mw)
        a = W.to_world(uu, cv - 0.34, 0.06)
        b = W.to_world(uu, cv - 0.01, 0.40)
        trim.cyl(a, b, 0.022, n=4, smooth=False, ang0=math.pi / 4)
    # props for the flap
    for s in (-1, 1):
        a = W.to_world(uc + s * (fw / 2 - 0.12), cv + 0.045, 0.40)
        b = Ms @ Vector((s * (fw / 2 - 0.12), -fh + 0.1, -0.02))
        shut.cyl(a, b, 0.014, n=6, smooth=False)
    W.__dict__["hatch"] = dict(cv=cv, u0=u0, u1=u1)


# ============================================================================ roofs

def z_rafter_top(C, y):
    return C.WALL_TOP + 0.10 + C.PITCH * (C.HD - abs(y))


def roof_sag(C):
    span = C.HW + C.OVERHANG
    rz = z_rafter_top(C, 0.0)

    def fn(co):
        f = math.sin(math.pi * min(max((co.x + span) / (2 * span), 0.0), 1.0))
        h = min(max((co.z - C.WALL_TOP) / (rz - C.WALL_TOP), 0.0), 1.2)
        return Vector((co.x, co.y, co.z - C.RIDGE_SAG * f * h))
    return fn


def porch_sag(C):
    xs = list(C.POST_X)

    def fn(co):
        if co.y < C.HD + 0.05:
            return co
        f = 0.0
        for a, b in zip(xs[:-1], xs[1:]):
            if a <= co.x <= b:
                f = math.sin(math.pi * (co.x - a) / (b - a))
        k = min(max((co.y - C.HD) / C.PORCH_DEPTH, 0.0), 1.1)
        return Vector((co.x, co.y, co.z - 0.016 * f * k))
    return fn


def sheet_grid(prt, C, rng, x0, width, ylo, yhi, zfun, nrm_fun, lift, ny, amp, idx):
    """One corrugated sheet: corrugation along Y (phase-locked to the library texture)."""
    lam = C.CORR_LAMBDA
    nx = max(8, int(round(width / lam * 8)))
    ph1, ph2 = rng.uniform(0, 6.28), rng.uniform(0, 6.28)
    wav = rng.uniform(0.002, 0.005)
    rows = []
    for j in range(ny + 1):
        y = ylo + (yhi - ylo) * j / ny
        row = []
        for i in range(nx + 1):
            a = width * i / nx
            x = x0 + a
            d = C.CORR_SIGN * amp * math.cos(2 * math.pi * x / lam + C.CORR_PHASE)
            d += wav * math.sin(2 * math.pi * y / 1.7 + ph1) * math.sin(math.pi * a / width)
            d += 0.002 * math.sin(2 * math.pi * x / 3.1 + ph2)
            if i in (0, nx):
                d += 0.002
            n = nrm_fun(y)
            p = Vector((x, y, zfun(y))) + n * (d + lift)
            row.append(prt.bm.verts.new(p))
        rows.append(row)
    for j in range(ny):
        for i in range(nx):
            f = prt.bm.faces.new((rows[j][i], rows[j][i + 1], rows[j + 1][i + 1], rows[j + 1][i]))
            f.smooth = True


def build_main_roof(C, M, rng):
    HW, HD, P = C.HW, C.HD, C.PITCH
    OH, FOH = C.OVERHANG, C.FRONT_OVERHANG
    span = HW + OH
    sheets = part("Shop_Roof_Sheets", M["corr"])
    rusty = part("Shop_Roof_Rust", M["rust"])
    wood = part("Shop_Roof_Framing", M["paint"], C.TRIM_COLOR)
    purl = part("Shop_Roof_Purlins", M["dock"])
    cap = part("Shop_Roof_Ridge", M["galv"])
    screws = part("Shop_Roof_Screws", M["galv"])
    streak = part("Shop_Roof_Streaks", M["streak"])
    gut = part("Shop_Gutters", M["galv"])
    for p_ in (sheets, rusty, wood, purl, cap, screws, streak):
        p_.deform(roof_sag(C))
    rafter_d = 0.14 * math.sqrt(1 + P * P)
    cosr = 1 / math.sqrt(1 + P * P)
    for s, oh in ((1, FOH), (-1, OH)):
        yeave = s * (HD + oh)

        def zt(y):
            return z_rafter_top(C, y)
        # rafter tails (only the visible part outside the wall line) + fly rafters
        x = -HW + 0.03
        xs = []
        while x <= HW:
            xs.append(x)
            x += 0.6
        for x in xs:
            y_in, y_out = s * (HD - 0.2), yeave
            ylo, yhi = min(y_in, y_out), max(y_in, y_out)
            co = [(x - 0.025, ylo, zt(ylo) - rafter_d), (x + 0.025, ylo, zt(ylo) - rafter_d), (x + 0.025, yhi, zt(yhi) - rafter_d), (x - 0.025, yhi, zt(yhi) - rafter_d),
                  (x - 0.025, ylo, zt(ylo)), (x + 0.025, ylo, zt(ylo)), (x + 0.025, yhi, zt(yhi)), (x - 0.025, yhi, zt(yhi))]
            # shaped tail: undercut the last 0.12 m
            wood.hexa(co, bevel=0.004)
        for sx in (-1, 1):
            xf = sx * (span - 0.03)
            ylo, yhi = (0.0, yeave) if s > 0 else (yeave, 0.0)
            co = [(xf - 0.025, ylo, zt(ylo) - 0.19), (xf + 0.025, ylo, zt(ylo) - 0.19), (xf + 0.025, yhi, zt(yhi) - 0.19), (xf - 0.025, yhi, zt(yhi) - 0.19),
                  (xf - 0.025, ylo, zt(ylo) + 0.045), (xf + 0.025, ylo, zt(ylo) + 0.045), (xf + 0.025, yhi, zt(yhi) + 0.045), (xf - 0.025, yhi, zt(yhi) + 0.045)]
            wood.hexa(co, bevel=0.004)
            # rake fascia board (outside face)
            xo = sx * (span + 0.0)
            co = [(min(xo, xo + sx * 0.026), ylo, zt(ylo) - 0.20), (max(xo, xo + sx * 0.026), ylo, zt(ylo) - 0.20),
                  (max(xo, xo + sx * 0.026), yhi, zt(yhi) - 0.20), (min(xo, xo + sx * 0.026), yhi, zt(yhi) - 0.20),
                  (min(xo, xo + sx * 0.026), ylo, zt(ylo) + 0.08), (max(xo, xo + sx * 0.026), ylo, zt(ylo) + 0.08),
                  (max(xo, xo + sx * 0.026), yhi, zt(yhi) + 0.08), (min(xo, xo + sx * 0.026), yhi, zt(yhi) + 0.08)]
            wood.hexa(co, bevel=0.004)
        # eave fascia
        ye2 = yeave + s * 0.025
        ylo, yhi = min(yeave, ye2), max(yeave, ye2)
        zt_e = zt(yeave)
        wood.box((-span, ylo, zt_e - rafter_d - 0.01), (span + 0.026, yhi, zt_e + 0.05), bevel=0.004)
        # purlins (battens) every ~0.6 m
        yy = yeave - s * 0.08
        ps = []
        while (yy * s) > 0.15:
            ps.append(yy)
            yy -= s * 0.6
        ps.append(s * 0.12)
        for y in ps:
            purl.box((-span, y - 0.035, zt(y)), (span, y + 0.035, zt(y) + 0.045 - C.CORR_AMP - 0.004), bevel=0.003)
        # sheets
        nsh = int(math.ceil(2 * (span + 0.04) / C.SHEET_COVER))
        x0 = -span - 0.04
        rusty_idx = set(C.RUST_SHEETS_BACK if s < 0 else C.RUST_SHEETS_FRONT)
        nrm = Vector((0, s * P, 1)).normalized()
        ylo, yhi = (s * 0.04, yeave + s * 0.06) if s > 0 else (yeave + s * 0.06, s * 0.04)
        for i in range(nsh):
            xs0 = x0 + i * C.SHEET_COVER
            wdt = C.SHEET_COVER + 1.5 * C.CORR_LAMBDA
            if xs0 + wdt > span + 0.06:
                wdt = span + 0.06 - xs0
            if wdt < 0.1:
                continue
            tgt = rusty if i in rusty_idx else sheets
            sheet_grid(tgt, C, rng, xs0, wdt, ylo, yhi, lambda y: zt(y) + 0.045, lambda y, n=nrm: n,
                       0.003 * (i % 2) + 0.001, 10, C.CORR_AMP, i)
            # screws on purlins at crests, every 3rd corrugation, with rust streaks below some
            lam = C.CORR_LAMBDA
            for y in ps:
                xx = xs0 + 0.02
                k0 = math.ceil((xx * 2 * math.pi / lam + C.CORR_PHASE) / (2 * math.pi))
                kx = k0
                while True:
                    xc = (2 * math.pi * kx - C.CORR_PHASE) / (2 * math.pi) * lam
                    if C.CORR_SIGN < 0:
                        xc += lam / 2
                    if xc > xs0 + wdt - 0.02:
                        break
                    if xc >= xs0 + 0.01:
                        base = Vector((xc, y, zt(y) + 0.045)) + nrm * (C.CORR_AMP + 0.004)
                        screws.cyl(base - nrm * 0.002, base + nrm * 0.0035, 0.0065, n=6, smooth=False)
                        if rng.random() < C.ROOF_STREAK_P:
                            ln = rng.uniform(0.08, 0.45)
                            wd = rng.uniform(0.012, 0.03)
                            dn = Vector((0, s, -P)).normalized()
                            side = Vector((1, 0, 0))
                            b0 = base - nrm * 0.0035
                            pts = [b0 - side * wd / 2, b0 + side * wd / 2, b0 + side * wd * 0.8 + dn * ln, b0 - side * wd * 0.8 + dn * ln]
                            streak.face(pts, [(0, 0), (1, 0), (1, 1), (0, 1)])
                    kx += 4
        # gutter on the back eave only (front eave drains onto the porch roof)
        if s < 0:
            yg = yeave - 0.1
            zg = zt_e - 0.06
            prof = []
            for k in range(13):
                a = math.pi * (1 + k / 12)
                prof.append((0.075 * math.cos(a), 0.075 * math.sin(a)))
            prof = [(-0.085, 0.01)] + prof + [(0.085, 0.012)]
            rings = []
            for xg in (-span - 0.02, span + 0.02):
                ring = [gut.bm.verts.new((xg, yg + py, zg + pz)) for (py, pz) in prof]
                rings.append(ring)
            for k in range(len(prof) - 1):
                f = gut.bm.faces.new((rings[0][k], rings[0][k + 1], rings[1][k + 1], rings[1][k])); f.smooth = True
            for xg in (-span - 0.02, span + 0.02):
                gut.cyl((xg - 0.002, yg, zg - 0.01), (xg + 0.002, yg, zg - 0.01), 0.075, n=12)
            gut.cyl((-span - 0.02, yg + 0.085, zg + 0.012), (span + 0.02, yg + 0.085, zg + 0.012), 0.008, n=6)
            xh = -span + 0.3
            while xh < span:
                gut.box((xh - 0.012, yg - 0.08, zg + 0.005), (xh + 0.012, yeave + 0.01, zg + 0.012))
                xh += 0.75
            # downpipes at both back corners
            for sx in (-1, 1):
                xd = sx * (HW - 0.18)
                top = (xd, yg, zg - 0.06)
                pts = [top, (xd, yg, zg - 0.18), (xd, -HD - 0.06, zg - 0.45), (xd, -HD - 0.06, 0.32)]
                if sx > 0:
                    pts = [top, (xd, yg, zg - 0.18), (xd, -HD - 0.06, zg - 0.45), (xd, -HD - 0.06, 2.55), (xd + 0.35, -HD - 0.06, 2.45),
                           (C.TANK_POS[0] - 0.15, C.TANK_POS[1], 2.40)]
                else:
                    pts += [(xd, -HD - 0.32, 0.12)]
                gut.tube(pts, 0.038, n=10)
                for zc in (0.9, 1.9):
                    if sx < 0 or zc < 2.4:
                        pass
                    gut.box((xd - 0.05, -HD - 0.01, zc - 0.015), (xd + 0.05, -HD + 0.0, zc + 0.015))
                if sx < 0:
                    conc = part("Shop_Concrete", M["concrete"])
                    conc.box((xd - 0.15, -HD - 0.8, 0.0), (xd + 0.15, -HD - 0.15, 0.05), bevel=0.01)
    # ridge cap
    prof = [(-0.16, -0.08), (-0.10, -0.05), (-0.04, -0.012), (-0.02, 0.012), (0.0, 0.022), (0.02, 0.012), (0.04, -0.012), (0.10, -0.05), (0.16, -0.08)]
    zr = z_rafter_top(C, 0.0) + 0.045 + C.CORR_AMP + 0.012
    nseg = 30
    rows = []
    for j in range(nseg + 1):
        x = -span - 0.05 + (2 * span + 0.1) * j / nseg
        rows.append([cap.bm.verts.new((x, py, zr + pz)) for (py, pz) in prof])
    for j in range(nseg):
        for k in range(len(prof) - 1):
            f = cap.bm.faces.new((rows[j][k], rows[j][k + 1], rows[j + 1][k + 1], rows[j + 1][k])); f.smooth = True
    for j in (0, nseg):
        try:
            cap.bm.faces.new(rows[j] if j else rows[j][::-1])
        except ValueError:
            pass
    # ridge cap screws
    x = -span + 0.2
    while x < span:
        for py in (-0.12, 0.12):
            b = Vector((x, py, zr - 0.06 + 0.002))
            screws.cyl(b, b + Vector((0, 0, 0.007)), 0.0085, n=6, smooth=False)
        x += 0.45
    # front: frieze band between porch roof and main eave
    trim = part("Shop_Trim", M["paint"], C.TRIM_COLOR)
    trim.box((-HW - 0.034, HD, C.PORCH_TOP_AT_WALL - 0.05), (HW + 0.034, HD + 0.03, C.WALL_TOP + 0.08))
    fl = part("Shop_Flashing", M["galv"])
    fl.box((-HW - 0.25, HD, C.PORCH_TOP_AT_WALL - 0.01), (HW + 0.25, HD + 0.12, C.PORCH_TOP_AT_WALL + 0.01))
    fl.box((-HW - 0.25, HD + 0.0, C.PORCH_TOP_AT_WALL), (HW + 0.25, HD + 0.035, C.PORCH_TOP_AT_WALL + 0.12))


def build_porch(C, M, rng):
    HW, HD = C.HW, C.HD
    y0, y1 = HD, HD + C.PORCH_DEPTH + C.PORCH_OH
    PT, PP = C.PORCH_TOP_AT_WALL, C.PORCH_PITCH
    xe = HW + 0.25

    def zs(y):
        return PT - PP * (y - HD)
    sheets = part("Shop_PorchRoof_Sheets", M["corr"])
    rusty = part("Shop_Roof_Rust", M["rust"])
    deckb = part("Shop_PorchCeiling", M["paint"], C.CEILING_COLOR)
    wood = part("Shop_Porch_Framing", M["paint"], C.TRIM_COLOR)
    screws = part("Shop_Roof_Screws", M["galv"])
    streak = part("Shop_Roof_Streaks", M["streak"])
    gut = part("Shop_Gutters", M["galv"])
    for p_ in (sheets, deckb, wood):
        p_.deform(porch_sag(C))
    nrm = Vector((0, PP, 1)).normalized()
    # sheets
    nsh = int(math.ceil(2 * (xe + 0.02) / C.SHEET_COVER))
    for i in range(nsh):
        xs0 = -xe - 0.02 + i * C.SHEET_COVER
        wdt = min(C.SHEET_COVER + 1.5 * C.CORR_LAMBDA, xe + 0.04 - xs0)
        if wdt < 0.1:
            continue
        sheet_grid(sheets, C, rng, xs0, wdt, y0 + 0.02, y1 + 0.06, lambda y: zs(y) - C.CORR_AMP, lambda y: nrm,
                   0.003 * (i % 2), 6, C.CORR_AMP, i)
        for y in (y0 + 0.4, y0 + 1.3, y0 + 2.2, y0 + 3.1, y1 - 0.05):
            for k in range(3):
                xc = xs0 + 0.08 + k * 0.3
                if xc > xs0 + wdt - 0.03:
                    continue
                base = Vector((xc, y, zs(y) + 0.003))
                screws.cyl(base, base + nrm * 0.006, 0.0085, n=6, smooth=False)
                if rng.random() < C.ROOF_STREAK_P * 0.7:
                    ln = rng.uniform(0.06, 0.3)
                    wd = rng.uniform(0.012, 0.025)
                    dn = Vector((0, 1, -PP)).normalized()
                    side = Vector((1, 0, 0))
                    b0 = base + nrm * 0.0015
                    streak.face([b0 - side * wd / 2, b0 + side * wd / 2, b0 + side * wd * 0.8 + dn * ln, b0 - side * wd * 0.8 + dn * ln],
                                [(0, 0), (1, 0), (1, 1), (0, 1)])
    # rusty patch sheet laid over a hole (lifted)
    px, pw = C.PORCH_PATCH
    sheet_grid(rusty, C, rng, px, pw, y0 + 1.2, y0 + 2.5, lambda y: zs(y) - C.CORR_AMP, lambda y: nrm, 0.009, 3, C.CORR_AMP, 0)
    # decking (haint-blue ceiling boards seen from below)
    t = 0.022
    zd = lambda y: zs(y) - C.CORR_AMP * 2 - 0.004
    y = y0 + 0.02
    while y < y1:
        yb = min(y + 0.135, y1)
        co = [(-xe, y, zd(y) - t), (xe, y, zd(y) - t), (xe, yb, zd(yb) - t), (-xe, yb, zd(yb) - t),
              (-xe, y, zd(y)), (xe, y, zd(y)), (xe, yb, zd(yb)), (-xe, yb, zd(yb))]
        deckb.hexa(co)
        y = yb + 0.005
    # rafters
    rd = 0.14
    zr = lambda y: zd(y) - t
    x = -HW - 0.2
    while x <= HW + 0.21:
        co = [(x - 0.025, y0 + 0.05, zr(y0 + 0.05) - rd), (x + 0.025, y0 + 0.05, zr(y0 + 0.05) - rd), (x + 0.025, y1, zr(y1) - rd), (x - 0.025, y1, zr(y1) - rd),
              (x - 0.025, y0 + 0.05, zr(y0 + 0.05)), (x + 0.025, y0 + 0.05, zr(y0 + 0.05)), (x + 0.025, y1, zr(y1)), (x - 0.025, y1, zr(y1))]
        wood.hexa(co, bevel=0.004)
        x += 0.6
    # ledger
    wood.box((-xe, y0, zr(y0) - rd - 0.04), (xe, y0 + 0.05, zr(y0) + 0.0), bevel=0.004)
    # beam
    yb = C.HD + C.PORCH_DEPTH
    zbt = zr(yb) - rd
    C.__dict__["BEAM_BOTTOM"] = zbt - 0.24
    wood.box((-HW - 0.12, yb - 0.075, zbt - 0.24), (HW + 0.12, yb + 0.075, zbt), bevel=0.006)
    # fascia + rake boards
    wood.box((-xe - 0.026, y1, zr(y1) - rd - 0.01), (xe + 0.026, y1 + 0.026, zs(y1) + 0.03), bevel=0.004)
    for sx in (-1, 1):
        xo = sx * xe
        co = [(min(xo, xo + sx * 0.026), y0, zr(y0) - 0.18), (max(xo, xo + sx * 0.026), y0, zr(y0) - 0.18),
              (max(xo, xo + sx * 0.026), y1, zr(y1) - 0.18), (min(xo, xo + sx * 0.026), y1, zr(y1) - 0.18),
              (min(xo, xo + sx * 0.026), y0, zs(y0) + 0.04), (max(xo, xo + sx * 0.026), y0, zs(y0) + 0.04),
              (max(xo, xo + sx * 0.026), y1, zs(y1) + 0.04), (min(xo, xo + sx * 0.026), y1, zs(y1) + 0.04)]
        wood.hexa(co, bevel=0.004)
    # gutter on porch front + downpipe at east corner post
    yg = y1 + 0.11
    zg = zs(y1) - 0.05
    prof = [(0.075 * math.cos(math.pi * (1 + k / 12)), 0.075 * math.sin(math.pi * (1 + k / 12))) for k in range(13)]
    prof = [(-0.085, 0.01)] + prof + [(0.085, 0.012)]
    rings = [[gut.bm.verts.new((xg, yg - py, zg + pz)) for (py, pz) in prof] for xg in (-xe - 0.03, xe + 0.03)]
    for k in range(len(prof) - 1):
        f = gut.bm.faces.new((rings[0][k + 1], rings[0][k], rings[1][k], rings[1][k + 1])); f.smooth = True
    for xg in (-xe - 0.03, xe + 0.03):
        gut.cyl((xg - 0.002, yg, zg - 0.01), (xg + 0.002, yg, zg - 0.01), 0.075, n=12)
    xh = -xe + 0.3
    while xh < xe:
        gut.box((xh - 0.012, y1 + 0.02, zg + 0.005), (xh + 0.012, yg + 0.08, zg + 0.012))
        xh += 0.75
    xd = HW + 0.12
    gut.tube([(xd, yg, zg - 0.05), (xd, yg, zg - 0.2), (xd, yb + 0.12, zg - 0.45), (xd, yb + 0.12, 0.62), (xd, yb + 0.12, 0.30), (xd + 0.35, yb + 0.12, 0.12)], 0.035, n=10)
    # posts + brackets (slightly out of plumb)
    post = part("Shop_Posts", M["paint_v"], C.TRIM_COLOR)
    hb = C.BEAM_BOTTOM
    for i, x in enumerate(C.POST_X):
        lx = math.radians(rng.uniform(-1.0, 1.0))
        ly = math.radians(rng.uniform(-0.35, 0.35))
        base = Vector((x, yb, C.FLOOR_Z))
        Mp = Matrix.Translation(base) @ Matrix.Rotation(lx, 4, "Y") @ Matrix.Rotation(ly, 4, "X")
        h = hb - C.FLOOR_Z
        s = C.POST / 2
        post.box((-s, -s, 0.0), (s, s, h + 0.01), M=Mp, bevel=0.012, seg=2)
        post.box((-s - 0.025, -s - 0.025, 0.0), (s + 0.025, s + 0.025, 0.16), M=Mp, bevel=0.006)
        post.box((-s - 0.02, -s - 0.02, h - 0.06), (s + 0.02, s + 0.02, h - 0.02), M=Mp, bevel=0.006)
        for sx in (-1, 1):
            if (i == 0 and sx < 0) or (i == len(C.POST_X) - 1 and sx > 0):
                continue
            a = Mp @ Vector((sx * s, 0, h - 0.48))
            b = Vector((x + sx * 0.46, yb, hb + 0.01))
            d = (b - a)
            post.cyl(a, b, 0.032, n=4, smooth=False, ang0=math.pi / 4)
    C.__dict__["PORCH_ZS"] = zs


def build_floors(C, M, rng):
    """Porch boards (along Y), open deck boards (along X), structure, steps, rails, lattice, piers."""
    HW, HD, F = C.HW, C.HD, C.FLOOR_Z
    BP, GAP = C.BOARD_PITCH, C.BOARD_GAP
    th = 0.034
    pf = {"main": part("Shop_PorchFloor", M["dockY"]), "bleach": part("Shop_PorchFloor_Bleached", M["dockY_bleach"]),
          "new": part("Shop_PorchFloor_Replaced", M["dockY_new"])}
    df = {"main": part("Shop_Deck", M["dock"]), "bleach": part("Shop_Deck_Bleached", M["dock_bleach"]),
          "new": part("Shop_Deck_Replaced", M["dock_new"])}

    def pick():
        r = rng.random()
        return "new" if r < C.REPLACED_P else ("bleach" if r < C.REPLACED_P + C.BLEACHED_P else "main")
    SY, SX = C.DECK_SEAM_Y, C.PORCH_SEAM_X
    y_split = SY + math.floor((HD + C.PORCH_DEPTH - SY) / BP) * BP      # seam between porch and open deck
    deck_front = SY + round((HD + C.PORCH_DEPTH + C.DECK_DEPTH - SY) / BP) * BP
    C.__dict__["DECK_FRONT"] = deck_front
    # porch boards along Y; seams at x = SX + k*BP so the plank texture lines up with the geometry
    for k in range(int(math.floor((-HW - SX) / BP)), int(math.ceil((HW - SX) / BP))):
        xa, xb = max(SX + k * BP + GAP / 2, -HW), min(SX + (k + 1) * BP - GAP / 2, HW)
        if xb - xa < 0.03:
            continue
        za, zb = F + rng.uniform(-0.002, 0.002), F + rng.uniform(-0.003, 0.002)
        co = [(xa, HD + 0.035, za - th), (xb, HD + 0.035, za - th), (xb, y_split - GAP / 2, zb - th), (xa, y_split - GAP / 2, zb - th),
              (xa, HD + 0.035, za), (xb, HD + 0.035, za), (xb, y_split - GAP / 2, zb), (xa, y_split - GAP / 2, zb)]
        pf[pick()].hexa(co, bevel=0.003)
    # deck boards along X with staggered butt joints over joists
    for k in range(int(round((y_split - SY) / BP)), int(round((deck_front - SY) / BP))):
        ya, yb_ = SY + k * BP + GAP / 2, SY + (k + 1) * BP - GAP / 2
        x = -HW - 0.02
        off = rng.choice([0.0, 1.2, 2.4, 3.6])
        cuts = [c for c in (-HW + off + 3.6 * i for i in range(1, 6)) if -HW + 0.4 < c < HW - 0.4]
        cuts = sorted(cuts) + [HW + 0.02]
        for c in cuts:
            za, zb = F + rng.uniform(-0.003, 0.002), F + rng.uniform(-0.003, 0.002)
            co = [(x, ya, za - th), (c - 0.002, ya, zb - th), (c - 0.002, yb_, zb - th), (x, yb_, za - th),
                  (x, ya, za), (c - 0.002, ya, zb), (c - 0.002, yb_, zb), (x, yb_, za)]
            df[pick()].hexa(co, bevel=0.003)
            x = c + 0.002
    frame = part("Shop_DeckFrame", M["dock"])
    # rim boards around the open deck + porch ends
    frame.box((-HW - 0.04, deck_front, F - th - 0.22), (HW + 0.04, deck_front + 0.04, F - th), bevel=0.004)
    for sx in (-1, 1):
        frame.box((sx * HW - 0.02 + sx * 0.02, HD, F - th - 0.22), (sx * HW + 0.02 + sx * 0.02, deck_front + 0.04, F - th), bevel=0.004)
    # joists + beams + posts under porch / deck
    for x in [(-HW + 0.4 * i) for i in range(36)]:
        frame.box((x - 0.025, HD + 0.05, F - th - 0.2), (x + 0.025, deck_front, F - th), M=None)
    for yb_ in (HD + 0.3, y_split, deck_front - 0.2):
        frame.box((-HW, yb_ - 0.075, F - th - 0.38), (HW, yb_ + 0.075, F - th - 0.2))
        for x in (-HW + 0.2, -HW + 2.6, -HW + 5.0, -1.2, 1.2, HW - 5.0, HW - 2.6, HW - 0.2):
            frame.box((x - 0.07, yb_ - 0.07, -0.1), (x + 0.07, yb_ + 0.07, F - th - 0.38))
    # concrete piers under the body
    conc = part("Shop_Concrete", M["concrete"])
    for x in (-HW + 0.2, -HW + 2.5, -2.3, 0.0, 2.3, HW - 2.5, HW - 0.2):
        for y in (-HD + 0.2, -1.5, 1.5, HD - 0.2):
            conc.box((x - 0.15, y - 0.15, -0.15), (x + 0.15, y + 0.15, C.SKIRT[0] + 0.02), bevel=0.01)
    # lattice skirting
    lat = part("Shop_Lattice", M["paint"], C.LATTICE_COLOR)
    trim = part("Shop_Trim", M["paint"], C.TRIM_COLOR)

    def lattice(Mf, u0, u1, v0, v1):
        sp, wd, t = 0.105, 0.034, 0.007
        for layer, sgn in ((0, 1), (1, -1)):
            c = (u0 - v1) if sgn > 0 else (u0 + v0)
            cend = (u1 - v0) if sgn > 0 else (u1 + v1)
            while c < cend:
                # slat centreline u = c + sgn*v ; build as a long rectangle, clip to panel
                d = Vector((sgn, 1.0)).normalized() if sgn > 0 else Vector((-1.0, 1.0)).normalized()
                d = Vector((1.0, sgn)).normalized()
                n = Vector((-d.y, d.x))
                L_ = 3.0
                if sgn > 0:
                    p0 = Vector((c, 0.0))
                else:
                    p0 = Vector((c, 0.0))
                pts = [p0 - d * L_ - n * wd / 2, p0 + d * L_ - n * wd / 2, p0 + d * L_ + n * wd / 2, p0 - d * L_ + n * wd / 2]
                poly = [(p.x, p.y) for p in pts]
                poly = L.clip_band(poly, u0, u1, axis=0)
                if poly:
                    poly = L.clip_band(poly, v0, v1, axis=1)
                if poly and len(poly) >= 3:
                    # ensure ccw
                    area = sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1] for i in range(len(poly)))
                    if area < 0:
                        poly = poly[::-1]
                    lat.prism(poly, -0.03 + layer * t, -0.03 + (layer + 1) * t, M=Mf)
                c += sp
        trim.box((u0, v1 - 0.0, -0.035), (u1, v1 + 0.04, -0.005), M=Mf)
    defs = wall_defs(C)
    Mb = L.wall_frame(0, -1, 0, -HD)
    lattice(Mb, -HW, HW, 0.0, C.SKIRT[0])
    for sx in (-1, 1):
        Ms = L.wall_frame(sx, 0, sx * HW, 0)
        lattice(Ms, -HD, HD, 0.0, C.SKIRT[0])
    zr0 = F - th - 0.22
    # deck sides (u along wall): east u = +y, west u = -y
    for sx in (-1, 1):
        Ms = L.wall_frame(sx, 0, sx * (HW + 0.04), 0)
        if sx > 0:
            for (a, b) in ((HD, C.EAST_STEPS[0]), (C.EAST_STEPS[1], deck_front)):
                lattice(Ms, a, b, 0.0, zr0)
        else:
            for (a, b) in ((HD, C.WEST_STEPS[0]), (C.WEST_STEPS[1], deck_front)):
                lattice(Ms, -b, -a, 0.0, zr0)
    Mf = L.wall_frame(0, 1, 0, deck_front + 0.04)
    ox0, ox1 = C.DECK_OPENING_X - C.DECK_OPENING_W / 2, C.DECK_OPENING_X + C.DECK_OPENING_W / 2
    for (a, b) in ((-HW, ox0), (ox1, HW)):
        lattice(Mf, -b, -a, 0.0, zr0)
    # steps
    tread = part("Shop_Steps", M["dock"])

    def steps_x(x0, dirx, ya, yb, n, top):
        rise = top / (n + 1)
        for i in range(n):
            zt_ = top - rise * (i + 1)
            xa, xb = x0 + dirx * 0.30 * i, x0 + dirx * 0.30 * (i + 1)
            tread.box((min(xa, xb) - 0.01, ya, zt_ - 0.035), (max(xa, xb) + 0.01, yb, zt_), bevel=0.003)
            tread.box((min(xa, xb), ya, 0.0), (max(xa, xb), ya + 0.05, zt_ - 0.035))
            tread.box((min(xa, xb), yb - 0.05, 0.0), (max(xa, xb), yb, zt_ - 0.035))
            tread.box((min(xa, xb) - 0.01 if dirx > 0 else max(xa, xb) - 0.025, ya, zt_ - 0.2), (min(xa, xb) + 0.015 if dirx > 0 else max(xa, xb) + 0.01, yb, zt_ - 0.035))

    def steps_y(y0, diry, xa, xb, n, top, bottom=0.0):
        rise = (top - bottom) / (n + 1)
        for i in range(n):
            zt_ = top - rise * (i + 1)
            ya, yb_ = y0 + diry * 0.29 * i, y0 + diry * 0.29 * (i + 1)
            tread.box((xa, min(ya, yb_) - 0.01, zt_ - 0.035), (xb, max(ya, yb_) + 0.01, zt_), bevel=0.003)
            tread.box((xa, min(ya, yb_), bottom - 0.3), (xa + 0.05, max(ya, yb_), zt_ - 0.035))
            tread.box((xb - 0.05, min(ya, yb_), bottom - 0.3), (xb, max(ya, yb_), zt_ - 0.035))
    steps_x(-HW - 0.04, -1, C.WEST_STEPS[0], C.WEST_STEPS[1], 2, F)
    steps_x(HW + 0.04, 1, C.EAST_STEPS[0], C.EAST_STEPS[1], 2, F)
    steps_y(deck_front + 0.04, 1, ox0 + 0.05, ox1 - 0.05, 1, F, C.DOCK_Z)
    tread.box((ox0 + 0.05, deck_front + 0.33, C.DOCK_Z - 0.035), (ox1 - 0.05, C.DOCK_JOIN_Y, C.DOCK_Z), bevel=0.003)
    # open-deck rail (front + east side), opening for the dock
    rail = part("Shop_Rail", M["paint"], C.RAIL_COLOR)
    rh = 0.86

    def rail_run(p0, p1):
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        n = max(1, int(math.ceil(d.length / 1.75)))
        for i in range(n + 1):
            p = p0 + d * (i / n)
            lean = Vector((rng.uniform(-0.01, 0.01), rng.uniform(-0.01, 0.01), 0))
            rail.box((p.x - 0.045, p.y - 0.045, F - 0.2), (p.x + 0.045, p.y + 0.045, F + rh - 0.04), bevel=0.006)
        dirn = d.normalized()
        nrm = Vector((-dirn.y, dirn.x, 0))
        for (zc, hh, ww) in ((F + rh - 0.02, 0.04, 0.14), (F + 0.45, 0.09, 0.04), (F + 0.18, 0.09, 0.04)):
            a = p0 - dirn * 0.05
            b = p1 + dirn * 0.05
            co = [a - nrm * ww / 2, b - nrm * ww / 2, b + nrm * ww / 2, a + nrm * ww / 2]
            co = [(c.x, c.y, zc - hh / 2) for c in co] + [(c.x, c.y, zc + hh / 2) for c in co]
            rail.hexa(co, bevel=0.005)
    yr = deck_front - 0.06
    rail_run((-HW + 0.06, yr, 0), (ox0 - 0.05, yr, 0))
    rail_run((ox1 + 0.05, yr, 0), (HW - 0.06, yr, 0))
    rail_run((HW - 0.06, y_split + 0.12, 0), (HW - 0.06, yr, 0))
    rail_run((-HW + 0.06, C.WEST_STEPS[1] + 0.1, 0), (-HW + 0.06, yr, 0))
    C.__dict__["Y_SPLIT"] = y_split


def build_back_stoop(C, M, rng):
    HD, F = C.HD, C.FLOOR_Z
    d = openings(C)["back"][0]
    x0, x1 = d["u0"] - 0.35, d["u1"] + 0.35
    tread = part("Shop_Steps", M["dock"])
    tread.box((x0, -HD - 1.05, F - 0.035), (x1, -HD, F), bevel=0.003)
    tread.box((x0, -HD - 1.05, F - 0.25), (x1, -HD - 1.0, F - 0.035))
    for x in (x0 + 0.05, x1 - 0.05):
        tread.box((x - 0.05, -HD - 1.0, -0.05), (x + 0.05, -HD - 0.9, F - 0.035))
    rise = F / 3
    for i in range(2):
        zt_ = F - rise * (i + 1)
        ya, yb = -HD - 1.05 - 0.29 * (i + 1), -HD - 1.05 - 0.29 * i
        tread.box((x0 + 0.1, ya, zt_ - 0.035), (x1 - 0.1, yb, zt_), bevel=0.003)
        for x in (x0 + 0.1, x1 - 0.15):
            tread.box((x, ya, 0.0), (x + 0.05, yb, zt_ - 0.035))
    rail = part("Shop_Rail", M["paint"], C.RAIL_COLOR)
    xr = x1 - 0.06
    rail.box((xr - 0.04, -HD - 1.0, 0.0), (xr + 0.04, -HD - 0.92, F + 0.9), bevel=0.006)
    rail.box((xr - 0.04, -HD - 1.62, 0.0), (xr + 0.04, -HD - 1.54, 0.18 + 0.85), bevel=0.006)
    rail.cyl((xr, -HD - 0.2, F + 0.88), (xr, -HD - 1.6, 0.18 + 0.86), 0.025, n=8)
    # awning over the back door
    aw = part("Shop_Awning", M["corr"])
    br = part("Shop_Trim", M["paint"], C.TRIM_COLOR)
    za = d["v1"] + 0.42
    for x in (x0 + 0.05, x1 - 0.05):
        br.box((x - 0.03, -HD - 0.85, za - 0.06), (x + 0.03, -HD + 0.0, za), bevel=0.004)
        br.cyl((x, -HD - 0.02, za - 0.55), (x, -HD - 0.7, za - 0.05), 0.022, n=4, smooth=False, ang0=math.pi / 4)
    nrm = Vector((0, -0.35, 1)).normalized()
    sheet_grid(aw, C, rng, x0 - 0.1, (x1 - x0) + 0.2, -HD - 0.95, -HD + 0.02, lambda y: za + 0.03 + 0.35 * (y + HD), lambda y: nrm, 0.0, 3, C.CORR_AMP, 0)


# ============================================================================ interior

def build_interior(C, M, rng):
    HW, HD, F = C.HW, C.HD, C.FLOOR_Z
    xi, yi = HW - WALL_T, HD - WALL_T
    floor = part("Shop_Interior_Floor", M["dock"])
    BP = C.BOARD_PITCH
    SY = C.DECK_SEAM_Y
    for k in range(int(math.floor((-yi - SY) / BP)), int(math.ceil((yi - SY) / BP))):
        ya, yb = max(SY + k * BP + 0.004, -yi), min(SY + (k + 1) * BP - 0.004, yi)
        floor.box((-xi, ya, F - 0.03), (xi, yb, F + rng.uniform(-0.001, 0.001)))
    ceil_ = part("Shop_Interior_Ceiling", M["paint"], C.INTERIOR_CEIL_COLOR)
    ceil_.box((-xi, -yi, C.WALL_TOP - 0.05), (xi, yi, C.WALL_TOP - 0.03))
    for x in (-4.2, -1.4, 1.4, 4.2):
        ceil_.box((x - 0.06, -yi, C.WALL_TOP - 0.22), (x + 0.06, yi, C.WALL_TOP - 0.05), bevel=0.005)
    dark = part("Shop_Interior_Fixtures", M["paint"], (0.13, 0.20, 0.17))
    top = part("Shop_Counter_Top", M["dock"])
    merch = part("Shop_Merch", M["merch"])
    metal = part("Shop_Interior_Metal", M["mpaint"], (0.08, 0.08, 0.085))
    # counter (L) facing the door
    dark.box((1.4, 0.7, F), (4.3, 1.25, F + 0.95), bevel=0.01)
    dark.box((3.75, -1.6, F), (4.3, 0.7, F + 0.95), bevel=0.01)
    top.box((1.35, 0.65, F + 0.95), (4.35, 1.32, F + 1.0), bevel=0.006)
    top.box((3.7, -1.65, F + 0.95), (4.35, 0.65, F + 1.0), bevel=0.006)
    metal.box((2.0, 0.85, F + 1.0), (2.45, 1.2, F + 1.22), bevel=0.01)   # register
    metal.box((2.08, 0.83, F + 1.22), (2.4, 0.95, F + 1.36))
    merch.box((3.0, 0.75, F + 1.0), (3.6, 1.2, F + 1.25))
    # gondola shelving rows
    def shelf_unit(x0, x1, y0, y1, h, levels, two_sided=True):
        metal.box((x0, y0, F), (x1, y1, F + 0.12))
        if two_sided:
            metal.box((x0, 0.5 * (y0 + y1) - 0.01, F), (x1, 0.5 * (y0 + y1) + 0.01, F + h))
        for lv in range(levels):
            z = F + 0.15 + lv * (h - 0.2) / max(levels - 1, 1)
            metal.box((x0, y0, z - 0.015), (x1, y1, z))
            x = x0 + 0.02
            while x < x1 - 0.06:
                w = rng.uniform(0.06, 0.24)
                hh = rng.uniform(0.08, min(0.32, (h - 0.2) / max(levels - 1, 1) - 0.04))
                for (ya, yb) in (((y0 + 0.02, 0.5 * (y0 + y1) - 0.02),) + (((0.5 * (y0 + y1) + 0.02, y1 - 0.02),) if two_sided else ())):
                    if rng.random() < 0.88:
                        merch.box((x, ya, z), (min(x + w, x1 - 0.02), yb - rng.uniform(0, 0.05), z + hh))
                x += w + 0.01
    shelf_unit(-5.6, -1.6, -0.35, 0.35, 1.55, 4)
    shelf_unit(-5.6, -1.6, 2.0, 2.7, 1.55, 4)
    shelf_unit(-6.3, -1.8, -yi + 0.05, -yi + 0.45, 2.1, 5, False)
    for (y0, y1) in ((1.0, 3.9), (-3.9, -1.0)):
        metal.box((-xi, y0, F), (-xi + 0.4, y1, F + 0.1))
        for lv in range(5):
            z = F + 0.2 + lv * 0.42
            metal.box((-xi, y0, z - 0.015), (-xi + 0.4, y1, z))
            y = y0 + 0.02
            while y < y1 - 0.06:
                w = rng.uniform(0.06, 0.25)
                if rng.random() < 0.85:
                    merch.box((-xi + 0.02, y, z), (-xi + 0.36, min(y + w, y1 - 0.02), z + rng.uniform(0.1, 0.34)))
                y += w + 0.01
    # beer / bait cooler on the back wall, glowing
    cool = part("Shop_Cooler", M["mpaint"], (0.85, 0.85, 0.83))
    cg = part("Shop_Glass", M["glass"])
    ce = part("Shop_Cooler_Light", L.emis("Shop_Cooler", C.COOLER_LIGHT, C.COOLER_STRENGTH))
    cx0, cx1 = -1.3, 1.5
    cool.box((cx0, -yi, F), (cx1, -yi + 0.8, F + 2.15), bevel=0.01)
    ndoor = 3
    for i in range(ndoor):
        a = cx0 + 0.06 + (cx1 - cx0 - 0.12) * i / ndoor
        b = cx0 + 0.06 + (cx1 - cx0 - 0.12) * (i + 1) / ndoor
        ce.box((a + 0.05, -yi + 0.79, F + 0.25), (b - 0.05, -yi + 0.795, F + 1.95))
        cool.box((a + 0.01, -yi + 0.8, F + 0.18), (b - 0.01, -yi + 0.83, F + 0.24))
        cool.box((a + 0.01, -yi + 0.8, F + 1.96), (b - 0.01, -yi + 0.83, F + 2.02))
        cool.box((a + 0.01, -yi + 0.8, F + 0.18), (a + 0.05, -yi + 0.83, F + 2.02))
        cool.box((b - 0.05, -yi + 0.8, F + 0.18), (b - 0.01, -yi + 0.83, F + 2.02))
        cg.box((a + 0.05, -yi + 0.812, F + 0.24), (b - 0.05, -yi + 0.816, F + 1.96))
        cool.box((b - 0.08, -yi + 0.83, F + 0.9), (b - 0.06, -yi + 0.86, F + 1.4))
        for lv in range(5):
            z = F + 0.3 + lv * 0.33
            x = a + 0.07
            while x < b - 0.08:
                merch.cyl((x, -yi + 0.65, z), (x, -yi + 0.65, z + 0.22), 0.03, n=6)
                x += 0.07
    # live-bait tanks behind the hatch
    tank = part("Shop_BaitTanks", M["plastic"], (0.10, 0.32, 0.55))
    wat = part("Shop_BaitWater", M["water"])
    for (xa, xb) in ((4.85, 5.65), (5.75, 6.55)):
        tank.box((xa, yi - 0.75, F), (xb, yi - 0.12, F + 0.85), bevel=0.02)
        wat.box((xa + 0.04, yi - 0.71, F + 0.5), (xb - 0.04, yi - 0.16, F + 0.78))
    # hanging rods / nets / ceiling fan
    rod = part("Shop_Interior_Rods", M["mpaint"], (0.04, 0.04, 0.05))
    for i in range(14):
        x = -5.5 + i * 0.28
        rod.cyl((x, 1.3, C.WALL_TOP - 0.35), (x + 0.15, -1.2, C.WALL_TOP - 0.5), 0.006, n=5)
    rod.cyl((-5.6, 1.3, C.WALL_TOP - 0.35), (-1.6, 1.3, C.WALL_TOP - 0.35), 0.015, n=6)
    rod.cyl((-5.6, -1.2, C.WALL_TOP - 0.5), (-1.4, -1.2, C.WALL_TOP - 0.5), 0.015, n=6)
    metal.cyl((0.0, -0.5, C.WALL_TOP - 0.05), (0.0, -0.5, C.WALL_TOP - 0.45), 0.012, n=6)
    metal.cyl((0.0, -0.5, C.WALL_TOP - 0.45), (0.0, -0.5, C.WALL_TOP - 0.6), 0.09, n=12)
    for k in range(5):
        a = 2 * math.pi * k / 5 + 0.3
        metal.box((-0.04, 0.1, -0.006), (0.04, 0.68, 0.006), M=L.T(0, -0.5, C.WALL_TOP - 0.55) @ L.R("Z", math.degrees(a)) @ L.R("Y", 8))
    # interior light fixtures (emissive) - fluorescent wraps
    em = part("Shop_Interior_Light", L.emis("Shop_Interior", C.INTERIOR_LIGHT, C.INTERIOR_STRENGTH))
    for x in (-3.4, 3.0):
        metal.box((x - 0.65, -0.18, C.WALL_TOP - 0.12), (x + 0.65, 0.18, C.WALL_TOP - 0.05))
        em.box((x - 0.62, -0.15, C.WALL_TOP - 0.14), (x + 0.62, 0.15, C.WALL_TOP - 0.12), bevel=0.01)
