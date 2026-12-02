#!/usr/bin/env bash
# Mac-side transfer for the remote render (ssh + rsync only; nothing is ever deleted on either side).
#
#   bash scripts/remote/sync.sh push   <user@host> [port]          upload remote_bundle/files.txt to ~/keys, verify sha256
#   bash scripts/remote/sync.sh setup  <user@host> [port] [--download]  run setup_remote.sh on the host
#   bash scripts/remote/sync.sh launch <user@host> [port] -- start --shots S11,S08 ...  run launch.sh there
#   bash scripts/remote/sync.sh status <user@host> [port] [--shots S11,S08]   launch.sh status on the host
#   bash scripts/remote/sync.sh pull   <user@host> [port] [--shots S11,S08]   finished EXRs -> renders/film/exr/ (repeatable)
#   bash scripts/remote/sync.sh verify <user@host> [port] [--shots S11,S08] [--sha]   names + sizes (+ sha256) remote vs local
#
# Named jobs: put  --job NAME  right after host [port]; it picks the host copy, output folder and local folder:
#   main      keys    renders/film/exr           -> renders/film/exr       (default; shot guard applies)
#   passes    keys_b  renders/film/passes_exr     (frames stay on the host: pull refused)
#   assemble  keys_b  renders/film/assemble_exr   (frames stay on the host: pull refused)
#   buildup   keys_b  renders/film/buildup_exr   -> renders/film/buildup_exr   (REPLACES a local file whose host copy
#             changed: the reducer may re-reduce a frame under the same name; settled files only, rsync size+mtime check)
#   e.g.  sync.sh status root@HOST PORT --job passes ;  sync.sh push root@HOST PORT --job passes  (bundle -> ~/keys_b)
# Jobs other than main skip the local shot guard and renders/film/remote_shots.txt (they never overlap the Mac).
#
# Shot split with the local render (see README "Splitting with the local render"):
#   launch ... start --shots X  refuses any shot this Mac has started or is about to start
#                               (scripts/remote/local_shots.py --check) and records X in renders/film/remote_shots.txt;
#   pull never fetches frames of a shot this Mac has started (so two machines never mix inside a shot).
# push uploads only remote_bundle/files.txt (scene, textures it needs, scripts): no local frames are needed.
#
# Host and port come only from the arguments (port defaults to 22). Authentication is whatever
# your ssh already does (key in ssh-agent / ~/.ssh/config); no key or password is stored here.
# Environment (optional):
#   REMOTE_DIR=keys                 project folder on the host, relative to its home (no spaces)
#   REMOTE_OUT=renders/film/exr     frames folder, relative to REMOTE_DIR (same as launch.sh --out)
#   LOCAL_FRAMES=<root>/renders/film/exr   (the local render's own output folder: one folder for film_post)
#   SETTLE_MIN=2                    pull only frames not modified for this many minutes (never a file
#                                   that is still being written or compacted)
#   FORCE=1                         push even if the bundle manifest says ready=false; launch despite the shot guard
#   SSH_BIN=ssh  SSH_EXTRA="-i ~/.ssh/other_key"    ssh binary / extra ssh options
# rsync options: -a (times, perms) --partial (resume a broken upload of the 400 MB .blend)
# --timeout=300; no -z (EXR / .blend / VDB are already compressed); no --delete, no
# --remove-source-files; pull adds --ignore-existing (a frame already here is never overwritten) and
# --partial-dir=.rsync-partial (half-transferred frames never appear under their final name).
# Works with macOS's bundled openrsync (protocol 29) and GNU rsync 3.x on the host.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
REMOTE_DIR="${REMOTE_DIR:-keys}"
REMOTE_OUT="${REMOTE_OUT:-renders/film/exr}"
LOCAL_FRAMES="${LOCAL_FRAMES:-$ROOT/renders/film/exr}"
SETTLE_MIN="${SETTLE_MIN:-2}"
SSH_BIN="${SSH_BIN:-ssh}"
SSH_EXTRA="${SSH_EXTRA:-}"
BUNDLE="$ROOT/remote_bundle"

die() { echo "sync.sh: $*" >&2; exit 1; }
usage() { sed -n '2,16p' "$0"; exit 1; }

