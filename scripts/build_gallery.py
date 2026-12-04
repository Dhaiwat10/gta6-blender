#!/usr/bin/env python3
"""Build the Key Lento (GTA VI Blender Study) presentation page (gallery/index.html + gallery/files.json).

Uses Python 3 standard library only plus macOS `sips` for JPEG resizing. No Blender required.
Scans renders/, prefers final 1440p frames when present, regenerates only changed images,
removes stale files under gallery/img/, and writes a standalone HTML5 page.

    python3 scripts/build_gallery.py
"""
import html
import json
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
LOG_FILES = [
    ROOT / "renders" / "test" / "render_log.json",
    ROOT / "renders" / "final" / "render_log.json",
    ROOT / "renders" / "exr" / "render_log.json",
]
ARTICLE = "https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far"
AUTHOR_NAME = "Dhaiwat"
AUTHOR_URL = "https://github.com/Dhaiwat10"
REPO_URL = "https://github.com/Dhaiwat10/gta6-blender"
FONTS = (
    "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap"
)

MB = 1_000_000
BUDGET_BYTES = 120 * MB
BUDGET_FILES = 250
FULL_MAX_BYTES = int(1.6 * MB)
ANY_MAX_BYTES = 3 * MB
PROFILES = [(2560, 86), (2560, 80), (2240, 80), (1920, 78), (1920, 70)]
MID_W, THUMB_W, STAGE_W, CMP_W, MAP_W = 1280, 640, 1600, 1600, 1600
MID_Q, THUMB_Q, STAGE_Q = 84, 80, 86

# ----------------------------------------------------------------------------- quiet, focused copy
CAMS = {
    "CAM_A_Aerial": (
        "Heron Cut Aerial",
        "Two keys linked by the highway bridge and old railway viaduct.",
        "Aerial view of two wooded keys linked by a concrete highway bridge and old railway viaduct over turquoise flats",
    ),
    "CAM_C_Sunset": (
        "Pier End",
        "Looking west along the bay glitter path.",
        "Timber pier with coolers, fuel pump, and pilings facing a low golden sun across calm bay water",
    ),
    "CAM_D_Road": (
        "Overseas Highway",
        "Two-lane approach climbing toward the bridge.",
        "Driver's-eye view along a two-lane asphalt highway lined with utility poles, scrub, and stilt houses",
    ),
    "CAM_E_UnderBridge": (
        "Under the Bridge",
        "Channel water bouncing light onto the concrete soffit.",
        "Low view beneath a concrete highway bridge with piers receding across turquoise water beside an arched viaduct",
    ),
    "CAM_F_Beach": (
        "Ocean Beach",
        "Shallow shoreline looking toward the sandbar and bridge.",
        "Low beach view with a kayak, driftwood, conch shell, leaning coconut palm, and shallow turquoise water",
    ),
    "CAM_G_ShopDusk": (
        "Heron's Bait & Tackle",
        "Neon signage and festoon bulbs at blue hour.",
        "Clapboard bait shop on a timber pier at dusk with glowing neon signs and overhead festoon bulbs",
    ),
    "CAM_H_Top": (
        "Straight Down",
        "Seagrass flats, boat basin, and parallel spans.",
        "Top-down view of turquoise flats, dark seagrass patches, a pier, and two parallel bridges",
    ),
    "CAM_I_Houses": (
        "Pink Stilt House",
        "Telephoto across the shallows.",
        "Pink wooden stilt house with wrap-around railing seen across shallow golden-hour water",
    ),
    "CAM_J_Viaduct": (
        "From the Old Viaduct",
        "Over the rusted rail toward the pier and mangrove islets.",
        "View past a rusted railway guardrail and palm fronds down to a turquoise bait shop and timber pier",
    ),
    "CAM_K_DockDrone": (
        "Boat Basin",
        "Timber pier, finger slips, and dredged cut from above.",
        "Elevated view of a wooden dock, finger piers, moored boat, bait shop, and dredged turquoise basin",
    ),
    "CAM_L_ShopWater": (
        "Shop from the Water",
        "Porch lights reflected across dark basin ripples.",
        "Waterline view of Heron's Bait & Tackle at dusk with porch lights reflected in the dark basin",
    ),
}

CAMS_TIME = {
    ("CAM_C_Sunset", "dusk"): (
        "Pier Afterglow",
        "Western twilight band with mangrove islets in silhouette.",
        "View from the end of the timber pier toward a warm orange afterglow and dark mangrove silhouettes",
    ),
}


def cam_text(cam, time):
    return CAMS_TIME.get((cam, time), CAMS[cam])


TIME_LABEL = {"day": "Day", "golden": "Golden hour", "dusk": "Dusk"}

BANDS = [
    ("day", "Day", ["CAM_J_Viaduct", "CAM_A_Aerial", "CAM_F_Beach", "CAM_D_Road", "CAM_E_UnderBridge", "CAM_K_DockDrone", "CAM_H_Top"]),
    ("golden", "Golden hour", ["CAM_C_Sunset", "CAM_F_Beach", "CAM_I_Houses", "CAM_A_Aerial", "CAM_D_Road", "CAM_K_DockDrone", "CAM_E_UnderBridge", "CAM_J_Viaduct"]),
    ("dusk", "Dusk", ["CAM_G_ShopDusk", "CAM_L_ShopWater", "CAM_C_Sunset", "CAM_A_Aerial", "CAM_K_DockDrone"]),
]
STANDIN_OVERRIDE = {("CAM_F_Beach", "day"): ["CAM_F_Beach_day_graded.png", "CAM_F_Beach_day.png"]}
HERO_TOP_RIGHT = ("CAM_A_Aerial", "day")
HERO_BOT_RIGHT = ("CAM_G_ShopDusk", "dusk")

