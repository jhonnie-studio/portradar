"""Unit and end-to-end tests. Run: python3 -m unittest discover -s tests -v"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from portradar import rules as R  # noqa: E402
from portradar.mcp import handle  # noqa: E402
from portradar.report import build_brief, to_html, to_markdown  # noqa: E402
from portradar.scaffold import generate  # noqa: E402
from portradar.scanner import file_platform, scan, strip_c  # noqa: E402


def project(files: dict) -> Path:
    d = Path(tempfile.mkdtemp(prefix="pr-test-"))
    for rel, text in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text))
    return d


def rules_of(res, active_only=True):
    return sorted({f["rule"] for f in res["findings"] if not (active_only and f["guard"])})


class Lexing(unittest.TestCase):
    def test_comments_removed_lines_kept(self):
        src = "a /* epoll_wait( */ b\n// eventfd(\nc"
        out = strip_c(src)
        self.assertEqual(out.count("\n"), 2)
        self.assertNotIn("epoll", out)
        self.assertNotIn("eventfd", out)

    def test_strings_blanked_unless_kept(self):
        src = 'x = "/proc/self/maps";'
        self.assertNotIn("/proc", strip_c(src))
        self.assertIn("/proc/self", strip_c(src, keep_strings=True))

    def test_escaped_quote(self):
        self.assertNotIn("epoll", strip_c(r'char *s = "a\"epoll_wait(";'))


class SourceRules(unittest.TestCase):
    def test_epoll_unguarded_is_blocker(self):
        d = project({"src/loop.c": "#include <sys/epoll.h>\nint f(){ return epoll_create1(0); }\n"})
        res = scan(d)
        self.assertIn("QNX001", rules_of(res))
        f = next(x for x in res["findings"] if x["rule"] == "QNX001")
        self.assertEqual(f["severity"], "blocker")
        self.assertEqual(f["file"], "src/loop.c")

    def test_linux_guard_is_recorded_as_guarded(self):
        d = project({"a.c": "#ifdef __linux__\n#include <sys/epoll.h>\n#endif\n"})
        res = scan(d)
        self.assertNotIn("QNX001", rules_of(res))
        self.assertIn("QNX001", rules_of(res, active_only=False))

    def test_qnx_aware_code_is_skipped(self):
        d = project({"a.c": "#if defined(__QNX__)\nint x = POLLRDHUP;\n#else\nint y = POLLRDHUP;\n#endif\n"})
        res = scan(d)
        # the #if __QNX__ branch is skipped; the #else branch is excluded on QNX
        self.assertNotIn("QNX015", rules_of(res, active_only=False))

    def test_linux_backend_file_is_guarded(self):
        d = project({"src/unix/linux.c": "#include <sys/inotify.h>\n", "src/unix/darwin.c": "#include <sys/epoll.h>\n"})
        res = scan(d)
        self.assertEqual(rules_of(res), [])
        self.assertIn("QNX005", rules_of(res, active_only=False))
        self.assertNotIn("QNX001", rules_of(res, active_only=False))  # other-OS file is skipped entirely

    def test_proc_path_in_string(self):
        d = project({"m.c": 'FILE *f = fopen("/proc/meminfo", "r");\n'})
        self.assertIn("QNX009", rules_of(scan(d)))

    def test_phys_pages(self):
        d = project({"m.c": "long n = sysconf(_SC_PHYS_PAGES);\n"})
        self.assertIn("QNX010", rules_of(scan(d)))

    def test_platform_list_without_qnx(self):
        d = project({"n.c": "#if defined(__FreeBSD__) || defined(__NetBSD__)\nint bsd;\n#endif\n"})
        res = scan(d)
        self.assertIn("QNX026", rules_of(res))
        msg = next(x for x in res["findings"] if x["rule"] == "QNX026")["message"]
        self.assertIn("__FreeBSD__", msg)

    def test_platform_list_with_qnx_is_fine(self):
        d = project({"n.c": "#if defined(__FreeBSD__) || defined(__QNX__)\nint bsd;\n#endif\n"})
        self.assertNotIn("QNX026", rules_of(scan(d)))

    def test_single_apple_check_not_flagged(self):
        d = project({"n.c": "#ifdef __APPLE__\nint mac;\n#endif\n"})
        self.assertNotIn("QNX026", rules_of(scan(d)))

    def test_error_chain(self):
        d = project({"os.h": "#if defined(__linux__)\n#define A 1\n#elif defined(__APPLE__)\n#define A 2\n#else\n#error unsupported OS\n#endif\n"})
        res = scan(d)
        self.assertIn("QNX027", rules_of(res))
        f = next(x for x in res["findings"] if x["rule"] == "QNX027")
        self.assertEqual(f["line"], 5)

    def test_continued_directive(self):
        d = project({"n.c": "#if defined(__sun) || \\\n    defined(_AIX)\nint x;\n#endif\n"})
        self.assertIn("QNX026", rules_of(scan(d)))

    def test_implicit_include_timeval(self):
        d = project({"t.c": "#include <stdio.h>\nstruct timeval tv;\n"})
        self.assertIn("QNX025", rules_of(scan(d)))

    def test_implicit_include_satisfied_through_local_header(self):
        d = project({"t.c": '#include "common.h"\nstruct timeval tv;\n', "common.h": "#include <sys/time.h>\n"})
        self.assertNotIn("QNX025", rules_of(scan(d)))

    def test_large_stack_buffer(self):
        d = project({"b.c": "void f(void) {\n    char big[1048576];\n}\n"})
        self.assertIn("QNX024", rules_of(scan(d)))

    def test_sleep_poll_opportunity(self):
        d = project({"p.c": "void f(void) {\n    while (running) {\n        check();\n        usleep(1000);\n    }\n}\n"})
        res = scan(d)
        self.assertIn("RT001", rules_of(res))
        b = build_brief(res)
        self.assertTrue(any(o["rule"] == "RT001" for o in b["realtime_opportunities"]))


class BuildRules(unittest.TestCase):
    def test_c89_in_cmake(self):
        d = project({"CMakeLists.txt": "project(x C)\nset(FLAGS -std=c89 -Wall)\nadd_library(x x.c)\n", "x.c": "int x;\n"})
        self.assertIn("QNX101", rules_of(scan(d)))

    def test_configure_os_case(self):
        d = project({"configure.ac": "case \"$host_os\" in\n  linux*|freebsd*) ok=1 ;;\nesac\n"})
        self.assertIn("QNX102", rules_of(scan(d)))

    def test_configure_os_case_with_qnx(self):
        d = project({"configure.ac": "case \"$host_os\" in\n  linux*|freebsd*|nto-qnx*) ok=1 ;;\nesac\n"})
        self.assertNotIn("QNX102", rules_of(scan(d)))

    def test_socket_link_per_target(self):
        d = project({"net/CMakeLists.txt": "add_executable(srv srv.c)\n",
                     "net/srv.c": "int s(void){ return socket(2,1,0); }\n",
                     "CMakeLists.txt": "project(p C)\nadd_subdirectory(net)\n"})
        res = scan(d)
        files = {f["file"] for f in res["findings"] if f["rule"] == "QNX105"}
        self.assertEqual(files, {"net/CMakeLists.txt"})

    def test_socket_link_already_present(self):
        d = project({"CMakeLists.txt": "add_executable(srv srv.c)\ntarget_link_libraries(srv socket)\n",
                     "srv.c": "int s(void){ return socket(2,1,0); }\n"})
        self.assertNotIn("QNX105", rules_of(scan(d)))

    def test_tests_not_installed(self):
        d = project({"tests/CMakeLists.txt": "add_executable(t t.c)\nadd_test(NAME t COMMAND t)\n", "tests/t.c": "int main(){return 0;}\n"})
        self.assertIn("QNX107", rules_of(scan(d)))


class Platform(unittest.TestCase):
    def test_file_platform(self):
        self.assertEqual(file_platform("src/unix/linux.c"), "linux")
        self.assertEqual(file_platform("src/unix/darwin-proctitle.c"), "other")
        self.assertEqual(file_platform("src/win/core.c"), "other")
        self.assertEqual(file_platform("src/unix/qnx.c"), "qnx")
        self.assertEqual(file_platform("src/unix/core.c"), "")


class Brief(unittest.TestCase):
    def setUp(self):
        self.d = project({
            "CMakeLists.txt": "project(demo C)\nset(CMAKE_C_FLAGS \"-std=c89\")\nadd_executable(demo main.c)\nenable_testing()\nadd_test(NAME t COMMAND demo)\n",
            "main.c": "#include <sys/epoll.h>\n#include <sys/timerfd.h>\nint main(void){ int s = socket(2,1,0); return epoll_create1(0) + timerfd_create(1,0) + s; }\n",
        })
        self.brief = build_brief(scan(self.d), project="demo")

    def test_schema_and_order(self):
        b = self.brief
        self.assertEqual(b["schema"], "portradar.brief/1")
        sev = [s["severity"] for s in b["plan"]]
        self.assertEqual(sev, sorted(sev, key=["blocker", "link", "review"].index))
        self.assertEqual(b["plan"][0]["rule"], "QNX101")  # build-level blocker first
        self.assertGreater(b["estimate"]["hours"], 0)
        self.assertIn(b["estimate"]["grade"], "ABCDE")
        self.assertTrue(0 <= b["estimate"]["readiness"] <= 100)
        json.dumps(b)

    def test_native_upgrade_for_timerfd(self):
        self.assertTrue(any(o["rule"] == "QNX003" for o in self.brief["realtime_opportunities"]))

    def test_markdown_and_html(self):
        md = to_markdown(self.brief)
        self.assertIn("# QNX 8.0 porting brief: demo", md)
        self.assertIn("main.c:1", md)
        html = to_html(self.brief)
        self.assertIn("<title>Port Radar: demo</title>", html)
        self.assertIn("prefers-color-scheme:dark", html)
        self.assertNotIn("<script", html)  # static, self-contained

    def test_scaffold(self):
        out = Path(tempfile.mkdtemp())
        files = generate(self.d, self.brief, out)
        names = {p.name for p in files}
        self.assertEqual(names, {"qnx800.toolchain.cmake", "build.sh", "README.md"})
        tc = (out / "qnx800.toolchain.cmake").read_text()
        self.assertIn("set(CMAKE_SYSTEM_NAME QNX)", tc)
        self.assertIn("gcc_nto${QNX_ARCH}", tc)
        self.assertIn("-lsocket", tc)
        self.assertIn("-DCMAKE_C_STANDARD=99", (out / "build.sh").read_text())
        self.assertTrue(os.access(out / "build.sh", os.X_OK))
        r = subprocess.run(["sh", "-n", str(out / "build.sh")], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class Interfaces(unittest.TestCase):
    def test_mcp_handshake_and_scan(self):
        d = project({"a.c": "#include <sys/inotify.h>\n"})
        init = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
        self.assertEqual(init["result"]["serverInfo"]["name"], "portradar")
        self.assertIsNone(handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        tools = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, {"portradar_scan", "portradar_explain", "portradar_scaffold"})
        r = handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "portradar_scan", "arguments": {"path": str(d)}}})
        self.assertFalse(r["result"]["isError"])
        self.assertIn("inotify", r["result"]["content"][0]["text"])
        bad = handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                      "params": {"name": "portradar_explain", "arguments": {"rule": "NOPE"}}})
        self.assertTrue(bad["result"]["isError"])

    def test_mcp_over_stdio(self):
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "portradar_explain", "arguments": {"rule": "qnx026"}}}]
        p = subprocess.run([sys.executable, "-m", "portradar", "mcp"], cwd=ROOT, capture_output=True, text=True,
                           input="\n".join(json.dumps(m) for m in msgs) + "\n", timeout=60)
        lines = [json.loads(l) for l in p.stdout.splitlines()]
        self.assertEqual([l["id"] for l in lines], [1, 2])
        self.assertIn("Platform list without QNX", lines[1]["result"]["content"][0]["text"])

    def test_cli_scan_and_fail_on(self):
        d = project({"CMakeLists.txt": "set(X -std=c89)\n", "a.c": "int a;\n"})
        out = Path(tempfile.mkdtemp())
        p = subprocess.run([sys.executable, "-m", "portradar", "scan", str(d), "--out", str(out), "--fail-on", "blocker"],
                           cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 1, p.stderr)
        for n in ("brief.json", "PORTING-BRIEF.md", "report.html"):
            self.assertTrue((out / n).exists())
        clean = project({"a.c": "int a;\n"})
        p = subprocess.run([sys.executable, "-m", "portradar", "scan", str(clean), "--out", str(out), "--fail-on", "blocker"],
                           cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_rule_catalogue_is_consistent(self):
        for rid, r in R.ALL_RULES.items():
            self.assertEqual(rid, r.id)
            self.assertIn(r.severity, ("blocker", "link", "review", "info", "opportunity"))
            self.assertIn(r.confidence, ("high", "medium", "low"))
            self.assertTrue(r.fix and r.message and r.source)


class Backtest(unittest.TestCase):
    """Regression guard on the real-port benchmark (skipped if the benchmark sources are not downloaded)."""

    def test_cjson_prediction_matches_qnx_patch(self):
        src = ROOT / "bench" / "src" / "cJSON"
        if not src.exists():
            self.skipTest("bench sources not downloaded (run bench/fetch_src.py)")
        rules = rules_of(scan(src))
        # QNX engineers removed -std=c89 for QNX and installed the tests (qnx-ports/cJSON)
        self.assertIn("QNX101", rules)
        self.assertIn("QNX107", rules)


if __name__ == "__main__":
    unittest.main()
