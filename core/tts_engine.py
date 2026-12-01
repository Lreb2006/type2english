from __future__ import annotations

import asyncio
import ctypes
import hashlib
import queue
import re
import threading
from pathlib import Path
from typing import Optional

import edge_tts

from core.config import AUDIO_CACHE_DIR, AppConfig

winmm = ctypes.windll.winmm


class TTSEngine:
    """
    Asynchronous Microsoft Edge Neural TTS engine with local MP3 disk cache
    and dedicated Win32 MCI playback thread (zero external audio DLL dependencies).
    """

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._play_queue: "queue.Queue[Optional[TupleItem]]" = queue.Queue()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._audio_worker, name="T2E-TTSWorker", daemon=True)
        self._thread.start()

    def speak(self, text: str, force: bool = False) -> None:
        if not text or not text.strip():
            return
        if not force and not self.config.tts_enabled:
            return
        clean = self._clean_tts_text(text)
        if not clean:
            return
        # Drop stale queued items so rapid typing always speaks the latest phrase
        while not self._play_queue.empty():
            try:
                self._play_queue.get_nowait()
            except queue.Empty:
                break
        self._play_queue.put((clean, self.config.tts_voice, self.config.tts_volume))

    def stop(self) -> None:
        self._stop_event.set()
        self._play_queue.put(None)

    @staticmethod
    def _clean_tts_text(text: str) -> str:
        t = re.sub(r"\s+", " ", text).strip()
        return t[:260]

    def get_cache_path(self, text: str, voice: Optional[str] = None) -> Path:
        v = voice or self.config.tts_voice
        digest = hashlib.md5(f"{v}::{text.strip().lower()}".encode("utf-8")).hexdigest()
        return AUDIO_CACHE_DIR / f"tts_{digest}.mp3"

    def ensure_audio_file(self, text: str, voice: Optional[str] = None) -> Optional[Path]:
        """Generate or retrieve cached MP3 file synchronously (safe to call from worker threads)."""
        clean = self._clean_tts_text(text)
        if not clean:
            return None
        v = voice or self.config.tts_voice
        out_path = self.get_cache_path(clean, v)
        if out_path.exists() and out_path.stat().st_size > 256:
            return out_path

        try:
            async def _gen() -> None:
                comm = edge_tts.Communicate(clean, v)
                await comm.save(str(out_path))

            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(_gen())
            finally:
                loop.close()

            if out_path.exists() and out_path.stat().st_size > 256:
                return out_path
        except Exception:
            pass
        return None

    @staticmethod
    def _mci(cmd: str) -> int:
        buf = ctypes.create_unicode_buffer(256)
        return winmm.mciSendStringW(cmd, buf, 255, 0)

    def _audio_worker(self) -> None:
        alias = "t2e_voice"
        while not self._stop_event.is_set():
            item = self._play_queue.get()
            if item is None or self._stop_event.is_set():
                break
            text, voice, volume = item
            mp3_path = self.ensure_audio_file(text, voice)
            if mp3_path and mp3_path.exists():
                self._mci(f"close {alias}")
                safe_path = str(mp3_path.resolve())
                if self._mci(f'open "{safe_path}" type mpegvideo alias {alias}') == 0:
                    mci_vol = max(0, min(1000, int(volume) * 10))
                    self._mci(f"setaudio {alias} volume to {mci_vol}")
                    self._mci(f"play {alias}")
        self._mci("close t2e_voice")


TupleItem = tuple[str, str, int]
