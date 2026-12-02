"""Little Heron Key - assembly tunables (all placements, densities, seeds, cameras, time presets).

Everything the art director may want to tweak lives here. Coordinates are world metres
(+X east, +Y north, Z up, sea level 0). Angles in degrees: `rot` = yaw about Z (0 = asset's
own front +Y unchanged), bearings are compass (0 = +Y, 90 = +X).
"""
import math

SEED = 6161

# --------------------------------------------------------------------------- asset files
FILES = {
    "terrain": "terrain.blend", "highway": "highway.blend", "viaduct": "viaduct.blend",
    "dock": "dock.blend", "shop": "shop.blend", "palms": "palms.blend", "veg": "vegetation.blend",
    "roadside": "roadside.blend", "props": "lib_props.blend", "marine": "marine.blend",
    "houses": "houses.blend", "pickup": "pickup.blend", "sky": "sky.blend",
}

# --------------------------------------------------------------------------- time presets
# sky.apply_sky mode per preset: 'hdri' (photographed Poly Haven skies, AD's preference),
# 'baked', 'volumetric', 'procedural'.
SKY_MODE = {"day": "hdri", "golden": "procedural", "dusk": "procedural"}   # final (coordinator, round 3); baked retired
SKY_KW = {("golden", "hdri"): dict(sky_scale=0.8)}                     # extra apply_sky kwargs per (time, mode)
# stops on top of sky.exposure(time, mode) (scene["sky_exposure"]); a number or {mode: stops}
EXPOSURE_OFFSET = {"day": 0.0, "golden": 0.0, "dusk": {"baked": -0.85, "hdri": -0.85, "procedural": 0.0}}
HAZE_ON = {"day": True, "golden": True, "dusk": True}
# LIGHTS_ON value per preset for every M_Emis_* material; NEON_DAY keeps neon signs alive by day.
LIGHTS_ON = {"day": 0.0, "golden": 0.4, "dusk": 1.0}
NEON_DAY = 0.12
NEON_KEYS = ("Neon",)
# LGT_* light collections: on/off and energy scale per preset (golden = weak)
LGT_ON = {"day": False, "golden": True, "dusk": True}
LGT_SCALE = {"day": 1.0, "golden": 0.3, "dusk": 1.0}
# per-material overrides of the LIGHTS_ON value (substring match, applied after the preset value)
LIGHTS_ON_OVERRIDE = {
    # dusk: bulbs must read from 250 m (sub-pixel emitters need radiance, the lights they cast stay as built)
    "dusk": {"Pickup_Dome": 0.35, "Marine_": 6.0, "M_Emis_NavGreen": 5.0,
             "M_Emis_NavRed": 5.0, "Dock_Festoon": 6.0, "Dock_PedestalGlobe": 9.0, "Dock_CoolTube": 3.0,
             "House_Warm": 2.5, "House_Soft": 2.5, "House_Bulb": 1.6, "Tiki_": 2.5, "StreetLED": 2.5,
             "YardLight": 1.8, "PoleLED": 1.8, "Viaduct_Lamp": 2.0, "StreetWarm": 9.0, "StreetCool": 9.0},
    "golden": {"Headlight": 0.0, "Taillight": 0.0},
}
# light objects (name substring) to force off per preset
LIGHT_OFF = {"golden": ("Pickup_Lowbeam", "Pickup_Taillight", "Pickup_Dome")}

# --------------------------------------------------------------------------- render (tests)
RENDER = dict(res=(1280, 720), samples=128, adaptive_threshold=0.02, max_bounces=12, diffuse=6,
              glossy=4, transmission=10, volume=2, transparent=24, clamp_indirect=10.0, clamp_direct=0.0,
              blur_glossy=1.0, light_threshold=0.01)
HALVE_IMAGES_OF = ["props:AST_Prop_CarCovered"]   # sources whose >=2k image maps are halved + packed at build
RENDER_FINAL = dict(res=(2560, 1440), samples=256, adaptive_threshold=0.015)   # render_shot.py --final

