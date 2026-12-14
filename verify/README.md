# Verifying the scaffolds on real QNX SDP 8.0

These scripts turn "the scaffold follows SDP 8.0 conventions" into build logs.

1. `verify/install-sdp.sh` (one time).
   - Builds an x86_64 Ubuntu 24.04 container. On Apple Silicon it runs via colima + Rosetta; this was tested on 2026-11-10.
   - Installs QNX SDP 8.0 into a docker volume using your myQNX account. You type the password at the prompt; it is never stored.
2. `verify/build-ports.sh aarch64le` does this for each sample project (cJSON, libmodbus):
   - scans it,
   - copies the generated `qnx/` scaffold into it,
   - cross-builds it with `qcc`,
   - lists the produced ELF files.

   Logs go to `verify/logs/`.

Status (2026-11-12): **verified on real QNX SDP 8.0** (QNX Everywhere non-commercial license, `qcc` 12.2.0).
- `build-ports.sh aarch64le`: **cJSON BUILD OK** (libcjson.so.1.7.19 + test binaries) and **libmodbus BUILD OK** (unit/random/proxy test client+server).
- Every produced binary is `ELF 64-bit ARM aarch64 ... interpreter /usr/lib/ldqnx-64.so.2`, i.e. a real QNX 8.0 target binary.
- Committed copies of the logs: `verify/evidence/`. See `verify/VERIFIED.md`. New runs write to `verify/logs/`.
