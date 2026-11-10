"""Backtest Port Radar against patches QNX engineers actually wrote (qnx-ports GitHub org).

Ground truth = files QNX engineers modified in the qnx-ports fork, relative to the upstream
commit they started from (GitHub three-dot compare). We scan the *upstream* code at that
commit, i.e. what a porter would see before starting, and ask:
  file recall    : of the source/build files QNX had to modify, how many did Port Radar flag?
  hunk recall    : of the patch hunks in those files, how many had a finding within 3 lines?
  file precision : of the files Port Radar flagged, how many did QNX actually modify?
Guarded findings (code compiled out on QNX) and real-time opportunities are excluded.
"""
import json, glob, re, sys, pathlib, os
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from portradar.scanner import scan
from portradar import rules as R

HERE = pathlib.Path(__file__).parent
MAX_AHEAD = 30
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@", re.M)


def relevant(fn):
    p = pathlib.Path(fn)
    return p.suffix.lower() in R.SOURCE_EXT or p.name in R.BUILD_NAMES or p.suffix.lower() in R.BUILD_EXT


def predicted(findings):
    return [f for f in findings if not f["guard"] and f["severity"] not in ("opportunity", "info")]


CAL = json.load(open(pathlib.Path(__file__).resolve().parents[1] / "portradar" / "calibration.json"))


def hot(f):
    """'Likely patch site' tier: rules whose dev-split precision is >= 0.3."""
    return CAL.get(f["rule"], {}).get("precision", 0) >= 0.3


def run(split, tier=None):
    rows = []
    for tf in sorted(glob.glob(str(HERE / split / "*.json"))):
        t = json.load(open(tf))
        src = HERE / "src" / t["repo"]
        if t["ahead_by"] > MAX_AHEAD or not src.exists():
            continue
        truth = [f for f in t["files"] if f["status"] == "modified" and relevant(f["filename"])
                 and (src / f["filename"]).exists()]
        if not truth:
            continue
        rep = scan(src)
        pred = predicted(rep["findings"])
        if tier == "hot":
            pred = [f for f in pred if hot(f)]
        pfiles = {f["file"] for f in pred}
        tfiles = {f["filename"] for f in truth}
        by_file = {}
        for f in pred:
            by_file.setdefault(f["file"], []).append(f["line"])
        hunks = hit_h = 0
        for f in truth:
            for m in HUNK.finditer(f["patch"] or ""):
                a, n = int(m.group(1)), int(m.group(2) or 1)
                hunks += 1
                if any(a - 3 <= ln <= a + n + 3 for ln in by_file.get(f["filename"], [])):
                    hit_h += 1
        rows.append(dict(repo=t["repo"], upstream=t["upstream"], branch=t["branch"], loc=rep["loc"],
                         scanned_files=rep["files_scanned"],
                         truth_files=len(tfiles), flagged_files=len(pfiles), hit_files=len(tfiles & pfiles),
                         hunks=hunks, hit_hunks=hit_h, findings=len(pred),
                         missed=sorted(tfiles - pfiles)))
    return rows


def summarize(rows):
    T = sum(r["truth_files"] for r in rows); H = sum(r["hit_files"] for r in rows)
    P = sum(r["flagged_files"] for r in rows)
    hk = sum(r["hunks"] for r in rows); hh = sum(r["hit_hunks"] for r in rows)
    repos_hit = sum(1 for r in rows if r["hit_files"] > 0)
    S = sum(r["scanned_files"] for r in rows)
    base = T / S if S else 0  # precision of flagging files at random
    prec = H / P if P else 0
    return dict(repos=len(rows), repos_with_hit=repos_hit, truth_files=T, hit_files=H, flagged_files=P,
                file_recall=round(H / T, 3) if T else 0, file_precision=round(H / P, 3) if P else 0,
                hunks=hk, hit_hunks=hh, hunk_recall=round(hh / hk, 3) if hk else 0,
                scanned_files=S, random_precision=round(base, 4), lift=round(prec / base, 1) if base else 0)


if __name__ == "__main__":
    out = {}
    for split, tier in (("truth", None), ("truth_holdout", None), ("truth_holdout", "hot")):
        rows = run(split, tier)
        key = split + ("_hot" if tier else "")
        out[key] = dict(summary=summarize(rows), repos=rows)
        s = out[key]["summary"]
        split = key
        print(f"\n== {split}: {s}")
        for r in rows:
            print(f"  {r['repo']:14} truth={r['truth_files']:3} hit={r['hit_files']:3} flagged={r['flagged_files']:4} "
                  f"hunks {r['hit_hunks']}/{r['hunks']}  missed={r['missed'][:4]}")
    (HERE / "results.json").write_text(json.dumps(out, indent=1))