# --------------------------------------------------------------------------- structures (real objects)
SHOP = dict(loc=(-35.0, 44.0, 1.1), rot=0.0)
SHOP_PRUNE_ISLANDS_ABOVE = {}   # was a workaround; the shop asset now has identity transforms (nothing floats)
ROADSIGN = dict(loc=(-22.0, 8.6), rot=90.0)          # faces along the highway, arrow points north (shop)
TIKI = dict(loc=(-52.0, 51.0, 1.1), rot=0.0)
PICKUP = dict(loc=(-24.0, 33.0), rot=98.0)           # nose (+X) toward the shop, slightly off-axis
HOUSES = {   # collection: (x, y, rot)  (houses face +Y in the file; 180 = facing the ocean/south)
    "AST_StiltHouse_A": (-165.0, -34.0, 184.0),
    "AST_StiltHouse_B": (-235.0, -37.0, 173.0),
    "AST_StiltHouse_C": (-105.0, 42.0, 3.0),
    "AST_Shed_A": (-75.5, 24.0, -90.0),
    "AST_Cottage_A": (395.0, 30.0, 180.0),
}
# The library NG_Waterline (in M_Concrete_Old / M_Stucco_Painted) puts a wet + salt band at world z 0..~1.5,
# i.e. at ground level on the house piles / slabs that stand on dry land (z ~0.9-1.3). True = give those
# objects a copy of the material with the band moved below the ground ("<mat>_DryLand").
HOUSE_DRY_PILES = True

# --------------------------------------------------------------------------- boats (real, waterline z=0)
KAYAK_BEACH = (-5.0, -32.6, 110.0, 2.0)     # x, y, rot, pitch: pulled up the beach in CAM_F's foreground
BOATS = [  # (collection, x, y, z, rot, pitch_deg)
    ("AST_Skiff", -27.55, 73.4, 0.0, 92.0, 0.0),          # east side of the main pier, between fingers
    ("AST_CenterConsole", -30.0, 96.85, 0.0, 2.0, 0.0),   # T-head north face, bow east toward the channel
    ("AST_Dinghy", None, None, None, -80.0, 4.0),        # pulled half onto the sand at the west return (computed)
]
DINGHY_X = -66.6
SKIFF_TRAILER_DUP = True        # linked copy of the skiff on the boat trailer
MOORED_SKIFF = (-78.0, 99.0, 250.0)   # second (linked) skiff on a mooring ball in the golden sun path
# centre-console under way in the dredged channel (terrain bakes the matching wake here: do not move)
CC_UNDERWAY = dict(x=78.0, y=132.0, rot=21.0, pitch=3.5, dz=0.06,
                   canvas=(0.36, 0.085, 0.06), boot_stripe=(0.42, 0.07, 0.05))
KAYAK_LANDING = dict(x=-201.0, inland=1.8, rot=62.0, pitch=2.5)   # kayak pulled up on the house A/B landing

