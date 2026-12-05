from __future__ import annotations

import plistlib
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from core.config import BUNDLE_DIR, IS_FROZEN

WIN_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
WIN_RUN_VALUE_NAME = "Type2English"
MAC_PLIST_LABEL = "com.type2english.app"
MAC_PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{MAC_PLIST_LABEL}.plist"


def is_autostart_supported(platform_str: Optional[str] = None) -> bool:
    """Return True on desktop platforms with native per-user auto-start support."""
    plat = (platform_str or sys.platform).lower()
    return plat in ("win32", "darwin")


def _resolve_launch_paths(
    *,
    is_frozen: Optional[bool] = None,
    executable: Optional[Path] = None,
    main_script: Optional[Path] = None,
) -> Tuple[bool, Path, Path]:
    frozen = IS_FROZEN if is_frozen is None else bool(is_frozen)
    exe_path = Path(executable) if executable is not None else Path(sys.executable).resolve()
    script_path = Path(main_script) if main_script is not None else (BUNDLE_DIR / "main.py").resolve()
    return frozen, exe_path, script_path


def _prefer_pythonw(exe_path: Path) -> Path:
    if exe_path.name.lower() == "python.exe":
        sibling = exe_path.with_name("pythonw.exe")
        if sibling.exists():
            return sibling
    return exe_path


def build_windows_command(
    *,
    is_frozen: Optional[bool] = None,
    executable: Optional[Path] = None,
    main_script: Optional[Path] = None,
) -> str:
    """Build the HKCU Run command string with --autostart for silent boot launch."""
    frozen, exe_path, script_path = _resolve_launch_paths(
        is_frozen=is_frozen,
        executable=executable,
        main_script=main_script,
    )
    if frozen:
        return f'"{exe_path}" --autostart'
    py_exe = _prefer_pythonw(exe_path)
    return f'"{py_exe}" "{script_path}" --autostart'


def build_macos_plist_payload(
    *,
    is_frozen: Optional[bool] = None,
    executable: Optional[Path] = None,
    main_script: Optional[Path] = None,
    label: str = MAC_PLIST_LABEL,
) -> Dict[str, Any]:
    """Build a per-user LaunchAgents plist dictionary with RunAtLoad and --autostart."""
    frozen, exe_path, script_path = _resolve_launch_paths(
        is_frozen=is_frozen,
        executable=executable,
        main_script=main_script,
    )
    payload: Dict[str, Any] = {
        "Label": label,
        "RunAtLoad": True,
        "ProcessType": "Interactive",
    }
    if frozen:
        payload["ProgramArguments"] = [exe_path.as_posix(), "--autostart"]
    else:
        payload["ProgramArguments"] = [exe_path.as_posix(), script_path.as_posix(), "--autostart"]
        payload["WorkingDirectory"] = script_path.parent.as_posix()
    return payload


def is_autostart_enabled(
    *,
    platform_str: Optional[str] = None,
    win_value_name: str = WIN_RUN_VALUE_NAME,
    mac_plist_path: Optional[Path] = None,
) -> bool:
    """Check whether auto-start is currently registered for the current user."""
    plat = (platform_str or sys.platform).lower()
    if plat == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, win_value_name)
                return bool(str(val or "").strip())
        except FileNotFoundError:
            return False
        except Exception:
            return False
    if plat == "darwin":
        plist_path = Path(mac_plist_path) if mac_plist_path is not None else MAC_PLIST_PATH
        return plist_path.is_file()
    return False


def set_autostart_enabled(
    enabled: bool,
    *,
    platform_str: Optional[str] = None,
    win_value_name: str = WIN_RUN_VALUE_NAME,
    mac_plist_path: Optional[Path] = None,
    is_frozen: Optional[bool] = None,
    executable: Optional[Path] = None,
    main_script: Optional[Path] = None,
) -> Tuple[bool, str]:
    """Enable or disable per-user auto-start on login for Windows and macOS."""
    plat = (platform_str or sys.platform).lower()
    if plat == "win32":
        try:
            import winreg

            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                if enabled:
                    cmd = build_windows_command(
                        is_frozen=is_frozen,
                        executable=executable,
                        main_script=main_script,
                    )
                    winreg.SetValueEx(key, win_value_name, 0, winreg.REG_SZ, cmd)
                    return True, "已开启开机自启"
                try:
                    winreg.DeleteValue(key, win_value_name)
                except FileNotFoundError:
                    pass
                return True, "已关闭开机自启"
        except Exception as exc:
            return False, f"设置开机自启失败：{exc}"

    if plat == "darwin":
        plist_path = Path(mac_plist_path) if mac_plist_path is not None else MAC_PLIST_PATH
        try:
            if enabled:
                plist_path.parent.mkdir(parents=True, exist_ok=True)
                payload = build_macos_plist_payload(
                    is_frozen=is_frozen,
                    executable=executable,
                    main_script=main_script,
                )
                with open(plist_path, "wb") as f:
                    plistlib.dump(payload, f)
                return True, "已开启开机自启"
            plist_path.unlink(missing_ok=True)
            return True, "已关闭开机自启"
        except Exception as exc:
            return False, f"设置开机自启失败：{exc}"

    return False, "当前系统暂不支持自动设置开机自启"
