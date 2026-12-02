"""Logo splash overlay frames for the opening shot of a cut.

Writes one transparent 1920x1080 PNG per frame of the first shot: the logo fades in, holds at one
fixed size, and fades out before the cut. No scaling or movement (the user asked for a plain fade).
A soft dark shadow sits under it so it reads over bright water and sky. ffmpeg then lays the frames
over the video.

Run with Blender's bundled python (numpy + OpenImageIO), isolated:
  python3.13 -I logo_splash.py LOGO.png OUT_DIR [--shot-frames 112] [--height 520]
"""
import argparse
import os
import sys

import numpy as np
import OpenImageIO as oiio

W, H = 1920, 1080


def load_straight_rgba(path):
    cfg = oiio.ImageSpec()
    cfg.attribute("oiio:UnassociatedAlpha", 1)
    inp = oiio.ImageInput.open(path, cfg)
    if inp is None:
        sys.exit(f"cannot open {path}: {oiio.geterror()}")
    s = inp.spec()
    a = np.asarray(inp.read_image("float")).reshape(s.height, s.width, s.nchannels)
    inp.close()
    if s.nchannels != 4:
        sys.exit("logo needs an alpha channel")
    return a.astype(np.float32)


def srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def gauss_blur(a, sigma):
    r = int(3 * sigma + 0.5)
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-(x * x) / (2 * sigma * sigma))
    k /= k.sum()
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r, r)
        p = np.pad(a, pad, mode="constant")
        out = np.zeros_like(a)
        n = a.shape[axis]
        for i, w in enumerate(k):
            sl = [slice(None), slice(None)]
            sl[axis] = slice(i, i + n)
            out += w * p[tuple(sl)]
        a = out
    return a


def to_buf(arr):
    h, w, c = arr.shape
    b = oiio.ImageBuf(oiio.ImageSpec(w, h, c, "float"))
    b.set_pixels(oiio.ROI(0, w, 0, h), np.ascontiguousarray(arr, dtype=np.float32))
    return b


def resize(arr, w, h):
    dst = oiio.ImageBuf(oiio.ImageSpec(w, h, arr.shape[2], "float"))
    if not oiio.ImageBufAlgo.resize(dst, to_buf(arr), filtername="lanczos3"):
        sys.exit("resize failed: " + oiio.geterror())
    return np.asarray(dst.get_pixels(oiio.FLOAT)).reshape(h, w, arr.shape[2])


def build_sprite(logo, pad, shadow_sigma, shadow_opacity):
    """Premultiplied, linear-light RGBA sprite: logo over a soft shadow, on a padded canvas."""
    h, w, _ = logo.shape
    rgb = srgb_to_linear(logo[..., :3])
    a = logo[..., 3:4]
    canvas = np.zeros((h + 2 * pad, w + 2 * pad, 4), np.float32)
    canvas[pad:pad + h, pad:pad + w, :3] = rgb * a
    canvas[pad:pad + h, pad:pad + w, 3:] = a
    # shadow from the alpha, blurred at quarter size
    al = canvas[..., 3:4]
    q = 4
    small = resize(al, canvas.shape[1] // q, canvas.shape[0] // q)[..., 0]
    small = gauss_blur(np.clip(small, 0, 1), shadow_sigma / q)
    sh = np.clip(resize(small[..., None], canvas.shape[1], canvas.shape[0]), 0, 1) * shadow_opacity
    shadow_rgb = np.array([0.006, 0.0, 0.016], np.float32)  # near-black violet, linear
    out = np.empty_like(canvas)
    out[..., :3] = canvas[..., :3] + shadow_rgb * sh * (1 - al)
    out[..., 3:] = al + sh * (1 - al)
    return out


def smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("logo")
    ap.add_argument("out_dir")
    ap.add_argument("--shot-frames", type=int, default=112, help="length of the first shot in frames")
    ap.add_argument("--height", type=float, default=520.0, help="logo height on screen at rest, pixels")
    ap.add_argument("--centre-y", type=float, default=0.485, help="logo centre as a fraction of frame height")
    ap.add_argument("--in-start", type=int, default=5)
    ap.add_argument("--in-len", type=int, default=10)
    ap.add_argument("--out-len", type=int, default=15)
    ap.add_argument("--clear-before-cut", type=int, default=8, help="empty frames before the cut")
    ap.add_argument("--only", type=int, nargs="*", help="write only these frames (test)")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    logo = load_straight_rgba(args.logo)
    lh, lw, _ = logo.shape
    k0 = args.height / lh                       # screen pixels per source pixel at rest
    pad = 200
    sprite = build_sprite(logo, pad, shadow_sigma=16.0 / k0, shadow_opacity=0.6)
    sh, sw, _ = sprite.shape
    sbuf = to_buf(sprite)

    f_in0 = args.in_start
    f_in1 = f_in0 + args.in_len
    f_out1 = args.shot_frames - args.clear_before_cut      # first fully empty frame
    f_out0 = f_out1 - args.out_len
    empty = np.zeros((H, W, 4), np.float32)

    # the logo is placed once, at one fixed size and position; only its opacity changes
    k = k0
    tx = round(W / 2.0 - k * sw / 2.0)
    ty = round(H * args.centre_y - k * sh / 2.0)
    M = (k, 0.0, 0.0, 0.0, k, 0.0, float(tx), float(ty), 1.0)
    dst = oiio.ImageBuf(oiio.ImageSpec(W, H, 4, "float"))
    if not oiio.ImageBufAlgo.warp(dst, sbuf, M, filtername="lanczos3", roi=oiio.ROI(0, W, 0, H)):
        sys.exit("warp failed: " + oiio.geterror())
    placed = np.clip(np.asarray(dst.get_pixels(oiio.FLOAT)).reshape(H, W, 4), 0.0, None)

    for f in range(args.shot_frames):
        if args.only and f not in args.only:
            continue
        if f < f_in0 or f >= f_out1:
            frame = empty
        else:
            opacity = smooth((f - f_in0 + 1) / args.in_len) * (1.0 - smooth((f - f_out0) / args.out_len))
            frame = placed * opacity
        # premultiplied linear -> straight sRGB for the PNG
        a = np.clip(frame[..., 3:4], 0.0, 1.0)
        rgb = np.where(a > 1e-6, frame[..., :3] / np.maximum(a, 1e-6), 0.0)
        out = np.concatenate([linear_to_srgb(rgb), a], axis=-1)
        spec = oiio.ImageSpec(W, H, 4, "uint8")
        spec.attribute("oiio:UnassociatedAlpha", 1)
        path = os.path.join(args.out_dir, f"ov_{f:04d}.png")
        o = oiio.ImageOutput.create(path)
        o.open(path, spec)
        o.write_image((out * 255.0 + 0.5).astype(np.uint8))
        o.close()
    print(f"logo {lw}x{lh}, rest height {args.height:g}px; fade in {f_in0}-{f_in1}, hold to {f_out0}, "
          f"gone by {f_out1}; cut at {args.shot_frames}")


if __name__ == "__main__":
    main()
