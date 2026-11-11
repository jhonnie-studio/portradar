"""Turn raw findings into a porting brief: JSON (for agents), Markdown (for agents/humans), HTML (for humans)."""
from __future__ import annotations

import datetime as dt
import html
import json
import math
from collections import OrderedDict, defaultdict
from pathlib import Path

from . import __version__
from . import rules as R

SCHEMA = "portradar.brief/1"
ORDER = {"blocker": 0, "link": 1, "review": 2, "info": 3, "opportunity": 4}
CATEGORY_ORDER = ["build", "header", "syscall", "libc", "platform-guard", "platform", "realtime", "packaging"]

_CAL_PATH = Path(__file__).with_name("calibration.json")
CALIBRATION = json.loads(_CAL_PATH.read_text()) if _CAL_PATH.exists() else {}


def evidence_line(rule_id: str) -> str:
    c = CALIBRATION.get(rule_id)
    if not c or not c["files"]:
        return "No backtest data yet for this rule."
    where = f" (e.g. {', '.join(c['confirmed_in'][:3])})" if c["confirmed_in"] else ""
    return (f"In the 17-port calibration set, QNX engineers changed {c['hits']} of {c['files']} files "
            f"this rule flagged{where}.")


def build_brief(scan: dict, project: str | None = None) -> dict:
    findings = sorted(scan["findings"], key=lambda f: (ORDER.get(f["severity"], 9), f["rule"], f["file"], f["line"]))
    active = [f for f in findings if not f["guard"] and f["severity"] not in ("opportunity", "info")]
    guarded = [f for f in findings if f["guard"] and f["severity"] != "opportunity"]
    info = [f for f in findings if not f["guard"] and f["severity"] == "info"]
    opps = [f for f in findings if f["severity"] == "opportunity" and not f["guard"]]
    # also surface native upgrades attached to porting rules
    for f in active:
        if f.get("native_upgrade"):
            opps.append(dict(f, severity="opportunity", message=f["native_upgrade"]))

    # effort model: first occurrence of a rule in a file costs the rule's effort, repeats cost 2 min (cap 30)
    per = defaultdict(int)
    minutes = 0
    for f in active:
        k = (f["rule"], f["file"])
        if per[k] == 0:
            minutes += f["effort_min"]
        elif per[k] < 15:
            minutes += 2
        per[k] += 1
    hours = round(minutes / 60, 1)
    grade = "A" if hours <= 2 else "B" if hours <= 8 else "C" if hours <= 24 else "D" if hours <= 72 else "E"
    readiness = round(100 * math.exp(-hours / 30))

    steps = OrderedDict()
    for f in sorted(active, key=lambda f: (ORDER[f["severity"]],
                                           -CALIBRATION.get(f["rule"], {}).get("precision", 0),
                                           CATEGORY_ORDER.index(f["category"]) if f["category"] in CATEGORY_ORDER else 99,
                                           f["rule"])):
        s = steps.setdefault(f["rule"], {"rule": f["rule"], "title": f["title"], "severity": f["severity"],
                                         "category": f["category"], "fix": f["fix"], "source": f["source"],
                                         "confidence": f["confidence"], "evidence": evidence_line(f["rule"]),
                                         "sites": []})
        s["sites"].append({"file": f["file"], "line": f["line"], "snippet": f["snippet"], "message": f["message"]})

    counts = defaultdict(int)
    for f in active:
        counts[f["severity"]] += 1
    return {
        "schema": SCHEMA,
        "tool": f"portradar {__version__}",
        "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "project": project or Path(scan["root"]).name,
        "target": "QNX SDP 8.0 (QNX OS 8.0, aarch64le / x86_64)",
        "stats": {"files_scanned": scan["files_scanned"], "source_files": scan["source_files"],
                  "build_files": scan["build_files"], "loc": scan["loc"],
                  "findings": len(active), "files_flagged": len({f["file"] for f in active}),
                  "guarded": len(guarded), "opportunities": len(opps), "by_severity": dict(counts),
                  "already_qnx_aware_files": len(scan["qnx_aware_files"])},
        "estimate": {"hours": hours, "grade": grade, "readiness": readiness,
                     "model": "first occurrence of a rule in a file = rule effort; repeats = 2 min. A rough triage aid, not a quote."},
        "plan": list(steps.values()),
        "guarded": [{"rule": f["rule"], "title": f["title"], "file": f["file"], "line": f["line"], "guard": f["guard"]}
                    for f in guarded][:200],
        "info": [{"rule": f["rule"], "title": f["title"], "file": f["file"], "line": f["line"]} for f in info][:100],
        "realtime_opportunities": [{"rule": f["rule"], "title": f["title"], "file": f["file"], "line": f["line"],
                                    "snippet": f["snippet"], "suggestion": f["message"] if f["rule"].startswith("QNX") else f["fix"]}
                                   for f in opps][:100],
        "validation_gate": [
            "Build on QNX 8.0 (self-hosted Developer Desktop or SDP cross toolchain) and keep the full log.",
            "Run the project's own test suite on the QNX target; record pass/fail counts.",
            "Link and run one small downstream program against the installed result.",
            "Do not claim a fix works until the command output proves it.",
        ],
        "disclaimer": "Static prediction. Port Radar has not compiled this project on QNX; every finding is a place to look, with its evidence.",
    }


