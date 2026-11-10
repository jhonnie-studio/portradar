"""Command line: portradar scan <path|git-url> | rules | scaffold <path> | mcp"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__
from . import rules as R
from .report import build_brief, to_html, to_markdown
from .scaffold import generate
from .scanner import scan

URL = re.compile(r"^(https?://|git@)")


def resolve(target: str, ref: str | None = None) -> tuple[Path, str]:
    """Accept a local directory or a git URL (shallow-cloned into a temp dir)."""
    if URL.match(target):
        name = target.rstrip("/").split("/")[-1].removesuffix(".git")
        tmp = Path(tempfile.mkdtemp(prefix="portradar-")) / name
        cmd = ["git", "clone", "-q", "--depth", "1"] + (["--branch", ref] if ref else []) + [target, str(tmp)]
        subprocess.run(cmd, check=True)
        return tmp, name
    p = Path(target).expanduser().resolve()
    if not p.is_dir():
        raise SystemExit(f"portradar: not a directory or git URL: {target}")
    return p, p.name


def cmd_scan(a) -> int:
    root, name = resolve(a.target, a.ref)
    brief = build_brief(scan(root), project=a.name or name)
    out = Path(a.out or f"portradar-out/{brief['project']}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "brief.json").write_text(json.dumps(brief, indent=1))
    (out / "PORTING-BRIEF.md").write_text(to_markdown(brief))
    (out / "report.html").write_text(to_html(brief))
    if a.scaffold:
        generate(root, brief, out / "qnx")
    s, e = brief["stats"], brief["estimate"]
    print(f"{brief['project']}: readiness {e['readiness']}/100 (grade {e['grade']}), ~{e['hours']} h, "
          f"{s['by_severity'].get('blocker', 0)} blockers, {s['findings']} findings in {s['files_flagged']} of "
          f"{s['files_scanned']} files, {s['opportunities']} real-time upgrades")
    for st in brief["plan"][:8]:
        print(f"  [{st['severity']:7}] {st['rule']} {st['title']} ({len(st['sites'])})")
    print(f"wrote {out}/report.html, PORTING-BRIEF.md, brief.json" + (", qnx/" if a.scaffold else ""))
    if a.fail_on:
        bad = sum(1 for st in brief["plan"] if st["severity"] == a.fail_on)
        return 1 if bad else 0
    return 0


def cmd_rules(a) -> int:
    for r in R.ALL_RULES.values():
        print(f"{r.id}  {r.severity:11} {r.category:14} {r.title}")
    return 0


def cmd_scaffold(a) -> int:
    root, name = resolve(a.target)
    brief = build_brief(scan(root), project=name)
    for p in generate(root, brief, a.out):
        print("wrote", p)
    return 0


def cmd_mcp(a) -> int:
    from .mcp import serve
    serve()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="portradar", description="Predict where Linux C/C++ code breaks on QNX 8.0.")
    ap.add_argument("--version", action="version", version=f"portradar {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="scan a directory or git URL and write a porting brief")
    s.add_argument("target"); s.add_argument("--out"); s.add_argument("--name"); s.add_argument("--ref")
    s.add_argument("--scaffold", action="store_true", help="also generate a QNX build scaffold")
    s.add_argument("--fail-on", choices=["blocker", "link", "review"], help="exit 1 if findings of this severity exist (CI)")
    s.set_defaults(fn=cmd_scan)
    sub.add_parser("rules", help="list rules").set_defaults(fn=cmd_rules)
    sc = sub.add_parser("scaffold", help="write a QNX build scaffold into <target>/qnx")
    sc.add_argument("target"); sc.add_argument("--out"); sc.set_defaults(fn=cmd_scaffold)
    sub.add_parser("mcp", help="run as an MCP server on stdio (for AI coding agents)").set_defaults(fn=cmd_mcp)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
