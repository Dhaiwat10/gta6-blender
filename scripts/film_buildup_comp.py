"""Build-up film: per-frame compositing in display space (numpy + OIIO, no Blender). Used by film_cut.py --buildup.

compose(a, b, info, gain) -> uint8 HxWx3:
  - a: graded stage underneath (uint8 RGB), b: incoming stage or None, info: film_buildup_plan.frame_info()
  - wipe: b revealed from the bottom up, soft edge film_buildup_plan.WIPE_SOFT of the frame height
    (smoothstep), progress info["p"]
  - label lower left inside title safe (5 % inset): "k / 8  Stage name", CoreText-rasterised (SF Mono
    medium, or IBM Plex Mono if installed; scripts/film_buildup_labels.swift, cached in
    renders/film/buildup_labels/), 36 px at 1080, white at 92 % over a soft dark shadow (tight + wide);
    label and progress bar switch HARD to the incoming stage at the first frame of each wipe
  - optional second line (construction: the group being built), 26 px, 75 % white
  - progress bar under the label: 8 thin segments, shown stages white 90 %, the rest 25 %
  - gain (fade in/out) applied to the picture and the overlay together
"""
import hashlib
import json
import os
import subprocess

import numpy as np
import OpenImageIO as oiio

import film_buildup_plan as plan

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS)
FONTS = "IBM Plex Mono,IBMPlexMono-Regular,/System/Library/Fonts/SFNSMono.ttf,Menlo"
SAFE = 0.05                    # title-safe inset (each side), fraction of width / height
LABEL_PX = 36                  # at 1080 lines (1.4 x the first test)
SUB_PX = 26
BAR_SEG_W, BAR_SEG_H, BAR_GAP = 30, 4, 4   # px at 1080 lines
TEXT_ALPHA, SUB_ALPHA = 0.92, 0.75
SHADOW_ALPHA = 0.55            # tight shadow (edge definition)
SHADOW_WIDE_ALPHA = 0.35       # wide soft shadow (reads on white sand)
PALE_FROM, PALE_TO = 0.35, 0.70  # display luminance under the label: shadows densify from .. to
PALE_EXTRA = 0.30              # added to both shadow alphas on a fully pale ground
PALE_CLOUD = 0.30              # soft dark cloud behind the label block on a fully pale ground


def _swift_labels(texts, px, cache_root):
    key = hashlib.sha1(json.dumps([texts, px, FONTS]).encode() +
                       open(os.path.join(SCRIPTS, "film_buildup_labels.swift"), "rb").read()).hexdigest()[:12]
    d = os.path.join(cache_root, key)
    meta = os.path.join(d, "meta.json")
    if not os.path.exists(meta):
        os.makedirs(d, exist_ok=True)
        info = json.loads(subprocess.check_output(
            ["swift", os.path.join(SCRIPTS, "film_buildup_labels.swift"), d, str(px), FONTS] + list(texts)))
        json.dump(info, open(meta, "w"))
    info = json.load(open(meta))
    alphas = [oiio.ImageBuf(os.path.join(d, "label_%d.png" % (i + 1))).get_pixels(oiio.FLOAT)[..., -1]
              for i in range(len(texts))]
    return alphas, info


