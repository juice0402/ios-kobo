#!/bin/bash
# 一時の調べ物（マージしない）：むかいの席が審査で「起動のあと落ちた」→ Xcode・端末ごとに起動を確かめる
set -uo pipefail
APP="$1"
echo "== Xcode"; ls -d /Applications/Xcode*.app
XS=$(ls -d /Applications/Xcode_26*.app | grep -v -i -E 'beta|candidate' | sort -V | tail -1)
X27=$(ls -d /Applications/Xcode_27*.app 2>/dev/null | sort -V | tail -1)
[ -n "$X27" ] && XS="$X27 $XS"
n=0
for X in $XS; do
  sudo xcode-select -s "$X"; echo "==== $(xcodebuild -version | head -1)"
  xcrun simctl list runtimes | grep -i ios
  for KIND in ipad iphone; do
    n=$((n+1)); echo "==== $X / $KIND"
    SMOKE_KIND=$KIND SMOKE_CONFIG=Release SMOKE_DD="build/dd$n" SMOKE_WAIT=45 SMOKE_CRASH_BYTES=14000 bash scripts/smoke.sh "$APP" || echo "::warning::$X / $KIND で失敗"
  done
done
exit 0
