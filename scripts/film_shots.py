"""Little Heron Key - "one day on Little Heron Key": the shot table of the 60 s film and its camera rig.

    import film_shots
    info = film_shots.setup_shot(bpy.context.scene, "S01")   # CAM_Film keyed, time of day set, water moving

Pure data plus bpy (no OS / machine assumptions). Used by scripts/render_film.py.

Film: 24 fps, 1440 frames, global film frames 1..1440 (scene frame = film frame). Eleven shots,
three acts (day hdri, golden procedural, dusk procedural).

Every move: a centripetal Catmull-Rom spline through the keyed positions (and one through the
keyed aims), re-parametrised by arc length. All shots use ease 0: constant speed along the path
from the first frame to the last, and the keys either side of the shot continue at that speed
(no slow-down before a cut, no ramp-up after one). ease > 0 would add cosine ramps over that
fraction of the move at both ends. Roll is always 0
(to_track_quat('-Z', 'Y')): the horizon stays level. Keyed on every frame with linear
interpolation (plus one key either side of the shot) so the 0.5 shutter motion blur follows the
exact path. Lens is fixed per shot (no zoom), DOF is copied from the matching still camera with a
fixed focus distance (no focus breathing), exposure is fixed per shot (asm_time preset + offset).

Under-way boat rule (it and its baked wake are frozen in time): out of frame, > 250 m away, or on
screen < 2 s. Shots that cannot frame it out set hide_underway=True: the boat is hidden and the
wake foam/aeration (M_Water wfoam/waer) is masked out in a capsule around the wake - in the render
session only, never saved.
"""
import math

import bpy
from mathutils import Vector

FPS = 24
FILM_FRAMES = 1440
CAM_NAME = "CAM_Film"
WAKE_LIMIT_M = 250.0
WAKE_LIMIT_FRAMES = 2 * FPS


# ------------------------------------------------------------------------------ small helpers (data building)
def _v(p):
    return Vector(p)


def _h(d):
    """Horizontal unit vector of d."""
    d = Vector((d[0], d[1], 0.0))
    return d.normalized()


def _move(p, d, dist, dz=0.0):
    p = _v(p)
    return tuple(p + _h(d) * dist + Vector((0.0, 0.0, dz)))


def _right(d):
    f = _h(d)
    return Vector((f.y, -f.x, 0.0))


def _shift(p, v):
    return tuple(_v(p) + Vector(v))


def _arc(center, r0, r1, a0, a1, z0, z1, n=5):
    """Points on a horizontal arc around center (bearing in deg, math angle from +X)."""
    out = []
    for i in range(n):
        u = i / (n - 1)
        a = math.radians(a0 + (a1 - a0) * u)
        r = r0 + (r1 - r0) * u
        out.append((center[0] + r * math.cos(a), center[1] + r * math.sin(a), z0 + (z1 - z0) * u))
    return out


# ------------------------------------------------------------------------------ the still cameras (asm_config.CAMERAS)
STILL = {  # name: (location, target, lens)   - CAM_F z is its resolved absolute height
    "CAM_A_Aerial": ((-188.0, 168.0, 52.0), (120.0, -22.0, 18.0), 26.0),
    "CAM_C_Sunset": ((-22.0, 93.2, 2.9), (-221.2, 110.6, -7.6), 50.0),
    "CAM_D_Road": ((-330.0, -1.8, 3.4), (170.0, -54.0, 6.0), 60.0),
    "CAM_E_UnderBridge": ((74.0, -8.0, 1.0), (314.0, 61.0, 8.0), 22.0),
    "CAM_F_Beach": ((-12.0, -35.0, 1.04), (120.0, -21.0, 2.0), 35.0),
    "CAM_G_ShopDusk": ((-28.9, 66.0, 2.9), (-37.0, 49.5, 3.9), 28.0),
    "CAM_I_Houses": ((-120.0, -88.0, 1.4), (-180.0, -36.0, 4.2), 62.0),
    "CAM_K_DockDrone": ((2.0, 112.0, 16.0), (-31.0, 72.0, 0.5), 28.0),
    "CAM_L_ShopWater": ((-45.0, 70.0, 0.5), (-33.0, 51.0, 3.0), 26.0),
}


