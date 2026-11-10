"""Static scanner: walks a source tree and produces findings for QNX 8.0 portability."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, asdict
from pathlib import Path

from . import rules as R

MAX_FILE_BYTES = 2_000_000
SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "build", "_build", "out", ".github", "__pycache__"}


@dataclass
class Finding:
    rule: str
    file: str
    line: int
    snippet: str
    detail: str = ""       # rendered message (some rules are templated)
    guard: str = ""        # "", or the condition protecting this line

    def to_dict(self) -> dict:
        r = R.ALL_RULES[self.rule]
        d = asdict(self)
        d.update(title=r.title, category=r.category, severity=r.severity, effort_min=r.effort_min,
                 message=self.detail or r.message, fix=r.fix, source=r.source, confidence=r.confidence)
        if r.native_upgrade:
            d["native_upgrade"] = r.native_upgrade
        return d


# ----------------------------------------------------------------------------- lexing
def strip_c(text: str, keep_strings: bool = False) -> str:
    """Blank out comments (and optionally string/char literals) while preserving line structure."""
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            j = text.find("\n", i)
            j = n if j == -1 else j
            out.append(" " * (j - i))
            i = j
        elif c == "/" and nxt == "*":
            j = text.find("*/", i + 2)
            j = n if j == -1 else j + 2
            out.append("".join(ch if ch == "\n" else " " for ch in text[i:j]))
            i = j
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n)
            lit = text[i:j]
            # keep #include <...> lines intact: <> are not quotes, so nothing to do there
            out.append(lit if keep_strings else c + " " * max(0, len(lit) - 2) + (c if len(lit) > 1 else ""))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


DIRECTIVE = re.compile(r"^\s*#\s*(if|ifdef|ifndef|elif|else|endif|error|include)\b(.*)$")
IDENT = re.compile(r"[A-Za-z_]\w*")


def macros_in(expr: str) -> set[str]:
    return set(IDENT.findall(expr)) - {"defined", "if", "ifdef", "ifndef", "elif"}


@dataclass
class Frame:
    line: int
    branches: list            # list of (kind, expr, line)
    has_error_in_else: bool = False


class Preproc:
    """Tracks #if nesting so findings know which condition protects them."""

    def __init__(self):
        self.stack: list[Frame] = []
        self.chains: list[Frame] = []  # completed chains (for #error analysis)

    def feed(self, kind: str, expr: str, line: int):
        if kind in ("if", "ifdef", "ifndef"):
            e = expr.strip()
            if kind == "ifdef":
                e = f"defined({e})"
            elif kind == "ifndef":
                e = f"!defined({e})"
            self.stack.append(Frame(line, [("if", e, line)]))
        elif kind == "elif" and self.stack:
            self.stack[-1].branches.append(("elif", expr.strip(), line))
        elif kind == "else" and self.stack:
            self.stack[-1].branches.append(("else", "", line))
        elif kind == "endif" and self.stack:
            self.chains.append(self.stack.pop())
        elif kind == "error" and self.stack:
            if self.stack[-1].branches[-1][0] == "else":
                self.stack[-1].has_error_in_else = True

    def context(self) -> list[tuple[str, str, list[str]]]:
        """For each open frame: (branch_kind, current_expr, previous_exprs)."""
        ctx = []
        for f in self.stack:
            kind, expr, _ = f.branches[-1]
            prev = [b[1] for b in f.branches[:-1]]
            ctx.append((kind, expr, prev))
        return ctx


def qnx_excluded_or_handled(ctx) -> str:
    """Return a reason string if code at this point is already QNX-aware or excluded on QNX."""
    for kind, expr, prev in ctx:
        m = macros_in(expr)
        if kind in ("if", "elif"):
            if m & R.QNX_MACROS:
                return "qnx-aware"
            if m & R.LINUX_MACROS and "!" not in expr.split("defined")[0] and not re.search(r"!\s*defined\s*\(?\s*__linux", expr):
                return "linux-only branch"
            if any(re.match(r"HAVE_|USE_|ENABLE_", x) for x in m) and not expr.lstrip().startswith("!"):
                return "feature-gated (" + expr.strip()[:60] + ")"
        if kind == "else" or kind == "elif":
            for p in prev:
                pm = macros_in(p)
                if pm & R.QNX_MACROS and not p.lstrip().startswith("!"):
                    return "qnx-aware"
    return ""