# --------------------------------------------------------------------------- props: (src, x, y, rot, opts)
# src "file:collection"; z from terrain unless opts has 'z' (absolute) or 'dz' (added).
HUB_PROPS = [
    # tiki hut surroundings
    ("roadside:AST_PicnicTable", -46.6, 49.2, 18.0, {}),
    ("roadside:AST_PicnicTable", -57.2, 46.0, -24.0, {}),
    ("props:AST_Prop_ChairMonobloc", -49.4, 53.9, 8.0, {}),
    ("props:AST_Prop_ChairMonobloc", -50.6, 54.3, -14.0, {}),
    ("props:AST_Prop_ChairMonobloc", -56.8, 54.5, 22.0, {}),
    ("props:AST_Prop_ChairMonobloc", -45.4, 47.6, 200.0, {}),
    ("props:AST_Prop_Lantern", -46.5, 49.0, 0.0, {"dz": 0.76}),
    ("roadside:AST_KayakRack", -60.0, 47.0, 90.0, {}),
    ("roadside:AST_TrashBarrel", -48.3, 46.3, 0.0, {}),
    # parking pad
    ("roadside:AST_ParkingLight", -50.0, 21.0, 30.0, {}),
    ("roadside:AST_ParkingLight", -27.0, 13.0, 200.0, {}),
    ("roadside:AST_BoatTrailer", -69.5, 18.5, 95.0, {}),
    ("props:AST_Prop_CarCovered", -57.8, 32.4, 3.0, {}),
    ("roadside:AST_TrashBarrel", -17.6, 35.6, 0.0, {}),
    ("roadside:AST_TrashBarrel", -61.0, 35.8, 0.0, {}),
    ("roadside:AST_IceMachine", -31.0, 38.95, 180.0, {}),
    ("roadside:AST_NewspaperBox", -58.6, 9.2, 180.0, {}),
    ("roadside:AST_Mailbox", -60.0, 9.0, 180.0, {}),
    ("roadside:AST_StreetLight", -28.4, 8.4, 180.0, {}),
    # shop back / service side: a little work story by the back steps and east wall
    ("props:AST_Prop_HandTruck", -26.6, 41.2, -70.0, {}),
    ("props:AST_Prop_DrumBlueSteel", -26.2, 43.0, 0.0, {}),
    ("props:AST_Prop_DrumPlasticBlue", -26.0, 43.8, 40.0, {}),
    ("props:AST_Prop_CratePlasticRed", -26.9, 40.3, 15.0, {}),
    ("props:AST_Prop_CratePlasticRed", -26.9, 40.3, 25.0, {"dz": 0.27}),
    ("props:AST_Prop_TrashCanMetal", -44.6, 41.0, 90.0, {}),
    ("props:AST_Prop_TrashBag", -44.2, 39.6, 30.0, {}),
    ("props:AST_Prop_GardenHose", -42.6, 46.5, -90.0, {"dz": 0.3}),
    # shed / boat yard story
    ("props:AST_Prop_DrumRed", -72.2, 27.6, 0.0, {}),
    ("props:AST_Prop_DrumRed", -71.6, 28.3, 50.0, {}),
    ("props:AST_Prop_JerrycanRed", -72.8, 28.4, 20.0, {}),
    ("props:AST_Prop_JerrycanRed", -73.1, 28.0, 80.0, {}),
    ("props:AST_Prop_Tyre", -78.9, 27.2, 10.0, {}),
    ("props:AST_Prop_LadderAluminium", -80.2, 21.0, 90.0, {}),
    ("props:AST_Prop_CrateWooden", -72.4, 20.3, 80.0, {}),
    # dock (deck z 1.2): T-head west end fishing story, landing
    ("marine:AST_Cooler", -35.4, 93.4, 10.0, {"z": 1.21}),
    ("marine:AST_Bucket", -34.4, 93.0, 0.0, {"z": 1.21}),
    ("props:AST_Prop_CratePlastic", -36.0, 94.3, 30.0, {"z": 1.21}),
    ("props:AST_Prop_Lifebuoy", -31.25, 57.0, 90.0, {"z": 1.21}),
    ("marine:AST_TrapStack", -39.3, 38.4, 180.0, {}),
    ("marine:AST_LobsterTrap", -36.9, 38.0, 12.0, {}),
    ("marine:AST_BuoyCluster", -19.0, 47.0, -90.0, {"dz": 0.0}),
    # under the bridge / bulkhead ends
    ("props:AST_Prop_BuoyBell", 12.0, 78.0, 0.0, {"z": 0.0}),
]
# rope fence runs (6 m each, long axis X): (x, y, rot)
FENCE_RUNS = [(-59.0, 37.6, 0.0), (-53.0, 37.6, 0.0), (-59.0, 55.0, 0.0), (-11.0, 55.0, 0.0)]
BOLLARDS = dict(lot_west=dict(x=-62.6, y0=12.0, y1=35.0, step=2.6),
                seawall_east=dict(y=55.2, x0=-26.0, x1=-8.0, step=3.0))
PARKING_STOPS = dict(y=35.25, x0=-55.0, x1=-19.0, step=3.0, skip=())

