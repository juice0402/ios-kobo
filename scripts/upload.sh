#!/bin/bash
# アプリを署名して App Store Connect（TestFlight）に送る。
#   scripts/upload.sh <app> <ビルド番号>
# 証明書は手で持たない：署名なしで組み立て → App Store Connect の鍵（Admin）でクラウドの配布用証明書を使って署名・送信。
# 環境変数: ASC_KEY_ID, ASC_ISSUER_ID, ASC_KEY_P8, APPLE_TEAM_ID
set -euo pipefail
APP="$1"
BUILD_NO="$2"
OUT="build/$APP"
PROJ="$OUT/project/App.xcodeproj"

KEY="$HOME/.appstoreconnect/private_keys/AuthKey_${ASC_KEY_ID}.p8"
mkdir -p "$(dirname "$KEY")"
printf '%s\n' "$ASC_KEY_P8" | sed 's/\\n/\n/g' > "$KEY"
chmod 600 "$KEY"
AUTH=(-allowProvisioningUpdates -authenticationKeyPath "$KEY" -authenticationKeyID "$ASC_KEY_ID" -authenticationKeyIssuerID "$ASC_ISSUER_ID")

cat > "$OUT/ExportOptions.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>method</key><string>app-store-connect</string>
  <key>destination</key><string>upload</string>
  <key>signingStyle</key><string>automatic</string>
  <key>teamID</key><string>${APPLE_TEAM_ID}</string>
  <key>uploadSymbols</key><true/>
  <key>manageAppVersionAndBuildNumber</key><false/>
</dict>
</plist>
EOF

archive() {
  rm -rf "$OUT/App.xcarchive"
  xcodebuild archive -project "$PROJ" -scheme App -configuration Release \
    -destination 'generic/platform=iOS' -archivePath "$OUT/App.xcarchive" \
    DEVELOPMENT_TEAM="$APPLE_TEAM_ID" CURRENT_PROJECT_VERSION="$BUILD_NO" -quiet "$@"
}
export_upload() {
  xcodebuild -exportArchive -archivePath "$OUT/App.xcarchive" -exportPath "$OUT/export" \
    -exportOptionsPlist "$OUT/ExportOptions.plist" "${AUTH[@]}"
}

# Game Center などの entitlements（XcodeGen が作る App.entitlements）は、署名なしの組み立てには入らない。
# 仮の署名（ad-hoc）で入れておくと、クラウドでの署名がそれを引き継ぐ
embed_entitlements() {
  local ent="$OUT/project/App.entitlements" app
  app=$(ls -d "$OUT/App.xcarchive/Products/Applications/"*.app | head -1)
  # 広告の部品など、アプリの中の Frameworks（作った会社の署名のまま入る）。そのままだとクラウドでの署名が
  # 付けかえず、「not properly signed」（90035）で送れない（12/26 紙一重 1.1）。先に仮の署名にしておく。
  # Frameworks のないアプリは今までどおり
  local fw had=0
  for fw in "$app"/Frameworks/*.framework; do
    [ -d "$fw" ] || continue
    codesign --force --sign - "$fw" || return 1
    had=1
  done
  [ "$had" = 1 ] && echo "Frameworks: 仮の署名にしました（$(ls "$app/Frameworks" | tr '\n' ' ')）"
  if [ ! -f "$ent" ]; then
    [ "$had" = 1 ] && { codesign --force --sign - "$app" || return 1; }
    return 0
  fi
  codesign --force --sign - --entitlements "$ent" "$app" || return 1
  echo "entitlements: $(codesign -d --entitlements - --xml "$app" 2>/dev/null | grep -o 'com\.apple\.developer\.[a-z.-]*' | sort -u | tr '\n' ' ')"
}

if archive CODE_SIGNING_ALLOWED=NO && embed_entitlements && export_upload; then
  echo "送信できました（署名なしの組み立て → クラウドで署名）"
  exit 0
fi

echo "::warning::署名なしの組み立てからは送れなかったので、署名つきで組み立てなおします"
archive CODE_SIGN_STYLE=Automatic "${AUTH[@]}"
export_upload
echo "送信できました（署名つきの組み立て）"
