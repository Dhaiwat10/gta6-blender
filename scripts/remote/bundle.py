#!/usr/bin/env python3
"""Build the upload set for a remote render (plain Python 3, read-only on the project).

    python3 scripts/remote/bundle.py                    # scan + manifest + rsync list
    python3 scripts/remote/bundle.py --tar              # ... plus remote_bundle/keys_bundle.tar
    python3 scripts/remote/bundle.py --all-sky          # also every file of the other sky modes
    python3 scripts/remote/bundle.py --scan-json X.json # reuse a previous scan (no Blender run)

What goes in (paths relative to the project root, layout preserved so scripts/common.py finds
everything through its own ROOT):
  1. the scene file (default scene/keys_scene.blend; --blend for another, e.g. a relocated copy)
  2. every external file the scene references and that is not packed: images (+ UDIM tiles,
     sequences), libraries, VDB volumes, fonts, Alembic/USD caches, external IES, disk caches.
     Found by running Blender headless on CPU once (scripts/remote/scan_deps.py, ~2 s, ~1.5 GB).
  3. the files the render scripts read at render time: asm_time.set_time() -> sky.apply_sky()
     with asm_config.SKY_MODE / SKY_KW, i.e. per time of day
         hdri        textures/hdri_info.json + textures/hdri_<time>_clean.exr (raw .hdr if no clean)
         baked       textures/sky_<time>.exr
         volumetric  assets/sky.blend + textures/clouds/*.vdb  (also baked with cloud_shadows=True)
         procedural / twilight: nothing
  4. scripts/ (all .py and other text files, no __pycache__), incl. scripts/remote/.
  5. --extra PATH (repeatable) for anything else (file or folder, relative to the root).

Writes into --out (default <root>/remote_bundle/):
  files.txt      rsync --files-from list (relative to the root) - used by sync.sh push
  manifest.json  every file with size, sha256, why it is included; problems; ready flag
  SHA256SUMS     `sha256sum -c remote_bundle/SHA256SUMS` on the remote verifies the upload
  scan.json      raw Blender scan
  summary.txt    the printed report
  plan.tsv       shot<TAB>first<TAB>last from film_shots.PLAN (dissolve handles included), via
                 make_plan.py in Blender (no scene opened); launch.sh status falls back to it
Exit status 0 = ready to push, 2 = problems (absolute paths outside the root, missing files);
sync.sh push refuses a bundle whose manifest says ready=false unless FORCE=1.
"""
import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DEFAULT = os.path.dirname(os.path.dirname(HERE))
TIMES = ("day", "golden", "dusk")
ENTRY_SCRIPTS = ("render_film.py", "film_shots.py", "render_shot.py", "film_post.py", "render_device.py")
MAC_BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"