def _dolly(still, dist, side=0.0, dz=0.0, aim="parallel"):
    """Straight move from a still camera: dist along its horizontal view, side to its right, dz up.
    aim 'parallel' (target travels with the camera: a pure dolly/truck) or 'fixed' (keeps the target)."""
    p0, t0, _lens = STILL[still]
    d = _v(t0) - _v(p0)
    p1 = _v(p0) + _h(d) * dist + _right(d) * side + Vector((0.0, 0.0, dz))
    pos = [p0, tuple(p1)]
    if aim == "parallel":
        aims = [t0, tuple(_v(t0) + (p1 - _v(p0)))]
    else:
        aims = [t0]
    return pos, aims


# ------------------------------------------------------------------------------ the shot table
# name, act/time, sky mode, seconds, still camera (lens + DOF source), keyed positions / aims, easing.
# 'handles' = (before, after) extra frames rendered past the shot for the act-change dissolves
#   (12-frame dissolve centred on the cut: S05 +6 after, S06 6 before, S08 +6 after, S09 6 before).
# 'hold' = frames held still at the end of the shot (none used: every move runs through its last frame).
# 'exposure' = stops added to the time preset's exposure (fixed for the whole shot).
# 'post' = film_post --set suggestions for the grade (applied later; the animatic uses them too).
_S02 = _dolly("CAM_E_UnderBridge", 7.0)
_S03 = ([STILL["CAM_D_Road"][0], _shift(STILL["CAM_D_Road"][0], (60.0, 0.0, 0.0))],      # down the lane (+X)
        [STILL["CAM_D_Road"][1], _shift(STILL["CAM_D_Road"][1], (60.0, 0.0, 0.0))])
_S04 = _dolly("CAM_F_Beach", 0.0, side=3.5)
_S06 = _dolly("CAM_C_Sunset", 2.6)
_S07 = _dolly("CAM_I_Houses", 0.0, side=5.0)
_S09 = _dolly("CAM_L_ShopWater", 4.5, aim="fixed")
_S10 = _dolly("CAM_G_ShopDusk", 2.5, dz=0.7, aim="fixed")
_A = STILL["CAM_A_Aerial"]
_Af = _h(_v(_A[1]) - _v(_A[0]))
_Ar = _right(_v(_A[1]) - _v(_A[0]))
_S05 = ([_A[0],                                   # drone coming in: 90 m forward, 11 m down, 18 m arc right
         tuple(_v(_A[0]) + _Af * 45.0 + _Ar * 5.0 + Vector((0, 0, -4.5))),
         tuple(_v(_A[0]) + _Af * 90.0 + _Ar * 18.0 + Vector((0, 0, -11.0)))],
        [_A[1]])
_K = STILL["CAM_K_DockDrone"]
_KT = _K[1]
# golden: out over the water on the sun's side (compass 300 -> 292 deg from the pier), looking back ESE
_S08T = (-31.0, 70.0, 2.0)
_S08 = (_arc(_S08T, 62.0, 52.0, 90.0 - 300.0, 90.0 - 292.0, 16.0, 9.5), [(-30.0, 62.0, 3.0)])
_S11 = ([_K[0], (8.0, 120.0, 22.0), (14.0, 128.3, 28.4)],          # ends at the first cut's 40 % frame
        [_KT, (-26.0, 62.0, 2.5), (-21.3, 49.8, 5.1)])

