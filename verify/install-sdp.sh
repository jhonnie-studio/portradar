#!/bin/sh
# One-time: install QNX SDP 8.0 into the docker volume "qnx800" using YOUR myQNX account.
# Prereqs (Naif): QNX Everywhere license deployed, and the QNX Software Center Linux installer
# (qnx-setup-*-linux.run) downloaded from myQNX into ~/Downloads.
# The password is typed by you at the prompt; it is never stored in a file.
set -eu
if [ "$(uname)" = "Darwin" ]; then   # Apple Silicon: x86_64 Linux via colima + Rosetta
  colima status --profile qnx >/dev/null 2>&1 || colima start --profile qnx --arch aarch64 --vm-type vz --vz-rosetta --cpu 4 --memory 6 --disk 40
  export DOCKER_CONTEXT=colima-qnx
fi
HERE=$(cd "$(dirname "$0")" && pwd)
RUN=$(ls ~/Downloads/qnx-setup-*-linux.run | tail -1)
docker build --platform linux/amd64 -t portradar-qnx "$HERE"
printf "myQNX email: "; read -r QUSER
stty -echo; printf "myQNX password: "; read -r QPASS; stty echo; echo
# License key: shown in myQNX License Manager; kept outside the repo in ~/.qnx-license-key
QKEY=$(cat ~/.qnx-license-key 2>/dev/null || true)
[ -n "$QKEY" ] || { printf "QNX license key (XXXX-XXXX-XXXX-XXXX-XXXX): "; read -r QKEY; }
docker run --rm -it --platform linux/amd64 -e QUSER="$QUSER" -e QPASS="$QPASS" -e QKEY="$QKEY" \
  -v qnx800:/root/qnx800 -v qnxqsc:/root/qnx -v qnxhome:/root/.qnx -v "$RUN":/tmp/qsc.run:ro portradar-qnx bash -c '
  cp /tmp/qsc.run /root/qsc.run && chmod +x /root/qsc.run && [ -x /root/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt ] || /root/qsc.run --nox11 --quiet -- --target /root/qnx --agree --disable-auto-start --force
  C=/root/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt
  $C -myqnx.user "$QUSER" -myqnx.password "$QPASS" -syncLicenseKeys
  [ -z "$QKEY" ] || $C -myqnx.user "$QUSER" -myqnx.password "$QPASS" -addLicenseKey "$QKEY"
  $C -myqnx.user "$QUSER" -myqnx.password "$QPASS" -activateAll
  $C -listLicenseKeys
  /root/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt -myqnx.user "$QUSER" -myqnx.password "$QPASS" \
     -mirrorBaseline qnx800 -installBaseline com.qnx.qnx800 -destination /root/qnx800
  . /root/qnx800/qnxsdp-env.sh && qcc -V 2>&1 | head -5'
