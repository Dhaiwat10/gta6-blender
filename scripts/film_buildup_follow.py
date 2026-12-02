"""Build-up film: follow the construction + light-pass renders and reduce frames as they land (stdlib only;
runs on the render host from its own scripts copy, never from the render workers' scripts folder).

    nohup nice -n 10 python3 scripts/film_buildup_follow.py \
        --blender ~/blender/blender-5.3.0-linux-x64/blender \
        --assemble ~/keys_b/renders/film/assemble_exr --passes ~/keys_b/renders/film/passes_exr \
        --out ~/keys_b/renders/film/buildup_exr --procs 3 > follow.log 2>&1 &

Every round: if any input frame (final name only: render_film.py writes .tmp_* and renames when complete;
the reducer also skips files younger than 5 s) has a missing or older stage file, run --procs reducer
processes in parallel (film_buildup_reduce.py --part k/N; it skips up-to-date outputs, so a restart
costs nothing), else sleep --poll seconds. Inputs are only read, never touched. Exits by itself when all
489 construction and 645 light-pass frames (film_buildup_plan) exist and every stage file they need is
up to date, with one final "FOLLOW DONE" line of counts. A PID file is written next to the log.
"""
import argparse
import json
import os
import subprocess
import sys
import time

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS)
import film_buildup_plan as plan  # noqa: E402


def log(msg):
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


def expected(sched):
    """{(kind, shot, frame): [stages]} for every frame the build-up film needs from each input kind."""
    want = {}
    for s in sched:
        for kind, rkey, skey in (("assemble", "assemble_range", "assemble_stages"),
                                 ("passes", "pass_range", "pass_stages")):
            a, b = s[rkey]
            for f in range(a, b + 1):
                st = plan.frame_info(f, sched)[skey]
                if st:
                    want[(kind, s["name"], f)] = st
    return want


def status(want, dirs, out):
    have_in = {"assemble": 0, "passes": 0}
    todo, done_files, total_files = 0, 0, 0
    for (kind, shot, f), st in want.items():
        src = os.path.join(dirs[kind], "%s_%04d.exr" % (shot, f))
        total_files += len(st)
        if not os.path.exists(src):
            continue
        have_in[kind] += 1
        ms = os.path.getmtime(src)
        for k in st:
            o = os.path.join(out, "%s_%04d_s%d.exr" % (shot, f, k))
            if os.path.exists(o) and os.path.getmtime(o) >= ms:
                done_files += 1
            else:
                todo += 1
    return have_in, todo, done_files, total_files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender", required=True)
    ap.add_argument("--assemble", required=True)
    ap.add_argument("--passes", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--procs", type=int, default=3)
    ap.add_argument("--poll", type=int, default=60)
    ap.add_argument("--pidfile", default=None)
    a = ap.parse_args()
    out = os.path.abspath(os.path.expanduser(a.out))
    dirs = {"assemble": os.path.abspath(os.path.expanduser(a.assemble)),
            "passes": os.path.abspath(os.path.expanduser(a.passes))}
    os.makedirs(out, exist_ok=True)
    logs = os.path.join(out, "_follow_logs")
    os.makedirs(logs, exist_ok=True)
    pidfile = a.pidfile or os.path.join(out, "_follow.pid")
    open(pidfile, "w").write(str(os.getpid()))
    sched = plan.schedule()
    want = expected(sched)
    n_exp = {k: sum(1 for w in want if w[0] == k) for k in ("assemble", "passes")}
    log("follow: expecting %d construction + %d light-pass frames, %d stage files -> %s"
        % (n_exp["assemble"], n_exp["passes"], sum(len(v) for v in want.values()), out))
    rnd, t_start, n_err = 0, time.time(), 0
    while True:
        have, todo, done, total = status(want, dirs, out)
        if todo == 0:
            if have == n_exp and done == total:
                log("FOLLOW DONE: inputs %d/%d construction + %d/%d light-pass, stage files %d/%d, "
                    "reducer errors %d, rounds %d, %.1f min"
                    % (have["assemble"], n_exp["assemble"], have["passes"], n_exp["passes"], done, total,
                       n_err, rnd, (time.time() - t_start) / 60))
                break
            time.sleep(a.poll)
            continue
        rnd += 1
        log("round %d: inputs %d/%d + %d/%d, stage files done %d/%d, to do %d"
            % (rnd, have["assemble"], n_exp["assemble"], have["passes"], n_exp["passes"], done, total, todo))
        procs = []
        for k in range(1, a.procs + 1):
            lf = open(os.path.join(logs, "round%03d_part%d.log" % (rnd, k)), "w")
            cmd = [a.blender, "-b", "--factory-startup", "--python", os.path.join(SCRIPTS, "film_buildup_reduce.py"),
                   "--", "--assemble", dirs["assemble"], "--passes", dirs["passes"], "--out", out,
                   "--part", "%d/%d" % (k, a.procs)]
            procs.append((subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT), lf))
        t0 = time.time()
        nfr = 0
        for p, lf in procs:
            p.wait()
            lf.close()
            for line in open(lf.name):
                if line.startswith("{"):
                    e = json.loads(line)
                    nfr += e.get("event") == "frame"
                    if e.get("event") == "error":
                        n_err += 1
                        log("reducer error: %s" % line.strip())
        log("round %d: %d frames reduced in %.0f s" % (rnd, nfr, time.time() - t0))
        if nfr == 0:
            time.sleep(a.poll)        # e.g. only inputs younger than 5 s: wait for them
    try:
        os.remove(pidfile)
    except OSError:
        pass


if __name__ == "__main__":
    main()