# ----------------------------------------------------------------------------- markdown
def to_markdown(b: dict, max_sites: int = 8) -> str:
    s = b["stats"]; e = b["estimate"]
    L = [f"# QNX 8.0 porting brief: {b['project']}", "",
         f"_Generated by {b['tool']} on {b['generated']}. Schema `{b['schema']}`._", "",
         f"**Readiness {e['readiness']}/100 (grade {e['grade']})**, roughly **{e['hours']} engineer-hours** of porting work.",
         f"Scanned {s['files_scanned']} files ({s['loc']:,} lines of C/C++). {s['findings']} findings in {s['files_flagged']} files; "
         f"{s['guarded']} more are already compiled out on QNX; {s['opportunities']} real-time upgrade opportunities.", "",
         "> " + b["disclaimer"], "",
         "## How to use this brief (agents)",
         "1. Work through the plan in order: build-level blockers first, then link fixes, then source changes.",
         "2. For each site, confirm the problem on the target before patching. Gate QNX code on `__QNX__` so other platforms are unaffected.",
         "3. Finish with the validation gate below. Pairs with https://github.com/qnx/qnx-agent-skills (drop this file into `projects/<package>/`).", "",
         "## Plan"]
    for n, st in enumerate(b["plan"], 1):
        L += ["", f"### {n}. [{st['severity']}] {st['title']} (`{st['rule']}`, {len(st['sites'])} site{'s' if len(st['sites']) != 1 else ''})",
              f"- **Fix:** {st['fix']}", f"- **Evidence:** {st['source']}", f"- **Backtest:** {st['evidence']}",
              f"- **Confidence:** {st['confidence']}", "- **Sites:**"]
        for site in st["sites"][:max_sites]:
            L.append(f"  - `{site['file']}:{site['line']}`: `{site['snippet'][:100]}`")
        if len(st["sites"]) > max_sites:
            L.append(f"  - ...and {len(st['sites']) - max_sites} more (see JSON brief)")
    if b["realtime_opportunities"]:
        L += ["", "## Real-time upgrade opportunities (optional, QNX-native)"]
        for o in b["realtime_opportunities"][:15]:
            L.append(f"- `{o['file']}:{o['line']}` **{o['title']}**: {o['suggestion']}")
    L += ["", "## Validation gate"] + [f"- [ ] {g}" for g in b["validation_gate"]]
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- html
SEV_LABEL = {"blocker": "Blocker", "link": "Link", "review": "Review", "opportunity": "Upgrade", "info": "Info"}


