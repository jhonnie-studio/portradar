"""Portability Index: scan popular industrial/automotive OSS that is not (yet) in qnx-ports."""
import json, pathlib, subprocess, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from portradar.scanner import scan
from portradar.report import build_brief
HERE = pathlib.Path(__file__).parent
REPOS = {"open62541": "open62541/open62541", "libmodbus": "stephane/libmodbus", "paho.mqtt.c": "eclipse-paho/paho.mqtt.c",
         "nng": "nanomsg/nng", "libcoap": "obgm/libcoap", "can-utils": "linux-can/can-utils", "redis": "redis/redis",
         "nginx": "nginx/nginx", "libgpiod": "brgl/libgpiod", "cyclonedds": "eclipse-cyclonedds/cyclonedds",
         "libzmq": "zeromq/libzmq", "fluent-bit": "fluent/fluent-bit"}
rows = []
for name, gh in REPOS.items():
    src = HERE / "index-src" / name
    if not src.exists():
        continue
    sha = subprocess.run(["git", "-C", str(src), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    b = build_brief(scan(src), project=name)
    rows.append({"project": name, "repo": gh, "commit": sha, "loc": b["stats"]["loc"], "files": b["stats"]["files_scanned"],
                 "readiness": b["estimate"]["readiness"], "grade": b["estimate"]["grade"], "hours": b["estimate"]["hours"],
                 "blockers": b["stats"]["by_severity"].get("blocker", 0), "findings": b["stats"]["findings"],
                 "files_flagged": b["stats"]["files_flagged"], "opportunities": b["stats"]["opportunities"],
                 "top": [s["title"] for s in b["plan"][:3]]})
    print(rows[-1]["project"], rows[-1]["grade"], rows[-1]["hours"], rows[-1]["blockers"], rows[-1]["top"], flush=True)
rows.sort(key=lambda r: -r["readiness"])
(HERE / "index.json").write_text(json.dumps(rows, indent=1))
