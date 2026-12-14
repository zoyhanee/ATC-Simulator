#!/usr/bin/env bash
# atc.idl -> 생성 코드. 사용법: interfaces/generate.sh
#
# IDLC: Cyclone DDS idlc 경로 (기본: PATH의 idlc)
# IDLPY: cyclonedds Python 패키지의 idlc 플러그인 (_idlpy*.so). 비우면 자동으로 찾는다.
#
# 주의: Linux에서 pip cyclonedds 11.1.0 휠에 들어 있는 idlc는 동적 로더에서
# 바로 죽는다(2026-12-13 확인). Cyclone DDS 11.1.0 소스로 idlc를 빌드해서 쓴다:
#   git clone --depth 1 --branch 11.1.0 https://github.com/eclipse-cyclonedds/cyclonedds
#   cmake -S cyclonedds -B build -DENABLE_SSL=OFF -DENABLE_SECURITY=OFF -DBUILD_DDSPERF=OFF \
#         -DCMAKE_INSTALL_PREFIX=$HOME/.local/cyclonedds && cmake --build build --target install
#   export IDLC=$HOME/.local/cyclonedds/bin/idlc LD_LIBRARY_PATH=$HOME/.local/cyclonedds/lib
# C++ 코드 생성은 1단계에서 cyclonedds-cxx(idlcxx 플러그인)를 붙일 때 추가한다.

set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
IDLC="${IDLC:-idlc}"
IDLPY="${IDLPY:-$(python3 -c 'import cyclonedds, glob, os; print(glob.glob(os.path.join(os.path.dirname(cyclonedds.__file__), "_idlpy*"))[0])')}"

OUT="$HERE/generated/python"
mkdir -p "$OUT"
(cd "$OUT" && "$IDLC" -l "$IDLPY" "$HERE/atc.idl")
# idlc 부산물(매니페스트·캐시)은 저장소에 두지 않는다
find "$OUT" \( -name ".idlpy_manifest" -o -name "_atc.cache" \) -delete 2>/dev/null || true

python3 "$HERE/check_roundtrip.py" "$OUT"
