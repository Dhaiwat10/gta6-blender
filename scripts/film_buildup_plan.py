"""Little Heron Key - schedule of the "build-up" film (pure Python, no bpy, no numpy; runs anywhere).

Same 11 shots, camera moves, order and lengths as the main film (scripts/film_shots.py, read with ast).
Each shot is built from the ground up over its own screen time through eight stages:

    1 Geometry  2 Base colour  3 Direct light and shadows  4 Bounce light
    5 Reflections  6 Water  7 Sky and haze  8 Final film

Stage 1 is the CONSTRUCTION phase: the scene assembling itself in clay (scripts/film_assemble.py,
install(scene, shot, f0, f1)), from bare land and flat water to complete, over the first ~32 % of the
shot; then the seven stage changes follow evenly, 8 % of the shot apart, like a painting being painted.

Stage k -> k+1 is a soft wipe rising from the bottom of the frame, WIPE frames long, centred on the
boundary frame B_k: frames B_k-4 .. B_k+3, progress p = (f - (B_k-4) + 0.5) / WIPE. A shot's first
stage starts on the hard cut. Boundaries default to the fractions FRACTIONS of the shot length; when
the finished image (stage 8, fully revealed) would hold for less than MIN_HOLD frames before the shot
"settles" (its last frame; for the last shot, the midpoint of the 36-frame fade to black), all seven
boundaries are scaled down together until it holds MIN_HOLD frames.

Where each stage image comes from:
    stage 1     construction frames (clay passes only: Normal, Ambient Occlusion, Denoising Depth,
                Denoising Normal), renders/film/assemble_exr/; frames shot first .. end of the 1->2 wipe
                (`--ranges assemble`). The scene is complete from f1 (= first frame of the 1->2 wipe) on.
    stages 2-6  light-pass frames (render_film --passes breakdown), renders/film/passes_exr/; frames
                from the start of the 1->2 wipe to the end of the 6->7 wipe (`--ranges passes`)
    stage 7     the main film's own EXR (denoised Combined), plain view transform at the shot exposure
    stage 8     the main film's graded frame (renders/film/graded), pixel-identical to the main film
Both kinds are reduced by scripts/film_buildup_reduce.py to small EXRs (renders/film/buildup_exr/).

CLI:
    python3 scripts/film_buildup_plan.py              per-shot table + totals
    python3 scripts/film_buildup_plan.py --ranges assemble   "SHOT FIRST LAST": construction (clay) frames
    python3 scripts/film_buildup_plan.py --ranges passes     "SHOT FIRST LAST": light-pass frames (stages 2-6)
    python3 scripts/film_buildup_plan.py --assemble-windows  "SHOT F0 F1": film_assemble install() arguments
    python3 scripts/film_buildup_plan.py --json       the whole schedule as JSON
    python3 scripts/film_buildup_plan.py --frame 400  what film frame 400 shows
"""
import ast
import json
import math
import os
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
FPS = 24
FILM_FRAMES = 1440
FADE_IN = 12
FADE_OUT = 36

STAGES = [  # (key, label, film.STAGES name used by the stills breakdown)
    ("geometry", "Geometry", "01_geometry"),
    ("base", "Base colour", "02_gbuffer_albedo"),
    ("direct", "Direct light and shadows", "03_direct_light_shadows"),
    ("bounce", "Bounce light", "04_plus_diffuse_bounce"),
    ("reflections", "Reflections", "05_plus_reflections"),
    ("water", "Water", "06_plus_water"),
    ("sky", "Sky and haze", "07_plus_sky_fog"),
    ("final", "Final film", "08_final_film"),
]
NSTAGES = len(STAGES)
ASSEMBLE_STAGES = (1,)                # 1-based stage built from the construction (clay) frames
PASS_STAGES = (2, 3, 4, 5, 6)         # 1-based stages built from the light-pass frames
MAIN_LINEAR_STAGE = 7                 # main film EXR Combined, plain view transform
FINAL_STAGE = 8                       # main film graded frame
# start fraction of stages 2..8 within the shot (stage 1, construction, starts at 0)
CONSTRUCTION_END = 0.32
FINAL_START = 0.80
FRACTIONS = tuple(round(CONSTRUCTION_END + k * (FINAL_START - CONSTRUCTION_END) / 6, 4) for k in range(7))
# = (0.32, 0.40, 0.48, 0.56, 0.64, 0.72, 0.80)
WIPE = 8                              # frames per stage wipe
WIPE_SOFT = 0.12                      # soft edge, fraction of frame height
MIN_HOLD = FPS                        # 24 frames (1.0 s) of finished image, fully revealed