# ----------------------------------------------------------------------------- file discovery
def iter_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            ext = p.suffix.lower()
            if ext in R.SOURCE_EXT:
                yield p, "source"
            elif fn in R.BUILD_NAMES or ext in R.BUILD_EXT:
                yield p, "build"


def read(p: Path) -> str | None:
    try:
        if p.stat().st_size > MAX_FILE_BYTES:
            return None
        return p.read_text(errors="replace")
    except OSError:
        return None


INCLUDE_RE = re.compile(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]', re.M)

_SIZE_T_OK = {"stddef.h", "stdlib.h", "stdio.h", "string.h", "sys/types.h", "unistd.h", "wchar.h", "time.h",
              "signal.h", "stdarg.h", "sys/socket.h", "pthread.h", "strings.h", "sys/uio.h", "sys/stat.h", "fcntl.h",
              "netdb.h", "sys/mman.h", "regex.h", "dirent.h", "inttypes.h", "netinet/in.h", "arpa/inet.h", "glob.h",
              "cstddef", "cstdlib", "cstdio", "cstring", "string", "vector", "iostream", "memory", "map", "cstdint",
              "algorithm", "functional", "utility", "array", "sstream", "ostream", "istream", "set", "list", "new",
              "atomic", "thread", "mutex", "chrono", "limits", "unordered_map", "fstream", "iomanip", "deque", "queue"}
_TIME_OK = {"time.h", "sys/time.h", "pthread.h", "sched.h", "sys/stat.h", "signal.h", "semaphore.h", "sys/select.h",
            "ctime", "chrono", "thread", "mutex", "condition_variable", "sys/resource.h", "aio.h", "mqueue.h"}

IMPLICIT = [  # (symbol regex, header that must be visible, headers that also satisfy it)
    (re.compile(r"\bstruct\s+timeval\b|\bgettimeofday\s*\("), "sys/time.h",
     {"sys/time.h", "sys/select.h", "sys/resource.h"}),
    (re.compile(r"\bfd_set\b|\bFD_(?:SET|ZERO|ISSET)\s*\(|(?<![.>:\w])select\s*\(\s*\w"), "sys/select.h",
     {"sys/select.h", "sys/time.h"}),
    (re.compile(r"\bstruct\s+timespec\b|\bclock_gettime\s*\(|\bnanosleep\s*\("), "time.h", _TIME_OK),
]


class IncludeGraph:
    """Resolves which system headers a file can see through its local (quoted) includes."""

    def __init__(self, root: Path, texts: dict[str, str]):
        self.root = root
        self.texts = texts
        self.by_name: dict[str, list[str]] = {}
        for rel in texts:
            self.by_name.setdefault(os.path.basename(rel), []).append(rel)
        self.cache: dict[str, set[str]] = {}

    def direct(self, rel: str):
        sys_inc, loc_inc = set(), []
        for kind, name in INCLUDE_RE.findall(self.texts.get(rel, "")):
            if kind == "<":
                sys_inc.add(name)
                # angle-bracket includes of project headers (e.g. <libssh2.h>) also resolve locally
                if os.path.basename(name) in self.by_name:
                    loc_inc.append(name)
            else:
                loc_inc.append(name)
        return sys_inc, loc_inc

    def visible(self, rel: str, depth: int = 0, seen=None) -> set[str]:
        if rel in self.cache:
            return self.cache[rel]
        seen = seen if seen is not None else set()
        if rel in seen or depth > 12:
            return set()
        seen.add(rel)
        sys_inc, loc = self.direct(rel)
        vis = set(sys_inc)
        for name in loc:
            for cand in self.by_name.get(os.path.basename(name), [])[:3]:
                vis |= self.visible(cand, depth + 1, seen)
        if depth == 0:
            self.cache[rel] = vis
        return vis


ELEM_SIZE = {"char": 1, "uint8_t": 1, "int8_t": 1, "unsigned char": 1, "short": 2, "uint16_t": 2, "int": 4,
             "uint32_t": 4, "int32_t": 4, "float": 4, "long": 8, "double": 8, "uint64_t": 8, "int64_t": 8}
