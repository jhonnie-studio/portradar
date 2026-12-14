#!/bin/sh
# Prove the generated scaffolds build for QNX 8.0: scan -> scaffold -> cross-build -> check the ELF.
# Usage: verify/build-ports.sh [aarch64le|x86_64]   (after install-sdp.sh). Logs land in verify/logs/.
set -eu
if [ "$(uname)" = "Darwin" ]; then   # Apple Silicon: x86_64 Linux via colima + Rosetta
  colima status --profile qnx >/dev/null 2>&1 || colima start --profile qnx --arch aarch64 --vm-type vz --vz-rosetta --cpu 4 --memory 6 --disk 40
  export DOCKER_CONTEXT=colima-qnx
fi
ARCH="${1:-aarch64le}"
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(dirname "$HERE")
mkdir -p "$HERE/logs"
docker run --rm --platform linux/amd64 -v qnx800:/root/qnx800 -v qnxhome:/root/.qnx -v "$ROOT":/portradar -v "$HERE/logs":/logs portradar-qnx bash -c "
  set -e; . /root/qnx800/qnxsdp-env.sh; cd /work
  for repo in DaveGamble/cJSON stephane/libmodbus; do
    name=\${repo#*/}; git clone -q --depth 1 https://github.com/\$repo \$name
    PYTHONPATH=/portradar python3 -m portradar scan \$name --scaffold --out /logs/\$name-brief 2>&1 | tee /logs/\$name-scan.txt || true
    cp -r /logs/\$name-brief/qnx \$name/qnx
    (cd \$name && sh qnx/build.sh $ARCH) > /logs/\$name-build-$ARCH.log 2>&1 && echo \"\$name: BUILD OK\" || echo \"\$name: BUILD FAILED (see logs)\"
    find \$name -type f \\( -name '*.so*' -o -name '*.a' -o -perm -u+x \\) -newer /logs/\$name-scan.txt 2>/dev/null \
      | xargs file 2>/dev/null | grep -i 'ELF' | head -5 | tee -a /logs/\$name-build-$ARCH.log
  done" 2>&1 | tee "$HERE/logs/summary-$ARCH.txt"
