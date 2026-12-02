"""Little Heron Key - the 60 s film: grade every rendered frame, cut, encode. Rerun as frames arrive.

    PY="/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13"   # has numpy + OIIO
    "$PY" scripts/film_cut.py --exr renders/film/exr --out renders/final [--shots S10,S06] [--preview]
    (or: Blender -b --factory-startup --python scripts/film_cut.py -- <same args>; it re-runs itself
     with Blender's bundled python and holds no Blender slot)

Paths are relative to the project root (the folder holding scripts/). Plain Python; Blender is only
started for the grade, as `--jobs` worker processes (scripts/film_cut_grade.py), each taking one
of the machine-wide Blender slots (common.py), so the grade runs within the 4-slot limit.

1. GRADE  renders/film/exr/S06_0700.exr -> renders/film/graded/S06_0700.png (8-bit sRGB)
   - the film look of the final stills: film.build_film() (same code as film_post.py), LOOKS row of
     the shot's time + the shot's 'post' overrides from scripts/film_shots.py;
   - exposure fixed per shot: the exposure stamped in the shot's EXR headers by render_film (time
     preset + shot offset); if frames disagree, the most common value wins and a warning is printed;
   - grain re-seeded from the film frame number (deterministic: reruns are bit-identical, the grain
     moves like film); vignette and chromatic aberration are analytic, identical on every frame;
   - post motion blur (Vector Blur, shutter 0.5) before the film when the EXRs carry Vector + Depth
     (--blur auto, default), else skipped silently (render_film renders Cycles motion blur instead);
   - resumable: a frame is skipped when its PNG is newer than its EXR and was graded with the same
     look (hash of film.py, the worker, the shot's look/exposure, size, blur; graded/_state.json).
2. CUT    1440 frames exactly: hard cuts inside an act, 12-frame cross-dissolves at the act changes
   (S05|S06, S08|S09), centred on the cut. The camera never stops, so a dissolve needs 6 HANDLE
   frames each side: S05_0625-0630 + S06_0619-0624 and S08_1033-1038 + S09_1027-1032 (shot name +
   film frame, rendered past the shot's own range on the same constant-speed path). They are graded
   like any frame; a missing handle holds the nearest frame of that shot (a short stall, reported).
   12-frame fade from black at the start, 36-frame fade to black over the moving end of S11.
   A missing frame holds the nearest earlier graded frame of the same shot (else the nearest later
   one), a shot with nothing graded shows a dark slate with its name. Counts are printed.
3. ENCODE (ffmpeg)  <out>/little_heron_key_film.mp4  master, H.264 high, yuv420p, CRF 15, BT.709
                    <out>/flythrough.mp4             web, two-pass, <= --web-mb MB (default 15)
                    <out>/flythrough_poster.jpg      poster frame (--poster S10:0.5)
                    renders/film/review/film_sheet.jpg  one graded frame per shot (midpoint)
   audio: renders/film/audio.* if present (trimmed/padded to 60 s, 0.5 s fade in, 1.5 s fade out).
   --preview: only the 960x540 review cut renders/film/review/preview.mp4 (+ the sheet).
4. POP SCAN (every run, on whatever is graded): per shot, frame-to-frame difference of 8x-downsampled
   luminance; a pair is flagged above 1.8x the median of its 10 neighbours, or when the mean of the
   upper or lower third steps > 4 %; pairs at render_film's reload points (shot first + k*48) are
   listed separately. -> renders/film/review/pop_scan.txt + pops/<shot>_<a>_<b>.jpg side by sides.

5. BUILD-UP FILM (--buildup, separate run after the main cut): the same 1440 frames built through eight
   stages with wipes and labels -> <out>/little_heron_key_buildup.mp4, <out>/buildup.mp4,
   <out>/buildup_poster.jpg, renders/film/review/buildup_sheet.jpg + buildup_pop_scan.txt (see buildup()).

Options: --jobs N (grading processes, default 2)  --no-grade  --no-encode  --force (regrade)
         --graded DIR  --review DIR  --blur auto|on|off  --format png|jpg  --crf 15  --web-mb 15
         --web-res 1920x1080  --poster SHOT:fraction  --set key=value (extra look override, all shots)
         --blender PATH  --audio FILE|none
"""
import argparse
import ast
import collections
import concurrent.futures as cf
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

# ---------------------------------------------------------------------------- run from Blender?
try:                                   # `Blender --python film_cut.py -- args`: re-run in plain python
    import bpy  # noqa: F401
    _argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    _rc = subprocess.call([sys.executable, os.path.abspath(__file__)] + _argv)
    sys.stdout.flush()
    os._exit(_rc)
except ImportError:
    pass

import numpy as np                     # noqa: E402
import OpenImageIO as oiio             # noqa: E402

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS)
FPS = 24
DISSOLVE = 12
FADE_IN = 12
FADE_OUT = 36
NAME_RE = re.compile(r"^(S\d\d)_(\d{4})\.exr$")
MASTER = "little_heron_key_film.mp4"
WEB = "flythrough.mp4"
POSTER = "flythrough_poster.jpg"
DEFAULT_POSTER = "S10:0.5"
DEFAULT_WEB_RES = "1920x1080"
# Per-shot grade overrides of the FILM (merged over film_shots.py 'post', under --set). Kept here, not in
# film_shots.py, which is in use on the render machine. shadow_lift: stops of lift in the deep shadows
# (film.py LOOKS key; 0 = off). Coordinator: dusk shots 0.5 working default (2026-12-02).
GRADE_POST = {             # shadow lift (stops at the deepest shadows, film.py); S01/S03/S04/S05/S06: 0
    "S02": {"shadow_lift": 0.3},       # bridge underside, contrast against the bright water kept
    "S07": {"shadow_lift": 0.35},      # checked 21:4x: opens the tree masses / under-house, golden mood kept
    "S08": {"shadow_lift": 0.35},      # checked: 0.5 flattens the dark water, 0.35 opens the trees / dock
    "S09": {"shadow_lift": 0.5},
    "S10": {"shadow_lift": 0.5},
    "S11": {"shadow_lift": 0.5},       # checked: 0.5 opens the vegetation / shoreline; 0.75 adds little
}
AUDIO_EXT = (".wav", ".aif", ".aiff", ".flac", ".mp3", ".m4a", ".aac", ".ogg")


def rel(p):
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def log(*a):
    print("[film_cut]", *a, flush=True)


# ---------------------------------------------------------------------------- shot table (no bpy)
def _lit(node):
    try:
        return ast.literal_eval(node)
    except ValueError:
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict"
                and not node.args):
            return {kw.arg: _lit(kw.value) for kw in node.keywords}
        raise


def load_shots(path=None):
    """SHOTS of scripts/film_shots.py read with ast (it imports bpy): literal fields + first/last."""
    path = path or os.path.join(SCRIPTS, "film_shots.py")
    tree = ast.parse(open(path).read())
    consts, lst = {}, None
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name == "SHOTS":
                lst = node.value
            elif name in ("FPS", "FILM_FRAMES"):
                consts[name] = _lit(node.value)
    shots, f = [], 1
    for call in lst.elts:
        d = {}
        for kw in call.keywords:
            try:
                d[kw.arg] = _lit(kw.value)
            except ValueError:
                pass
        n = int(round(d["seconds"] * consts.get("FPS", FPS)))
        d.update(first=f, last=f + n - 1)
        d.setdefault("hold", 0)
        d.setdefault("post", {})
        shots.append(d)
        f += n
    if f - 1 != consts.get("FILM_FRAMES", 1440):
        raise RuntimeError("shot table adds up to %d frames, not %s" % (f - 1, consts.get("FILM_FRAMES")))
    return shots


# ---------------------------------------------------------------------------- EXR scan
def exr_header(path):
    inp = oiio.ImageInput.open(path)
    if inp is None:
        raise RuntimeError(oiio.geterror())
    spec = inp.spec()
    note = spec.getattribute("Note") or ""
    names = set()
    i = 0
    while inp.seek_subimage(i, 0):
        s = inp.spec()
        names.add((s.getattribute("name") or "").split(".")[-1])
        names.update(c.split(".")[-2] for c in s.channelnames if c.count(".") >= 2)
        i += 1
    inp.close()
    meta = {}
    if "film:" in note:
        for kv in note.split("film:", 1)[1].split(";"):
            if "=" in kv:
                k, v = kv.split("=", 1)
                meta[k.strip()] = v.strip()
    return dict(width=spec.width, height=spec.height, meta=meta, passes=names)


def handle_range(shots, s):
    """Film frames shot s may have on disk: its own range plus DISSOLVE//2 handle frames past the end
    of an outgoing act-change shot / before the start of an incoming one (the camera keeps moving)."""
    i = shots.index(s)
    lo, hi = s["first"], s["last"]
    if i + 1 < len(shots) and shots[i + 1]["time"] != s["time"]:
        hi += DISSOLVE // 2
    if i > 0 and shots[i - 1]["time"] != s["time"]:
        lo -= DISSOLVE // 2
    return lo, hi