LOCAL_ARRAY = re.compile(r"^\s{2,}(?:static\s+)?((?:unsigned\s+)?\w+)\s+\w+\s*\[\s*(\d+)\s*\]\s*[;=]")
LOOP_START = re.compile(r"\b(?:while|for)\s*\(")
SLEEP_CALL = re.compile(r"\b(?:usleep|nanosleep|sleep)\s*\(")


# ----------------------------------------------------------------------------- scanning
OTHER_OS_FILE = re.compile(r"(?:^|[/_\-.])(darwin|macos|mac|osx|apple|ios|freebsd|netbsd|openbsd|dragonfly|kqueue|"
                           r"sunos|solaris|illumos|aix|os390|zos|mvs|haiku|cygwin|msys|mingw|win|win32|windows|w32|"
                           r"ibmi|pase|hurd|android|emscripten|wasi)(?:[/_\-.]|$)", re.I)
LINUX_FILE = re.compile(r"(?:^|[/_\-.])(linux|epoll|inotify|netlink)(?:[/_\-.]|$)", re.I)


def file_platform(rel: str) -> str:
    """'' for portable files, 'linux' for Linux-backend files, 'other' for files of other OSes."""
    low = rel.lower()
    if "qnx" in low or "nto" in os.path.basename(low).split(".")[0].split("_"):
        return "qnx"
    if LINUX_FILE.search(low):
        return "linux"
    if OTHER_OS_FILE.search(low):
        return "other"
    return ""


def scan_source(rel: str, raw: str, graph: IncludeGraph) -> list[Finding]:
    plat = file_platform(rel)
    if plat in ("other", "qnx"):
        return []
    found = _scan_source(rel, raw, graph)
    if plat == "linux":
        for f in found:
            f.guard = f.guard or "linux-only file"
    return found


def _scan_source(rel: str, raw: str, graph: IncludeGraph) -> list[Finding]:
    code = strip_c(raw)
    code_s = strip_c(raw, keep_strings=True)
    lines, lines_s, raw_lines = code.split("\n"), code_s.split("\n"), raw.split("\n")
    pp = Preproc()
    out: list[Finding] = []
    pending_dir = ""
    loop_depth_until = -1

    def add(rule, ln, detail="", guard=""):
        out.append(Finding(rule, rel, ln + 1, raw_lines[ln].strip()[:160], detail, guard))

    i = 0
    while i < len(lines):
        line = lines[i]
        # join continued directives
        if DIRECTIVE.match(line) or pending_dir:
            full, j = line, i
            while full.rstrip().endswith("\\") and j + 1 < len(lines):
                j += 1
                full = full.rstrip()[:-1] + " " + lines[j]
            m = DIRECTIVE.match(full)
            if m:
                kind, expr = m.group(1), m.group(2)
                if kind in ("if", "elif"):
                    check_platform_list(rel, i, expr, pp, add)
                pp.feed(kind, expr, i)
                if kind == "endif" and pp.chains:
                    check_error_chain(rel, pp.chains[-1], add)
                if kind == "include":
                    apply_patterns(i, full, lines_s[i], pp, add, include_line=True)
            i = j + 1
            continue

        apply_patterns(i, line, lines_s[i], pp, add)

        # sleep-polling loops (opportunity)
        if LOOP_START.search(line):
            loop_depth_until = i + 12
        if i <= loop_depth_until and SLEEP_CALL.search(line) and not qnx_excluded_or_handled(pp.context()):
            add("RT001", i)
            loop_depth_until = -1

        # large local buffers
        m = LOCAL_ARRAY.match(line)
        if m:
            size = ELEM_SIZE.get(m.group(1), 0) * int(m.group(2))
            if size >= 256 * 1024 and not qnx_excluded_or_handled(pp.context()):
                add("QNX024", i, f"A {size // 1024} KiB local array; QNX's default thread stack is far smaller than "
                              "Linux's 8 MB, so this can overflow the stack.")
        i += 1

    # missing implicit includes (file level)
    if Path(rel).suffix.lower() in R.SOURCE_EXT:
        vis = graph.visible(rel)
        for sym_re, hdr, ok in IMPLICIT:
            if vis & ok:
                continue
            for ln, l in enumerate(lines):
                mm = sym_re.search(l)
                if mm and not l.lstrip().startswith("#"):
                    rule = R.ALL_RULES["QNX025"]
                    add("QNX025", ln, rule.message.format(sym=mm.group(0).strip(" ("), hdr=hdr))
                    break
    return out


