#!/usr/bin/env bash
# Runs ON THE HOST, in the job copy (~/keys_b). Job C2 hand-over: redo all construction frames with a new
# film_assemble.py into a FRESH renders/film/assemble_exr, keeping the old one as assemble_exr_v1.
#
#   bash scripts/remote/c2_go.sh --md5 <film_assemble.py md5> [--follower PID] [--old-chains 17138,17139] --check
#   bash scripts/remote/c2_go.sh --md5 <...> [--follower PID] [--old-chains ...]          (does it)
#
# Refuses (changes nothing) unless ALL hold:
#   scripts/film_assemble.py has the given md5; the old main chains are gone (they could otherwise claim C2 chunks);
#   no worker of the old assemble job is running; the follower PID (if given) is NOT alive; no process has a file or
#   its cwd under renders/film/assemble_exr; assemble_exr_v1 does not exist yet.
# Then: mv assemble_exr -> assemble_exr_v1 (same filesystem rename; nothing deleted), mkdir a fresh assemble_exr,
# point the old assemble_c<i>.log links at _v1, and arm one chain per GPU: wait (kill -0) for that GPU's last job B
# chain (passes_exr/_remote/chain_gpu<G>b) to end QUEUE-DONE, then claim C2 chunks (jobs/assemble2.job, 4-chunk
# queue, logs renders/film/assemble2_c<i>.log). Chains: assemble_exr/_remote/chain_gpu<G>c.{pid,status,log}.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"
MD5=""; FOLLOWER=""; OLD="17138,17139"; CHECK=0
while [ $# -gt 0 ]; do
  case "$1" in
    --md5) MD5="$2"; shift 2;; --follower) FOLLOWER="$2"; shift 2;; --old-chains) OLD="$2"; shift 2;;
    --check) CHECK=1; shift;; *) echo "c2_go.sh: unknown argument $1" >&2; exit 1;;
  esac
done
cd "$ROOT" || exit 1
F=renders/film; A="$F/assemble_exr"; V="$F/assemble_exr_v1"; PST="$F/passes_exr/_remote"
bad=0; no() { echo "REFUSE: $*"; bad=1; }
[ -n "$MD5" ] || no "--md5 is required"
have="$(md5sum scripts/film_assemble.py | cut -d' ' -f1)"
[ "$have" = "$MD5" ] && echo "ok: scripts/film_assemble.py md5 $have" || no "film_assemble.py md5 is $have, expected $MD5"
for p in $(echo "$OLD" | tr ',' ' '); do
  if kill -0 "$p" 2>/dev/null; then no "old chain $p is still alive"; else echo "ok: old chain $p gone"; fi
done
for f in "$A"/_remote/*.pid; do
  [ -f "$f" ] || continue; case "$(basename "$f")" in chain_*) continue;; esac
  p="$(cat "$f")"; if kill -0 "$p" 2>/dev/null; then no "old assemble worker $(basename "$f" .pid) (pid $p) is running"; fi
done
if [ -n "$FOLLOWER" ]; then
  if kill -0 "$FOLLOWER" 2>/dev/null; then no "follower pid $FOLLOWER is alive (stop it before the move)"; else echo "ok: follower $FOLLOWER not running"; fi
fi
AP="$(cd "$A" 2>/dev/null && pwd -P)"
if [ -z "$AP" ]; then no "$A does not exist"; else
  users=""
  for d in /proc/[0-9]*; do
    pid="${d#/proc/}"; [ "$pid" = "$$" ] && continue
    if { readlink "$d/cwd"; ls -l "$d/fd" 2>/dev/null | awk '{print $NF}'; } 2>/dev/null | grep -q "^$AP"; then
      users="$users $pid($(tr '\0' ' ' < "$d/cmdline" 2>/dev/null | cut -c1-60))"
    fi
  done
  [ -z "$users" ] && echo "ok: no process has files open or its cwd in $A" || no "processes using $A:$users"
fi
[ -e "$V" ] && no "$V already exists"
echo "job B chains: gpu0b $(cat "$PST/chain_gpu0b.status" 2>/dev/null | cut -c1-70) | gpu1b $(cat "$PST/chain_gpu1b.status" 2>/dev/null | cut -c1-70)"
[ "$bad" = 0 ] || { echo "c2_go: nothing changed"; exit 1; }
if [ "$CHECK" = 1 ]; then echo "CHECK OK (nothing changed)"; exit 0; fi

mv "$A" "$V" || { echo "c2_go: mv failed; nothing else done"; exit 1; }
mkdir -p "$A/_remote"
for l in "$F"/assemble_c*.log; do
  [ -L "$l" ] || continue; t="$(readlink "$l")"; ln -sfn "${t/\/assemble_exr\//\/assemble_exr_v1\/}" "$l"
done
echo "moved $A -> $V; fresh $A created"
for g in 0 1; do
  ap="$(cat "$PST/chain_gpu${g}b.pid" 2>/dev/null)"; st="$(cat "$PST/chain_gpu${g}b.status" 2>/dev/null)"
  # a finished follow-up chain: never wait on its (possibly reused) pid
  if ! { [ -n "$ap" ] && kill -0 "$ap" 2>/dev/null && tr '\0' ' ' < "/proc/$ap/cmdline" | grep -q chain.sh; }; then ap=999999999; fi
  setsid nohup bash "$HERE/chain.sh" --after-chain "$ap" --after-status "$ROOT/$PST/chain_gpu${g}b.status" --gpu "$g" \
    --name "chain_gpu${g}c" --seq assemble2 > /dev/null 2>&1 < /dev/null &
done
sleep 2
for g in 0 1; do echo "gpu$g C2 chain pid $(cat "$A/_remote/chain_gpu${g}c.pid") | $(cat "$A/_remote/chain_gpu${g}c.status")"; done