# Backdrop behind stages 3-6 (norm units, x 2^-exposure at use): shot -> grey; default CLAY_SKY (the pale
# canvas of stages 1-2 and of the day shots S01-S05, coordinator 2026-12-02). Golden + dusk: matched to the
# real sky = median Combined luminance of clear-sky pixels (Environment pass) over ~9 frames, x 2^exposure.
# Used by film_cut (cut-time backdrop) and by the reducer (stage 3-4 water clay level, water_clay_gain).
CLAY_SKY = 0.75                       # = film.CLAY_SKY
BACKDROP_LIT = {
    "S06": 1.08,
    "S07": 0.77,
    "S08": 0.40,
    "S09": 0.087,
    "S10": 0.106,
    "S11": 0.26,                      # narrow sky band (9-13 % of frame); median over the shot 0.246-0.284
}


def water_clay_gain(shot):
    """Stages 3-4 show water / glass as clay (film.buildup_stages clay_mix). The clay is lit for the pale
    canvas; under a darker lit backdrop (golden / dusk) it would read as a white sheet under a dark sky
    (review 2026-12-03: S08-S11 stages 3-4). Scale it to the shot's backdrop, never brighter than 1."""
    return min(1.0, BACKDROP_LIT.get(shot, CLAY_SKY) / CLAY_SKY)


# ---------------------------------------------------------------------------- shot table (ast)
def _lit(node):
    try:
        return ast.literal_eval(node)
    except ValueError:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict" and not node.args:
            return {kw.arg: _lit(kw.value) for kw in node.keywords}
        raise


def load_shots(path=None):
    """[(name, first, last, time)] from scripts/film_shots.py without importing it (it needs bpy)."""
    path = path or os.path.join(SCRIPTS, "film_shots.py")
    tree = ast.parse(open(path).read())
    consts, lst = {}, None
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            nm = node.targets[0].id
            if nm == "SHOTS":
                lst = node.value
            elif nm in ("FPS", "FILM_FRAMES"):
                consts[nm] = _lit(node.value)
    out, f = [], 1
    for call in lst.elts:
        d = {}
        for kw in call.keywords:
            try:
                d[kw.arg] = _lit(kw.value)
            except ValueError:
                pass
        n = int(round(d["seconds"] * consts.get("FPS", FPS)))
        out.append((d["name"], f, f + n - 1, d.get("time")))
        f += n
    if f - 1 != consts.get("FILM_FRAMES", FILM_FRAMES):
        raise RuntimeError("shot table adds up to %d frames, not %s" % (f - 1, consts.get("FILM_FRAMES")))
    return out


