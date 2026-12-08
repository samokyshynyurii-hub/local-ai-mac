#!/bin/zsh
# Builds dist/Local-AI-Installer.dmg — the one file people download (attach it to a GitHub Release).
# Inside: «Install Local AI.app» (carries this repository + a prebuilt Local AI.app) and a short help file.
# Needs Xcode Command Line Tools on the machine that BUILDS the .dmg; the people who install do not.
set -e
REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$REPO/dist"; WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
VER=$(date +%Y.%m.%d)

echo "▶ Staging the repository"
STAGE="$WORK/stage"; mkdir -p "$STAGE"
(cd "$REPO" && git ls-files -co --exclude-standard -z | grep -zv -e '^dist/' -e '^setup/installer/' -e '\.db-wal$' -e '\.db-shm$' \
   | xargs -0 tar -cf - ) | tar -xf - -C "$STAGE"

echo "▶ Building Local AI.app (prebuilt, so installing needs no Xcode tools)"
iconutil -c icns "$STAGE/app/AppIcon.iconset" -o "$STAGE/Local AI.app/Contents/Resources/AppIcon.icns" 2>/dev/null || true
zsh "$STAGE/app/build.sh" >/dev/null

echo "▶ Packing payload"
COPYFILE_DISABLE=1 tar -czf "$WORK/payload.tgz" -C "$STAGE" .

echo "▶ Building «Install Local AI.app»"
APP="$WORK/dmg/Install Local AI.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -O "$REPO/setup/installer/Installer.swift" -o "$APP/Contents/MacOS/Installer" -target arm64-apple-macos13.0
cp "$WORK/payload.tgz" "$APP/Contents/Resources/"
cp "$STAGE/Local AI.app/Contents/Resources/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns" 2>/dev/null || true
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleExecutable</key><string>Installer</string>
  <key>CFBundleIdentifier</key><string>local.localai.installer</string>
  <key>CFBundleName</key><string>Install Local AI</string>
  <key>CFBundleDisplayName</key><string>Install Local AI</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VER</string>
  <key>CFBundleVersion</key><string>$VER</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
codesign --force --deep --sign - --identifier local.localai.installer "$APP"

cat > "$WORK/dmg/If it won't open — Якщо не відкривається.txt" <<'EOF'
If macOS says the app «cannot be verified» or «is damaged»:

  macOS 15 and newer: try to open «Install Local AI» once, click Done, then open
  System Settings → Privacy & Security, scroll down and click «Open Anyway».
  macOS 13–14: right-click «Install Local AI» → Open → Open.

Why: the app is free and open source and is not signed with a paid Apple developer certificate.
You can read every line of it on GitHub.

──────────

Якщо macOS пише, що програму «неможливо перевірити» або вона «пошкоджена»:

  macOS 15 і новіша: спробуйте один раз відкрити «Install Local AI», натисніть «Готово», потім
  Системні параметри → Приватність і безпека → прокрутіть донизу → «Усе одно відкрити».
  macOS 13–14: клацніть правою кнопкою на «Install Local AI» → Відкрити → Відкрити.

Чому: програма безкоштовна й відкрита, вона не підписана платним сертифікатом розробника Apple.
Увесь її код можна переглянути на GitHub.
EOF

echo "▶ Creating the .dmg"
mkdir -p "$OUT"
rm -f "$OUT/Local-AI-Installer.dmg"
hdiutil create -quiet -volname "Install Local AI" -srcfolder "$WORK/dmg" -fs HFS+ -format UDZO "$OUT/Local-AI-Installer.dmg"
echo "✅ $OUT/Local-AI-Installer.dmg ($(du -h "$OUT/Local-AI-Installer.dmg" | cut -f1))"
