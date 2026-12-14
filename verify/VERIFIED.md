# Verified on QNX SDP 8.0

| | |
|---|---|
| Date | 2026-11-12 |
| QNX version | QNX SDP 8.0 (QNX Everywhere, non-commercial) |
| Toolchain | `qcc`, `gcc_ntoaarch64le` |
| Target | `aarch64le` (cross-build) |
| Host | x86_64 Ubuntu 24.04 container on an Apple Silicon Mac |
| Command | `verify/build-ports.sh aarch64le` |

Port Radar scanned each project, wrote a `qnx/` scaffold, and that scaffold built the project.

| Project | Result | Scan | Scaffold | Build log |
|---|---|---|---|---|
| [cJSON](https://github.com/DaveGamble/cJSON) | BUILD OK | [scan](evidence/cJSON-scan.txt) | [scaffold](evidence/cJSON-scaffold/) | [log](evidence/cJSON-build-aarch64le.log) |
| [libmodbus](https://github.com/stephane/libmodbus) | BUILD OK | [scan](evidence/libmodbus-scan.txt) | [scaffold](evidence/libmodbus-scaffold/) | [log](evidence/libmodbus-build-aarch64le.log) |

The target binaries are `ELF 64-bit ARM aarch64` with the QNX loader `/usr/lib/ldqnx-64.so.2`. The full listing is in [summary-aarch64le.txt](evidence/summary-aarch64le.txt).

**Not covered:** the binaries were not run on a QNX target or in QEMU. This run proves the build, not runtime behaviour.
