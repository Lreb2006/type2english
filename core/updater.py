from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from core.config import APP_DIR, APP_VERSION, DATA_DIR, EXE_DIR, IS_FROZEN

GITHUB_REPO = "Lreb2006/type2english"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_REPO}"
GITHUB_RELEASES_URL = f"{GITHUB_REPO_URL}/releases"
GITHUB_LATEST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RAW_LATEST_MANIFEST_URL = f"https://raw.githubusercontent.com/{GITHUB_REPO}/main/latest.json"
CDN_LATEST_MANIFEST_URL = f"https://cdn.jsdelivr.net/gh/{GITHUB_REPO}@main/latest.json"
GITHUB_WEB_LATEST_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"

BUILTIN_CHANGELOG: List[Dict[str, Any]] = [
    {
        "version": "v1.2.1",
        "date": "2026-12-05",
        "title": "新增跨平台开机自动启动（Windows / macOS）",
        "items": [
            "[新增] 支持应用内一键开启/关闭「开机自动启动」（Windows 写入当前用户启动项 HKCU\\...\\Run，macOS 生成 LaunchAgents 配置），可在「设置 → 常规设置」或系统托盘右键菜单随时切换。",
            "[优化] 开机自启自动附带 --autostart 参数，登录桌面后静默驻留屏幕角落小图标，不弹出大浮窗打扰；源码模式优先使用 pythonw.exe 避免黑框。",
            "[修复] 同步更新 Windows 安装向导与卸载程序，完整兼容带 --autostart 参数的自启注册表项清理。",
        ],
    },
    {
        "version": "v1.2.0",
        "date": "2026-12-02",
        "title": "瘦身纯净构建（移除 Anaconda 依赖）与 macOS 全流程适配",
        "items": [
            "[优化] Windows 发行构建切换至纯净 CPython 3.12 + PySide6-Essentials 隔离环境，配合自定义 NLTK hook 消除全部开发机 Anaconda 无关依赖，安装包大幅瘦身。",
            "[修复] 修复 macOS 源码安装脚本对 ZIP 根目录与仓库 installer/ 布局的路径识别，支持中文及含空格路径。",
            "[新增] macOS 新增独立 .app / .dmg 构建流程（含 Apple Developer ID 签名、Hardened Runtime、公证与 stapling 验证步骤），普通用户无需配置 Python 环境。",
            "[修复] 补齐 macOS 前台应用排除（ignored_processes）、AXSubrole/IsSecureEventInputEnabled 密码框拦截、辅助功能权限缺失引导与自动恢复、以及 arm64/x86_64 Objective-C ABI 兼容。",
            "[优化] 更新器兼容架构区分与 DMG 引导升级，严禁直接篡改已签名 macOS .app 内部文件，同时完整保留用户配置与历史记录。",
            "[修复] 增强思源笔记等 Electron / Chromium 长文档编辑器适配（新增 WM_GETOBJECT 唤醒、TextPattern2/行级/光标窗口回退、零宽字符清理，以及思源未开辅助功能时的清晰引导提示）。",
        ],
    },
    {
        "version": "v1.1.1",
        "date": "2026-12-02",
        "title": "关闭 TTS 预加载与修复音频杂音问题",
        "items": [
            "[优化] 彻底关闭翻译过程中的后台 TTS 语音预加载（prefetch_async），避免尚未翻译完成时提前拉取产生异常声音。",
            "[优化] 自动朗读严格限定在「确认断句」完成后触发，不再对停顿中间态自动朗读；点击顶栏 🔊 仍可随时按需朗读。",
            "[修复] TTS 音频缓存改为 .mp3.part 原子写入与播放序号（_play_seq）校验，防止中断写入或过期请求产生杂音。",
        ],
    },
    {
        "version": "v1.1.0",
        "date": "2026-12-01",
        "title": "翻译防限流容灾、断句热键底层修复与内置热更新",
        "items": [
            "[修复] 谷歌翻译 gtx 节点触发 HTTP 429 限流导致一直显示「···」不出译文：新增多节点容灾切换（tw-ob → clients5 → dict-chrome-ex → gtx）与 120s 冷却机制，并增加国内免代理有道移动端保底。",
            "[修复] 网络失败时不再无限卡在「···」，新增明确错误提示与点「断句」重试；消除 70ms 异步断句二次重复入库竞态。",
            "[修复] Windows 底层键盘钩子（WH_KEYBOARD_LL）完整接入断句热键，即使 Alt+Z 被显卡覆盖层占用仍能触发，并在设置界面显示热键冲突提醒。",
            "[修复] 自动将旧配置停顿阈值（≥1.4s）迁移至默认 0.45s，输入停顿响应更迅速。",
            "[新增]「关于与更新」标签页、内置更新与修复日志、启动后台检查新版及应用内一键热更新。",
        ],
    },
    {
        "version": "v1.0.0",
        "date": "2026-12-01",
        "title": "首个正式发行版（Windows + macOS）",
        "items": [
            "[特性] Win11 原生 DWM Acrylic 白色磨砂毛玻璃单浮窗与 macOS Vibrancy 兼容。",
            "[特性] 两阶段实时打字追踪与「自动+手动 / 仅手动断句」双模式设置。",
            "[特性] 本地 NLTK 词性句法拆解（主谓宾定状补、从句与常用词组）及点击查词与近义词变形替换。",
            "[特性] Edge-TTS 后台预加载、AnkiConnect 同步、桌面贴边收起与图钉置顶常驻。",
        ],
    },
]


