#!/bin/zsh
# Builds Local AI.app from app/main.swift (needs Xcode Command Line Tools: xcode-select --install)
cd "$(dirname "$0")/.." || exit 1
mkdir -p "Local AI.app/Contents/MacOS"
swiftc -O app/main.swift -o "Local AI.app/Contents/MacOS/LocalAI" -target arm64-apple-macos13.0 || exit 1
codesign --force --sign - --identifier local.localai.app "Local AI.app"
echo "✅ Local AI.app built"
