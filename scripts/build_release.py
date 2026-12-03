from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Dict, List

APP_ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = APP_ROOT / "build"
DIST_DIR = APP_ROOT / "dist"
CSC_EXE = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
RELEASE_VENV_DIR = APP_ROOT / ".venv-release"


def _read_app_version() -> str:
    txt = (APP_ROOT / "core" / "config.py").read_text(encoding="utf-8")
    m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', txt)
    if not m:
        raise RuntimeError("Could not read APP_VERSION from core/config.py")
    return m.group(1)


APP_VERSION = _read_app_version()
WORK_ROOT = BUILD_DIR / f"win64-v{APP_VERSION}"
WORK_DIR = WORK_ROOT / "work"
SPEC_DIR = WORK_ROOT / "spec"
STAGE_DIR = WORK_ROOT / "stage"
APP_OUT_DIR = STAGE_DIR / "Type2English"


def _is_clean_cpython312_x64(py_exe: Path) -> bool:
    if not py_exe.is_file():
        return False
    low = str(py_exe).lower()
    if "anaconda" in low or "miniconda" in low or (py_exe.parent.parent / "conda-meta").exists():
        return False
    code = (
        "import sys, platform, pathlib; "
        "v=sys.version_info[:2]; "
        "is_conda='conda' in sys.version.lower() or (pathlib.Path(sys.base_prefix)/'conda-meta').exists(); "
        "ok=(v==(3,12) and not is_conda and platform.machine().lower() in ('amd64','x86_64')); "
        "print(sys.executable); "
        "raise SystemExit(0 if ok else 1)"
    )
    res = subprocess.run([str(py_exe), "-c", code], capture_output=True, text=True)
    return res.returncode == 0


def find_clean_cpython312() -> Path:
    candidates: List[Path] = []
    env_override = os.environ.get("T2E_CLEAN_PYTHON", "").strip()
    if env_override:
        candidates.append(Path(env_override))

    local_app = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    candidates.extend(
        [
            local_app / "Programs" / "Python" / "Python312" / "python.exe",
            Path(r"C:\Program Files\Python312\python.exe"),
            Path(r"C:\Python312\python.exe"),
        ]
    )
    uv_root = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "uv" / "python"
    if uv_root.is_dir():
        for d in sorted(uv_root.glob("cpython-3.12*-windows-x86_64*"), reverse=True):
            candidates.append(d / "python.exe")

    for cand in candidates:
        if _is_clean_cpython312_x64(cand):
            return cand.resolve()

    raise RuntimeError(
        "No clean non-Conda CPython 3.12 x64 interpreter found. "
        "Install standard Python 3.12 x64 or set T2E_CLEAN_PYTHON."
    )


