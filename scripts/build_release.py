from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
APP_VERSION = "1.1.1"
BUILD_DIR = APP_ROOT / "build"
DIST_DIR = APP_ROOT / "dist"
APP_OUT_DIR = DIST_DIR / "Type2English"
PYTHON_EXE = APP_ROOT / ".venv" / "Scripts" / "python.exe"
CSC_EXE = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")

sys.path.insert(0, str(APP_ROOT))


def ensure_prerequisites() -> None:
    from core.grammar_analyzer import _ensure_tagger_downloaded_sync

    print("[1/6] Checking bundled NLTK tagger & PyInstaller...")
    if not _ensure_tagger_downloaded_sync():
        raise RuntimeError("Failed to prepare averaged_perceptron_tagger_eng")

    res = subprocess.run([str(PYTHON_EXE), "-m", "PyInstaller", "--version"], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError("PyInstaller not installed in .venv! Install it first.")
    print("  PyInstaller:", res.stdout.strip())
    if not CSC_EXE.exists():
        raise RuntimeError(f".NET csc.exe not found at {CSC_EXE}")


def run_pyinstaller() -> None:
    print("[2/6] Freezing Type2English via PyInstaller (excluding unused Anaconda bloat)...")
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)

    tagger_dir = APP_ROOT / "data" / "nltk_data" / "taggers" / "averaged_perceptron_tagger_eng"
    excludes = [
        "torch", "torchaudio", "torchvision", "scipy", "numpy", "pandas", "matplotlib",
        "sklearn", "PIL", "cv2", "IPython", "jupyter", "notebook", "pytest",
        "PyQt5", "PyQt6", "tkinter", "_tkinter", "tcl", "tk",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
        "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQml", "PySide6.QtQmlModels",
        "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic",
        "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
        "PySide6.QtPdf", "PySide6.QtPdfWidgets",
        "PySide6.QtCharts", "PySide6.QtDataVisualization",
        "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
        "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtSensors", "PySide6.QtSerialPort",
        "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtPositioning", "PySide6.QtLocation",
        "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtStateMachine",
        "PySide6.QtNetworkAuth", "PySide6.QtWebChannel", "PySide6.QtWebSockets",
    ]

    cmd = [
        str(PYTHON_EXE), "-m", "PyInstaller",
        "--onedir",
        "--noconsole",
        "--noconfirm",
        "--clean",
        "--name", "Type2English",
        "--icon", str(APP_ROOT / "assets" / "app_icon.ico"),
        "--add-data", f"{APP_ROOT / 'assets' / 'app_icon.ico'};assets",
        "--add-data", f"{tagger_dir};nltk_data/taggers/averaged_perceptron_tagger_eng",
        "--collect-data", "certifi",
        "--hidden-import", "comtypes",
        "--hidden-import", "ctypes.wintypes",
        "--hidden-import", "uiautomation",
        "--hidden-import", "edge_tts",
        "--hidden-import", "nltk.tag.perceptron",
    ]
    for ex in excludes:
        cmd.extend(["--exclude-module", ex])
    cmd.append(str(APP_ROOT / "main.py"))

    subprocess.run(cmd, cwd=str(APP_ROOT), check=True)

    # Extra trim: remove accidental huge translation/ICU or unneeded Qt DLLs if present
    internal_pyside = APP_OUT_DIR / "_internal" / "PySide6"
    if internal_pyside.exists():
        for extra_name in ("opengl32sw.dll", "Qt6Pdf.dll", "Qt6Quick.dll", "Qt6Qml.dll"):
            f = internal_pyside / extra_name
            if f.exists():
                f.unlink()


def compile_uninstaller() -> None:
    print("[3/6] Compiling native Uninstall.exe...")
    out_uninst = APP_OUT_DIR / "Uninstall.exe"
    cmd = [
        str(CSC_EXE),
        "/nologo",
        "/target:winexe",
        "/optimize+",
        f"/win32icon:{APP_ROOT / 'assets' / 'app_icon.ico'}",
        "/r:System.dll",
        "/r:System.Windows.Forms.dll",
        "/r:System.Drawing.dll",
        f"/out:{out_uninst}",
        str(APP_ROOT / "installer" / "Uninstaller.cs"),
    ]
    subprocess.run(cmd, check=True)