COMPARE_PREF = [("CAM_G_ShopDusk", "dusk"), ("CAM_C_Sunset", "golden"), ("CAM_F_Beach", "day")]
COMPARE_STANDIN = [
    ("CAM_F_Beach", "day", TEST / "CAM_F_Beach_day_graded_before.png", TEST / "CAM_F_Beach_day_graded.png", None, None),
    ("CAM_G_ShopDusk", "dusk", PREV / "film_shopdusk_before.png", PREV / "film_shopdusk_after.png", "test", "Bait Shop"),
    ("CAM_C_Sunset", "golden", PREV / "film_golddock_before.png", PREV / "film_golddock_after.png", "test", "Pier"),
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

STAGE_KEYS = [
    "01_geometry",
    "02_gbuffer_albedo",
    "03_direct_light_shadows",
    "04_plus_diffuse_bounce",
    "05_plus_reflections",
    "06_plus_water",
    "07_plus_sky_fog",
    "08_final_film",
]
BREAKDOWN_PREF = [
    ("CAM_F_Beach_day", "Beach"),
    ("CAM_E_UnderBridge_day", "Under Bridge"),
    ("CAM_G_ShopDusk_dusk", "Bait Shop"),
]
MAX_SETS = 4
SHEET = PREV / "film_breakdown_sheet.png"


def sheet_crop(i):
    r, c = divmod(i, 4)
    x = 6 + c * (480 + 6)
    y = 34 + 6 + r * (270 + 26 + 6) + 26
    return (x, y, 480, 270)


STAGES = [
    dict(
        key="01_geometry",
        short="Geometry",
        line="Clay geometry and ambient occlusion across the heightfield terrain and displaced water mesh.",
    ),
    dict(
        key="02_gbuffer_albedo",
        short="Albedo",
        line="Unlit surface color from box-projected PBR materials and procedural land-cover masks.",
    ),
    dict(
        key="03_direct_light_shadows",
        short="Direct",
        line="First-bounce sunlight with distance-softened shadows, or practical shoreline fixtures at dusk.",
    ),
    dict(
        key="04_plus_diffuse_bounce",
        short="Bounce",
        line="Multi-bounce diffuse global illumination filling shaded undersides and painted porches.",
    ),
    dict(
        key="05_plus_reflections",
        short="Reflections",
        line="Ray-traced glossy reflections across water, glass, gelcoat, and wind-ruffled ripples.",
    ),
    dict(
        key="06_plus_water",
        short="Water",
        line="Refraction and depth-based volume absorption shifting shallow white sand to channel blue.",
    ),
    dict(
        key="07_plus_sky_fog",
        short="Sky",
        line="Sky dome, cirrus layers, and thin volumetric haze completing the raw render.",
    ),
    dict(
        key="08_final_film",
        short="Film",
        line="Scene-linear bloom, halation, selective cyan balance, split tone, grain, and AgX.",
    ),
]

MAP_PINS = [
    (63.5, 59.5, "Heron Cut Bridge"),
    (61.5, 53.0, "Derelict Railway Viaduct"),
    (40.0, 45.0, "Heron's Bait & Tackle and pier"),
    (51.0, 33.0, "Dredged channel and boat wake"),
    (64.0, 82.0, "Main tidal channel"),
    (24.0, 20.0, "Bay seagrass flats"),
    (60.0, 18.0, "Mangrove islets"),
    (52.5, 67.5, "Ocean beach and sandbar"),
    (20.0, 67.5, "Pastel stilt houses"),
    (91.0, 55.0, "Far key"),
]


# ----------------------------------------------------------------------------- helpers
def esc(s):
    return html.escape(str(s), quote=True)


def sips_dims(p):
    out = subprocess.run(
        ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(p)],
        capture_output=True,
        text=True,
    ).stdout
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
    """Writes resized JPEGs under gallery/img using sips with mtime/size caching."""

    def __init__(self):
        self.cache = load_json(CACHE, {})
        self.files = {}
        self.tmp = Path(tempfile.mkdtemp(prefix="lhk_gallery_"))

    def keep_existing(self, rel):
        dst = GAL / rel
        w, h = sips_dims(dst)
        self.files[rel] = (w, h)
        return w, h

    def jpg(self, rel, src, width, quality, max_bytes, crop=None):
        src = Path(src)
        dst = GAL / rel
        if src.resolve() == dst.resolve():
            return self.keep_existing(rel)
        st = src.stat()
        key = dict(
            src=str(src),
            mtime=st.st_mtime,
            size=st.st_size,
            width=width,
            quality=quality,
            max_bytes=max_bytes,
            crop=list(crop) if crop else None,
        )
        c = self.cache.get(rel)
        if c and dst.exists() and all(c.get(k) == v for k, v in key.items()) and c.get("bytes") == dst.stat().st_size:
            self.files[rel] = (c["w"], c["h"])
            return c["w"], c["h"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        s = src
        if crop:
            x, y, cw, ch = crop
            s = self.tmp / (re.sub(r"[^\w.-]", "_", rel) + ".png")
            subprocess.run(
                ["sips", "-c", str(ch), str(cw), "--cropOffset", str(y), str(x), str(src), "--out", str(s)],
                check=True,
                capture_output=True,
            )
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
            sl["lead"] = i == 0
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
            label = cam_text(m.group(1), m.group(2))[0] if m and m.group(1) in CAMS else stem.replace("_", " ")
        sets.append(dict(id=re.sub(r"[^\w-]", "_", stem), label=label, final=True, srcs=[(f, None) for f in found[stem]]))
    if not sets and SHEET.exists():
        sets.append(
            dict(
                id="standin_golddock",
                label="Dock",
                final=False,
                srcs=[(SHEET, sheet_crop(i)) for i in range(8)],
            )
        )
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
    if p.exists():
        return p, False
    existing = GAL / "img" / "map" / "layout_map_day.jpg"
    if existing.exists():
        return existing, True
    return None, False


def img_tag(rec, alt, cls="", lazy=True, sizes="100vw", extra=""):
    rel, w, h = rec["default"]
    srcset = ", ".join(f"{r} {ww}w" for r, ww, _ in rec["srcset"])
    attrs = [
        f'src="{esc(rel)}"',
        f'srcset="{esc(srcset)}"',
        f'sizes="{esc(sizes)}"',
        f'width="{w}"',
        f'height="{h}"',
        f'alt="{esc(alt)}"',
        'decoding="async"',
    ]
    if lazy:
        attrs.append('loading="lazy"')
    if cls:
        attrs.insert(0, f'class="{cls}"')
    if extra:
        attrs.append(extra)
    return "<img " + " ".join(attrs) + ">"


def bento_span_classes(n):
    if n == 7:
        return ["span-8 span-r2", "span-4", "span-4", "span-6", "span-6", "span-6", "span-6"]
    if n == 8:
        return ["span-8 span-r2", "span-4", "span-4", "span-6", "span-6", "span-4", "span-4", "span-4"]
    if n == 5:
        return ["span-8 span-r2", "span-4", "span-4", "span-6", "span-6"]
    if n == 6:
        return ["span-8 span-r2", "span-4", "span-4", "span-4", "span-4", "span-4"]
    if n == 4:
        return ["span-6", "span-6", "span-6", "span-6"]
    if n == 3:
        return ["span-8 span-r2", "span-4", "span-4"]
    if n == 2:
        return ["span-6", "span-6"]
    return ["span-12"] + ["span-4"] * max(0, n - 1)


# ----------------------------------------------------------------------------- CSS & JS (calm, quiet bento)
CSS = r"""
:root{
  color-scheme:dark;
  --bg:#0b0b0c;
  --surface:#131315;
  --surface-2:#1a1a1e;
  --hairline:rgba(255,255,255,.065);
  --hairline-hi:rgba(255,255,255,.15);
  --text:#ededeb;
  --muted:#8e8e93;
  --faint:#5c5c61;
  --backdrop:rgba(8,8,9,.94);
  --sans:"Inter",system-ui,-apple-system,"Segoe UI",sans-serif;
  --max:1260px;
  --gap:18px;
  --r:20px;
  --fade:180ms;
  background:var(--bg);
}
html{scroll-behavior:smooth;background:var(--bg)}
body{margin:0;background:var(--bg);color:var(--text);font-family:var(--sans);font-size:15px;line-height:1.6;
  -webkit-font-smoothing:antialiased;overflow-x:clip;min-height:100vh}
*,*::before,*::after{box-sizing:border-box}
img{display:block;max-width:100%;height:auto}
a{color:inherit;text-decoration:underline;text-decoration-color:rgba(255,255,255,.24);text-underline-offset:3px;
  transition:text-decoration-color .16s ease,color .16s ease}
a:hover{text-decoration-color:var(--text)}
:focus-visible{outline:1.5px solid rgba(255,255,255,.7);outline-offset:3px;border-radius:6px}
button{font:inherit;color:inherit}

.wrap{max-width:var(--max);margin:0 auto;padding-left:max(24px, env(safe-area-inset-left, 0px));
  padding-right:max(24px, env(safe-area-inset-right, 0px))}

/* quiet sticky bar */
.topbar{position:sticky;top:0;z-index:40;background:rgba(11,11,12,.76);backdrop-filter:blur(18px);
  -webkit-backdrop-filter:blur(18px);border-bottom:1px solid var(--hairline)}
.topbar-in{display:flex;align-items:center;justify-content:space-between;gap:16px;min-height:58px}
.brand{text-decoration:none;font-size:.94rem;font-weight:500;letter-spacing:-.015em;color:var(--text);white-space:nowrap}
.nav{display:flex;align-items:center;gap:22px}
.nav a{text-decoration:none;font-size:.84rem;color:var(--muted);transition:color .16s ease}
.nav a:hover{color:var(--text)}

/* bento grid */
.bento{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:var(--gap)}
.tile{background:var(--surface);border:1px solid var(--hairline);border-radius:var(--r);overflow:hidden;position:relative}
.span-12{grid-column:span 12}
.span-8{grid-column:span 8}
.span-6{grid-column:span 6}
.span-4{grid-column:span 4}
.span-r2{grid-row:span 2}

/* quiet text tabs */
.tabs{display:inline-flex;align-items:center;gap:18px}
.tabs button{background:none;border:0;padding:4px 0;cursor:pointer;font-size:.84rem;color:var(--muted);
  position:relative;transition:color .16s ease}
.tabs button:hover{color:var(--text)}
.tabs button[aria-pressed="true"]{color:var(--text);font-weight:500}
.tabs button[aria-pressed="true"]::after{content:"";position:absolute;left:0;right:0;bottom:-2px;height:1px;
  background:var(--text)}

/* intro + hero bento */
main{padding-top:52px;padding-bottom:112px}
.intro{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:14px 40px;margin-bottom:28px}
.intro h1{font-size:clamp(2.1rem,4.2vw,3.3rem);font-weight:500;letter-spacing:-.035em;line-height:1.02;margin:0}
.intro .byline{margin:8px 0 0;font-size:.86rem;color:var(--muted)}
.intro p.desc{margin:0;color:var(--muted);font-size:.98rem;max-width:44ch;line-height:1.55}

.hero-vid-tile{height:100%;background:#080809}
.hero-vid-tile video,.hero-vid-tile img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
.hero-toggle{position:absolute;right:14px;bottom:14px;z-index:2;width:36px;height:36px;border-radius:50%;
  background:rgba(11,11,12,.56);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);
  border:1px solid rgba(255,255,255,.14);color:var(--text);cursor:pointer;display:grid;place-items:center;
  font-size:.72rem;opacity:.72;transition:opacity .18s ease,background .18s ease}
.hero-toggle:hover{opacity:1;background:rgba(11,11,12,.8)}

/* clean clickable photo tile (used in hero + gallery) */
.photo{appearance:none;-webkit-appearance:none;display:block;width:100%;height:100%;padding:0;margin:0;
  text-align:left;cursor:zoom-in;background:var(--surface);border:1px solid var(--hairline);border-radius:var(--r);
  overflow:hidden;position:relative;transition:border-color .22s ease}
.photo:hover{border-color:var(--hairline-hi)}
.photo .frame{display:block;width:100%;height:100%;aspect-ratio:16/9;overflow:hidden;background:#09090a}
.photo.span-r2 .frame{aspect-ratio:auto;min-height:100%}
.photo img{width:100%;height:100%;object-fit:cover;transition:transform .55s cubic-bezier(.22,1,.36,1)}
.photo:hover img{transform:scale(1.02)}
.photo .cap{position:absolute;left:0;right:0;bottom:0;padding:40px 18px 14px;
  background:linear-gradient(to top,rgba(11,11,12,.76) 0%,rgba(11,11,12,0) 100%);
  color:var(--text);font-size:.86rem;font-weight:500;letter-spacing:-.01em;
  opacity:0;transform:translateY(4px);transition:opacity .22s ease,transform .22s ease}
.photo:hover .cap,.photo:focus-visible .cap{opacity:1;transform:translateY(0)}

/* sections */
section.sec{margin-top:96px;scroll-margin-top:80px}
.sec-head{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:12px 24px;margin-bottom:20px}
.sec-head h2{font-size:clamp(1.25rem,2vw,1.55rem);font-weight:500;letter-spacing:-.025em;margin:0}
.caption{color:var(--muted);font-size:.88rem;margin:14px 2px 0;max-width:64ch}

/* film */
.theater video{display:block;width:100%;height:auto;aspect-ratio:16/9;object-fit:contain;background:#070708}
.theater video[hidden]{display:none}

/* 8-stage passes */
.stage-canvas{position:relative;aspect-ratio:16/9;background:#080809;overflow:hidden}
.stage-img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:0;transition:opacity var(--fade) ease}
.stage-img.on{opacity:1}
.stage-ctrl{position:absolute;right:14px;bottom:14px;z-index:2;display:flex;gap:6px}
.circle-btn{width:36px;height:36px;border-radius:50%;background:rgba(11,11,12,.58);backdrop-filter:blur(10px);
  -webkit-backdrop-filter:blur(10px);border:1px solid rgba(255,255,255,.14);color:var(--text);cursor:pointer;
  display:grid;place-items:center;font-size:.9rem;transition:background .16s ease,border-color .16s ease}
.circle-btn:hover:not(:disabled){background:rgba(11,11,12,.85);border-color:rgba(255,255,255,.28)}
.circle-btn:disabled{opacity:.28;cursor:default}

.thumbs{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:10px;margin-top:14px}
.thumb{appearance:none;-webkit-appearance:none;background:none;border:0;padding:0;cursor:pointer;text-align:left;
  color:var(--muted);transition:color .16s ease}
.thumb:hover{color:var(--text)}
.thumb .tf{display:block;aspect-ratio:16/9;border-radius:10px;overflow:hidden;background:var(--surface);
  border:1.5px solid transparent;transition:border-color .16s ease}
.thumb img{width:100%;height:100%;object-fit:cover;opacity:.58;transition:opacity .16s ease}
.thumb:hover img{opacity:.88}
.thumb[aria-current="step"] .tf{border-color:rgba(255,255,255,.85)}
.thumb[aria-current="step"] img{opacity:1}
.thumb[aria-current="step"]{color:var(--text)}
.thumb .t{display:block;font-size:.76rem;margin-top:7px;letter-spacing:-.01em;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis}

/* stills bands */
.band{margin-top:34px}
.band:first-of-type{margin-top:0}
.band[hidden]{display:none}
.band-label{font-size:.82rem;color:var(--muted);margin:0 0 12px 2px;font-weight:400}

/* before / after compare */
.cmp{position:relative;aspect-ratio:16/9;background:#080809;overflow:hidden;touch-action:pan-y;cursor:ew-resize;
  user-select:none;-webkit-user-select:none;--pos:50%}
.cmp img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none}
.cmp .before{clip-path:inset(0 calc(100% - var(--pos)) 0 0)}
.cmp input{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;pointer-events:none}
.cmp .handle{position:absolute;top:0;bottom:0;left:var(--pos);width:1.5px;margin-left:-.75px;background:rgba(255,255,255,.85);pointer-events:none}
.cmp .knob{position:absolute;top:50%;left:50%;width:38px;height:38px;margin:-19px 0 0 -19px;border-radius:50%;
  background:rgba(11,11,12,.68);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);
  border:1.5px solid rgba(255,255,255,.85);display:grid;place-items:center;color:var(--text);font-size:.8rem}
.cmp:has(input:focus-visible) .knob,.cmp.kb .knob{outline:2px solid var(--text);outline-offset:3px}
.cmp .lbl{position:absolute;bottom:14px;font-size:.78rem;color:rgba(237,237,235,.82);pointer-events:none;
  text-shadow:0 1px 10px rgba(0,0,0,.7)}
.cmp .lbl.l{left:16px}.cmp .lbl.r{right:16px}

/* site map + landmarks */
.map-tile{position:relative;background:#09090a}
.map-tile img{width:100%;height:auto;display:block}
.pin{position:absolute;width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;
  background:rgba(11,11,12,.72);border:1.25px solid rgba(255,255,255,.78);color:var(--text);
  font-size:.66rem;font-weight:500;display:grid;place-items:center;cursor:default;
  transition:transform .16s ease,background .16s ease,color .16s ease,border-color .16s ease}
.pin.active{transform:scale(1.28);background:var(--text);border-color:var(--text);color:#0b0b0c;z-index:2}
.legend-tile{padding:22px 24px;display:flex;flex-direction:column;justify-content:center}
.legend{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2px}
.legend li{display:grid;grid-template-columns:1.8em minmax(0,1fr);gap:8px;padding:7px 8px;border-radius:8px;
  font-size:.86rem;color:var(--muted);cursor:default;transition:background .15s ease,color .15s ease}
.legend li.active{background:rgba(255,255,255,.05);color:var(--text)}
.legend .n{font-size:.75rem;color:var(--faint);font-variant-numeric:tabular-nums;padding-top:2px}
.legend li.active .n{color:var(--text)}

/* quiet colophon */
.colophon{margin-top:96px;padding-top:40px;border-top:1px solid var(--hairline);
  display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:32px 40px}
.colophon h3{font-size:.82rem;font-weight:500;color:var(--text);margin:0 0 8px}
.colophon p{margin:0;color:var(--muted);font-size:.85rem;line-height:1.65}

/* lightbox */
dialog.lb{width:100%;height:100%;max-width:100%;max-height:100%;margin:0;padding:0;border:0;background:var(--backdrop);color:var(--text)}
dialog.lb::backdrop{background:var(--backdrop)}
.lb-in{height:100%;display:grid;grid-template-rows:minmax(0,1fr) auto;padding:max(18px, env(safe-area-inset-top, 0px))
  max(24px, env(safe-area-inset-right, 0px)) max(18px, env(safe-area-inset-bottom, 0px)) max(24px, env(safe-area-inset-left, 0px))}
.lb-fig{margin:0;min-height:0;display:grid;place-items:center}
.lb-fig img{max-width:100%;max-height:100%;width:auto;height:auto;object-fit:contain;border-radius:12px}
.lb-bar{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:center;justify-content:space-between;padding-top:16px;
  max-width:var(--max);width:100%;margin:0 auto}
.lb-cap .t{font-size:.98rem;font-weight:500}
.lb-cap .l{color:var(--muted);font-size:.84rem;margin-top:2px}
.lb-btns{display:flex;gap:8px}
.lb-btn{min-width:38px;height:36px;padding:0 12px;border-radius:999px;background:var(--surface-2);
  border:1px solid var(--hairline);cursor:pointer;font-size:.82rem;color:var(--text);transition:border-color .15s ease}
.lb-btn:hover{border-color:var(--hairline-hi)}

/* responsive */
@media (max-width:960px){
  .span-8,.span-6,.span-4{grid-column:span 12}
  .span-r2{grid-row:span 1}
  .hero-vid-tile{aspect-ratio:16/9;height:auto}
  .photo.span-r2 .frame{aspect-ratio:16/9;min-height:0}
  .thumbs{grid-template-columns:repeat(4,minmax(0,1fr))}
  .band .bento .photo:not(.span-r2){grid-column:span 6}
  .colophon{grid-template-columns:minmax(0,1fr);gap:24px}
}
@media (max-width:640px){
  .wrap{padding-left:16px;padding-right:16px}
  main{padding-top:32px;padding-bottom:76px}
  section.sec{margin-top:68px}
  .topbar-in{flex-wrap:wrap;padding-top:10px;padding-bottom:10px;gap:6px 12px;min-height:auto}
  .nav{width:100%;gap:16px}
  .thumbs{grid-template-columns:repeat(2,minmax(0,1fr))}
  .band .bento .photo:not(.span-r2){grid-column:span 12}
  .photo .cap{opacity:1;transform:none}
  .pin{width:19px;height:19px;margin:-9.5px 0 0 -9.5px;font-size:.6rem}
}
@media (prefers-reduced-motion:reduce){
  html{scroll-behavior:auto}
  *{transition:none!important;animation:none!important}
}
"""

JS = r"""
(function(){
  var D = /*__DATA__*/null;
  var store = {
    get: function(k){ try { return window.localStorage.getItem(k); } catch(e){ return null; } },
    set: function(k,v){ try { window.localStorage.setItem(k,v); } catch(e){} }
  };
  var pre = {};
  function preload(u){ if(!u || pre[u]) return; var im = new Image(); im.decoding = 'async'; im.src = u; pre[u] = im; }

  /* ---------- hero buildup loop ---------- */
  var hv = document.getElementById('hero-vid');
  var hb = document.querySelector('[data-hero-toggle]');
  if (hv) {
    var rm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
    function syncHero(){
      if (!hb) return;
      hb.textContent = hv.paused ? '▶' : '❚❚';
      hb.setAttribute('aria-label', hv.paused ? 'Play hero video' : 'Pause hero video');
    }
    if (rm && rm.matches) {
      hv.removeAttribute('autoplay');
      try { hv.pause(); } catch(e){}
    } else {
      var p = hv.play();
      if (p && p.catch) p.catch(function(){ syncHero(); });
    }
    hv.addEventListener('play', syncHero);
    hv.addEventListener('pause', syncHero);
    if (hb) hb.addEventListener('click', function(){
      if (hv.paused) { var pr = hv.play(); if (pr && pr.catch) pr.catch(function(){}); }
      else { hv.pause(); }
    });
    syncHero();
  }

  /* ---------- film switcher ---------- */
  var th = document.getElementById('film');
  if (th) {
    var tabs = th.querySelectorAll('[data-vid-tab]');
    var vids = th.querySelectorAll('[data-vid-pane]');
    var cap = th.querySelector('[data-vid-cap]');
    for (var ti = 0; ti < tabs.length; ti++) (function(idx){
      tabs[idx].addEventListener('click', function(){
        for (var j = 0; j < tabs.length; j++) tabs[j].setAttribute('aria-pressed', j === idx ? 'true' : 'false');
        for (var k = 0; k < vids.length; k++) {
          if (k === idx) vids[k].hidden = false;
          else { if (!vids[k].paused) try { vids[k].pause(); } catch(e){} vids[k].hidden = true; }
        }
        if (cap) cap.textContent = tabs[idx].getAttribute('data-cap') || '';
      });
    })(ti);
  }

  /* ---------- 8-stage passes ---------- */
  var st = document.getElementById('passes');
  if (st && D.sets.length) {
    var layers = st.querySelectorAll('.stage-img');
    var front = 0, si = 0, set = 0;
    var thumbs = st.querySelectorAll('.thumb');
    var thumbImgs = st.querySelectorAll('.thumb img');
    var segs = st.querySelectorAll('[data-set]');
    var prev = st.querySelector('[data-prev]'), next = st.querySelector('[data-next]');
    var lineEl = st.querySelector('[data-cap-line]');
    var saved = parseInt(store.get('lhk-set') || '0', 10);
    if (saved >= 0 && saved < D.sets.length) set = saved;
    function img(s, i){ return D.sets[s].imgs[i]; }
    function syncThumbs(s){
      for (var k = 0; k < thumbImgs.length; k++) {
        var im = img(s, k);
        if (im && thumbImgs[k].getAttribute('src') !== im.src) thumbImgs[k].src = im.src;
      }
    }
    function show(i, s){
      if (s === undefined) s = set;
      i = Math.max(0, Math.min(7, i));
      var setChanged = (s !== set);
      var changed = (i !== si || setChanged);
      si = i; set = s;
      if (setChanged) syncThumbs(s);
      var S = D.stages[i], im = img(s, i);
      if (lineEl) lineEl.textContent = S.line;
      for (var k = 0; k < thumbs.length; k++) {
        if (k === i) thumbs[k].setAttribute('aria-current', 'step'); else thumbs[k].removeAttribute('aria-current');
      }
      for (var j = 0; j < segs.length; j++) segs[j].setAttribute('aria-pressed', j === s ? 'true' : 'false');
      prev.disabled = (i === 0); next.disabled = (i === 7);
      var cur = layers[front], back = layers[1 - front];
      var alt = D.sets[s].label + ', ' + S.short;
      if (changed || cur.getAttribute('src') !== im.src) {
        back.onload = null;
        var swap = function(){
          back.classList.add('on'); back.removeAttribute('aria-hidden');
          cur.classList.remove('on'); cur.setAttribute('aria-hidden', 'true');
          front = 1 - front;
        };
        back.width = im.w; back.height = im.h; back.alt = alt;
        back.loading = 'eager';
        if (back.getAttribute('src') === im.src && back.complete) swap();
        else {
          back.src = im.src;
          if (back.decode) back.decode().then(swap, swap); else back.onload = swap;
        }
      } else { cur.alt = alt; }
      [i - 1, i + 1, i + 2].forEach(function(n){ if (n >= 0 && n < 8) preload(img(s, n).src); });
    }
    for (var k = 0; k < thumbs.length; k++) (function(k){
      thumbs[k].addEventListener('click', function(){ show(k); });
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
      if (t && t.classList && t.classList.contains('thumb')) thumbs[si].focus();
    });
    syncThumbs(set);
    show(0, set);
  }

  /* ---------- stills filter ---------- */
  var gf = document.querySelectorAll('[data-band-filter]');
  var bands = document.querySelectorAll('[data-band]');
  if (gf.length && bands.length) {
    for (var f = 0; f < gf.length; f++) (function(btn){
      btn.addEventListener('click', function(){
        var val = btn.getAttribute('data-band-filter');
        for (var i = 0; i < gf.length; i++) gf[i].setAttribute('aria-pressed', gf[i] === btn ? 'true' : 'false');
        for (var j = 0; j < bands.length; j++) {
          bands[j].hidden = !(val === 'all' || bands[j].getAttribute('data-band') === val);
        }
      });
    })(gf[f]);
  }

  /* ---------- lightbox ---------- */
  var lb = document.getElementById('lb');
  if (lb && D.shots.length) {
    var li = 0, opener = null;
    var lim = lb.querySelector('img');
    var lt = lb.querySelector('[data-lb-title]'), ll = lb.querySelector('[data-lb-line]');
    function render(){
      var s = D.shots[li];
      lim.width = s.w; lim.height = s.h; lim.alt = s.alt;
      lim.src = s.mid;
      if (s.full !== s.mid) {
        var want = s.full, im = new Image();
        im.onload = function(){ if (D.shots[li].full === want) lim.src = want; };
        im.src = want;
      }
      lt.textContent = s.title + ' · ' + s.time;
      ll.textContent = s.line;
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
  var cw = document.getElementById('grade');
  if (cw && D.compare.length) {
    var c = cw.querySelector('.cmp'), r = c.querySelector('input');
    var bI = c.querySelector('.before'), aI = c.querySelector('.after');
    var cs = cw.querySelectorAll('[data-cmp]');
    function setPos(v){ v = Math.max(0, Math.min(100, v)); r.value = v; c.style.setProperty('--pos', v + '%');
      r.setAttribute('aria-valuetext', Math.round(v) + '% raw render'); }
    function pick(i){
      var p = D.compare[i];
      bI.src = p.before; bI.width = p.w; bI.height = p.h; bI.alt = p.label + ' — raw';
      aI.src = p.after; aI.width = p.w; aI.height = p.h; aI.alt = p.label + ' — graded';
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

  /* ---------- map highlight ---------- */
  var mp = document.getElementById('map');
  if (mp) {
    var pins = mp.querySelectorAll('[data-pin]');
    var legs = mp.querySelectorAll('[data-leg]');
    function hi(idx){
      for (var i = 0; i < pins.length; i++) pins[i].classList.toggle('active', i === idx);
      for (var j = 0; j < legs.length; j++) legs[j].classList.toggle('active', j === idx);
    }
    for (var i = 0; i < pins.length; i++) (function(i){
      pins[i].addEventListener('mouseenter', function(){ hi(i); });
      pins[i].addEventListener('mouseleave', function(){ hi(-1); });
    })(i);
    for (var j = 0; j < legs.length; j++) (function(j){
      legs[j].addEventListener('mouseenter', function(){ hi(j); });
      legs[j].addEventListener('mouseleave', function(){ hi(-1); });
    })(j);
  }
})();
"""


def build_page(frames, hero_tr, hero_br, sets, pairs, mapimg, video=None, buildup=None):
    shots = []
    shot_idx_map = {}

    def register_shot(rec, slot):
        key = (slot["cam"], slot["time"])
        if key in shot_idx_map:
            return shot_idx_map[key]
        cam = slot["cam"]
        title, line, alt = cam_text(cam, slot["time"])
        full, mid = rec["full"], rec["mid"]
        idx = len(shots)
        shots.append(
            dict(
                full=full[0],
                mid=mid[0],
                w=full[1],
                h=full[2],
                title=title,
                line=line,
                cam=cam,
                time=TIME_LABEL[slot["time"]],
                alt=alt,
            )
        )
        shot_idx_map[key] = idx
        return idx

    for time, _, _ in BANDS:
        for rec, slot in frames:
            if slot["time"] == time:
                register_shot(rec, slot)

    out = []
    A = out.append
    A('<!doctype html>')
    A('<html lang="en">')
    A('<head>')
    A('<meta charset="utf-8">')
    A('<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">')
    A('<title>Key Lento — Blender Study</title>')
    A('<meta name="description" content="A partial procedural recreation of Key Lento from GTA VI, built in Blender 5.3 and path-traced in Cycles.">')
    A('<link rel="preconnect" href="https://fonts.googleapis.com">')
    A('<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>')
    A(f'<link rel="stylesheet" href="{esc(FONTS)}">')
    A("<style>" + CSS + "</style>")
    A('</head>')
    A('<body>')

    # quiet header
    nav_links = []
    if video or buildup:
        nav_links.append(("#film", "Film"))
    if sets:
        nav_links.append(("#passes", "Passes"))
    nav_links.append(("#stills", "Stills"))
    if pairs:
        nav_links.append(("#grade", "Grade"))
    if mapimg:
        nav_links.append(("#map", "Map"))

    A('<nav class="topbar" aria-label="Primary"><div class="wrap topbar-in">')
    A('<a class="brand" href="#top">Key Lento</a>')
    A(
        '<div class="nav">'
        + "".join(f'<a href="{href}">{label}</a>' for href, label in nav_links)
        + f'<a href="{esc(REPO_URL)}" rel="noopener noreferrer" target="_blank">GitHub</a>'
        + '</div>'
    )
    A('</div></nav>')

    A('<main id="top"><div class="wrap">')

    # ---------------- QUIET INTRO + 3-PIECE VISUAL HERO BENTO ----------------
    A('<header class="intro">')
    A(
        f'<div><h1>Key Lento</h1>'
        f'<p class="byline">By <a href="{esc(AUTHOR_URL)}" rel="noopener noreferrer" target="_blank">{esc(AUTHOR_NAME)}</a>'
        f' · <a href="{esc(REPO_URL)}" rel="noopener noreferrer" target="_blank">github.com/Dhaiwat10/gta6-blender</a></p></div>'
    )
    A('<p class="desc">A partial procedural recreation of Key Lento from GTA VI, built in Blender 5.3 and path-traced in Cycles.</p>')
    A('</header>')

    A('<section class="bento" aria-label="Opening showcase">')

    # Left 8-col × 2-row: Clean looping build-up video
    A('<div class="tile hero-vid-tile span-8 span-r2">')
    if buildup:
        A(
            f'<video id="hero-vid" autoplay muted loop playsinline preload="auto" '
            f'width="{buildup["w"]}" height="{buildup["h"]}" poster="{esc(buildup["poster"])}" '
            f'aria-label="Key Lento stage build-up">'
            f'<source src="{esc(buildup["rel"])}" type="video/mp4"></video>'
            '<button type="button" class="hero-toggle" data-hero-toggle aria-label="Pause hero video">❚❚</button>'
        )
    elif hero_tr:
        rec, slot = hero_tr
        _, _, alt = cam_text(slot["cam"], slot["time"])
        A(img_tag(rec["img"], alt, lazy=False, sizes="(min-width: 960px) 840px, 100vw", extra='fetchpriority="high"'))
    A('</div>')

    # Right 4-col × 2 stacked: Midday Aerial + Dusk Bait Shop (exact height match with 8-col 16:9 video)
    for item in (hero_tr, hero_br):
        if not item:
            continue
        rec, slot = item
        idx = register_shot(rec, slot)
        title, _, alt = cam_text(slot["cam"], slot["time"])
        A(
            f'<button type="button" class="photo span-4" data-shot="{idx}" aria-label="View {esc(title)}">'
            f'<span class="frame">'
            + img_tag(rec["img"], alt, lazy=False, sizes="(min-width: 960px) 420px, 50vw")
            + f'</span><span class="cap">{esc(title)}</span></button>'
        )
    A('</section>')

    # ---------------- FILM ----------------
    if video or buildup:
        cap_main = "Sixty seconds across midday, golden hour, and dusk. Rendered in Cycles at 1080p, 24 fps."
        cap_build = "The same eleven camera paths, assembling the scene and layering all eight render passes."
        A('<section class="sec" id="film" aria-labelledby="h-film">')
        A('<div class="sec-head"><h2 id="h-film">Film</h2>')
        if video and buildup:
            A(
                '<div class="tabs" role="group" aria-label="Select cut">'
                f'<button type="button" data-vid-tab="0" data-cap="{esc(cap_main)}" aria-pressed="true">Final cut</button>'
                f'<button type="button" data-vid-tab="1" data-cap="{esc(cap_build)}" aria-pressed="false">Build-up</button>'
                '</div>'
            )
        A('</div>')
        A('<div class="tile theater">')
        if video:
            A(
                f'<video data-vid-pane="0" controls muted playsinline preload="metadata" '
                f'width="{video["w"]}" height="{video["h"]}" poster="{esc(video["poster"])}" '
                f'aria-label="Key Lento final 60-second film">'
                f'<source src="{esc(video["rel"])}" type="video/mp4"></video>'
            )
        if buildup:
            hid = " hidden" if video else ""
            A(
                f'<video data-vid-pane="{"1" if video else "0"}"{hid} controls muted playsinline preload="metadata" '
                f'width="{buildup["w"]}" height="{buildup["h"]}" poster="{esc(buildup["poster"])}" '
                f'aria-label="Key Lento stage build-up film">'
                f'<source src="{esc(buildup["rel"])}" type="video/mp4"></video>'
            )
        A('</div>')
        A(f'<p class="caption" data-vid-cap>{esc(cap_main if video else cap_build)}</p>')
        A('</section>')

    # ---------------- EIGHT PASSES ----------------
    if sets:
        s0 = sets[0]["imgs"]
        S0 = STAGES[0]
        A('<section class="sec" id="passes" aria-labelledby="h-passes">')
        A('<div class="sec-head"><h2 id="h-passes">Eight passes</h2>')
        if len(sets) > 1:
            A(
                '<div class="tabs" role="group" aria-label="Select frame">'
                + "".join(
                    f'<button type="button" data-set="{i}" aria-pressed="{"true" if i == 0 else "false"}">'
                    f'{esc(s["label"])}</button>'
                    for i, s in enumerate(sets)
                )
                + '</div>'
            )
        A('</div>')

        A('<div class="tile"><div class="stage-canvas">')
        A(
            f'<img class="stage-img on" src="{esc(s0[0][0])}" width="{s0[0][1]}" height="{s0[0][2]}" '
            f'alt="{esc(sets[0]["label"] + ", " + S0["short"])}" loading="lazy" decoding="async">'
        )
        A(
            f'<img class="stage-img" src="{esc(s0[1][0])}" width="{s0[1][1]}" height="{s0[1][2]}" '
            f'alt="{esc(sets[0]["label"] + ", " + STAGES[1]["short"])}" loading="lazy" decoding="async" aria-hidden="true">'
        )
        A(
            '<div class="stage-ctrl">'
            '<button type="button" class="circle-btn" data-prev aria-label="Previous pass">&#8592;</button>'
            '<button type="button" class="circle-btn" data-next aria-label="Next pass">&#8594;</button>'
            '</div>'
        )
        A('</div></div>')

        A('<div class="thumbs" role="group" aria-label="Render passes">')
        for i, stg in enumerate(STAGES):
            cur = ' aria-current="step"' if i == 0 else ""
            im_rel, im_w, im_h = s0[i]
            A(
                f'<button type="button" class="thumb" data-stage="{i}"{cur}>'
                f'<span class="tf"><img src="{esc(im_rel)}" width="{im_w}" height="{im_h}" '
                f'alt="{esc(stg["short"])}" loading="lazy" decoding="async"></span>'
                f'<span class="t">{esc(stg["short"])}</span>'
                f'</button>'
            )
        A('</div>')
        A(f'<p class="caption" data-cap-line aria-live="polite">{esc(S0["line"])}</p>')
        A('</section>')

    # ---------------- STILLS BENTO ----------------
    A('<section class="sec" id="stills" aria-labelledby="h-stills">')
    A(
        '<div class="sec-head"><h2 id="h-stills">Stills</h2>'
        '<div class="tabs" role="group" aria-label="Filter by time of day">'
        '<button type="button" data-band-filter="all" aria-pressed="true">All</button>'
        + "".join(
            f'<button type="button" data-band-filter="{t}" aria-pressed="false">{esc(lbl)}</button>'
            for t, lbl, _ in BANDS
            if any(s["time"] == t for _, s in frames)
        )
        + '</div></div>'
    )
    for time, lbl, _ in BANDS:
        items = [(r, s) for r, s in frames if s["time"] == time]
        if not items:
            continue
        spans = bento_span_classes(len(items))
        A(f'<div class="band" data-band="{time}">')
        A(f'<p class="band-label">{esc(lbl)}</p>')
        A('<div class="bento">')
        for k, (rec, slot) in enumerate(items):
            idx = register_shot(rec, slot)
            title, _, alt = cam_text(slot["cam"], slot["time"])
            span_cls = spans[k] if k < len(spans) else "span-4"
            is_lead = "span-r2" in span_cls
            sizes = "(min-width: 960px) 840px, 100vw" if is_lead else "(min-width: 960px) 420px, 50vw"
            A(
                f'<button type="button" class="photo {span_cls}" data-shot="{idx}" aria-label="View {esc(title)}">'
                f'<span class="frame">'
                + img_tag(rec["img"], alt, sizes=sizes)
                + f'</span><span class="cap">{esc(title)}</span></button>'
            )
        A('</div></div>')
    A('</section>')

    # ---------------- COLOR GRADE ----------------
    cmp_data = []
    if pairs:
        for p in pairs:
            title = cam_text(p["cam"], p["time"])[0]
            seg = {"CAM_G_ShopDusk": "Bait Shop", "CAM_C_Sunset": "Pier", "CAM_F_Beach": "Beach"}.get(p["cam"], title)
            cmp_data.append(
                dict(before=p["b"][0], after=p["a"][0], w=p["a"][1], h=p["a"][2], label=title, seg=seg)
            )
        c0 = cmp_data[0]
        A('<section class="sec" id="grade" aria-labelledby="h-grade">')
        A('<div class="sec-head"><h2 id="h-grade">Color grade</h2>')
        if len(cmp_data) > 1:
            A(
                '<div class="tabs" role="group" aria-label="Comparison frame">'
                + "".join(
                    f'<button type="button" data-cmp="{i}" aria-pressed="{"true" if i == 0 else "false"}">'
                    f'{esc(c["seg"])}</button>'
                    for i, c in enumerate(cmp_data)
                )
                + '</div>'
            )
        A('</div>')
        A('<div class="tile"><div class="cmp">')
        A(
            f'<img class="after" src="{esc(c0["after"])}" width="{c0["w"]}" height="{c0["h"]}" '
            f'alt="{esc(c0["label"] + " — graded")}" loading="lazy" decoding="async">'
        )
        A(
            f'<img class="before" src="{esc(c0["before"])}" width="{c0["w"]}" height="{c0["h"]}" '
            f'alt="{esc(c0["label"] + " — raw")}" loading="lazy" decoding="async">'
        )
        A('<span class="lbl l">Raw</span><span class="lbl r">Graded</span>')
        A('<span class="handle"><span class="knob" aria-hidden="true">&#8249;&#8250;</span></span>')
        A(
            '<input type="range" min="0" max="100" step="1" value="50" '
            'aria-label="Comparison divider: share of the frame shown raw">'
        )
        A('</div></div>')
        A('<p class="caption">Scene-linear bloom, halation, selective cyan balance, split tone, and grain applied before AgX.</p>')
        A('</section>')

    # ---------------- SITE MAP ----------------
    if mapimg:
        rel, w, h = mapimg
        A('<section class="sec" id="map" aria-labelledby="h-map">')
        A('<div class="sec-head"><h2 id="h-map">Site layout</h2></div>')
        A('<div class="bento">')
        A('<div class="tile map-tile span-8">')
        A(
            f'<img src="{esc(rel)}" width="{w}" height="{h}" loading="lazy" decoding="async" '
            f'alt="Orthographic site map of Key Lento looking north">'
        )
        for i, (x, y, lbl) in enumerate(MAP_PINS):
            A(f'<span class="pin" data-pin="{i}" style="left:{x}%;top:{y}%" title="{esc(lbl)}">{i + 1}</span>')
        A('</div>')
        A('<div class="tile legend-tile span-4"><ol class="legend">')
        for i, (_, _, t) in enumerate(MAP_PINS):
            A(f'<li data-leg="{i}"><span class="n">{i + 1}</span><span>{esc(t)}</span></li>')
        A('</ol></div>')
        A('</div></section>')

    # ---------------- QUIET COLOPHON ----------------
    A('<footer class="colophon">')
    A(
        '<div><h3>Process</h3>'
        '<p>Generated and assembled through Python scripts in Blender 5.3, using a unified heightfield for terrain, bathymetry, water volume, and Geometry Nodes plant scatter.</p></div>'
    )
    A(
        '<div><h3>Rendering</h3>'
        '<p>Offline Cycles path tracing with multi-bounce GI, refractive water absorption, and coastal haze. '
        f'Structured around <a href="{esc(ARTICLE)}" rel="noopener noreferrer">ben3d\'s GTA VI graphics breakdown</a>.</p></div>'
    )
    A(
        '<div><h3>Credits</h3>'
        f'<p>Created by <a href="{esc(AUTHOR_URL)}" rel="noopener noreferrer" target="_blank">{esc(AUTHOR_NAME)}</a>. '
        f'Full Python pipeline on <a href="{esc(REPO_URL)}" rel="noopener noreferrer" target="_blank">GitHub</a>. '
        'Day sky photograph, textures, and small props from Poly Haven (CC0). Independent fan study inspired by Grand Theft Auto VI; unaffiliated with Rockstar Games.</p></div>'
    )
    A('</footer>')

    A('</div></main>')

    # lightbox
    if shots:
        s0 = shots[0]
        A('<dialog class="lb" id="lb" aria-label="Full-size still"><div class="lb-in">')
        A(
            f'<figure class="lb-fig"><img src="{esc(s0["mid"])}" width="{s0["w"]}" height="{s0["h"]}" '
            f'alt="{esc(s0["alt"])}" loading="lazy" decoding="async"></figure>'
        )
        A(
            '<div class="lb-bar"><div class="lb-cap"><div class="t" data-lb-title></div>'
            '<div class="l" data-lb-line></div></div>'
            '<div class="lb-btns">'
            '<button type="button" class="lb-btn" data-lb-prev aria-label="Previous">&#8592;</button>'
            '<button type="button" class="lb-btn" data-lb-next aria-label="Next">&#8594;</button>'
            '<button type="button" class="lb-btn" data-lb-close aria-label="Close">Close</button></div></div>'
        )
        A('</div></dialog>')

    data = dict(
        stages=[dict(short=s["short"], line=s["line"]) for s in STAGES],
        sets=[dict(label=s["label"], imgs=[dict(src=r, w=w, h=h) for r, w, h in s["imgs"]]) for s in sets],
        shots=shots,
        compare=cmp_data,
    )
    js = JS.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    A("<script>" + js + "</script>")
    A('</body>')
    A('</html>')
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------------------- self-check
def self_check(page, files):
    problems = []
    low = page.lower()
    if not low.startswith("<!doctype html>"):
        problems.append("page must start with <!doctype html>")
    if low.count("<style") != 1 or low.count("<script") != 1:
        problems.append("need exactly one <style> and one <script>")
    refs = set(re.findall(r'\b(?:src|href|poster)="([^"]+)"', page))
    for ss in re.findall(r'srcset="([^"]+)"', page):
        refs |= {part.strip().split(" ")[0] for part in html.unescape(ss).split(",")}
    script = re.search(r"<script>(.*?)</script>", page, re.S)
    refs |= set(re.findall(r'"(img/[^"]+)"', script.group(1) if script else ""))
    for r in sorted(refs):
        r = html.unescape(r)
        if r.startswith("#") or r.startswith("https://fonts.googleapis.com") or r.startswith("https://fonts.gstatic.com"):
            continue
        if r == ARTICLE or r == AUTHOR_URL or r == REPO_URL:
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
        if not (
            u.startswith("https://fonts.googleapis.com")
            or u.startswith("https://fonts.gstatic.com")
            or u in (ARTICLE, AUTHOR_URL, REPO_URL)
            or u.startswith("http://www.w3.org")
        ):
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

    def frame_for(cam, time):
        return next(((r, s) for r, s in frames if s["cam"] == cam and s["time"] == time), None)

    hero_tr = frame_for(*HERO_TOP_RIGHT)
    hero_br = frame_for(*HERO_BOT_RIGHT)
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
        elif hero_tr:
            prel, pw, ph = hero_tr[0]["mid"]
        else:
            prel, pw, ph = None, 1600, 900
        if prel:
            video = dict(rel=VIDEO_REL, poster=prel, w=pw, h=ph, src=mp4, poster_src=poster)
        else:
            del b.files[VIDEO_REL]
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
    return b, slots, frames, hero_tr, hero_br, sets, pairs, (mapimg, map_final), video, buildup


def parse_args():
    import argparse

    ap = argparse.ArgumentParser(description="Build gallery/index.html and gallery/files.json.")
    ap.add_argument("--video", help="override path for renders/final/flythrough.mp4")
    ap.add_argument("--poster", help="override path for renders/final/flythrough_poster.jpg")
    ap.add_argument("--buildup-video", help="override path for renders/final/buildup.mp4")
    ap.add_argument("--buildup-poster", help="override path for renders/final/buildup_poster.jpg")
    ap.add_argument("--out", help="write output here instead of gallery/")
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
        b, slots, frames, hero_tr, hero_br, sets, pairs, (mapimg, _), video, buildup = run(profile)
        files = {rel: str((GAL / rel).resolve()) for rel in sorted(b.files)}
        img_bytes = sum((GAL / r).stat().st_size for r in files)
        if (img_bytes < BUDGET_BYTES - 400_000 and len(files) + 1 < BUDGET_FILES) or pi == len(PROFILES) - 1:
            break
        print(
            f"[gallery] over budget at full-size {profile} ({img_bytes / MB:.1f} MB, {len(files)} files); stepping down"
        )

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

    page = build_page(frames, hero_tr, hero_br, sets, pairs, mapimg, video, buildup)
    (GAL / "index.html").write_text(page, encoding="utf-8")
    (GAL / "files.json").write_text(json.dumps(files, indent=1) + "\n", encoding="utf-8")

    idx_bytes = (GAL / "index.html").stat().st_size
    total = img_bytes + idx_bytes
    print(f"built gallery/index.html ({idx_bytes:,} B), {len(files)} media files ({total / MB:.2f} MB)")
    probs = self_check(page, files)
    if probs:
        print("SELF-CHECK PROBLEMS:")
        for p in probs:
            print("  -", p)
        sys.exit(1)
    print("self-check: OK")


if __name__ == "__main__":
    main()
