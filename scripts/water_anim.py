"""Little Heron Key - animate the water surface for flythroughs (runtime only, nothing is saved).

    import sys; sys.path.insert(0, "<ROOT>/scripts")
    import water_anim
    info = water_anim.install(bpy.context.scene, fps=24, speed=1.0)

Works on any open scene that contains the terrain build's `M_Water` (and `M_Terrain`) materials,
e.g. assets/terrain.blend or the assembled scene/keys_scene.blend. It edits the node trees in
memory and drives node inputs with simple `frame` expressions (Blender's simple-expression
evaluator: no Python auto-execution needed, deterministic per frame in headless Cycles).
Do not save the file afterwards if the stills must stay untouched; `speed=0` does nothing.

What moves (all multiplied by `speed`; wind toward bearing WIND_TO):
  * every slope-map octave of M_Water scrolls along the wind at its deep-water phase speed
    c = sqrt(g * lambda / 2 pi), lambda = 0.72 x tile size (peak of the tile's slope spectrum):
      tile 41 m (ocean swell)  6.8 m/s | 8 m  3.0 m/s | 2.9 m  1.8 m/s | 0.85 m (near octave) 1.0 m/s
  * the 8 m, 2.9 m and 0.85 m octaves each get a second copy (1.17x tile, rotated, own heading
    +25 / -30 / +35 deg from the wind, own phase speed); the pair interferes, so the surface
    never reads as one rigid scrolling texture and no octave repeats in time within 20 s
  * a very small swell-scale normal perturbation (14 m tile, slope 0.012) drifts at 4 m/s, so
    the baked mesh swell gets a slow large-scale breathing of the reflections
  * M_Terrain caustics: the three caustic networks drift (0.8 / 0.6 / 0.5 m/s at wind, +40,
    -30 deg) and their domain warp evolves (4D noise, W at 0.25 / 0.5 per second): they slide
    and breathe slowly in step with the surface
  * unchanged: shoreline foam, lace, the baked boat wake (mesh + wfoam/waer), water colour
"""
import math
import bpy

G = 9.81
WIND_TO = 290.0              # bearing the wind waves travel toward (matches build_terrain.WIND_TO)
LAMBDA_PER_TILE = 0.72       # dominant slope wavelength of the FFT tile, as a fraction of its size
COPY = {  # tile size (m) -> (copy tile factor, copy rotation offset deg, copy heading offset deg)
    8.0: (1.17, 31.0, 25.0),
    2.9: (1.17, -27.0, -30.0),
    0.85: (1.17, 40.0, 35.0),
}
SWELL_TILE, SWELL_ROT, SWELL_SLOPE = 14.0, 47.0, 0.012
CATPAW_SPEED = 3.0           # m/s: wind-slick / cat's-paw patches drift with the breeze (reads from the air)
CAUSTIC_DRIFT = [(0.8, 0.0), (0.6, 40.0), (0.5, -30.0)]   # (m/s, heading offset deg) per network
CAUSTIC_WARP_RATE = [0.25, 0.5]                          # noise W units per second
TAG = "water_anim"


def _phase_speed(tile):
    lam = LAMBDA_PER_TILE * tile
    return math.sqrt(G * lam / (2.0 * math.pi))


def _wind_vec(heading_offset_deg=0.0):
    b = math.radians(WIND_TO)
    x, y = math.sin(b), math.cos(b)
    a = math.radians(heading_offset_deg)
    return (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a))


def _rot(v, deg):
    """Vector Rotate node, Z axis, not inverted: counter-clockwise by deg."""
    a = math.radians(deg)
    return (v[0] * math.cos(a) - v[1] * math.sin(a), v[0] * math.sin(a) + v[1] * math.cos(a))


def _drive(sock, index, base, per_frame):
    fc = sock.driver_add("default_value", index) if index is not None else sock.driver_add("default_value")
    d = fc.driver
    d.type = "SCRIPTED"
    d.expression = "%.6f+(%.9f)*frame" % (base, per_frame) if per_frame else "%.6f" % base
    for m in list(fc.modifiers):
        fc.modifiers.remove(m)
    return d.is_simple_expression


def _drive_offset(sock, base, vel_tex, fps, speed):
    """sock: 3-vector offset. Pattern coordinate = R*P/size + off; drift = -vel_tex per second."""
    ok = True
    for i in range(2):
        ok &= _drive(sock, i, base[i], -vel_tex[i] * speed / fps)
    return ok


