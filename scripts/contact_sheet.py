"""Material contact sheet (run inside Blender after build_lib_materials.py).
Grid: each cell = 1 m bevelled cube + 0.5 m sphere on a neutral floor; tintables twice (two pastels);
waterline materials also get a 2 x 3 m wall standing in water (z -1.5 .. +1.5)."""
import bpy, math, bmesh

CS = 'CS_'  # object prefix
PASTELS = [(0.40, 0.72, 0.74, 1), (0.92, 0.55, 0.42, 1)]  # seafoam, coral-peach (linear)
TINTABLE = {'M_Wood_Painted', 'M_Metal_Painted', 'M_Plastic_Tint', 'M_Stucco_Painted'}
WATERLINE = ['M_Concrete_New', 'M_Concrete_Old', 'M_Wood_Pile', 'M_Coral_Rock', 'M_Metal_Rust', 'M_Fiberglass_White']
ORDER = ['M_Sand_Beach', 'M_Limestone_Gravel', 'M_Coral_Rock', 'M_Asphalt', 'M_Concrete_New', 'M_Concrete_Old',
         'M_Wood_Dock', 'M_Wood_Dock_Y', 'M_Wood_Pile', 'M_Bark_Palm', 'M_Thatch', 'M_Rope',
         'M_Metal_Corrugated', 'M_Metal_Corrugated_X', 'M_Metal_Galvanized', 'M_Metal_Rust', 'M_Chrome', 'M_Rubber',
         'M_Glass_Window', 'M_Fiberglass_White',
         'M_Wood_Painted', 'M_Metal_Painted', 'M_Plastic_Tint', 'M_Stucco_Painted']
PER_ROW = 6
DX, DY = 3.2, 6.5
Z0 = 1.5  # grid floor height (dry land), so world-height weathering shows the dry look


def clear():
    for o in list(bpy.data.objects):
        if o.name.startswith(CS):
            bpy.data.objects.remove(o, do_unlink=True)


def mesh_obj(name, bm, mat, loc, color=(1, 1, 1, 1)):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.location = loc
    o.color = color
    if mat:
        me.materials.append(mat)
    return o


def bevel_box(sx, sy, sz, bev=0.02):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx; v.co.y *= sy; v.co.z *= sz
    bmesh.ops.bevel(bm, geom=list(bm.edges) + list(bm.verts), offset=bev, segments=3, affect='EDGES', profile=0.5)
    return bm


def sphere(r=0.5):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=r)
    return bm