# --------------------------------------------------------------------------- palms (hand placed)
PALMS = [  # (collection, x, y, rot, scale)
    ("AST_Palm_Coco_C", -45.8, 40.6, 40.0, 1.05),
    ("AST_Palm_Coco_D", -24.0, 47.0, 200.0, 1.0),
    ("AST_Palm_Coco_B", -47.2, 51.6, 310.0, 0.95),
    ("AST_Palm_Coco_A", -57.6, 50.4, 120.0, 1.1),
    ("AST_Palm_Coco_C", -20.6, 52.4, 75.0, 0.92),
    ("AST_Palm_Coco_B", -54.6, 44.6, 250.0, 1.12),
    # lot corners
    ("AST_Palm_Coco_D", -64.0, 8.4, 15.0, 1.0),
    ("AST_Palm_Coco_A", -14.0, 38.6, 160.0, 0.95),
    ("AST_Palm_Coco_C", -13.5, 9.2, 290.0, 1.1),
    # understory
    ("AST_Palm_Young_A", -43.6, 37.9, 30.0, 1.0),
    ("AST_Palm_Thatch_A", -24.6, 38.2, 0.0, 1.0),
    ("AST_Palm_Young_B", -58.6, 43.0, 70.0, 1.1),
    ("AST_Palm_Thatch_A", -61.6, 51.4, 200.0, 0.9),
    ("AST_Palm_Young_A", -18.6, 44.2, 140.0, 0.9),
    ("AST_Palm_Sabal_A", -65.5, 27.0, 0.0, 1.0),
    ("AST_Palm_Sabal_B", -11.0, 27.0, 90.0, 1.0),
    ("AST_Palm_Sabal_B", -66.0, 41.0, 40.0, 0.9),
    # south beach: the leaner frames CAM_F from the left, leaning out to the south-east
    ("AST_Palm_Coco_E", 0.8, -28.6, -38.0, 1.05),
    ("AST_Palm_Coco_B", -30.0, -31.0, 200.0, 1.0),
    ("AST_Palm_Coco_C", -50.0, -37.5, 20.0, 1.08),
    ("AST_Palm_Coco_A", -55.5, -35.0, 300.0, 0.95),
    ("AST_Palm_Coco_D", 13.5, -14.0, 100.0, 1.0),
    ("AST_Palm_Coco_A", -12.0, -25.0, 140.0, 0.92),
    ("AST_Palm_Young_B", -6.0, -24.0, 0.0, 1.0),
    ("AST_Palm_Coco_C", 14.0, -16.5, 220.0, 0.95),
]
HOUSE_PALMS = {   # palms around each house: list of (collection, dx, dy, rot, scale) in house-local metres
    "AST_StiltHouse_A": [("AST_Palm_Coco_C", -9.0, -3.0, 30, 1.0), ("AST_Palm_Coco_A", 8.5, -6.5, 200, 1.05),
                         ("AST_Palm_Thatch_A", 7.5, 4.0, 0, 1.0)],
    "AST_StiltHouse_B": [("AST_Palm_Coco_D", 9.5, -5.0, 90, 1.0), ("AST_Palm_Coco_B", -8.0, -7.5, 250, 1.0),
                         ("AST_Palm_Sabal_A", -8.0, 5.0, 0, 1.0)],
    "AST_StiltHouse_C": [("AST_Palm_Coco_B", 8.0, 6.5, 40, 1.0), ("AST_Palm_Coco_A", -12.0, -6.0, 160, 1.0),
                         ("AST_Palm_Young_A", 7.5, -5.5, 0, 1.0)],
    "AST_Shed_A": [("AST_Palm_Coco_D", -2.0, -5.0, 10, 0.95)],
    "AST_Cottage_A": [("AST_Palm_Coco_C", 8.5, 2.0, 60, 1.0), ("AST_Palm_Coco_A", -8.5, -2.5, 240, 1.0),
                      ("AST_Palm_Sabal_B", 6.0, -6.0, 0, 1.0)],
}
FAR_KEY_PALMS = dict(n=22, x0=352.0, x1=640.0, seed=73)    # coconut palms on the far key's ocean side