def _slope_texnodes(nt):
    return [n for n in nt.nodes if n.type == "TEX_IMAGE" and n.image is not None
            and n.image.name.startswith("T_WaterSlopes")]


def _src(sock):
    return sock.links[0].from_node if sock.is_linked else None


def _anim_water(mat, fps, speed, info):
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    ok = True
    pos_sock = None
    for tex in _slope_texnodes(nt):
        mac = _src(tex.inputs["Vector"])
        if mac is None or mac.type != "VECT_MATH" or mac.operation != "MULTIPLY_ADD":
            continue
        rotn = _src(mac.inputs[0])
        rot = math.degrees(rotn.inputs["Angle"].default_value) if rotn is not None and rotn.type == "VECT_ROTATE" else 0.0
        if rotn is not None and rotn.inputs["Vector"].is_linked:
            pos_sock = rotn.inputs["Vector"].links[0].from_socket
        size = 1.0 / mac.inputs[1].default_value[0]
        c = _phase_speed(size)
        v = _rot(tuple(x * c for x in _wind_vec()), rot)
        base = tuple(mac.inputs[2].default_value)
        ok &= _drive_offset(mac.inputs[2], base, (v[0] / size, v[1] / size), fps, speed)
        info["layers"].append(dict(tile_m=round(size, 2), speed_mps=round(c * speed, 2), heading=WIND_TO))
        key = min(COPY, key=lambda k: abs(k - size))
        if abs(key - size) > 0.05 * key or pos_sock is None:
            continue
        # ---- second copy of this octave: other size, rotation and heading
        f_size, d_rot, d_head = COPY[key]
        sep = tex.outputs["Color"].links[0].to_node
        comb = sep.outputs[0].links[0].to_node
        rinv = comb.outputs[0].links[0].to_node
        consumers = [(l.to_socket) for l in rinv.outputs[0].links]
        s2, r2 = size * f_size, rot + d_rot
        rc = N.new("ShaderNodeVectorRotate"); rc.rotation_type = "Z_AXIS"
        rc.inputs["Angle"].default_value = math.radians(r2)
        L.new(pos_sock, rc.inputs["Vector"])
        m2 = N.new("ShaderNodeVectorMath"); m2.operation = "MULTIPLY_ADD"
        L.new(rc.outputs[0], m2.inputs[0])
        m2.inputs[1].default_value = (1.0 / s2, 1.0 / s2, 0.0)
        m2.inputs[2].default_value = (0.29 + 0.1 * d_rot / 40.0, 0.47, 0.0)
        t2 = N.new("ShaderNodeTexImage"); t2.image = tex.image
        t2.interpolation = tex.interpolation; t2.extension = "REPEAT"
        L.new(m2.outputs[0], t2.inputs["Vector"])
        sp2 = N.new("ShaderNodeSeparateColor"); L.new(t2.outputs["Color"], sp2.inputs[0])
        cb2 = N.new("ShaderNodeCombineXYZ")
        L.new(sp2.outputs[0], cb2.inputs[0]); L.new(sp2.outputs[1], cb2.inputs[1])
        ri2 = N.new("ShaderNodeVectorRotate"); ri2.rotation_type = "Z_AXIS"; ri2.invert = True
        ri2.inputs["Angle"].default_value = math.radians(r2)
        L.new(cb2.outputs[0], ri2.inputs["Vector"])
        add = N.new("ShaderNodeVectorMath"); add.operation = "ADD"
        L.new(rinv.outputs[0], add.inputs[0]); L.new(ri2.outputs[0], add.inputs[1])
        sc = N.new("ShaderNodeVectorMath"); sc.operation = "SCALE"
        sc.inputs["Scale"].default_value = 1.0 / math.sqrt(2.0)
        L.new(add.outputs[0], sc.inputs[0])
        for s in consumers:
            L.new(sc.outputs[0], s)
        c2 = _phase_speed(s2)
        v2 = _rot(tuple(x * c2 for x in _wind_vec(d_head)), r2)
        ok &= _drive_offset(m2.inputs[2], tuple(m2.inputs[2].default_value), (v2[0] / s2, v2[1] / s2), fps, speed)
        info["layers"].append(dict(tile_m=round(s2, 2), speed_mps=round(c2 * speed, 2), heading=WIND_TO + d_head, copy=True))
    # ---- cat's paws: the rippled / glassy patches (55 m and 260 m noises) drift downwind
    vcp = tuple(x * CATPAW_SPEED for x in _wind_vec(8.0))
    n_cp = 0
    for n in list(N):
        if n.type != "TEX_NOISE" or not n.inputs["Vector"].is_linked:
            continue
        src = n.inputs["Vector"].links[0].from_node
        fs = n.inputs["Vector"].links[0].from_socket
        if src.type == "VECT_MATH" and src.operation == "MULTIPLY" and not src.inputs[1].is_linked:
            sx, sy, _ = src.inputs[1].default_value
            if not (0.005 < sx < 0.03 and sy > 1.5 * sx):          # the stretched 55 m cat's-paw noise only
                continue
            rnode = _src(src.inputs[0])
            rot = math.degrees(rnode.inputs["Angle"].default_value) if rnode is not None and rnode.type == "VECT_ROTATE" else 0.0
            vr = _rot(vcp, rot)
            vt = (vr[0] * sx, vr[1] * sy)
        elif src.type == "NEW_GEOMETRY" and n.inputs["Scale"].default_value < 0.01:   # the 260 m noise
            vt = vcp
        else:
            continue
        a = N.new("ShaderNodeVectorMath"); a.operation = "ADD"
        L.new(fs, a.inputs[0]); L.new(a.outputs[0], n.inputs["Vector"])
        ok &= _drive_offset(a.inputs[1], (0.0, 0.0, 0.0), vt, fps, speed)
        n_cp += 1
    info["catpaws"] = dict(noises=n_cp, speed_mps=CATPAW_SPEED * speed, heading=WIND_TO + 8.0)
    # ---- swell-scale breathing: tiny moving normal perturbation added to the slope sum
    sub = next((n for n in N if n.type == "VECT_MATH" and n.operation == "SUBTRACT" and n.inputs[0].is_linked
                and n.inputs[0].links[0].from_node.type == "NEW_GEOMETRY"
                and n.inputs[0].links[0].from_socket.name == "Normal"), None)
    texs = _slope_texnodes(nt)
    if sub is not None and pos_sock is not None and texs and sub.inputs[1].is_linked:
        old = sub.inputs[1].links[0].from_socket
        rc = N.new("ShaderNodeVectorRotate"); rc.rotation_type = "Z_AXIS"
        rc.inputs["Angle"].default_value = math.radians(SWELL_ROT)
        L.new(pos_sock, rc.inputs["Vector"])
        m3 = N.new("ShaderNodeVectorMath"); m3.operation = "MULTIPLY_ADD"
        L.new(rc.outputs[0], m3.inputs[0])
        m3.inputs[1].default_value = (1.0 / SWELL_TILE, 1.0 / SWELL_TILE, 0.0)
        m3.inputs[2].default_value = (0.61, 0.17, 0.0)
        t3 = N.new("ShaderNodeTexImage"); t3.image = texs[0].image; t3.extension = "REPEAT"; t3.interpolation = "Linear"
        L.new(m3.outputs[0], t3.inputs["Vector"])
        sp3 = N.new("ShaderNodeSeparateColor"); L.new(t3.outputs["Color"], sp3.inputs[0])
        cb3 = N.new("ShaderNodeCombineXYZ")
        L.new(sp3.outputs[0], cb3.inputs[0]); L.new(sp3.outputs[1], cb3.inputs[1])
        ri3 = N.new("ShaderNodeVectorRotate"); ri3.rotation_type = "Z_AXIS"; ri3.invert = True
        ri3.inputs["Angle"].default_value = math.radians(SWELL_ROT)
        L.new(cb3.outputs[0], ri3.inputs["Vector"])
        s3 = N.new("ShaderNodeVectorMath"); s3.operation = "SCALE"
        s3.inputs["Scale"].default_value = SWELL_SLOPE
        L.new(ri3.outputs[0], s3.inputs[0])
        a3 = N.new("ShaderNodeVectorMath"); a3.operation = "ADD"
        L.new(old, a3.inputs[0]); L.new(s3.outputs[0], a3.inputs[1])
        L.new(a3.outputs[0], sub.inputs[1])
        c3 = _phase_speed(SWELL_TILE)
        v3 = _rot(tuple(x * c3 for x in _wind_vec(-12.0)), SWELL_ROT)
        ok &= _drive_offset(m3.inputs[2], (0.61, 0.17, 0.0), (v3[0] / SWELL_TILE, v3[1] / SWELL_TILE), fps, speed)
        info["swell"] = dict(tile_m=SWELL_TILE, slope=SWELL_SLOPE, speed_mps=round(c3 * speed, 2))
    return ok


