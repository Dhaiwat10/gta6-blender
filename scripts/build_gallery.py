#!/usr/bin/env python3
"""Little Heron Key: build the presentation page (gallery/index.html + gallery/files.json).

Plain Python 3, standard library only; images are converted with macOS `sips`. No Blender.
Re-runnable and idempotent: every run rescans the render folders, picks finals where they
exist and stand-ins where they do not, regenerates only images whose source or settings
changed, deletes stale images under gallery/img/, and rewrites the page.

    python3 scripts/build_gallery.py
    # or, without a system python:
    /Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13 scripts/build_gallery.py

Inputs (relative to the project root):
    renders/final/<CAM>_<time>.png|.jpg          finished frames (2560x1440)
    renders/final/<CAM>_<time>_before.png        ungraded "before" of the same frame
    renders/breakdown/<stem>_breakdown/01_geometry.png ... 08_final_film.png
    renders/test/*.png                           1280x720 stand-ins until finals exist
    previews/film_breakdown_sheet.png            stand-in breakdown (cropped from the sheet)
Outputs:
    gallery/index.html   page content only (the publishing host wraps it)
    gallery/files.json   {"img/...jpg": "/abs/path/gallery/img/...jpg", ...}
    gallery/preview.html local doctype shell around index.html (not published)
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAL = ROOT / "gallery"
IMG = GAL / "img"
CACHE = GAL / ".build_cache.json"
TEST = ROOT / "renders" / "test"
PREV = ROOT / "previews"
FINAL_DIRS = [ROOT / "renders" / "final"]
BREAKDOWN_DIRS = [ROOT / "renders" / "breakdown", ROOT / "renders" / "final"]
LOG_FILES = [ROOT / "renders" / "test" / "render_log.json", ROOT / "renders" / "final" / "render_log.json",
             ROOT / "renders" / "exr" / "render_log.json"]
ARTICLE = "https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far"
FONTS = ("https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,300..600;"
         "1,9..144,300..500&family=IBM+Plex+Mono:wght@400;500&family=Instrument+Sans:wght@400;500;600"
         "&display=swap")

MB = 1_000_000
# Whole-page budget. A published version may hold up to 256 MB; a single publish sends at most 64 MB,
# so with both films the page goes up as index.html plus only the new files. 60 MB was the budget when
# everything went up in one publish; it made the stills shrink to 1920 px once the second film was added.
BUDGET_BYTES = 120 * MB
BUDGET_FILES = 250
FULL_MAX_BYTES = int(1.6 * MB)
ANY_MAX_BYTES = 3 * MB
# (full-size width, quality); stepped down only if the whole gallery is over budget
PROFILES = [(2560, 86), (2560, 80), (2240, 80), (1920, 78), (1920, 70)]
MID_W, THUMB_W, STAGE_W, CMP_W, MAP_W = 1280, 640, 1600, 1600, 1600
MID_Q, THUMB_Q, STAGE_Q = 84, 80, 86

# ----------------------------------------------------------------------------- content
CAMS = {
    # cam: (title, one line, alt description)
    "CAM_A_Aerial": ("The two keys from the air",
                     "Shop, pier and both bridges recede over the seagrass flats toward the far key.",
                     "Aerial view of two low wooded keys joined by a long highway bridge, with a pier, "
                     "turquoise flats and mangrove islets"),
    "CAM_C_Sunset": ("Into the sun",
                     "From the end of the pier, looking west along the glitter path over the bay.",
                     "Weathered pier decking with coolers and posts, looking toward a low sun over calm water "
                     "and a mangrove shore"),
    "CAM_D_Road": ("The overseas highway",
                   "A driver's-eye view along the two-lane road, past utility poles and stilt houses.",
                   "Two-lane highway running along the key toward the bridge, lined with utility poles, "
                   "scrub and stilt houses"),
    "CAM_E_UnderBridge": ("Under the bridge",
                          "Piers recede over clear channel water; the deck's underside is lit by bounce light.",
                          "Low view under a concrete highway bridge, piers receding over clear turquoise water "
                          "beside an old arched viaduct"),
    "CAM_F_Beach": ("The beach and the flats",
                    "Low over wet sand on the ocean side, toward the sandbar and the bridge.",
                    "Low view across a pale beach and shallow turquoise water toward a sandbar, palms and a "
                    "distant bridge"),
    "CAM_G_ShopDusk": ("The bait shop at dusk",
                       "The porch from the pier, with the neon signs and festoon bulbs on.",
                       "A clapboard bait shop on a pier at blue hour, neon signs and string lights glowing "
                       "on the porch"),
    "CAM_H_Top": ("Straight down",
                  "The seagrass flats, the pier and the bridge from directly above.",
                  "Top-down view of turquoise flats with dark seagrass patches, a pier and a bridge crossing "
                  "a deep blue channel"),
    "CAM_I_Houses": ("The pink stilt house",
                     "A 62 mm view from the water of the pink house raised on its piles.",
                     "A pink wooden house raised on piles behind a shallow shore, seen from the water"),
    "CAM_J_Viaduct": ("From the old viaduct",
                      "Over the rail of the old railway bridge, down to the shop roof and the pier.",
                      "View over a weathered rail and palm fronds down to a wooden pier with boats on clear "
                      "turquoise water and mangrove islets beyond"),
    "CAM_K_DockDrone": ("Drone over the pier",
                        "The dock, its finger piers and the boat basin from above.",
                        "Elevated view of a wooden dock with finger piers and boats in a dredged basin on "
                        "pale flats"),
    "CAM_L_ShopWater": ("The shop from the water",
                        "Half a metre above the basin, looking back at the porch.",
                        "The bait shop seen from just above the water, its porch reflected in the basin"),
}
# captions that differ by time of day: (cam, time) -> (title, line, alt)
CAMS_TIME = {
    ("CAM_C_Sunset", "dusk"): ("Into the afterglow",
                               "From the end of the pier into the afterglow, the mangrove islets in silhouette.",
                               "View from the end of a pier at dusk toward an orange afterglow over calm water, "
                               "with mangrove islets in dark silhouette"),
    ("CAM_L_ShopWater", "dusk"): ("The shop from the water",
                                  "Half a metre above the basin at dusk, looking back at the lit porch.",
                                  "The bait shop at dusk seen from just above the water, its porch lights "
                                  "reflected in the basin"),
}


def cam_text(cam, time):
    return CAMS_TIME.get((cam, time), CAMS[cam])


TIME_LABEL = {"day": "Day", "golden": "Golden hour", "dusk": "Dusk"}
TIME_ALT = {"day": "in midday sun", "golden": "at golden hour", "dusk": "at dusk"}

# (time, blurb, cameras in preferred order; the first present one leads the band).
# A band uses renders/final frames as soon as any final exists for that time of day,
# otherwise the renders/test stand-ins (<cam>_<time>.png, or STANDIN_OVERRIDE).
BANDS = [
    ("day", "A photographed sky dome with its sun painted out, lit by a calibrated sun lamp: hard light, "
            "short shadows, the water at its clearest.",
     ["CAM_J_Viaduct", "CAM_A_Aerial", "CAM_F_Beach", "CAM_D_Road", "CAM_E_UnderBridge", "CAM_K_DockDrone",
      "CAM_H_Top"]),
    ("golden", "A painted sky with a 0.62° sun disc and three layers of cirrus, and a warm sun lamp 7° above "
               "the bay: long shadows and a glitter path on the water.",
     ["CAM_C_Sunset", "CAM_F_Beach", "CAM_I_Houses", "CAM_A_Aerial", "CAM_D_Road", "CAM_K_DockDrone",
      "CAM_E_UnderBridge", "CAM_J_Viaduct"]),
    ("dusk", "A painted twilight and no sun lamp: the afterglow in the west, the earth's shadow and the pink "
             "Belt of Venus opposite, and every practical light on.",
     ["CAM_G_ShopDusk", "CAM_L_ShopWater", "CAM_C_Sunset", "CAM_A_Aerial", "CAM_K_DockDrone"]),
]
STANDIN_OVERRIDE = {("CAM_F_Beach", "day"): ["CAM_F_Beach_day_graded.png", "CAM_F_Beach_day.png"]}
HERO_FINAL_FIRST = ("CAM_A_Aerial", "day")      # used only if its final exists
HERO_FALLBACK = [("CAM_J_Viaduct", "day"), ("CAM_A_Aerial", "day"), ("CAM_F_Beach", "day")]

# before/after: real pairs from renders/final in this order; stand-ins only while no real pair exists
COMPARE_PREF = [("CAM_G_ShopDusk", "dusk"), ("CAM_C_Sunset", "golden"), ("CAM_F_Beach", "day")]
COMPARE_STANDIN = [  # (cam, time, before, after, note, segment label)
    ("CAM_F_Beach", "day", TEST / "CAM_F_Beach_day_graded_before.png", TEST / "CAM_F_Beach_day_graded.png",
     None, None),
    ("CAM_G_ShopDusk", "dusk", PREV / "film_shopdusk_before.png", PREV / "film_shopdusk_after.png",
     "film test scene: the shop on its own", "Shop at dusk · test scene"),
    ("CAM_C_Sunset", "golden", PREV / "film_golddock_before.png", PREV / "film_golddock_after.png",
     "film test scene: shop, dock and low sun", "Dock at golden hour · test scene"),
]
VIDEO_SRC = ROOT / "renders" / "final" / "flythrough.mp4"
VIDEO_POSTER = ROOT / "renders" / "final" / "flythrough_poster.jpg"
VIDEO_MAX_BYTES = 15 * 1024 * 1024
VIDEO_REL = "video/flythrough.mp4"
VIDEO_OVERRIDE = False
BUILDUP_SRC = ROOT / "renders" / "final" / "buildup.mp4"
BUILDUP_POSTER = ROOT / "renders" / "final" / "buildup_poster.jpg"
BUILDUP_REL = "video/buildup.mp4"
BUILDUP_OVERRIDE = False
# the finished film (facts from the film brief)
FILM = dict(length="60 s", res="1920 × 1080", fps=24, shots=11)

# ===== FILM RENDER FIGURES (remote render; fill in the final values when the films are done) =====
# None = not stated on the page. total_hours: float, or a ready-to-print string; rental_cost: a
# ready-to-print string, e.g. "US$ 40".
FILM_RENDER = dict(
    frames=1464,
    resolution="1920 × 1080",
    samples=128,
    hardware="two rented RTX 4090 cards",
    seconds_per_frame="about 8 to 10 seconds per frame per card",
    total_hours=("about 2 hours for the main film and just under 6 hours of rental in all, with the build-up "
                 "film's extra frames and the tests"),
    rental_cost="US$ 5.72",
)
# ==================================================================================================


def film_render_sentence():
    r = FILM_RENDER
    txt = (f"Rendered remotely, not on the laptop: {fmt_int(r['frames'])} frames at {r['resolution']} and "
           f"{r['samples']} samples on {r['hardware']}, {r['seconds_per_frame']}")
    extra = []
    if r.get("total_hours"):
        extra.append(r["total_hours"] if isinstance(r["total_hours"], str)
                     else f"about {r['total_hours']:g} hours in total")
    if r.get("rental_cost"):
        extra.append(f"{r['rental_cost']} in rental")
    return txt + ("; " + ", ".join(extra) if extra else "") + "."


FILM_ACTS = [
    ("Day", ["A glide over the shallows up to the shop and the bridge", "Under the bridge",
             "Along the highway", "The beach", "An aerial coming in"]),
    ("Golden hour", ["From the pier end into the sun", "The pink stilt house from the water",
                     "The dock, front-lit from the air"]),
    ("Dusk", ["The shop from the water", "The lit porch", "A rising pull-back that fades to black"]),
]

STAGE_KEYS = ["01_geometry", "02_gbuffer_albedo", "03_direct_light_shadows", "04_plus_diffuse_bounce",
              "05_plus_reflections", "06_plus_water", "07_plus_sky_fog", "08_final_film"]
BREAKDOWN_PREF = [("CAM_F_Beach_day", "Beach, day"), ("CAM_E_UnderBridge_day", "Under the bridge"),
                  ("CAM_G_ShopDusk_dusk", "Shop at dusk")]
MAX_SETS = 4
# stand-in: tiles of previews/film_breakdown_sheet.png (scripts/film_post.py contact_sheet layout:
# 4 columns, 480x270 tiles, pad 6, label band 26, title band 34)
SHEET = PREV / "film_breakdown_sheet.png"
SHEET_TILE = (480, 270)


def sheet_crop(i):
    r, c = divmod(i, 4)
    x = 6 + c * (480 + 6)
    y = 34 + 6 + r * (270 + 26 + 6) + 26
    return (x, y, 480, 270)


STAGES = [
    dict(key="01_geometry", short="Geometry", title="Geometry",
         body="What the ray tracer intersects, shaded as plain clay with ambient occlusion. Terrain and "
              "seabed are one crack-free mesh of 2.07 million triangles generated from a single height "
              "function, densest (0.31 m edges) around the camera area and coarse out to the far keys; the "
              "water is a separate 1.23-million-triangle mesh with its waves displaced into the geometry.",
         note="Matches the article's first stage: scene geometry and level of detail."),
    dict(key="02_gbuffer_albedo", short="Albedo", title="Surface colour, no light",
         body="The diffuse colour of every surface before any light arrives, the equivalent of a game's "
              "material buffer. Buildings, boats and props use a shared library of box-projected PBR "
              "materials; sand, seagrass, soil and foam are procedural shaders driven by masks from the same "
              "height function. The water is black here: the camera ray hits a glass surface, which has no "
              "diffuse colour of its own.",
         note="Matches the article's material / G-buffer pass."),
    dict(key="03_direct_light_shadows", short="Direct light", title="Direct light and shadows",
         body="The sun lamp by day and at golden hour; at dusk there is no sun at all, only the sky and the "
              "practical lights. Shadows are traced rather than mapped, and the sun has a real angular size "
              "(0.55° by day), so a frond shadow is sharp where it touches the ground and softens with "
              "distance. By day the photographed sun was painted out of the sky and replaced by a calibrated "
              "lamp.",
         note="Matches the article's direct lighting and shadow stage, done here with traced shadow rays."),
    dict(key="04_plus_diffuse_bounce", short="Diffuse bounce", title="Diffuse bounce light",
         body="Adds light that has bounced off other surfaces: the bridge soffit lit by the water below, the "
              "porch ceiling, colour bleeding off painted walls. Cycles follows up to six diffuse bounces per "
              "path, with no light probes and no baked lightmaps.",
         note="Matches the article's ray-traced global illumination stage."),
    dict(key="05_plus_reflections", short="Reflections", title="Glossy reflections",
         body="Adds glossy light: the sun glitter, reflections in the water surface, glass, gelcoat and wet "
              "sand, including objects outside the frame. Small waves come from an FFT wave-spectrum slope "
              "tile layered on top of the displaced mesh, so the glitter breaks up the way a wind-ruffled "
              "surface does.",
         note="Matches the article's ray-traced reflections stage."),
    dict(key="06_plus_water", short="Water", title="Water as its own pass",
         body="Adds light that travelled through the water. The water is one closed mesh with a volume "
              "inside, so depth colour comes from real absorption (red light is absorbed over twenty times "
              "faster than blue): white sand turns aqua, then turquoise, then blue in the channel. Fresnel "
              "and refraction come from the glass surface (IOR 1.33); the boat wake is baked into the mesh, "
              "and the seabed caustics and foam lines are shader patterns.",
         note="Matches the article's dedicated water rendering stage."),
    dict(key="07_plus_sky_fog", short="Sky and haze", title="Sky, clouds and lit haze",
         body="Adds the sky and the air. By day the sky is a photographed dome with its sun painted out. "
              "Golden hour and dusk are painted procedural skies: colour ramps against elevation and sun "
              "bearing, three layers of cirrus, a 0.62° sun disc with a soft glow at golden hour, and at dusk "
              "the afterglow, the earth's shadow and the pink Belt of Venus. A thin volume haze gives the "
              "aerial perspective, and the passes now add back up to the raw render.",
         note="Matches the article's sky, volumetric cloud and atmospheric fog stage."),
    dict(key="08_final_film", short="Film and final", title="Film treatment and the finished frame",
         body="Exposure, bloom, sun flare, halation, vignette, white balance, contrast, split tone and grain, "
              "all applied to scene-linear data before the AgX tone map, so glow only comes from pixels that "
              "are truly bright. The grade is a separate step on the saved multilayer EXR, about two seconds "
              "per 2560 × 1440 frame, so it can change without re-rendering.",
         note="Matches the article's post-processing stage and the finished 1440p frame."),
]

PIPELINE = [
    ("One written spec", "The layout in metres, the road profile, sun presets, cameras and naming rules live "
                         "in a single scene description that every script follows."),
    ("One script per asset", "The shop, dock, stilt houses, boats, palms, vegetation, both bridges, roadside "
                             "furniture and materials are each built by their own script into their own "
                             "library file, and can be rebuilt from nothing."),
    ("Terrain and water from one function", "A height function in plain numpy defines the keys, flats, "
                                            "channels and beach. The terrain mesh, the closed water mesh "
                                            "and the land-cover masks used for shading all come from it."),
    ("Scatter", "Mangrove belts, palms, scrub, ground cover and beach litter are placed by those masks and "
                "instanced, so tens of thousands of plants cost little memory."),
    ("Assembly", "An assembly script appends every library, dresses props, boats, lights and cameras, sets "
                 "the time of day, and audits the result for floating or buried objects."),
    ("Render", "Cycles path-traces each camera on the laptop GPU into a multilayer EXR that keeps every light "
               "pass separate."),
    ("Film pass", "A headless compositor reads the EXR, applies the film treatment and tone map, and writes "
                  "the finished frame, the ungraded before and the stage breakdown."),
]

FILM_MOTION = ("In the stills nothing moves. In the film only the camera and the water surface move (ripples, "
               "glitter and caustics drift with time); everything else is static: no people, no traffic, no "
               "boats under way, no wind in the palms.")
MODELLED = [
    "Direct and bounce light are path-traced: up to six diffuse bounces, no lightmaps or probes.",
    "Glossy reflections are traced too, so the water and glass reflect things outside the frame.",
    "Water colour is real volume absorption inside one closed mesh, with refraction and Fresnel from a "
    "glass surface (IOR 1.33).",
    "Sun shadows soften with distance because the sun lamp has a real angular size.",
    "Aerial perspective comes from a thin scattering volume of haze, not a depth fog.",
    "Depth of field comes from each camera's f-stop and focus distance.",
    "Dusk lights are emissive neon tubes, bulbs and area lights, not glow sprites.",
]
SHORTCUTS = [
    "The day sky is a photograph (Poly Haven, CC0) with its sun painted out and replaced by a lamp.",
    "Golden-hour and dusk skies are painted gradients with flat procedural cirrus: no parallax and no cloud "
    "shadows. A set of volumetric cumulus clouds was built and tested, then dropped because in wide shots it "
    "read as computer-generated.",
    "Nothing is animated: the waves and the boat wake are baked into the water mesh for a single moment.",
    "Seabed caustics are a procedural pattern in the sand colour; they do not follow the real sun or waves.",
    "Far keys and islets are simplified: height-field silhouettes with the tree canopy built into the terrain.",
    "The plants are instanced copies of a few dozen models rather than unique trees; each instance gets its "
    "own scale, tilt and leaf tint.",
    "Bloom, flare, halation, vignette and grain are compositor effects on the rendered image, not a "
    "simulated lens.",
    "Some texture maps were halved in resolution to fit the scene into 24 GB of memory.",
]

MAP_PINS = [  # (x %, y %, label) on renders/test/layout_map_day.png (north is up)
    (63.5, 59.5, "Highway bridge over the main channel"),
    (61.5, 53.0, "Old railway viaduct with its missing span"),
    (40.0, 45.0, "Bait shop, pier and boat basin"),
    (51.0, 33.0, "Dredged channel and a boat with its wake"),
    (64.0, 82.0, "Main tidal channel"),
    (24.0, 20.0, "Seagrass flats on the bay side"),
    (60.0, 18.0, "Mangrove islets"),
    (52.5, 67.5, "Ocean beach and sandbar spit"),
    (20.0, 67.5, "Stilt houses"),
    (91.0, 55.0, "The far key"),
]


# ----------------------------------------------------------------------------- helpers
def esc(s):
    return html.escape(str(s), quote=True)


def relp(p):
    try:
        return str(Path(p).relative_to(ROOT))
    except ValueError:
        return str(p)


def fmt_int(n):
    return f"{int(n):,}"


def sips_dims(p):
    out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(p)],
                         capture_output=True, text=True).stdout
    w = re.search(r"pixelWidth:\s*(\d+)", out)
    h = re.search(r"pixelHeight:\s*(\d+)", out)
    if not (w and h):
        raise RuntimeError(f"sips could not read {p}")
    return int(w.group(1)), int(h.group(1))


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


class Builder:
    """Writes JPGs under gallery/img with sips; caches by source mtime/size and settings."""

    def __init__(self):
        self.cache = load_json(CACHE, {})
        self.files = {}           # rel -> (w, h)
        self.tmp = Path(tempfile.mkdtemp(prefix="lhk_gallery_"))

    def jpg(self, rel, src, width, quality, max_bytes, crop=None):
        src = Path(src)
        dst = GAL / rel
        st = src.stat()
        key = dict(src=str(src), mtime=st.st_mtime, size=st.st_size, width=width, quality=quality,
                   max_bytes=max_bytes, crop=list(crop) if crop else None)
        c = self.cache.get(rel)
        if c and dst.exists() and all(c.get(k) == v for k, v in key.items()) and c.get("bytes") == dst.stat().st_size:
            self.files[rel] = (c["w"], c["h"])
            return c["w"], c["h"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        s = src
        if crop:
            x, y, cw, ch = crop
            s = self.tmp / (re.sub(r"[^\w.-]", "_", rel) + ".png")
            subprocess.run(["sips", "-c", str(ch), str(cw), "--cropOffset", str(y), str(x), str(src),
                            "--out", str(s)], check=True, capture_output=True)
        sw, sh = sips_dims(s)
        outw = min(width, sw)
        q = quality
        while True:
            cmd = ["sips", "-s", "format", "jpeg", "-s", "formatOptions", str(q)]
            if outw < sw:
                cmd += ["--resampleWidth", str(outw)]
            cmd += [str(s), "--out", str(dst)]
            subprocess.run(cmd, check=True, capture_output=True)
            if dst.stat().st_size <= max_bytes or q <= 58:
                break
            q -= 6
        w, h = sips_dims(dst)
        key.update(w=w, h=h, bytes=dst.stat().st_size, used_quality=q)
        self.cache[rel] = key
        self.files[rel] = (w, h)
        return w, h

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        live = {k: v for k, v in self.cache.items() if k in self.files}
        CACHE.write_text(json.dumps(live, indent=1))


# ----------------------------------------------------------------------------- scanning
def find_final(cam, time):
    for d in FINAL_DIRS:
        for stem in (f"{cam}_{time}", f"{cam}_{time}_graded"):
            for ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff"):
                p = d / (stem + ext)
                if p.exists():
                    return p
    return None


def find_before(final):
    if final is None:
        return None
    for ext in (".png", ".jpg"):
        p = final.with_name(final.stem + "_before" + ext)
        if p.exists():
            return p
    return None


def scan_frames():
    """-> list of slot dicts for every band image, in page order. Per band: finals only as soon as any
    final exists for that time of day, otherwise the renders/test stand-ins. Missing cameras are skipped."""
    slots = []
    for time, _, cams in BANDS:
        finals = {cam: find_final(cam, time) for cam in cams}
        use_final = any(finals.values())
        band = []
        for cam in cams:
            if use_final:
                src = finals[cam]
            else:
                names = STANDIN_OVERRIDE.get((cam, time), [f"{cam}_{time}.png"])
                src = next((TEST / f for f in names if (TEST / f).exists()), None)
            if src is not None:
                band.append(dict(cam=cam, time=time, final=use_final, src=src))
        for i, sl in enumerate(band):
            sl["lead"] = (i == 0)
        slots += band
    return slots


def scan_breakdowns():
    found = {}
    for d in BREAKDOWN_DIRS:
        if not d.is_dir():
            continue
        for sub in sorted(d.glob("*_breakdown")):
            if not sub.is_dir():
                continue
            stem = sub.name[: -len("_breakdown")]
            files = [sub / (k + ".png") for k in STAGE_KEYS]
            if all(f.exists() for f in files) and stem not in found:
                found[stem] = files
    sets = []
    labels = dict(BREAKDOWN_PREF)
    order = [s for s, _ in BREAKDOWN_PREF if s in found] + sorted(s for s in found if s not in labels)
    for stem in order[:MAX_SETS]:
        label = labels.get(stem)
        if label is None:
            m = re.match(r"(CAM_[A-Z]_[A-Za-z]+)_(day|golden|dusk)", stem)
            label = (f"{cam_text(m.group(1), m.group(2))[0]}, {TIME_LABEL[m.group(2)].lower()}"
                     if m and m.group(1) in CAMS else stem.replace("_", " "))
        sets.append(dict(id=re.sub(r"[^\w-]", "_", stem), label=label, final=True,
                         srcs=[(f, None) for f in found[stem]]))
    if not sets and SHEET.exists():
        sets.append(dict(id="standin_golddock", label="Dock at golden hour (test scene)", final=False,
                         srcs=[(SHEET, sheet_crop(i)) for i in range(8)]))
    return sets


def scan_compare():
    real = []
    for cam, time in COMPARE_PREF:
        final = find_final(cam, time)
        before = find_before(final)
        if final and before:
            real.append(dict(cam=cam, time=time, final=True, before=before, after=final, note=None, seg=None))
    if real:
        return real[:3]
    pairs = []
    for cam, time, b, a, note, seg in COMPARE_STANDIN:
        if b.exists() and a.exists():
            pairs.append(dict(cam=cam, time=time, final=False, before=b, after=a, note=note, seg=seg))
    return pairs[:3]


def scan_video(src=None, poster=None, need_poster=False):
    """-> (mp4 path or None, poster path or None, reason)."""
    src = VIDEO_SRC if src is None else src
    poster = VIDEO_POSTER if poster is None else poster
    if not src.exists():
        return None, None, "absent"
    if src.stat().st_size > VIDEO_MAX_BYTES:
        return None, None, f"skipped: {src.stat().st_size / 1048576:.1f} MB is over 15 MB"
    if need_poster and not poster.exists():
        return None, None, "skipped: poster missing"
    return src, (poster if poster.exists() else None), "ok"


def scan_map():
    for d in FINAL_DIRS:
        for ext in (".png", ".jpg"):
            p = d / ("layout_map_day" + ext)
            if p.exists():
                return p, True
    p = TEST / "layout_map_day.png"
    return (p, False) if p.exists() else (None, False)


def render_times():
    entries = []
    for f in LOG_FILES:
        d = load_json(f, [])
        if isinstance(d, list):
            entries += [e for e in d if isinstance(e, dict) and "seconds" in e]

    def rng(res):
        e = [x for x in entries if x.get("res") == res and x.get("seconds")]
        if not e:
            return None
        s = sorted(float(x["seconds"]) for x in e)
        spp = sorted({x.get("samples") for x in e if x.get("samples")})
        return s[0], s[-1], spp, len(e)
    return rng("2560x1440"), rng("1280x720")


def scene_stats():
    """Scene statistics exactly as the last assembly audit wrote them (no fallbacks)."""
    return load_json(ROOT / "reports" / "assembly_audit.json", {}).get("stats", {})


def _grab(path, pattern):
    try:
        m = re.search(pattern, Path(path).read_text(encoding="utf-8"))
        return int(m.group(1).replace(",", "")) if m else None
    except OSError:
        return None


def street_lamps(path):
    """The street-light count from the most recent round of reports/assembly.md: every statement of the
    count is collected and the last one in the file wins (round 3's "(21 in total)" supersedes round 2)."""
    try:
        txt = Path(path).read_text(encoding="utf-8")
    except OSError:
        return None
    hits = [(m.start(), m.group(1)) for m in re.finditer(r"Street lights\*\*:\s*([\d,]+)", txt)]
    hits += [(m.start(), m.group(1)) for m in
             re.finditer(r"[Ss]treet lights[^\n]*?\(([\d,]+) in total\)", txt)]
    return int(max(hits)[1].replace(",", "")) if hits else None


def light_counts():
    """Practical lights, read from the asset and assembly reports at build time."""
    R = ROOT / "reports"
    parts = [
        ("dock", _grab(R / "dock.md", r"LGT_Dock`\*\* holds ([\d,]+) lights")),
        ("shop", _grab(R / "shop.md", r"([\d,]+) lights in `LGT_Shop`")),
        ("on its sign", _grab(R / "shop.md", r"([\d,]+) lights in `LGT_ShopRoadSign`")),
        ("tiki bar", _grab(R / "dock.md", r"LGT_TikiHut`\*\* holds ([\d,]+) lights")),
        ("street lamps", street_lamps(R / "assembly.md")),
    ]
    return [(k, v) for k, v in parts if v]


# ----------------------------------------------------------------------------- page
def fig_rows(stats, times, video=None):
    final_t, test_t = times
    bc = stats.get("by_category", {})
    n_libs = len([p for p in (ROOT / "assets").glob("*.blend") if "smoketest" not in p.name])
    rows = []
    if "objects_total" in stats:
        rows.append(("Objects in the assembled scene", fmt_int(stats["objects_total"])))
    if "mesh_instances" in stats:
        extra = f", plus {fmt_int(stats['gn_points'])} scatter points" if "gn_points" in stats else ""
        rows.append(("Mesh instances", fmt_int(stats["mesh_instances"]) + extra))
    if "rendered_tris" in stats:
        rows.append(("Triangles rendered, counting instances", f"≈ {stats['rendered_tris'] / 1e9:.2f} billion"))
    rows += [
        ("Terrain and seabed", "2,072,702 triangles"),
        ("Water, one closed mesh", "1,228,778 triangles"),
        ("Vegetation models", "1,653,757 triangles in 44 models, plus 12 palm models (507 k)"),
    ]
    plants = [(bc.get("palm"), "palms"), (bc.get("mangrove"), "mangroves"), (bc.get("veg"), "other plants")]
    plants = [f"{fmt_int(n)} {w}" for n, w in plants if n]
    if plants:
        rows.append(("Plant instances", ", ".join(plants)))
    rows.append(("Asset library files", f"{n_libs}, each written by its own script"))
    if "materials" in stats and "images" in stats:
        rows.append(("Materials and texture images", f"{fmt_int(stats['materials'])} and {fmt_int(stats['images'])}"))
    lights = light_counts()
    if lights:
        txt = []
        for k, v in lights:
            if k == "on its sign" and txt:
                txt[-1] += f" (+{v} on its sign)"
            else:
                txt.append(f"{k} {v}")
        rows.append(("Practical lights at dusk", ", ".join(txt)))
    rows.append(("Samples per pixel", "256 final (adaptive), 128 preview"))
    if video:
        r = FILM_RENDER
        rows.append(("Film", f"{FILM['length']}, {FILM['res']}, {FILM['fps']} fps, {FILM['shots']} shots"))
        rows.append(("Film frames rendered", f"{fmt_int(r['frames'])} at {r['resolution']}, {r['samples']} samples"))
        rows.append(("Film render (remote)", f"{r['hardware']}, {r['seconds_per_frame']}"))
        if r.get("total_hours"):
            rows.append(("Film render time", r["total_hours"] if isinstance(r["total_hours"], str)
                         else f"about {r['total_hours']:g} hours in total"))
        if r.get("rental_cost"):
            rows.append(("Film rental cost", str(r["rental_cost"])))
    if final_t:
        lo, hi, spp, n = final_t
        rows.append(("Render time, 2560 × 1440", f"{lo:.0f}–{hi:.0f} s per frame ({n} frames, GPU)"))
    if test_t:
        lo, hi, spp, n = test_t
        rows.append(("Render time, 1280 × 720 preview", f"{lo:.1f}–{hi:.1f} s per frame (GPU)"))
    rows += [
        ("Film pass", "1.9 s per 2560 × 1440 frame"),
        ("Machine for the stills" if video else "Machine", "MacBook Pro, Apple M4 Pro, 16-core GPU (Metal), 24 GB"),
    ]
    return rows


def img_tag(rec, alt, cls="", lazy=True, sizes="100vw", extra=""):
    """rec: dict(srcset=[(rel,w,h)...] ascending, default=(rel,w,h))."""
    rel, w, h = rec["default"]
    srcset = ", ".join(f"{r} {ww}w" for r, ww, _ in rec["srcset"])
    attrs = [f'src="{esc(rel)}"', f'srcset="{esc(srcset)}"', f'sizes="{esc(sizes)}"',
             f'width="{w}"', f'height="{h}"', f'alt="{esc(alt)}"', 'decoding="async"']
    if lazy:
        attrs.append('loading="lazy"')
    if cls:
        attrs.insert(0, f'class="{cls}"')
    if extra:
        attrs.append(extra)
    return "<img " + " ".join(attrs) + ">"


FILM_CSS = r"""
/* film */
.film{margin:0}
.film video{display:block;width:100%;height:auto;aspect-ratio:16/9;background:var(--surface);object-fit:contain}
.film figcaption{color:var(--muted);margin-top:12px;text-transform:none;letter-spacing:.02em}
.film-note{color:var(--muted);font-size:.92rem;max-width:46em;margin:14px 0 0}
.acts{display:grid;grid-template-columns:minmax(0,1fr);gap:22px;margin-top:28px}
@media (min-width:760px){.acts{grid-template-columns:repeat(3,minmax(0,1fr));gap:32px}}
.act h3{color:var(--accent);margin:0 0 6px;font-weight:500}
.act:last-child h3{color:var(--coral)}
.act ol{list-style:none;margin:0;padding:0}
.act li{display:grid;grid-template-columns:2.2em minmax(0,1fr);padding:7px 0;border-top:1px solid var(--line);font-size:.92rem;line-height:1.4}
.act .n{font-family:var(--mono);font-size:.72rem;color:var(--muted);padding-top:.15em}

"""

CSS = r"""
:root{
  color-scheme:dark;
  --ink:#0a1013;--surface:#121a1e;--surface-2:#182227;--line:rgba(255,255,255,.09);--line-2:rgba(255,255,255,.16);
  --text:#ece6da;--muted:#9aa7a6;--accent:#46d3c7;--coral:#ff8f63;--on-image:#f4efe6;
  --scrim:rgba(6,10,12,.82);--scrim-0:rgba(6,10,12,0);--chip:rgba(10,16,19,.74);--backdrop:rgba(5,8,10,.94);
  --display:"Fraunces",Georgia,"Times New Roman",serif;
  --sans:"Instrument Sans",system-ui,-apple-system,"Segoe UI",sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,"SFMono-Regular",Menlo,monospace;
  --max:1180px;--fade:150ms;
  background:var(--ink);
}
html,body{margin:0;background:var(--ink)}
.lhk{background:var(--ink);color:var(--text);font-family:var(--sans);font-size:17px;line-height:1.6;
  -webkit-font-smoothing:antialiased;overflow-x:clip;min-height:100vh}
.lhk *,.lhk *::before,.lhk *::after{box-sizing:border-box}
.lhk img{display:block;max-width:100%;height:auto}
.lhk a{color:var(--accent);text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:3px}
.lhk a:hover{color:var(--text)}
.lhk :focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:2px}
.lhk button{font:inherit;color:inherit}
.wrap{max-width:var(--max);margin:0 auto;padding-left:max(16px, env(safe-area-inset-left, 0px));
  padding-right:max(16px, env(safe-area-inset-right, 0px))}
.mono{font-family:var(--mono);font-size:.74rem;letter-spacing:.06em;text-transform:uppercase}
.muted{color:var(--muted)}

/* hero */
.hero{position:relative;background:var(--ink)}
.hero-media{position:relative;width:100%;aspect-ratio:16/9;max-height:90svh;overflow:hidden;background:var(--surface)}
.hero-media img{width:100%;height:100%;object-fit:cover}
.hero-text{padding-top:22px;padding-bottom:8px}
.hero h1{font-family:var(--display);font-weight:400;font-optical-sizing:auto;font-size:clamp(2.5rem,8vw,6.2rem);
  line-height:.98;letter-spacing:-.02em;margin:0}
.hero .sub{font-size:clamp(1rem,1.6vw,1.2rem);margin:.6em 0 0;max-width:40ch;color:var(--text)}
.strip{list-style:none;margin:20px 0 0;padding:0;display:flex;flex-wrap:wrap;gap:8px 26px}
.strip li{display:flex;align-items:center;gap:9px}
.strip li::before{content:"";width:5px;height:5px;background:var(--accent)}
@media (min-width:760px){
  .hero-text{position:absolute;left:0;right:0;bottom:0;padding-top:120px;padding-bottom:44px;
    background:linear-gradient(to top,var(--scrim),var(--scrim-0))}
  .hero-text .inner{color:var(--on-image)}
  .hero .sub{color:var(--on-image)}
}

/* sections */
section.block{padding:88px 0 0}
.lead{font-size:clamp(1.08rem,1.7vw,1.3rem);line-height:1.6;max-width:44em;margin:0;padding-top:56px}
.lead p{margin:0 0 1em}
.lead .honest{color:var(--muted);font-size:.84em}
.head{border-top:1px solid var(--line);padding-top:20px;margin-bottom:28px}
.kicker{color:var(--accent);margin:0 0 10px}
.head h2{font-family:var(--display);font-weight:400;font-size:clamp(1.9rem,4.2vw,3rem);line-height:1.05;
  letter-spacing:-.015em;margin:0}
.head p{color:var(--muted);max-width:40em;margin:12px 0 0}
.standin{color:var(--muted);margin:14px 0 0;text-transform:none;letter-spacing:.02em;display:flex;gap:10px;align-items:baseline}
.standin::before{content:"";flex:0 0 7px;height:7px;border-radius:50%;background:var(--coral);transform:translateY(-1px)}

/* stepper */
.stage{position:relative;aspect-ratio:16/9;background:var(--surface);overflow:hidden}
.stage-img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:0;transition:opacity var(--fade) linear}
.stage-img.on{opacity:1}
.stage-count{position:absolute;left:12px;top:12px;background:var(--chip);color:var(--on-image);padding:4px 8px}
.seg{display:inline-flex;flex-wrap:wrap;gap:4px;border:1px solid var(--line);border-radius:999px;padding:3px;margin:0 0 16px}
.seg button{background:none;border:0;border-radius:999px;padding:6px 14px;cursor:pointer;color:var(--muted);font-size:.9rem}
.seg button[aria-pressed="true"]{background:var(--surface-2);color:var(--text)}
.stage-nav{display:flex;gap:8px;margin-top:14px;align-items:stretch}
.navbtn{flex:0 0 44px;min-height:44px;background:var(--surface);border:1px solid var(--line);cursor:pointer;
  display:grid;place-items:center;font-size:1.15rem;line-height:1}
.navbtn:disabled{opacity:.35;cursor:default}
.steps{flex:1;min-width:0;display:flex;gap:2px;overflow-x:auto;scroll-snap-type:x mandatory;scrollbar-width:none;
  overscroll-behavior-x:contain}
.steps::-webkit-scrollbar{display:none}
.step{flex:1 0 96px;scroll-snap-align:start;background:none;border:0;border-top:2px solid var(--line);
  padding:9px 8px 6px;text-align:left;cursor:pointer;color:var(--muted)}
.step .n{display:block;font-family:var(--mono);font-size:.74rem;letter-spacing:.06em}
.step .t{display:block;font-size:.86rem;line-height:1.25;white-space:nowrap}
.step:hover{color:var(--text)}
.step[aria-current="step"]{border-top-color:var(--accent);color:var(--text)}
.step[aria-current="step"] .n{color:var(--accent)}
.cap{display:grid;grid-template-columns:minmax(0,1fr);gap:8px 48px;margin-top:26px;min-height:13.5em}
.cap h3{font-family:var(--display);font-weight:400;font-size:clamp(1.45rem,2.6vw,2rem);line-height:1.1;margin:0}
.cap .key{color:var(--muted);margin:10px 0 0}
.cap p.body{margin:0}
.cap .note{color:var(--accent);margin:14px 0 0;text-transform:none;letter-spacing:.01em;font-size:.8rem}
@media (min-width:900px){.cap{grid-template-columns:minmax(0,.8fr) minmax(0,1.2fr);min-height:11em}}

/* bands */
.band{margin-top:64px}

.band-head{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 18px;margin-bottom:18px}
.band-head h3{font-family:var(--display);font-weight:400;font-size:clamp(1.5rem,3vw,2.1rem);margin:0;line-height:1.1}
.band-head p{margin:0;color:var(--muted);flex:1 1 22em;max-width:46em}
.band-head .mono{color:var(--accent)}
.band.dusk .band-head .mono{color:var(--coral)}
.shot{appearance:none;-webkit-appearance:none;display:block;width:100%;background:none;border:0;padding:0;margin:0;
  text-align:left;cursor:zoom-in;color:inherit}
.shot .frame{aspect-ratio:16/9;background:var(--surface);overflow:hidden}
.shot img{width:100%;height:100%;object-fit:cover;transition:opacity .25s ease}
.shot:hover img{opacity:.88}
.shot .t{display:block;margin-top:10px;font-size:.98rem;line-height:1.3}
.shot .l{display:block;color:var(--muted);font-size:.92rem;line-height:1.45;margin-top:2px}
.shot .c{display:block;color:var(--muted);margin-top:6px;font-size:.68rem;overflow-wrap:anywhere}
.shot.leadshot .t{font-family:var(--display);font-size:clamp(1.15rem,2vw,1.45rem);margin-top:14px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:26px 12px;margin-top:30px}
.grid .l{display:none}
@media (min-width:640px){.grid .l{display:block}}
@media (min-width:900px){.grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:34px 18px}}

/* lightbox */
dialog.lb{width:100%;height:100%;max-width:100%;max-height:100%;margin:0;padding:0;border:0;background:var(--backdrop);color:var(--text)}
dialog.lb::backdrop{background:var(--backdrop)}
.lb-in{height:100%;display:grid;grid-template-rows:minmax(0,1fr) auto;padding:max(12px, env(safe-area-inset-top, 0px))
  max(16px, env(safe-area-inset-right, 0px)) max(12px, env(safe-area-inset-bottom, 0px)) max(16px, env(safe-area-inset-left, 0px))}
.lb-fig{margin:0;min-height:0;display:grid;place-items:center}
.lb-fig img{max-width:100%;max-height:100%;width:auto;height:auto;object-fit:contain}
.lb-bar{display:flex;flex-wrap:wrap;gap:12px 20px;align-items:center;justify-content:space-between;padding-top:12px;
  max-width:var(--max);width:100%;margin:0 auto}
.lb-cap{min-width:0;flex:1 1 18em}
.lb-cap .t{font-family:var(--display);font-size:1.25rem;line-height:1.2}
.lb-cap .l{color:var(--muted);font-size:.92rem}
.lb-cap .c{color:var(--accent);margin-top:4px;overflow-wrap:anywhere}
.lb-btns{display:flex;gap:8px}
.lb-btns button{min-width:44px;min-height:44px;background:var(--surface);border:1px solid var(--line);cursor:pointer;padding:0 14px}

/* compare */
.cmp-wrap .seg{margin-bottom:16px}
.cmp{position:relative;aspect-ratio:16/9;background:var(--surface);overflow:hidden;touch-action:pan-y;cursor:ew-resize;
  user-select:none;-webkit-user-select:none;--pos:50%}
.cmp img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none}
.cmp .before{clip-path:inset(0 calc(100% - var(--pos)) 0 0)}
.cmp input{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;pointer-events:none}
.cmp .handle{position:absolute;top:0;bottom:0;left:var(--pos);width:2px;margin-left:-1px;background:var(--on-image);pointer-events:none}
.cmp .knob{position:absolute;top:50%;left:50%;width:42px;height:42px;margin:-21px 0 0 -21px;border-radius:50%;
  background:var(--chip);border:2px solid var(--on-image);display:grid;place-items:center;color:var(--on-image);
  font-size:.9rem;letter-spacing:.1em}
.cmp:has(input:focus-visible) .knob,.cmp.kb .knob{outline:2px solid var(--accent);outline-offset:3px}
.cmp .tag{position:absolute;top:12px;background:var(--chip);color:var(--on-image);padding:4px 8px;pointer-events:none}
.cmp .tag.l{left:12px}.cmp .tag.r{right:12px}
.cmp-cap{margin-top:12px;color:var(--muted)}

/* build */
.build{display:grid;grid-template-columns:minmax(0,1fr);gap:48px}
@media (min-width:900px){.build{grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:64px}}
.pipe{list-style:none;margin:0;padding:0;counter-reset:p}
.pipe li{counter-increment:p;display:grid;grid-template-columns:2.6em minmax(0,1fr);padding:16px 0;border-top:1px solid var(--line)}
.pipe li::before{content:counter(p,decimal-leading-zero);font-family:var(--mono);font-size:.78rem;color:var(--accent);padding-top:.25em}
.pipe b{font-weight:600;display:block}
.pipe span{color:var(--muted)}
.figs{width:100%;border-collapse:collapse;font-size:.92rem}
.figs caption{text-align:left;color:var(--muted);padding-bottom:10px}
.figs th,.figs td{border-top:1px solid var(--line);padding:10px 0;vertical-align:top;text-align:left}
.figs th{font-weight:400;color:var(--muted);padding-right:16px;width:46%}
.figs td{font-family:var(--mono);font-size:.82rem;overflow-wrap:anywhere}

/* honest */
.lists{display:grid;grid-template-columns:minmax(0,1fr);gap:40px}
@media (min-width:900px){.lists{grid-template-columns:repeat(2,minmax(0,1fr));gap:64px}}
.lists h3{font-family:var(--display);font-weight:400;font-size:1.5rem;margin:0 0 6px}
.lists ul{list-style:none;margin:0;padding:0}
.lists li{position:relative;padding:12px 0 12px 22px;border-top:1px solid var(--line)}
.lists li::before{content:"";position:absolute;left:0;top:1.25em;width:8px;height:8px;background:var(--accent)}
.lists .short li::before{background:var(--coral)}

/* map */
.map{position:relative;margin:0;background:var(--surface)}
.pin{position:absolute;width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;background:var(--chip);
  border:1.5px solid var(--on-image);color:var(--on-image);font-family:var(--mono);font-size:.66rem;display:grid;place-items:center}
@media (max-width:520px){.pin{width:18px;height:18px;margin:-9px 0 0 -9px;font-size:.58rem}}
.legend{list-style:none;margin:22px 0 0;padding:0;columns:2 250px;column-gap:40px}
.legend li{break-inside:avoid;display:grid;grid-template-columns:2.2em minmax(0,1fr);padding:6px 0;border-top:1px solid var(--line);font-size:.95rem}
.legend .n{font-family:var(--mono);font-size:.74rem;color:var(--accent);padding-top:.2em}
.map-note{color:var(--muted);margin-top:14px}

/* footer */
.foot{margin-top:96px;padding:28px 0 48px;border-top:1px solid var(--line);color:var(--muted);font-size:.9rem}
.foot ul{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:8px 28px}
.foot .status{margin-top:16px}

@media (max-width:640px){
  .lhk{font-size:16px}
  section.block{padding-top:64px}
}
@media (prefers-reduced-motion:reduce){
  .lhk *{transition:none!important;animation:none!important;scroll-behavior:auto!important}
}
"""

JS = r"""
(function(){
  var D = /*__DATA__*/null;
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
  var store = {
    get: function(k){ try { return window.localStorage.getItem(k); } catch(e){ return null; } },
    set: function(k,v){ try { window.localStorage.setItem(k,v); } catch(e){} }
  };
  var pre = {};
  function preload(u){ if(!u || pre[u]) return; var im = new Image(); im.decoding = 'async'; im.src = u; pre[u] = im; }
  function pad(n){ return (n < 10 ? '0' : '') + n; }

  /* ---------- stage stepper ---------- */
  var st = document.getElementById('stepper');
  if (st && D.sets.length) {
    var layers = st.querySelectorAll('.stage-img');
    var front = 0, si = 0, set = 0;
    var steps = st.querySelectorAll('.step');
    var segs = st.querySelectorAll('[data-set]');
    var prev = st.querySelector('[data-prev]'), next = st.querySelector('[data-next]');
    var el = {
      title: st.querySelector('[data-cap-title]'), key: st.querySelector('[data-cap-key]'),
      body: st.querySelector('[data-cap-body]'), note: st.querySelector('[data-cap-note]'),
      count: st.querySelector('[data-count]')
    };
    var saved = parseInt(store.get('lhk-set') || '0', 10);
    if (saved >= 0 && saved < D.sets.length) set = saved;
    function img(s, i){ return D.sets[s].imgs[i]; }
    function show(i, s){
      if (s === undefined) s = set;
      i = Math.max(0, Math.min(7, i));
      var changed = (i !== si || s !== set);
      si = i; set = s;
      var S = D.stages[i], im = img(s, i);
      el.title.textContent = S.title; el.key.textContent = S.key;
      el.body.textContent = S.body; el.note.textContent = S.note;
      el.count.textContent = 'Stage ' + pad(i + 1) + ' / 08';
      for (var k = 0; k < steps.length; k++) {
        if (k === i) steps[k].setAttribute('aria-current', 'step'); else steps[k].removeAttribute('aria-current');
      }
      for (var j = 0; j < segs.length; j++) segs[j].setAttribute('aria-pressed', j === s ? 'true' : 'false');
      prev.disabled = (i === 0); next.disabled = (i === 7);
      var cur = layers[front], back = layers[1 - front];
      var alt = D.sets[s].label + ', stage ' + pad(i + 1) + ': ' + S.title;
      if (changed) {
        back.onload = null;
        var swap = function(){
          back.classList.add('on'); back.removeAttribute('aria-hidden');
          cur.classList.remove('on'); cur.setAttribute('aria-hidden', 'true');
          front = 1 - front;
        };
        back.width = im.w; back.height = im.h; back.alt = alt;
        back.loading = 'eager';
        if (back.getAttribute('src') === im.src && back.complete) { swap(); }
        else {
          back.src = im.src;
          if (back.decode) back.decode().then(swap, swap); else back.onload = swap;
        }
      } else { cur.alt = alt; }
      [i - 1, i + 1, i + 2].forEach(function(n){ if (n >= 0 && n < 8) preload(img(s, n).src); });
      var sb = steps[i], p = sb && sb.parentNode;
      if (p && p.scrollWidth > p.clientWidth) {
        var pr = p.getBoundingClientRect(), br = sb.getBoundingClientRect();
        var d = br.left < pr.left ? br.left - pr.left : (br.right > pr.right ? br.right - pr.right : 0);
        if (d) p.scrollBy({left: d, behavior: (reduce && reduce.matches) ? 'auto' : 'smooth'});
      }
    }
    for (var k = 0; k < steps.length; k++) (function(k){
      steps[k].addEventListener('click', function(){ show(k); });
    })(k);
    for (var j = 0; j < segs.length; j++) (function(j){
      segs[j].addEventListener('click', function(){ store.set('lhk-set', String(j)); show(si, j);
        for (var n = 0; n < 8; n++) preload(img(j, n).src); });
    })(j);
    prev.addEventListener('click', function(){ show(si - 1); });
    next.addEventListener('click', function(){ show(si + 1); });
    st.addEventListener('keydown', function(e){
      var t = e.target;
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA')) return;
      var n = null;
      if (e.key === 'ArrowRight') n = si + 1; else if (e.key === 'ArrowLeft') n = si - 1;
      else if (e.key === 'Home') n = 0; else if (e.key === 'End') n = 7;
      if (n === null) return;
      e.preventDefault(); show(n);
      if (t && t.classList && t.classList.contains('step')) steps[si].focus();
    });
    if ('IntersectionObserver' in window) {
      var io = new IntersectionObserver(function(es){
        if (es.some(function(x){ return x.isIntersecting; })) {
          for (var n = 0; n < 3; n++) preload(img(set, n).src); io.disconnect();
        }
      }, {rootMargin: '600px'});
      io.observe(st);
    }
    show(0, set);
  }

  /* ---------- lightbox ---------- */
  var lb = document.getElementById('lb');
  if (lb && D.shots.length) {
    var li = 0, opener = null;
    var lim = lb.querySelector('img');
    var lt = lb.querySelector('[data-lb-title]'), ll = lb.querySelector('[data-lb-line]'), lc = lb.querySelector('[data-lb-cam]');
    function render(){
      var s = D.shots[li];
      lim.width = s.w; lim.height = s.h; lim.alt = s.alt;
      lim.src = s.mid;
      if (s.full !== s.mid) {
        var want = s.full, im = new Image();
        im.onload = function(){ if (D.shots[li].full === want) lim.src = want; };
        im.src = want;
      }
      lt.textContent = s.title; ll.textContent = s.line;
      lc.textContent = s.cam + ' · ' + s.time + (s.preview ? ' · preview render, ' + s.res : ' · ' + s.res) +
        ' · ' + (li + 1) + ' / ' + D.shots.length;
      [li - 1, li + 1].forEach(function(n){ var x = D.shots[(n + D.shots.length) % D.shots.length]; preload(x.full); });
    }
    function open(i, from){
      li = i; opener = from || null; render();
      if (typeof lb.showModal === 'function') lb.showModal(); else lb.setAttribute('open', '');
      var c = lb.querySelector('[data-lb-close]'); if (c) c.focus();
    }
    function close(){ if (typeof lb.close === 'function') lb.close(); else { lb.removeAttribute('open'); onClose(); } }
    function onClose(){ if (opener) opener.focus(); }
    function step(d){ li = (li + d + D.shots.length) % D.shots.length; render(); }
    document.querySelectorAll('[data-shot]').forEach(function(b){
      b.addEventListener('click', function(){ open(parseInt(b.getAttribute('data-shot'), 10), b); });
    });
    lb.querySelector('[data-lb-prev]').addEventListener('click', function(){ step(-1); });
    lb.querySelector('[data-lb-next]').addEventListener('click', function(){ step(1); });
    lb.querySelector('[data-lb-close]').addEventListener('click', close);
    lb.addEventListener('close', onClose);
    lb.addEventListener('keydown', function(e){
      if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
      else if (e.key === 'Escape' && typeof lb.showModal !== 'function') { close(); }
    });
    lb.addEventListener('click', function(e){
      if (e.target === lb || e.target.classList.contains('lb-fig') || e.target.classList.contains('lb-in')) close();
    });
  }

  /* ---------- before / after ---------- */
  var cw = document.getElementById('compare');
  if (cw && D.compare.length) {
    var c = cw.querySelector('.cmp'), r = c.querySelector('input');
    var bI = c.querySelector('.before'), aI = c.querySelector('.after'), cap = cw.querySelector('[data-cmp-cap]');
    var cs = cw.querySelectorAll('[data-cmp]');
    function setPos(v){ v = Math.max(0, Math.min(100, v)); r.value = v; c.style.setProperty('--pos', v + '%');
      r.setAttribute('aria-valuetext', Math.round(v) + '% ungraded'); }
    function pick(i){
      var p = D.compare[i];
      bI.src = p.before; bI.width = p.w; bI.height = p.h; bI.alt = p.label + ', ungraded render';
      aI.src = p.after; aI.width = p.w; aI.height = p.h; aI.alt = p.label + ', finished frame';
      cap.textContent = p.caption;
      for (var k = 0; k < cs.length; k++) cs[k].setAttribute('aria-pressed', k === i ? 'true' : 'false');
    }
    for (var k = 0; k < cs.length; k++) (function(k){ cs[k].addEventListener('click', function(){ pick(k); }); })(k);
    r.addEventListener('input', function(){ setPos(parseFloat(r.value)); });
    r.addEventListener('keydown', function(){ c.classList.add('kb'); });
    r.addEventListener('blur', function(){ c.classList.remove('kb'); });
    var drag = false;
    function at(e){ var b = c.getBoundingClientRect(); setPos((e.clientX - b.left) / b.width * 100); }
    c.addEventListener('pointerdown', function(e){
      drag = true; c.classList.remove('kb'); at(e);
      try { c.setPointerCapture(e.pointerId); } catch(x){}
      try { r.focus({preventScroll: true}); } catch(x){ r.focus(); }
    });
    c.addEventListener('pointermove', function(e){ if (drag) at(e); });
    ['pointerup', 'pointercancel', 'lostpointercapture'].forEach(function(t){ c.addEventListener(t, function(){ drag = false; }); });
    setPos(50);
  }
})();
"""


def build_page(frames, hero, sets, pairs, mapimg, stats, times, slots, any_final, video=None, buildup=None):
    shots = []      # lightbox list
    def shot_json(rec, slot):
        cam = slot["cam"]
        title, line, alt = cam_text(cam, slot["time"])
        full, mid = rec["full"], rec["mid"]
        return dict(full=full[0], mid=mid[0], w=full[1], h=full[2], title=title, line=line, cam=cam,
                    time=TIME_LABEL[slot["time"]], alt=f"{alt}, {TIME_ALT[slot['time']]}",
                    preview=not slot["final"], res=f"{full[1]} × {full[2]}")

    out = []
    A = out.append
    A('<title>Little Heron Key</title>')
    A('<meta name="claude:viewport-fit-sides" content="cover">')
    A('<link rel="preconnect" href="https://fonts.googleapis.com">')
    A('<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>')
    A(f'<link rel="stylesheet" href="{esc(FONTS)}">')
    A("<style>" + CSS + (FILM_CSS if (video or buildup) else "") + "</style>")
    A('<div class="lhk">')

    # hero
    n_preview = sum(1 for s in slots if not s["final"])
    res_label = "2560 × 1440" if any_final else "1280 × 720 previews"
    A('<header class="hero">')
    if hero:
        rec, slot = hero
        title, line, alt = cam_text(slot["cam"], slot["time"])
        A('<div class="hero-media">' + img_tag(rec["img"], f"{alt}, {TIME_ALT[slot['time']]}", lazy=False,
                                                sizes="100vw", extra='fetchpriority="high"') + '</div>')
    A('<div class="hero-text"><div class="wrap inner">')
    A('<h1>Little Heron Key</h1>')
    A('<p class="sub">An invented corner of the Florida Keys, built entirely by script and path-traced '
      'one stage at a time.</p>')
    A(f'<ul class="strip mono"><li>Blender 5.3 · Cycles</li><li>{res_label}</li><li>3 times of day</li></ul>')
    A('</div></div></header>')

    A('<main>')
    # lead
    A('<div class="wrap"><div class="lead">')
    A('<p>Little Heron Key is a place that does not exist: two low keys joined by a highway bridge, a bait '
      'shop with a pier, pastel stilt houses, mangroves, seagrass flats and boats, every piece of it '
      'generated or placed by scripts in Blender 5.3 and rendered with Cycles. It was made as a study of how a modern '
      f'open-world game frame is put together, built up in the order of stages described in '
      f'<a href="{esc(ARTICLE)}" rel="noopener noreferrer">the rendering breakdown this study follows</a>.</p>')
    A('<p class="honest">To be clear about what it is not: this is offline path tracing, taking seconds to '
      'minutes per frame on an Apple M4 Pro laptop, not a real-time engine. It reproduces the look and the '
      'order of construction, not the performance.</p>')
    A('</div></div>')

    # optional film (only when renders/final/flythrough.mp4 exists, or with --video)
    if video:
        A('<section class="block" aria-labelledby="h-film"><div class="wrap">')
        A('<div class="head"><p class="kicker mono">The film</p><h2 id="h-film">One minute on the key</h2>'
          '<p>Eleven shots in three acts over one connected place, from midday to dark. Every move runs at '
          'constant speed through the cuts; the acts meet in short dissolves.</p></div>')
        A(f'<figure class="film"><video controls muted playsinline preload="metadata" '
          f'width="{video["w"]}" height="{video["h"]}" poster="{esc(video["poster"])}" '
          f'aria-label="Little Heron Key, a 60-second film in three acts">'
          f'<source src="{esc(video["rel"])}" type="video/mp4"></video>'
          f'<figcaption class="mono">{esc(FILM["length"])} · {esc(FILM["res"])} · {FILM["fps"]} fps · silent · '
          f'path-traced frame by frame with the same film treatment as the stills</figcaption></figure>')
        A(f'<p class="film-note">{esc(film_render_sentence())}</p>')
        A('<div class="acts">')
        n = 0
        for act, shots_ in FILM_ACTS:
            A(f'<div class="act"><h3 class="mono">{esc(act)}</h3><ol>')
            for sh in shots_:
                n += 1
                A(f'<li><span class="n">{n:02d}</span><span>{esc(sh)}</span></li>')
            A('</ol></div>')
        A('</div>')
        A('</div></section>')

    # optional second film (only when renders/final/buildup.mp4 and its poster exist, or with --buildup-video)
    if buildup:
        same = "the film above" if video else "the main film"
        A('<section class="block" aria-labelledby="h-buildup"><div class="wrap">')
        A('<div class="head"><p class="kicker mono">The making-of film</p><h2 id="h-buildup">Built from the ground '
          f'up</h2><p>The same eleven shots and camera moves as {same}. Each scene starts as bare land that rises '
          'from flat, the geometry goes up piece by piece in grey, and then the picture is built in eight '
          'labelled stages: geometry, base colour, direct light and shadows, bounce light, reflections, water, '
          'sky and haze, final film.</p></div>')
        A(f'<figure class="film"><video controls muted playsinline preload="metadata" '
          f'width="{buildup["w"]}" height="{buildup["h"]}" poster="{esc(buildup["poster"])}" '
          f'aria-label="Built from the ground up: the scenes assembled stage by stage">'
          f'<source src="{esc(buildup["rel"])}" type="video/mp4"></video>'
          f'<figcaption class="mono">Eight stages: geometry · base colour · direct light and shadows · bounce '
          f'light · reflections · water · sky and haze · final film</figcaption></figure>')
        A('<p class="film-note">The stages are the renderer\'s own light passes of the same frames, added up one '
          'after another. The construction order is an animation made for this film, not a record of how the '
          'scene was actually modelled.</p>')
        A('</div></section>')

    # stepper
    A('<section class="block" aria-labelledby="h-stages"><div class="wrap" id="stepper">')
    A('<div class="head"><p class="kicker mono">The breakdown</p><h2 id="h-stages">One frame, eight stages</h2>'
      '<p>The same frame, rebuilt from its render passes in the order a game frame is assembled. Step through '
      'with the numbers, the arrows or the arrow keys.</p>')
    if sets and not sets[0]["final"]:
        A('<p class="standin mono">Stand-in: stages cropped from the film test sheet at 480 × 270. The '
          'full-resolution breakdowns of the final frames are still rendering.</p>')
    A('</div>')
    if sets:
        if len(sets) > 1:
            A('<div class="seg" role="group" aria-label="Breakdown frame">' +
              "".join(f'<button type="button" data-set="{i}" aria-pressed="{"true" if i == 0 else "false"}">'
                      f'{esc(s["label"])}</button>' for i, s in enumerate(sets)) + '</div>')
        s0 = sets[0]["imgs"]
        A('<figure class="stage" style="margin:0">')
        A(f'<img class="stage-img on" src="{esc(s0[0][0])}" width="{s0[0][1]}" height="{s0[0][2]}" '
          f'alt="{esc(sets[0]["label"] + ", stage 01: " + STAGES[0]["title"])}" loading="lazy" decoding="async">')
        A(f'<img class="stage-img" src="{esc(s0[1][0])}" width="{s0[1][1]}" height="{s0[1][2]}" '
          f'alt="{esc(sets[0]["label"] + ", stage 02: " + STAGES[1]["title"])}" loading="lazy" decoding="async" '
          f'aria-hidden="true">')
        A('<span class="stage-count mono" data-count>Stage 01 / 08</span>')
        A('</figure>')
        A('<div class="stage-nav">')
        A('<button type="button" class="navbtn" data-prev aria-label="Previous stage">&#8592;</button>')
        A('<div class="steps" role="group" aria-label="Stages">')
        for i, S in enumerate(STAGES):
            cur = ' aria-current="step"' if i == 0 else ""
            A(f'<button type="button" class="step" data-stage="{i}"{cur} title="{esc(S["key"])}">'
              f'<span class="n">{i + 1:02d}</span><span class="t">{esc(S["short"])}</span></button>')
        A('</div>')
        A('<button type="button" class="navbtn" data-next aria-label="Next stage">&#8594;</button>')
        A('</div>')
        S = STAGES[0]
        A('<div class="cap" aria-live="polite">')
        A(f'<div><h3 data-cap-title>{esc(S["title"])}</h3><p class="key mono" data-cap-key>{esc(S["key"])}</p></div>')
        A(f'<div><p class="body" data-cap-body>{esc(S["body"])}</p>'
          f'<p class="note mono" data-cap-note>{esc(S["note"])}</p></div>')
        A('</div>')
    A('</div></section>')

    # times of day
    A('<section class="block" aria-labelledby="h-times"><div class="wrap">')
    A('<div class="head"><p class="kicker mono">The gallery</p><h2 id="h-times">Three times of day</h2>'
      '<p>The same scene under three sun positions, each with its own sky, exposure and grade. Select any '
      'frame to see it full size.</p>')
    if n_preview:
        A(f'<p class="standin mono">{n_preview} of {len(slots)} frames are 1280 × 720 preview renders; the '
          f'2560 × 1440 finals replace them as they finish.</p>')
    A('</div>')
    for time, blurb, _ in BANDS:
        items = [(r, s) for r, s in frames if s["time"] == time]
        if not items:
            continue
        A(f'<div class="band {time}">')
        A(f'<div class="band-head"><span class="mono">{len(items)} frames</span><h3>{TIME_LABEL[time]}</h3>'
          f'<p>{esc(blurb)}</p></div>')
        for k, (rec, slot) in enumerate(items):
            idx = len(shots)
            shots.append(shot_json(rec, slot))
            title, line, alt = cam_text(slot["cam"], slot["time"])
            altt = f"{alt}, {TIME_ALT[time]}"
            label = esc(f"Open full size: {title}, {TIME_LABEL[time].lower()}")
            if k == 0:
                A(f'<button type="button" class="shot leadshot" data-shot="{idx}" aria-label="{label}">'
                  f'<span class="frame" style="display:block">'
                  + img_tag(rec["img"], altt, sizes="(min-width: 1212px) 1180px, 100vw") +
                  f'</span><span class="t">{esc(title)}</span><span class="l">{esc(line)}</span>'
                  f'<span class="c mono">{esc(slot["cam"])}{"" if slot["final"] else " · preview"}</span></button>')
                A('<div class="grid">')
            else:
                A(f'<button type="button" class="shot" data-shot="{idx}" aria-label="{label}">'
                  f'<span class="frame" style="display:block">'
                  + img_tag(rec["img"], altt, sizes="(min-width: 900px) 380px, 50vw") +
                  f'</span><span class="t">{esc(title)}</span><span class="l">{esc(line)}</span>'
                  f'<span class="c mono">{esc(slot["cam"])}{"" if slot["final"] else " · preview"}</span></button>')
        A('</div></div>')
    A('</div></section>')

    # compare
    cmp_data = []
    if pairs:
        for p in pairs:
            title = cam_text(p["cam"], p["time"])[0]
            label = f"{title}, {TIME_LABEL[p['time']].lower()}" if p["final"] or not p["note"] else \
                f"{TIME_LABEL[p['time']]} ({p['note']})"
            seg = p.get("seg") or title
            cap = (f"{p['cam']} · {TIME_LABEL[p['time']].lower()} · drag, or use the arrow keys"
                   if p["final"] or not p["note"] else f"{p['note']} · drag, or use the arrow keys")
            if not p["final"]:
                cap = cap.replace(" · drag", " · stand-in · drag")
            cmp_data.append(dict(before=p["b"][0], after=p["a"][0], w=p["a"][1], h=p["a"][2], label=label,
                                 seg=seg, caption=cap))
        A('<section class="block" aria-labelledby="h-cmp"><div class="wrap cmp-wrap" id="compare">')
        A('<div class="head"><p class="kicker mono">The film pass</p><h2 id="h-cmp">Before and after the film '
          'pass</h2><p>Left of the line is the raw render through the plain tone map; right is the finished '
          'frame after exposure trim, bloom, halation, vignette, grade and grain.</p></div>')
        if len(cmp_data) > 1:
            A('<div class="seg" role="group" aria-label="Comparison frame">' +
              "".join(f'<button type="button" data-cmp="{i}" aria-pressed="{"true" if i == 0 else "false"}">'
                      f'{esc(c["seg"])}</button>' for i, c in enumerate(cmp_data)) + '</div>')
        c0 = cmp_data[0]
        A('<div class="cmp">')
        A(f'<img class="after" src="{esc(c0["after"])}" width="{c0["w"]}" height="{c0["h"]}" '
          f'alt="{esc(c0["label"] + ", finished frame")}" loading="lazy" decoding="async">')
        A(f'<img class="before" src="{esc(c0["before"])}" width="{c0["w"]}" height="{c0["h"]}" '
          f'alt="{esc(c0["label"] + ", ungraded render")}" loading="lazy" decoding="async">')
        A('<span class="tag l mono">Ungraded</span><span class="tag r mono">Finished</span>')
        A('<span class="handle"><span class="knob" aria-hidden="true">&#8249;&#8250;</span></span>')
        A('<input type="range" min="0" max="100" step="1" value="50" '
          'aria-label="Comparison divider: share of the frame shown ungraded">')
        A('</div>')
        A(f'<p class="cmp-cap mono" data-cmp-cap>{esc(c0["caption"])}</p>')
        A('</div></section>')

    # how it was built
    A('<section class="block" aria-labelledby="h-build"><div class="wrap">')
    A('<div class="head"><p class="kicker mono">The pipeline</p><h2 id="h-build">How it was built</h2></div>')
    A('<div class="build"><ol class="pipe">')
    for t, d in PIPELINE:
        A(f'<li><div><b>{esc(t)}</b><span>{esc(d)}</span></div></li>')
    A('</ol><table class="figs"><caption class="mono">Figures from the build reports</caption><tbody>')
    for k, v in fig_rows(stats, times, video or buildup):
        A(f'<tr><th scope="row">{esc(k)}</th><td>{esc(v)}</td></tr>')
    A('</tbody></table></div></div></section>')

    # honest lists
    shortcuts = list(SHORTCUTS)
    modelled = list(MODELLED)
    if video:
        shortcuts = [FILM_MOTION if x.startswith("Nothing is animated:") else x for x in shortcuts]
        modelled.append("The film's motion blur is rendered with each frame, not added afterwards.")
    A('<section class="block" aria-labelledby="h-honest"><div class="wrap">')
    A('<div class="head"><p class="kicker mono">Honesty</p><h2 id="h-honest">What is physically modelled, and '
      'what is a shortcut</h2></div>')
    A('<div class="lists"><div><h3>Modelled</h3><ul>' + "".join(f"<li>{esc(x)}</li>" for x in modelled) +
      '</ul></div><div class="short"><h3>Shortcuts</h3><ul>' + "".join(f"<li>{esc(x)}</li>" for x in shortcuts) +
      '</ul></div></div>')
    A('</div></section>')

    # map
    if mapimg:
        rel, w, h = mapimg
        A('<section class="block" aria-labelledby="h-map"><div class="wrap">')
        A('<div class="head"><p class="kicker mono">The layout</p><h2 id="h-map">The map</h2>'
          '<p>The whole location from straight above, north up: the bay side at the top, the ocean side at '
          'the bottom, the channel between the two keys.</p></div>')
        A('<figure class="map">')
        A(f'<img src="{esc(rel)}" width="{w}" height="{h}" loading="lazy" decoding="async" '
          f'alt="Top-down map of Little Heron Key: two wooded keys joined by a highway bridge across a deep blue '
          f'channel, an old viaduct beside it, a pier and boat basin on the bay side, seagrass flats and '
          f'mangrove islets to the north and a beach to the south">')
        for i, (x, y, _) in enumerate(MAP_PINS):
            A(f'<span class="pin" style="left:{x}%;top:{y}%" aria-hidden="true">{i + 1}</span>')
        A('</figure>')
        A('<ol class="legend">' + "".join(f'<li><span class="n">{i + 1}</span><span>{esc(t)}</span></li>'
                                          for i, (_, _, t) in enumerate(MAP_PINS)) + '</ol>')
        A('</div></section>')
    A('</main>')

    # footer
    A('<footer class="wrap foot">')
    A('<ul><li>Sky photographs: Poly Haven (CC0)</li><li>Props and some texture sets: Poly Haven (CC0)</li>'
      '<li>Built with Blender</li>'
      f'<li><a href="{esc(ARTICLE)}" rel="noopener noreferrer">The rendering breakdown this study follows</a></li></ul>')
    A('</footer>')

    # lightbox
    if shots:
        s0 = shots[0]
        A('<dialog class="lb" id="lb" aria-label="Full-size frame"><div class="lb-in">')
        A(f'<figure class="lb-fig"><img src="{esc(s0["mid"])}" width="{s0["w"]}" height="{s0["h"]}" '
          f'alt="{esc(s0["alt"])}" loading="lazy" decoding="async"></figure>')
        A('<div class="lb-bar"><div class="lb-cap"><div class="t" data-lb-title></div><div class="l" data-lb-line>'
          '</div><div class="c mono" data-lb-cam></div></div><div class="lb-btns">'
          '<button type="button" data-lb-prev aria-label="Previous frame">&#8592;</button>'
          '<button type="button" data-lb-next aria-label="Next frame">&#8594;</button>'
          '<button type="button" data-lb-close aria-label="Close">Close</button></div></div>')
        A('</div></dialog>')
    A('</div>')

    data = dict(stages=[dict(key=s["key"], title=s["title"], body=s["body"], note=s["note"]) for s in STAGES],
                sets=[dict(label=s["label"], imgs=[dict(src=r, w=w, h=h) for r, w, h in s["imgs"]]) for s in sets],
                shots=shots, compare=cmp_data)
    js = JS.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    A("<script>" + js + "</script>")
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------------------- self-check
def self_check(page, files):
    problems = []
    low = page.lower()
    for tag in ("<!doctype", "<html", "<head", "<body", "</html", "</head", "</body"):
        if re.search(re.escape(tag) + r"[\s>]", low):
            problems.append(f"forbidden tag {tag}")
    if not page.startswith("<title>Little Heron Key</title>\n<meta name=\"claude:viewport-fit-sides\" content=\"cover\">"):
        problems.append("page does not start with <title> then the viewport-fit meta")
    if low.count("<style") != 1 or low.count("<script") != 1:
        problems.append("need exactly one <style> and one <script>")
    refs = set(re.findall(r'\b(?:src|href|poster)="([^"]+)"', page))
    for ss in re.findall(r'srcset="([^"]+)"', page):
        refs |= {part.strip().split(" ")[0] for part in html.unescape(ss).split(",")}
    script = re.search(r"<script>(.*?)</script>", page, re.S)
    refs |= set(re.findall(r'"(img/[^"]+)"', script.group(1) if script else ""))   # paths in the JS data
    for r in sorted(refs):
        r = html.unescape(r)
        if r.startswith("https://fonts.googleapis.com") or r.startswith("https://fonts.gstatic.com"):
            continue
        if r == ARTICLE:
            continue
        if r not in files:
            problems.append(f"reference not in files.json: {r}")
        elif not Path(files[r]).exists():
            problems.append(f"missing source for {r}")
    if page.count(ARTICLE) < 1:
        problems.append("article link missing")
    for m in re.finditer(r"<img\b[^>]*>", page):
        t = m.group(0)
        for a in ("width=", "height=", "alt="):
            if a not in t:
                problems.append(f"img without {a}: {t[:80]}")
    css = re.search(r"<style>(.*?)</style>", page, re.S).group(1)
    css_nomq = re.sub(r"@media[^{]*\{", "{", css)
    for m in re.finditer(r"(?<![\w-])(min-width|width)\s*:\s*(\d+)px", css_nomq):
        if int(m.group(2)) > 360:
            problems.append(f"fixed CSS width over 360px: {m.group(0)}")
    for m in re.finditer(r"https?://[^\s\"')]+", page):
        u = m.group(0)
        if not (u.startswith("https://fonts.googleapis.com") or u.startswith("https://fonts.gstatic.com")
                or u == ARTICLE or u.startswith("http://www.w3.org")):
            problems.append(f"external URL: {u}")
    return problems


# ----------------------------------------------------------------------------- main
def frame_images(b, slot, full_w, full_q):
    cam, time, src = slot["cam"], slot["time"], slot["src"]
    folder = "final" if slot["final"] else "preview"
    base = f"img/{folder}/{cam}_{time}"
    sw, sh = sips_dims(src)
    t = b.jpg(f"{base}-640.jpg", src, THUMB_W, THUMB_Q, ANY_MAX_BYTES)
    th = (f"{base}-640.jpg",) + t
    m = b.jpg(f"{base}-1280.jpg", src, MID_W, MID_Q, ANY_MAX_BYTES)
    mid = (f"{base}-1280.jpg",) + m
    if sw > MID_W + 64:
        f = b.jpg(f"{base}.jpg", src, full_w, full_q, FULL_MAX_BYTES)
        full = (f"{base}.jpg",) + f
        srcset = [th, mid, full]
    else:
        full = mid
        srcset = [th, mid]
    return dict(full=full, mid=mid, thumb=th, img=dict(srcset=srcset, default=mid))


def run(profile):
    full_w, full_q = profile
    b = Builder()
    slots = scan_frames()
    frames = []
    for s in slots:
        if s["src"] is None:
            continue
        frames.append((frame_images(b, s, full_w, full_q), s))
    def frame_for(cam, time, final_only=False):
        return next(((r, s) for r, s in frames if s["cam"] == cam and s["time"] == time
                     and (s["final"] or not final_only)), None)
    hero = frame_for(*HERO_FINAL_FIRST, final_only=True)
    for cam, time in HERO_FALLBACK:
        if hero:
            break
        hero = frame_for(cam, time)
    sets = scan_breakdowns()
    for st in sets:
        st["imgs"] = []
        for i, (src, crop) in enumerate(st["srcs"]):
            rel = f"img/breakdown/{st['id']}/{STAGE_KEYS[i]}.jpg"
            st["imgs"].append((rel,) + b.jpg(rel, src, STAGE_W, STAGE_Q, ANY_MAX_BYTES, crop=crop))
    pairs = scan_compare()
    for p in pairs:
        stem = f"img/compare/{'final' if p['final'] else 'standin'}_{p['cam']}_{p['time']}"
        p["b"] = (f"{stem}_before.jpg",) + b.jpg(f"{stem}_before.jpg", p["before"], CMP_W, STAGE_Q, ANY_MAX_BYTES)
        p["a"] = (f"{stem}_after.jpg",) + b.jpg(f"{stem}_after.jpg", p["after"], CMP_W, STAGE_Q, ANY_MAX_BYTES)
    mp, map_final = scan_map()
    mapimg = None
    if mp:
        rel = "img/map/layout_map_day.jpg"
        mapimg = (rel,) + b.jpg(rel, mp, MAP_W, STAGE_Q, ANY_MAX_BYTES)
    video = None
    mp4, poster, why = scan_video()
    if mp4:
        dst = GAL / VIDEO_REL
        dst.parent.mkdir(parents=True, exist_ok=True)
        st_ = mp4.stat()
        if not (dst.exists() and dst.stat().st_size == st_.st_size and dst.stat().st_mtime >= st_.st_mtime):
            shutil.copy2(mp4, dst)
        b.files[VIDEO_REL] = (0, 0)
        if poster:
            prel = "img/video/flythrough_poster.jpg"
            pw, ph = b.jpg(prel, poster, 1920, MID_Q, FULL_MAX_BYTES)
        elif hero:
            prel, pw, ph = hero[0]["mid"]
        else:
            prel, pw, ph = None, 1600, 900
        if prel:
            video = dict(rel=VIDEO_REL, poster=prel, w=pw, h=ph, src=mp4, poster_src=poster)
        else:
            del b.files[VIDEO_REL]
            why = "skipped: no poster image available"
    buildup = None
    bmp4, bposter, bwhy = scan_video(BUILDUP_SRC, BUILDUP_POSTER, need_poster=True)
    if bmp4:
        dst = GAL / BUILDUP_REL
        dst.parent.mkdir(parents=True, exist_ok=True)
        st_ = bmp4.stat()
        if not (dst.exists() and dst.stat().st_size == st_.st_size and dst.stat().st_mtime >= st_.st_mtime):
            shutil.copy2(bmp4, dst)
        b.files[BUILDUP_REL] = (0, 0)
        prel = "img/video/buildup_poster.jpg"
        pw, ph = b.jpg(prel, bposter, 1920, MID_Q, FULL_MAX_BYTES)
        buildup = dict(rel=BUILDUP_REL, poster=prel, w=pw, h=ph, src=bmp4, poster_src=bposter)
    b.close()
    return b, slots, frames, hero, sets, pairs, (mapimg, map_final), (video, why), (buildup, bwhy)


def parse_args():
    import argparse
    ap = argparse.ArgumentParser(description="Build gallery/index.html and gallery/files.json.")
    ap.add_argument("--video", help="test override for renders/final/flythrough.mp4 (published as "
                                    "video/flythrough.mp4)")
    ap.add_argument("--poster", help="test override for renders/final/flythrough_poster.jpg")
    ap.add_argument("--buildup-video", help="test override for renders/final/buildup.mp4 (published as "
                                           "video/buildup.mp4)")
    ap.add_argument("--buildup-poster", help="test override for renders/final/buildup_poster.jpg")
    ap.add_argument("--out", help="write the gallery here instead of gallery/ (for test builds)")
    return ap.parse_args()


def main():
    global GAL, IMG, CACHE, VIDEO_SRC, VIDEO_POSTER, VIDEO_OVERRIDE, BUILDUP_SRC, BUILDUP_POSTER, BUILDUP_OVERRIDE
    args = parse_args()
    if args.out:
        GAL = Path(args.out).resolve()
        IMG = GAL / "img"
        CACHE = GAL / ".build_cache.json"
    if args.video:
        VIDEO_SRC = Path(args.video).resolve()
        VIDEO_OVERRIDE = True
        if not VIDEO_SRC.exists():
            sys.exit(f"--video not found: {VIDEO_SRC}")
        VIDEO_POSTER = Path(args.poster).resolve() if args.poster else Path("/nonexistent")
    elif args.poster:
        VIDEO_POSTER = Path(args.poster).resolve()
    if args.buildup_video:
        BUILDUP_SRC = Path(args.buildup_video).resolve()
        BUILDUP_OVERRIDE = True
        if not BUILDUP_SRC.exists():
            sys.exit(f"--buildup-video not found: {BUILDUP_SRC}")
        BUILDUP_POSTER = Path(args.buildup_poster).resolve() if args.buildup_poster else Path("/nonexistent")
    elif args.buildup_poster:
        BUILDUP_POSTER = Path(args.buildup_poster).resolve()
    if shutil.which("sips") is None:
        sys.exit("sips not found (macOS only)")
    GAL.mkdir(parents=True, exist_ok=True)
    IMG.mkdir(exist_ok=True)
    for pi, profile in enumerate(PROFILES):
        (b, slots, frames, hero, sets, pairs, (mapimg, map_final), (video, video_why),
         (buildup, buildup_why)) = run(profile)
        files = {rel: str((GAL / rel).resolve()) for rel in sorted(b.files)}
        img_bytes = sum((GAL / r).stat().st_size for r in files)
        if (img_bytes < BUDGET_BYTES - 400_000 and len(files) + 1 < BUDGET_FILES) or pi == len(PROFILES) - 1:
            break
        print(f"[gallery] over budget at full-size {profile} ({img_bytes / MB:.1f} MB, {len(files)} files); "
              f"stepping down")

    # remove stale images (anything under gallery/img not produced this run)
    keep = {(GAL / r).resolve() for r in files}
    for top in (IMG, GAL / "video"):
        if not top.is_dir():
            continue
        for p in sorted(top.rglob("*"), reverse=True):
            if p.is_file() and p.resolve() not in keep:
                p.unlink()
            elif p.is_dir() and not any(p.iterdir()):
                p.rmdir()
        if top != IMG and not any(top.iterdir()):
            top.rmdir()

    stats = scene_stats()
    times = render_times()
    any_final = any(s["final"] for s in slots)
    page = build_page(frames, hero, sets, pairs, mapimg, stats, times, slots, any_final, video, buildup)
    (GAL / "index.html").write_text(page, encoding="utf-8")
    (GAL / "files.json").write_text(json.dumps(files, indent=1) + "\n", encoding="utf-8")
    (GAL / "preview.html").write_text(
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        '</head><body>\n' + page + '</body></html>\n', encoding="utf-8")

    # ---- report
    print("\nslot                                   status     source")
    print("-" * 100)
    for s in slots:
        src = relp(s["src"]) if s["src"] else "MISSING"
        print(f"{s['time']:7s} {s['cam']:30s} {'FINAL' if s['final'] else 'stand-in':10s} {src}")
    if hero:
        print(f"hero    {hero[1]['cam']:30s} {'FINAL' if hero[1]['final'] else 'stand-in':10s}")
    for st in sets:
        print(f"stages  {st['label'][:30]:30s} {'FINAL' if st['final'] else 'stand-in':10s} "
              f"{relp(st['srcs'][0][0].parent) if st['final'] else relp(SHEET)}")
    if not sets:
        print("stages  (none found; section shows no frames)")
    for p in pairs:
        print(f"compare {p['cam'] + '_' + p['time']:30s} {'FINAL' if p['final'] else 'stand-in':10s} "
              f"{relp(p['before'])}")
    if not pairs:
        print("compare (no before images; section hidden)")
    print(f"map     {'layout_map_day':30s} {'FINAL' if map_final else 'stand-in':10s}")
    if video:
        print(f"video   {'flythrough':30s} {'OVERRIDE' if VIDEO_OVERRIDE else 'FINAL':10s} {relp(video['src'])} "
              f"(poster: {relp(video['poster_src']) if video['poster_src'] else 'hero frame'})")
    else:
        print(f"video   {'flythrough':30s} {'none':10s} {video_why}; section omitted")
    if buildup:
        print(f"video   {'buildup':30s} {'OVERRIDE' if BUILDUP_OVERRIDE else 'FINAL':10s} {relp(buildup['src'])} "
              f"(poster: {relp(buildup['poster_src'])})")
    else:
        print(f"video   {'buildup':30s} {'none':10s} {buildup_why}; section omitted")
    print("-" * 100)
    idx_bytes = (GAL / "index.html").stat().st_size
    total = img_bytes + idx_bytes
    big = [(r, (GAL / r).stat().st_size) for r in files if (GAL / r).stat().st_size > ANY_MAX_BYTES]
    print(f"full-size profile: {profile[0]} px wide, quality {profile[1]}")
    print(f"total: {total:,} bytes ({total / MB:.2f} MB) in {len(files) + 1} files "
          f"({len(files)} media files + index.html); budget {BUDGET_BYTES // MB} MB / {BUDGET_FILES} files: "
          f"{'OK' if total < BUDGET_BYTES and len(files) + 1 < BUDGET_FILES else 'OVER'}")
    if big:
        print("files over 3 MB:", big)
    print(f"files.json: {GAL / 'files.json'}")
    probs = self_check(page, files)
    if probs:
        print("SELF-CHECK PROBLEMS:")
        for p in probs:
            print("  -", p)
        sys.exit(1)
    print("self-check: OK (refs resolve to files.json, no forbidden tags, no wide fixed CSS widths)")


if __name__ == "__main__":
    main()