def parse_semver(ver: str) -> Tuple[int, int, int]:
    clean = (ver or "").strip().lstrip("vV")
    nums = [int(x) for x in re.findall(r"\d+", clean)[:3]]
    while len(nums) < 3:
        nums.append(0)
    return nums[0], nums[1], nums[2]


def _norm_mac_arch(machine_str: str = "") -> str:
    m = (machine_str or platform.machine() or "").strip().lower()
    if m in ("arm64", "aarch64"):
        return "arm64"
    return "x86_64"


def detect_install_mode(
    *,
    is_frozen: Optional[bool] = None,
    platform_str: Optional[str] = None,
    machine_str: Optional[str] = None,
    exe_dir: Optional[Path] = None,
    app_dir: Optional[Path] = None,
) -> str:
    frozen = IS_FROZEN if is_frozen is None else bool(is_frozen)
    plat = platform_str or sys.platform
    ed = exe_dir or EXE_DIR
    ad = app_dir or APP_DIR

    if frozen:
        if plat == "win32":
            return "win_portable" if (ed / "portable.flag").exists() else "win_setup"
        if plat == "darwin":
            return f"mac_dmg_{_norm_mac_arch(machine_str or '')}"
        return "source_patch"
    if plat == "darwin":
        arch = _norm_mac_arch(machine_str or "")
        # Legacy v1.1.1 macOS users ran source mode inside Application Support/Type2English/app
        if "application support/type2english/app" in ad.as_posix().lower() and not (ad / ".git").exists():
            return f"mac_legacy_{arch}"
    return "source_patch"


def install_mode_label(mode: str) -> str:
    return {
        "win_setup": "Windows 安装版 (热更新包)",
        "win_portable": "Windows 绿色便携版 (热更新覆盖)",
        "mac_dmg_arm64": "macOS 独立应用 Apple Silicon (arm64 DMG)",
        "mac_dmg_x86_64": "macOS 独立应用 Intel (x86_64 DMG)",
        "mac_legacy_arm64": "macOS 旧版源码安装 → 升级 Apple Silicon (arm64 DMG)",
        "mac_legacy_x86_64": "macOS 旧版源码安装 → 升级 Intel (x86_64 DMG)",
        "source_patch": "源码开发版 (轻量源码更新包)",
    }.get(mode, mode)