def _anim_caustics(mat, fps, speed, info):
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    ok = True
    vors = [n for n in N if n.type == "TEX_VORONOI" and n.feature == "DISTANCE_TO_EDGE" and n.voronoi_dimensions == "2D"]
    vors.sort(key=lambda n: -n.inputs["Scale"].default_value)   # finest network first
    for k, vn in enumerate(vors):
        spd, dh = CAUSTIC_DRIFT[min(k, len(CAUSTIC_DRIFT) - 1)]
        vw = tuple(x * spd for x in _wind_vec(dh))
        src = _src(vn.inputs["Vector"])
        if src is not None and src.type == "VECT_MATH" and src.operation == "ADD" and not src.inputs[1].is_linked:
            prev = _src(src.inputs[0])
            rot = math.degrees(prev.inputs["Angle"].default_value) if prev is not None and prev.type == "VECT_ROTATE" else 0.0
            v = _rot(vw, rot)
            ok &= _drive_offset(src.inputs[1], tuple(src.inputs[1].default_value), v, fps, speed)
        else:
            from_sock = vn.inputs["Vector"].links[0].from_socket if vn.inputs["Vector"].is_linked else None
            a = N.new("ShaderNodeVectorMath"); a.operation = "ADD"
            if from_sock is not None:
                L.new(from_sock, a.inputs[0])
            L.new(a.outputs[0], vn.inputs["Vector"])
            ok &= _drive_offset(a.inputs[1], (0.0, 0.0, 0.0), vw, fps, speed)
        info["caustics"].append(dict(network=k, speed_mps=round(spd * speed, 2), heading=WIND_TO + dh))
    # domain warp of the caustic positions: the two noises whose Color output warps them
    warps = []
    for n in N:
        if n.type == "TEX_NOISE" and n.outputs["Color"].is_linked and n.inputs["Vector"].is_linked:
            s = n.inputs["Vector"].links[0].from_node
            if s.type == "VECT_MATH" and s.operation == "MULTIPLY" and tuple(s.inputs[1].default_value)[:3] == (1.0, 1.0, 0.0):
                warps.append(n)
    warps.sort(key=lambda n: n.inputs["Scale"].default_value)
    for k, n in enumerate(warps[:2]):
        n.noise_dimensions = "4D"
        rate = CAUSTIC_WARP_RATE[min(k, len(CAUSTIC_WARP_RATE) - 1)]
        ok &= _drive(n.inputs["W"], None, 0.37 * (k + 1), rate * speed / fps)
        info["caustic_warp"].append(dict(scale=round(n.inputs["Scale"].default_value, 3), w_per_s=rate * speed))
    return ok


def install(scene=None, fps=24, speed=1.0):
    """Animate the water/caustics of the open file. Returns a dict describing what moves."""
    scene = scene or bpy.context.scene
    info = dict(speed=speed, fps=fps, wind_to=WIND_TO, layers=[], caustics=[], caustic_warp=[], swell=None,
                materials=[], simple_expressions=True)
    if not speed:
        info["skipped"] = "speed=0: nothing changed"
        return info
    for mat in bpy.data.materials:
        nt = mat.node_tree if mat.use_nodes else None
        if nt is None or nt.get(TAG):
            continue
        if _slope_texnodes(nt):
            info["simple_expressions"] &= _anim_water(mat, fps, speed, info)
            nt[TAG] = 1
            info["materials"].append(mat.name)
        elif any(n.type == "ATTRIBUTE" and n.attribute_name == "cov_a" for n in nt.nodes):
            info["simple_expressions"] &= _anim_caustics(mat, fps, speed, info)
            nt[TAG] = 1
            info["materials"].append(mat.name)
    scene.render.fps = int(fps)
    return info
