"""Build the static showcase site: landing page, backtest, portability index and sample reports."""
import html
import json
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from portradar.report import build_brief, to_html  # noqa: E402
from portradar.scanner import scan  # noqa: E402

OUT = ROOT / "site" / "dist"
SAMPLES = [("cJSON", ROOT / "bench/src/cJSON", "DaveGamble/cJSON @ merge base of qnx-ports/cJSON"),
           ("dnsmasq", ROOT / "bench/src/dnsmasq", "imp/dnsmasq @ merge base of qnx-ports/dnsmasq"),
           ("libuv", ROOT / "bench/src/libuv", "libuv/libuv @ merge base of qnx-ports/libuv"),
           ("open62541", ROOT / "bench/index-src/open62541", "open62541/open62541 (OPC UA), not yet in qnx-ports"),
           ("libmodbus", ROOT / "bench/index-src/libmodbus", "stephane/libmodbus, not yet in qnx-ports"),
           ("nng", ROOT / "bench/index-src/nng", "nanomsg/nng, not yet in qnx-ports")]
esc = html.escape


def bar(label, value, maxv, fmt, cls=""):
    w = max(2, 100 * value / maxv)
    return (f'<div class="bar {cls}"><span class="bl">{esc(label)}</span>'
            f'<span class="track"><span class="fill" style="width:{w:.1f}%"></span></span><b>{fmt}</b></div>')


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "reports").mkdir(parents=True)
    res = json.loads((ROOT / "bench/results.json").read_text())
    idx = json.loads((ROOT / "bench/index.json").read_text())
    ho, dev = res["truth_holdout"]["summary"], res["truth"]["summary"]
    cards = []
    for name, path, note in SAMPLES:
        if not path.exists():
            continue
        b = build_brief(scan(path), project=name)
        (OUT / "reports" / f"{name}.html").write_text(to_html(b))
        (OUT / "reports" / f"{name}.json").write_text(json.dumps(b, indent=1))
        e = b["estimate"]
        cards.append(f'<a class="rc" href="reports/{name}.html"><span class="g g{e["grade"]}">{e["grade"]}</span>'
                     f'<b>{esc(name)}</b><small>{esc(note)}</small><span class="meta">{e["hours"]} h &middot; '
                     f'{b["stats"]["findings"]} findings &middot; {b["stats"]["opportunities"]} RT upgrades</span></a>')
    per = sorted(res["truth_holdout"]["repos"], key=lambda r: -r["hit_files"])
    per_rows = "".join(
        f"<tr><td>{esc(r['repo'])}</td><td>{r['scanned_files']}</td><td>{r['flagged_files']}</td><td>{r['truth_files']}</td>"
        f"<td>{r['hit_files']}</td></tr>" for r in per)
    idx_rows = "".join(
        f"<tr><td><a href='https://github.com/{esc(r['repo'])}'>{esc(r['project'])}</a></td><td><span class='g g{r['grade']}'>{r['grade']}</span></td>"
        f"<td>{r['hours']}</td><td>{r['blockers']}</td><td>{r['files_flagged']} / {r['files']}</td>"
        f"<td>{esc(', '.join(r['top']))}</td></tr>" for r in idx)
    page = TEMPLATE.format(
        prec=f"{ho['file_precision']*100:.1f}", rand=f"{ho['random_precision']*100:.1f}", lift=ho["lift"],
        repos=ho["repos"], hitrepos=ho["repos_with_hit"], files=f"{ho['scanned_files']:,}", flagged=ho["flagged_files"],
        hit=ho["hit_files"], recall=f"{ho['file_recall']*100:.0f}",
        bars=bar("Port Radar (held-out, 25 projects)", ho["file_precision"], ho["file_precision"], f"{ho['file_precision']*100:.1f}%")
        + bar("Port Radar (dev, 17 projects)", dev["file_precision"], ho["file_precision"], f"{dev['file_precision']*100:.1f}%", "dev")
        + bar("Random file", ho["random_precision"], ho["file_precision"], f"{ho['random_precision']*100:.1f}%", "rand"),
        cards="".join(cards), per_rows=per_rows, idx_rows=idx_rows)
    (OUT / "index.html").write_text(page)
    shutil.copy(ROOT / "site" / "try.html", OUT / "try.html")
    (OUT / "py").mkdir()
    for f in ("__init__.py", "rules.py", "scanner.py", "report.py", "scaffold.py", "calibration.json"):
        shutil.copy(ROOT / "portradar" / f, OUT / "py" / f)
    print("site ->", OUT, len(list(OUT.rglob('*'))), "files")