CMD="${1:-}"; HOST="${2:-}"
[ -n "$CMD" ] && [ -n "$HOST" ] || usage
shift 2
PORT=22
if [ $# -gt 0 ] && [[ "$1" =~ ^[0-9]+$ ]]; then PORT="$1"; shift; fi
JOB=main; NOPULL=0; REPLACE=0
if [ "${1:-}" = "--job" ]; then
  JOB="${2:-}"; shift 2
  case "$JOB" in
    main) ;;
    passes) REMOTE_DIR=keys_b; REMOTE_OUT=renders/film/passes_exr; NOPULL=1;;
    assemble) REMOTE_DIR=keys_b; REMOTE_OUT=renders/film/assemble_exr; NOPULL=1;;
    buildup) REMOTE_DIR=keys_b; REMOTE_OUT=renders/film/buildup_exr; LOCAL_FRAMES="$ROOT/renders/film/buildup_exr"; REPLACE=1;;
    *) die "unknown --job $JOB (main, passes, assemble, buildup)";;
  esac
fi
[[ "$HOST" =~ ^[A-Za-z0-9._@-]+$ ]] || die "host must look like user@host (got: $HOST)"
ONLY_SHOTS=""; SHA=0
if [ "$CMD" != launch ] && [ "$CMD" != setup ]; then
  while [ $# -gt 0 ]; do
    case "$1" in
      --shots) ONLY_SHOTS="$2"; shift 2;;
      --sha) SHA=1; shift;;
      *) die "unknown option: $1";;
    esac
  done
  [[ "$ONLY_SHOTS" =~ ^[A-Za-z0-9,]*$ ]] || die "--shots must look like S11,S08"
fi
# keep only lines whose file name starts with one of the shots in $1 (empty = all)
filter_shots() {
  if [ -z "$1" ]; then cat; return; fi
  grep -E "^($(echo "$1" | sed 's/,/|/g'))_"
}
case "$REMOTE_DIR" in *" "*) die "REMOTE_DIR must not contain spaces";; esac

SSH_OPTS="-p $PORT -o ServerAliveInterval=30 -o ServerAliveCountMax=6 $SSH_EXTRA"
# shellcheck disable=SC2086
rssh() { "$SSH_BIN" $SSH_OPTS "$HOST" "$@"; }
RSH="$SSH_BIN $SSH_OPTS"
RSYNC_COMMON=(-a --partial --timeout=300)

push() {
  [ -s "$BUNDLE/files.txt" ] || die "no $BUNDLE/files.txt: run  python3 scripts/remote/bundle.py  first"
  if [ "${FORCE:-0}" != 1 ]; then
    python3 -c 'import json,sys; m=json.load(open(sys.argv[1])); sys.exit(0 if m.get("ready") else 1)' \
      "$BUNDLE/manifest.json" || die "bundle manifest says ready=false (see remote_bundle/summary.txt); FORCE=1 to push anyway"
  fi
  local n size
  n=$(grep -c . "$BUNDLE/files.txt")
  size=$(python3 -c 'import json,sys; print("%.1f MB" % (json.load(open(sys.argv[1]))["total_bytes"]/1e6))' "$BUNDLE/manifest.json" 2>/dev/null || echo "?")
  echo "push: $n files ($size) -> $HOST:$REMOTE_DIR/ (port $PORT)"
  rssh "command -v rsync >/dev/null" || die "rsync missing on the host: ssh -p $PORT $HOST 'sudo apt-get update && sudo apt-get install -y rsync'"
  rssh "mkdir -p $REMOTE_DIR" || die "cannot create ~/$REMOTE_DIR on the host"
  rsync "${RSYNC_COMMON[@]}" --files-from="$BUNDLE/files.txt" -e "$RSH" "$ROOT/" "$HOST:$REMOTE_DIR/" \
    || die "rsync failed (re-run push: it resumes)"
  echo "push: verifying sha256 on the host ..."
  if rssh "cd $REMOTE_DIR && if command -v sha256sum >/dev/null; then sha256sum -c --quiet remote_bundle/SHA256SUMS; else shasum -a 256 -c --quiet remote_bundle/SHA256SUMS; fi"; then
    echo "push: OK, all files verified on the host"
  else
    die "sha256 mismatch on the host (re-run push)"
  fi
}

