# Codelab: Predict your QNX 8.0 port before you start

**Duration:** about 30 minutes.
**You will learn:**
- how to find where a Linux C/C++ project will break on QNX 8.0 before compiling anything,
- how to read the evidence behind each finding,
- how to fix the most common QNX porting problems,
- how to generate a QNX SDP 8.0 build scaffold,
- how to hand the plan to an AI coding agent.

**You need:**
- Python 3.10+ and git on any host (macOS, Linux, or Windows).
- For the final build step only: QNX SDP 8.0 from a free [QNX Everywhere](https://www.qnx.com/getqnx) license, or the QNX Developer Desktop.

---

## 1. Install Port Radar (2 min)

```
git clone https://github.com/jhonnie-studio/portradar && cd portradar
pip install .          # zero dependencies; or use: python3 -m portradar ...
portradar rules        # 39 rules: QNX001...QNX108 and RT001...RT004
```

## 2. Scan a real project (3 min)

We'll use **libmodbus**, a Modbus library used throughout industrial automation. That makes it a natural QNX candidate, and it is not in qnx-ports yet.

```
portradar scan https://github.com/stephane/libmodbus --scaffold --out libmodbus-brief
```

You get a one-line verdict, then three files:
- `report.html`: open it in a browser.
- `PORTING-BRIEF.md`: the same plan as Markdown, for people and agents.
- `brief.json`: machine-readable (`portradar.brief/1`).

## 3. Read the report like a porter (5 min)

Open `libmodbus-brief/report.html`. For each step in the plan:

- **Severity.** `blocker` stops the build. `link` breaks the link step. `review` means look at it.
- **Fix.** The concrete change to make.
- **Evidence.** Either a QNX platform fact or the real qnx-ports patch where QNX engineers fixed the same thing.
- **Backtest.** How often this rule's findings matched real QNX patches in 17 calibration ports. Trust high numbers more.

The report also lists what it did **not** count. Code inside `#ifdef __linux__`, behind `HAVE_*` feature macros, or in Linux-only backend files (`linux.c`) is already compiled out on QNX, so it is shown as *guarded*.

## 4. Fix the classics (10 min)

These are the patterns Port Radar finds most often. Each comes with the QNX-idiomatic fix.

**Sockets live in libsocket (QNX105).**
```cmake
if(QNX)
  target_link_libraries(modbus PRIVATE socket)
endif()
```
For autotools, pass `LIBS="-lsocket"` to configure. The generated `qnx/build.sh` already does this.

**Platform lists that forget QNX (QNX026).** This is the most common QNX patch of all. QNX's io-sock networking stack is FreeBSD-derived, so BSD branches often fit:
```c
-#if defined(__FreeBSD__) || defined(__NetBSD__)
+#if defined(__FreeBSD__) || defined(__NetBSD__) || defined(__QNX__)
```

**C89 against QNX headers (QNX101).** QNX 8.0 headers use C99 `inline`. Raise the standard for QNX only:
```cmake
if(QNX)
  list(REMOVE_ITEM custom_compiler_flags -std=c89)
endif()
```

**Linux-only notification APIs (QNX001–QNX005).**
- `epoll`: use `poll()`, or `ionotify()` for the full readiness model.
- `timerfd`: use a QNX timer with `SIGEV_PULSE`.
- `eventfd`: use a small shim.
- `inotify`: use the resource manager.

Gate every QNX path with `#if defined(__QNX__)` so other platforms stay unchanged.

## 5. Take the real-time upgrades (5 min)

A port that only compiles throws away determinism. Look at the **Real-time upgrade opportunities** section:

- **Sleep-polling loop (RT001).** Replace `while (run) { work(); usleep(1000); }` with a periodic timer that delivers a pulse:
  ```c
  struct sigevent ev; int chid = ChannelCreate(0);
  int coid = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0);
  SIGEV_PULSE_INIT(&ev, coid, SIGEV_PULSE_PRIO_INHERIT, _PULSE_CODE_MINAVAIL, 0);
  timer_t t; timer_create(CLOCK_MONOTONIC, &ev, &t);
  struct itimerspec its = {{0, 1000000}, {0, 1000000}};   /* 1 ms period */
  timer_settime(t, 0, &its, NULL);
  for (;;) { struct _pulse p; MsgReceivePulse(chid, &p, sizeof p, NULL); work(); }
  ```
  Wakeups are now driven by the kernel timer at a known priority, not by how long `work()` took.
- **AF_UNIX IPC (RT002).** If the IPC is central, QNX native message passing (`MsgSend`/`MsgReceive`/`MsgReply`) is synchronous and priority-inheriting.

## 6. Build it for QNX 8.0 (5 min)

`--scaffold` wrote `qnx/qnx800.toolchain.cmake` and `qnx/build.sh`, with the fixes from the brief wired in.

```
cp -r libmodbus-brief/qnx libmodbus/qnx
source ~/qnx800/qnxsdp-env.sh          # from your QNX Everywhere SDP install
libmodbus/qnx/build.sh aarch64le       # or x86_64; or 'native' on the QNX Developer Desktop
file libmodbus/src/.libs/libmodbus.so* # should report an ELF for the QNX target
```

On an Apple Silicon Mac, `verify/install-sdp.sh` and `verify/build-ports.sh` run the SDP in an x86_64 Linux container.

## 7. Hand the plan to an AI agent (optional)

```
claude mcp add portradar -- python3 -m portradar mcp
```

Then ask your agent: *"Call portradar_scan on ./libmodbus, then fix the plan in order, gating QNX changes on `__QNX__`."*

The Markdown brief also drops straight into `projects/<package>/` of QNX's [qnx-agent-skills](https://github.com/qnx/qnx-agent-skills) workspace, so the agent's port starts with a map.

## Recap
- `portradar scan <dir|url>` shows where a project breaks on QNX 8.0, with evidence and an effort estimate.
- The usual suspects are libsocket, platform lists, C89 flags, and Linux-only fd notification APIs.
- The real-time section turns a port into a better QNX citizen: use pulses and timers instead of sleeps, and message passing instead of sockets.
- `--scaffold` plus `qnx/build.sh` gives you a QNX SDP 8.0 build with the fixes already applied.

> Status note: the analysis steps (1–5, 7) were tested end to end. The scaffold build in step 6 was run on QNX SDP 8.0 for `aarch64le` on 2026-11-12 with cJSON and libmodbus; see `verify/VERIFIED.md`.
