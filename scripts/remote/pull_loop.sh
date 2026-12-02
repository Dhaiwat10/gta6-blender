#!/usr/bin/env bash
# Detached pull / watch loop (runs on the Mac). Every INTERVAL seconds: query the host, sync.sh pull (jobs whose
# frames come to the Mac), append one status line to the job's log. Notable events also go to the job's event
# log (FIRST20, WORKER_STARTED, SHOT_DONE <shot>, ALERT ..., DONE). Stops by itself when the job is complete:
#   main / buildup: the host has every planned frame, all are pulled and `sync.sh verify --sha` is clean
#   passes / assemble (frames stay on the host): the host has every planned frame
#
#   nohup bash scripts/remote/pull_loop.sh root@HOST PORT > /dev/null 2>&1 &          (JOB=main)
#   JOB=passes DISK_PCT=70 nohup bash scripts/remote/pull_loop.sh root@HOST PORT > /dev/null 2>&1 &
#   stop: kill $(cat renders/film/remote_pull.pid)   (job X: renders/film/remote_pull_X.pid)
#
# Files: main -> renders/film/remote.log, remote_events.log, remote_pull.pid;
#        job X -> renders/film/remote_X.log, remote_events_X.log, remote_pull_X.pid
# Env: JOB (main), INTERVAL (300), STALL_MIN (10), DISK_PCT (80; a list such as 60,70 alerts once per threshold)
set -u
HOST="${1:?usage: pull_loop.sh user@host [port]}"; PORT="${2:-22}"
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"
JOB="${JOB:-main}"; INTERVAL="${INTERVAL:-300}"; STALL_MIN="${STALL_MIN:-10}"; DISK_PCT="${DISK_PCT:-80}"
PULL=1
case "$JOB" in
  main) REMOTE_DIR=keys; REMOTE_OUT=renders/film/exr; LOCAL="$ROOT/renders/film/exr"; SFX="";;
  passes) REMOTE_DIR=keys_b; REMOTE_OUT=renders/film/passes_exr; LOCAL=""; PULL=0; SFX="_passes";;
  assemble) REMOTE_DIR=keys_b; REMOTE_OUT=renders/film/assemble_exr; LOCAL=""; PULL=0; SFX="_assemble";;
  buildup) REMOTE_DIR=keys_b; REMOTE_OUT=renders/film/buildup_exr; LOCAL="$ROOT/renders/film/buildup_exr"; SFX="_buildup";;
  *) echo "pull_loop.sh: unknown JOB $JOB" >&2; exit 1;;
esac
LOG="$ROOT/renders/film/remote$SFX.log"; EV="$ROOT/renders/film/remote_events$SFX.log"
PIDF="$ROOT/renders/film/remote_pull$SFX.pid"; ALF="$ROOT/renders/film/.pull_alerts$SFX"
mkdir -p "$ROOT/renders/film"; [ -n "$LOCAL" ] && mkdir -p "$LOCAL"
echo $$ > "$PIDF"
trap 'rm -f "$PIDF"' EXIT
SSH=(ssh -p "$PORT" -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30)
JOBARG=(); [ "$JOB" = main ] || JOBARG=(--job "$JOB")
export KEYS_MAC_ORDER=""          # the Mac renders nothing: no shot is "next" for the guard

ts() { date '+%F %T %Z'; }
event() { echo "$(ts) $*" >> "$EV"; echo "$(ts) EVENT $*" >> "$LOG"; }

read -r -d '' QUERY <<'PY'
import glob, json, os, re, shutil, sys, time
d, out, job = sys.argv[1], sys.argv[2], sys.argv[3]
os.chdir(os.path.expanduser("~/" + d))
st = os.path.join(out, "_remote")
def rd(p):
    try: return open(p).read().strip()
    except OSError: return ""
plan = []
for p in [os.path.join(st, "plan.tsv")] + (["remote_bundle/plan.tsv"] if job == "main" else []):
    if os.path.exists(p):
        for ln in open(p):
            f = ln.split()
            if len(f) >= 3 and f[1].isdigit() and f[2].isdigit(): plan.append((f[0], int(f[1]), int(f[2])))
        break
want = set((s, f) for s, a, b in plan for f in range(a, b + 1))
FR = re.compile(r"^(S\d+)_(\d+)(?:_s\d+)?\.exr$")     # S01_0043.exr, reduced S01_0043_s2.exr
have = []
if os.path.isdir(out):
    for n in os.listdir(out):
        m = FR.match(n)
        if m and (not want or (m.group(1), int(m.group(2))) in want):
            p = os.path.join(out, n)
            if os.path.getsize(p) > 0: have.append((m.group(1), int(m.group(2)), os.path.getmtime(p)))
mt = sorted(x[2] for x in have)
start = 0.0
for ln in rd(os.path.join(st, "launch.env")).splitlines():
    if ln.startswith("START_EPOCH="): start = float(ln.split("=", 1)[1] or 0)