def _pixel_font_labels(texts, px):
    """Fallback (no swift): film_cut's 5x7 pixel font."""
    import film_cut
    out = []
    k = max(1, px // 8)
    for t in texts:
        w = len(t) * 6 * k + 4
        img = np.zeros((7 * k + 4, w, 3), np.float32)
        film_cut.draw_text(img, t, 2, 2, k, (1.0, 1.0, 1.0))
        out.append(img[..., 0])
    return out, {"font": "pixel 5x7 fallback"}


def _blur(a, r):
    if r <= 0:
        return a
    b = oiio.ImageBuf(oiio.ImageSpec(a.shape[1], a.shape[0], 1, oiio.FLOAT))
    b.set_pixels(oiio.ROI(), np.ascontiguousarray(a[..., None]))
    k = oiio.ImageBufAlgo.make_kernel("gaussian", 2 * r + 1, 2 * r + 1)
    return oiio.ImageBufAlgo.convolve(b, k).get_pixels(oiio.FLOAT)[..., 0]


class Overlay:
    def __init__(self, width, height, sub_texts=(), cache_root=None):
        self.W, self.H = width, height
        s = height / 1080.0
        cache_root = cache_root or os.path.join(ROOT, "renders", "film", "buildup_labels")
        texts = [plan.stage_label(k) for k in range(1, plan.NSTAGES + 1)]
        px, spx = max(10, int(round(LABEL_PX * s))), max(8, int(round(SUB_PX * s)))
        try:
            self.labels, info = _swift_labels(texts, px, cache_root)
            self.subs = dict(zip(sub_texts, _swift_labels(list(sub_texts), spx, cache_root)[0])) if sub_texts else {}
        except Exception as e:  # no swift (Linux host): pixel font
            print("[buildup] CoreText labels unavailable (%s): pixel font" % e, flush=True)
            self.labels, info = _pixel_font_labels(texts, px)
            self.subs = dict(zip(sub_texts, _pixel_font_labels(list(sub_texts), spx)[0])) if sub_texts else {}
        self.font = info.get("font")
        self.x0 = int(round(SAFE * width))
        self.bottom = int(round(height * (1 - SAFE)))
        self.seg_w, self.seg_h, self.gap = (max(2, int(round(v * s))) for v in (BAR_SEG_W, BAR_SEG_H, BAR_GAP))
        self.shadow_r = max(1, int(round(3 * s)))      # wide shadow = 4x
        self.sub_gap = int(round(6 * s))
        self.bar_gap = int(round(12 * s))

    # ---- one overlay layer: (alpha HxW float, value 1 = white) composited white over darkened shadow
    def _place(self, canvas_a, alpha, x, y, opacity):
        h, w = alpha.shape
        y0, x0 = max(0, y), max(0, x)
        y1, x1 = min(self.H, y + h), min(self.W, x + w)
        if y1 <= y0 or x1 <= x0:
            return
        sub = alpha[y0 - y:y1 - y, x0 - x:x1 - x] * opacity
        canvas_a[y0:y1, x0:x1] = np.maximum(canvas_a[y0:y1, x0:x1], sub)

    def layers(self, info, sub_text=None):
        """Overlay alpha over the full frame. Label and bar switch HARD at the first frame of a wipe
        (they show the incoming stage for the whole wipe): never two texts at once."""
        A = np.zeros((self.H, self.W), np.float32)
        bar_top = self.bottom - self.seg_h
        shown = info["b"] if info["b"] is not None else info["a"]
        x = self.x0
        for k in range(plan.NSTAGES):
            A[bar_top:bar_top + self.seg_h, x:x + self.seg_w] = 0.9 if k < shown else 0.25
            x += self.seg_w + self.gap
        y_text_bottom = bar_top - self.bar_gap
        lab_h = self.labels[0].shape[0]
        y_lab = y_text_bottom - lab_h
        if sub_text and sub_text in self.subs:
            sb = self.subs[sub_text]
            self._place(A, sb, self.x0, y_text_bottom - sb.shape[0], SUB_ALPHA / TEXT_ALPHA)
            y_lab = y_text_bottom - sb.shape[0] - self.sub_gap - lab_h
        self._place(A, self.labels[shown - 1], self.x0, y_lab, 1.0)
        return A

    def apply(self, rgb_f, info, sub_text=None):
        """rgb_f: float HxWx3 display values 0..1, modified in place and returned. White text over a
        soft dark shadow (a tight one for the edge plus a wide one for bright sand / sky)."""
        A = self.layers(info, sub_text)
        if not A.any():
            return rgb_f
        # on a pale ground (clay canvas, white sand, stage 3-4 water) white text needs a denser shadow:
        # strength follows the mean luminance under the overlay box (review 2026-12-03: stages 1-2 labels
        # and the progress bar barely read on the pale canvas)
        ys, xs = np.nonzero(A > 0.05)
        m = 3 * self.shadow_r * 4
        box = rgb_f[max(0, ys.min() - m):ys.max() + m, max(0, xs.min() - m):xs.max() + m]
        bg = float((box @ np.array([0.2126, 0.7152, 0.0722], np.float32)).mean())
        k = float(np.clip((bg - PALE_FROM) / (PALE_TO - PALE_FROM), 0.0, 1.0))
        # all of it happens in a crop around the overlay (A is zero elsewhere; margin > every blur reach)
        r = self.shadow_r * 8
        M = 4 * r + 8
        y0, y1 = max(0, ys.min() - M), min(self.H, ys.max() + M)
        x0, x1 = max(0, xs.min() - M), min(self.W, xs.max() + M)
        Ac = np.ascontiguousarray(A[y0:y1, x0:x1])
        sh = np.maximum(np.clip(_blur(Ac, self.shadow_r) * 1.8, 0, 1) * (SHADOW_ALPHA + k * PALE_EXTRA),
                        np.clip(_blur(Ac, self.shadow_r * 4) * 2.2, 0, 1) * (SHADOW_WIDE_ALPHA + k * PALE_EXTRA))
        if k > 0:
            # plus a soft dark cloud behind the whole label block (no hard box), only on pale grounds
            cl = np.zeros_like(Ac)
            cl[max(0, ys.min() - r - y0):ys.max() + r - y0, max(0, xs.min() - r - x0):xs.max() + 2 * r - x0] = 1.0
            sh = np.maximum(sh, _blur(cl, 2 * r) * (k * PALE_CLOUD))
        sub = rgb_f[y0:y1, x0:x1]
        sub *= (1.0 - sh)[..., None]
        a = (Ac * TEXT_ALPHA)[..., None]
        sub[:] = sub * (1 - a) + a
        return rgb_f


def wipe_mask(height, p, soft=plan.WIPE_SOFT):
    """Column vector (H x 1) of the incoming stage's weight, row 0 = top."""
    y = 1.0 - (np.arange(height, dtype=np.float32) + 0.5) / height      # 0 bottom .. 1 top
    edge = -soft / 2 + p * (1 + soft)
    t = np.clip((edge - y) / soft + 0.5, 0.0, 1.0)
    return (t * t * (3 - 2 * t))[:, None]


def compose(a, b, info, overlay, gain=1.0, sub_text=None, dither_seed=None):
    """a, b: uint8 HxWx3 (b None outside wipes). Returns uint8 HxWx3."""
    x = a.astype(np.float32) / 255.0
    if b is not None and info["b"] is not None:
        m = wipe_mask(a.shape[0], info["p"])[..., None]
        x = x * (1 - m) + (b.astype(np.float32) / 255.0) * m
    overlay.apply(x, info, sub_text)
    if gain < 1.0:
        x *= max(0.0, gain)
    x = x * 255.0
    if dither_seed is not None:
        r = np.random.default_rng(dither_seed)
        x += r.random(x.shape, dtype=np.float32) - r.random(x.shape, dtype=np.float32)
    return np.clip(x + 0.5, 0, 255).astype(np.uint8)


TERRAIN_LABEL = "Land"         # film_assemble.timeline's first entry (the land rises from flat)
LABEL_MIN_HOLD = 6             # frames: a group name stays at least this long (groups start ~3 frames apart)


LABEL_MIN_SIG = 0.1            # film_assemble.PRESENCE significance below which a group is not named


def construction_labels(shot, f0, f1, min_hold=LABEL_MIN_HOLD, timeline_shot=None, min_sig=LABEL_MIN_SIG):
    """{frame: second-line text} for the construction frames f0 .. f1-1 of `shot`, from
    scripts/film_assemble.timeline (pure Python; owned by the construction agent; read fresh on every call).
    "Land" (the timeline's terrain entry) first. Groups are named in build order; skipped are groups with
    nothing in view (last < first) and groups the camera barely sees (film_assemble.PRESENCE significance
    < min_sig, when the module has that table). A name is held at least `min_hold` frames; then the label
    moves to the later group (in build order) that has started, is still in view (last >= frame) and has
    the largest share of its growth in the next `min_hold` frames (timeline weight x overlap of
    [start, start_end + GROW_D] with that window), so the group that is visibly building is named, not one
    that merely started (review: S03 289-291 hammock trees under "Mangroves"); groups that finished while
    the previous name was held are passed over. Returns ({}, []) if film_assemble is not available.
    timeline_shot: use another shot's timeline (static test)."""
    try:
        import film_assemble
        key = timeline_shot or shot
        tl = [g for g in film_assemble.timeline(key, f0, f1) if g["last"] >= g["first"]]
        pres = getattr(film_assemble, "PRESENCE", {}).get(key, {})
    except Exception as e:
        print("[buildup] no construction timeline (%s): stage label only" % e, flush=True)
        return {}, []

    def seen(g):
        p = pres.get(g.get("group"))
        return g["label"] == TERRAIN_LABEL or p is None or float(p[1]) >= min_sig
    tl = [g for g in tl if seen(g)]
    if not tl or tl[0]["label"] != TERRAIN_LABEL:
        tl = [dict(label=TERRAIN_LABEL, first=f0, last=f0)] + tl
    D = float(getattr(film_assemble, "GROW_D", 4.0))

    def growth(g, a, b):
        """Share of group g's growth that happens in frames [a, b): its items start uniformly over
        [start, start_end] and each grows D frames, scaled by the group's timeline weight."""
        if "start" not in g:
            return 0.0
        s, e = float(g["start"]), float(g["start_end"]) + D
        ov = max(0.0, min(b, e) - max(a, s))
        return float(g.get("weight", 0.0)) * ov / max(1e-6, e - s)

    out, idx, since = {}, 0, f0
    for f in range(f0, f1):
        if f - since >= min_hold:
            cand = [i for i in range(idx + 1, len(tl)) if tl[i]["first"] <= f and tl[i]["last"] >= f]
            if cand:
                best = max(cand, key=lambda i: (growth(tl[i], f, f + min_hold), i))
                idx, since = best, f
        out[f] = tl[idx]["label"]
    return out, [g["label"] for g in tl]