# ---------------------------------------------------------------------------- schedule
def shot_schedule(name, first, last, is_last_shot=False, fractions=FRACTIONS):
    n = last - first + 1
    settle = last - FADE_OUT // 2 if is_last_shot else last       # finished image must be clean up to here
    b = [first + int(round(fr * n)) for fr in fractions]          # B_1..B_7: first frame of stages 2..8 (wipe centre)
    latest = settle - MIN_HOLD - (WIPE - WIPE // 2 - 1)           # last wipe ends at B_7+3, then MIN_HOLD frames
    scale = 1.0
    if b[-1] > latest:
        scale = (latest - first) / float(fractions[-1] * n)
        b = [first + int(math.floor(fr * n * scale + 0.5)) for fr in fractions]
    wipes = [(bk - WIPE // 2, bk + WIPE - WIPE // 2 - 1) for bk in b]  # inclusive frame ranges
    for (a0, a1), (c0, c1) in zip(wipes, wipes[1:]):
        assert c0 > a1, "%s: wipes overlap (%s, %s)" % (name, (a0, a1), (c0, c1))
    clean = []                                                     # stage fully on screen, inclusive
    lo = first
    for k in range(NSTAGES):
        hi = wipes[k][0] - 1 if k < NSTAGES - 1 else last
        clean.append((lo, hi))
        if k < NSTAGES - 1:
            lo = wipes[k][1] + 1
    assemble = (first, wipes[0][1])                                # construction frames: to the end of the 1->2 wipe
    passes = (wipes[0][0], wipes[MAIN_LINEAR_STAGE - 2][1])        # light passes: 1->2 wipe start .. 6->7 wipe end
    return dict(name=name, first=first, last=last, frames=n, boundaries=b, wipes=wipes, clean=clean,
                scale=round(scale, 4), settle=settle, hold=settle - wipes[-1][1],
                f0=first, f1=wipes[0][0],          # film_assemble.install(scene, shot, f0, f1): complete at f1
                assemble_range=assemble, assemble_frames=assemble[1] - assemble[0] + 1,
                pass_range=passes, pass_frames=passes[1] - passes[0] + 1,
                main_linear_range=(wipes[MAIN_LINEAR_STAGE - 2][0], wipes[FINAL_STAGE - 2][1]),
                final_range=(wipes[-1][0], last))


def schedule(path=None):
    shots = load_shots(path)
    out = []
    for i, (nm, a, b, t) in enumerate(shots):
        s = shot_schedule(nm, a, b, is_last_shot=(i == len(shots) - 1))
        s["time"] = t
        out.append(s)
    return out


def frame_info(frame, sched=None):
    """What film frame `frame` shows: dict(shot, a, b, p, label_stage, bar, stages_needed, ...).
    a = stage index (1-based) underneath; b = incoming stage during a wipe else None; p = wipe progress
    (0..1, fraction of the frame already showing b, bottom up); label_stage switches at p >= 0.5;
    bar = progress-bar value in segments (1..8): stages shown so far + p of the one being revealed.
    assemble_stages / pass_stages: which of the needed stages come from the construction / light-pass frame."""
    sched = sched or schedule()
    for s in sched:
        if s["first"] <= frame <= s["last"]:
            break
    else:
        raise ValueError("frame %d outside the film" % frame)
    a, b, p = 1, None, 0.0
    for k, (w0, w1) in enumerate(s["wipes"]):
        if frame > w1:
            a = k + 2
        elif w0 <= frame <= w1:
            a, b, p = k + 1, k + 2, (frame - w0 + 0.5) / WIPE
            break
        else:
            break
    need = [x for x in (a, b) if x is not None]
    return dict(shot=s["name"], frame=frame, a=a, b=b, p=p,
                label_stage=(b if b is not None and p >= 0.5 else a),
                bar=float(a) + (p if b else 0.0),
                stages_needed=need,
                assemble_stages=[x for x in need if x in ASSEMBLE_STAGES],
                pass_stages=[x for x in need if x in PASS_STAGES],
                needs_assemble=any(x in ASSEMBLE_STAGES for x in need),
                needs_passes=any(x in PASS_STAGES for x in need),
                construction_t=(None if frame >= s["f1"] else (frame - s["f0"]) / float(s["f1"] - s["f0"])))


def wipe_mask_row(y_from_bottom, p, soft=WIPE_SOFT):
    """Incoming-stage weight at height y (0 = bottom row, 1 = top row) for wipe progress p.
    The soft edge (smoothstep, width `soft`) travels from just below the bottom (p=0: nothing) to just
    above the top (p=1: everything)."""
    edge = -soft / 2 + p * (1 + soft)
    t = (edge - y_from_bottom) / soft + 0.5
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def stage_label(k):
    return "%d / %d  %s" % (k, NSTAGES, STAGES[k - 1][1])


def totals(sched=None):
    sched = sched or schedule()
    af = sum(s["assemble_frames"] for s in sched)
    pf = sum(s["pass_frames"] for s in sched)
    # cross-check the ranges against frame_info, frame by frame
    na = sum(1 for s in sched for f in range(s["first"], s["last"] + 1) if frame_info(f, [s])["needs_assemble"])
    npf = sum(1 for s in sched for f in range(s["first"], s["last"] + 1) if frame_info(f, [s])["needs_passes"])
    assert (na, npf) == (af, pf), ((na, af), (npf, pf))
    both = sum(s["wipes"][0][1] - s["wipes"][0][0] + 1 for s in sched)
    two = sum(1 for s in sched for f in range(*s["pass_range"]) if len(frame_info(f, [s])["pass_stages"]) == 2)
    two += sum(1 for s in sched if len(frame_info(s["pass_range"][1], [s])["pass_stages"]) == 2)
    return dict(film_frames=sum(s["frames"] for s in sched), assemble_frames=af, pass_frames=pf,
                both_kinds=both, pass_frames_two_stages=two,
                min_hold=min(s["hold"] for s in sched), min_hold_s=round(min(s["hold"] for s in sched) / FPS, 3))


def main(argv):
    sched = schedule()
    if "--json" in argv:
        print(json.dumps(dict(schedule=sched, totals=totals(sched), stages=STAGES, wipe=WIPE,
                              wipe_soft=WIPE_SOFT, min_hold=MIN_HOLD, fractions=FRACTIONS), indent=1))
        return 0
    if "--ranges" in argv:
        i = argv.index("--ranges")
        kind = argv[i + 1] if i + 1 < len(argv) else ""
        if kind not in ("assemble", "passes"):
            print("--ranges assemble|passes", file=sys.stderr)
            return 2
        key = "assemble_range" if kind == "assemble" else "pass_range"
        for s in sched:
            print(s["name"], s[key][0], s[key][1])
        return 0
    if "--assemble-windows" in argv:
        for s in sched:
            print(s["name"], s["f0"], s["f1"])
        return 0
    if "--frame" in argv:
        print(json.dumps(frame_info(int(argv[argv.index("--frame") + 1]), sched)))
        return 0
    print("shot  frames  first-last  scale   stage starts B2..B8 (wipe centres)   f0-f1      assemble    n   passes      n  hold")
    for s in sched:
        print("%-4s  %6d  %4d-%-4d  %5.3f  %-35s  %4d-%-4d  %4d-%-4d %3d  %4d-%-4d %3d  %2d f (%.2f s)" % (
            s["name"], s["frames"], s["first"], s["last"], s["scale"], " ".join("%4d" % x for x in s["boundaries"]),
            s["f0"], s["f1"], s["assemble_range"][0], s["assemble_range"][1], s["assemble_frames"],
            s["pass_range"][0], s["pass_range"][1], s["pass_frames"], s["hold"], s["hold"] / FPS))
    t = totals(sched)
    print("total: %d film frames; construction (clay) frames %d; light-pass frames %d (%d of them mid-wipe with two"
          " pass stages); %d frame numbers need both kinds (the 1->2 wipes); stages 7 + 8 from the main film;"
          " shortest finished hold %d frames (%.2f s)"
          % (t["film_frames"], t["assemble_frames"], t["pass_frames"], t["pass_frames_two_stages"], t["both_kinds"],
             t["min_hold"], t["min_hold_s"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