def simple_mat(name, col, rough, alpha=1.0, transmission=0.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    nt = m.node_tree
    p = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED') if any(n.type == 'BSDF_PRINCIPLED' for n in nt.nodes) else None
    if p is None:
        nt.nodes.clear()
        p = nt.nodes.new('ShaderNodeBsdfPrincipled')
        o = nt.nodes.new('ShaderNodeOutputMaterial')
        nt.links.new(p.outputs[0], o.inputs[0])
    p.inputs['Base Color'].default_value = col
    p.inputs['Roughness'].default_value = rough
    p.inputs['Alpha'].default_value = alpha
    p.inputs['Transmission Weight'].default_value = transmission
    return m


def build():
    clear()
    floor_m = simple_mat('CS_Floor', (0.18, 0.18, 0.18, 1), 0.7)
    water_m = simple_mat('CS_Water', (0.02, 0.07, 0.075, 1), 0.04, alpha=0.5)
    cells = []
    for name in ORDER:
        if name in TINTABLE:
            for c in PASTELS:
                cells.append((name, c))
        else:
            cells.append((name, (1, 1, 1, 1)))
    rows = math.ceil(len(cells) / PER_ROW)
    for i, (name, col) in enumerate(cells):
        cx, cy = (i % PER_ROW) * DX, (i // PER_ROW) * DY
        m = bpy.data.materials[name]
        mesh_obj(f'{CS}Cube_{i:02d}_{name}', bevel_box(1, 1, 1), m, (cx - 0.65, cy, Z0 + 0.5), col)
        mesh_obj(f'{CS}Sphere_{i:02d}_{name}', sphere(0.5), m, (cx + 0.65, cy, Z0 + 0.5), col)
    # floor for the grid
    W = PER_ROW * DX + 4
    H = rows * DY + 4
    mesh_obj(f'{CS}Floor', bevel_box(W, H, 0.2, 0.01), floor_m, ((PER_ROW - 1) * DX / 2, (rows - 1) * DY / 2, Z0 - 0.1))
    # water basin south of the grid
    yw = -9.0
    n = len(WATERLINE)
    for j, name in enumerate(WATERLINE):
        mesh_obj(f'{CS}Wall_{name}', bevel_box(2.0, 0.3, 3.0, 0.02), bpy.data.materials[name], (j * DX, yw, 0.0))
    bx = (n - 1) * DX / 2
    mesh_obj(f'{CS}BasinFloor', bevel_box(n * DX + 4, 6, 0.2, 0.01), floor_m, (bx, yw, -1.7))
    mesh_obj(f'{CS}Water', bevel_box(n * DX + 4, 6, 0.02, 0.005), water_m, (bx, yw, -0.01))
    return cells


def setup_render(scene=None):
    s = scene or bpy.context.scene
    try:
        s.render.engine = 'CYCLES'
    except TypeError as e:
        print(e)
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = 'METAL'
    prefs.refresh_devices()
    for d in prefs.devices:
        d.use = d.type != 'CPU'
    s.cycles.device = 'GPU'
    s.cycles.samples = 64
    s.cycles.use_denoising = True
    s.cycles.use_adaptive_sampling = True
    s.render.resolution_x, s.render.resolution_y = 960, 540
    s.render.resolution_percentage = 100
    try:
        s.view_settings.view_transform = 'AgX'
    except TypeError as e:
        print('view transforms:', e)
    try:
        s.view_settings.look = 'AgX - Base Contrast'
    except TypeError:
        pass
    # world: physical sky without disc + sun lamp at bearing 215, elevation 58
    w = bpy.data.worlds.get('CS_World') or bpy.data.worlds.new('CS_World')
    s.world = w
    nt = w.node_tree
    nt.nodes.clear()
    sky = nt.nodes.new('ShaderNodeTexSky')
    try:
        sky.sky_type = 'MULTIPLE_SCATTERING'
    except TypeError as e:
        print(e)
    sky.sun_disc = False
    sky.sun_elevation = math.radians(58)
    sky.sun_rotation = math.radians(215)
    bg = nt.nodes.new('ShaderNodeBackground')
    bg.inputs['Strength'].default_value = 0.08
    out = nt.nodes.new('ShaderNodeOutputWorld')
    nt.links.new(sky.outputs[0], bg.inputs[0])
    nt.links.new(bg.outputs[0], out.inputs[0])
    sun = bpy.data.objects.get('CS_Sun')
    if sun is None:
        ld = bpy.data.lights.new('CS_Sun', 'SUN')
        sun = bpy.data.objects.new('CS_Sun', ld)
        s.collection.objects.link(sun)
    sun.data.energy = 4.5
    sun.data.angle = math.radians(0.53)
    sun.data.color = (1.0, 0.96, 0.9)
    b, e = math.radians(215), math.radians(58)
    d = (math.sin(b) * math.cos(e), math.cos(b) * math.cos(e), math.sin(e))  # toward the sun
    import mathutils
    sun.rotation_euler = mathutils.Vector(d).to_track_quat('Z', 'Y').to_euler()
    return sun


def camera(loc, target, lens=50):
    cam = bpy.data.objects.get('CS_Cam')
    if cam is None:
        cam = bpy.data.objects.new('CS_Cam', bpy.data.cameras.new('CS_Cam'))
        bpy.context.scene.collection.objects.link(cam)
    import mathutils
    cam.location = loc
    cam.rotation_euler = (mathutils.Vector(target) - mathutils.Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = lens
    bpy.context.scene.camera = cam
    return cam


def cell_pos(i):
    return (i % PER_ROW) * DX, (i // PER_ROW) * DY


def frame_cells(i0, i1, dist=5.0, lens=32):
    """camera from the south-south-west (sun behind-left) looking at cells i0..i1 (same row)"""
    xs = [cell_pos(i)[0] for i in range(i0, i1 + 1)]
    y = cell_pos(i0)[1]
    cx = (min(xs) + max(xs)) / 2
    return camera((cx - 0.15 * dist, y - dist, Z0 + 0.35 * dist), (cx, y, Z0 + 0.45), lens)


def frame_walls(j0, j1, dist=7.0, lens=40):
    cx = (j0 + j1) / 2 * DX
    return camera((cx - 0.1 * dist, -9.0 - dist, 1.2), (cx, -9.0, 0.0), lens)
