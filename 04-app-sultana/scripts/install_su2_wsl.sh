#!/usr/bin/env bash
# Run from the project root inside Ubuntu WSL. No Docker required.
set -euo pipefail
project_root="$(cd "$(dirname "$0")/.." && pwd)"
sudo apt-get update
sudo apt-get install -y g++ git python3 ninja-build libopenmpi-dev openmpi-bin
build_root="$(mktemp -d /tmp/sultana-su2-build.XXXXXX)"
git clone --depth 1 --branch v8.5.0 https://github.com/su2code/SU2.git "$build_root/source"
cd "$build_root/source"
python3 meson.py setup build --prefix="$project_root/third_party/su2/install" \
    -Dwith-mpi=enabled -Denable-cgns=false -Denable-tecio=false --buildtype=release
ninja -C build -j4 install
printf 'SU2 installed in %s/third_party/su2/install/bin\nBuild preserved in %s\n' "$project_root" "$build_root"
