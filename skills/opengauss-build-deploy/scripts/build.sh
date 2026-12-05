#!/usr/bin/env bash
# Linux, openGauss-server CMake build, in a fresh private directory.
set -euo pipefail
umask 077
usage() { echo 'Usage: bash build.sh REPOSITORY REF BINARYLIBS_OR_auto NEW_BUILD_ROOT [JOBS]'; }
[[ ${1:-} != --help ]] || { usage; exit 0; }
[[ $# -ge 4 && $# -le 5 ]] || { usage >&2; exit 2; }
[[ $(id -u) != 0 ]] || { echo 'Run as the database OS user.' >&2; exit 2; }
repo=$1; ref=$2; third=$3; root=$(realpath -m -- "$4"); jobs=${5:-8}
scripts=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ $ref != -* && -n $ref && $jobs =~ ^[1-9][0-9]*$ ]] || { echo 'Invalid ref or jobs.' >&2; exit 2; }
if [[ $third == auto ]]; then
    if [[ $ref != master && $ref != refs/heads/master && ! ( $ref =~ ^[0-9a-fA-F]{40}$ && ${OG_BINARYLIBS_SERIES:-} == master ) ]]; then
        echo 'Auto mapping is for master. For a pinned master SHA set OG_BINARYLIBS_SERIES=master; for a release pass matching binarylibs.' >&2; exit 2
    fi
else
    third=$(realpath -e -- "$third")
    [[ -d "$third/kernel/dependency" ]] || { echo 'Missing kernel/dependency in binarylibs.' >&2; exit 2; }
fi
[[ -d "$repo" ]] && repo=$(realpath -e -- "$repo")
[[ $root != *[[:space:]]* && $third != *[[:space:]]* ]] || { echo 'Choose paths without whitespace for the upstream build system.' >&2; exit 2; }
mkdir -p -- "$(dirname -- "$root")"
mkdir -m 700 -- "$root" || { echo 'Build root must be new.' >&2; exit 2; }
exec > >(tee "$root/build.log") 2>&1
git init -q "$root/src"
git -C "$root/src" fetch --depth=1 -- "$repo" "$ref"
git -C "$root/src" checkout -q --detach FETCH_HEAD
if [[ $third == auto ]]; then
    third=$(python3 "$scripts/binarylibs.py" fetch --readme "$root/src/README.md" --record "$root/binarylibs.json")
    [[ $third != *[[:space:]]* ]] || { echo 'Set OG_BINARYLIBS_CACHE to a path without whitespace.' >&2; exit 2; }
fi
export CODE_BASE="$root/src" THIRD_BIN_PATH="$third" BINARYLIBS="$third"
export DEBUG_TYPE=release BUILD_TUPLE="$(uname -m)" APPEND_FLAGS='-g3 -w -fPIC'
export PREFIX_HOME="$root/install" GAUSSHOME="$root/install"
export GCCFOLDER="${OG_GCC_DIR:-$third/buildtools/gcc10.3}"
export CC="$GCCFOLDER/gcc/bin/gcc" CXX="$GCCFOLDER/gcc/bin/g++"
[[ -x $CC && -x $CXX ]] || { echo 'Select the matching toolchain with OG_GCC_DIR.' >&2; exit 2; }
libs=()
for dir in "$GCCFOLDER"/{isl,mpc,mpfr,gmp}/lib "$third/kernel/dependency"/{kerberos,libcgroup,openssl,libcurl}/comm/lib; do
    [[ ! -d $dir ]] || libs+=("$dir")
done
export LD_LIBRARY_PATH="$(IFS=:; echo "${libs[*]}")${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
# Keep the system CMake on its own libstdc++. The bundled compiler locates its runtime.
export PATH="$GCCFOLDER/gcc/bin:$PATH"
compiler_target=$("$CC" -dumpmachine) || { echo "Compiler is not runnable on $BUILD_TUPLE; check binarylibs architecture and runtime." >&2; exit 2; }
GCC_VERSION=$("$CC" -dumpfullversion)
export GCC_VERSION
case "$BUILD_TUPLE:$compiler_target" in
    aarch64:aarch64-*|x86_64:x86_64-*) ;;
    *) echo "Compiler target does not match host $BUILD_TUPLE; select matching binarylibs." >&2; exit 2 ;;
esac
if [[ -x "$third/kernel/platform/openjdk8/$BUILD_TUPLE/jdk/bin/javac" ]]; then
    export JAVA_HOME="$third/kernel/platform/openjdk8/$BUILD_TUPLE/jdk"
elif [[ -z ${JAVA_HOME:-} ]] && command -v javac >/dev/null; then
    export JAVA_HOME="$(dirname "$(dirname "$(readlink -f "$(command -v javac)")")")"
fi
opts=(-DENABLE_MULTIPLE_NODES=OFF -DENABLE_THREAD_SAFETY=ON -DENABLE_READLINE=ON -DENABLE_MOT=ON)
if [[ -r /etc/os-release ]]; then
    . /etc/os-release
    case "${ID:-}:${VERSION_ID:-}" in openEuler:22.*|openEuler:24.*|openeuler:22.*|openeuler:24.*) opts+=(-DENABLE_OPENEULER_MAJOR=ON);; esac
fi
[[ ! -e "$third/kernel/dependency/openssl/comm/lib/libssl.so.3" ]] || opts+=(-DENABLE_OPENSSL3=ON)
git -C "$CODE_BASE" rev-parse HEAD > "$root/source-commit.txt"
cmake -S "$CODE_BASE" -B "$root/objects" "${opts[@]}" -DCMAKE_INSTALL_PREFIX="$GAUSSHOME"
cmake --build "$root/objects" --parallel "$jobs"
cmake --install "$root/objects"
for bin in gaussdb gsql gs_ctl gs_initdb; do test -x "$GAUSSHOME/bin/$bin"; done
export LD_LIBRARY_PATH="$GAUSSHOME/lib:$GCCFOLDER/gcc/lib64:$LD_LIBRARY_PATH"
"$GAUSSHOME/bin/gaussdb" --version
printf 'source=%s\narch=%s\ngcc=%s\njobs=%s\ninstall=%s\n' "$(cat "$root/source-commit.txt")" "$BUILD_TUPLE" "$GCC_VERSION" "$jobs" "$GAUSSHOME" > "$root/build-info.txt"
sha256sum "$GAUSSHOME/bin/"{gaussdb,gsql,gs_ctl,gs_initdb} > "$root/binaries.sha256"
cat "$root/build-info.txt"
