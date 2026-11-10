"""Calibrate per-rule confidence on the DEV split only, then ship it with the tool.

For each rule: in how many flagged files did QNX engineers really change code? This number is
shown next to every finding ("QNX changed code at 6 of 10 sites like this in real ports").
The held-out split is never used here.
"""
import sys, json, glob, pathlib, collections
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from backtest import HERE, MAX_AHEAD, relevant, predicted
from portradar.scanner import scan
stat = collections.defaultdict(lambda: {"files": 0, "hits": 0, "repos": set()})
for tf in sorted(glob.glob(str(HERE / "truth" / "*.json"))):
    t = json.load(open(tf)); src = HERE / "src" / t["repo"]
    if t["ahead_by"] > MAX_AHEAD or not src.exists(): continue
    tfiles = {f["filename"] for f in t["files"] if f["status"] == "modified" and relevant(f["filename"])}
    if not tfiles: continue
    seen = set()
    for f in predicted(scan(src)["findings"]):
        k = (f["rule"], f["file"])
        if k in seen: continue
        seen.add(k); s = stat[f["rule"]]; s["files"] += 1
        if f["file"] in tfiles:
            s["hits"] += 1; s["repos"].add(t["repo"])
cal = {r: {"files": s["files"], "hits": s["hits"], "precision": round(s["hits"] / s["files"], 3),
           "confirmed_in": sorted(s["repos"])} for r, s in stat.items()}
out = pathlib.Path(__file__).resolve().parents[1] / "portradar" / "calibration.json"
out.write_text(json.dumps(cal, indent=1, sort_keys=True))
for r, c in sorted(cal.items(), key=lambda x: -x[1]["precision"]):
    print(r, c["hits"], "/", c["files"], c["precision"], c["confirmed_in"])