def apply_patterns(i, line, line_s, pp, add, include_line=False):
    ctx = None
    for rule in R.SOURCE_RULES + R.OPPORTUNITY_RULES:
        hit = any(re.search(p, line) for p in rule.patterns) or any(re.search(p, line_s) for p in rule.string_patterns)
        if not hit:
            continue
        if not include_line and rule.patterns and any(p.startswith("#") for p in rule.patterns) \
                and all(p.startswith("#") for p in rule.patterns) and not rule.string_patterns:
            continue
        if ctx is None:
            ctx = pp.context()
        why = qnx_excluded_or_handled(ctx)
        if why == "qnx-aware":
            continue
        if why:
            # Linux-only / feature-gated code is normally compiled out on QNX: record, but as guarded.
            add(rule.id, i, guard=why)
        else:
            add(rule.id, i)


def check_platform_list(rel, i, expr, pp, add):
    m = macros_in(expr)
    if m & R.QNX_MACROS:
        return
    unix = m & R.OTHER_UNIX
    oses = sorted(unix | (m & R.LINUX_MACROS))
    if not unix:
        return
    if len(oses) >= 2 or (unix & R.BSD_MACROS):
        if qnx_excluded_or_handled(pp.context()) == "qnx-aware":
            return
        rule = R.ALL_RULES["QNX026"]
        add("QNX026", i, rule.message.format(oses=", ".join(oses)))


def check_error_chain(rel, frame: Frame, add):
    if not frame.has_error_in_else:
        return
    names = set()
    for _, expr, _ in frame.branches:
        names |= macros_in(expr)
    if names & R.QNX_MACROS:
        return
    oses = sorted(names & (R.OTHER_UNIX | R.LINUX_MACROS))
    if not oses:
        return
    line = frame.branches[-1][2]  # the #else line
    add("QNX027", line, R.ALL_RULES["QNX027"].message.format(oses=", ".join(oses)))


# ---- build files
CASE_ARM = re.compile(r"^\s*\(?\s*([\w*\-.|\[\]]+(?:\s*\|\s*[\w*\-.\[\]]+)*)\s*\)\s*(?:;;|$|\S)")
OS_WORDS = re.compile(r"\b(linux|freebsd|netbsd|openbsd|darwin|solaris|sunos|aix|cygwin|mingw|dragonfly|haiku|hpux|kfreebsd|gnu)\w*\*", re.I)
CMAKE_OS = re.compile(r"(?:CMAKE_SYSTEM_NAME|CMAKE_HOST_SYSTEM_NAME)\s*(?:STREQUAL|MATCHES)\s*\"?(Linux|FreeBSD|Darwin|NetBSD|OpenBSD|SunOS|AIX|Android)|if\s*\(\s*(?:NOT\s+)?(LINUX|APPLE|BSD|CMAKE_SYSTEM_NAME\s+MATCHES\s+\"BSD)", re.I)


def scan_build(rel: str, raw: str) -> list[Finding]:
    out = []
    lines = raw.split("\n")
    code = [re.sub(r"(?<![\\$])#.*$", "", l) if not rel.endswith(("Makefile", ".mk", ".mak", "Makefile.am")) else l
            for l in lines]
    base = os.path.basename(rel)
    for i, l in enumerate(code):
        for rule in R.BUILD_RULES:
            if rule.patterns and any(re.search(p, l) for p in rule.patterns):
                out.append(Finding(rule.id, rel, i + 1, lines[i].strip()[:160]))
    # host-os case lists (autoconf / configure / m4)
    if base in ("configure.ac", "configure.in", "configure") or rel.endswith(".m4"):
        for i, l in enumerate(lines):
            if "qnx" in l.lower() or "nto" in l.lower():
                continue
            if CASE_ARM.match(l) and len(set(x.lower() for x in OS_WORDS.findall(l))) >= 2:
                out.append(Finding("QNX102", rel, i + 1, l.strip()[:160]))
    # cmake OS dispatch
    if base == "CMakeLists.txt" or rel.endswith(".cmake"):
        if "QNX" not in raw:
            oses = sorted({(m.group(1) or m.group(2)) for m in CMAKE_OS.finditer(raw)})
            if oses:
                first = next(i for i, l in enumerate(lines) if CMAKE_OS.search(l))
                out.append(Finding("QNX108", rel, first + 1, lines[first].strip()[:160],
                                   R.ALL_RULES["QNX108"].message.format(oses=", ".join(oses))))
    # dedupe identical rule/line
    seen, uniq = set(), []
    for f in out:
        k = (f.rule, f.line)
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    return uniq


