#!/usr/bin/env python3
"""Retime renders/film/animatic_frames to constant camera speed per shot, from the
already-rendered frames only (no 3D rendering).

Old frames were rendered with an eased camera (velocity profile `_velocity`, ease e per
shot, S11 with a 24-frame hold).  For every output film frame we find the (fractional)
source frame whose camera progress equals linear progress over the whole shot, then build
an in-between from that shot's source frames:
  A = linear cross-blend of the two neighbouring source frames
  B = nearest frame of a 4x-dense ffmpeg `minterpolate` (mci/aobmc/bidir/vsbmc) sequence
      (default: visibly cleaner than A, which double-images fast moves such as S01)

Needs numpy (no PIL): PNG decode is done by ffmpeg via raw pipes, PNG encode by stdlib zlib.
System python3 has no numpy here, so run it with Blender's bundled interpreter as plain
Python (Blender itself is not started):

  "/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13" -I \
      "<project>/scripts/retime_animatic.py" [--method A|B] [--candidates DIR]

Writes renders/film/animatic_constant_frames/*.png, renders/film/animatic_constant.mp4 and
renders/film/review/animatic_compare.mp4; prints the mapping and motion checks.
--candidates DIR additionally writes both versions to DIR/A and DIR/B for inspection.
"""
import argparse
import glob
import math
import os
import shutil
import struct
import subprocess
import sys
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILM = os.path.join(ROOT, "renders", "film")
SRC_DIR = os.path.join(FILM, "animatic_frames")
OUT_DIR = os.path.join(FILM, "animatic_constant_frames")
OLD_MP4 = os.path.join(FILM, "animatic.mp4")
OUT_MP4 = os.path.join(FILM, "animatic_constant.mp4")
CMP_MP4 = os.path.join(FILM, "review", "animatic_compare.mp4")
W, H = 480, 270
FPS = 12
DENSE = 4  # minterpolate density factor (version B)

SHOTS = [("S01", 1, 144), ("S02", 145, 264), ("S03", 265, 384), ("S04", 385, 504),
         ("S05", 505, 624), ("S06", 625, 768), ("S07", 769, 888), ("S08", 889, 1032),
         ("S09", 1033, 1176), ("S10", 1177, 1296), ("S11", 1297, 1440)]
# OLD timing the frames were rendered with (not the current scripts/film_shots.py values)
EASE = {s: 0.3 for s, _, _ in SHOTS}
EASE["S01"] = 0.22
EASE["S03"] = 0.0
HOLD = {s: 0 for s, _, _ in SHOTS}
HOLD["S11"] = 24


# ---------------------------------------------------------------- timing
def ease_E(t, e):
    """Normalised integral of the old velocity profile (closed form of film_shots._ease)."""
    t = np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0)
    if e <= 0.0:
        return t

    def ramp(x):  # integral of 0.5-0.5cos(pi x/e) from 0 to x, x in [0, e]
        return 0.5 * x - 0.5 * (e / math.pi) * np.sin(math.pi * x / e)

    total = 1.0 - e
    I = np.where(t < e, ramp(np.minimum(t, e)),
                 np.where(t > 1.0 - e, total - ramp(np.minimum(1.0 - t, e)),
                          0.5 * e + (t - e)))
    return I / total


def ease_inv(p, e, iters=60):
    p = np.asarray(p, dtype=np.float64)
    lo, hi = np.zeros_like(p), np.ones_like(p)
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        below = ease_E(mid, e) < p
        lo = np.where(below, mid, lo)
        hi = np.where(below, hi, mid)
    return 0.5 * (lo + hi)


def shot_mapping(shot, first, last):
    """Return (output film frames, fractional source index j*) for one shot."""
    e, hold = EASE[shot], HOLD[shot]
    n_move = (last - first + 1) - hold
    f_out = np.arange(first, last, 2)  # first, first+2, ..., last-1
    count = len(f_out)
    p = (f_out - first) / (last - first)
    t_star = ease_inv(p, e)
    f_star = first + t_star * (n_move - 1)
    j_star = np.clip((f_star - first) / 2.0, 0.0, count - 1)
    return f_out, j_star


# ---------------------------------------------------------------- image IO
def src_paths(shot):
    return sorted(glob.glob(os.path.join(SRC_DIR, f"{shot}_*.png")))