gpus = {}
for lg in sorted(l for l in glob.glob(os.path.join(st, "*.log")) if not os.path.basename(l).startswith("chain_")):
    tag = os.path.basename(lg)[:-4]
    t = [float(x) for x in re.findall(r"\[render_film\] S\d+_\d+\.exr\s+(\d+(?:\.\d+)?)\s*s", open(lg, errors="replace").read())]
    pid = rd(os.path.join(st, tag + ".pid"))
    chunk = re.search(r"^CHUNK=(\d+)/(\d+)", rd(os.path.join(st, tag + ".env")), re.M)
    g = dict(n=len(t), spf=round(sum(t[-20:]) / len(t[-20:]), 1) if t else None,
             alive=bool(pid) and os.path.exists("/proc/" + pid), exit=rd(os.path.join(st, tag + ".exit")))
    if chunk:
        i, n = int(chunk.group(1)), int(chunk.group(2))
        tot = sum(1 for s, f in want if (f - 1) % n == i - 1)
        dn = sum(1 for s, f, _ in have if (f - 1) % n == i - 1)
        g.update(chunk="%d/%d" % (i, n), ctot=tot, cdone=dn)
        if g["spf"] and g["alive"]:
            g["ceta"] = time.time() + (tot - dn) * g["spf"] * 1.05
    gpus[tag] = g
chains = {os.path.basename(p)[9:-7]: rd(p) for p in glob.glob(os.path.join(st, "chain_gpu*.status"))}
bdir = os.path.expanduser("~/keys_b/renders/film/buildup_exr")
nbuild = len([n for n in os.listdir(bdir) if n.endswith(".exr") and not n.startswith(".")]) if os.path.isdir(bdir) else -1
du = shutil.disk_usage(os.path.expanduser("~"))
wall = None
if len(mt) >= 6:
    k = mt[-41:]
    wall = (k[-1] - k[0]) / (len(k) - 1)
per = {}
for s, f, _ in have: per[s] = per.get(s, 0) + 1
print(json.dumps(dict(now=time.time(), host=len(have), expected=len(want),
                      plan={s: sum(1 for x, f in want if x == s) for s in dict.fromkeys(p[0] for p in plan)},
                      per=per, newest=mt[-1] if mt else 0, start=start, gpus=gpus, chains=chains, nbuild=nbuild,
                      disk=round(100.0 * du.used / du.total, 1), wall=wall)))
PY

FIRST20=0; DONE_SHOTS=""; ALERTS=""; SEEN=""; START=$(date +%s)
alert_once() {   # key, text
  case " $ALERTS " in *" $1 "*) return;; esac
  ALERTS="$ALERTS $1"; event "ALERT $2"
}
event "START $JOB loop pid $$ host $HOST port $PORT interval ${INTERVAL}s"

while :; do
  J="$("${SSH[@]}" "$HOST" "python3 - '$REMOTE_DIR' '$REMOTE_OUT' '$JOB'" <<<"$QUERY" 2>/dev/null)"
  if [ -z "$J" ]; then
    echo "$(ts) host query FAILED (ssh)" >> "$LOG"; alert_once ssh "cannot reach the host"
    sleep "$INTERVAL"; continue
  fi
  ALERTS="${ALERTS/ ssh/}"
  PULLMSG=""; NLOCAL=0; LOCAL_PER=""
  if [ "$PULL" = 1 ]; then
    PULLMSG="$(bash "$HERE/sync.sh" pull "$HOST" "$PORT" ${JOBARG[@]+"${JOBARG[@]}"} 2>&1 | grep '^pull:' | sed "s|$ROOT/||" | tr '\n' ' ')"
    NLOCAL=$(find "$LOCAL" -maxdepth 1 -name 'S*_*.exr' | wc -l | tr -d ' ')
    LOCAL_PER="$(find "$LOCAL" -maxdepth 1 -name 'S*_*.exr' -exec basename {} \; | cut -c1-3 | sort | uniq -c | awk '{printf "%s=%s ", $2, $1}')"
  fi
  OUTL="$(python3 - "$J" "$NLOCAL" "$LOCAL_PER" "$START" "$STALL_MIN" "$DISK_PCT" "$PULL" <<'PY'
import json, sys, time
j = json.loads(sys.argv[1]); nloc = int(sys.argv[2]); start = float(sys.argv[4]); pull = sys.argv[7] == "1"
lp = dict(x.split("=") for x in sys.argv[3].split())
exp = j["expected"]; now = time.time()
def hm(t): return time.strftime("%H:%M %Z", time.localtime(t))
parts = []
for k, v in j["gpus"].items():
    s = "%s %s s/f (%d fr, %s" % (k, v["spf"], v["n"], "alive" if v["alive"] else "exit " + (v["exit"] or "?"))
    if "chunk" in v:
        s += ", chunk %s %d/%d" % (v["chunk"], v["cdone"], v["ctot"]) + (", ETA %s" % hm(v["ceta"]) if v.get("ceta") else "")
    parts.append(s + ")")