def scan_exrs(exr_dir, shots):
    by_name = {s["name"]: s for s in shots}
    found = collections.defaultdict(dict)        # shot -> frame -> path
    bad = []
    now = time.time()
    for fn in sorted(os.listdir(exr_dir)) if os.path.isdir(exr_dir) else []:
        m = NAME_RE.match(fn)
        if not m:
            continue
        shot, frame = m.group(1), int(m.group(2))
        p = os.path.join(exr_dir, fn)
        s = by_name.get(shot)
        if s is None or not handle_range(shots, s)[0] <= frame <= handle_range(shots, s)[1]:
            bad.append(fn)
            continue
        if os.path.getsize(p) == 0 or now - os.path.getmtime(p) < 5.0:     # still being copied
            continue
        found[shot][frame] = p
    if bad:
        log("WARNING: %d EXRs do not fit the shot table (ignored): %s" % (len(bad), bad[:5]))
    return found


def shot_params(shot, files, blur_mode, extra):
    """Fixed per-shot grade: time, exposure (most common header value), overrides, size, blur."""
    heads = {}
    for f, p in files.items():
        try:
            heads[f] = exr_header(p)
        except Exception as e:
            log("WARNING: unreadable %s (%s), skipped" % (os.path.basename(p), e))
    if not heads:
        return None, {}
    exps = collections.Counter()
    for h in heads.values():
        if "exposure" in h["meta"]:
            exps[round(float(h["meta"]["exposure"]), 4)] += 1
    if not exps:
        raise RuntimeError("%s: EXRs carry no film exposure note" % shot["name"])
    exposure = exps.most_common(1)[0][0]
    if len(exps) > 1:
        log("WARNING: %s EXRs disagree on exposure %s; grading all at %+.4f" % (shot["name"], dict(exps), exposure))
    times = {h["meta"].get("time") for h in heads.values()} - {None}
    if times and times != {shot["time"]}:
        log("WARNING: %s headers say time %s, shot table says %s (table wins)" % (shot["name"], times, shot["time"]))
    sizes = collections.Counter((h["width"], h["height"]) for h in heads.values())
    (w, h_), _n = sizes.most_common(1)[0]
    has_vec = all({"Vector", "Depth"} <= hd["passes"] for hd in heads.values())
    blur = has_vec if blur_mode == "auto" else (blur_mode == "on")
    if blur_mode == "on" and not has_vec:
        log("WARNING: --blur on but %s EXRs have no Vector+Depth passes: no post blur" % shot["name"])
        blur = False
    overrides = dict(shot.get("post") or {})
    overrides.update(GRADE_POST.get(shot["name"], {}))
    overrides.update(extra)
    usable = {f: files[f] for f, hd in heads.items() if (hd["width"], hd["height"]) == (w, h_)}
    if len(usable) < len(heads):
        log("WARNING: %s: %d EXRs have another resolution, skipped" % (shot["name"], len(heads) - len(usable)))
    return dict(shot=shot["name"], time=shot["time"], exposure=exposure, overrides=overrides,
                width=w, height=h_, blur=blur), usable


def look_hash(params, fmt):
    h = hashlib.sha1()
    for fn in ("film.py", "film_cut_grade.py"):
        h.update(open(os.path.join(SCRIPTS, fn), "rb").read())
    h.update(json.dumps(dict(params, format=fmt), sort_keys=True).encode())
    return h.hexdigest()[:16]


# ---------------------------------------------------------------------------- grade (Blender workers)
def blender_bin(arg):
    for c in (arg, os.environ.get("BLENDER"), shutil.which("blender"),
              "/Applications/Blender.app/Contents/MacOS/Blender"):
        if c and os.path.exists(c):
            return c
    raise RuntimeError("Blender not found (--blender PATH)")


