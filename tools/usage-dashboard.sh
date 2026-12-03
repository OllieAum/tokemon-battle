#!/bin/sh
# 토큰바 배틀 사용량 대시보드 (로컬). playdb 접속 정보는 tokemon-battle/.env 에서 읽는다.
# 사용: sh tools/usage-dashboard.sh [--once]
cd "$(dirname "$0")/.." || exit 1
set -a; . tokemon-battle/.env; set +a
DP=$(dirname "$(dirname "$(readlink -f "$(command -v dataplay)")")")
SP=$(ls -d "$DP"/lib/python3*/site-packages | head -1)
PYTHONPATH="$SP/playground/bundled_common/src" exec "$DP/bin/python" tools/usage_dashboard.py "$@"
