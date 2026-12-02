"""Film render status, read-only (touches no render):   python3 scripts/film_status.py [--brief]

Per shot: frames done / expected (dissolve handles included), missing frame numbers if partly done;
whether a render process is alive; average seconds per frame over the last 20 frames; projected
finish time for everything still missing locally.

The frame ranges are film_shots.PLAN (locked 2026-12-02). film_shots.py needs Blender to import,
so the table is copied here; if film_shots.PLAN ever changes, update FRAMES below.
"""
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXR = os.path.join(ROOT, "renders", "film", "exr")
FILM = os.path.join(ROOT, "renders", "film")
FRAMES = [("S01", 1, 144), ("S02", 145, 264), ("S03", 265, 384), ("S04", 385, 504),
          ("S05", 505, 630), ("S06", 619, 768), ("S07", 769, 888), ("S08", 889, 1038),
          ("S09", 1027, 1176), ("S10", 1177, 1296), ("S11", 1297, 1440)]
ORDER = ["S10", "S06", "S01", "S09", "S04", "S03", "S02", "S07", "S05", "S08", "S11"]


def ranges(nums):
    out, start, prev = [], None, None
    for n in nums:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append((start, prev))
            start = prev = n
    if start is not None:
        out.append((start, prev))
    return ", ".join("%d" % a if a == b else "%d-%d" % (a, b) for a, b in out)


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def read_pid(name):
    try:
        return int(open(os.path.join(FILM, name)).read().split()[0])
    except Exception:
        return None


def cmd_of(pid):
    try:
        return subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True,
                              text=True).stdout.strip()
    except Exception:
        return ""


def gpu_holders():
    try:
        out = subprocess.run(["lsof", "-t", os.path.join(ROOT, ".locks", "gpu.lock")], capture_output=True,
                             text=True).stdout.split()
        return [int(p) for p in out]
    except Exception:
        return []


def main():
    brief = "--brief" in sys.argv
    files = set(os.listdir(EXR)) if os.path.isdir(EXR) else set()
    rows, missing_total, done_total, exp_total = [], 0, 0, 0
    for name, a, b in FRAMES:
        exp = b - a + 1
        miss = [f for f in range(a, b + 1)
                if not ("%s_%04d.exr" % (name, f) in files
                        and os.path.getsize(os.path.join(EXR, "%s_%04d.exr" % (name, f))) > 0)]
        done = exp - len(miss)
        rows.append((name, a, b, done, exp, miss))
        missing_total += len(miss)
        done_total += done
        exp_total += exp

    recs = []
    try:
        with open(os.path.join(EXR, "render_log.jsonl")) as fh:
            for line in fh:
                try:
                    recs.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    last = [r["seconds"] for r in recs[-20:] if "seconds" in r]
    avg = sum(last) / len(last) if last else None

    procs = []
    for label, fn in (("first render", "render.pid"), ("chain job", "render_next.pid"),
                      ("chain render", "render_next_blender.pid")):
        pid = read_pid(fn)
        if pid:
            procs.append("%s PID %d %s" % (label, pid, "ALIVE" if alive(pid) else "not running"))
    holders = [p for p in gpu_holders() if alive(p)]
    rendering = [p for p in holders if "render_film" in cmd_of(p)]
    if rendering:
        state = "render_film running on the GPU (PID %s)" % ", ".join(map(str, rendering))
    elif holders:
        state = "GPU lock held by another process (PID %s), no render_film" % ", ".join(map(str, holders))
    else:
        state = "no render process holds the GPU"

    eta = ""
    if avg and missing_total:
        eta = "%d frames missing x %.1f s = %.1f h -> about %s" % (
            missing_total, avg, missing_total * avg / 3600.0,
            time.strftime("%a %H:%M", time.localtime(time.time() + missing_total * avg)))
    elif not missing_total:
        eta = "all frames present"

    if brief:
        print("%s  %d/%d frames  %s  avg(last 20) %s  %s" % (
            time.strftime("%Y-%m-%d %H:%M"), done_total, exp_total, state,
            "%.1f s" % avg if avg else "n/a", eta))
        return
    print("Film render status  %s   (%s)" % (time.strftime("%Y-%m-%d %H:%M:%S"), EXR))
    print("%-4s %-11s %9s  %s" % ("shot", "frames", "done/exp", "missing"))
    for name, a, b, done, exp, miss in sorted(rows, key=lambda r: ORDER.index(r[0])):
        tag = "complete" if not miss else ("not started" if done == 0 else ranges(miss))
        print("%-4s %4d-%-6d %4d/%-4d  %s" % (name, a, b, done, exp, tag))
    print("total %d/%d frames done, %d missing" % (done_total, exp_total, missing_total))
    print("process: %s" % state)
    for p in procs:
        print("         %s" % p)
    print("avg seconds/frame (last %d frames): %s" % (len(last), "%.1f" % avg if avg else "n/a"))
    print("projected finish: %s" % (eta or "n/a (no timing yet)"))


if __name__ == "__main__":
    main()