setup() {
  local a=""
  [ "${1:-}" = "--download" ] && a="--download"
  # shellcheck disable=SC2086
  "$SSH_BIN" -t $SSH_OPTS "$HOST" "bash $REMOTE_DIR/scripts/remote/setup_remote.sh $a"
}

launch() {
  [ "${1:-}" = "--" ] && shift
  [ $# -gt 0 ] || die "usage: sync.sh launch <user@host> [port] -- start|stop|status [launch.sh options]"
  local q="" x shots="" prev=""
  for x in "$@"; do
    q="$q $(printf '%q' "$x")"
    [ "$prev" = "--shots" ] && shots="$x"
    prev="$x"
  done
  if [ "$1" = start ] && [ "$JOB" = main ]; then
    [ -n "$shots" ] || die "start needs --shots with WHOLE shots for the remote (see: python3 scripts/remote/local_shots.py)"
    if [ "$shots" = all ]; then
      [ "${FORCE:-0}" = 1 ] || die "--shots all would overlap the local render; FORCE=1 if this Mac renders nothing"
    elif ! python3 "$HERE/local_shots.py" --check "$shots"; then
      [ "${FORCE:-0}" = 1 ] || die "shot guard refused (FORCE=1 overrides)"
    fi
    mkdir -p "$ROOT/renders/film"
    echo "$(date '+%F %T') $HOST $shots" >> "$ROOT/renders/film/remote_shots.txt"
  fi
  rssh "bash $REMOTE_DIR/scripts/remote/launch.sh$q"
}

status() { rssh "bash $REMOTE_DIR/scripts/remote/launch.sh status --out $REMOTE_OUT${ONLY_SHOTS:+ --shots $ONLY_SHOTS}"; }

pull() {
  local list n
  [ "$NOPULL" = 0 ] || die "job $JOB: its frames stay on the host (no pull)"
  mkdir -p "$LOCAL_FRAMES" || die "cannot create $LOCAL_FRAMES"
  list="$(mktemp "${TMPDIR:-/tmp}/keys_pull.XXXXXX")"
  # settled, non-empty frames only (not *.compact_tmp.exr, not files written in the last SETTLE_MIN minutes)
  rssh "cd $REMOTE_DIR/$REMOTE_OUT 2>/dev/null && find . -maxdepth 1 -type f -name 'S[0-9]*_[0-9]*.exr' ! -name '*tmp*' -size +0 -mmin +$SETTLE_MIN | sed 's|^\./||' | sort" > "$list" \
    || { rm -f "$list"; die "cannot list $REMOTE_DIR/$REMOTE_OUT on the host"; }
  filter_shots "$ONLY_SHOTS" < "$list" > "$list.f"; mv "$list.f" "$list"
  local mine=""
  # guard only when pulling into the film folder itself (not e.g. renders/parity/optix)
  if [ "$(cd "$LOCAL_FRAMES" && pwd -P)" = "$(cd "$ROOT/renders/film/exr" 2>/dev/null && pwd -P)" ]; then
    mine="$(python3 "$HERE/local_shots.py" --started 2>/dev/null || true)"
  fi
  if [ -n "$mine" ]; then        # never mix: drop frames of shots this Mac has started
    local before after
    before=$(grep -c . "$list" || true)
    grep -vE "^($(echo "$mine" | sed 's/,/|/g'))_" "$list" > "$list.f" || true; mv "$list.f" "$list"
    after=$(grep -c . "$list" || true)
    [ "$before" = "$after" ] || echo "pull: WARNING skipped $((before - after)) frame(s) of shots this Mac has started ($mine)"
  fi
  n=$(grep -c . "$list" || true)
  local have=0 f
  while IFS= read -r f; do [ -f "$LOCAL_FRAMES/$f" ] && have=$((have + 1)); done < "$list"
  if [ "$REPLACE" = 1 ]; then          # same name, new content on the host -> replaced here (size+mtime differ)
    echo "pull: $n settled file(s) on the host, $have already here (changed ones are replaced) -> $LOCAL_FRAMES"
    if [ "$n" -gt 0 ]; then
      rsync "${RSYNC_COMMON[@]}" --partial-dir=.rsync-partial --files-from="$list" -e "$RSH" \
        "$HOST:$REMOTE_DIR/$REMOTE_OUT/" "$LOCAL_FRAMES/" || { rm -f "$list"; die "rsync failed (re-run pull: it resumes)"; }
    fi
  else
  echo "pull: $n settled frame(s) on the host, $have already here, fetching $((n - have)) -> $LOCAL_FRAMES"
  if [ "$((n - have))" -gt 0 ]; then
    rsync "${RSYNC_COMMON[@]}" --ignore-existing --partial-dir=.rsync-partial --files-from="$list" -e "$RSH" \
      "$HOST:$REMOTE_DIR/$REMOTE_OUT/" "$LOCAL_FRAMES/" || { rm -f "$list"; die "rsync failed (re-run pull: it resumes)"; }
  fi
  fi
  rm -f "$list"
  echo "pull: local frames now $(find "$LOCAL_FRAMES" -maxdepth 1 -name 'S*_*.exr' | wc -l | tr -d ' ')"
}

verify() {
  local sha=$SHA rl ll
  local PYL='import hashlib,os,sys
d, sha = sys.argv[1], sys.argv[2] == "1"
def h(p):
    x = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""): x.update(b)
    return x.hexdigest()
for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
    p = os.path.join(d, n)
    if n.startswith("S") and n.endswith(".exr") and "tmp" not in n and os.path.isfile(p):
        print(n, os.path.getsize(p), h(p) if sha else "-")'
  rl="$(mktemp "${TMPDIR:-/tmp}/keys_vr.XXXXXX")"; ll="$(mktemp "${TMPDIR:-/tmp}/keys_vl.XXXXXX")"
  rssh "python3 -c '$PYL' $REMOTE_DIR/$REMOTE_OUT $sha" > "$rl.all" || die "remote listing failed"
  filter_shots "$ONLY_SHOTS" < "$rl.all" > "$rl"; rm -f "$rl.all"
  # local side: only the shots the host has (or --shots), so the Mac's own shots are not reported
  python3 -c "$PYL" "$LOCAL_FRAMES" "$sha" | filter_shots "$ONLY_SHOTS" > "$ll.all"
  if [ -z "$ONLY_SHOTS" ]; then
    local hs; hs="$(cut -c1-3 "$rl" | sort -u | paste -sd, -)"
    if [ -n "$hs" ]; then filter_shots "$hs" < "$ll.all" > "$ll"; else : > "$ll"; fi
  else
    mv "$ll.all" "$ll"
  fi
  rm -f "$ll.all"
  python3 - "$rl" "$ll" "$(python3 "$HERE/local_shots.py" --started 2>/dev/null || true)" <<'PY'
import sys
r = {l.split()[0]: l.split()[1:] for l in open(sys.argv[1]) if l.strip()}
l = {x.split()[0]: x.split()[1:] for x in open(sys.argv[2]) if x.strip()}
missing = sorted(set(r) - set(l)); extra = sorted(set(l) - set(r))
bad = sorted(n for n in set(r) & set(l) if r[n] != l[n])
print("verify: host %d frames, local %d, identical %d, missing locally %d, differ %d, local-only %d"
      % (len(r), len(l), len(set(r) & set(l)) - len(bad), len(missing), len(bad), len(extra)))
for n in bad[:20]: print("  DIFFERS", n, "host", r[n], "local", l[n])
mine = set(x for x in sys.argv[3].split(",") if x)
for n in missing[:10]: print("  missing locally", n, "(shot started on this Mac: pull skips it; the host must not render it)" if n[:3] in mine else "")
sys.exit(1 if bad or missing else 0)
PY
  local rc=$?
  rm -f "$rl" "$ll"
  return $rc
}

case "$CMD" in
  push) push;;
  setup) setup "$@";;
  launch) launch "$@";;
  status) status;;
  pull) pull;;
  verify) verify;;
  *) usage;;
esac
