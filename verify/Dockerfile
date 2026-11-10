# x86_64 Ubuntu host for QNX SDP 8.0 (runs on Apple Silicon via colima + Rosetta, or natively on Linux).
FROM --platform=linux/amd64 ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      ca-certificates git cmake make autoconf automake libtool pkg-config python3 file bzip2 unzip libgtk-3-0 libxtst6 && rm -rf /var/lib/apt/lists/*
WORKDIR /work
