"""Minimal MCP server (JSON-RPC 2.0 over stdio, no dependencies).

Lets an AI coding agent (Claude Code, Codex, ...) call Port Radar before it starts a port:
  portradar_scan(path)          -> the porting brief (summary + ordered plan)
  portradar_explain(rule)       -> what a rule means, its fix and its evidence
  portradar_scaffold(path)      -> write a QNX build scaffold into <path>/qnx
Register with:  claude mcp add portradar -- python3 -m portradar mcp
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import __version__
from . import rules as R
from .report import build_brief, evidence_line, to_markdown
from .scaffold import generate
from .scanner import scan

PROTOCOL = "2025-06-18"
TOOLS = [
    {"name": "portradar_scan",
     "description": "Scan a local C/C++ source tree and return a QNX 8.0 porting brief: readiness grade, effort "
                    "estimate and an ordered fix plan with file:line sites and evidence. Call this BEFORE porting.",
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string", "description": "Absolute path to the project root"},
         "format": {"type": "string", "enum": ["markdown", "json"], "default": "markdown"}},
         "required": ["path"]}},
    {"name": "portradar_explain",
     "description": "Explain one Port Radar rule (e.g. QNX026): what breaks on QNX, how to fix it, and the evidence.",
     "inputSchema": {"type": "object", "properties": {"rule": {"type": "string"}}, "required": ["rule"]}},
    {"name": "portradar_scaffold",
     "description": "Write a QNX SDP 8.0 build scaffold (toolchain file + build.sh) into <path>/qnx.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
]


def call(name: str, args: dict) -> str:
    if name == "portradar_scan":
        p = Path(args["path"]).expanduser()
        if not p.is_dir():
            raise ValueError(f"not a directory: {p}")
        brief = build_brief(scan(p))
        if args.get("format") == "json":
            return json.dumps(brief)
        return to_markdown(brief, max_sites=5)
    if name == "portradar_explain":
        r = R.ALL_RULES.get(args["rule"].upper())
        if not r:
            raise ValueError(f"unknown rule {args['rule']}")
        return (f"{r.id} {r.title} [{r.severity}, confidence {r.confidence}]\n{r.message}\nFix: {r.fix}\n"
                f"Evidence: {r.source}\nBacktest: {evidence_line(r.id)}"
                + (f"\nQNX-native upgrade: {r.native_upgrade}" if r.native_upgrade else ""))
    if name == "portradar_scaffold":
        p = Path(args["path"]).expanduser()
        brief = build_brief(scan(p))
        return "\n".join(f"wrote {x}" for x in generate(p, brief))
    raise ValueError(f"unknown tool {name}")


def handle(msg: dict) -> dict | None:
    mid, method = msg.get("id"), msg.get("method")
    if method == "initialize":
        result = {"protocolVersion": msg.get("params", {}).get("protocolVersion", PROTOCOL),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "portradar", "version": __version__}}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        p = msg.get("params", {})
        try:
            text, err = call(p.get("name"), p.get("arguments") or {}), False
        except Exception as e:  # report tool errors in-band, per MCP
            text, err = f"error: {e}", True
        result = {"content": [{"type": "text", "text": text}], "isError": err}
    elif method == "ping":
        result = {}
    elif mid is None:
        return None  # notification (e.g. notifications/initialized)
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(stdin=sys.stdin, stdout=sys.stdout):
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}) + "\n")
            stdout.flush()
            continue
        resp = handle(msg)
        if resp is not None:
            stdout.write(json.dumps(resp) + "\n")
            stdout.flush()