TEMPLATE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Port Radar</title><link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 32 32%27%3E%3Ccircle cx=%2716%27 cy=%2716%27 r=%2714%27 fill=%27none%27 stroke=%27%230f766e%27 stroke-width=%273%27/%3E%3Cpath d=%27M16 16 L27 9%27 stroke=%27%230f766e%27 stroke-width=%273%27/%3E%3C/svg%3E"><meta name="description" content="Predict where Linux C/C++ code breaks on QNX 8.0, before you port it.">
<style>
:root{{--bg:#f5f7fa;--card:#fff;--ink:#101a24;--muted:#56677a;--line:#dfe5ec;--accent:#0f766e;--accent2:#1d4ed8;--soft:#e7f3f1;--code:#eef2f6}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{--bg:#0b1016;--card:#131a22;--ink:#e7edf3;--muted:#98a6b5;--line:#243040;--accent:#2dd4bf;--accent2:#7aa7ff;--soft:#10302d;--code:#1b2430}}}}
:root[data-theme="dark"]{{--bg:#0b1016;--card:#131a22;--ink:#e7edf3;--muted:#98a6b5;--line:#243040;--accent:#2dd4bf;--accent2:#7aa7ff;--soft:#10302d;--code:#1b2430}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 ui-sans-serif,-apple-system,"Segoe UI",Inter,Roboto,sans-serif}}
.w{{max-width:1080px;margin:0 auto;padding:0 16px}} nav{{display:flex;align-items:center;gap:10px;padding:18px 0;font-weight:650}}
nav a{{margin-left:18px;color:var(--muted);text-decoration:none;font-weight:500;font-size:14px}}
.hero{{padding:40px 0 30px}} h1{{font-size:clamp(32px,5vw,52px);line-height:1.08;letter-spacing:-.02em;margin:0 0 16px;max-width:820px}}
.lead{{font-size:19px;color:var(--muted);max-width:720px;margin:0 0 24px}}
pre{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;overflow:auto;font:13.5px/1.55 ui-monospace,Menlo,monospace}}
.k{{color:var(--accent)}} .stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:26px 0}}
.st{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}} .st b{{display:block;font-size:30px;letter-spacing:-.01em}} .st span{{color:var(--muted);font-size:13.5px}}
h2{{font-size:24px;margin:48px 0 8px;letter-spacing:-.01em}} .sub{{color:var(--muted);margin:0 0 18px;max-width:760px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px}}
.bar{{display:grid;grid-template-columns:260px 1fr 64px;gap:12px;align-items:center;margin:10px 0}} .bl{{font-size:14px}}
.track{{background:var(--code);border-radius:99px;height:14px;overflow:hidden}} .fill{{display:block;height:100%;background:var(--accent);border-radius:99px}}
.dev .fill{{background:var(--accent2)}} .rand .fill{{background:var(--muted)}} .bar b{{text-align:right;font-variant-numeric:tabular-nums}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}} .rc{{display:flex;flex-direction:column;gap:4px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;color:inherit;text-decoration:none;position:relative}}
.rc:hover{{border-color:var(--accent)}} .rc small{{color:var(--muted)}} .meta{{font-size:13px;color:var(--muted);margin-top:6px}}
.g{{display:inline-grid;place-items:center;width:28px;height:28px;border-radius:8px;font-weight:700;background:var(--soft);color:var(--accent)}}
.rc .g{{position:absolute;right:14px;top:14px}} .gD,.gE{{background:var(--code);color:var(--muted)}}
table{{width:100%;border-collapse:collapse;font-size:14px}} th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}} th{{color:var(--muted);font-weight:600}}
.tw{{overflow-x:auto}} a{{color:var(--accent2)}} .two{{display:grid;grid-template-columns:1fr 1fr;gap:16px}} ul{{padding-left:20px}} li{{margin:4px 0}}
footer{{color:var(--muted);font-size:13px;padding:48px 0}}
@media (max-width:760px){{.stats,.grid,.two{{grid-template-columns:1fr 1fr}}.bar{{grid-template-columns:1fr 54px}}.bar .bl{{grid-column:1/-1}}}}
@media (max-width:480px){{.stats,.grid,.two{{grid-template-columns:1fr}}}}
</style></head><body><div class="w">
<nav><svg width="26" height="26" viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="14" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="16" cy="16" r="8" fill="none" stroke="currentColor" stroke-width="1.5" opacity=".55"/><path d="M16 16 L27 9" stroke="#0f766e" stroke-width="2.5" stroke-linecap="round"/><circle cx="22" cy="12" r="2" fill="#0f766e"/></svg>Port Radar<span style="margin-left:auto"></span><a href="#backtest">Backtest</a><a href="#index">Index</a><a href="#reports">Reports</a><a href="#agents">Agents</a><a href="try.html"><b>Try it in your browser</b></a></nav>
<section class="hero">
<h1>Know where your Linux code breaks on QNX 8.0, before you port it.</h1>
<p class="lead">Point Port Radar at any C/C++ project. It flags the exact lines QNX will reject, explains each fix with evidence from real QNX ports, estimates the effort, and hands an AI agent a ready-made porting plan.</p>
<pre><span class="k">$</span> portradar scan https://github.com/DaveGamble/cJSON --scaffold
cJSON: readiness 97/100 (grade A), ~0.9 h, 4 blockers, 5 findings in 4 of 101 files
  [blocker] QNX101 C89/C90 standard forced (4)
  [review ] QNX107 Tests are not installed (1)