def find_blender(arg):
    for c in (arg, os.environ.get("BLENDER"), MAC_BLENDER, shutil.which("blender")):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def human(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or u == "TB":
            return ("%.0f %s" if u == "B" else "%.1f %s") % (n, u)
        n /= 1000.0


def sha256(path, buf=8 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(buf)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------ scan (Blender, CPU, read-only)
def run_scan(blender, blend, out_json, root):
    cmd = [blender, "-b", "--factory-startup", "--python", os.path.join(HERE, "scan_deps.py"),
           "--", "--blend", blend, "--out", out_json]
    env = dict(os.environ)
    env.pop("KEYS_GPU", None)                       # never on the GPU
    print("[bundle] scanning %s with Blender (CPU, read-only) ..." % os.path.relpath(blend, root), flush=True)
    t = time.time()
    p = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if p.returncode != 0 or not os.path.isfile(out_json):
        sys.stderr.write(p.stdout[-4000:])
        raise SystemExit("[bundle] scan failed (exit %d)" % p.returncode)
    print("[bundle] scan done in %.1f s" % (time.time() - t), flush=True)


# ------------------------------------------------------------------ render-time script dependencies
def _literal(node):
    """ast.literal_eval plus `dict(k=v, ...)` calls (used in asm_config.py)."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict" and not node.args:
        return {k.arg: _literal(k.value) for k in node.keywords}
    if isinstance(node, ast.Dict):
        return {_literal(k): _literal(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, (ast.Tuple, ast.List)):
        vals = [_literal(e) for e in node.elts]
        return tuple(vals) if isinstance(node, ast.Tuple) else vals
    return ast.literal_eval(node)


def literal_assign(path, name):
    """Value of a top-level `NAME = <literal>` in a Python file, without executing it."""
    tree = ast.parse(open(path).read(), path)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            try:
                return _literal(node.value)
            except ValueError as e:
                print("[bundle] WARNING: cannot read %s from %s without running it: %s" % (name, path, e))
                return None
    return None


def import_closure(scripts_dir):
    """Modules in scripts/ reachable from the render entry points (imports anywhere in the file)."""
    have = {f[:-3] for f in os.listdir(scripts_dir) if f.endswith(".py")}
    todo = [e[:-3] for e in ENTRY_SCRIPTS if e[:-3] in have]
    seen = set()
    while todo:
        m = todo.pop()
        if m in seen:
            continue
        seen.add(m)
        try:
            tree = ast.parse(open(os.path.join(scripts_dir, m + ".py")).read())
        except SyntaxError as e:
            print("[bundle] WARNING: cannot parse %s.py: %s" % (m, e))
            continue
        for n in ast.walk(tree):
            names = []
            if isinstance(n, ast.Import):
                names = [a.name.split(".")[0] for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                names = [n.module.split(".")[0]]
            todo += [x for x in names if x in have and x not in seen]
    return sorted(seen)


TEX_REF = re.compile(r"""(?:TEXTURES\s*/\s*f?["']([^"']+)["']|["']textures/([^"']+)["'])""")


def static_texture_refs(scripts_dir, modules):
    """textures/... names mentioned in render-path modules ({time} expanded). Informational."""
    refs = {}
    for m in modules:
        src = open(os.path.join(scripts_dir, m + ".py")).read()
        for a, b in TEX_REF.findall(src):
            name = a or b
            names = [name.replace("{time}", t) for t in TIMES] if "{time}" in name else [name]
            for nm in names:
                if "{" in nm:
                    continue
                refs.setdefault("textures/" + nm, set()).add(m + ".py")
    return {k: sorted(v) for k, v in sorted(refs.items())}


def sky_dependencies(root, all_sky=False):
    """Files sky.apply_sky reads for the configured SKY_MODE (logic mirrored from scripts/sky.py)."""
    cfg = os.path.join(root, "scripts", "asm_config.py")
    sky_mode = literal_assign(cfg, "SKY_MODE") or {}
    sky_kw = literal_assign(cfg, "SKY_KW") or {}
    tex = os.path.join(root, "textures")
    wanted = []      # (relpath, why)

    def add(rel, why):
        wanted.append((rel, why))

    modes = {t: [sky_mode.get(t, "procedural")] for t in TIMES}
    # film_shots.setup_shot() overrides SKY_MODE per shot with the table's (time, sky): add those too
    fs = os.path.join(root, "scripts", "film_shots.py")
    if os.path.isfile(fs):
        for t, m in re.findall(r"""time\s*=\s*["'](\w+)["']\s*,\s*sky\s*=\s*["'](\w+)["']""", open(fs).read()):
            if t in modes and m not in modes[t]:
                modes[t].append(m)
                sky_mode = dict(sky_mode)
                sky_mode[t] = "+".join(modes[t])
    if all_sky:
        modes = {t: ["hdri", "baked", "volumetric", "procedural"] for t in TIMES}
    for t, ms in modes.items():
        for m in ms:
            why = "sky %s/%s" % (t, m)
            if m == "hdri":
                add("textures/hdri_info.json", why)
                clean = "textures/hdri_%s_clean.exr" % t
                has_clean = os.path.isfile(os.path.join(root, clean))
                if has_clean:
                    add(clean, why)
                if all_sky or not has_clean:       # sky.py falls back to the raw photo
                    try:
                        raw = json.load(open(os.path.join(tex, "hdri_info.json")))[t]["file"]
                        add(raw, why + (" (raw photo, used only if the clean EXR is missing)" if has_clean
                                        else " (raw photo: clean EXR missing, photo sun NOT removed)"))
                    except Exception as e:
                        add("textures/hdri_info.json", why + " (could not read: %s)" % e)
            elif m == "baked":
                add("textures/sky_%s.exr" % t, why)
            kw = sky_kw.get((t, m), {})
            if m == "volumetric" or (m == "baked" and kw.get("cloud_shadows")):
                add("assets/sky.blend", why + " (cloud volumes)")
                cdir = os.path.join(tex, "clouds")
                for f in sorted(os.listdir(cdir)) if os.path.isdir(cdir) else []:
                    if f.endswith(".vdb"):
                        add("textures/clouds/" + f, why + " (cloud VDB)")
    return sky_mode, wanted


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=ROOT_DEFAULT)
    ap.add_argument("--blend", default=None, help="scene file (default <root>/scene/keys_scene.blend)")
    ap.add_argument("--blender", default=None, help="Blender binary for the scan (default $BLENDER or the macOS app)")
    ap.add_argument("--scan-json", default=None, help="reuse this scan instead of running Blender")
    ap.add_argument("--out", default=None, help="output folder (default <root>/remote_bundle)")
    ap.add_argument("--all-sky", action="store_true", help="include the files of every sky mode, not just SKY_MODE")
    ap.add_argument("--extra", action="append", default=[], help="extra file/folder relative to the root")
    ap.add_argument("--tar", action="store_true", help="also write <out>/keys_bundle.tar (uncompressed)")
    ap.add_argument("--no-hash", action="store_true", help="skip sha256 (faster; no SHA256SUMS)")
    a = ap.parse_args()

    root = os.path.abspath(a.root)
    blend = os.path.abspath(a.blend or os.path.join(root, "scene", "keys_scene.blend"))
    out = os.path.abspath(a.out or os.path.join(root, "remote_bundle"))
    os.makedirs(out, exist_ok=True)
    if not blend.startswith(root + os.sep):
        raise SystemExit("[bundle] the scene must live inside the root (%s)" % root)

    scan_json = os.path.join(out, "scan.json")
    if a.scan_json:
        if os.path.abspath(a.scan_json) != scan_json:
            shutil.copyfile(a.scan_json, scan_json)
    else:
        blender = find_blender(a.blender)
        if not blender:
            raise SystemExit("[bundle] no Blender found: pass --blender or set BLENDER")
        run_scan(blender, blend, scan_json, root)
    scan = json.load(open(scan_json))

    # shot plan (film_shots.PLAN) for launch.sh status / shot splitting
    plan_path = os.path.join(out, "plan.tsv")
    blender_p = find_blender(a.blender)
    if blender_p and os.path.isfile(os.path.join(root, "scripts", "film_shots.py")):
        env = dict(os.environ, KEYS_SLOT_HELD="1")
        env.pop("KEYS_GPU", None)
        subprocess.run([blender_p, "-b", "--factory-startup", "--python", os.path.join(HERE, "make_plan.py"), "--",
                        plan_path], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    plan_rows = []
    if os.path.isfile(plan_path):
        plan_rows = [l.split() for l in open(plan_path) if len(l.split()) >= 3]
    if os.path.normpath(scan["blend"]) != os.path.normpath(blend):
        print("[bundle] WARNING: scan.json is for %s, not %s" % (scan["blend"], blend))

    files = {}          # relpath -> set(reasons)
    problems = []       # (severity, text)
    absolute_inside = []

    def want(rel, why):
        files.setdefault(os.path.normpath(rel), set()).add(why)

    want(os.path.relpath(blend, root), "scene")

    if not plan_rows:
        problems.append(("WARNING", "no plan.tsv (Blender or film_shots.py missing): launch.sh status needs --plan"))

    # -- 2. scene references
    groups = ("images", "libraries", "volumes", "fonts", "cache_files", "sounds", "movieclips", "ies", "texts",
              "disk_caches")
    n_packed = n_ext = 0
    packed_bytes = 0
    for g in groups:
        for r in scan.get(g, []):
            kind = r.get("kind")
            label = "%s:%s" % (g[:-1] if g.endswith("s") else g, r.get("name") or r.get("owner"))
            if kind in ("generated", "builtin", "internal_text", "empty"):
                continue
            if r.get("packed"):
                n_packed += 1
                packed_bytes += r.get("packed_size") or 0
                continue
            n_ext += 1
            paths = [r["abs"]]
            if r.get("tiles"):
                paths = [t["abs"] for t in r["tiles"]]
            if r.get("source") in ("SEQUENCE", "MOVIE") or kind in ("fluid_cache", "gn_bake_disk"):
                paths = [os.path.dirname(r["abs"]) if r.get("source") == "SEQUENCE" else r["abs"]]
            for p in paths:
                p = os.path.normpath(p)
                inside = p.startswith(root + os.sep)
                if kind == "absolute":
                    if inside:
                        absolute_inside.append((label, r["raw"]))
                    else:
                        problems.append(("BLOCKER", "%s: absolute path OUTSIDE the project: %s (pack it or copy it "
                                                    "into the project; scripts/remote/make_relative.py)" % (label, r["raw"])))
                if not os.path.exists(p):
                    problems.append(("BLOCKER", "%s: MISSING file %s (raw %r)" % (label, p, r["raw"])))
                    continue
                if inside:
                    if os.path.isdir(p):
                        for dp, _dn, fn in os.walk(p):
                            for f in fn:
                                want(os.path.relpath(os.path.join(dp, f), root), label)
                    else:
                        want(os.path.relpath(p, root), label)
    for lab, raw in absolute_inside:
        problems.append(("BLOCKER", "%s: absolute path %r: valid only on this Mac. Fix with "
                                    "scripts/remote/make_relative.py (writes a relocated COPY), then bundle with "
                                    "--blend <copy>" % (lab, raw)))
    for d in scan.get("drivers", {}).get("needs_autoexec", []):
        problems.append(("WARNING", "driver %s %s = %r needs auto-run Python (off with --factory-startup)"
                         % (d["owner"], d["path"], d["expr"])))

    # -- 3. render-time reads of the scripts
    sky_mode, sky_files = sky_dependencies(root, a.all_sky)
    for rel, why in sky_files:
        if os.path.isfile(os.path.join(root, rel)):
            want(rel, why)
        else:
            problems.append(("BLOCKER" if "used only if" not in why else "WARNING",
                             "%s: MISSING %s" % (why, rel)))
    scripts_dir = os.path.join(root, "scripts")
    closure = import_closure(scripts_dir)
    static_refs = static_texture_refs(scripts_dir, closure)
    missing_entry = [e for e in ("render_film.py", "film_shots.py") if not os.path.isfile(os.path.join(scripts_dir, e))]
    if missing_entry:
        problems.append(("WARNING", "not yet in scripts/: %s (re-run bundle.py once the assembler has written them, "
                                    "so their imports and texture reads are checked)" % ", ".join(missing_entry)))

    # -- 4. scripts/
    for dp, dn, fn in os.walk(scripts_dir):
        dn[:] = [d for d in dn if d not in ("__pycache__",) and not d.startswith(".")]
        for f in fn:
            if f.endswith((".pyc", ".pyo")) or f.startswith(".") or f == ".DS_Store":
                continue
            want(os.path.relpath(os.path.join(dp, f), root), "scripts")

    # -- 5. extras
    for e in a.extra:
        p = os.path.normpath(os.path.join(root, e))
        if not os.path.exists(p):
            problems.append(("BLOCKER", "--extra %s does not exist" % e))
        elif os.path.isdir(p):
            for dp, _dn, fn in os.walk(p):
                for f in fn:
                    want(os.path.relpath(os.path.join(dp, f), root), "extra")
        else:
            want(os.path.relpath(p, root), "extra")

    # -- manifest
    rows = []
    total = 0
    t0 = time.time()
    for rel in sorted(files):
        p = os.path.join(root, rel)
        sz = os.path.getsize(p)
        total += sz
        rows.append(dict(path=rel, size=sz, sha256=None if a.no_hash else sha256(p), why=sorted(files[rel])))
    hash_s = time.time() - t0
    blockers = [t for s, t in problems if s == "BLOCKER"]
    manifest = dict(created=time.strftime("%Y-%m-%d %H:%M:%S"), root=root, blend=os.path.relpath(blend, root),
                    blender=scan.get("blender"), build_hash=scan.get("build_hash"), sky_mode=sky_mode,
                    all_sky=a.all_sky, ready=not blockers, total_bytes=total, n_files=len(rows),
                    scene_refs=dict(external=n_ext, packed=n_packed, packed_bytes=packed_bytes),
                    render_path_modules=closure, plan=[r[:3] for r in plan_rows], static_texture_refs=static_refs,
                    problems=[dict(severity=s, text=t) for s, t in problems], files=rows)
    bundle_rel = os.path.relpath(out, root)
    inside_root = not bundle_rel.startswith("..")
    with open(os.path.join(out, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    if not a.no_hash:
        with open(os.path.join(out, "SHA256SUMS"), "w") as f:
            for r in rows:
                f.write("%s  %s\n" % (r["sha256"], r["path"]))
    listed = [r["path"] for r in rows]
    if inside_root:      # ship the bundle metadata too, so the remote can verify itself
        listed += [os.path.join(bundle_rel, n) for n in ("manifest.json", "SHA256SUMS", "files.txt", "plan.tsv")
                   if (n != "SHA256SUMS" or not a.no_hash) and (n != "plan.tsv" or plan_rows)]
    with open(os.path.join(out, "files.txt"), "w") as f:
        f.write("\n".join(listed) + "\n")

    # -- report
    by_top = {}
    for r in rows:
        top = r["path"].split(os.sep)[0]
        by_top[top] = by_top.get(top, 0) + r["size"]
    L = []
    L.append("Remote render bundle  %s" % manifest["created"])
    L.append("root   %s" % root)
    L.append("scene  %s  (%s, Blender %s %s)" % (manifest["blend"], human(scan.get("blend_size")), scan.get("blender"),
                                                  scan.get("build_hash")))
    L.append("scene references: %d external file(s) on disk, %d packed (%s inside the .blend)"
             % (n_ext, n_packed, human(packed_bytes)))
    L.append("sky modes (asm_config.SKY_MODE): %s%s" % (", ".join("%s=%s" % kv for kv in sky_mode.items()),
                                                        "  [+ all sky modes]" if a.all_sky else ""))
    L.append("render-path modules: %s" % ", ".join(closure))
    if plan_rows:
        L.append("shot plan: %d shots, %d frames (%s)" % (len(plan_rows), sum(int(r[2]) - int(r[1]) + 1 for r in plan_rows),
                                                          " ".join("%s=%s-%s" % tuple(r[:3]) for r in plan_rows)))

    L.append("")
    L.append("UPLOAD: %d files, %s" % (len(rows), human(total)))
    for top, sz in sorted(by_top.items(), key=lambda kv: -kv[1]):
        L.append("  %-10s %s" % (top + "/", human(sz)))
    non_scripts = [r for r in rows if not r["path"].startswith("scripts" + os.sep)]
    for r in non_scripts:
        L.append("    %-48s %9s  %s" % (r["path"], human(r["size"]), "; ".join(r["why"])[:70]))
    others = sorted(set(static_refs) - set(files))
    if others:
        L.append("")
        L.append("textures named in render-path code but NOT uploaded (other sky modes / build-time / fallbacks; "
                 "add with --all-sky or --extra if a shot needs them):")
        for k in others:
            ex = os.path.exists(os.path.join(root, k))
            L.append("    %-48s %s%s" % (k, ", ".join(static_refs[k]), "" if ex else "  (does not exist)"))
    L.append("")
    if problems:
        L.append("PROBLEMS:")
        for s, t in problems:
            L.append("  [%s] %s" % (s, t))
    else:
        L.append("PROBLEMS: none (no absolute paths, nothing missing)")
    L.append("")
    L.append("ready to push: %s   (sha256 of %d files in %.1f s)" % ("YES" if not blockers else "NO", len(rows), hash_s))
    L.append("wrote %s/{files.txt, manifest.json%s, scan.json, summary.txt}"
             % (out, "" if a.no_hash else ", SHA256SUMS"))

    if a.tar:
        tar_path = os.path.join(out, "keys_bundle.tar")
        with tarfile.open(tar_path, "w") as tf:
            for rel in listed:
                if os.path.exists(os.path.join(root, rel)):
                    tf.add(os.path.join(root, rel), arcname=os.path.join("keys", rel), recursive=False)
        L.append("wrote %s (%s); on the remote: tar -xf keys_bundle.tar -C ~   (creates ~/keys)"
                 % (tar_path, human(os.path.getsize(tar_path))))
    txt = "\n".join(L)
    print(txt)
    with open(os.path.join(out, "summary.txt"), "w") as f:
        f.write(txt + "\n")
    return 0 if not blockers else 2


if __name__ == "__main__":
    sys.exit(main())
