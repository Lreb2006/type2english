#!/bin/bash
set -euo pipefail

# macOS developer / source-mode installer.
# Supports BOTH layouts:
#   1) Repository layout: <root>/installer/双击安装_Mac.command
#   2) Release Source ZIP root layout: <root>/双击安装_Mac.command + <root>/main.py

CHECK_ONLY=0
if [ "${1:-}" = "--check-only" ]; then
    CHECK_ONLY=1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PARENT_DIR="$(cd "$SCRIPT_DIR/.." 2>/dev/null && pwd || true)"

is_valid_project_root() {
    local cand="$1"
    [ -n "$cand" ] &&
        [ -f "$cand/main.py" ] &&
        [ -f "$cand/requirements.txt" ] &&
        [ -d "$cand/core" ] &&
        [ -d "$cand/ui" ]
}

REPO_DIR=""
if is_valid_project_root "$SCRIPT_DIR"; then
    REPO_DIR="$SCRIPT_DIR"
elif [ -n "$PARENT_DIR" ] && is_valid_project_root "$PARENT_DIR"; then
    REPO_DIR="$PARENT_DIR"
else
    echo "==================================================" >&2
    echo "错误：未找到敲敲英语 (Type2English) 项目根目录！" >&2
    echo "==================================================" >&2
    echo "已检查以下候选目录，均缺少必要文件 (main.py、requirements.txt、core/、ui/)：" >&2
    for cand in "$SCRIPT_DIR" "$PARENT_DIR"; do
        [ -n "$cand" ] || continue
        missing=""
        [ -f "$cand/main.py" ] || missing="$missing main.py"
        [ -f "$cand/requirements.txt" ] || missing="$missing requirements.txt"
        [ -d "$cand/core" ] || missing="$missing core/"
        [ -d "$cand/ui" ] || missing="$missing ui/"
        echo "  - $cand (缺少:${missing})" >&2
    done
    echo "" >&2
    echo "请确认完整解压了源码压缩包，再重新运行本脚本（本脚本未修改任何安装目录）。" >&2
    if [ "$CHECK_ONLY" -eq 0 ] && [ -t 0 ]; then
        read -r -p "按回车键退出..." || true
    fi
    exit 1
fi

if [ "$CHECK_ONLY" -eq 1 ]; then
    echo "RESOLVED_REPO_DIR=$REPO_DIR"
    exit 0
fi

APP_NAME="敲敲英语 Type2English"
INSTALL_BASE="$HOME/Applications"
APP_BUNDLE="$INSTALL_BASE/$APP_NAME.app"
SUPPORT_DIR="$HOME/Library/Application Support/Type2English"
VENV_DIR="$SUPPORT_DIR/venv"
DATA_TARGET="$SUPPORT_DIR/data"

echo "=================================================="
echo "  敲敲英语 Type2English v1.2.0 — macOS 源码安装"
echo "=================================================="
echo "项目根目录：$REPO_DIR"
echo "提示：普通 Mac 用户推荐直接下载已打包的 .dmg；本脚本为开发者源码模式（需要 Python 3.10+ 且联网安装依赖）。"
echo ""

PYTHON_BIN="$(command -v python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
    echo "错误：未检测到 python3。请先安装 Python 3.10+ (https://www.python.org/downloads/macos/ 或 brew install python@3.12)。" >&2
    read -r -p "按回车键退出..." || true
    exit 1
fi

if ! "$PYTHON_BIN" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"; then
    PY_VER="$("$PYTHON_BIN" -V 2>&1 || true)"
    echo "错误：当前 $PY_VER 版本过低，需要 Python 3.10 及以上（推荐 3.12）。" >&2
    read -r -p "按回车键退出..." || true
    exit 1
fi

echo "[1/4] 准备独立虚拟环境 ($VENV_DIR)..."
mkdir -p "$SUPPORT_DIR" "$INSTALL_BASE" "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources" "$DATA_TARGET"

if [ ! -d "$VENV_DIR" ]; then
    "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

unset PYTHONPATH PYTHONHOME
export PYTHONNOUSERSITE=1

"$VENV_DIR/bin/python" -m pip install --upgrade pip -q
echo "[2/4] 联网安装依赖 (PySide6-Essentials / httpx / edge-tts / nltk / pyperclip)..."
"$VENV_DIR/bin/python" -m pip install -r "$REPO_DIR/requirements.txt"

echo "[3/4] 复制应用代码并迁移用户数据..."
APP_SRC="$SUPPORT_DIR/app"
if [ -d "$APP_SRC/data" ]; then
    for f in config.json history.db; do
        if [ -f "$APP_SRC/data/$f" ] && [ ! -f "$DATA_TARGET/$f" ]; then
            cp -p "$APP_SRC/data/$f" "$DATA_TARGET/$f"
        fi
    done
fi

rm -rf "$APP_SRC"
mkdir -p "$APP_SRC"
cp -R "$REPO_DIR/core" "$APP_SRC/"
cp -R "$REPO_DIR/ui" "$APP_SRC/"
cp -R "$REPO_DIR/assets" "$APP_SRC/"
cp "$REPO_DIR/main.py" "$APP_SRC/"
cp "$REPO_DIR/requirements.txt" "$APP_SRC/"
if [ -d "$REPO_DIR/nltk_data" ]; then
    cp -R "$REPO_DIR/nltk_data" "$APP_SRC/"
elif [ -d "$REPO_DIR/data/nltk_data" ]; then
    cp -R "$REPO_DIR/data/nltk_data" "$APP_SRC/"
fi

# Generate Mac .icns if sips/iconutil available
if command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1 && [ -f "$APP_SRC/assets/app_icon.ico" ]; then
    ICONSET="$(mktemp -d "${TMPDIR:-/tmp}/t2e_icon.XXXXXX").iconset"
    mkdir -p "$ICONSET"
    sips -s format png -z 256 256 "$APP_SRC/assets/app_icon.ico" --out "$ICONSET/icon_128x128@2x.png" >/dev/null 2>&1 || true
    sips -s format png -z 128 128 "$APP_SRC/assets/app_icon.ico" --out "$ICONSET/icon_128x128.png" >/dev/null 2>&1 || true
    iconutil -c icns "$ICONSET" -o "$APP_BUNDLE/Contents/Resources/AppIcon.icns" >/dev/null 2>&1 || true
    rm -rf "$ICONSET" "${ICONSET%.iconset}" || true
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
    <string>1.2.0</string>
    <key>CFBundleShortVersionString</key>
    <string>1.2.0</string>
    <key>LSMinimumSystemVersion</key>
    <string>12.0</string>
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
echo "提示：首次使用全局打字监听时，请在「系统设置 -> 隐私与安全性 -> 辅助功能」中允许 敲敲英语 Type2English / Python。"
open "$APP_BUNDLE" || true
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility" || true
