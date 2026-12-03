#!/bin/bash
set -euo pipefail

# Build standalone signed/notarizable macOS .app and .dmg in a clean isolated venv.
# Must be executed on macOS (arm64 or x86_64).
# Optional signing & notarization environment variables:
#   APPLE_SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
#   APPLE_KEYCHAIN_PROFILE="notarytool-profile"
#   (or APPLE_ID + APPLE_TEAM_ID + APPLE_APP_PASSWORD)
#   TARGET_ARCH="arm64" or "x86_64" (defaults to uname -m)

if [ "$(uname -s)" != "Darwin" ]; then
    echo "Error: scripts/build_macos_dmg.sh must run on macOS (Darwin)." >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_DIR"

PYTHON_BIN="${MAC_PYTHON_BIN:-$(command -v python3 || true)}"
if [ -z "$PYTHON_BIN" ]; then
    echo "Error: python3 not found. Install CPython 3.10–3.12 for macOS first." >&2
    exit 1
fi

if ! "$PYTHON_BIN" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"; then
    echo "Error: Python 3.10+ is required (found: $("$PYTHON_BIN" -V 2>&1))." >&2
    exit 1
fi

APP_VERSION="$("$PYTHON_BIN" -c 'import re; txt=open("core/config.py",encoding="utf-8").read(); m=re.search(r"APP_VERSION\s*=\s*\"([^\"]+)\"", txt); print(m.group(1) if m else "1.2.0")')"
ARCH="${TARGET_ARCH:-$(uname -m)}"
case "$ARCH" in
    arm64|x86_64) ;;
    *) echo "Unsupported macOS arch: $ARCH (expected arm64 or x86_64)" >&2; exit 1 ;;
esac

export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}"
export PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME CONDA_PREFIX CONDA_DEFAULT_ENV CONDA_PYTHON_EXE QT_PLUGIN_PATH

VENV_DIR="$REPO_DIR/.venv-release-mac-$ARCH"
WORK_ROOT="$REPO_DIR/build/macos-${ARCH}-v${APP_VERSION}"
WORK_DIR="$WORK_ROOT/work"
SPEC_DIR="$WORK_ROOT/spec"
APP_STAGE_DIR="$WORK_ROOT/app_dist"
DMG_STAGE_DIR="$WORK_ROOT/dmg_stage"
OUT_DIST_DIR="$REPO_DIR/dist"
mkdir -p "$OUT_DIST_DIR"
rm -rf "$WORK_ROOT"
mkdir -p "$WORK_DIR" "$SPEC_DIR" "$APP_STAGE_DIR" "$DMG_STAGE_DIR"

echo "=================================================="
echo " Type2English v${APP_VERSION} macOS (${ARCH}) Release Build"
echo "=================================================="

if [ ! -d "$VENV_DIR" ]; then
    echo "[1/6] Creating isolated build venv: $VENV_DIR"
    "$PYTHON_BIN" -m venv "$VENV_DIR" --clear
fi

VENV_PY="$VENV_DIR/bin/python"
echo "[2/6] Installing runtime + PyInstaller dependencies via $VENV_PY..."
"$VENV_PY" -m pip install --upgrade pip -q
"$VENV_PY" -m pip install pyinstaller -r "$REPO_DIR/requirements.txt" -q

echo "[3/6] Ensuring offline NLTK averaged_perceptron_tagger_eng data..."
"$VENV_PY" -c "import sys; sys.path.insert(0, '.'); from core.grammar_analyzer import _ensure_tagger_downloaded_sync; ok = _ensure_tagger_downloaded_sync(); raise SystemExit(0 if ok else 1)"

TAGGER_SRC="$REPO_DIR/data/nltk_data/taggers/averaged_perceptron_tagger_eng"
if [ ! -d "$TAGGER_SRC" ]; then
    echo "Error: tagger data missing at $TAGGER_SRC" >&2
    exit 1
fi

ICON_OPT=()
ICNS_PATH="$WORK_ROOT/AppIcon.icns"
if command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1 && [ -f "$REPO_DIR/assets/app_icon.ico" ]; then
    ICONSET="$WORK_ROOT/AppIcon.iconset"
    mkdir -p "$ICONSET"
    sips -s format png -z 256 256 "$REPO_DIR/assets/app_icon.ico" --out "$ICONSET/icon_128x128@2x.png" >/dev/null 2>&1 || true
    sips -s format png -z 128 128 "$REPO_DIR/assets/app_icon.ico" --out "$ICONSET/icon_128x128.png" >/dev/null 2>&1 || true
    if iconutil -c icns "$ICONSET" -o "$ICNS_PATH" >/dev/null 2>&1 && [ -f "$ICNS_PATH" ]; then
        ICON_OPT=(--icon "$ICNS_PATH")
    fi
fi

echo "[4/6] Freezing Type2English.app with PyInstaller (isolated workpath, custom NLTK hook)..."
"$VENV_PY" -m PyInstaller \
    --windowed \
    --noconfirm \
    --clean \
    --target-architecture "$ARCH" \
    --name "Type2English" \
    --osx-bundle-identifier "com.lreb2006.type2english" \
    --distpath "$APP_STAGE_DIR" \
    --workpath "$WORK_DIR" \
    --specpath "$SPEC_DIR" \
    --additional-hooks-dir "$REPO_DIR/scripts/pyinstaller_hooks" \
    "${ICON_OPT[@]}" \
    --add-data "assets/app_icon.ico:assets" \
    --add-data "$TAGGER_SRC:nltk_data/taggers/averaged_perceptron_tagger_eng" \
    --collect-data certifi \
    --hidden-import edge_tts \
    --hidden-import nltk.tag.perceptron \
    --hidden-import nltk.data \
    --exclude-module torch --exclude-module scipy --exclude-module numpy \
    --exclude-module pandas --exclude-module matplotlib --exclude-module tkinter \
    --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets \
    --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml \
    --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtMultimedia \
    --exclude-module PySide6.QtPdf --exclude-module PySide6.QtCharts \
    --exclude-module PySide6.QtSql --exclude-module PySide6.QtTest \
    main.py