SHOTS = [
    dict(name="S01", time="day", sky="hdri", seconds=6.0, still=None, lens=30.0,
         pos=[(-80.0, 113.0, 1.3), (-61.0, 100.0, 2.0), (-53.0, 88.5, 5.0), (-49.5, 79.5, 10.0), (-48.0, 74.0, 13.5)],
         aim=[(-30.0, 58.0, 0.6), (-25.0, 48.0, 1.5), (-6.0, 30.0, 2.5), (18.0, 12.0, 2.5), (30.0, 6.0, 2.0)],
         ease=0.0, note="opening: 1.3 m over the shallows NW of the pier, glide to the pier/shop rising to 13.5 m"),
    dict(name="S02", time="day", sky="hdri", seconds=5.0, still="CAM_E_UnderBridge", pos=_S02[0], aim=_S02[1],
         ease=0.0, note="slow dolly 7 m forward between the piers, 1 m over the water"),
    dict(name="S03", time="day", sky="hdri", seconds=5.0, still="CAM_D_Road", pos=_S03[0], aim=_S03[1],
         ease=0.0, note="driver's eye, constant 12 m/s down the lane toward the bridge"),
    dict(name="S04", time="day", sky="hdri", seconds=5.0, still="CAM_F_Beach", pos=_S04[0], aim=_S04[1],
         ease=0.0, note="low 3.5 m slide to the right past the palm and kayak, toward the water"),
    dict(name="S05", time="day", sky="hdri", seconds=5.0, still="CAM_A_Aerial", pos=_S05[0], aim=_S05[1],
         ease=0.0, handles=(0, 6), hide_underway=True, note="drone coming in: 90 m forward, 11 m descent, 18 m arc over both keys"),
    dict(name="S06", time="golden", sky="procedural", seconds=6.0, still="CAM_C_Sunset", pos=_S06[0], aim=_S06[1],
         ease=0.0, handles=(6, 0), note="push 2.6 m along the deck toward the glitter path"),
    dict(name="S07", time="golden", sky="procedural", seconds=5.0, still="CAM_I_Houses", pos=_S07[0], aim=_S07[1],
         ease=0.0, exposure=0.25, note="slow 5 m sideways track to the right over the shallows"),
    dict(name="S08", time="golden", sky="procedural", seconds=6.0, still=None, lens=28.0, pos=_S08[0], aim=_S08[1],
         ease=0.0, handles=(0, 6), exposure=0.3, hide_underway=True,
         note="sun behind camera: descending arc out over the water WNW of the pier, 16 -> 9.5 m, looking back ESE"),
    dict(name="S09", time="dusk", sky="procedural", seconds=6.0, still="CAM_L_ShopWater", pos=_S09[0], aim=_S09[1],
         ease=0.0, handles=(6, 0), note="push 4.5 m toward the lit porch, 0.5 m over the water"),
    dict(name="S10", time="dusk", sky="procedural", seconds=5.0, still="CAM_G_ShopDusk", pos=_S10[0], aim=_S10[1],
         ease=0.0, note="slow rise 0.7 m and push 2.5 m along the pier toward the porch"),
    dict(name="S11", time="dusk", sky="procedural", seconds=6.0, still="CAM_K_DockDrone", pos=_S11[0], aim=_S11[1],
         ease=0.0, hold=0, hide_underway=True, exposure=0.3,
         note="rising pull-back from the pier drone framing, key in the middle half, moving through the fade"),
]


def _assign_frames():
    f = 1
    for s in SHOTS:
        n = int(round(s["seconds"] * FPS))
        s["first"], s["last"] = f, f + n - 1
        s.setdefault("hold", 0)
        s.setdefault("handles", (0, 0))
        s["render_first"] = s["first"] - s["handles"][0]
        s["render_last"] = s["last"] + s["handles"][1]
        s.setdefault("hide_underway", False)
        s.setdefault("exposure", 0.0)
        s.setdefault("post", {})
        if s.get("still"):
            s.setdefault("lens", STILL[s["still"]][2])
        f += n
    assert f - 1 == FILM_FRAMES, f


_assign_frames()
BY_NAME = {s["name"]: s for s in SHOTS}
# what gets rendered per shot (own frames + dissolve handles), for render_film.py and scripts/remote/make_plan.py
PLAN = [(s["name"], s["render_first"], s["render_last"]) for s in SHOTS]
RENDER_FRAMES = sum(b - a + 1 for _n, a, b in PLAN)       # 1464


def shot_of_frame(frame):
    for s in SHOTS:
        if s["first"] <= frame <= s["last"]:
            return s
    return None