def _sanitized_env(venv_dir: Path) -> Dict[str, str]:
    """Strip Anaconda, PYTHONPATH, PYTHONHOME, and user site-packages from build env."""
    env = os.environ.copy()
    for k in list(env.keys()):
        ku = k.upper()
        if ku.startswith(("CONDA", "_CE_", "PYTHONPATH", "PYTHONHOME", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH")):
            env.pop(k, None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    raw_path = env.get("PATH", "")
    clean_parts = [
        p
        for p in raw_path.split(os.pathsep)
        if p and "anaconda" not in p.lower() and "miniconda" not in p.lower()
    ]
    scripts_dir = str(venv_dir / "Scripts")
    env["PATH"] = os.pathsep.join([scripts_dir] + clean_parts)
    return env


def ensure_clean_build_env() -> tuple[Path, Dict[str, str]]:
    print(f"[1/7] Preparing isolated clean CPython 3.12 x64 build env ({RELEASE_VENV_DIR})...")
    base_py = find_clean_cpython312()
    print(f"  Base CPython: {base_py}")

    cfg_file = RELEASE_VENV_DIR / "pyvenv.cfg"
    need_create = not (RELEASE_VENV_DIR / "Scripts" / "python.exe").is_file()
    if not need_create and cfg_file.exists():
        cfg_txt = cfg_file.read_text(encoding="utf-8", errors="ignore").lower()
        if "anaconda" in cfg_txt or "include-system-site-packages = true" in cfg_txt:
            need_create = True

    if need_create:
        if RELEASE_VENV_DIR.exists():
            shutil.rmtree(RELEASE_VENV_DIR)
        subprocess.run([str(base_py), "-m", "venv", str(RELEASE_VENV_DIR)], check=True)

    venv_py = (RELEASE_VENV_DIR / "Scripts" / "python.exe").resolve()
    env = _sanitized_env(RELEASE_VENV_DIR)

    # Guard: assert clean interpreter has no conda-meta and include-system-site-packages = false
    subprocess.run(
        [
            str(venv_py),
            "-c",
            (
                "import sys, pathlib; "
                "assert not (pathlib.Path(sys.base_prefix)/'conda-meta').exists(), 'Base is Conda!'; "
                "cfg=(pathlib.Path(sys.prefix)/'pyvenv.cfg').read_text(encoding='utf-8').lower(); "
                "assert 'include-system-site-packages = false' in cfg, cfg; "
                "print('  Verified clean venv:', sys.executable, sys.version.split()[0])"
            ),
        ],
        env=env,
        check=True,
    )

    print("[2/7] Installing minimal runtime + PyInstaller dependencies in clean venv...", flush=True)
    subprocess.run(
        [str(venv_py), "-m", "pip", "install", "--upgrade", "pip", "-q"],
        env=env,
        check=True,
    )
    subprocess.run(
        [
            str(venv_py),
            "-m",
            "pip",
            "install",
            "--upgrade",
            "-r",
            str(APP_ROOT / "requirements.txt"),
            "pyinstaller>=6.10",
        ],
        env=env,
        check=True,
    )
    subprocess.run(
        [
            str(venv_py),
            "-c",
            (
                "import sys; sys.path.insert(0, '.'); "
                "from core.grammar_analyzer import _ensure_tagger_downloaded_sync; "
                "ok = _ensure_tagger_downloaded_sync(); "
                "raise SystemExit(0 if ok else 1)"
            ),
        ],
        cwd=str(APP_ROOT),
        env=env,
        check=True,
    )
    if not CSC_EXE.exists():
        raise RuntimeError(f".NET csc.exe not found at {CSC_EXE}")

    return venv_py, env


def run_pyinstaller(venv_py: Path, env: Dict[str, str]) -> None:
    print(f"[3/7] Freezing Type2English v{APP_VERSION} via isolated PyInstaller workdir...")
    if WORK_ROOT.exists():
        shutil.rmtree(WORK_ROOT)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    SPEC_DIR.mkdir(parents=True, exist_ok=True)
    STAGE_DIR.mkdir(parents=True, exist_ok=True)
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    tagger_dir = APP_ROOT / "data" / "nltk_data" / "taggers" / "averaged_perceptron_tagger_eng"
    if not tagger_dir.is_dir():
        raise RuntimeError(f"Offline tagger directory missing: {tagger_dir}")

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
        str(venv_py), "-m", "PyInstaller",
        "--onedir",
        "--noconsole",
        "--noconfirm",
        "--clean",
        "--name", "Type2English",
        "--distpath", str(STAGE_DIR),
        "--workpath", str(WORK_DIR),
        "--specpath", str(SPEC_DIR),
        "--additional-hooks-dir", str(APP_ROOT / "scripts" / "pyinstaller_hooks"),
        "--icon", str(APP_ROOT / "assets" / "app_icon.ico"),
        "--add-data", f"{APP_ROOT / 'assets' / 'app_icon.ico'};assets",
        "--add-data", f"{tagger_dir};nltk_data/taggers/averaged_perceptron_tagger_eng",
        "--collect-data", "certifi",
        "--hidden-import", "comtypes",
        "--hidden-import", "ctypes.wintypes",
        "--hidden-import", "uiautomation",
        "--hidden-import", "edge_tts",
        "--hidden-import", "nltk.data",
        "--hidden-import", "nltk.tag.perceptron",
    ]
    for ex in excludes:
        cmd.extend(["--exclude-module", ex])
    cmd.append(str(APP_ROOT / "main.py"))

    subprocess.run(cmd, cwd=str(APP_ROOT), env=env, check=True)

    # Trim software OpenGL / unused Qt modules if accidentally collected
    internal_pyside = APP_OUT_DIR / "_internal" / "PySide6"
    if internal_pyside.exists():
        for extra_name in ("opengl32sw.dll", "Qt6Pdf.dll", "Qt6Quick.dll", "Qt6Qml.dll"):
            f = internal_pyside / extra_name
            if f.exists():
                f.unlink()


def compile_uninstaller() -> None:
    print("[4/7] Compiling native Uninstall.exe...")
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
    print(f"[5/7] Packing payload.zip & compiling Type2English-Setup-v{APP_VERSION}-win64.exe...")
    payload_zip = WORK_ROOT / "payload.zip"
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
    print(f"  Setup installer: {setup_exe} ({setup_exe.stat().st_size / (1024*1024):.2f} MiB)")


def build_portable_zip() -> None:
    print(f"[6/7] Building Type2English-Portable-v{APP_VERSION}-win64.zip...")
    port_zip = DIST_DIR / f"Type2English-Portable-v{APP_VERSION}-win64.zip"
    with zipfile.ZipFile(port_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(APP_OUT_DIR.rglob("*")):
            if p.is_file() and p.name != "Uninstall.exe":
                zf.write(p, f"Type2English/{p.relative_to(APP_OUT_DIR).as_posix()}")
        zf.writestr("Type2English/portable.flag", "portable=1\n")
        zf.write(APP_ROOT / "README.md", "Type2English/README.md")
    print(f"  Portable zip: {port_zip} ({port_zip.stat().st_size / (1024*1024):.2f} MiB)")


def build_source_zip() -> None:
    print(f"[7/7] Building Type2English-Source-v{APP_VERSION}.zip (developer source package)...")
    src_zip = DIST_DIR / f"Type2English-Source-v{APP_VERSION}.zip"
    prefix = "Type2English-Source"
    tagger_dir = APP_ROOT / "data" / "nltk_data" / "taggers" / "averaged_perceptron_tagger_eng"

    with zipfile.ZipFile(src_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel in ("main.py", "requirements.txt", "README.md", "assets/app_icon.ico", "installer/entitlements.mac.plist"):
            zf.write(APP_ROOT / rel, f"{prefix}/{rel}")
        for folder in ("core", "ui"):
            for p in sorted((APP_ROOT / folder).glob("*.py")):
                zf.write(p, f"{prefix}/{folder}/{p.name}")
        for p in sorted((APP_ROOT / "scripts" / "pyinstaller_hooks").glob("*.py")):
            zf.write(p, f"{prefix}/scripts/pyinstaller_hooks/{p.name}")
        for p in sorted(tagger_dir.rglob("*")):
            if p.is_file():
                zf.write(p, f"{prefix}/nltk_data/taggers/averaged_perceptron_tagger_eng/{p.relative_to(tagger_dir).as_posix()}")

        for src_rel, dst_rel in (
            ("installer/双击安装_Mac.command", f"{prefix}/双击安装_Mac.command"),
            ("scripts/build_macos_dmg.sh", f"{prefix}/scripts/build_macos_dmg.sh"),
        ):
            data_lf = (APP_ROOT / src_rel).read_bytes().replace(b"\r\n", b"\n")
            zi = zipfile.ZipInfo(dst_rel)
            zi.external_attr = 0o755 << 16
            zf.writestr(zi, data_lf)

    print(f"  Source zip: {src_zip} ({src_zip.stat().st_size / (1024*1024):.2f} MiB)")


def write_latest_manifest(venv_py: Path, env: Dict[str, str]) -> None:
    """Refresh latest.json locally using the clean build venv interpreter."""
    code = (
        "import json, sys; from pathlib import Path; "
        "app_root=Path('.'); dist_dir=app_root/'dist'; ver=sys.argv[1]; "
        "sys.path.insert(0, str(app_root)); "
        "from core.updater import BUILTIN_CHANGELOG, GITHUB_REPO; "
        "tag=f'v{ver}'; top=BUILTIN_CHANGELOG[0] if BUILTIN_CHANGELOG else {}; "
        "notes=[f\"{tag} ({top.get('date','')}) — {top.get('title','')}\"] + [f'  • {x}' for x in (top.get('items') or [])]; "
        "names=[f'Type2English-Setup-v{ver}-win64.exe', f'Type2English-Portable-v{ver}-win64.zip', f'Type2English-Source-v{ver}.zip']; "
        "names += [f'Type2English-v{ver}-macos-{a}.dmg' for a in ('arm64','x86_64') if (dist_dir/f'Type2English-v{ver}-macos-{a}.dmg').exists()]; "
        "assets=[{'name':n,'browser_download_url':f'https://github.com/{GITHUB_REPO}/releases/download/{tag}/{n}','size':(dist_dir/n).stat().st_size if (dist_dir/n).exists() else 0} for n in names]; "
        "manifest={'version':ver,'tag_name':tag,'published_at':str(top.get('date') or ''),'html_url':f'https://github.com/{GITHUB_REPO}/releases/tag/{tag}','release_notes':'\\n'.join(notes),'assets':assets}; "
        "(app_root/'latest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\\n',encoding='utf-8')"
    )
    subprocess.run([str(venv_py), "-c", code, APP_VERSION], cwd=str(APP_ROOT), env=env, check=True)
    print(f"  Updated manifest: {APP_ROOT / 'latest.json'}")


def main() -> None:
    venv_py, env = ensure_clean_build_env()
    run_pyinstaller(venv_py, env)
    compile_uninstaller()
    build_payload_and_setup()
    build_portable_zip()
    build_source_zip()
    write_latest_manifest(venv_py, env)
    print("RELEASE BUILD COMPLETE!")


if __name__ == "__main__":
    main()
