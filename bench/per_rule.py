"""Per-rule precision on a split: for each rule, how many flagged files QNX really modified."""
import sys, json, glob, pathlib, collections
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from backtest import HERE, MAX_AHEAD, relevant, predicted
from portradar.scanner import scan
split = sys.argv[1] if len(sys.argv) > 1 else "truth"
stat = collections.defaultdict(lambda: [0, 0])
for tf in sorted(glob.glob(str(HERE / split / "*.json"))):
    t = json.load(open(tf)); src = HERE / "src" / t["repo"]
    if t["ahead_by"] > MAX_AHEAD or not src.exists(): continue
    tfiles = {f["filename"] for f in t["files"] if f["status"] == "modified" and relevant(f["filename"])}
    if not tfiles: continue
    seen = set()
    for f in predicted(scan(src)["findings"]):
        k = (f["rule"], f["file"])
        if k in seen: continue
        seen.add(k); stat[f["rule"]][0] += 1; stat[f["rule"]][1] += f["file"] in tfiles
for r, (n, h) in sorted(stat.items(), key=lambda x: -x[1][0]):
    print(f"{r} files={n:4} hits={h:3} prec={h/n:.2f}")