# --------------------------------------------------------------------------- scatter densities
MANGROVE = dict(
    outer_step=(3.0, 4.2),     # metres between outer-row clumps along the shore (25-35 % overlap)
    outer_band=(-0.35, 0.2),   # ground z band for the outer row (standing in the water, origin z=0)
    outer_scale=(0.85, 1.25),
    belt_depth=(10.0, 25.0),   # belt depth inland from the shoreline (noise-modulated)
    belt_row=3.8,              # row spacing inside the belt (round 3: crowns merge)
    belt_scale=(1.05, 1.4), belt_sink=(0.15, 0.35),
    back_inland_extra=(1.0, 4.0),     # buttonwood / sea grape just behind the belt
    seedling_groups_per_100m=7, seedling_reach=6.0,   # seedlings stay within 6 m of the belt
    seedling_prob=0.09,               # chance of a seedling group per shore station (was 0.3: thinned ~70 %)
    canopy_noise=42.0, canopy_range=(0.75, 1.45),   # low-frequency canopy-height patches (scale multiplier)
    canopy_back_boost=0.25, canopy_rim=0.85,        # taller toward the back of the belt, lower at the rim
    creeks_per_belt=(2, 3), creek_width=(2.4, 4.2), creek_wander=(2.5, 7.0),   # narrow tidal creeks
    rim_gap_noise=22.0, rim_gap_threshold=-0.18,    # patchy rim: front-row clumps skipped in noise patches
)
# shore segments searched along columns: (name, x0, x1, y_land, y_water, step_scale)
SHORES = [
    ("home_north", -470.0, -67.5, 30.0, 140.0, 1.0),
    ("home_south_w", -470.0, -108.0, -25.0, -95.0, 1.0),
    ("far_north", 346.0, 820.0, 12.0, 140.0, 1.0),
]
SHORE_GAPS = {   # deliberate landings (x ranges with no outer row / thinner belt)
    "home_north": [(-71.5, -67.5, 0.3), (-113.0, -97.0, 0.25)],     # dinghy landing, house C's water access
    # yards + beach in front of houses A, B and a sandy landing between them (only low back shrubs)
    "home_south_w": [(-186.0, -128.0, 0.0), (-256.0, -216.0, 0.0), (-216.0, -186.0, 0.12)],
    "far_north": [(386.0, 402.0, 0.3)],                              # cottage's landing
}
# spec islets, all built from individual clumps A-D: (cx, cy, r, creeks)
ISLETS = [(150.0, 210.0, 32.0, 0), (285.0, 330.0, 55.0, 1), (-120.0, 290.0, 28.0, 0), (470.0, 240.0, 40.0, 1),
          (40.0, 420.0, 60.0, 2), (-350.0, 380.0, 80.0, 2), (700.0, 420.0, 120.0, 3)]