<span class="k">wrote</span> report.html, PORTING-BRIEF.md, brief.json, qnx/</pre>
<p class="sub">Those two findings are the two build changes QNX engineers made in their own cJSON port. <a href="try.html">Scan any GitHub repo in your browser &rarr;</a></p>
<div class="stats">
<div class="st"><b>{prec}%</b><span>of flagged files really were patched by QNX engineers (held-out)</span></div>
<div class="st"><b>{lift}&times;</b><span>better than picking files at random ({rand}%)</span></div>
<div class="st"><b>{hitrepos} / {repos}</b><span>unseen projects where it found a file QNX really patched</span></div>
<div class="st"><b>0</b><span>dependencies. Python stdlib, runs on any host</span></div>
</div></section>

<h2 id="backtest">Measured against the patches QNX engineers actually wrote</h2>
<p class="sub">For each fork in the qnx-ports GitHub org we took the upstream commit QNX started from, ran Port Radar on that pristine code, and compared its predictions with the files QNX changed. We never read the held-out patches while writing rules. Across {files} files it flagged {flagged}; {hit} of them were files QNX really patched. Recall is {recall}%: many QNX patches are test-harness or feature work no static tool can predict.</p>
<div class="card">{bars}</div>
<details class="card" style="margin-top:12px"><summary>Per-project held-out results</summary><div class="tw"><table><tr><th>Project</th><th>Files scanned</th><th>Flagged</th><th>Patched by QNX</th><th>Flagged &amp; patched</th></tr>{per_rows}</table></div></details>

<h2>The most common QNX patch is one word</h2>
<div class="two"><div class="card"><p>The backtest surfaced a pattern: QNX engineers keep editing platform lists like</p>
<pre>#if defined(__FreeBSD__) || defined(__NetBSD__) <span class="k">|| defined(__QNX__)</span></pre>
<p>QNX's networking stack is FreeBSD-derived, so code that enumerates Unix platforms but omits QNX silently takes the wrong branch. Rule QNX026 finds these lists; QNX027 finds <code>#else #error</code> chains that stop the build.</p></div>
<div class="card"><p><b>Ports that compile are only half the job.</b> Port Radar also flags real-time upgrades: sleep-polling loops that should be timer pulses, timerfd that should be <code>SIGEV_PULSE</code>, AF_UNIX IPC that could be priority-inheriting native message passing, process-wide <code>setpriority</code> that should be per-thread scheduling.</p></div></div>

<h2 id="index">QNX Portability Index</h2>
<p class="sub">Twelve industrial, automotive and IoT projects that are not in qnx-ports yet, ranked by predicted effort. Use it to decide what to port next.</p>
<div class="card tw"><table><tr><th>Project</th><th>Grade</th><th>Est. hours</th><th>Blockers</th><th>Files to touch</th><th>Top issues</th></tr>{idx_rows}</table></div>

<h2 id="reports">Sample reports</h2>
<div class="grid">{cards}</div>

<h2 id="agents">Built for AI coding agents</h2>
<div class="two"><div class="card"><p>QNX's <a href="https://github.com/qnx/qnx-agent-skills">qnx-agent-skills</a> teach an agent <i>how</i> to port. Port Radar tells it <i>where to look first</i>: an ordered plan with file:line sites, fixes and evidence, as Markdown or JSON (<code>portradar.brief/1</code>).</p>
<pre><span class="k">$</span> claude mcp add portradar -- python3 -m portradar mcp</pre>
<p>Tools: <code>portradar_scan</code>, <code>portradar_explain</code>, <code>portradar_scaffold</code>.</p></div>
<div class="card"><p><b>QNX 8.0 build scaffold.</b> <code>--scaffold</code> writes a CMake toolchain (<code>CMAKE_SYSTEM_NAME QNX</code>, <code>qcc</code> with <code>gcc_nto&lt;arch&gt;</code>) and a <code>build.sh</code> for cross or self-hosted builds, with the fixes the brief implies already wired in (C99, <code>-lsocket</code>, <code>-lregex</code>, stack size).</p>
<pre><span class="k">$</span> pip install . &amp;&amp; portradar scan &lt;dir|git-url&gt;</pre></div></div>
<footer>Port Radar &middot; Apache-2.0 &middot; a QNX Global Hackathon 2026 entry. Rules cite QNX's public platform facts and the qnx-ports patches; no code from those repositories is included. Built with the help of an AI coding assistant. Scaffolds for cJSON and libmodbus were cross-built on QNX SDP 8.0; the binaries were not run on a QNX target.</footer>
</div></body></html>"""

if __name__ == "__main__":
    main()
