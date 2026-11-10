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

Status (2026-11-10):
- The container, the clone, the scan and the scaffold generation steps were run successfully.
- The SDP install and the cross-build are **not yet run**, because they need a QNX Everywhere license.