ISLET_PACK = dict(spacing=5.6, outline_r=1.2, rim_scale=(0.8, 1.0), core_scale=(1.2, 1.5), outline_noise=0.28, seed=21)
# background keys beyond ~600 m, pre-built AST_MangroveIslet_Far_*: (cx, cy, r, which, rot)
FAR_ISLETS = [
    (1150.0, 700.0, 90.0, "C", 10.0), (-820.0, 860.0, 110.0, "C", 95.0), (-1300.0, 420.0, 70.0, "C", 170.0),
    (1700.0, 380.0, 60.0, "C", 260.0), (-250.0, 1150.0, 90.0, "C", 40.0), (520.0, 1250.0, 140.0, "C", 200.0),
    (1450.0, 1350.0, 110.0, "C", 120.0), (-1650.0, 1050.0, 100.0, "C", 330.0), (950.0, 1000.0, 45.0, "B", 15.0),
    (-600.0, 640.0, 40.0, "B", 280.0), (180.0, 900.0, 35.0, "B", 60.0),
]
GRASS_ROAD = dict(spacing=0.55, y0=6.6, y1=22.0, falloff=4.5, x_ranges=[(-470.0, 18.0), (344.0, 800.0)], seed=11)
SHRUB_TOE = dict(spacing=7.0, keep=0.3, x_ranges=[(-470.0, 15.0), (346.0, 800.0)], seed=12)
DUNE = dict(spacing=0.8, x0=-86.0, x1=42.0, y0=-62.0, y1=-4.0, seed=13)
FAR_DUNE = dict(spacing=1.1, x0=345.0, x1=700.0, y0=-75.0, y1=-10.0, seed=14)
SPIT_SEEDLINGS = dict(n_groups=9, seed=15)
HUB_GROUND = dict(spacing=0.7, seed=16)        # grass tufts in the hub's soil/yard areas
INLAND_SCRUB = dict(spacing=6.5, seed=17, road_clear=18.0, noise_min=-0.05)       # sea grape / buttonwood clusters on the key interior
# beach dressing (south beach + spit): wrack as broken lines on two tide marks (ground-z bands)
WRACK = dict(bands=[(0.14, 0.24), (0.34, 0.46)], prob=0.6, break_noise=6.0, break_min=-0.12)
BEACH_DRESS = dict(region=(-86.0, 42.0, -62.0, -4.0), shell_groups=12, shells_per_group=(2, 4),
                   shell_scale=(1.3, 2.1), driftwood=9, coconuts=6, fronds=5, seed=211)
# CAM_F bottom-right detail: (asset, screen u, screen v (0 = bottom), yaw, scale), projected onto the sand
CAM_F_DETAIL = [("props:AST_Prop_ConchShell", 0.80, 0.13, 35.0, 2.3),
                ("props:AST_Prop_Driftwood_Branches", 0.90, 0.20, 120.0, 0.9)]

# street lights (dusk): north side of the highway, arm over the road; colour = blackbody-ish linear RGB
STREET_LIGHTS = dict(
    home=dict(x0=-360.0, x1=10.0, step=55.0, y=7.9),
    far=dict(x0=365.0, x1=610.0, step=34.0, y=7.9),          # round 3: denser on the far key (8)
    bridge=dict(x0=47.5, x1=330.0, step=55.0, y=5.8, dz=0.76),    # on the north barrier top, z = road + dz
    clear=4.0,                     # skip a station this close to an existing sign / light
    warm=(1.0, 0.56, 0.22),        # ~2300 K sodium
    cool=(1.0, 0.84, 0.66),        # ~4000 K LED
    cool_every=4,                  # every 4th lamp is the cool LED
    spot=dict(energy=2600.0, size_deg=105.0, blend=0.85, radius=0.25),   # ground pool under each head
)
# extra practicals: warm point lights inside the far-key cottage rooms and on its carport (LGT_Cottage_Extra)
COTTAGE_LIGHTS = dict(room_energy=60.0, porch_energy=120.0, color=(1.0, 0.62, 0.32))

