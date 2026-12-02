"""Write <out>/_remote/plan.tsv (shot<TAB>first<TAB>last) from scripts/film_shots.py, so
`launch.sh status` knows how many frames each shot has. Blender script, no scene is opened:

    blender -b --factory-startup --python scripts/remote/make_plan.py -- <plan.tsv>

launch.sh start runs it once when no plan.tsv exists and no --plan was given. film_shots.py is
written by the scene assembler; its layout is not fixed yet, so this looks for, in order:
  film_shots.plan() / film_shots.PLAN  -> [(shot, first, last), ...]    (preferred, if provided)
  film_shots.SHOTS / SHOT_LIST / FILM_SHOTS / shots  (dict name->spec or list of specs)
where a spec is a dict / object / tuple carrying a name and either first+last or a frame count
(keys tried: first|start|frame_start|f0, last|end|frame_end|f1, frames|count|length|n_frames|duration).
If nothing matches it says so and exits 0; status then shows totals as '?'. Override any time with
launch.sh start --plan "S01=1-120,S02=121-250,...".
"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("KEYS_SLOT_HELD", "1")

FIRST = ("first", "start", "frame_start", "f0", "film_start")
LAST = ("last", "end", "frame_end", "f1", "film_end")
COUNT = ("frames", "count", "length", "n_frames", "duration", "nframes")
NAME = ("name", "shot", "id", "code")


def _get(spec, keys):
    for k in keys:
        if isinstance(spec, dict) and k in spec:
            return spec[k]
        if not isinstance(spec, (dict, tuple, list)) and hasattr(spec, k):
            return getattr(spec, k)
    return None


def _row(name, spec):
    if isinstance(spec, (tuple, list)) and len(spec) >= 2 and all(isinstance(x, int) for x in spec[-2:]):
        if len(spec) == 3 and isinstance(spec[0], str):
            return spec[0], int(spec[1]), int(spec[2])
        return name, int(spec[-2]), int(spec[-1])
    name = _get(spec, NAME) or name
    a, b, n = _get(spec, FIRST), _get(spec, LAST), _get(spec, COUNT)
    if isinstance(n, (list, tuple, range)):
        n = len(n)
    if a is not None and b is not None:
        return str(name), int(a), int(b)
    if n is not None:
        a = int(a) if a is not None else 1
        return str(name), a, a + int(n) - 1
    return None


def rows_from(fs):
    for attr in ("plan", "PLAN"):
        v = getattr(fs, attr, None)
        if v is not None:
            v = v() if callable(v) else v
            return [tuple(r) for r in v]
    for attr in ("SHOTS", "SHOT_LIST", "FILM_SHOTS", "shots"):
        v = getattr(fs, attr, None)
        if v is None:
            continue
        v = v() if callable(v) else v
        items = list(v.items()) if isinstance(v, dict) else [(None, s) for s in v]
        rows = [_row(k, s) for k, s in items]
        if rows and all(rows):
            return rows
        print("[make_plan] film_shots.%s found but its entries were not understood: %r" % (attr, items[:2]))
    return None


def main():
    out = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else None
    try:
        import film_shots
    except Exception as e:
        print("[make_plan] cannot import film_shots (%s); status will show totals as '?'" % e)
        return
    rows = rows_from(film_shots)
    if not rows:
        print("[make_plan] no shot table recognised in film_shots.py; pass --plan to launch.sh")
        return
    txt = "".join("%s\t%d\t%d\n" % (n, a, b) for n, a, b in rows)
    total = sum(b - a + 1 for _n, a, b in rows)
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, "w") as f:
            f.write(txt)
    print("[make_plan] %d shots, %d frames%s" % (len(rows), total, (" -> " + out) if out else ""))
    if not out:
        print(txt)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
    sys.stdout.flush()
    os._exit(0)