def to_html(b: dict, max_sites: int = 12) -> str:
    esc = html.escape
    s, e = b["stats"], b["estimate"]
    by = s["by_severity"]
    steps_html = []
    for n, st in enumerate(b["plan"], 1):
        sites = "".join(
            f'<li><code class="loc">{esc(x["file"])}:{x["line"]}</code><code class="snip">{esc(x["snippet"][:120])}</code></li>'
            for x in st["sites"][:max_sites])
        more = f'<li class="more">+{len(st["sites"]) - max_sites} more in the JSON brief</li>' if len(st["sites"]) > max_sites else ""
        steps_html.append(f"""
<details class="step sev-{st['severity']}" {'open' if n <= 3 else ''}>
  <summary><span class="n">{n}</span><span class="pill">{SEV_LABEL[st['severity']]}</span>
    <span class="t">{esc(st['title'])}</span><span class="c">{len(st['sites'])} site{'s' if len(st['sites']) != 1 else ''}</span></summary>
  <div class="body">
    <p class="msg">{esc(st['sites'][0]['message'])}</p>
    <p><b>Fix.</b> {esc(st['fix'])}</p>
    <p class="ev"><b>Evidence.</b> {linkify(st['source'])}<br><b>Backtest.</b> {esc(st['evidence'])} <span class="conf">confidence: {esc(st['confidence'])}</span></p>
    <ul class="sites">{sites}{more}</ul>
  </div>
</details>""")
    opp_html = "".join(
        f'<li><code class="loc">{esc(o["file"])}:{o["line"]}</code> <b>{esc(o["title"])}</b> &mdash; {esc(o["suggestion"])}</li>'
        for o in b["realtime_opportunities"][:12]) or "<li>None found.</li>"
    gate = "".join(f"<li>{esc(g)}</li>" for g in b["validation_gate"])
    ring = 2 * math.pi * 52
    dash = ring * e["readiness"] / 100
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Port Radar: {esc(b['project'])}</title>
<style>
:root{{--bg:#f6f7f9;--card:#fff;--ink:#14202b;--muted:#5b6b7a;--line:#e1e6eb;--accent:#0f766e;--accent-2:#1d4ed8;
--block:#b42318;--link:#7c3aed;--review:#1d4ed8;--opp:#0f766e;--code:#eef2f6}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{--bg:#0d1117;--card:#151b23;--ink:#e6edf3;--muted:#9aa7b4;
--line:#26303b;--accent:#2dd4bf;--accent-2:#60a5fa;--block:#f87171;--link:#c4b5fd;--review:#93c5fd;--opp:#5eead4;--code:#1c2430}}}}
:root[data-theme="dark"]{{--bg:#0d1117;--card:#151b23;--ink:#e6edf3;--muted:#9aa7b4;--line:#26303b;--accent:#2dd4bf;--accent-2:#60a5fa;
--block:#f87171;--link:#c4b5fd;--review:#93c5fd;--opp:#5eead4;--code:#1c2430}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Inter,Roboto,sans-serif}}
.wrap{{max-width:1040px;margin:0 auto;padding:28px 16px 64px}}
header.top{{display:flex;align-items:center;gap:12px;color:var(--muted);font-size:13px;letter-spacing:.04em;text-transform:uppercase}}
.logo{{width:26px;height:26px}} h1{{font-size:30px;margin:6px 0 2px;letter-spacing:-.01em}} .sub{{color:var(--muted);margin:0 0 22px}}
.hero{{display:grid;grid-template-columns:180px 1fr;gap:20px;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:22px}}
.ring text{{fill:var(--ink)}} .kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;align-content:center}}
.kpi{{border:1px solid var(--line);border-radius:12px;padding:12px}} .kpi b{{display:block;font-size:24px}} .kpi span{{color:var(--muted);font-size:12.5px}}
.note{{margin:14px 0 0;color:var(--muted);font-size:13px}}
h2{{font-size:18px;margin:30px 0 12px}}
.step{{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:10px 0;overflow:hidden}}
.step summary{{display:flex;gap:10px;align-items:center;padding:12px 14px;cursor:pointer;list-style:none}}
.step summary::-webkit-details-marker{{display:none}}
.n{{color:var(--muted);font-variant-numeric:tabular-nums;width:22px}} .t{{font-weight:600;flex:1}} .c{{color:var(--muted);font-size:13px}}
.pill{{font-size:11.5px;font-weight:700;letter-spacing:.03em;text-transform:uppercase;padding:2px 8px;border-radius:99px;border:1px solid currentColor}}
.sev-blocker .pill{{color:var(--block)}} .sev-link .pill{{color:var(--link)}} .sev-review .pill{{color:var(--review)}}
.body{{padding:0 16px 14px 46px}} .body p{{margin:6px 0}} .msg{{color:var(--muted)}} .ev{{font-size:13px;color:var(--muted)}}
.conf{{margin-left:6px;padding:1px 6px;border-radius:6px;background:var(--code)}}
ul.sites{{list-style:none;padding:0;margin:10px 0 0}} ul.sites li{{display:flex;gap:10px;flex-wrap:wrap;padding:5px 0;border-top:1px dashed var(--line)}}
code{{font:12.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace}} .loc{{color:var(--accent-2)}} .snip{{background:var(--code);padding:1px 6px;border-radius:6px;overflow-wrap:anywhere}}
.more{{color:var(--muted);font-size:13px}} .opp li{{margin:6px 0}} .card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 18px}}
a{{color:var(--accent-2)}} footer{{margin-top:36px;color:var(--muted);font-size:12.5px}}
@media (max-width:720px){{.hero{{grid-template-columns:1fr}}.kpis{{grid-template-columns:repeat(2,1fr)}}.body{{padding-left:16px}}}}
</style></head><body><div class="wrap">
<header class="top"><svg class="logo" viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="14" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="16" cy="16" r="8" fill="none" stroke="currentColor" stroke-width="1.5" opacity=".6"/><path d="M16 16 L27 9" stroke="#0f766e" stroke-width="2.5" stroke-linecap="round"/><circle cx="22" cy="12" r="2" fill="#0f766e"/></svg>Port Radar &middot; QNX 8.0 porting brief</header>
<h1>{esc(b['project'])}</h1>
<p class="sub">Where will this Linux code break on QNX 8.0, and what does it take to fix it? Generated {esc(b['generated'])} by {esc(b['tool'])}.</p>
<section class="hero">
  <svg class="ring" viewBox="0 0 120 120" width="170" height="170" role="img" aria-label="Readiness {e['readiness']} of 100">
    <circle cx="60" cy="60" r="52" fill="none" stroke="var(--line)" stroke-width="10"/>
    <circle cx="60" cy="60" r="52" fill="none" stroke="var(--accent)" stroke-width="10" stroke-linecap="round"
      stroke-dasharray="{dash:.1f} {ring:.1f}" transform="rotate(-90 60 60)"/>
    <text x="60" y="60" text-anchor="middle" font-size="30" font-weight="700">{e['readiness']}</text>
    <text x="60" y="78" text-anchor="middle" font-size="11" opacity=".7">grade {e['grade']}</text>
  </svg>
  <div>
    <div class="kpis">
      <div class="kpi"><b>{e['hours']} h</b><span>estimated porting effort</span></div>
      <div class="kpi"><b>{by.get('blocker', 0)}</b><span>blockers</span></div>
      <div class="kpi"><b>{s['files_flagged']}</b><span>of {s['files_scanned']} files to touch</span></div>
      <div class="kpi"><b>{s['opportunities']}</b><span>real-time upgrades</span></div>
    </div>
    <p class="note">{s['loc']:,} lines scanned. {s['guarded']} Linux-only sites are already compiled out on QNX and are not counted.
    {b['disclaimer']}</p>
  </div>
</section>
<h2>Porting plan, in order</h2>
{''.join(steps_html) or '<p class="card">No portability findings. Build it on QNX and run the tests.</p>'}
<h2>Real-time upgrade opportunities</h2>
<div class="card"><ul class="opp">{opp_html}</ul></div>
<h2>Validation gate</h2>
<div class="card"><ol>{gate}</ol></div>
<footer>Port Radar is open source (Apache-2.0). Rules cite QNX platform facts and patches QNX engineers wrote in the qnx-ports GitHub org.
Machine-readable brief: <code>{SCHEMA}</code>.</footer>
</div></body></html>"""


def linkify(src: str) -> str:
    parts = []
    for chunk in src.split(" ; "):
        c = chunk.strip()
        if c.startswith("http"):
            url = c.split(" ")[0]
            rest = c[len(url):]
            label = url.replace("https://github.com/", "")
            parts.append(f'<a href="{html.escape(url)}">{html.escape(label)}</a>{html.escape(rest)}')
        else:
            parts.append(html.escape(c))
    return " &middot; ".join(parts)