for g, c in sorted(j["chains"].items()):
    if not c.startswith("STARTED"): parts.append("gpu%s chain: %s" % (g, c[:70]))
left = exp - j["host"]
etas = [v["ceta"] for v in j["gpus"].values() if v.get("ceta")]
waiting = [g for g, c in j["chains"].items() if c.startswith("WAITING")]
if left <= 0 and exp:
    eta, w = "done", "n/a"
elif etas and not waiting:
    eta, w = hm(max(etas)), ("%.1f s/frame wall" % j["wall"]) if j["wall"] else "n/a"
elif j["wall"] and not any("chunk" in v for v in j["gpus"].values()):
    eta, w = hm(now + left * j["wall"]), "%.1f s/frame wall" % j["wall"]
else:
    eta = (hm(max(etas)) + " for running chunks; " if etas else "") + ("gpu%s not started yet" % ",".join(sorted(waiting)) if waiting else "n/a")
    w = ("%.1f s/frame wall" % j["wall"]) if j["wall"] else "n/a"
pl = ("pulled %d/%d | " % (nloc, exp)) if pull else ""
nb = j.get("nbuild", -1)
print("STATUS host %d/%d %s| %s | %s | finish %s | disk %.0f%% | buildup_exr %s" % (j["host"], exp, pl, "; ".join(parts) or "no workers yet", w, eta, j["disk"], nb if nb >= 0 else "none"))
if pull:
    print("DONE_SHOTS " + " ".join(sorted(s for s, n in j["plan"].items() if int(lp.get(s, 0)) >= n)))
print("FIRST20 %d" % (1 if j["host"] >= 20 else 0))
print("ALIVE " + " ".join(k for k, v in j["gpus"].items() if v["alive"]))
print("COMPLETE %d" % (1 if exp > 0 and j["host"] >= exp and (not pull or nloc >= exp) else 0))
for k, v in j["gpus"].items():
    if not v["alive"] and v["exit"] != "0" and j["host"] < exp:
        print("ALERT dead_%s worker %s is not running (exit %s) with %d/%d frames on the host" % (k, k, v["exit"] or "?", j["host"], exp))
for g, c in j["chains"].items():
    if c.startswith("ABORT"):
        print("ALERT chain_%s gpu%s %s" % (g, g, c[:160]))
if any(v["alive"] for v in j["gpus"].values()) and j["host"] < exp:
    since = now - max(j["newest"], j["start"] or 0, start)
    if since > float(sys.argv[5]) * 60:
        print("ALERT stall_%d no new frame on the host for %.0f min" % (int(j["newest"]), since / 60))
for th in sys.argv[6].split(","):
    if j["disk"] > float(th):
        print("ALERT disk%s host disk %.0f%% used (threshold %s%%)" % (th, j["disk"], th))
PY
)"
  echo "$(ts) $(echo "$OUTL" | sed -n 's/^STATUS //p')${PULLMSG:+ | $PULLMSG}" >> "$LOG"
  for g in $(echo "$OUTL" | sed -n 's/^ALIVE //p'); do
    case " $SEEN " in *" $g "*) ;; *) SEEN="$SEEN $g"; event "WORKER_STARTED $g $(echo "$OUTL" | sed -n 's/^STATUS //p')";; esac
  done
  if [ "$FIRST20" = 0 ] && echo "$OUTL" | grep -q '^FIRST20 1'; then
    FIRST20=1; event "FIRST20 $(echo "$OUTL" | sed -n 's/^STATUS //p')"
  fi
  for s in $(echo "$OUTL" | sed -n 's/^DONE_SHOTS //p'); do
    case " $DONE_SHOTS " in *" $s "*) ;; *) DONE_SHOTS="$DONE_SHOTS $s"; event "SHOT_DONE $s all frames pulled";; esac
  done
  echo "$OUTL" | grep '^ALERT ' | while read -r _ key text; do echo "$key|$text"; done > "$ALF"
  while IFS='|' read -r key text; do [ -n "$key" ] && alert_once "$key" "$text"; done < "$ALF"
  rm -f "$ALF"
  if echo "$OUTL" | grep -q '^COMPLETE 1'; then
    if [ "$PULL" = 0 ]; then
      event "DONE $(echo "$OUTL" | sed -n 's/^STATUS //p')"; exit 0
    fi
    V="$(bash "$HERE/sync.sh" verify "$HOST" "$PORT" ${JOBARG[@]+"${JOBARG[@]}"} --sha 2>&1 | grep -v 'vast.ai\|Have fun')"
    echo "$V" | sed "s/^/$(ts) /" >> "$LOG"
    if echo "$V" | grep -q 'missing locally 0, differ 0'; then
      event "DONE $(echo "$V" | grep '^verify:')"; exit 0
    fi
    alert_once verify "verify --sha not clean: $(echo "$V" | grep '^verify:')"
  fi
  sleep "$INTERVAL"
done