def format_builtin_changelog() -> str:
    blocks: List[str] = []
    for entry in BUILTIN_CHANGELOG:
        lines = [f"{entry['version']}  ({entry['date']}) — {entry['title']}"]
        for item in entry["items"]:
            lines.append(f"  • {item}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


@dataclass
class UpdateInfo:
    has_update: bool
    latest_version: str
    current_version: str
    published_at: str
    release_notes: str
    html_url: str
    asset_name: str
    asset_url: str
    asset_size: int
    install_mode: str


class AppUpdater:
    """Checks GitHub Releases for new versions, downloads verified assets, and hot-applies updates."""

    def __init__(self) -> None:
        self.updates_dir = DATA_DIR / "updates"
        self.updates_dir.mkdir(parents=True, exist_ok=True)
        self._headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Type2English/{APP_VERSION}",
        }

    def _select_asset(self, assets: List[Dict[str, Any]], mode: str) -> Tuple[str, str, int]:
        def _find(pred: Callable[[str], bool]) -> Optional[Dict[str, Any]]:
            for a in assets:
                name = str(a.get("name") or "")
                if pred(name):
                    return a
            return None

        chosen: Optional[Dict[str, Any]] = None
        if mode == "win_setup":
            chosen = _find(lambda n: "Setup" in n and n.lower().endswith(".exe"))
        elif mode == "win_portable":
            chosen = _find(lambda n: "Portable" in n and n.lower().endswith(".zip"))
        elif mode in ("mac_dmg_arm64", "mac_legacy_arm64"):
            chosen = _find(lambda n: n.lower().endswith(".dmg") and ("arm64" in n.lower() or "universal" in n.lower()))
            if not chosen and mode == "mac_legacy_arm64":
                chosen = _find(lambda n: ("Source" in n or "macOS" in n) and n.lower().endswith(".zip"))
        elif mode in ("mac_dmg_x86_64", "mac_legacy_x86_64"):
            chosen = _find(lambda n: n.lower().endswith(".dmg") and ("x86_64" in n.lower() or "universal" in n.lower()))
            if not chosen and mode == "mac_legacy_x86_64":
                chosen = _find(lambda n: ("Source" in n or "macOS" in n) and n.lower().endswith(".zip"))
        else:
            chosen = _find(lambda n: "Source" in n and n.lower().endswith(".zip"))
            if not chosen:
                chosen = _find(lambda n: "macOS" in n and n.lower().endswith(".zip"))

        if not chosen:
            return "", "", 0
        return (
            str(chosen.get("name") or ""),
            str(chosen.get("browser_download_url") or ""),
            int(chosen.get("size") or 0),
        )

    @staticmethod
    def _build_default_assets(tag: str) -> List[Dict[str, Any]]:
        ver = tag.lstrip("vV")
        names = (
            f"Type2English-Setup-v{ver}-win64.exe",
            f"Type2English-Portable-v{ver}-win64.zip",
            f"Type2English-v{ver}-macos-arm64.dmg",
            f"Type2English-v{ver}-macos-x86_64.dmg",
            f"Type2English-Source-v{ver}.zip",
            f"Type2English-v{ver}-macOS.zip",
        )
        return [
            {
                "name": name,
                "browser_download_url": f"{GITHUB_RELEASES_URL}/download/{tag}/{name}",
                "size": 0,
            }
            for name in names
        ]

    @staticmethod
    def _fetch_json(url: str, headers: Dict[str, str], trust_env: bool) -> Tuple[Optional[Dict[str, Any]], str]:
        try:
            with httpx.Client(
                timeout=5.5,
                trust_env=trust_env,
                follow_redirects=True,
                headers=headers,
            ) as client:
                r = client.get(url)
                if r.status_code == 200:
                    payload = r.json()
                    if isinstance(payload, dict):
                        return payload, ""
                    return None, "响应格式无效"
                return None, f"HTTP {r.status_code}"
        except Exception as exc:
            return None, str(exc)

    def _query_latest_metadata(self) -> Tuple[Optional[Dict[str, Any]], str]:
        """
        Zero-403 4-tier metadata waterfall:
        1) raw.githubusercontent.com/.../latest.json
        2) cdn.jsdelivr.net/gh/.../latest.json (proxy-free CDN)
        3) github.com/.../releases/latest (Accept: application/json, never hits api.github.com quota)
        4) api.github.com/.../releases/latest (last-resort fallback)
        """
        ua = {"User-Agent": f"Type2English/{APP_VERSION}", "Cache-Control": "no-cache"}
        attempts = [
            (RAW_LATEST_MANIFEST_URL, ua, (True, False)),
            (CDN_LATEST_MANIFEST_URL, ua, (False, True)),
            (GITHUB_WEB_LATEST_URL, {**ua, "Accept": "application/json"}, (True, False)),
            (GITHUB_LATEST_API, self._headers, (True, False)),
        ]
        last_err = ""
        for url, hdrs, env_modes in attempts:
            for trust_env in env_modes:
                payload, err = self._fetch_json(url, hdrs, trust_env)
                if payload and (payload.get("tag_name") or payload.get("version")):
                    return payload, ""
                if err:
                    last_err = err
        return None, last_err

    def check_for_update(self, current_version: Optional[str] = None) -> Tuple[bool, str, Optional[UpdateInfo]]:
        mode = detect_install_mode()
        cur_ver = (current_version or APP_VERSION).strip()
        data, last_err = self._query_latest_metadata()

        if not isinstance(data, dict):
            return False, f"检查更新失败：{last_err or '无法连接更新服务器'}", None

        raw_tag = str(data.get("tag_name") or data.get("version") or "").strip()
        latest_ver = raw_tag.lstrip("vV") or cur_ver
        tag = f"v{latest_ver}"
        cur_tuple = parse_semver(cur_ver)
        latest_tuple = parse_semver(latest_ver)
        has_update = latest_tuple > cur_tuple

        notes = str(data.get("release_notes") or data.get("body") or "").strip()
        published = str(data.get("published_at") or "")[:10]
        html_url = str(data.get("html_url") or f"{GITHUB_RELEASES_URL}/tag/{tag}")
        assets = data.get("assets") or self._build_default_assets(tag)
        asset_name, asset_url, asset_size = self._select_asset(assets, mode)

        if not notes and latest_ver == APP_VERSION:
            notes = format_builtin_changelog()
        elif not notes:
            notes = (
                f"检测到 GitHub 最新版本 {tag}，点击上方链接查看完整发布说明，或直接点击下方一键热更新。\n\n"
                + format_builtin_changelog()
            )

        info = UpdateInfo(
            has_update=has_update,
            latest_version=latest_ver,
            current_version=cur_ver,
            published_at=published,
            release_notes=notes,
            html_url=html_url,
            asset_name=asset_name,
            asset_url=asset_url,
            asset_size=asset_size,
            install_mode=mode,
        )
        if has_update:
            return True, f"发现新版本 v{latest_ver}（当前 v{cur_ver}）", info
        return True, f"当前已是最新版本 v{cur_ver}", info

    def download_and_stage(
        self,
        info: UpdateInfo,
        on_progress: Optional[Callable[[int, int], None]] = None,
    ) -> Tuple[bool, str, Optional[Path]]:
        if not info.asset_url or not info.asset_name:
            return False, "未找到适配当前系统的更新包，请前往 Releases 页面手动下载。", None

        target_path = self.updates_dir / info.asset_name
        part_path = self.updates_dir / f"{info.asset_name}.part"
        candidate_urls = [
            (info.asset_url, True),
            (info.asset_url, False),
            (f"https://ghfast.top/{info.asset_url}", False),
        ]

        last_err = ""
        downloaded_ok = False
        for url, trust_env in candidate_urls:
            try:
                if part_path.exists():
                    part_path.unlink()
                with httpx.Client(
                    timeout=httpx.Timeout(12.0, read=60.0),
                    trust_env=trust_env,
                    follow_redirects=True,
                    headers={"User-Agent": f"Type2English/{APP_VERSION}"},
                ) as client:
                    with client.stream("GET", url) as resp:
                        if resp.status_code != 200:
                            last_err = f"HTTP {resp.status_code}"
                            continue
                        total = int(resp.headers.get("content-length") or info.asset_size or 0)
                        done = 0
                        with open(part_path, "wb") as fh:
                            for chunk in resp.iter_bytes(chunk_size=65536):
                                if not chunk:
                                    continue
                                fh.write(chunk)
                                done += len(chunk)
                                if on_progress:
                                    on_progress(done, total)

                if not part_path.exists():
                    continue
                size_got = part_path.stat().st_size
                if size_got < 1024 or (info.asset_size > 0 and size_got != info.asset_size):
                    last_err = f"文件大小校验失败 ({size_got} / {info.asset_size})"
                    continue

                with open(part_path, "rb") as fh:
                    magic = fh.read(16)
                lower_name = info.asset_name.lower()
                if lower_name.endswith(".exe") and not magic.startswith(b"MZ"):
                    last_err = "安装包头校验失败（非有效 EXE）"
                    continue
                if lower_name.endswith(".zip") and not magic.startswith(b"PK\x03\x04"):
                    last_err = "压缩包头校验失败（非有效 ZIP）"
                    continue
                if lower_name.endswith(".dmg") and (
                    size_got < 1024 * 1024
                    or magic.lstrip().lower().startswith((b"<!doctype", b"<html", b"<?xml"))
                ):
                    last_err = "镜像校验失败（非有效 DMG 文件）"
                    continue

                if target_path.exists():
                    target_path.unlink()
                part_path.replace(target_path)
                downloaded_ok = True
                break
            except Exception as exc:
                last_err = str(exc)

        if not downloaded_ok:
            if part_path.exists():
                try:
                    part_path.unlink()
                except Exception:
                    pass
            return False, f"下载更新包失败：{last_err or '网络异常'}", None

        return True, f"下载完成：{info.asset_name}", target_path

    @staticmethod
    def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_root = dest_dir.resolve()
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.infolist():
                rel = Path(member.filename)
                if rel.is_absolute() or ".." in rel.parts:
                    continue
                out_path = (dest_root / rel).resolve()
                if out_path != dest_root and not out_path.is_relative_to(dest_root):
                    continue
                zf.extract(member, dest_root)

    def apply_staged_update(self, info: UpdateInfo, staged_path: Path) -> Tuple[bool, str]:
        if not staged_path.exists():
            return False, "找不到已下载的更新文件。"

        mode = info.install_mode
        if mode.startswith("mac_dmg") or staged_path.suffix.lower() == ".dmg":
            # Never mutate files inside a signed macOS .app bundle; mount full signed DMG and let user drag-replace.
            try:
                dl_dir = Path.home() / "Downloads"
                final_dmg = staged_path
                if dl_dir.is_dir():
                    dst_dmg = dl_dir / staged_path.name
                    try:
                        shutil.copy2(staged_path, dst_dmg)
                        final_dmg = dst_dmg
                    except Exception:
                        pass
                subprocess.Popen(["/usr/bin/open", str(final_dmg)])
                subprocess.Popen(["/usr/bin/open", "/Applications"])
                return (
                    True,
                    "已打开新版 DMG 安装镜像与「应用程序」文件夹：请将 敲敲英语 Type2English.app 拖入 Applications 覆盖升级（个人设置与历史记录自动保留），旧版本即将退出...",
                )
            except Exception as exc:
                return False, f"打开 macOS DMG 更新镜像失败：{exc}"

        if mode == "win_setup":
            try:
                creation = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(
                    subprocess, "DETACHED_PROCESS", 0x00000008
                )
                subprocess.Popen(
                    [str(staged_path), "--silent", "--no-shortcuts", f"--dir={EXE_DIR}"],
                    cwd=str(staged_path.parent),
                    creationflags=creation,
                )
                return True, "正在启动热更新安装程序，应用即将重启..."
            except Exception as exc:
                return False, f"启动更新安装程序失败：{exc}"

        if mode == "win_portable":
            try:
                extract_dir = self.updates_dir / "extracted_portable"
                self._safe_extract_zip(staged_path, extract_dir)
                src_root = extract_dir / "Type2English"
                if not (src_root / "Type2English.exe").exists():
                    found = list(extract_dir.rglob("Type2English.exe"))
                    if not found:
                        return False, "便携更新包内未找到 Type2English.exe"
                    src_root = found[0].parent

                pid = os.getpid()
                ps_script = self.updates_dir / "apply_portable.ps1"
                target_exe = EXE_DIR / "Type2English.exe"
                ps_content = f"""$ErrorActionPreference = 'SilentlyContinue'
for ($i = 0; $i -lt 60; $i++) {{
    if (-not (Get-Process -Id {pid} -ErrorAction SilentlyContinue)) {{ break }}
    Start-Sleep -Milliseconds 250
}}
Start-Sleep -Milliseconds 300
Copy-Item -Path "{src_root}\\*" -Destination "{EXE_DIR}" -Recurse -Force
if (Test-Path "{target_exe}") {{
    Start-Process -FilePath "{target_exe}" -WorkingDirectory "{EXE_DIR}"
}}
"""
                ps_script.write_text(ps_content, encoding="utf-8")
                creation = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(
                    subprocess, "DETACHED_PROCESS", 0x00000008
                )
                subprocess.Popen(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_script)],
                    cwd=str(self.updates_dir),
                    creationflags=creation,
                )
                return True, "更新已就绪，正在平滑替换文件并重启..."
            except Exception as exc:
                return False, f"应用便携版热更新失败：{exc}"

        # source_patch / mac_patch: cleanly replace code/assets over APP_DIR without touching .venv or data
        try:
            extract_dir = self.updates_dir / "extracted_src"
            self._safe_extract_zip(staged_path, extract_dir)
            src_root = extract_dir / "Type2English-Source"
            if not (src_root / "main.py").exists():
                src_root = extract_dir / "Type2English-macOS"
            if not (src_root / "main.py").exists():
                found = list(extract_dir.rglob("main.py"))
                if not found:
                    return False, "源码热更新包内未找到 main.py"
                src_root = found[0].parent

            for fname in ("main.py", "requirements.txt", "README.md"):
                sp = src_root / fname
                if sp.is_file():
                    shutil.copy2(sp, APP_DIR / fname)

            for dname in ("core", "ui", "assets", "installer", "scripts"):
                sd = src_root / dname
                if sd.is_dir():
                    shutil.copytree(sd, APP_DIR / dname, dirs_exist_ok=True)

            if sys.platform == "win32":
                creation = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(
                    subprocess, "DETACHED_PROCESS", 0x00000008
                )
                subprocess.Popen(
                    [sys.executable, str(APP_DIR / "main.py")],
                    cwd=str(APP_DIR),
                    creationflags=creation,
                )
            else:
                subprocess.Popen(
                    [sys.executable, str(APP_DIR / "main.py")],
                    cwd=str(APP_DIR),
                    start_new_session=True,
                )
            return True, "热更新完成，正在重启应用..."
        except Exception as exc:
            return False, f"应用源码热更新失败：{exc}"