APP_BUNDLE="$APP_STAGE_DIR/Type2English.app"
PLIST="$APP_BUNDLE/Contents/Info.plist"
if command -v /usr/libexec/PlistBuddy >/dev/null 2>&1 && [ -f "$PLIST" ]; then
    /usr/libexec/PlistBuddy -c "Set :CFBundleDisplayName 敲敲英语 Type2English" "$PLIST" 2>/dev/null || \
        /usr/libexec/PlistBuddy -c "Add :CFBundleDisplayName string 敲敲英语 Type2English" "$PLIST"
    /usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString ${APP_VERSION}" "$PLIST" 2>/dev/null || \
        /usr/libexec/PlistBuddy -c "Add :CFBundleShortVersionString string ${APP_VERSION}" "$PLIST"
    /usr/libexec/PlistBuddy -c "Set :CFBundleVersion ${APP_VERSION}" "$PLIST" 2>/dev/null || \
        /usr/libexec/PlistBuddy -c "Add :CFBundleVersion string ${APP_VERSION}" "$PLIST"
    /usr/libexec/PlistBuddy -c "Set :LSMinimumSystemVersion ${MACOSX_DEPLOYMENT_TARGET}" "$PLIST" 2>/dev/null || \
        /usr/libexec/PlistBuddy -c "Add :LSMinimumSystemVersion string ${MACOSX_DEPLOYMENT_TARGET}" "$PLIST"
    /usr/libexec/PlistBuddy -c "Set :LSUIElement true" "$PLIST" 2>/dev/null || \
        /usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" "$PLIST"
fi

echo "[5/6] Running frozen self-check..."
"$APP_BUNDLE/Contents/MacOS/Type2English" --self-check

DMG_NAME="Type2English-v${APP_VERSION}-macos-${ARCH}.dmg"
DMG_OUT="$OUT_DIST_DIR/$DMG_NAME"
rm -f "$DMG_OUT"

SIGN_STATUS="UNSIGNED"
if [ -n "${APPLE_SIGN_IDENTITY:-}" ]; then
    echo "[6/6] Signing .app with Developer ID + Hardened Runtime..."
    ENTITLEMENTS="$REPO_DIR/installer/entitlements.mac.plist"
    find "$APP_BUNDLE/Contents" \( -name "*.dylib" -o -name "*.so" \) -type f -print0 | \
        xargs -0 -I {} codesign --force --options runtime --timestamp --sign "$APPLE_SIGN_IDENTITY" "{}"
    find "$APP_BUNDLE/Contents/Frameworks" -name "*.framework" -type d -print0 2>/dev/null | \
        xargs -0 -I {} codesign --force --options runtime --timestamp --sign "$APPLE_SIGN_IDENTITY" "{}" || true
    codesign --force --deep --options runtime --timestamp --entitlements "$ENTITLEMENTS" \
        --sign "$APPLE_SIGN_IDENTITY" "$APP_BUNDLE"
    codesign --verify --deep --strict --verbose=2 "$APP_BUNDLE"
    SIGN_STATUS="SIGNED"
else
    echo "[6/6] [UNSIGNED TEST BUILD] APPLE_SIGN_IDENTITY not set; building unsigned DMG for local testing only."
fi

cp -R "$APP_BUNDLE" "$DMG_STAGE_DIR/Type2English.app"
ln -s /Applications "$DMG_STAGE_DIR/Applications"
hdiutil create -volname "敲敲英语 Type2English" -srcfolder "$DMG_STAGE_DIR" -ov -format UDZO "$DMG_OUT"

if [ "$SIGN_STATUS" = "SIGNED" ]; then
    codesign --force --timestamp --sign "$APPLE_SIGN_IDENTITY" "$DMG_OUT"
    if [ -n "${APPLE_KEYCHAIN_PROFILE:-}" ]; then
        xcrun notarytool submit "$DMG_OUT" --keychain-profile "$APPLE_KEYCHAIN_PROFILE" --wait
        xcrun stapler staple "$DMG_OUT"
        SIGN_STATUS="SIGNED_AND_NOTARIZED"
    elif [ -n "${APPLE_ID:-}" ] && [ -n "${APPLE_TEAM_ID:-}" ] && [ -n "${APPLE_APP_PASSWORD:-}" ]; then
        xcrun notarytool submit "$DMG_OUT" --apple-id "$APPLE_ID" --team-id "$APPLE_TEAM_ID" --password "$APPLE_APP_PASSWORD" --wait
        xcrun stapler staple "$DMG_OUT"
        SIGN_STATUS="SIGNED_AND_NOTARIZED"
    else
        echo "Warning: DMG is signed with Developer ID, but notarization credentials are not set."
    fi

    codesign --verify --verbose=2 "$DMG_OUT"
    if [ "$SIGN_STATUS" = "SIGNED_AND_NOTARIZED" ]; then
        xcrun stapler validate "$DMG_OUT"
        spctl -a -t open --context context:primary-signature -v "$DMG_OUT"
        spctl -a -t exec -vv "$APP_BUNDLE"
    fi
fi

echo "=================================================="
echo " Built: $DMG_OUT"
echo " Arch : $ARCH (min macOS $MACOSX_DEPLOYMENT_TARGET)"
echo " Sign : $SIGN_STATUS"
echo "=================================================="
