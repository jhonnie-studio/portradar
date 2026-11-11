"""Rule catalogue.

Every rule carries its evidence: either a documented QNX platform fact, a patch QNX
engineers actually wrote in the qnx-ports GitHub org, or an explicit "heuristic" label.
Nothing here is presented as verified on a QNX target unless the source says so.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FACTS = "https://github.com/qnx/qnx-agent-skills/blob/main/skills/qnx-platform-facts/SKILL.md"
PORTS = "https://github.com/qnx-ports/{repo}"
OSS_DASH = "https://oss.qnx.com/"


def ports(repo: str) -> str:
    return PORTS.format(repo=repo)


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    category: str          # syscall | header | libc | build | platform-guard | packaging | realtime
    severity: str          # blocker | review | link | info | opportunity
    effort_min: int        # rough engineer-minutes to fix the first occurrence in a file
    message: str
    fix: str
    source: str            # URL or short provenance
    confidence: str        # high | medium | low
    patterns: tuple = ()   # regexes applied to comment/string-stripped code
    string_patterns: tuple = ()  # regexes applied to code with string literals kept
    scope: str = "source"  # source | build
    native_upgrade: str = ""  # real-time / QNX-native improvement, if any
    tags: tuple = field(default_factory=tuple)


def _w(*names: str) -> str:
    return r"\b(?:" + "|".join(names) + r")\s*\("


SOURCE_RULES: list[Rule] = [
    Rule("QNX001", "epoll is Linux-only", "syscall", "blocker", 240,
         "epoll has no drop-in equivalent on QNX 8.0; readiness state must be tracked another way.",
         "Use poll()/select() for simple loops, ionotify() with the resource-manager event model for the full readiness model, "
         "or link the qnx-ports epoll compatibility library.",
         FACTS + " ; " + ports("epoll"), "high",
         patterns=(r"#\s*include\s*<sys/epoll\.h>", _w("epoll_create1?", "epoll_ctl", "epoll_p?wait2?"))),
    Rule("QNX002", "eventfd is Linux-only", "syscall", "blocker", 60,
         "QNX has no eventfd; the 64-bit counter semantics need a shim.",
         "Add a small eventfd shim (pipe + counter) gated on __QNX__, or signal with a QNX pulse.",
         FACTS, "high",
         patterns=(r"#\s*include\s*<sys/eventfd\.h>", _w("eventfd"))),
    Rule("QNX003", "timerfd is Linux-only", "syscall", "blocker", 90,
         "QNX has no timerfd. A timer cannot be read as a file descriptor.",
         "Map to timer_create()/TimerCreate() with SIGEV_PULSE and receive the pulse, or shim it for minimal change.",
         FACTS, "high",
         patterns=(r"#\s*include\s*<sys/timerfd\.h>", _w("timerfd_create", "timerfd_settime", "timerfd_gettime")),
         native_upgrade="A QNX timer that delivers a pulse to a channel gives deterministic, priority-aware wakeups "
                        "(the pulse carries the timer's priority) instead of an fd that a poll loop drains later."),
    Rule("QNX004", "signalfd is Linux-only", "syscall", "blocker", 90,
         "QNX has no signalfd.",
         "Use a dedicated thread with sigwaitinfo(), or deliver the event as a pulse (SIGEV_PULSE).",
         FACTS, "high",
         patterns=(r"#\s*include\s*<sys/signalfd\.h>", _w("signalfd"))),
    Rule("QNX005", "inotify is Linux-only", "syscall", "blocker", 240,
         "inotify does not exist on QNX; file-change notification goes through the resource manager.",
         "Use devctl()/ionotify() against the filesystem resource manager, or fall back to periodic stat() polling.",
         FACTS, "high",
         patterns=(r"#\s*include\s*<sys/inotify\.h>", _w("inotify_init1?", "inotify_add_watch", "inotify_rm_watch"))),
    Rule("QNX006", "Linux kernel header", "header", "blocker", 60,
         "<linux/...> headers are Linux kernel UAPI headers and are absent on QNX.",
         "If this file is a Linux-only tool or backend, exclude it from the QNX build. Otherwise gate the include and the "
         "code using it on __linux__ and provide a QNX path (io-sock, devctl, resource manager).",
         "QNX is a microkernel; Linux UAPI headers do not exist (Port Radar heuristic).", "high",
         patterns=(r"#\s*include\s*<linux/[\w/]+\.h>",)),
    Rule("QNX007", "prctl() is Linux-only", "syscall", "blocker", 20,
         "prctl() and <sys/prctl.h> are Linux-specific.",
         "Thread names: pthread_setname_np(). Other prctl options: drop or gate on __linux__.",
         "Port Radar heuristic (verify on SDP)", "medium",
         patterns=(r"#\s*include\s*<sys/prctl\.h>", _w("prctl"))),
    Rule("QNX008", "sysinfo()/get_nprocs() are glibc/Linux", "libc", "blocker", 20,
         "<sys/sysinfo.h>, sysinfo() and get_nprocs() come from Linux/glibc.",
         "CPU count: sysconf(_SC_NPROCESSORS_ONLN) or _syspage_ptr->num_cpu. Memory: see QNX010.",
         "Port Radar heuristic (verify on SDP)", "medium",
         patterns=(r"#\s*include\s*<sys/sysinfo\.h>", _w("sysinfo", "get_nprocs(?:_conf)?", "get_phys_pages"))),
    Rule("QNX009", "Linux /proc or /sys path", "platform", "review", 60,
         "QNX's /proc is a different interface (per-process 'as' files, devctl) and there is no /sys.",
         "Replace with the QNX source of the same data: devctl() on /proc/<pid>/as, sysconf(), the system page, or pidin output.",
         "QNX /proc layout differs; libuv's QNX backend reads system info differently (" + ports("libuv") + ")", "high",
         string_patterns=(r"\"/proc/(?:self|meminfo|cpuinfo|stat|loadavg|uptime|net/|sys/|mounts|%d|%u|%ld|\")",
                          r"\"/sys/(?:class|devices|fs|kernel|bus|block)")),
    Rule("QNX010", "sysconf(_SC_PHYS_PAGES) returns -1", "libc", "review", 30,
         "On QNX 8.0 sysconf(_SC_PHYS_PAGES) returns -1, so memory-size logic silently breaks.",
         "Add a QNX path: read /proc/vm/stats or ask the memory manager (MEMMGR_COID, _MEM_INFO).",
         FACTS, "high", patterns=(r"\b_SC_PHYS_PAGES\b",)),
    Rule("QNX011", "Linux CPU-affinity API", "realtime", "blocker", 45,
         "sched_setaffinity()/pthread_setaffinity_np()/cpu_set_t are GNU extensions.",
         "Use ThreadCtl(_NTO_TCTL_RUNMASK_GET_AND_SET_INHERIT, ...) with a runmask.",
         "Port Radar heuristic (verify on SDP)", "medium",
         patterns=(_w("sched_setaffinity", "sched_getaffinity", "pthread_setaffinity_np", "pthread_getaffinity_np"),
                   r"\bcpu_set_t\b"),
         native_upgrade="QNX runmasks pin threads per core and can be inherited by child threads, which is how you "
                        "isolate a control loop from best-effort work."),
    Rule("QNX012", "Linux-only clock id", "realtime", "review", 15,
         "CLOCK_MONOTONIC_RAW, CLOCK_BOOTTIME and the *_COARSE clocks are Linux extensions.",
         "Use CLOCK_MONOTONIC (or ClockCycles() for cycle-accurate timing).",
         "Port Radar heuristic (verify on SDP)", "medium",
         patterns=(r"\bCLOCK_(?:MONOTONIC_RAW|BOOTTIME|REALTIME_COARSE|MONOTONIC_COARSE|TAI)\b",)),
    Rule("QNX013", "Raw Linux syscall", "syscall", "blocker", 30,
         "syscall(SYS_...) and __NR_* numbers are Linux kernel ABI.",
         "Call the POSIX/QNX library function instead (e.g. gettid() -> pthread_self()/gettid on QNX).",
         "QNX kernel calls are not Linux syscall numbers (Port Radar heuristic)", "high",
         patterns=(r"#\s*include\s*<sys/syscall\.h>", r"\bsyscall\s*\(\s*(?:SYS_|__NR_)", r"\b__NR_\w+")),
    Rule("QNX014", "Linux-only I/O API", "syscall", "blocker", 60,
         "sendfile(), splice(), memfd_create(), io_uring and similar are Linux kernel features.",
         "sendfile/splice: read()/write() loop. memfd_create: shm_open(SHM_ANON, ...). io_uring: event loop on poll().",
         "Port Radar heuristic (verify on SDP)", "medium",
         patterns=(r"#\s*include\s*<(?:sys/sendfile\.h|liburing\.h)>", _w("sendfile64?", "splice", "vmsplice", "memfd_create", r"io_uring_\w+"))),
    Rule("QNX015", "POLLRDHUP is Linux-only", "syscall", "review", 15,
         "POLLRDHUP is not available on QNX; QNX engineers define it to 0 in libuv.",
         "Guard it: #ifndef POLLRDHUP / #define POLLRDHUP 0, and detect peer shutdown via read() == 0.",
         ports("libuv") + " (src/unix/internal.h)", "high", patterns=(r"\bPOLLRDHUP\b",)),
    Rule("QNX016", "SA_RESTART may be undefined", "libc", "review", 10,
         "QNX engineers had to add '#ifndef SA_RESTART / #define SA_RESTART 0' when porting avahi.",
         "Wrap the flag: #ifndef SA_RESTART #define SA_RESTART 0 #endif, and make sure the code retries on EINTR.",
         ports("avahi") + " (avahi-daemon/main.c)", "medium", patterns=(r"\bSA_RESTART\b",)),
    Rule("QNX017", "_SC_IOV_MAX handling differs", "libc", "review", 10,
         "QNX engineers excluded the _SC_IOV_MAX path for QNX in libuv.",
         "Add && !defined(__QNX__) to the _SC_IOV_MAX branch and use IOV_MAX.",
         ports("libuv") + " (src/unix/core.c)", "medium", patterns=(r"\b_SC_IOV_MAX\b",)),
    Rule("QNX018", "<sys/syslimits.h> for PATH_MAX", "header", "blocker", 5,
         "On QNX PATH_MAX lives in <limits.h>, not <sys/syslimits.h>.",
         "Include <limits.h> instead (gate on __QNX__ if upstreaming).",
         FACTS, "high", patterns=(r"#\s*include\s*<sys/syslimits\.h>",)),
    Rule("QNX019", "glibc-specific code path", "libc", "review", 15,
         "QNX's C library is not glibc; glibc-only APIs and __GLIBC__-gated paths will not be taken.",
         "Check the non-glibc branch is complete for QNX; replace gnu_get_libc_version()/mallinfo()/backtrace().",
         "Port Radar heuristic", "medium",
         patterns=(_w("gnu_get_libc_version", "mallinfo2?", "malloc_trim", "backtrace", "backtrace_symbols(?:_fd)?"),
                   r"#\s*include\s*<(?:execinfo\.h|gnu/libc-version\.h)>")),
    Rule("QNX020", "Linux <endian.h>/<byteswap.h>", "header", "review", 20,
         "QNX engineers added a QNX branch using <net/netbyte.h> to iperf3's portable_endian.h.",
         "On QNX use <net/netbyte.h> (or <gulliver.h> ENDIAN_* macros) for byte-order helpers.",
         ports("iperf3") + " (src/portable_endian.h)", "medium",
         patterns=(r"#\s*include\s*<(?:endian\.h|byteswap\.h)>", _w("bswap_16", "bswap_32", "bswap_64"))),
    Rule("QNX021", "Process-wide priority (setpriority)", "realtime", "review", 20,
         "QNX priority is per-thread, not per-process; libuv returns ENOSYS for it on QNX.",
         "Use pthread_setschedparam() per thread, with QNX priorities (1-255) and SCHED_FIFO/RR/SPORADIC.",
         ports("libuv") + " (src/unix/core.c: 'QNX priority is not process-based')", "high",
         patterns=(_w("setpriority", "getpriority"),),
         native_upgrade="Per-thread priorities plus priority inheritance on QNX mutexes let you give the control "
                        "thread a guaranteed slot instead of 'nice' hints."),
    Rule("QNX022", "recvmmsg/sendmmsg batching", "syscall", "review", 20,
         "QNX engineers routed QNX around the recvmmsg/MSG_WAITFORONE path in libuv's UDP code.",
         "Fall back to a recvmsg()/sendmsg() loop on QNX.",
         ports("libuv") + " (src/unix/udp.c)", "medium",
         patterns=(_w("recvmmsg", "sendmmsg"), r"\bMSG_WAITFORONE\b")),
    Rule("QNX023", "fork() usage", "platform", "info", 60,
         "QNX supports fork(), but spawn is preferred and fork-heavy code can misbehave (a fork-safety deadlock was fixed with posix_spawn in a QNX port).",
         "If the child immediately execs, switch to posix_spawn(); if it relies on copy-on-write state, review carefully.",
         FACTS, "medium", patterns=(_w("fork"),)),
    Rule("QNX024", "Large stack buffer", "platform", "review", 15,
         "QNX's default thread stack is much smaller than Linux's 8 MB; big local arrays and VLAs segfault.",
         "Link with an explicit stack size (qcc -N8M) or move the buffer to the heap.",
         FACTS, "medium"),  # matched procedurally
    Rule("QNX025", "Missing implicit include", "header", "review", 5,
         "This file uses {sym} but never includes <{hdr}> (directly or via project headers). glibc pulls it in "
         "transitively; QNX headers do not. QNX engineers added exactly these includes in libssh2, iperf3 and unbound.",
         "Add #include <{hdr}> (gated on __QNX__ if you want a minimal upstream diff).",
         ports("libssh2") + " ; " + ports("iperf3"), "medium"),  # matched procedurally
    Rule("QNX026", "Platform list without QNX", "platform-guard", "review", 10,
         "This conditional enumerates other Unix platforms ({oses}) but not QNX, so QNX silently takes the other branch. "
         "Adding '|| defined(__QNX__)' to lists like this is the single most common change in qnx-ports patches.",
         "Decide which branch QNX needs (its networking stack, io-sock, is FreeBSD-derived, so BSD branches often fit) "
         "and add defined(__QNX__) to that condition.",
         ports("libuv") + " ; " + ports("dnsmasq") + " ; " + ports("dhcpcd"), "medium"),  # procedural
    Rule("QNX027", "#error reached on QNX", "platform-guard", "blocker", 45,
         "This #if/#elif chain names {oses} but not QNX and ends in #error, so the build stops on QNX.",
         "Add a QNX branch (often the BSD or generic POSIX branch is right) before the #else.",
         "Port Radar heuristic", "high"),  # procedural
]

BUILD_RULES: list[Rule] = [
    Rule("QNX101", "C89/C90 standard forced", "build", "blocker", 10,
         "QNX 8.0 system headers use C99 'inline'; any translation unit compiled at -std=c89/c90 fails in <stdlib.h>.",
         "Raise to C99 (e.g. -DCMAKE_C_STANDARD=99) or gate the flag: if(QNX) list(REMOVE_ITEM ... -std=c89).",
         FACTS + " ; " + ports("cJSON"), "high", scope="build",
         patterns=(r"-std=(?:c89|c90|gnu89|gnu90|iso9899:1990)\b", r"(?<![\w-])-ansi\b", r"C_STANDARD\s+\"?(?:90|89)\"?")),
    Rule("QNX102", "Host-OS list without QNX", "build", "review", 15,
         "This configure case lists host operating systems but not QNX (nto-qnx*), so QNX hits the default branch. "
         "QNX engineers patched exactly this in dhcpcd's configure and lldpd's m4/os.m4.",
         "Add '*qnx*' / 'nto-qnx*' to the matching branch.",
         ports("dhcpcd") + " ; " + ports("lldpd"), "medium", scope="build"),  # procedural
    Rule("QNX103", "CMAKE_SYSTEM_PROCESSOR is 'unknown' on QNX", "build", "review", 15,
         "In the self-hosted QNX CMake toolchain all CMake processor variables come back empty/unknown.",
         "Use `uname -m` (returns x86pc on x86_64 QEMU) or set the arch explicitly for QNX.",
         FACTS, "high", scope="build", patterns=(r"\bCMAKE_(?:HOST_)?SYSTEM_PROCESSOR\b",)),
    Rule("QNX104", "-fsplit-stack unsupported", "build", "blocker", 10,
         "Split stacks are not supported by the QNX toolchain.",
         "Remove -fsplit-stack and size the stack explicitly.",
         FACTS, "high", scope="build", patterns=(r"-fsplit-stack\b",)),
    Rule("QNX105", "Sockets need libsocket", "build", "link", 5,
         "On QNX the BSD socket API lives in libsocket, not libc. Without -lsocket the link fails with undefined socket symbols.",
         "Link socket explicitly for QNX (CMake: if(QNX) target_link_libraries(<tgt> socket)). Autotools projects with "
         "AC_SEARCH_LIBS(socket, ...) usually find it on their own.",
         FACTS, "high", scope="build"),  # procedural
    Rule("QNX106", "regex needs libregex", "build", "link", 5,
         "On QNX regcomp()/regexec() live in libregex.",
         "Link regex explicitly for QNX (-lregex).",
         FACTS, "high", scope="build"),  # procedural
    Rule("QNX107", "Tests are not installed", "packaging", "review", 20,
         "QNX ports run the test suite on the target, so tests must be installed. QNX engineers added "
         "install() rules for tests in cJSON, jansson and libuv.",
         "Add if(QNX) install(TARGETS <tests> DESTINATION bin/<pkg>_tests) plus test data.",
         ports("cJSON") + " ; " + ports("jansson") + " ; " + ports("libuv"), "medium", scope="build"),  # procedural
    Rule("QNX108", "Platform dispatch in CMake without QNX", "build", "review", 15,
         "CMake branches on the OS ({oses}) but never mentions QNX.",
         "Add an if(QNX) / CMAKE_SYSTEM_NAME STREQUAL \"QNX\" branch where needed (CMAKE_SYSTEM_NAME is 'QNX').",
         FACTS, "medium", scope="build"),  # procedural
]

OPPORTUNITY_RULES: list[Rule] = [
    Rule("RT001", "Sleep-polling loop", "realtime", "opportunity", 0,
         "A loop sleeps to wait for time to pass. On a real-time OS this is jitter you pay for.",
         "Arm a periodic QNX timer that delivers a pulse (timer_create + SIGEV_PULSE) and block in MsgReceivePulse(): "
         "wakeups become deterministic and run at the timer's priority.",
         "QNX timers and pulses (QNX Neutrino programmer's guide)", "medium"),  # procedural
    Rule("RT002", "Unix-domain socket IPC", "realtime", "opportunity", 0,
         "Local IPC goes through AF_UNIX sockets.",
         "If this IPC is central, QNX native message passing (MsgSend/MsgReceive/MsgReply) is synchronous, zero-copy "
         "and priority-inheriting: the server runs at the client's priority.",
         FACTS, "medium", patterns=(r"\bAF_(?:UNIX|LOCAL)\b",)),
    Rule("RT003", "Wall-clock relative sleep", "realtime", "opportunity", 0,
         "clock_nanosleep() on CLOCK_REALTIME is affected by clock steps (NTP, manual set).",
         "Use CLOCK_MONOTONIC with TIMER_ABSTIME for drift-free periodic loops.",
         "POSIX real-time timers", "high", patterns=(r"clock_nanosleep\s*\(\s*CLOCK_REALTIME",)),
    Rule("RT004", "Explicit scheduling policy", "realtime", "opportunity", 0,
         "The code sets a scheduling policy/priority.",
         "On QNX, priorities range 1-255 and SCHED_SPORADIC gives a budgeted real-time thread; check the mapping.",
         "QNX scheduling (SCHED_FIFO/RR/SPORADIC)", "medium",
         patterns=(_w("pthread_setschedparam", "sched_setscheduler"),)),
]

ALL_RULES = {r.id: r for r in SOURCE_RULES + BUILD_RULES + OPPORTUNITY_RULES}

# --- vocabulary for preprocessor analysis -------------------------------------------------
QNX_MACROS = {"__QNX__", "__QNXNTO__", "__nto__", "QNX", "__QNX", "_NTO_VERSION", "QNX_IOPKT", "__QNXNTO"}
LINUX_MACROS = {"__linux__", "__linux", "linux", "__gnu_linux__", "__ANDROID__", "__GLIBC__", "__USE_GNU",
                "__FreeBSD_kernel__"}
OTHER_UNIX = {"__FreeBSD__", "__NetBSD__", "__OpenBSD__", "__DragonFly__", "__APPLE__", "__MACH__", "__sun",
              "__sun__", "sun", "__SVR4", "__svr4__", "_AIX", "__hpux", "__HAIKU__", "__MVS__", "__CYGWIN__",
              "__MSYS__", "__PASE__", "__GNU__", "BSD", "__bsdi__", "__illumos__", "__OS400__", "__EMSCRIPTEN__",
              "__minix", "__osf__", "__sgi"}
BSD_MACROS = {"__FreeBSD__", "__NetBSD__", "__OpenBSD__", "__DragonFly__", "BSD", "__bsdi__"}

SOURCE_EXT = {".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx", ".inl", ".c++", ".h++", ".ipp"}
BUILD_NAMES = {"CMakeLists.txt", "configure.ac", "configure.in", "configure", "Makefile", "Makefile.am",
               "GNUmakefile", "meson.build", "meson_options.txt"}
BUILD_EXT = {".cmake", ".m4", ".mk", ".mak"}

SOCKET_API = re.compile(r"\b(?:socket|connect|bind|listen|accept|getaddrinfo|gethostbyname|setsockopt|recvfrom|sendto)\s*\(")
REGEX_API = re.compile(r"\b(?:regcomp|regexec)\s*\(")
