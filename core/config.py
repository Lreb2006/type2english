from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List

APP_VERSION = "1.2.1"
IS_FROZEN = bool(getattr(sys, "frozen", False))
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
EXE_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else BUNDLE_DIR
APP_DIR = BUNDLE_DIR

if (EXE_DIR / "portable.flag").exists():
    DATA_DIR = EXE_DIR / "data"
elif IS_FROZEN:
    if sys.platform == "win32":
        DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Type2English" / "data"
    elif sys.platform == "darwin":
        DATA_DIR = Path.home() / "Library" / "Application Support" / "Type2English" / "data"
    else:
        DATA_DIR = Path.home() / ".local" / "share" / "Type2English" / "data"
elif sys.platform == "darwin" and not (BUNDLE_DIR / ".git").exists():
    # Installed macOS source bundle stores user state outside app/ so updates keep config & history
    DATA_DIR = Path.home() / "Library" / "Application Support" / "Type2English" / "data"
else:
    DATA_DIR = EXE_DIR / "data"

AUDIO_CACHE_DIR = DATA_DIR / "audio_cache"
CONFIG_PATH = DATA_DIR / "config.json"
HISTORY_DB_PATH = DATA_DIR / "history.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
AUDIO_CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _migrate_legacy_mac_data() -> None:
    if sys.platform != "darwin":
        return
    legacy_dir = Path.home() / "Library" / "Application Support" / "Type2English" / "app" / "data"
    if not legacy_dir.is_dir() or legacy_dir.resolve() == DATA_DIR.resolve():
        return
    for fname in ("config.json", "history.db"):
        src = legacy_dir / fname
        dst = DATA_DIR / fname
        if src.is_file() and not dst.exists():
            try:
                shutil.copy2(src, dst)
            except Exception:
                pass


_migrate_legacy_mac_data()

DEFAULT_AQ_KEY = ""

API_PROVIDERS: List[Dict[str, str]] = [
    {
        "id": "google_gtx",
        "name": "谷歌翻译（极速直连 · 免密钥）",
        "base_url": "https://translate.googleapis.com",
        "model": "nmt",
    },
    {
        "id": "google_cloud_v2",
        "name": "Google Cloud Translation 官方 API（v2 密钥）",
        "base_url": "https://translation.googleapis.com/language/translate/v2",
        "model": "nmt",
    },
    {
        "id": "vertex_express",
        "name": "Google Vertex Express（AQ. 密钥）",
        "base_url": "https://aiplatform.googleapis.com/v1",
        "model": "gemini-2.5-flash",
    },
    {
        "id": "gemini_aistudio",
        "name": "Google AI Studio（AIza 密钥）",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "model": "gemini-2.5-flash",
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
    },
    {
        "id": "openai_compat",
        "name": "OpenAI / 兼容接口",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
    },
]


@dataclass
class AppConfig:
    config_version: int = 6

    # Translation backend (default: resilient Google Translate multi-endpoint)
    api_provider: str = "google_gtx"
    api_base_url: str = "https://translate.googleapis.com"
    api_key: str = ""
    api_model: str = "nmt"
    enable_fallback: bool = True

    # Timing & Interaction
    pause_delay_sec: float = 0.45
    auto_hide_sec: float = 12.0
    edge_semi_hide: bool = True
    paused: bool = False
    pinned: bool = False
    commit_mode: str = "auto"  # "auto" (自动+手动) or "manual" (仅手动按快捷键或断句按钮)
    commit_hotkey: str = "Alt+Z"
    show_grammar: bool = True
    card_docked_edge: str = ""
    auto_start: bool = False

    # Updates
    auto_check_update: bool = True
    skipped_update_version: str = ""
    last_seen_version: str = ""

    # Position memory (-1 means smart default corner/edge)
    orb_x: int = -1
    orb_y: int = -1
    card_x: int = -1
    card_y: int = -1

    # TTS & Anki
    auto_tts: bool = False
    tts_voice: str = "en-US-AvaMultilingualNeural"
    tts_volume: int = 80
    anki_url: str = "http://127.0.0.1:8765"
    anki_deck: str = "敲敲英语"
    anki_attach_audio: bool = True

    # Privacy filtering
    ignored_processes: List[str] = field(
        default_factory=lambda: [
            "1password.exe",
            "keepass.exe",
            "keepassxc.exe",
            "bitwarden.exe",
            "credentialuibroker.exe",
        ]
    )

    @property
    def tts_enabled(self) -> bool:
        return self.auto_tts

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls) -> "AppConfig":
        if not CONFIG_PATH.exists():
            cfg = cls()
            cfg.save()
            return cfg
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if "ai_preset_name" in raw or "api_provider" not in raw:
                cfg = cls()
                cfg.save()
                return cfg

            valid_keys = set(cls.__dataclass_fields__.keys())
            filtered = {k: v for k, v in raw.items() if k in valid_keys}
            cfg = cls(**filtered)

            # One-time v2/v3 migration: switch unenabled AQ default from 'auto' to fast 'google_gtx',
            # and bump auto_hide_sec from 5.0 -> 12.0 so card doesn't vanish too quickly.
            ver = int(raw.get("config_version", 1))
            if ver < 2:
                if cfg.api_provider == "auto" and (not cfg.api_key or cfg.api_key.startswith("AQ.")):
                    cfg.api_provider = "google_gtx"
                    cfg.api_base_url = "https://translate.googleapis.com"
                    cfg.api_model = "nmt"
            if ver < 3:
                if abs(cfg.auto_hide_sec - 5.0) < 0.01:
                    cfg.auto_hide_sec = 12.0
                cfg.config_version = 3
            if ver < 4:
                cfg.config_version = 4
            if ver < 5:
                if abs(cfg.pause_delay_sec - 1.1) < 0.01 or abs(cfg.pause_delay_sec - 0.75) < 0.01:
                    cfg.pause_delay_sec = 0.45
                cfg.config_version = 5
            if ver < 6:
                if cfg.pause_delay_sec >= 1.4:
                    cfg.pause_delay_sec = 0.45
                cfg.config_version = 6
                cfg.save()

            return cfg
        except Exception:
            cfg = cls()
            cfg.save()
            return cfg