def ffmpeg_read(args_in, vf=None):
    """Run ffmpeg with given input args, return uint8 array (N, H, W, 3)."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin"] + args_in
    if vf:
        cmd += ["-vf", vf]
    cmd += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)


def concat_list(paths, tmpdir, name):
    lst = os.path.join(tmpdir, name + ".txt")
    with open(lst, "w") as fh:
        for p in paths:
            fh.write("file '%s'\nduration %f\n" % (p.replace("'", "'\\''"), 1.0 / FPS))
        fh.write("file '%s'\n" % paths[-1].replace("'", "'\\''"))
    return lst


def read_frames(paths, tmpdir):
    lst = concat_list(paths, tmpdir, "read")
    arr = ffmpeg_read(["-f", "concat", "-safe", "0", "-i", lst, "-fps_mode", "passthrough"])
    return arr[:len(paths)]


def write_png(path, img):
    """Minimal RGB8 PNG writer (filter 'Up' on every row)."""
    h, w, _ = img.shape
    rows = img.reshape(h, w * 3).astype(np.int16)
    up = np.empty_like(rows)
    up[0] = rows[0]
    up[1:] = rows[1:] - rows[:-1]
    data = np.empty((h, w * 3 + 1), np.uint8)
    data[:, 0] = 2
    data[0, 0] = 0
    data[:, 1:] = (up & 0xFF).astype(np.uint8)

    def chunk(tag, payload):
        c = struct.pack(">I", len(payload)) + tag + payload
        return c + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(data.tobytes(), 6))
           + chunk(b"IEND", b""))
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(png)
    os.replace(tmp, path)


# ---------------------------------------------------------------- in-betweens
def inbetween_A(src, j_star):
    out = np.empty((len(j_star), H, W, 3), np.uint8)
    for k, j in enumerate(j_star):
        i0 = int(math.floor(j))
        i1 = min(i0 + 1, len(src) - 1)
        w = j - i0
        if w < 1e-6 or i1 == i0:
            out[k] = src[i0]
        else:
            out[k] = np.clip(np.rint((1.0 - w) * src[i0].astype(np.float32)
                                     + w * src[i1].astype(np.float32)), 0, 255).astype(np.uint8)
    return out


def inbetween_B(src, j_star):
    # Raw frames on stdin at an exact 1/12 time base, so dense frame k is exactly at
    # source index k/DENSE (the concat demuxer's microsecond timestamps were not exact).
    vf = ("format=yuv444p,minterpolate=fps=%d:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:"
          "vsbmc=1:scd=none,format=rgb24" % (FPS * DENSE))
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", "%dx%d" % (W, H), "-framerate", str(FPS), "-i", "-", "-threads", "4",
           "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    padded = np.concatenate([src, src[-1:]])  # repeat last frame so the tail is covered
    raw = subprocess.run(cmd, input=padded.tobytes(), check=True, capture_output=True).stdout
    dense = np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)
    n_need = DENSE * (len(src) - 1) + 1
    if len(dense) < n_need:
        raise RuntimeError("minterpolate gave %d frames, need %d" % (len(dense), n_need))
    al = [mad(dense[DENSE * i], src[i]) for i in range(len(src))]
    print("    minterpolate: %d dense frames, |dense[4i]-src[i]| mean %.2f max %.2f "
          "(yuv444 round trip; replaced by the exact source frames)"
          % (len(dense), np.mean(al), max(al)))
    dense = dense[:n_need].copy()
    dense[::DENSE] = src  # on-grid frames = exact source (S03 stays bit-identical)
    idx =np.clip(np.rint(j_star * DENSE).astype(int), 0, n_need - 1)
    return dense[idx], dense


# ---------------------------------------------------------------- checks
def mad(a, b):
    return float(np.mean(np.abs(a.astype(np.int16) - b.astype(np.int16))))


def small(frames, k=8):
    """k x k box-downsampled float copy (ignores fine water/caustic texture and blend softness)."""
    n, h, w = frames.shape[0], H // k * k, W // k * k
    return frames[:, :h, :w].astype(np.float32).reshape(n, h // k, k, w // k, k, 3).mean((2, 4))


def motion_profile(frames):
    out = []
    for fr in (frames, small(frames)):
        d = [float(np.mean(np.abs(fr[i].astype(np.float32) - fr[i + 1])))
             for i in range(len(fr) - 1)]
        m = len(d) // 2
        out.append((np.mean(d[:5]), np.mean(d[m - 2:m + 3]), np.mean(d[-5:])))
    return out


def encode_video(frame_dir, out_mp4, tmpdir):
    paths = sorted(glob.glob(os.path.join(frame_dir, "S??_????.png")))
    assert len(paths) == 720, len(paths)
    lst = concat_list(paths, tmpdir, "enc")
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "concat", "-safe", "0",
                    "-i", lst, "-vf", "fps=%d" % FPS, "-frames:v", "720",
                    "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-r", str(FPS), "-movflags", "+faststart", out_mp4], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", choices=["A", "B"], default="B")
    ap.add_argument("--candidates", help="also write both versions to DIR/A and DIR/B")
    ap.add_argument("--tmp", default=None, help="scratch dir for ffmpeg lists")
    args = ap.parse_args()

    import tempfile
    tmpdir = args.tmp or tempfile.mkdtemp(prefix="retime_")
    os.makedirs(tmpdir, exist_ok=True)
    os.makedirs(OUT_DIR, exist_ok=True)
    if args.candidates:
        for m in "AB":
            os.makedirs(os.path.join(args.candidates, m), exist_ok=True)

    print("== mapping check (source index j* at output frames 0,1,2,mid,last-2,last-1,last)")
    for shot, first, last in SHOTS:
        f_out, j = shot_mapping(shot, first, last)
        if shot in ("S01", "S05", "S11"):
            n = len(j)
            ks = [0, 1, 2, n // 2, n - 3, n - 2, n - 1]
            assert np.all(np.diff(j) >= -1e-9), shot
            print("  %s (e=%.2f hold=%d, %d frames): " % (shot, EASE[shot], HOLD[shot], n)
                  + "  ".join("[%d]%.3f" % (k, j[k]) for k in ks)
                  + "   steps: start %.3f, mid %.3f, end %.3f" % (
                      j[1] - j[0], j[n // 2 + 1] - j[n // 2], j[-1] - j[-2]))

    print("== building frames (method %s)" % args.method)
    checks = {}
    for shot, first, last in SHOTS:
        paths = src_paths(shot)
        f_out, j = shot_mapping(shot, first, last)
        assert len(paths) == len(f_out), (shot, len(paths), len(f_out))
        assert [os.path.basename(p) for p in paths] == ["%s_%04d.png" % (shot, f) for f in f_out]
        src = read_frames(paths, tmpdir)
        need_B = args.method == "B" or args.candidates
        res = {}
        if args.method == "A" or args.candidates:
            res["A"] = inbetween_A(src, j)
        if need_B:
            print("  %s" % shot)
            res["B"], dense = inbetween_B(src, j)
            del dense
        chosen = res[args.method]
        for k, f in enumerate(f_out):
            name = "%s_%04d.png" % (shot, f)
            write_png(os.path.join(OUT_DIR, name), chosen[k])
            if args.candidates:
                for m in "AB":
                    write_png(os.path.join(args.candidates, m, name), res[m][k])
        if shot == "S03":
            print("    S03 identical to source: %s" % bool(np.array_equal(chosen, src)))
        if shot in ("S01", "S05", "S09"):
            checks[shot] = (motion_profile(src), motion_profile(chosen))
        print("  %s done (%d frames)" % (shot, len(f_out)))
        del src, res, chosen

    print("== motion check: mean |frame diff| (0-255), start5 / mid5 / end5")
    for lab, i in (("full-res", 0), ("8x8 box-downsampled", 1)):
        print("  " + lab)
        for shot, (old, new) in checks.items():
            print("   %s old: %5.2f %5.2f %5.2f   new: %5.2f %5.2f %5.2f"
                  % ((shot,) + tuple(old[i]) + tuple(new[i])))

    print("== encoding")
    encode_video(OUT_DIR, OUT_MP4, tmpdir)
    os.makedirs(os.path.dirname(CMP_MP4), exist_ok=True)
    has_drawtext = "drawtext" in subprocess.run(
        ["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    if has_drawtext:
        lab = ("drawtext=text='%s':x=8:y=8:fontsize=16:fontcolor=white:"
               "box=1:boxcolor=black@0.5:boxborderw=4")
        fc = "[0:v]%s[a];[1:v]%s[b];[a][b]hstack=inputs=2[v]" % (lab % "before", lab % "after")
    else:
        print("  ffmpeg has no drawtext: compare video without labels (left=before, right=after)")
        fc = "[0:v][1:v]hstack=inputs=2[v]"
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", OLD_MP4, "-i", OUT_MP4,
                    "-filter_complex", fc, "-map", "[v]", "-r", str(FPS), "-frames:v", "720",
                    "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", CMP_MP4], check=True)
    for f in (OUT_MP4, CMP_MP4):
        print("  " + f)
        print(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
                              "-show_entries",
                              "stream=codec_name,pix_fmt,width,height,r_frame_rate,nb_read_frames"
                              ":format=duration", "-of", "compact", f],
                             capture_output=True, text=True).stdout.strip())
    if not args.tmp:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    main()
