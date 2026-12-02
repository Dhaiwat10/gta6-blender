"""Animated WebP for the top of the README, from a folder of PNG frames.

GitHub removes <video> tags from a README, so the page opens with a silent looping preview of the
cut instead, and the preview links to the video file. ffmpeg here has no WebP encoder, so each
frame is written as a still WebP with OpenImageIO and the stills are joined into one animated
file by hand (RIFF container: VP8X + ANIM + one ANMF chunk per frame).

Frames first, for example the opening two shots at 12 fps:
  ffmpeg -t 10.0417 -i video/keylento.mp4 -an -vf "fps=12,scale=960:540:flags=lanczos" \
         -start_number 0 FRAMES/f_%04d.png

Then, with Blender's bundled python (numpy + OpenImageIO), isolated:
  python3.13 -I readme_splash.py FRAMES OUT.webp [--fps 12] [--quality 76]
"""
import argparse
import os
import struct
import sys
import tempfile

import OpenImageIO as oiio


def u24(v):
    return struct.pack("<I", v)[:3]


def chunk(fourcc, payload):
    pad = b"\x00" if len(payload) % 2 else b""
    return fourcc + struct.pack("<I", len(payload)) + payload + pad


def still_webp(png_path, quality, tmp_path):
    """One frame as a lossy WebP; returns (width, height, the file's image chunk bytes)."""
    buf = oiio.ImageBuf(png_path)
    px = buf.get_pixels(oiio.UINT8)
    h, w = px.shape[0], px.shape[1]
    spec = oiio.ImageSpec(w, h, 3, "uint8")
    spec.attribute("Compression", f"webp:{quality}")
    out = oiio.ImageOutput.create(tmp_path)
    if out is None or not out.open(tmp_path, spec):
        sys.exit("cannot write WebP: " + oiio.geterror())
    out.write_image(px[..., :3])
    out.close()
    data = open(tmp_path, "rb").read()
    if data[:4] != b"RIFF" or data[8:16] != b"WEBPVP8 ":
        sys.exit(f"unexpected WebP layout for {png_path}")
    return w, h, data[12:]            # the 'VP8 ' chunk, header and padding included


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("frames_dir")
    ap.add_argument("out")
    ap.add_argument("--fps", type=float, default=12.0)
    ap.add_argument("--quality", type=int, default=76)
    args = ap.parse_args()

    names = sorted(n for n in os.listdir(args.frames_dir) if n.lower().endswith(".png"))
    if not names:
        sys.exit("no PNG frames found")
    tmp = os.path.join(tempfile.mkdtemp(), "frame.webp")

    frames = []
    size = None
    for n in names:
        w, h, vp8 = still_webp(os.path.join(args.frames_dir, n), args.quality, tmp)
        if size is None:
            size = (w, h)
        elif size != (w, h):
            sys.exit("frames differ in size")
        frames.append(vp8)
    w, h = size

    body = b"WEBP"
    # VP8X: flags (0x02 = animation), 3 reserved bytes, canvas width-1 and height-1
    body += chunk(b"VP8X", bytes([0x02, 0, 0, 0]) + u24(w - 1) + u24(h - 1))
    # ANIM: background colour (unused, frames cover the canvas), loop count 0 = forever
    body += chunk(b"ANIM", bytes(4) + struct.pack("<H", 0))
    elapsed = 0
    for i, vp8 in enumerate(frames):
        end = round((i + 1) * 1000.0 / args.fps)      # keeps the total length exact
        duration, elapsed = end - elapsed, end
        # ANMF: x/2, y/2, width-1, height-1, duration ms, flags (0x02 = do not blend)
        head = u24(0) + u24(0) + u24(w - 1) + u24(h - 1) + u24(duration) + bytes([0x02])
        body += chunk(b"ANMF", head + vp8)
    with open(args.out, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", len(body)) + body)
    print(f"{len(frames)} frames, {w}x{h}, {elapsed / 1000:.3f} s, {os.path.getsize(args.out)} bytes -> {args.out}")


if __name__ == "__main__":
    main()