def run_workers(todo, jobs, graded_dir, blender):
    """todo: [(params, frame, exr, out)]. Interleaved split over `jobs` Blender processes."""
    logs = os.path.join(graded_dir, "_logs")
    os.makedirs(logs, exist_ok=True)
    todo = sorted(todo, key=lambda t: (t[0].get("group", t[0]["shot"]), t[1]))
    jobs = max(1, min(jobs, len(todo)))
    procs, events, lock = [], [], threading.Lock()
    for k in range(jobs):
        mine = todo[k::jobs]
        groups = collections.OrderedDict()
        for params, frame, exr, out in mine:
            g = groups.setdefault(params.get("group", params["shot"]), dict(params, frames=[]))
            bd = params.get("backdrop")            # build-up stage EXRs: grey behind the premultiplied RGBA
            g["frames"].append([frame, exr, out] + ([bd] if bd is not None else []))
        jf = os.path.join(logs, "job_%d.json" % k)
        json.dump(dict(groups=list(groups.values())), open(jf, "w"))
        env = dict(os.environ)
        env.pop("KEYS_SLOT_HELD", None)            # each worker waits for its own Blender slot
        cmd = [blender, "-b", "--factory-startup", "--python", os.path.join(SCRIPTS, "film_cut_grade.py"), "--", jf]
        lf = open(os.path.join(logs, "film_cut_worker_%d.log" % k), "w")
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, bufsize=1)
        procs.append((p, lf))
    total = len(todo)
    t0 = time.time()

    def pump(p, lf):
        for line in p.stdout:
            lf.write(line)
            lf.flush()
            if line.startswith("{"):
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                with lock:
                    events.append(ev)
                    nd = sum(1 for e in events if e["event"] == "frame")
                    if ev["event"] == "frame" and (nd % 24 == 0 or nd == total):
                        el = time.time() - t0
                        log("graded %d/%d  (%.2f s/frame wall, ETA %.0f s)" % (nd, total, el / nd, el / nd * (total - nd)))
                    elif ev["event"] == "error":
                        log("ERROR %s %s: %s" % (ev["shot"], ev["frame"], ev["error"]))
            elif "waiting for a free Blender slot" in line:
                log("worker waiting for a free Blender slot ...")
    threads = [threading.Thread(target=pump, args=pl, daemon=True) for pl in procs]
    for t in threads:
        t.start()
    for (p, lf), t in zip(procs, threads):
        p.wait()
        t.join()
        lf.close()
        if p.returncode:
            log("WARNING: a grading worker exited with %d (see %s)" % (p.returncode, logs))
    wall = time.time() - t0
    fr = [e for e in events if e["event"] == "frame"]
    if fr:
        per = sorted(e["seconds"] for e in fr)
        log("grade: %d frames in %.0f s wall with %d workers = %.2f s/frame wall; per frame in a worker "
            "median %.2f s (min %.2f, max %.2f)" % (len(fr), wall, jobs, wall / len(fr), per[len(per) // 2],
                                                    per[0], per[-1]))
    return {(e["shot"], e["frame"]) for e in fr}, sum(1 for e in events if e["event"] == "error")


# ---------------------------------------------------------------------------- tiny pixel font (slates, labels)
_FONT = {
    "A": "0E 11 11 1F 11 11 11", "B": "1E 11 11 1E 11 11 1E", "C": "0E 11 10 10 10 11 0E",
    "D": "1C 12 11 11 11 12 1C", "E": "1F 10 10 1E 10 10 1F", "F": "1F 10 10 1E 10 10 10",
    "G": "0E 11 10 17 11 11 0F", "H": "11 11 11 1F 11 11 11", "I": "0E 04 04 04 04 04 0E",
    "J": "07 02 02 02 02 12 0C", "K": "11 12 14 18 14 12 11", "L": "10 10 10 10 10 10 1F",
    "M": "11 1B 15 15 11 11 11", "N": "11 11 19 15 13 11 11", "O": "0E 11 11 11 11 11 0E",
    "P": "1E 11 11 1E 10 10 10", "Q": "0E 11 11 11 15 12 0D", "R": "1E 11 11 1E 14 12 11",
    "S": "0F 10 10 0E 01 01 1E", "T": "1F 04 04 04 04 04 04", "U": "11 11 11 11 11 11 0E",
    "V": "11 11 11 11 11 0A 04", "W": "11 11 11 15 15 15 0A", "X": "11 11 0A 04 0A 11 11",
    "Y": "11 11 11 0A 04 04 04", "Z": "1F 01 02 04 08 10 1F",
    "0": "0E 11 13 15 19 11 0E", "1": "04 0C 04 04 04 04 0E", "2": "0E 11 01 02 04 08 1F",
    "3": "1F 02 04 02 01 11 0E", "4": "02 06 0A 12 1F 02 02", "5": "1F 10 1E 01 01 11 0E",
    "6": "06 08 10 1E 11 11 0E", "7": "1F 01 02 04 08 08 08", "8": "0E 11 11 0E 11 11 0E",
    "9": "0E 11 11 0F 01 02 0C", " ": "00 00 00 00 00 00 00", "-": "00 00 00 1F 00 00 00",
    ".": "00 00 00 00 00 0C 0C", ":": "00 0C 0C 00 0C 0C 00", "/": "00 01 02 04 08 10 00",
    "(": "02 04 08 08 08 04 02", ")": "08 04 02 02 02 04 08", "_": "00 00 00 00 00 00 1F",
    "+": "00 04 04 1F 04 04 00", ",": "00 00 00 00 0C 04 08", "%": "18 19 02 04 08 13 03",
    "=": "00 00 1F 00 1F 00 00", "|": "04 04 04 04 04 04 04",
}
_GLYPH = {c: np.array([[(int(r, 16) >> (4 - b)) & 1 for b in range(5)] for r in v.split()], bool)
          for c, v in _FONT.items()}


def text_width(text, scale):
    return len(text) * 6 * scale - scale


def draw_text(img, x, y, text, scale=2, color=(235, 235, 235)):
    """Pixel text into an HxWx3 uint8 array, top-left at (x, y), with a 1-scale dark shadow."""
    for dx, dy, col in ((scale, scale, (0, 0, 0)), (0, 0, color)):
        cx = x + dx
        for ch in text.upper():
            g = _GLYPH.get(ch, _GLYPH[" "])
            m = np.kron(g, np.ones((scale, scale), bool))
            y0, x0 = y + dy, cx
            hh, ww = m.shape
            sub = img[max(y0, 0):y0 + hh, max(x0, 0):x0 + ww]
            mm = m[max(-y0, 0):max(-y0, 0) + sub.shape[0], max(-x0, 0):max(-x0, 0) + sub.shape[1]]
            sub[mm] = col
            cx += 6 * scale
    return img


# ---------------------------------------------------------------------------- the cut
class Cut:
    """Frame plan for the 1440-frame film from the graded frames that exist."""

    def __init__(self, shots, graded, size):
        self.shots = shots
        self.graded = graded              # shot -> {frame: path}
        self.W, self.H = size
        self.total = shots[-1]["last"]
        self.acts = [(a, b) for a, b in zip(shots, shots[1:]) if a["time"] != b["time"]]
        self._slates = {}
        self._cache = collections.OrderedDict()
        self._lock = threading.Lock()

    def shot_of(self, f):
        for s in self.shots:
            if s["first"] <= f <= s["last"]:
                return s
        raise ValueError(f)

    def resolve(self, s, f):
        """('img', path, exact) or ('slate', shot, False) for shot s at film frame f."""
        g = self.graded.get(s["name"], {})
        if f in g:
            return ("img", g[f], True)
        if g:
            earlier = [k for k in g if k < f]
            k = max(earlier) if earlier else min(g)
            return ("img", g[k], False)
        return ("slate", s["name"], False)

    def layers(self, f):
        """[(weight, source)], gain for film frame f."""
        s = self.shot_of(f)
        lay = [(1.0, self.resolve(s, f))]
        for a, b in self.acts:
            c = a["last"]
            lo, hi = c - DISSOLVE // 2 + 1, c + DISSOLVE // 2
            if lo <= f <= hi:
                w = (f - lo + 0.5) / DISSOLVE
                lay = [(1.0 - w, self.resolve(a, f)), (w, self.resolve(b, f))]   # handles past the cut
        gain = 1.0
        if f <= FADE_IN:
            gain = (f - 1) / FADE_IN
        if f > self.total - FADE_OUT:
            gain = min(gain, (self.total - f) / FADE_OUT)
        return lay, gain

    def handles(self):
        """[(shot, frame, present)] for the dissolve handle frames (outside the shots' own ranges)."""
        out = []
        for a, b in self.acts:
            out += [(a["name"], f, f in self.graded.get(a["name"], {}))
                    for f in range(a["last"] + 1, a["last"] + DISSOLVE // 2 + 1)]
            out += [(b["name"], f, f in self.graded.get(b["name"], {}))
                    for f in range(b["first"] - DISSOLVE // 2, b["first"])]
        return out

    def stats(self):
        miss = collections.Counter()
        slate = collections.Counter()
        for f in range(1, self.total + 1):
            s = self.shot_of(f)
            src = self.resolve(s, f)
            if not src[2]:
                miss[s["name"]] += 1
            if src[0] == "slate":
                slate[s["name"]] += 1
        return miss, slate

    def slate(self, name):
        if name not in self._slates:
            s = next(x for x in self.shots if x["name"] == name)
            img = np.empty((self.H, self.W, 3), np.uint8)
            img[:] = (16, 18, 22)
            k = max(1, self.H // 140)
            big, small = 4 * k, k
            for text, sc, y in ((name, big, self.H // 2 - 7 * big),
                                ("%s  -  FRAMES %04d-%04d" % (s["time"], s["first"], s["last"]), small,
                                 self.H // 2 + 2 * small),
                                ("NOT RENDERED YET", small, self.H // 2 + 12 * small)):
                draw_text(img, (self.W - text_width(text, sc)) // 2, y, text, sc, (190, 190, 190))
            self._slates[name] = img
        return self._slates[name]

    def load(self, src):
        if src[0] == "slate":
            return self.slate(src[1])
        p = src[1]
        with self._lock:
            if p in self._cache:
                self._cache.move_to_end(p)
                return self._cache[p]
        a = oiio.ImageBuf(p).get_pixels(oiio.UINT8)
        if a is None or a.shape[:2] != (self.H, self.W):
            buf = oiio.ImageBuf(p)
            buf = oiio.ImageBufAlgo.resize(buf, roi=oiio.ROI(0, self.W, 0, self.H, 0, 1, 0, 3))
            a = buf.get_pixels(oiio.UINT8)
        a = np.ascontiguousarray(a[..., :3])
        with self._lock:
            self._cache[p] = a
            while len(self._cache) > 8:
                self._cache.popitem(last=False)
        return a

    def frame(self, f):
        lay, gain = self.layers(f)
        if len(lay) == 1 and gain == 1.0:
            return self.load(lay[0][1])
        acc = np.zeros((self.H, self.W, 3), np.float32)
        for w, src in lay:
            if w > 0:
                acc += self.load(src).astype(np.float32) * (w * gain)
        rng = np.random.default_rng(f)                 # 1-LSB triangular dither: no banding in fades
        acc += rng.random(acc.shape, np.float32) - rng.random(acc.shape, np.float32)
        return np.clip(np.rint(acc), 0, 255).astype(np.uint8)

    def frames(self, threads=4):
        with cf.ThreadPoolExecutor(threads) as ex:
            futs = collections.deque()
            f = 1
            while f <= self.total or futs:
                while f <= self.total and len(futs) < threads * 2:
                    futs.append(ex.submit(self.frame, f))
                    f += 1
                yield futs.popleft().result()


# ---------------------------------------------------------------------------- ffmpeg
SETPARAMS = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"   # frame tags win over -color_*
COLOR_TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]


def find_audio():
    for p in sorted(glob.glob(os.path.join(ROOT, "renders", "film", "audio.*"))):
        if p.lower().endswith(AUDIO_EXT):
            return p
    return None


def audio_args(audio, kbps, seconds):
    if not audio:
        return ["-an"]
    return ["-map", "1:a:0", "-c:a", "aac", "-b:a", "%dk" % kbps,
            "-af", "atrim=0:%g,apad=whole_dur=%g,afade=t=in:st=0:d=%g,afade=t=out:st=%g:d=%g"
            % (seconds, seconds, FADE_IN / FPS, seconds - FADE_OUT / FPS, FADE_OUT / FPS)]


def pipe_encode(cut, out, vf, codec_args, audio=None, akbps=256):
    seconds = cut.total / FPS
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (cut.W, cut.H), "-r", str(FPS), "-i", "-"]
    if audio:
        cmd += ["-i", audio]
    cmd += ["-map", "0:v:0", "-vf", vf] + codec_args + COLOR_TAGS + audio_args(audio, akbps, seconds)
    cmd += ["-frames:v", str(cut.total), "-movflags", "+faststart", out]
    tmp = out + ".part.mp4"
    cmd[-1] = tmp
    t0 = time.time()
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = 0
    for img in cut.frames():
        p.stdin.write(img.tobytes())
        n += 1
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg failed: %s" % " ".join(cmd))
    os.replace(tmp, out)
    return n, time.time() - t0


def rgb_to_709(w=None, h=None):
    sc = "scale=%s" % ("%d:%d:" % (w, h) if w else "")
    return sc + "out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p," + SETPARAMS


def encode_master(cut, out, crf, audio):
    vf = rgb_to_709()
    args = ["-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-tune", "film", "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-g", "48", "-r", str(FPS)]
    return pipe_encode(cut, out, vf, args, audio, 256)


def encode_preview(cut, out, audio):
    vf = rgb_to_709(960, 540)
    args = ["-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-g", "48", "-r", str(FPS)]
    return pipe_encode(cut, out, vf, args, audio, 128)


def encode_web(master, out, web_mb, res, has_audio):
    """Two-pass H.264 from the master at a bitrate computed to land under web_mb (1e6 bytes)."""
    seconds = probe_duration(master)
    akbps = 96 if has_audio else 0
    budget = web_mb * 1e6 * 0.97                     # container + rate-control slack
    w, h = (int(v) for v in res.split("x"))
    vf = ["-vf", SETPARAMS]
    if (w, h) != probe_size(master):
        vf = ["-vf", "scale=%d:%d:in_color_matrix=bt709:out_color_matrix=bt709:flags=lanczos+accurate_rnd,"
                     "format=yuv420p," % (w, h) + SETPARAMS]
    plog = os.path.join(os.path.dirname(out), ".flythrough_2pass")
    vk = budget * 8 / seconds / 1000 - akbps
    t0 = time.time()
    for attempt in range(3):
        base = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", master] + vf + [
            "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-b:v", "%dk" % vk,
            "-maxrate", "%dk" % (vk * 1.6), "-bufsize", "%dk" % (vk * 3), "-pix_fmt", "yuv420p", "-g", "48",
            "-passlogfile", plog] + COLOR_TAGS
        subprocess.run(base + ["-pass", "1", "-an", "-f", "mp4", os.devnull], check=True)
        aud = ["-c:a", "aac", "-b:a", "%dk" % akbps] if has_audio else ["-an"]
        subprocess.run(base + ["-pass", "2"] + aud + ["-movflags", "+faststart", out], check=True)
        size = os.path.getsize(out)
        if size <= web_mb * 1e6:
            break
        vk *= web_mb * 1e6 / size * 0.97
        log("web version %.2f MB > %g MB, re-encoding at %d kbit/s" % (size / 1e6, web_mb, vk))
    for f in glob.glob(plog + "*"):
        os.remove(f)
    return os.path.getsize(out), vk, time.time() - t0


def probe(path, entries):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", entries,
                        "-of", "json", path], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def probe_size(path):
    s = probe(path, "stream=width,height")["streams"][0]
    return s["width"], s["height"]


# ---------------------------------------------------------------------------- stills: poster, contact sheet
def write_jpg(arr, path, q=92):
    buf = oiio.ImageBuf(oiio.ImageSpec(arr.shape[1], arr.shape[0], 3, oiio.UINT8))
    buf.set_pixels(oiio.ROI(), np.ascontiguousarray(arr))
    buf.specmod().attribute("Compression", "jpeg:%d" % q)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part.jpg"
    buf.write(tmp)
    os.replace(tmp, path)


def resize(arr, w, h):
    buf = oiio.ImageBuf(oiio.ImageSpec(arr.shape[1], arr.shape[0], 3, oiio.UINT8))
    buf.set_pixels(oiio.ROI(), np.ascontiguousarray(arr))
    return oiio.ImageBufAlgo.resize(buf, roi=oiio.ROI(0, w, 0, h, 0, 1, 0, 3)).get_pixels(oiio.UINT8)


def contact_sheet(cut, path, title):
    cols, tw = 4, 480
    th = int(round(tw * cut.H / cut.W))
    pad, lab, head = 8, 26, 40
    rows = (len(cut.shots) + cols - 1) // cols
    W = cols * tw + (cols + 1) * pad
    H = head + rows * (th + lab + pad) + pad
    sheet = np.empty((H, W, 3), np.uint8)
    sheet[:] = (22, 22, 24)
    draw_text(sheet, pad, 12, title, 2)
    for i, s in enumerate(cut.shots):
        r, c = divmod(i, cols)
        x = pad + c * (tw + pad)
        y = head + r * (th + lab + pad)
        f = (s["first"] + s["last"] - s.get("hold", 0)) // 2
        src = cut.resolve(s, f)
        sheet[y:y + th, x:x + tw] = resize(cut.load(src), tw, th)[..., :3]
        state = "" if src[2] else ("  (SLATE)" if src[0] == "slate" else "  (HELD %s)" % os.path.basename(src[1])[4:8])
        draw_text(sheet, x + 2, y + th + 6, "%s  F%04d  %s%s" % (s["name"], f, s["time"], state), 2)
    write_jpg(sheet, path, 90)
    return path


def poster(cut, spec, path):
    name, _, frac = spec.partition(":")
    s = next(x for x in cut.shots if x["name"] == name)
    f = s["first"] + int(round(float(frac or 0.5) * (s["last"] - s["first"])))
    src = cut.resolve(s, f)
    write_jpg(cut.load(src), path, 92)
    return f, src


# ---------------------------------------------------------------------------- pop scan
POP_DOWN = 8                # box-downsample factor (water texture must not dominate)
POP_RATIO = 1.8             # flag a pair whose difference > POP_RATIO x median of its neighbours
POP_NEIGH = 10              # neighbours (pairs) for that median, 5 each side
POP_STEP = 0.04             # flag a step in the mean luminance of the upper / lower third above 4 %
POP_FLOOR = 1.0 / 255       # ...and above one 8-bit code (near-black thirds)
RELOAD_EVERY = 48           # render_film reloads the scene every 48 frames from the shot's first frame


def _small_luma(path):
    a = oiio.ImageBuf(path).get_pixels(oiio.FLOAT)[..., :3] @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    h, w = (a.shape[0] // POP_DOWN) * POP_DOWN, (a.shape[1] // POP_DOWN) * POP_DOWN
    return a[:h, :w].reshape(h // POP_DOWN, POP_DOWN, w // POP_DOWN, POP_DOWN).mean((1, 3))


def pop_scan(shots, graded, review_dir, cache_path):
    """Frame-to-frame pop detector on the graded frames of every shot (handles included).
    Writes <review>/pop_scan.txt and <review>/pops/<shot>_<a>_<b>.jpg; returns the flagged pairs."""
    t0 = time.time()
    try:
        cache = json.load(open(cache_path))
    except (OSError, ValueError):
        cache = {}
    newc, small = {}, {}

    def key(p):
        return "%s@%d" % (os.path.basename(p), int(os.path.getmtime(p)))

    def lum(p):
        if p not in small:
            small[p] = _small_luma(p)
        return small[p]

    def thirds(p):
        k = key(p)
        if k not in cache:
            a = lum(p)
            n = a.shape[0] // 3
            cache[k] = [float(a[:n].mean()), float(a[-n:].mean())]
        newc[k] = cache[k]
        return cache[k]

    flagged, reloads, lines = [], [], []
    for s in shots:
        g = graded.get(s["name"], {})
        fr = sorted(g)
        pairs = [(a, b) for a, b in zip(fr, fr[1:]) if b == a + 1]
        if not pairs:
            continue
        d = []
        for a, b in pairs:
            k = key(g[a]) + "|" + key(g[b])
            if k not in cache:
                cache[k] = float(np.abs(lum(g[b]) - lum(g[a])).mean())
            newc[k] = cache[k]
            d.append(cache[k])
        for i, (a, b) in enumerate(pairs):
            nb = [d[j] for j in range(max(0, i - POP_NEIGH // 2), min(len(d), i + POP_NEIGH // 2 + 1))
                  if j != i and abs(pairs[j][0] - a) <= POP_NEIGH]
            med = float(np.median(nb)) if len(nb) >= 4 else None
            ratio = d[i] / med if med and med > 1e-6 else None
            ta, tb = thirds(g[a]), thirds(g[b])
            steps = [(y - x) / max(x, 0.02) for x, y in zip(ta, tb)]                 # signed, for the report
            big = [abs(y - x) > POP_FLOOR and abs(st) > POP_STEP for x, y, st in zip(ta, tb, steps)]
            reload = (b - s["first"]) % RELOAD_EVERY == 0
            why = []
            if ratio is not None and ratio > POP_RATIO:
                why.append("diff %.1fx neighbours" % ratio)
            if big[0]:
                why.append("upper third %+.1f %%" % (100 * steps[0]))
            if big[1]:
                why.append("lower third %+.1f %%" % (100 * steps[1]))
            rec = dict(shot=s["name"], a=a, b=b, d=d[i], ratio=ratio, steps=steps, reload=reload, why=why)
            if reload:
                reloads.append(rec)
            if why:
                flagged.append(rec)
    os.makedirs(review_dir, exist_ok=True)
    pop_dir = os.path.join(review_dir, "pops")
    os.makedirs(pop_dir, exist_ok=True)
    for f in glob.glob(os.path.join(pop_dir, "*.jpg")):
        os.remove(f)

    def fmt(r):
        return "%s %04d|%04d  diff %.4f  ratio %s  upper %+.1f %%  lower %+.1f %%%s%s" % (
            r["shot"], r["a"], r["b"], r["d"], "%.2f" % r["ratio"] if r["ratio"] else "  - ",
            100 * r["steps"][0], 100 * r["steps"][1], "  [RELOAD POINT]" if r["reload"] else "",
            ("  <- " + ", ".join(r["why"])) if r["why"] else "")
    npairs = sum(max(0, len([1 for a in sorted(graded.get(s["name"], {}))
                             if a + 1 in graded.get(s["name"], {})])) for s in shots)
    lines.append("pop scan  %s  %d consecutive pairs; flag: diff (%dx down) > %.1fx median of %d neighbours, "
                 "or upper/lower-third mean step > %.0f %%" % (time.strftime("%Y-%m-%d %H:%M"), npairs, POP_DOWN,
                                                              POP_RATIO, POP_NEIGH, 100 * POP_STEP))
    lines.append("")
    lines.append("FLAGGED (%d):" % len(flagged))
    lines += ["  " + fmt(r) for r in flagged] or ["  none"]
    lines.append("")
    lines.append("RELOAD POINTS (pairs straddling first + k*%d; %d with both frames graded):" % (RELOAD_EVERY, len(reloads)))
    lines += ["  " + fmt(r) for r in reloads] or ["  none yet"]
    with open(os.path.join(review_dir, "pop_scan.txt"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    for r in flagged:
        g = graded[r["shot"]]
        A = oiio.ImageBuf(g[r["a"]]).get_pixels(oiio.UINT8)[..., :3]
        B = oiio.ImageBuf(g[r["b"]]).get_pixels(oiio.UINT8)[..., :3]
        D = np.clip(np.abs(A.astype(np.int16) - B.astype(np.int16)) * 4, 0, 255).astype(np.uint8)
        tiles = [resize(x, 640, 360)[..., :3] for x in (A, B, D)]
        img = np.full((360 + 34, 3 * 640 + 16, 3), 22, np.uint8)
        for i, t in enumerate(tiles):
            img[34:, 4 + i * 646:4 + i * 646 + 640] = t
        draw_text(img, 6, 8, "%s %04d | %04d   %s%s   (right: difference x4)" % (
            r["shot"], r["a"], r["b"], ", ".join(r["why"]), "   RELOAD POINT" if r["reload"] else ""), 2)
        write_jpg(img, os.path.join(pop_dir, "%s_%04d_%04d.jpg" % (r["shot"], r["a"], r["b"])), 88)
    json.dump(newc, open(cache_path + ".tmp", "w"))
    os.replace(cache_path + ".tmp", cache_path)
    log("pop scan: %d pairs, %d flagged, %d reload-point pairs (%.0f s) -> %s" % (
        npairs, len(flagged), len(reloads), time.time() - t0, os.path.join(review_dir, "pop_scan.txt")))
    for r in flagged:
        log("  POP? " + fmt(r))
    return flagged


# ---------------------------------------------------------------------------- main
# ---------------------------------------------------------------------------- build-up film (shared)
class FrameSource:
    """Minimal cut-like object for pipe_encode: W, H, total, frames()."""

    def __init__(self, W, H, total, make, threads=4):
        self.W, self.H, self.total, self.make, self.threads = W, H, total, make, threads

    def frames(self):
        with cf.ThreadPoolExecutor(self.threads) as ex:
            for img in ex.map(self.make, range(1, self.total + 1)):
                yield img


def run_reduce(blender, args, log_path):
    env = dict(os.environ)
    env.pop("KEYS_SLOT_HELD", None)
    cmd = [blender, "-b", "--factory-startup", "--python", os.path.join(SCRIPTS, "film_buildup_reduce.py"), "--"] + args
    with open(log_path, "w") as lf:
        rc = subprocess.call(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env)
    evs = [json.loads(l) for l in open(log_path) if l.startswith("{")]
    errs = [e for e in evs if e.get("event") == "error"]
    if rc or errs or not any(e.get("event") in ("done", "still") for e in evs):
        raise RuntimeError("reduce failed (rc %s, %d errors), see %s" % (rc, len(errs), log_path))
    return evs


def load_rgb(path, W=None, H=None):
    b = oiio.ImageBuf(path)
    s = b.spec()
    if W and (s.width, s.height) != (W, H):
        b = oiio.ImageBufAlgo.resize(b, roi=oiio.ROI(0, W, 0, H, 0, 1, 0, 3))
    return b.get_pixels(oiio.UINT8)[..., :3]


import film_buildup_plan as _bplan    # noqa: E402  (pure Python; one table for the cut and the reducer)
CLAY_SKY = _bplan.CLAY_SKY  # = film.CLAY_SKY (norm units): the pale build-up canvas
# shot -> norm grey behind stages 3-6; default CLAY_SKY (day shots S01-S05 stay pale: coordinator 2026-12-02).
# Stages 1-2 are always the pale canvas. The table lives in film_buildup_plan (the reducer scales the
# stage 3-4 water clay to it).
BACKDROP_LIT = _bplan.BACKDROP_LIT


def buildup_backdrop(stage, exposure, shot=None):
    """Scene-linear grey composited behind reduced stage k (1-6) at cut time (the reducer bakes no
    backdrop: premultiplied RGBA, alpha = coverage). Stages 1-2: the pale clay canvas; 3-6: the shot's lit
    level (BACKDROP_LIT, default the same pale canvas). Norm units * 2^-exposure, like the stage images."""
    level = CLAY_SKY if stage <= 2 else BACKDROP_LIT.get(shot, CLAY_SKY)
    return level * 2.0 ** (-exposure)


def buildup_static(a):
    """--buildup-static EXR: 5 s static fake shot of one still EXR (all passes) through the eight stages,
    with wipes and labels -> <review>/buildup_test_static.mp4 + a mid-wipe jpg. Stage 1 is the still's clay
    (static: no construction), 2-6 its passes (reduced as for the film), 7 its Combined with the plain view
    transform, 8 the still's film grade with per-frame grain."""
    import film_buildup_plan as bplan
    import film_buildup_comp as comp
    exr = rel(a.buildup_static)
    review = rel(a.review)
    base = os.path.splitext(os.path.basename(exr))[0]
    work = os.path.join(rel("renders/film/buildup_graded"), "_static_" + base)
    os.makedirs(work, exist_ok=True)
    blender = blender_bin(a.blender)
    hdr = exr_header(exr)
    time_ = hdr["meta"].get("time", "day")
    expo = float(hdr["meta"].get("exposure", 0.0))
    n = int(round(a.static_seconds * FPS))
    sch = bplan.shot_schedule("TEST", 1, n)
    info = {f: bplan.frame_info(f, [sch]) for f in range(1, n + 1)}
    log("static build-up test: %s (%s, exposure %+.2f), %d frames, stage starts %s, final hold %d f"
        % (base, time_, expo, n, sch["boundaries"], sch["hold"]))
    t0 = time.time()
    run_reduce(blender, ["--still", exr, "--out", work], os.path.join(work, "film_reduce.log"))
    log("reduced stages 1-6 in %.1f s" % (time.time() - t0))
    W, H = 1920, 1080
    gp = dict(shot="TEST", time=time_, exposure=expo, overrides={}, width=hdr["width"], height=hdr["height"],
              blur=False, format="png")
    todo = []
    for k in range(1, 7):
        todo.append((dict(gp, plain=True, group="plain_s%d" % k, backdrop=buildup_backdrop(k, expo, a.backdrop_shot)),
                     k, os.path.join(work, "%s_s%d.exr" % (base, k)),
                     os.path.join(work, "stage%d.png" % k)))
    todo.append((dict(gp, plain=True, group="plain_s7"), 7, exr, os.path.join(work, "stage7.png")))
    finals = [f for f in range(1, n + 1) if 8 in info[f]["stages_needed"]]
    for f in finals:
        todo.append((dict(gp, group="final"), f, exr, os.path.join(work, "final_%04d.png" % f)))
    t0 = time.time()
    run_workers(todo, a.jobs, work, blender)
    log("graded %d images in %.1f s" % (len(todo), time.time() - t0))
    stage = {k: load_rgb(os.path.join(work, "stage%d.png" % k), W, H) for k in range(1, 8)}
    # construction second line: S04's real film_assemble timeline mapped onto the test frames
    subs, sub_texts = comp.construction_labels("TEST", sch["f0"], sch["f1"], timeline_shot="S04")
    ov = comp.Overlay(W, H, sub_texts=sub_texts)
    log("label font: %s; construction labels %s" % (ov.font, sorted(set(subs.values()), key=sub_texts.index)))

    def img(k, f):
        return load_rgb(os.path.join(work, "final_%04d.png" % f), W, H) if k == 8 else stage[k]

    def make(f):
        i = info[f]
        b = img(i["b"], f) if i["b"] else None
        return comp.compose(img(i["a"], f), b, i, ov, 1.0, sub_text=subs.get(f) if i["b"] is None else None,
                            dither_seed=f if b is not None else None)

    os.makedirs(review, exist_ok=True)
    out = os.path.join(review, "buildup_test_static.mp4")
    src = FrameSource(W, H, n, make)
    nfr, dt = encode_master(src, out, a.crf, None)
    log("static test %d frames -> %s (%.1f MB, %.0f s)" % (nfr, out, os.path.getsize(out) / 1e6, dt))
    # mid-wipe stills: the 4->5 wipe (bounce -> reflections) at p ~ 0.5, plus every wipe's midpoint
    mids = [w0 + bplan.WIPE // 2 for (w0, w1) in sch["wipes"]]
    for k, f in enumerate(mids):
        p = os.path.join(review, "buildup_test_static_wipe%d%d.jpg" % (k + 1, k + 2))
        write_jpg(make(f), p)
    log("mid-wipe frames %s -> %s/buildup_test_static_wipe*.jpg" % (mids, review))
    fc = (sch["f0"] + sch["f1"]) // 2
    write_jpg(make(fc), os.path.join(review, "buildup_test_static_construction.jpg"))
    log("construction frame %d (%s) -> buildup_test_static_construction.jpg" % (fc, subs.get(fc)))
    return 0


BUILDUP_MASTER = "little_heron_key_buildup.mp4"
BUILDUP_WEB = "buildup.mp4"
BUILDUP_POSTER = "buildup_poster.jpg"


def buildup(a):
    """--buildup: the build-up film (1440 frames, same shots / moves / lengths as the film).
    Per frame (film_buildup_plan.frame_info): stage a under, stage b wiping in from the bottom.
      stages 1-6: reduced stage EXRs <buildup-exr>/<S>_<FFFF>_s<k>.exr (premultiplied RGBA), graded here
                  with the plain view transform over the backdrop grey (buildup_backdrop) ->
                  renders/film/buildup_graded/<S>/s<k>_<FFFF>.png (resumable: mtime + look hash)
      stage 7:    main EXR Combined, plain view transform -> renders/film/buildup_graded/<S>/s7_<FFFF>.png
      stage 8:    the main film's graded frame renders/film/graded/<S>_<FFFF>.png, as is (run the main cut
                  first; frames graded with another look are reported)
    A missing image holds the nearest earlier image of the same shot and stage (else the nearest later
    one); a stage with nothing at all shows the shot's slate. Hard cuts, fade in 12 / out 36, silent.
    Outputs: <out>/little_heron_key_buildup.mp4 (master), <out>/buildup.mp4 (web, <= --web-mb),
    <out>/buildup_poster.jpg (mid-wipe), <review>/buildup_sheet.jpg (one shot at its eight stages),
    <review>/buildup_pop_scan.txt (pairs inside one stage hold only: wipes, label switches, cuts and fades
    are the intended changes and are not scanned)."""
    import film_buildup_plan as bplan
    import film_buildup_comp as comp
    T0 = time.time()
    shots = load_shots()
    sched = bplan.schedule()
    byname = {s["name"]: s for s in shots}
    exr_dir, out_dir, graded_dir, review_dir = rel(a.exr), rel(a.out), rel(a.graded), rel(a.review)
    red_dir = rel(a.buildup_exr)
    bg_dir = rel("renders/film/buildup_graded")
    os.makedirs(bg_dir, exist_ok=True)
    found = scan_exrs(exr_dir, shots)
    extra = parse_sets(a.set)
    W, H = 1920, 1080
    infos = {f: bplan.frame_info(f, sched) for f in range(1, bplan.FILM_FRAMES + 1)}
    need = collections.defaultdict(set)              # (shot, stage) -> frames
    for f, i in infos.items():
        for k in i["stages_needed"]:
            need[(i["shot"], k)].add(f)
    state_path = os.path.join(bg_dir, "_state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}
    main_state = {}
    try:
        main_state = json.load(open(os.path.join(graded_dir, "_state.json")))
    except (OSError, ValueError):
        pass
    todo, params_of, avail, stale8 = [], {}, collections.defaultdict(dict), 0
    for s in shots:
        name = s["name"]
        files = found.get(name, {})
        if not files:
            log("buildup: %s has no main EXRs: stages 7-8 and the grade exposure are missing (slates)" % name)
            continue
        params, usable = shot_params(s, files, "off", extra)
        params_of[name] = params
        os.makedirs(os.path.join(bg_dir, name), exist_ok=True)
        main_hash = look_hash(dict(shot_params(s, files, a.blur, extra)[0], format="png"), "png")
        for k in range(1, 9):
            for f in sorted(need.get((name, k), ())):
                if k == 8:
                    p = os.path.join(graded_dir, "%s_%04d.png" % (name, f))
                    if os.path.exists(p):
                        avail[(name, 8)][f] = p
                        if main_state.get(os.path.basename(p)) != main_hash:
                            stale8 += 1
                    continue
                src = usable.get(f) if k == 7 else os.path.join(red_dir, "%s_%04d_s%d.exr" % (name, f, k))
                if not src or not os.path.exists(src):
                    continue
                out = os.path.join(bg_dir, name, "s%d_%04d.png" % (k, f))
                bd = buildup_backdrop(k, params["exposure"], name) if k <= 6 else None
                gp = dict(params, plain=True, group="%s_s%d" % (name, k), format="png", backdrop=bd, blur=False)
                hsh = look_hash(dict(gp, stage=k), "png")
                if (os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(src)
                        and state.get("%s/%s" % (name, os.path.basename(out))) == hsh and not a.force):
                    avail[(name, k)][f] = out
                    continue
                todo.append((gp, f, src, out, hsh))
    log("buildup: %d stage images to grade (stages 1-7), %d up to date" % (
        len(todo), sum(len(v) for (n, k), v in avail.items() if k <= 7)))
    if todo and not a.no_grade:
        done, nerr = run_workers([(gp, f, src, out) for gp, f, src, out, _h in todo], a.jobs, bg_dir,
                                 blender_bin(a.blender))
        for gp, f, src, out, hsh in todo:
            if (gp["shot"], f) in done and os.path.exists(out):
                state["%s/%s" % (gp["shot"], os.path.basename(out))] = hsh
                k = int(gp["group"].rsplit("_s", 1)[1])
                avail[(gp["shot"], k)][f] = out
        json.dump(state, open(state_path + ".tmp", "w"), indent=0, sort_keys=True)
        os.replace(state_path + ".tmp", state_path)
        if nerr:
            log("WARNING: %d stage images failed to grade (see %s)" % (nerr, os.path.join(bg_dir, "_logs")))
    if stale8:
        log("WARNING: %d stage-8 frames in %s were graded with another look than the current one: "
            "run the main cut first so stage 8 is the film" % (stale8, graded_dir))

    # ---- resolve every (shot, stage, frame); missing -> hold nearest earlier (else later), else slate
    slates = {}

    def slate(name):
        if name not in slates:
            slates[name] = Cut(shots, {}, (W, H)).slate(name)
        return slates[name]

    miss = collections.Counter()
    nslate = collections.Counter()

    def resolve(name, k, f):
        g = avail.get((name, k), {})
        if f in g:
            return g[f], True
        if g:
            earlier = [x for x in g if x < f]
            return g[max(earlier) if earlier else min(g)], False
        return None, False

    for (name, k), frs in need.items():
        for f in frs:
            p, ok = resolve(name, k, f)
            if not ok:
                miss[(name, k)] += 1
            if p is None:
                nslate[(name, k)] += 1
    n_need = sum(len(v) for v in need.values())
    n_miss = sum(miss.values())
    log("buildup: %d stage images needed, %d present, %d missing (held or slate)%s" % (
        n_need, n_need - n_miss, n_miss, "" if not n_miss else ": " + ", ".join(
            "%s s%d %d%s" % (n, k, v, " SLATE" if nslate[(n, k)] else "") for (n, k), v in sorted(miss.items()))))

    cache = collections.OrderedDict()
    lock = threading.Lock()

    def img(name, k, f):
        p, _ok = resolve(name, k, f)
        if p is None:
            return slate(name)
        with lock:
            if p in cache:
                cache.move_to_end(p)
                return cache[p]
        x = np.ascontiguousarray(load_rgb(p, W, H))
        with lock:
            cache[p] = x
            while len(cache) > 24:
                cache.popitem(last=False)
        return x

    subs, sub_texts = {}, set()
    for s in sched:
        lab, texts = comp.construction_labels(s["name"], s["f0"], s["f1"])
        subs.update(lab)
        sub_texts.update(texts)
    ov = comp.Overlay(W, H, sub_texts=sorted(sub_texts))
    log("buildup: label font %s, %d construction label texts" % (ov.font, len(sub_texts)))
    total = bplan.FILM_FRAMES

    def gain_of(f):
        g = 1.0
        if f <= FADE_IN:
            g = (f - 1) / FADE_IN
        if f > total - FADE_OUT:
            g = min(g, (total - f) / FADE_OUT)
        return g

    small = {}

    def make(f):
        i = infos[f]
        name = i["shot"]
        A = img(name, i["a"], f)
        B = img(name, i["b"], f) if i["b"] else None
        g = gain_of(f)
        out = comp.compose(A, B, i, ov, g, sub_text=subs.get(f) if i["b"] is None else None,
                           dither_seed=f if (B is not None or g < 1.0) else None)
        y = out.astype(np.float32) @ np.array([0.2126, 0.7152, 0.0722], np.float32) / 255.0
        hh, ww = (H // POP_DOWN) * POP_DOWN, (W // POP_DOWN) * POP_DOWN
        small[f] = y[:hh, :ww].reshape(hh // POP_DOWN, POP_DOWN, ww // POP_DOWN, POP_DOWN).mean((1, 3))
        return out

    src = FrameSource(W, H, total, make)
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(review_dir, exist_ok=True)
    if a.no_encode:
        for _img in src.frames():          # composed (threads) for the pop scan only
            pass
    else:
        m = os.path.join(out_dir, BUILDUP_MASTER)
        n, dt = encode_master(src, m, a.crf, None)
        log("buildup master %d frames -> %s (%.1f MB, %.0f s)" % (n, m, os.path.getsize(m) / 1e6, dt))
        w = os.path.join(out_dir, BUILDUP_WEB)
        size, vk, dt = encode_web(m, w, a.web_mb, a.web_res, False)
        log("buildup web -> %s (%.2f MB, %d kbit/s, %.0f s)" % (w, size / 1e6, vk, dt))
    # poster: a mid-wipe frame (--buildup-poster SHOT:K = the K -> K+1 wipe of SHOT, at its middle)
    pname, _, pk = a.buildup_poster.partition(":")
    ps = next(s for s in sched if s["name"] == pname)
    w0, w1 = ps["wipes"][int(pk or 4) - 1]
    pf = w0 + bplan.WIPE // 2
    write_jpg(make(pf), os.path.join(out_dir, BUILDUP_POSTER), 92)
    log("buildup poster: %s frame %d (%s) -> %s" % (pname, pf, "wipe %s->%d" % (pk, int(pk or 4) + 1),
                                                    os.path.join(out_dir, BUILDUP_POSTER)))
    # sheet: one shot at its eight stages (middle of each clean hold), 4 x 2
    ss = next(s for s in sched if s["name"] == a.sheet_shot)
    tw, th, pad, lab = 480, 270, 8, 26
    sheet = np.full((40 + 2 * (th + lab + pad) + pad, 4 * tw + 5 * pad, 3), 22, np.uint8)
    draw_text(sheet, pad, 12, "LITTLE HERON KEY - BUILD-UP, %s AT ITS EIGHT STAGES" % a.sheet_shot, 2)
    for k in range(8):
        c0, c1 = ss["clean"][k]
        f = (c0 + c1) // 2
        r, c = divmod(k, 4)
        x, y = pad + c * (tw + pad), 40 + r * (th + lab + pad)
        sheet[y:y + th, x:x + tw] = resize(make(f), tw, th)[..., :3]
        draw_text(sheet, x + 2, y + th + 6, "%d/8  F%04d" % (k + 1, f), 2)
    write_jpg(sheet, os.path.join(review_dir, "buildup_sheet.jpg"), 90)
    # pop scan inside stage holds (no wipe, same stage both frames, same shot, no fade)
    flagged, npairs, lines = [], 0, []
    for s in sched:
        fr = [f for f in range(s["first"], s["last"] + 1) if f in small]
        pairs = [(x, x + 1) for x in fr[:-1]
                 if infos[x]["b"] is None and infos[x + 1]["b"] is None and infos[x]["a"] == infos[x + 1]["a"]
                 and gain_of(x) == 1.0 and gain_of(x + 1) == 1.0 and subs.get(x) == subs.get(x + 1)]
        d = [float(np.abs(small[y] - small[x]).mean()) for x, y in pairs]
        npairs += len(pairs)
        for j, (x, y) in enumerate(pairs):
            nb = [d[q] for q in range(max(0, j - POP_NEIGH // 2), min(len(d), j + POP_NEIGH // 2 + 1))
                  if q != j and abs(pairs[q][0] - x) <= POP_NEIGH]
            med = float(np.median(nb)) if len(nb) >= 4 else None
            ratio = d[j] / med if med and med > 1e-6 else None
            nthird = small[x].shape[0] // 3
            ta = [small[x][:nthird].mean(), small[x][-nthird:].mean()]
            tb = [small[y][:nthird].mean(), small[y][-nthird:].mean()]
            steps = [(v - u) / max(u, 0.02) for u, v in zip(ta, tb)]
            why = []
            if ratio is not None and ratio > POP_RATIO:
                why.append("diff %.1fx neighbours" % ratio)
            for nm, u, v, st in zip(("upper", "lower"), ta, tb, steps):
                if abs(v - u) > POP_FLOOR and abs(st) > POP_STEP:
                    why.append("%s third %+.1f %%" % (nm, 100 * st))
            if why:
                flagged.append("%s %04d|%04d  stage %d  %s" % (s["name"], x, y, infos[x]["a"], ", ".join(why)))
    lines = ["build-up pop scan  %s  %d pairs inside stage holds (wipes, label switches, cuts, fades excluded)"
             % (time.strftime("%Y-%m-%d %H:%M"), npairs), "", "FLAGGED (%d):" % len(flagged)]
    lines += ["  " + x for x in flagged] or ["  none"]
    open(os.path.join(review_dir, "buildup_pop_scan.txt"), "w").write("\n".join(lines) + "\n")
    log("buildup pop scan: %d pairs, %d flagged -> %s" % (npairs, len(flagged),
                                                           os.path.join(review_dir, "buildup_pop_scan.txt")))
    for x in flagged:
        log("  POP? " + x)
    log("buildup done in %.0f s" % (time.time() - T0))
    return 0


def buildup_construction(a):
    """--buildup-construction: review of the construction phase only. Grades the stage-1 (clay) images
    of every shot's construction window f0 .. f1-1 exactly as --buildup does (same files, same hash, so the
    full cut reuses them), composes them with the label and the group sub-label (no fades), and writes
      <review>/buildup_construction.mp4      all construction windows back to back, 24 fps, 1080p
      <review>/buildup_construction_<S>.jpg  12 frames across each shot's window
      <construction-frames>/<S>_<FFFF>.jpg   every composed frame (for frame-by-frame review)"""
    import film_buildup_plan as bplan
    import film_buildup_comp as comp
    T0 = time.time()
    shots = load_shots()
    sched = bplan.schedule()
    exr_dir, review_dir = rel(a.exr), rel(a.review)
    red_dir = rel(a.buildup_exr)
    bg_dir = rel("renders/film/buildup_graded")
    found = scan_exrs(exr_dir, shots)
    extra = parse_sets(a.set)
    W, H = 1920, 1080
    state_path = os.path.join(bg_dir, "_state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}
    todo, avail, order = [], {}, []
    for s, sc in zip(shots, sched):
        name = s["name"]
        params, _u = shot_params(s, found[name], "off", extra)
        os.makedirs(os.path.join(bg_dir, name), exist_ok=True)
        bd = buildup_backdrop(1, params["exposure"], name)
        gp = dict(params, plain=True, group="%s_s1" % name, format="png", backdrop=bd, blur=False)
        hsh = look_hash(dict(gp, stage=1), "png")
        for f in range(sc["f0"], sc["f1"]):
            order.append((name, f))
            src = os.path.join(red_dir, "%s_%04d_s1.exr" % (name, f))
            out = os.path.join(bg_dir, name, "s1_%04d.png" % f)
            if not os.path.exists(src):
                continue
            if (os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(src)
                    and state.get("%s/%s" % (name, os.path.basename(out))) == hsh and not a.force):
                avail[(name, f)] = out
                continue
            todo.append((gp, f, src, out, hsh))
    log("construction: %d frames in the windows, %d to grade, %d up to date, %d without a stage-1 file" % (
        len(order), len(todo), len(avail), len(order) - len(todo) - len(avail)))
    if todo:
        done, nerr = run_workers([(gp, f, src, out) for gp, f, src, out, _h in todo], a.jobs, bg_dir,
                                 blender_bin(a.blender))
        for gp, f, src, out, hsh in todo:
            if (gp["shot"], f) in done and os.path.exists(out):
                state["%s/%s" % (gp["shot"], os.path.basename(out))] = hsh
                avail[(gp["shot"], f)] = out
        json.dump(state, open(state_path + ".tmp", "w"), indent=0, sort_keys=True)
        os.replace(state_path + ".tmp", state_path)
        if nerr:
            log("WARNING: %d frames failed to grade" % nerr)
    subs, texts = {}, set()
    for sc in sched:
        lab, tx = comp.construction_labels(sc["name"], sc["f0"], sc["f1"])
        subs.update(lab)
        texts.update(tx)
    ov = comp.Overlay(W, H, sub_texts=sorted(texts))
    infos = {}
    frames_dir = rel(a.construction_frames)
    os.makedirs(frames_dir, exist_ok=True)
    slate_cut = Cut(shots, {}, (W, H))

    def make(i):
        name, f = order[i - 1]
        p = avail.get((name, f))
        base = load_rgb(p, W, H) if p else slate_cut.slate(name)
        info = infos.setdefault(f, bplan.frame_info(f, sched))
        img = comp.compose(np.ascontiguousarray(base), None, info, ov, 1.0, sub_text=subs.get(f))
        write_jpg(img, os.path.join(frames_dir, "%s_%04d.jpg" % (name, f)), 90)
        return img

    src = FrameSource(W, H, len(order), make)
    os.makedirs(review_dir, exist_ok=True)
    out = os.path.join(review_dir, "buildup_construction.mp4")
    args = ["-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p",
            "-g", "48", "-r", str(FPS)]
    n, dt = pipe_encode(src, out, rgb_to_709(), args, None)
    log("construction preview %d frames -> %s (%.1f MB, %.0f s)" % (n, out, os.path.getsize(out) / 1e6, dt))
    tw, th, pad, lab = 480, 270, 8, 26
    for sc in sched:
        name = sc["name"]
        fr = list(range(sc["f0"], sc["f1"]))
        pick = [fr[int(round(k * (len(fr) - 1) / 11))] for k in range(12)]
        sheet = np.full((40 + 3 * (th + lab + pad) + pad, 4 * tw + 5 * pad, 3), 22, np.uint8)
        draw_text(sheet, pad, 12, "LITTLE HERON KEY - BUILD-UP CONSTRUCTION %s  F%04d-%04d" % (name, fr[0], fr[-1]), 2)
        for k, f in enumerate(pick):
            r, c = divmod(k, 4)
            x, y = pad + c * (tw + pad), 40 + r * (th + lab + pad)
            img = load_rgb(os.path.join(frames_dir, "%s_%04d.jpg" % (name, f)), W, H)
            sheet[y:y + th, x:x + tw] = resize(img, tw, th)[..., :3]
            draw_text(sheet, x + 2, y + th + 6, "F%04d  %s" % (f, subs.get(f, "")), 2)
        write_jpg(sheet, os.path.join(review_dir, "buildup_construction_%s.jpg" % name), 90)
    log("construction sheets -> %s/buildup_construction_S*.jpg; done in %.0f s" % (review_dir, time.time() - T0))
    return 0



def parse_args(argv):
    ap = argparse.ArgumentParser(prog="film_cut", description=__doc__.split("\n\n")[0])
    ap.add_argument("--exr", default="renders/film/exr")
    ap.add_argument("--out", default="renders/final")
    ap.add_argument("--graded", default="renders/film/graded")
    ap.add_argument("--review", default="renders/film/review")
    ap.add_argument("--shots", default="all", help="grade only these shots (the cut always shows all)")
    ap.add_argument("--preview", action="store_true", help="only the 960x540 review cut (+ sheet)")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--no-grade", action="store_true")
    ap.add_argument("--no-encode", action="store_true")
    ap.add_argument("--force", action="store_true", help="regrade even up-to-date frames")
    ap.add_argument("--blur", choices=("auto", "on", "off"), default="auto")
    ap.add_argument("--format", choices=("png", "jpg"), default="png")
    ap.add_argument("--crf", type=int, default=15)
    ap.add_argument("--web-mb", type=float, default=15.0)
    ap.add_argument("--web-res", default=DEFAULT_WEB_RES)
    ap.add_argument("--poster", default=DEFAULT_POSTER)
    ap.add_argument("--backdrop-shot", default=None, help="--buildup-static: use this shot's lit backdrop level")
    ap.add_argument("--set", action="append", default=[], help="extra look override key=value (all shots)")
    ap.add_argument("--blender")
    ap.add_argument("--audio", help="audio file (default: renders/film/audio.* if it exists; 'none' = silent)")
    ap.add_argument("--buildup-static", metavar="EXR", help="build-up test: static fake shot of one still EXR")
    ap.add_argument("--static-seconds", type=float, default=5.0)
    ap.add_argument("--buildup", action="store_true", help="the build-up film (see buildup())")
    ap.add_argument("--buildup-exr", default="renders/film/buildup_exr", help="reduced stage EXRs (host reducer)")
    ap.add_argument("--buildup-poster", default="S10:4", help="SHOT:K poster = middle of the K->K+1 wipe")
    ap.add_argument("--sheet-shot", default="S10", help="build-up sheet: this shot at its eight stages")
    ap.add_argument("--buildup-construction", action="store_true", help="construction-phase review only")
    ap.add_argument("--construction-frames", default="renders/film/buildup_graded/_construction_frames")
    return ap.parse_args(argv)


def parse_sets(items):
    out = {}
    for it in items:
        k, v = it.split("=", 1)
        v = v.strip()
        if "," in v:
            out[k] = [float(c) for c in v.split(",")]
        elif v.lower() in ("true", "false", "on", "off"):
            out[k] = v.lower() in ("true", "on")
        else:
            try:
                out[k] = float(v)
            except ValueError:
                out[k] = v
    return out


def main(argv):
    a = parse_args(argv)
    if a.buildup_static:
        return buildup_static(a)
    if a.buildup:
        return buildup(a)
    if a.buildup_construction:
        return buildup_construction(a)
    T0 = time.time()
    shots = load_shots()
    exr_dir, out_dir, graded_dir, review_dir = rel(a.exr), rel(a.out), rel(a.graded), rel(a.review)
    os.makedirs(graded_dir, exist_ok=True)
    for f in glob.glob(os.path.join(graded_dir, ".tmp_*")):
        os.remove(f)
    names = [s["name"] for s in shots] if a.shots == "all" else a.shots.split(",")
    unknown = set(names) - {s["name"] for s in shots}
    if unknown:
        raise SystemExit("unknown shots %s" % sorted(unknown))
    found = scan_exrs(exr_dir, shots)
    log("%d EXRs in %s (%s)" % (sum(len(v) for v in found.values()), exr_dir,
                                ", ".join("%s:%d" % (k, len(v)) for k, v in sorted(found.items())) or "none"))
    extra = parse_sets(a.set)
    ext = "." + a.format
    state_path = os.path.join(graded_dir, "_state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}

    # ---- grade
    params_of, todo, stale = {}, [], 0
    for s in shots:
        files = found.get(s["name"], {})
        if not files:
            continue
        params, usable = shot_params(s, files, a.blur, extra)
        if params is None:
            continue
        found[s["name"]] = usable
        params["format"] = a.format
        hsh = look_hash(params, a.format)
        params_of[s["name"]] = (params, hsh)
        for f, exr in sorted(usable.items()):
            out = os.path.join(graded_dir, "%s_%04d%s" % (s["name"], f, ext))
            ok = (os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(exr)
                  and state.get(os.path.basename(out)) == hsh)
            if ok and not a.force:
                continue
            if s["name"] in names and not a.no_grade:
                todo.append((params, f, exr, out))
            else:
                stale += 1
    for name, (p, _h) in params_of.items():
        if name in names:
            log("%s: %s exposure %+.3f overrides %s blur %s %dx%d" % (name, p["time"], p["exposure"],
                                                                    p["overrides"] or "-", p["blur"], p["width"],
                                                                    p["height"]))
    if todo:
        log("grading %d frames with %d Blender workers ..." % (len(todo), a.jobs))
        done, nerr = run_workers(todo, a.jobs, graded_dir, blender_bin(a.blender))
        for params, f, exr, out in todo:
            if (params["shot"], f) in done:
                state[os.path.basename(out)] = params_of[params["shot"]][1]
        json.dump(state, open(state_path + ".tmp", "w"), indent=0, sort_keys=True)
        os.replace(state_path + ".tmp", state_path)
        if nerr:
            log("WARNING: %d frames failed to grade (see %s)" % (nerr, os.path.join(graded_dir, "_logs")))
    else:
        log("grade: nothing to do")
    if stale:
        log("note: %d graded frames are older than their EXR or than the look (not regraded: --shots/--no-grade)"
            % stale)

    # ---- cut
    graded = {}
    for s in shots:
        g = {}
        for f in found.get(s["name"], {}):
            p = os.path.join(graded_dir, "%s_%04d%s" % (s["name"], f, ext))
            if os.path.exists(p):
                g[f] = p
        graded[s["name"]] = g
    size = next(((p["width"], p["height"]) for p, _h in params_of.values()), (1920, 1080))
    cut = Cut(shots, graded, size)
    miss, slate = cut.stats()
    n_miss = sum(miss.values())
    log("cut: %d frames, %d graded, %d missing (held or slate)%s" % (
        cut.total, cut.total - n_miss, n_miss,
        "" if not n_miss else ": " + ", ".join("%s %d%s" % (k, v, " slate" if slate[k] else "")
                                               for k, v in sorted(miss.items()))))
    hd = cut.handles()
    nh = sum(1 for h in hd if h[2])
    log("dissolve handles: %d/%d graded%s" % (nh, len(hd), "" if nh == len(hd) else
        " (missing handles hold the nearest frame: a short stall in the dissolve; render them with "
        "render_film: %s)" % ", ".join(sorted({"%s %d-%d" % (n, min(f for m, f, _p in hd if m == n),
                                                          max(f for m, f, _p in hd if m == n))
                                               for n, _f, _p in hd}))))
    sheet = contact_sheet(cut, os.path.join(review_dir, "film_sheet.jpg"),
                          "LITTLE HERON KEY - GRADED, ONE FRAME PER SHOT (MIDPOINT)   %d/%d FRAMES GRADED"
                          % (cut.total - n_miss, cut.total))
    log("sheet ->", sheet)
    if a.no_encode:
        pop_scan(shots, graded, review_dir, os.path.join(graded_dir, "_popscan_cache.json"))
        log("done in %.0f s (no encode)" % (time.time() - T0))
        return 0

    # ---- encode
    audio = None if a.audio == "none" else (rel(a.audio) if a.audio else find_audio())
    if audio:
        log("audio:", audio)
    if a.preview:
        p = os.path.join(review_dir, "preview.mp4")
        n, dt = encode_preview(cut, p, audio)
        log("preview %d frames -> %s (%.1f MB, %.0f s)" % (n, p, os.path.getsize(p) / 1e6, dt))
    else:
        os.makedirs(out_dir, exist_ok=True)
        m = os.path.join(out_dir, MASTER)
        n, dt = encode_master(cut, m, a.crf, audio)
        log("master %d frames -> %s (%.1f MB, %.0f s)" % (n, m, os.path.getsize(m) / 1e6, dt))
        w = os.path.join(out_dir, WEB)
        size_b, vk, dt = encode_web(m, w, a.web_mb, a.web_res, bool(audio))
        log("web -> %s (%.2f MB, %s, %d kbit/s video, %.0f s)" % (w, size_b / 1e6, a.web_res, vk, dt))
        f, src = poster(cut, a.poster, os.path.join(out_dir, POSTER))
        log("poster frame %d (%s) -> %s" % (f, "graded" if src[2] else src[0], os.path.join(out_dir, POSTER)))
    pop_scan(shots, graded, review_dir, os.path.join(graded_dir, "_popscan_cache.json"))
    log("done in %.0f s" % (time.time() - T0))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
