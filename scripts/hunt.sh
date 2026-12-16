#!/bin/bash
# 一時の調べ物（マージしない）：むかいの席が審査で「起動のあと落ちた」→ iOS 27 のシミュレーターで起動・裏へ・もどるをくり返す
set -uo pipefail
APP="$1"
. "build/$APP/app.env"
limit() { local s="$1"; shift; perl -e 'alarm shift; exec @ARGV' "$s" "$@"; }
xcodebuild -version | head -1
xcrun simctl list runtimes | grep -i ios
limit 1500 xcodebuild build -project "build/$APP/project/App.xcodeproj" -scheme App -configuration Release \
  -destination 'generic/platform=iOS Simulator' -derivedDataPath build/dd CODE_SIGNING_ALLOWED=NO -quiet || { echo "::error::組み立て失敗"; exit 1; }
APP_PATH=$(ls -d build/dd/Build/Products/Release-iphonesimulator/*.app | head -1)
echo "組み立て: $APP_PATH"
DR="$HOME/Library/Logs/DiagnosticReports"
for PAT in "iPhone 1[0-9] Pro Max" "iPhone 1[0-9]e|iPhone SE|iPhone 1[0-9]$"; do
  UDID=$(python3 - "$PAT" <<'PY'
import json,subprocess,sys,re
d=json.loads(subprocess.check_output(["xcrun","simctl","list","devices","available","-j"]))["devices"]
def ver(k):
    m=re.search(r"iOS-(\d+)-(\d+)(.*)$",k); return (int(m.group(1)),int(m.group(2)),m.group(3)=="") if m else (0,0,False)
for rt in sorted((k for k in d if ".iOS-" in k),key=ver,reverse=True):
    for x in d[rt]:
        if re.search(sys.argv[1],x["name"]):
            print(x["udid"]); print(x["name"],rt.split(".")[-1],file=sys.stderr); sys.exit()
PY
)
  [ -n "$UDID" ] || { echo "::warning::$PAT が見つからない"; continue; }
  echo "==== $PAT ($UDID)"
  MARK=$(mktemp)
  limit 1800 xcrun simctl bootstatus "$UDID" -b >/dev/null 2>&1 || { echo "::warning::起動しない"; continue; }
  limit 120 xcrun simctl install "$UDID" "$APP_PATH" || continue
  alive() { limit 30 xcrun simctl spawn "$UDID" launchctl list 2>/dev/null | grep -c "UIKitApplication:$BUNDLE_ID"; }
  echo "-- 1 はじめての起動 → 60秒"
  limit 120 xcrun simctl launch "$UDID" "$BUNDLE_ID" -AppleLanguages "(ja)"; sleep 60; echo "動いている: $(alive)"; limit 60 xcrun simctl spawn "$UDID" launchctl list 2>/dev/null | grep -i "asobi" | head -3
  limit 60 xcrun simctl io "$UDID" screenshot "build/hunt-$(echo $PAT | tr -dc 'A-Za-z')-1.png" >/dev/null 2>&1 && echo "スクショ1 OK"
  echo "-- 2 すぐ裏へ → もどる を6回（間 1・2・3・5・8・1 秒）"
  for s in 1 2 3 5 8 1; do
    limit 60 xcrun simctl launch "$UDID" com.apple.Preferences >/dev/null 2>&1; sleep "$s"
    limit 60 xcrun simctl launch "$UDID" "$BUNDLE_ID" >/dev/null 2>&1; sleep "$s"
  done
  sleep 15; echo "動いている: $(alive)"
  echo "-- 3 止めて → 起動してすぐ裏へ → 30秒 → もどる"
  limit 30 xcrun simctl terminate "$UDID" "$BUNDLE_ID" >/dev/null 2>&1; sleep 2
  limit 60 xcrun simctl launch "$UDID" "$BUNDLE_ID" >/dev/null 2>&1
  limit 60 xcrun simctl launch "$UDID" com.apple.Preferences >/dev/null 2>&1; sleep 30
  limit 60 xcrun simctl launch "$UDID" "$BUNDLE_ID" >/dev/null 2>&1; sleep 30; echo "動いている: $(alive)"
  limit 60 xcrun simctl io "$UDID" screenshot "build/hunt-$(echo $PAT | tr -dc 'A-Za-z')-3.png" >/dev/null 2>&1 && echo "スクショ3 OK"
  echo "-- クラッシュの記録"
  find "$DR" -newer "$MARK" -type f 2>/dev/null | sed 's/.*\///' | head -20
  for f in $(find "$DR" -newer "$MARK" -type f \( -name "${PRODUCT_NAME}*" -o -name "*WebContent*" -o -name "*WebKit*" \) 2>/dev/null | head -3); do echo "::error::落ちた: $(basename "$f")"; head -c 9000 "$f"; echo; done
  echo "-- アプリと WebKit のログ（止まった・落ちた・メモリ）"
  limit 180 xcrun simctl spawn "$UDID" log show --last 6m --style compact --predicate "process == \"$PRODUCT_NAME\" OR process CONTAINS \"WebContent\" OR eventMessage CONTAINS \"$BUNDLE_ID\"" 2>/dev/null \
    | grep -iE "crash|terminat|jetsam|exception|fatal|abort|memory|killed|WebProcess.*exit|didTerminate|RangeError|bake" | cut -c1-260 | tail -40
  limit 30 xcrun simctl terminate "$UDID" "$BUNDLE_ID" >/dev/null 2>&1
  limit 120 xcrun simctl shutdown "$UDID" 2>/dev/null
done
exit 0
