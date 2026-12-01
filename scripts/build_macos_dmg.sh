#!/bin/bash
set -e
# Run on macOS to package a standalone Type2English.app and Type2English-v1.0.0-macOS.dmg

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_DIR"

python3 -m pip install --upgrade pip pyinstaller -r requirements.txt

rm -rf build dist
pyinstaller --windowed --noconfirm --clean \
    --name "Type2English" \
    --osx-bundle-identifier "com.lreb2006.type2english" \
    --add-data "assets/app_icon.ico:assets" \
    --add-data "nltk_data:nltk_data" \
    --collect-data certifi \
    --exclude-module torch --exclude-module scipy --exclude-module numpy \
    --exclude-module pandas --exclude-module matplotlib --exclude-module tkinter \
    main.py

hdiutil create -volname "Type2English" -srcfolder "dist/Type2English.app" -ov -format UDZO "dist/Type2English-v1.0.0-macOS.dmg"
echo "Built dist/Type2English-v1.0.0-macOS.dmg"
