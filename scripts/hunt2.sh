#!/bin/bash
# 一時の調べ物（マージしない）：向きの設定を変えた4つの形で、iOS 27 のシミュレーターの起動のすぐあとに回す
set -uo pipefail
APP="$1"
limit() { local s="$1"; shift; perl -e 'alarm shift; exec @ARGV' "$s" "$@"; }
xcodebuild -version | head -1
pick() { python3 - "$1" <<'PY'
import json,subprocess,sys,re
d=json.loads(subprocess.check_output(["xcrun","simctl","list","devices","available","-j"]))["devices"]
def ver(k):
    m=re.search(r"iOS-(\d+)-(\d+)(.*)$",k); return (int(m.group(1)),int(m.group(2)),m.group(3)=="") if m else (0,0,False)
for rt in sorted((k for k in d if ".iOS-" in k),key=ver,reverse=True):
    for x in d[rt]:
        if re.search(sys.argv[1],x["name"]):
            print(x["udid"]); print(x["name"],rt.split(".")[-1],file=sys.stderr); sys.exit()
PY
}
PHONE=$(pick "iPhone 1[0-9] Pro Max"); PAD=$(pick "iPad Air 11-inch")
for U in $PHONE $PAD; do limit 900 xcrun simctl bootstatus "$U" -b >/dev/null 2>&1 || echo "::warning::$U が起動しない"; done
open -a Simulator; sleep 25
rotate() { osascript -e 'tell application "System Events" to tell process "Simulator" to click menu item "'"$1"'" of menu "Device" of menu bar 1' 2>&1 | head -1; }
front() { osascript -e 'tell application "Simulator" to activate' >/dev/null 2>&1; osascript -e 'tell application "System Events" to tell process "Simulator" to perform action "AXRaise" of (first window whose name contains "'"$1"'")' 2>&1 | head -1; }
osascript -e 'tell application "System Events" to tell process "Simulator" to get name of every window' 2>&1 | head -2
DR="$HOME/Library/Logs/DiagnosticReports"
cp "apps/$APP/app.json" /tmp/app.json.orig
for VAR in landscape all portrait nomin; do
  python3 - "$APP" "$VAR" <<'PY'
import json,sys
p=f"apps/{sys.argv[1]}/app.json"; c=json.load(open("/tmp/app.json.orig")); v=sys.argv[2]
if v in("all","portrait"): c["iphoneOrientation"]=v
if v=="nomin": c.pop("minWindowWidth",None)
json.dump(c,open(p,"w"),ensure_ascii=False,indent=2)
PY
  echo "======== 形 $VAR"
  python3 scripts/prepare.py "$APP" --ref "${GAME_REF:-}" --build-number 1 >/dev/null 2>&1 || python3 scripts/prepare.py "$APP" >/dev/null || { echo "::warning::prepare 失敗"; continue; }
  . "build/$APP/app.env"
  (cd "build/$APP/project" && xcodegen generate --spec project.json --quiet)
  limit 1500 xcodebuild build -project "build/$APP/project/App.xcodeproj" -scheme App -configuration Release \
    -destination 'generic/platform=iOS Simulator' -derivedDataPath build/dd CODE_SIGNING_ALLOWED=NO -quiet || { echo "::warning::組み立て失敗"; continue; }
  APP_PATH=$(ls -d build/dd/Build/Products/Release-iphonesimulator/*.app | head -1)
  for U in $PHONE $PAD; do
    NAME=$([ "$U" = "$PHONE" ] && echo iPhone || echo iPad)
    MARK=$(mktemp)
    limit 60 xcrun simctl terminate "$U" "$BUNDLE_ID" >/dev/null 2>&1; limit 60 xcrun simctl uninstall "$U" "$BUNDLE_ID" >/dev/null 2>&1
    limit 120 xcrun simctl install "$U" "$APP_PATH" || continue
    front "$NAME"
    limit 120 xcrun simctl launch "$U" "$BUNDLE_ID" -AppleLanguages "(ja)" >/dev/null
    sleep 1
    for r in "Rotate Left" "Rotate Left" "Rotate Right" "Rotate Left" "Rotate Right" "Rotate Right" "Rotate Left" "Rotate Right"; do e=$(rotate "$r"); [ -n "$e" ] && echo "回す: $e"; sleep 0.7; done
    sleep 8
    limit 60 xcrun simctl launch "$U" com.apple.Preferences >/dev/null 2>&1; sleep 2; rotate "Rotate Left" >/dev/null; sleep 1
    limit 60 xcrun simctl launch "$U" "$BUNDLE_ID" >/dev/null 2>&1; sleep 1; rotate "Rotate Right" >/dev/null; sleep 12
    alive=$(limit 30 xcrun simctl spawn "$U" launchctl list 2>/dev/null | grep -c "UIKitApplication:$BUNDLE_ID")
    limit 60 xcrun simctl io "$U" screenshot "build/hunt-$VAR-$NAME.png" >/dev/null 2>&1
    CR=$(find "$DR" -newer "$MARK" -type f 2>/dev/null | sed 's/.*\///' | tr '\n' ' ')
    echo "形 $VAR / $NAME：動いている=$alive クラッシュの記録=[${CR}]"
    for f in $(find "$DR" -newer "$MARK" -type f \( -name "${PRODUCT_NAME}*" -o -name "*WebContent*" \) 2>/dev/null | head -2); do echo "::error::落ちた（形 $VAR / $NAME）: $(basename "$f")"; head -c 8000 "$f"; echo; done
    limit 120 xcrun simctl spawn "$U" log show --last 1m --style compact --predicate "process == \"$PRODUCT_NAME\"" 2>/dev/null | grep -iE "exception|fatal|orientation|terminat|abort" | cut -c1-240 | tail -8
  done
done
cp /tmp/app.json.orig "apps/$APP/app.json"
exit 0