def build_payload_and_setup() -> None:
    print(f"[4/6] Packing payload.zip & compiling Type2English-Setup-v{APP_VERSION}-win64.exe...")
    payload_zip = BUILD_DIR / "payload.zip"
    with zipfile.ZipFile(payload_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(APP_OUT_DIR.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(APP_OUT_DIR).as_posix())

    setup_exe = DIST_DIR / f"Type2English-Setup-v{APP_VERSION}-win64.exe"
    cmd = [
        str(CSC_EXE),
        "/nologo",
        "/target:winexe",
        "/optimize+",
        f"/win32icon:{APP_ROOT / 'assets' / 'app_icon.ico'}",
        "/r:System.dll",
        "/r:System.Windows.Forms.dll",
        "/r:System.Drawing.dll",
        "/r:System.IO.Compression.dll",
        "/r:System.IO.Compression.FileSystem.dll",
        f"/resource:{payload_zip},Type2English.payload.zip",
        f"/out:{setup_exe}",
        str(APP_ROOT / "installer" / "SetupInstaller.cs"),
    ]
    subprocess.run(cmd, check=True)
    print(f"  Setup installer: {setup_exe} ({setup_exe.stat().st_size / (1024*1024):.1f} MB)")


def build_portable_zip() -> None:
    print(f"[5/6] Building Type2English-Portable-v{APP_VERSION}-win64.zip...")
    port_zip = DIST_DIR / f"Type2English-Portable-v{APP_VERSION}-win64.zip"
    with zipfile.ZipFile(port_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(APP_OUT_DIR.rglob("*")):
            if p.is_file() and p.name != "Uninstall.exe":
                zf.write(p, f"Type2English/{p.relative_to(APP_OUT_DIR).as_posix()}")
        zf.writestr("Type2English/portable.flag", "portable=1\n")
        zf.write(APP_ROOT / "README.md", "Type2English/README.md")
    print(f"  Portable zip: {port_zip} ({port_zip.stat().st_size / (1024*1024):.1f} MB)")


def build_macos_zip() -> None:
    print(f"[6/6] Building Type2English-v{APP_VERSION}-macOS.zip...")
    mac_zip = DIST_DIR / f"Type2English-v{APP_VERSION}-macOS.zip"
    prefix = "Type2English-macOS"
    tagger_dir = APP_ROOT / "data" / "nltk_data" / "taggers" / "averaged_perceptron_tagger_eng"

    with zipfile.ZipFile(mac_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel in ("main.py", "requirements.txt", "README.md", "assets/app_icon.ico"):
            zf.write(APP_ROOT / rel, f"{prefix}/{rel}")
        for folder in ("core", "ui"):
            for p in sorted((APP_ROOT / folder).glob("*.py")):
                zf.write(p, f"{prefix}/{folder}/{p.name}")
        for p in sorted(tagger_dir.rglob("*")):
            if p.is_file():
                zf.write(p, f"{prefix}/nltk_data/taggers/averaged_perceptron_tagger_eng/{p.relative_to(tagger_dir).as_posix()}")

        # Write shell scripts with LF line endings and 0755 executable permissions
        for src_rel, dst_rel in (
            ("installer/双击安装_Mac.command", f"{prefix}/双击安装_Mac.command"),
            ("scripts/build_macos_dmg.sh", f"{prefix}/scripts/build_macos_dmg.sh"),
        ):
            data_lf = (APP_ROOT / src_rel).read_bytes().replace(b"\r\n", b"\n")
            zi = zipfile.ZipInfo(dst_rel)
            zi.external_attr = 0o755 << 16
            zf.writestr(zi, data_lf)

    print(f"  macOS bundle zip: {mac_zip} ({mac_zip.stat().st_size / (1024*1024):.1f} MB)")


def write_latest_manifest() -> None:
    """Refresh latest.json so clients check updates via CDN/raw without GitHub API 403 limits."""
    from core.updater import BUILTIN_CHANGELOG, GITHUB_REPO

    tag = f"v{APP_VERSION}"
    top = BUILTIN_CHANGELOG[0] if BUILTIN_CHANGELOG else {}
    notes_lines = [f"{tag} ({top.get('date', '')}) — {top.get('title', '')}"]
    for item in top.get("items") or []:
        notes_lines.append(f"  • {item}")

    asset_names = (
        f"Type2English-Setup-v{APP_VERSION}-win64.exe",
        f"Type2English-Portable-v{APP_VERSION}-win64.zip",
        f"Type2English-v{APP_VERSION}-macOS.zip",
    )
    assets = []
    for name in asset_names:
        fp = DIST_DIR / name
        assets.append(
            {
                "name": name,
                "browser_download_url": f"https://github.com/{GITHUB_REPO}/releases/download/{tag}/{name}",
                "size": fp.stat().st_size if fp.exists() else 0,
            }
        )

    manifest = {
        "version": APP_VERSION,
        "tag_name": tag,
        "published_at": str(top.get("date") or ""),
        "html_url": f"https://github.com/{GITHUB_REPO}/releases/tag/{tag}",
        "release_notes": "\n".join(notes_lines),
        "assets": assets,
    }
    out_file = APP_ROOT / "latest.json"
    out_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"  Updated manifest: {out_file}")


def main() -> None:
    ensure_prerequisites()
    run_pyinstaller()
    compile_uninstaller()
    build_payload_and_setup()
    build_portable_zip()
    build_macos_zip()
    write_latest_manifest()
    print("RELEASE BUILD COMPLETE!")


if __name__ == "__main__":
    main()
