# Port Radar

**Point it at any Linux C/C++ project. Before you write a line of code, it tells you where that project will break on QNX 8.0, how to fix each spot, and roughly how long the port will take.**

Port Radar is a host tool for macOS, Linux, and Windows. It produces three things:

- a **porting brief** for engineers (an HTML report),
- the same brief for **AI coding agents** (Markdown and JSON, plus an MCP server),
- a **QNX SDP 8.0 build scaffold** tailored to what it found.

Every finding shows its evidence. For most rules that is a documented platform fact or a patch that QNX engineers actually wrote in the [qnx-ports](https://github.com/qnx-ports) GitHub org; 9 of the 39 rules are labelled as Port Radar heuristics.

```
$ portradar scan https://github.com/DaveGamble/cJSON --scaffold
cJSON: readiness 97/100 (grade A), ~0.9 h, 4 blockers, 5 findings in 4 of 101 files
  [blocker] QNX101 C89/C90 standard forced (4)
  [review ] QNX107 Tests are not installed (1)
```

Those two findings are the two build changes QNX engineers made in [qnx-ports/cJSON](https://github.com/qnx-ports/cJSON): they dropped `-std=c89` for QNX and installed the tests on the target.

## Does it work? A backtest on real QNX ports

We did not want "trust us" accuracy, so we measured it.

The method:
- For every fork in the qnx-ports org, we took the upstream commit QNX engineers started from (the GitHub three-dot compare merge base).
- We ran Port Radar on that **pristine upstream code**.
- We compared its predictions with the files QNX engineers actually changed.

| Split | Projects | Files scanned | Files flagged | ...that QNX really patched | Precision | Random-guess precision | Lift | Projects with at least one really patched file found |
|---|---|---|---|---|---|---|---|---|
| **Held-out** (patch contents never inspected while writing rules) | 25 | 6,160 | 187 | 48 | **25.7%** | 3.1% | **8.2x** | **19 / 25** |
| Dev (used to design and calibrate rules) | 17 | 3,551 | 195 | 43 | 22.1% | 3.4% | 6.6x | 13 / 17 |

What this means in plain words:
- On projects it had never seen, Port Radar asks you to look at **3% of the files**.
- **One in four** of the files it flags are files QNX engineers really had to change. That is **8x better than chance**.
- In 19 of 25 projects it found at least one file QNX really patched.

File-level recall is 25% on the held-out set. Many QNX patches are not portability fixes at all (test harness changes, feature additions, packaging), and no static tool can predict those. The full per-project results are in [`bench/results.json`](bench/results.json). To reproduce:

```
python3 bench/fetch_truth.py && python3 bench/fetch_holdout.py   # ground truth via GitHub API (needs gh)
python3 bench/fetch_src.py                                        # upstream code at each merge base
python3 bench/backtest.py                                         # prints the table above
```

The backtest also taught us something. **The single most common QNX patch is a one-word edit to a platform list:** `#if defined(__FreeBSD__) || defined(__NetBSD__)` becomes `... || defined(__QNX__)`. You can see it in libuv, dnsmasq, dhcpcd, avahi, and more. QNX's networking stack (io-sock) is FreeBSD-derived, so code silently takes the wrong branch. Rule `QNX026` finds exactly these lists.

Honesty notes:
- The held-out results were printed once during development (file names of misses only, never patch contents) before the last two rule changes.
- Per-rule numbers in the report ("QNX changed N of M files like this") come from the dev split only.

## What it checks (39 rules)

| Area | Examples |
|---|---|
| Linux-only kernel interfaces | epoll, eventfd, timerfd, signalfd, inotify, `<linux/*.h>`, raw `syscall()`, prctl, sendfile/splice/memfd, io_uring |
| libc and header gaps | sockets need `libsocket`, regex needs `libregex`, `<sys/syslimits.h>`, implicit `<sys/time.h>`/`<sys/select.h>`, glibc-only APIs, `_SC_PHYS_PAGES` returns -1, `SA_RESTART`, `POLLRDHUP`, `_SC_IOV_MAX` |
| Build system | `-std=c89` against QNX's C99 headers, configure host-OS lists without `nto-qnx*`, `CMAKE_SYSTEM_PROCESSOR` is `unknown`, CMake OS dispatch without QNX, `-fsplit-stack`, tests never installed to the target |
| Platform guards | `#if` lists of Unix platforms that omit QNX; `#if/#elif/#else #error` chains that stop the build on QNX |
| Runtime | `/proc` and `/sys` paths, small default thread stack vs. large local buffers, fork-without-exec |

The scanner understands the preprocessor:
- Code inside `#ifdef __linux__` / `HAVE_EPOLL` branches is reported as **guarded** (already compiled out on QNX), not as work.
- Code in `#ifdef __QNX__` branches is skipped.
- Linux backend files (`linux.c`, `*-linux.c`) and other-OS files (`darwin.c`, `win/`) are recognised by name.

### Real-time upgrades, not just fixes

A port that only compiles throws away the reason you chose QNX. Port Radar also flags places where a QNX-native mechanism would make the code more deterministic:
- **sleep-polling loops**: use a timer that delivers a pulse instead.
- **timerfd**: use `timer_create` + `SIGEV_PULSE`. The pulse carries the timer's priority.
- **AF_UNIX IPC**: use native `MsgSend`/`MsgReceive`, which is synchronous and priority-inheriting.
- **`CLOCK_REALTIME` sleeps**: use `CLOCK_MONOTONIC` with `TIMER_ABSTIME`.
- **process-wide `setpriority`**: use per-thread priorities, 1–255, with `SCHED_SPORADIC`.

## For AI agents

QNX's own [qnx-agent-skills](https://github.com/qnx/qnx-agent-skills) teach an agent *how* to port. Port Radar tells it *where to look first*.

The Markdown brief is meant to drop into `projects/<package>/` of that workspace. The JSON brief follows the `portradar.brief/1` schema, an ordered plan with file:line sites, fixes, and evidence.

Agents can also call Port Radar directly over MCP:

```
claude mcp add portradar -- python3 -m portradar mcp
```

It provides three tools:
- `portradar_scan` returns the brief.
- `portradar_explain` explains a rule and its evidence.
- `portradar_scaffold` writes the QNX build scaffold.

## Try it in your browser

`site/try.html` runs the unmodified Port Radar Python inside the browser via Pyodide. It pulls a public GitHub repo's C/C++ and build files directly from GitHub, and nothing goes to a server. Build the site with `python3 site/build.py` and open `site/dist/try.html`. It is also published with the GitHub Pages site.

## Codelab

[`docs/codelab.md`](docs/codelab.md) is "Predict your QNX 8.0 port before you start", a 30-minute walkthrough. It covers scanning, the classic fixes, the real-time upgrades (pulse timers instead of sleep loops), the SDP 8.0 build, and agent hand-off.

## Install and use

```
pip install .            # or run in place: python3 -m portradar ...
portradar scan <dir|git-url> [--scaffold] [--out DIR] [--fail-on blocker]
portradar rules
portradar mcp
```

Requirements:
- Python 3.10+. No third-party dependencies.
- `--fail-on` makes it a CI gate.

Outputs:
- `report.html`: the human report.
- `PORTING-BRIEF.md`: for agents and humans.
- `brief.json`: machine-readable.
- `qnx/`: the build scaffold, written with `--scaffold`.

## QNX 8.0 build scaffold

`--scaffold` writes:
- `qnx/qnx800.toolchain.cmake`: `CMAKE_SYSTEM_NAME QNX`, `qcc`/`q++` with `gcc_nto<arch>`, and `QNX_TARGET` as the sysroot.
- `qnx/build.sh`: cross-build for `aarch64le`/`x86_64`, or `native` on the QNX Developer Desktop.

Fixes the brief implies are wired in automatically: `-DCMAKE_C_STANDARD=99`, `-lsocket`, `-lregex`, and the stack size.

**Status: verified on real QNX SDP 8.0 (2026-11-12).** The generated scaffolds cross-built cJSON and libmodbus for `aarch64le` with `qcc`. Logs: [`verify/VERIFIED.md`](verify/VERIFIED.md).

## Verification status

| Claim | Status |
|---|---|
| Scanner, report, MCP server, CLI | Tested: 34 unit and end-to-end tests (`python3 -m unittest discover -s tests`) |
| Backtest numbers | Reproducible from public GitHub data with the scripts in `bench/` |
| Python 3.10 and 3.15 | Test suite passes on both |
| In-browser scanner (Pyodide) | Tested: cJSON scanned in 6 s with the same result as the CLI |
| Verification harness (`verify/`) | x86_64 Ubuntu container on Apple Silicon (colima + Rosetta) tested end to end: scan, scaffold, SDP install, cross-build |
| Scaffold builds on QNX SDP 8.0 | **Done, 2026-11-12.** cJSON and libmodbus build for `aarch64le`; build logs and ELF listings in [`verify/evidence/`](verify/evidence/). The binaries were cross-built, not executed on a QNX target |

## Testing

```
python3 -m unittest discover -s tests -v
```

## Credits and disclosure

- QNX platform facts are paraphrased from QNX's public [qnx-agent-skills](https://github.com/qnx/qnx-agent-skills) and cited per rule.
- Ground truth comes from the public [qnx-ports](https://github.com/qnx-ports) forks.
- No code from those repositories is included.
- **AI assistance:** this project was built with the help of an AI coding assistant (Anthropic's Claude), directed and reviewed by the author.

License: Apache-2.0.
