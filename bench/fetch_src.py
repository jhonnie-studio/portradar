"""Download upstream source at the merge base (the code QNX engineers started from)."""
import json, subprocess, pathlib, glob, sys, tarfile, io
MAX_AHEAD = 30
for d in ("truth","truth_holdout"):
    for f in sorted(glob.glob(f"{d}/*.json")):
        t = json.load(open(f))
        dest = pathlib.Path("src")/t["repo"]
        if dest.exists() or not t["files"] or t["ahead_by"] > MAX_AHEAD: continue
        r = subprocess.run(["gh","api",f"repos/{t['upstream']}/tarball/{t['merge_base']}"],capture_output=True)
        if r.returncode: print("fail",t["repo"]); continue
        dest.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tf:
            for m in tf.getmembers():
                parts = m.name.split("/",1)
                if len(parts) < 2 or not (m.isfile() or m.isdir()): continue
                m.name = parts[1]
                tf.extract(m, dest, filter="data")
        print("ok", t["repo"], flush=True)
