#!/usr/bin/env python3
"""Which shots has THIS Mac started? Plain Python 3, read-only. Used to split the film by whole shots
between the local render and the rented machine (never two machines' noise inside one shot).

    python3 scripts/remote/local_shots.py                 # table per shot
    python3 scripts/remote/local_shots.py --suggest 4     # 4 unstarted shots from the far end of the Mac's queue
    python3 scripts/remote/local_shots.py --check S11,S08 # exit 1 if any of them is started/next on this Mac
    python3 scripts/remote/local_shots.py --started       # comma list of shots this Mac has started (for sync.sh)

A shot counts as STARTED LOCALLY when any of these mentions it:
  renders/film/render.log            (render_film.py --log text log: "... S10_1177.exr  55.5 s ...")
  renders/film/exr/render_log.jsonl  (render_film.py's per-frame records, written only by the machine that rendered)
  renders/film/exr/.tmp_Sxx_*.exr    (a frame being written right now)
The shot right after the last started one in the Mac's queue is reported as NEXT (it may be loading,
which writes nothing for a minute); --check refuses it too.
Frames in renders/film/exr/ with no local log entry were pulled from the remote machine.
Shots handed to the remote are recorded by `sync.sh launch` in renders/film/remote_shots.txt.

Mac queue order (coordinator): S10 S06 S01 S09 S04 S03 S02 S07 S05 S08 S11; override with
--order or KEYS_MAC_ORDER="S10,S06,...".
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MAC_ORDER = "S10,S06,S01,S09,S04,S03,S02,S07,S05,S08,S11"
SHOT_RE = re.compile(r"\b(S\d{2})_\d{4}\.exr\b")


def state(root, order):
    film = os.path.join(root, "renders", "film")
    exr = os.path.join(film, "exr")
    plan = {}
    try:
        for line in open(os.path.join(root, "remote_bundle", "plan.tsv")):
            p = line.split()
            if len(p) >= 3:
                plan[p[0]] = int(p[2]) - int(p[1]) + 1
    except OSError:
        pass
    shots = list(dict.fromkeys(order + sorted(plan)))
    started, logged = set(), {}
    try:
        for line in open(os.path.join(film, "render.log"), errors="replace"):
            for s in SHOT_RE.findall(line):
                started.add(s)
    except OSError:
        pass
    try:
        for line in open(os.path.join(exr, "render_log.jsonl"), errors="replace"):
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            m = SHOT_RE.search(rec.get("file", "")) or None
            s = rec.get("shot") or (m.group(1) if m else None)
            if s:
                started.add(s)
                logged.setdefault(s, set()).add(rec.get("file"))
    except OSError:
        pass
    files = {}
    tmp = set()
    if os.path.isdir(exr):
        for n in os.listdir(exr):
            m = re.match(r"^(\.tmp_)?(S\d{2})_\d{4}\.exr$", n)
            if not m:
                continue
            if m.group(1):
                tmp.add(m.group(2))
            elif os.path.getsize(os.path.join(exr, n)) > 0:
                files.setdefault(m.group(2), set()).add(n)
    started |= tmp
    remote = set()
    try:
        for line in open(os.path.join(film, "remote_shots.txt")):
            remote |= {x for x in re.split(r"[\s,]+", line.strip()) if re.match(r"^S\d{2}$", x)}
    except OSError:
        pass
    nxt = None
    idx = [order.index(s) for s in started if s in order]
    if idx and max(idx) + 1 < len(order):
        nxt = order[max(idx) + 1]
    elif not idx and order:
        nxt = order[0]          # nothing logged yet: the queue head may be loading
    return dict(shots=shots, plan=plan, started=started, tmp=tmp, files=files, logged=logged, remote=remote,
                next=nxt, order=order)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--order", default=os.environ.get("KEYS_MAC_ORDER", MAC_ORDER))
    ap.add_argument("--suggest", type=int, default=None)
    ap.add_argument("--check", default=None)
    ap.add_argument("--started", action="store_true")
    a = ap.parse_args()
    order = [x.strip() for x in a.order.split(",") if x.strip()]
    st = state(a.root, order)
    blocked = st["started"] | ({st["next"]} if st["next"] else set())

    if a.started:
        print(",".join(sorted(st["started"])))
        return 0
    if a.check:
        want = [x.strip() for x in a.check.split(",") if x.strip()]
        bad = [s for s in want if s in blocked]
        unknown = [s for s in want if st["plan"] and s not in st["plan"]]
        dup = [s for s in want if s in st["remote"]]
        if unknown:
            print("unknown shot(s): %s" % ", ".join(unknown))
        if dup:
            print("note: already handed to the remote before (renders/film/remote_shots.txt): %s" % ", ".join(dup))
        if bad:
            print("REFUSED: started (or next up) on this Mac: %s" % ", ".join(
                "%s(%s)" % (s, "next" if s == st["next"] and s not in st["started"] else "started") for s in bad))
            return 1
        if unknown:
            return 1
        print("ok: %s not started on this Mac" % ",".join(want))
        return 0
    if a.suggest is not None:
        free = [s for s in reversed(order) if s not in blocked and s not in st["remote"]]
        pick = free[:a.suggest]
        print(",".join(pick))
        if len(pick) < a.suggest:
            print("only %d shot(s) are still free" % len(pick), file=sys.stderr)
        return 0

    print("Mac queue: %s   (next up: %s)" % (" ".join(order), st["next"] or "-"))
    print("%-5s %6s %8s %8s  %s" % ("shot", "frames", "local", "pulled", "state"))
    for s in st["shots"]:
        n = st["plan"].get(s)
        loc = len(st["logged"].get(s, set()))
        have = len(st["files"].get(s, set()))
        pulled = max(0, have - loc) if s not in st["started"] else 0
        if s in st["started"]:
            stt = "STARTED on this Mac" + (" (writing)" if s in st["tmp"] else "")
            if n and loc >= n:
                stt = "done on this Mac"
        elif s == st["next"]:
            stt = "NEXT on this Mac"
        elif s in st["remote"]:
            stt = "assigned to remote"
        else:
            stt = "free"
        print("%-5s %6s %8d %8d  %s" % (s, n if n else "?", loc, pulled, stt))
    free = [s for s in reversed(order) if s not in blocked and s not in st["remote"]]
    print("free for the remote, far end first: %s" % (",".join(free) or "none"))
    if st["remote"]:
        print("assigned to the remote so far: %s" % ",".join(sorted(st["remote"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