# phase-2 land cover (vegetation.blend AST_HammockTree_A-C / AST_Scrub_A-C / AST_GroundCover_A-C /
# AST_GrassClump_A-B). Vegetation agent's recipe per 1000 m2 of interior: 15 hammock trees (groves of 3-6,
# min 5 m), 70 scrub (min 1.9 m), 75 ground mats (min 2.2 m, may overlap), 190 grass clumps (min 0.8 m).
# Full density within near_dist of the hub and of every ground camera, beyond: no grass clumps, mats x0.5.
# A low-frequency noise multiplies the density (groves / thickets / open glades).
CARPET = dict(
    regions=[(-470.0, 32.0, -62.0, 95.0), (346.0, 800.0, -62.0, 85.0)],
    seed=19, cluster_noise=46.0, density=(0.9, 1.7, 1.8),        # mult = clip(a + b * fbm, 0, max)
    per_1000=dict(grove=15.0, scrub=70.0, mats=75.0, grass=190.0),
    min_spacing=dict(scrub=1.9, mats=2.2, grass=0.8),
    grove_size=(4, 8), grove_radius=(2.5, 6.5), grove_min=3.2, grove_edge_scrub=(4, 8),   # round 3: crowns merge
    scale=dict(grove=(0.6, 1.25), emergent=(1.35, 1.6, 0.12), scrub=(0.8, 1.3), mats=(0.9, 1.5), grass=(0.8, 1.25)),
    # open glades readable from 200 m: (preferred x, y, how many, search box)
    glades=dict(seed=41, radius=(7.5, 14.0), spacing=55.0,
                areas=[(-95.0, 25.0, 2, (-200.0, 10.0, 9.0, 95.0)), (-150.0, -20.0, 1, (-300.0, -40.0, -45.0, -9.0)),
                       (430.0, 40.0, 1, (370.0, 560.0, 9.0, 85.0))]),
    grove_palms=dict(home=(36, 44), far=(16, 19), sabal_share=0.55, scale=(0.85, 1.15),
                     sabal=["palms:AST_Palm_Sabal_A", "palms:AST_Palm_Sabal_B"],
                     coco=["palms:AST_Palm_Coco_A", "palms:AST_Palm_Coco_B", "palms:AST_Palm_Coco_C", "palms:AST_Palm_Coco_D"]),
    near_dist=150.0, hub=(-35.0, 30.0), far_mats=0.5,
    beachside=45.0,                # shore distance under which sea-grape forms (Scrub_C / HammockTree_C) dominate
    toe_band=(8.5, 17.0), toe_boost=1.6,   # scrub belts along the embankment toes
    bare_shoulder=8.5,             # |y| below this stays bare (road 6.5 + 2 m shoulder)
    beach_shore=18.0,              # sand closer than this to the shore = open beach / spit: bare
    yard=10.0, footprint_margin=1.5,   # bare yards around houses; margin around the other structures
    sightlines=[  # (from xy, to xy, half width) no trees inside (scrub allowed)
        ((-330.0, -1.8), (-235.0, -37.0), 6.0), ((-330.0, -1.8), (-165.0, -34.0), 6.0),
        ((-2.0, 31.5), (-34.0, 66.0), 5.0), ((2.0, 112.0), (-31.0, 72.0), 5.0),
        ((-120.0, -88.0), (-235.0, -37.0), 5.0), ((-120.0, -88.0), (-165.0, -34.0), 6.0)],
    radii=dict(grove=2.8, scrub=1.1, mats=1.8, grass=0.5),    # footprint radius for the coverage estimate
)

# per-instance shape variety for woody plants (Bucket.emit): X/Y independent, Z, tilt (front rows stay upright)
ORGANIC = dict(specs=("Mangrove_A", "Mangrove_B", "Mangrove_C", "Mangrove_D", "HammockTree", "Scrub_",
                      "SeaGrape", "Buttonwood"), sxy=(0.8, 1.3), sz=(0.7, 1.4), tilt_deg=6.0)

# exclusion rectangles (x0, x1, y0, y1) for vegetation (structures added automatically from bboxes)
NO_VEG = [
    (-62.5, -15.5, 8.5, 37.5),       # parking pad
    (-56.5, -29.5, 5.0, 14.5),       # apron
    (-37.8, -21.8, 55.3, 97.0),      # dock decks
    (-64.5, -3.5, 52.5, 57.5),       # seawall / bulkhead
    (-12.8, 378.8, 26.4, 33.6),      # viaduct footprint (land part matters)
    (7.0, 353.0, -12.5, 12.5),       # bridge abutments + riprap
]

# --------------------------------------------------------------------------- utilities
POLES = dict(land_y=-11.0, water_y=-14.0, land_step=45.0, water_step=64.0,
             home_x=(-692.0, 28.0), far_x=(352.0, 802.0), water_x0=84.0, sag=0.02, seed=3)
