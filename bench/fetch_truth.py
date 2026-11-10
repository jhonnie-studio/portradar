"""Fetch ground truth: QNX patches in qnx-ports forks vs. their upstream merge base."""
import json, subprocess, sys, pathlib
REPOS = {  # repo: qnx branch
 "libuv":"qnx-v1.51.0","cJSON":"qnx-v1.7.18","mosquitto":"qnx_v2.0.15","libevent":"qnx-2.1.12-stable",
 "c-ares":"qnx_v1.34","jansson":"qnx-v2.14","lua":"qnx_v5.4","iperf3":"qnx-3.7","libwebsockets":"qnx-v4.5.8",
 "htop":"qnx-3.5.0","dnsmasq":"qnx-v2.92","libssh2":"qnx-libssh2-1.11.1","lldpd":"qnx-1.0.22","brotli":"qnx-v1.1.0",
 "nghttp2":"qnx-1.64.0","libusb":"qnx-1.0.23","sysbench":"qnx-1.0.20","mosh":"qnx-v1.4.0","fastfetch":"qnx-2.68.1",
 "dhcpcd":"qnx-v10.2.4","unbound":"qnx-release-1.24.1","avahi":"qnx-0.9.x"}
out = pathlib.Path("truth"); out.mkdir(exist_ok=True)
for repo, br in REPOS.items():
    f = out/f"{repo}.json"
    if f.exists(): continue
    meta = json.loads(subprocess.check_output(["gh","api",f"repos/qnx-ports/{repo}"]))
    parent = meta["parent"]["full_name"]; pdef = meta["parent"]["default_branch"]
    r = subprocess.run(["gh","api",f"repos/{parent}/compare/{pdef}...qnx-ports:{br}"],capture_output=True,text=True)
    if r.returncode: print(repo,"ERR",r.stderr[:200]); continue
    c = json.loads(r.stdout)
    files = [{"filename":x["filename"],"status":x["status"],"additions":x["additions"],"deletions":x["deletions"],"patch":x.get("patch","")} for x in c.get("files",[])]
    f.write_text(json.dumps({"repo":repo,"upstream":parent,"branch":br,"merge_base":c["merge_base_commit"]["sha"],
        "ahead_by":c["ahead_by"],"files":files},indent=1))
    print(repo, parent, c["merge_base_commit"]["sha"][:8], "ahead",c["ahead_by"], "files",len(files))
