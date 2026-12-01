#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
APP_NAME="敲敲英语 Type2English"
INSTALL_BASE="$HOME/Applications"
APP_BUNDLE="$INSTALL_BASE/$APP_NAME.app"
SUPPORT_DIR="$HOME/Library/Application Support/Type2English"
VENV_DIR="$SUPPORT_DIR/venv"

echo "=================================================="
echo "  敲敲英语 Type2English v1.1.0 — macOS 一键安装"
echo "=================================================="

PYTHON_BIN="$(command -v python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
    echo "未检测到 python3，请先从 https://www.python.org/downloads/macos/ 或 brew install python 安装 Python 3.10+。"
    read -p "按回车键退出..."
    exit 1
fi

echo "[1/4] 准备运行环境 ($VENV_DIR)..."
mkdir -p "$SUPPORT_DIR" "$INSTALL_BASE" "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources"

if [ ! -d "$VENV_DIR" ]; then
    "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

"$VENV_DIR/bin/pip" install --upgrade pip -q
echo "[2/4] 安装依赖 (PySide6 / httpx / edge-tts / nltk / pyperclip)..."
"$VENV_DIR/bin/pip" install -r "$REPO_DIR/requirements.txt"

echo "[3/4] 写入独立应用文件与应用程序包..."
APP_SRC="$SUPPORT_DIR/app"
rm -rf "$APP_SRC"
mkdir -p "$APP_SRC"
cp -R "$REPO_DIR/core" "$APP_SRC/"
cp -R "$REPO_DIR/ui" "$APP_SRC/"
cp -R "$REPO_DIR/assets" "$APP_SRC/"
cp "$REPO_DIR/main.py" "$APP_SRC/"
if [ -d "$REPO_DIR/nltk_data" ]; then
    cp -R "$REPO_DIR/nltk_data" "$APP_SRC/"
elif [ -d "$REPO_DIR/data/nltk_data" ]; then
    cp -R "$REPO_DIR/data/nltk_data" "$APP_SRC/"
fi

# Generate Mac .icns if sips/iconutil available
if command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1 && [ -f "$APP_SRC/assets/app_icon.ico" ]; then
    ICONSET="/tmp/t2e_icon.iconset"
    rm -rf "$ICONSET" && mkdir -p "$ICONSET"
    sips -s format png -z 256 256 "$APP_SRC/assets/app_icon.ico" --out "$ICONSET/icon_128x128@2x.png" >/dev/null 2>&1 || true
    sips -s format png -z 128 128 "$APP_SRC/assets/app_icon.ico" --out "$ICONSET/icon_128x128.png" >/dev/null 2>&1 || true
    iconutil -c icns "$ICONSET" -o "$APP_BUNDLE/Contents/Resources/AppIcon.icns" >/dev/null 2>&1 || true
    rm -rf "$ICONSET"
fi

cat > "$APP_BUNDLE/Contents/Info.plist" << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>
    <string>敲敲英语 Type2English</string>
    <key>CFBundleDisplayName</key>
    <string>敲敲英语 Type2English</string>
    <key>CFBundleIdentifier</key>
    <string>com.lreb2006.type2english</string>
    <key>CFBundleVersion</key>
    <string>1.1.0</string>
    <key>CFBundleShortVersionString</key>
    <string>1.1.0</string>
    <key>CFBundleExecutable</key>
    <string>Type2English</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>LSUIElement</key>
    <true/>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
EOF

cat > "$APP_BUNDLE/Contents/MacOS/Type2English" << EOF
#!/bin/bash
cd "$APP_SRC"
exec "$VENV_DIR/bin/python" "$APP_SRC/main.py" "\$@"
EOF
chmod +x "$APP_BUNDLE/Contents/MacOS/Type2English"

echo "[4/4] 安装完成！已生成应用：$APP_BUNDLE"
echo "提示：首次使用全场景打字捕获时，请在「系统设置 -> 隐私与安全性 -> 辅助功能」中勾选 敲敲英语 / Terminal / Python。"
open "$APP_BUNDLE" || true
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility" || true