SIGNS = [  # (collection, x, y, rot)
    ("AST_Sign_SpeedLimit45", -120.0, -7.6, 90.0),
    ("AST_Sign_MileMarker", -90.0, -7.4, 90.0),
    ("AST_Sign_NarrowBridge", -60.0, -8.3, 90.0),
    ("AST_Sign_NoPassing", -30.0, -8.3, 90.0),
    ("AST_Sign_BridgeName", 12.0, -8.4, 90.0),
    ("AST_Sign_FishingPier", -12.6, 7.9, 90.0),
    ("AST_Sign_Wildlife", 440.0, 7.6, -90.0),
]
DELINEATORS = dict(step=20.0, y=7.7, x_ranges=[(-60.0, 20.0), (340.0, 420.0)])
CHANNEL_MARKERS = dict(path=[(-12.0, 98.0), (40.0, 118.0), (125.0, 150.0), (215.0, 152.0)],
                       stations=[0.06, 0.24, 0.42, 0.6, 0.78, 0.97], offset=7.0)

# --------------------------------------------------------------------------- cameras
# (name, loc, target, lens, dict(fstop, focus (point or None), ortho_scale))
# z values < 0 mean "this many metres above the terrain/road at loc" (resolved at build time).
CAMERAS = [
    ("CAM_A_Aerial", (-188.0, 168.0, 52.0), (120.0, -22.0, 18.0), 26, {}),
    ("CAM_C_Sunset", (-22.0, 93.2, 2.9), (-221.2, 110.6, -7.6), 50, {"fstop": 8.0, "focus": (-30.0, 96.8, 2.0)}),
    ("CAM_D_Road", (-330.0, -1.8, 3.4), (170.0, -54.0, 6.0), 60, {"fstop": 8.0, "focus": (-235.0, -37.0, 3.0)}),
    # sunlit south side just outside the deck shadow, looking along the piers; soffit sweeps the top
    ("CAM_E_UnderBridge", (74.0, -8.0, 1.0), (314.0, 61.0, 8.0), 22, {"fstop": 8.0, "focus": (126.7, 0.0, 2.0)}),
    ("CAM_F_Beach", (-12.0, -35.0, -0.8), (120.0, -21.0, 2.0), 35, {"fstop": 7.1, "focus": (-5.0, -32.6, 0.4)}),
    # dusk hero: on the main pier (deck 1.2 + eye 1.7) looking back at the porch front, landing in front
    ("CAM_G_ShopDusk", (-28.9, 66.0, 2.9), (-37.0, 49.5, 3.9), 28, {"fstop": 6.3, "focus": (-34.5, 50.5, 3.0)}),
    ("CAM_H_Top", (40.0, 40.0, 230.0), None, 35, {}),
    # from the shallows south-west of the houses, golden sun (285) rakes the west walls
    # round 3: tighter, house A (pink) the subject with B behind it to the left
    ("CAM_I_Houses", (-120.0, -88.0, 1.4), (-180.0, -36.0, 4.2), 62, {"fstop": 8.0, "focus": (-165.0, -36.0, 3.0)}),
    ("CAM_J_Viaduct", (-2.0, 31.5, 6.9), (-34.0, 66.0, 1.5), 32, {"fstop": 8.0, "focus": (-30.0, 62.0, 1.5)}),
    ("CAM_K_DockDrone", (2.0, 112.0, 16.0), (-31.0, 72.0, 0.5), 28, {}),
    # dusk: from the water east of the main pier, neon + bulbs reflected in the lower third, pilings right
    # round 3: low (0.5 m) on the open water north-west of the landing, porch + festoon over water
    ("CAM_L_ShopWater", (-45.0, 70.0, 0.5), (-33.0, 51.0, 3.0), 26, {"fstop": 7.1, "focus": (-34.5, 51.0, 3.0)}),
    ("CAM_Map", (60.0, 50.0, 900.0), None, 35, {"ortho_scale": 900.0}),
]
CLIP_END = 100000.0
# per-(camera, time) aim overrides used by render_shot (bearing 285 = math angle 165 deg from +X)
CAMERA_TIME_OVERRIDE = {("CAM_C_Sunset", "dusk"): dict(target=(-215.2, 145.0, -7.6))}