# ----------------------------------------------------------------------------- project
def scan(root: str | Path) -> dict:
    root = Path(root).resolve()
    texts: dict[str, str] = {}
    kinds: dict[str, str] = {}
    for p, kind in iter_files(root):
        t = read(p)
        if t is None:
            continue
        rel = str(p.relative_to(root))
        texts[rel], kinds[rel] = t, kind
    graph = IncludeGraph(root, {k: v for k, v in texts.items() if kinds[k] == "source"})
    findings: list[Finding] = []
    loc = 0
    qnx_aware_files = []
    for rel, t in texts.items():
        if kinds[rel] == "source":
            loc += t.count("\n") + 1
            findings += scan_source(rel, t, graph)
            if re.search(r"\b__QNX(?:NTO)?__\b", t):
                qnx_aware_files.append(rel)
        else:
            findings += scan_build(rel, t)
    build_blob = "\n".join(t for r, t in texts.items() if kinds[r] == "build")
    findings += project_rules(texts, kinds, build_blob)
    return {
        "root": str(root),
        "files_scanned": len(texts),
        "source_files": sum(1 for k in kinds.values() if k == "source"),
        "build_files": sum(1 for k in kinds.values() if k == "build"),
        "loc": loc,
        "qnx_aware_files": qnx_aware_files,
        "findings": [f.to_dict() for f in findings],
    }


TARGET_DEF = re.compile(r"\b(?:add_executable|add_library)\s*\(|^\s*\w+_(?:SOURCES|LDADD|LIBADD)\s*[+]?=", re.M)
SOCKET_LIB = re.compile(r"(?:-l|\b)socket\b(?!\s*\()|AC_SEARCH_LIBS\s*\(\s*\[?socket|AC_CHECK_LIB\s*\(\s*\[?socket")


def project_rules(texts, kinds, build_blob):
    """Link and packaging rules that need the whole tree: which build file owns which sources."""
    out = []
    src_dirs_socket, src_dirs_regex = set(), set()
    for rel, t in texts.items():
        if kinds[rel] != "source" or file_platform(rel) in ("other", "qnx"):
            continue
        st = strip_c(t)
        d = os.path.dirname(rel)
        if R.SOCKET_API.search(st):
            src_dirs_socket.add(d)
        if R.REGEX_API.search(st):
            src_dirs_regex.add(d)
    autotools_socket = bool(re.search(r"AC_SEARCH_LIBS\s*\(\s*\[?socket", build_blob))
    build_files = sorted(r for r in texts if kinds[r] == "build" and os.path.basename(r) in ("CMakeLists.txt", "Makefile.am", "meson.build"))
    for bf in build_files:
        t = texts[bf]
        if not TARGET_DEF.search(t):
            continue
        d = os.path.dirname(bf)
        owns = lambda dirs: any(x == d or x.startswith(d + "/") if d else True for x in dirs)
        if owns(src_dirs_socket) and not autotools_socket and not SOCKET_LIB.search(t) and "QNX" not in t:
            out.append(Finding("QNX105", bf, 1, "(targets here compile sources that call the BSD socket API)"))
        if owns(src_dirs_regex) and not re.search(r"\bregex\b", t):
            out.append(Finding("QNX106", bf, 1, "(targets here compile sources that call regcomp/regexec)"))
        if os.path.basename(bf) == "CMakeLists.txt" and re.search(r"\badd_test\s*\(", t) and "QNX" not in t \
                and not re.search(r"install\s*\(\s*TARGETS", t):
            out.append(Finding("QNX107", bf, 1, "(tests are built here but never installed to the target)"))
    return out