# ------------------------------------------------------------------------------ path maths
def _catmull(pts, n=2000):
    """Dense centripetal Catmull-Rom samples through pts (end tangents by reflection)."""
    P = [Vector(p) for p in pts]
    if len(P) == 1:
        return [P[0].copy(), P[0].copy()]
    P = [P[0] + (P[0] - P[1])] + P + [P[-1] + (P[-1] - P[-2])]
    out = []
    segs = len(P) - 3
    m = max(2, n // segs)
    for i in range(segs):
        p0, p1, p2, p3 = P[i:i + 4]

        def tj(ti, a, b):
            return ti + max((b - a).length, 1e-6) ** 0.5
        t0 = 0.0
        t1 = tj(t0, p0, p1)
        t2 = tj(t1, p1, p2)
        t3 = tj(t2, p2, p3)
        for k in range(m + (1 if i == segs - 1 else 0)):
            t = t1 + (t2 - t1) * k / m
            a1 = p0 * ((t1 - t) / (t1 - t0)) + p1 * ((t - t0) / (t1 - t0))
            a2 = p1 * ((t2 - t) / (t2 - t1)) + p2 * ((t - t1) / (t2 - t1))
            a3 = p2 * ((t3 - t) / (t3 - t2)) + p3 * ((t - t2) / (t3 - t2))
            b1 = a1 * ((t2 - t) / (t2 - t0)) + a2 * ((t - t0) / (t2 - t0))
            b2 = a2 * ((t3 - t) / (t3 - t1)) + a3 * ((t - t1) / (t3 - t1))
            out.append(b1 * ((t2 - t) / (t2 - t1)) + b2 * ((t - t1) / (t2 - t1)))
    return out


def _arclen_sampler(pts):
    """at(s): point at arc-length fraction s (s outside 0..1 extrapolates along the end tangent)."""
    S = _catmull(pts)
    L = [0.0]
    for a, b in zip(S, S[1:]):
        L.append(L[-1] + (b - a).length)
    tot = L[-1]

    def at(s):
        if tot < 1e-9:
            return S[0].copy()
        if s < 0.0 or s > 1.0:
            a, b = (S[0], S[1]) if s < 0.0 else (S[-2], S[-1])
            tan = (b - a).normalized() if (b - a).length > 1e-9 else Vector()
            base = S[0] if s < 0.0 else S[-1]
            return base + tan * ((s if s < 0.0 else s - 1.0) * tot)
        d = s * tot
        lo, hi = 0, len(L) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if L[mid] <= d:
                lo = mid
            else:
                hi = mid
        f = 0.0 if L[hi] == L[lo] else (d - L[lo]) / (L[hi] - L[lo])
        return S[lo].lerp(S[hi], f)
    return at, tot


def _velocity(t, e):
    if e <= 0.0:
        return 1.0
    if t < e:
        return 0.5 - 0.5 * math.cos(math.pi * t / e)
    if t > 1.0 - e:
        return 0.5 - 0.5 * math.cos(math.pi * (1.0 - t) / e)
    return 1.0


def _ease(e, n=4000):
    """s(t): progress 0..1 for move time t (0..1), eased; outside 0..1 continues at the end velocity."""
    acc = [0.0]
    for i in range(n):
        acc.append(acc[-1] + _velocity((i + 0.5) / n, e))
    tot = acc[-1]
    acc = [a / tot for a in acc]
    v_end = _velocity(0.0, e) * n / tot          # ds/dt at the ends (0 when eased)

    def s(t):
        if t <= 0.0:
            return t * v_end
        if t >= 1.0:
            return 1.0 + (t - 1.0) * v_end
        x = t * n
        i = int(x)
        return acc[i] + (acc[min(i + 1, n)] - acc[i]) * (x - i)
    return s


def camera_frames(shot):
    """[(frame, location, aim)] for frames render_first-1 .. render_last+1 of the shot (handles included;
    outside first..last the move continues at its end velocity)."""
    s = BY_NAME[shot] if isinstance(shot, str) else shot
    pos, _pl = _arclen_sampler(s["pos"])
    aim, _al = _arclen_sampler(s["aim"])
    ease = _ease(s["ease"])
    n_move = (s["last"] - s["first"] + 1) - s["hold"]
    out = []
    for f in range(s["render_first"] - 1, s["render_last"] + 2):
        t = (f - s["first"]) / max(1, n_move - 1)
        if s["hold"] and t > 1.0:
            t = 1.0
        u = ease(t)
        out.append((f, pos(u), aim(u)))
    return out


def path_stats(shot):
    fr = camera_frames(shot)
    sp = [(b[1] - a[1]).length * FPS for a, b in zip(fr[1:-1], fr[2:-1])]
    turn = []
    for a, b in zip(fr[1:-1], fr[2:-1]):
        da = (a[2] - a[1]).normalized()
        db = (b[2] - b[1]).normalized()
        turn.append(math.degrees(da.angle(db, 0.0)) * FPS)
    length = sum((b[1] - a[1]).length for a, b in zip(fr[1:-1], fr[2:-1]))
    zs = [p[1].z for p in fr[1:-1]]
    return dict(length=length, vmax=max(sp) if sp else 0.0, turn_max=max(turn) if turn else 0.0,
                z_min=min(zs), z_max=max(zs))


# ------------------------------------------------------------------------------ the under-way boat + wake
UNDERWAY_COLL = "AST_CenterConsole_Underway"
WAKE_A = (86.0, 135.0)          # bow end of the wake capsule (boat at 78, 132)
WAKE_B = (10.0, 104.0)          # where the baked wake foam/aeration fades out (measured on the Water mesh)
WAKE_W0, WAKE_WK = 3.0, 0.35    # half width = W0 + WK * distance behind the bow (Kelvin spread)


def wake_points():
    a, b = Vector(WAKE_A + (0.0,)), Vector(WAKE_B + (0.0,))
    ax = (b - a)
    L = ax.length
    ax.normalize()
    perp = Vector((ax.y, -ax.x, 0.0))
    pts = [Vector((78.0, 132.0, 1.5))]
    u = 0.0
    while u <= L:
        w = WAKE_W0 + WAKE_WK * u
        c = a + ax * u
        pts += [c, c + perp * w, c - perp * w]
        u += 6.0
    return pts


def _in_view(cam_loc, cam_rot_q, lens, sensor_w, aspect, p, margin=0.0):
    d = cam_rot_q.inverted() @ (p - cam_loc)
    if d.z >= -0.1:
        return False
    x = d.x / -d.z * lens / sensor_w
    y = d.y / -d.z * lens / (sensor_w / aspect)
    return abs(x) <= 0.5 + margin and abs(y) <= 0.5 + margin


def wake_check(shot, aspect=16 / 9):
    """Frames on which the boat or any wake sample is in frame closer than 250 m (occlusion ignored)."""
    s = BY_NAME[shot] if isinstance(shot, str) else shot
    pts = wake_points()
    bad = []
    for f, p, a in camera_frames(s)[1:-1]:
        q = (a - p).to_track_quat("-Z", "Y")
        for w in pts:
            if (w - p).length < WAKE_LIMIT_M and _in_view(p, q, s["lens"], 36.0, aspect, w, 0.02):
                bad.append(f)
                break
    ok = s["hide_underway"] or len(bad) < WAKE_LIMIT_FRAMES
    return dict(frames_in_view=len(bad), hidden=s["hide_underway"], ok=ok,
                first=bad[0] if bad else None, last=bad[-1] if bad else None)


def _wake_mask_nodes(mat):
    """Insert (once) factor * (1 - on * capsule_mask) after M_Water's wfoam / waer attributes."""
    nt = mat.node_tree
    on = nt.nodes.get("FILM_wake_on")
    if on is not None:
        return on
    N, L = nt.nodes, nt.links
    on = N.new("ShaderNodeValue")
    on.name = on.label = "FILM_wake_on"
    on.outputs[0].default_value = 0.0
    geo = N.new("ShaderNodeNewGeometry")
    a = Vector(WAKE_A + (0.0,))
    b = Vector(WAKE_B + (0.0,))
    ax = (b - a)
    length = ax.length
    ax.normalize()
    perp = Vector((ax.y, -ax.x, 0.0))

    def vm(op, x, y=None):
        n = N.new("ShaderNodeVectorMath")
        n.operation = op
        L.new(x, n.inputs[0])
        if isinstance(y, (tuple, Vector)):
            n.inputs[1].default_value = tuple(y)
        elif y is not None:
            L.new(y, n.inputs[1])
        return n.outputs["Value"] if op in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else n.outputs["Vector"]

    def m(op, x, y=None, z=None):
        n = N.new("ShaderNodeMath")
        n.operation = op
        for i, v in enumerate((x, y, z)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = float(v)
            else:
                L.new(v, n.inputs[i])
        return n.outputs[0]

    def ramp(x, a0, a1, b0, b1):
        n = N.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        n.clamp = True
        L.new(x, n.inputs["Value"])
        n.inputs["From Min"].default_value = a0
        n.inputs["From Max"].default_value = a1
        n.inputs["To Min"].default_value = b0
        n.inputs["To Max"].default_value = b1
        return n.outputs["Result"]

    rel = vm("SUBTRACT", geo.outputs["Position"], tuple(a))
    u = vm("DOT_PRODUCT", rel, tuple(ax))
    v = m("ABSOLUTE", vm("DOT_PRODUCT", rel, tuple(perp)))
    w = m("MULTIPLY_ADD", u, WAKE_WK, WAKE_W0)
    d = m("SUBTRACT", v, w)
    m1 = ramp(d, 0.0, 5.0, 1.0, 0.0)
    m2 = ramp(u, -6.0, 0.0, 0.0, 1.0)
    m3 = ramp(u, length, length + 10.0, 1.0, 0.0)
    mask = m("MULTIPLY", m("MULTIPLY", m1, m2), m3)
    keep = m("SUBTRACT", 1.0, m("MULTIPLY", mask, on.outputs[0]))
    for n in list(N):
        if n.type == "ATTRIBUTE" and n.attribute_name in ("wfoam", "waer"):
            out = n.outputs["Fac"] if "Fac" in n.outputs else n.outputs["Factor"]
            targets = [lk.to_socket for lk in out.links]
            mul = N.new("ShaderNodeMath")
            mul.operation = "MULTIPLY"
            mul.name = mul.label = "FILM_wakemask_" + n.attribute_name
            L.new(out, mul.inputs[0])
            L.new(keep, mul.inputs[1])
            for t in targets:
                L.new(mul.outputs[0], t)
    return on


_UNDERWAY_STATE = {}


def set_underway_hidden(hidden):
    """Hide/restore the under-way boat and mask/unmask its baked wake (runtime only)."""
    coll = bpy.data.collections.get(UNDERWAY_COLL)
    n = 0
    obs = []

    def walk(c):                       # explicit walk: Collection.all_objects can be stale headless
        obs.extend(c.objects)
        for ch in c.children:
            walk(ch)
    if coll:
        walk(coll)
        for ob in obs:
            if ob.name not in _UNDERWAY_STATE:
                _UNDERWAY_STATE[ob.name] = ob.hide_render
            ob.hide_render = True if hidden else _UNDERWAY_STATE[ob.name]
            n += 1
    mat = bpy.data.materials.get("M_Water")
    if mat and mat.node_tree:
        if hidden or mat.node_tree.nodes.get("FILM_wake_on"):
            _wake_mask_nodes(mat).outputs[0].default_value = 1.0 if hidden else 0.0
    return n


# ------------------------------------------------------------------------------ camera rig
def _fcurves(action):
    fcs = getattr(action, "fcurves", None)
    if fcs is not None:
        return list(fcs)
    out = []                                # Blender 5 layered actions
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for cb in strip.channelbags:
                out += list(cb.fcurves)
    return out


def _film_camera(scene):
    cam = bpy.data.objects.get(CAM_NAME)
    if cam is None or cam.type != "CAMERA":
        cd = bpy.data.cameras.new(CAM_NAME)
        cam = bpy.data.objects.new(CAM_NAME, cd)
    if cam.name not in scene.collection.objects:
        scene.collection.objects.link(cam)
    return cam


def _copy_lens(cam, s):
    cd = cam.data
    still = bpy.data.objects.get(s["still"]) if s.get("still") else None
    cd.type = "PERSP"
    cd.sensor_fit = "AUTO"
    cd.sensor_width = 36.0
    cd.shift_x = cd.shift_y = 0.0
    cd.clip_start = 0.1
    cd.clip_end = 100000.0
    cd.lens = float(s["lens"])
    cd.dof.focus_object = None
    cd.dof.use_dof = False
    if still is not None and still.type == "CAMERA":
        sd = still.data
        cd.lens = sd.lens
        cd.sensor_width = sd.sensor_width
        cd.sensor_fit = sd.sensor_fit
        cd.clip_start = sd.clip_start
        cd.clip_end = sd.clip_end
        if sd.dof.use_dof:
            cd.dof.use_dof = True
            cd.dof.aperture_fstop = sd.dof.aperture_fstop
            if sd.dof.focus_object is not None:
                cd.dof.focus_distance = (sd.dof.focus_object.matrix_world.translation - still.location).length
            else:
                cd.dof.focus_distance = sd.dof.focus_distance
        drift = (still.location - Vector(STILL[s["still"]][0])).length
        if drift > 0.05:
            print("[film_shots] WARNING %s moved %.2f m from the shot table" % (s["still"], drift), flush=True)


def key_camera(cam, s):
    if cam.animation_data and cam.animation_data.action:
        act = cam.animation_data.action
        cam.animation_data.action = None
        if act.users == 0:
            bpy.data.actions.remove(act)
    cam.rotation_mode = "XYZ"
    prev = None
    for f, p, a in camera_frames(s):
        cam.location = p
        e = (a - p).to_track_quat("-Z", "Y").to_euler("XYZ", prev) if prev else (a - p).to_track_quat("-Z", "Y").to_euler()
        cam.rotation_euler = e
        prev = e.copy()
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
    for fc in _fcurves(cam.animation_data.action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.extrapolation = "CONSTANT"


def setup_shot(scene, name, water=True, motion_blur=True):
    """Create/update CAM_Film for shot `name`, set its time of day (asm_time) and install water_anim.
    Returns a dict for logging. Leaves resolution/samples to the caller (set_time resets samples)."""
    import asm_config
    import asm_time
    s = BY_NAME[name]
    asm_config.SKY_MODE[s["time"]] = s["sky"]
    if bpy.context.scene != scene:
        raise RuntimeError("setup_shot works on the context scene (asm_time.set_time uses it)")
    asm_time.set_time(s["time"])
    scene.view_settings.exposure = scene.view_settings.exposure + float(s["exposure"])
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.frame_start, scene.frame_end = s["render_first"], s["render_last"]
    scene.render.use_motion_blur = bool(motion_blur)
    scene.render.motion_blur_shutter = 0.5
    cam = _film_camera(scene)
    _copy_lens(cam, s)
    key_camera(cam, s)
    scene.camera = cam
    n_boat = set_underway_hidden(s["hide_underway"])
    winfo = None
    if water:
        import water_anim
        winfo = water_anim.install(scene, fps=FPS, speed=1.0)
    scene.frame_set(s["first"])
    st = path_stats(s)
    return dict(shot=name, time=s["time"], sky=s["sky"], first=s["first"], last=s["last"],
                exposure=round(scene.view_settings.exposure, 3), lens=cam.data.lens,
                dof=(round(cam.data.dof.aperture_fstop, 1), round(cam.data.dof.focus_distance, 2)) if cam.data.dof.use_dof else None,
                hide_underway=s["hide_underway"], underway_objects=n_boat,
                water=(len(winfo.get("materials", [])) if winfo else 0),
                path_m=round(st["length"], 2), vmax=round(st["vmax"], 2), turn_max_deg_s=round(st["turn_max"], 2),
                z=(round(st["z_min"], 2), round(st["z_max"], 2)))


# ------------------------------------------------------------------------------ geometry clearance
_DIRS = [Vector(d).normalized() for d in [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1),
                                           (1, 1, 0), (1, -1, 0), (-1, 1, 0), (-1, -1, 0),
                                           (1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1),
                                           (1, 0, -1), (-1, 0, -1), (0, 1, -1), (0, -1, -1)]]


def clearance_check(scene, name, step=4, probe=3.0):
    """Ray-cast around the camera every `step` frames and along each step of the path.
    Returns min clearance (m, capped at probe), the nearest object and any crossings."""
    s = BY_NAME[name]
    dg = bpy.context.evaluated_depsgraph_get()
    fr = camera_frames(s)[1:-1]
    best = (probe, None, None)
    cross = []
    prev = None
    for i, (f, p, _a) in enumerate(fr):
        if prev is not None:
            seg = p - prev
            if seg.length > 1e-6:
                hit, loc, _n, _i, ob, _m = scene.ray_cast(dg, prev, seg.normalized(), distance=seg.length)
                if hit:
                    cross.append((f, ob.name if ob else "?"))
        prev = p.copy()
        if i % step and i != len(fr) - 1:
            continue
        for d in _DIRS:
            hit, loc, _n, _i, ob, _m = scene.ray_cast(dg, p, d, distance=probe)
            if hit:
                dist = (loc - p).length
                if dist < best[0]:
                    best = (dist, ob.name if ob else "?", f)
    return dict(min_clear=round(best[0], 2), nearest=best[1], at_frame=best[2], crossings=cross[:5],
                n_cross=len(cross))
