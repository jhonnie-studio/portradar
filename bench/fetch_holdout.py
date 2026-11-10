"""Fetch a HELD-OUT ground-truth set (patches never inspected while writing rules)."""
import json, subprocess, pathlib, re
CANDS = ["lighttpd1.4","libxml2","libyaml","libffi","iperf2","ntpsec","tinyxml2","glog","mimalloc","sudo","btop",
         "dump1090","rtl-sdr","libutempter","sscep","zenoh-pico","libmetal","open-amp","gflags","re2","libevent",
         "nspr","strongswan","dlt-daemon","vsomeip","lely-core","CANdb","pistache","restbed","AMQP-CPP","neovim","psutil"]
out = pathlib.Path("truth_holdout"); out.mkdir(exist_ok=True)
def gh(path):
    r = subprocess.run(["gh","api",path],capture_output=True,text=True)
    return json.loads(r.stdout) if r.returncode == 0 else None
for repo in CANDS:
    f = out/f"{repo}.json"
    if f.exists(): continue
    meta = gh(f"repos/qnx-ports/{repo}")
    if not meta or "parent" not in meta: print(repo,"no parent"); continue
    br = meta["default_branch"]
    if "qnx" not in br.lower():
        bs = gh(f"repos/qnx-ports/{repo}/branches?per_page=100") or []
        q = [b["name"] for b in bs if "qnx" in b["name"].lower()]
        if not q: print(repo,"no qnx branch"); continue
        br = sorted(q)[-1]
    parent = meta["parent"]["full_name"]; pdef = meta["parent"]["default_branch"]
    c = gh(f"repos/{parent}/compare/{pdef}...qnx-ports:{br}")
    if not c: print(repo,"compare failed"); continue
    files = [{"filename":x["filename"],"status":x["status"],"additions":x["additions"],"deletions":x["deletions"],"patch":x.get("patch","")} for x in c.get("files",[])]
    f.write_text(json.dumps({"repo":repo,"upstream":parent,"branch":br,"merge_base":c["merge_base_commit"]["sha"],"ahead_by":c["ahead_by"],"files":files},indent=1))
    print(repo, parent, br, "ahead", c["ahead_by"], "files", len(files))
