from __future__ import annotations

import asyncio
import ctypes
import hashlib
import queue
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Dict, Optional

import edge_tts

from core.config import AUDIO_CACHE_DIR, AppConfig

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

winmm = ctypes.windll.winmm if IS_WIN else None


class TTSEngine:
    """
    Cross-platform Microsoft Edge Neural TTS engine:
    - Persistent background asyncio event loop (zero per-call loop setup overhead)
    - In-flight deduplication + atomic local MP3 disk cache
    - Sequence-gated playback so stale requests never overwrite newer speech
    - Windows: native Win32 winmm MCI playback | macOS: native /usr/bin/afplay playback
    """

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._play_queue: "queue.Queue[Optional[TupleItem]]" = queue.Queue()
        self._stop_event = threading.Event()
        self._inflight_lock = threading.Lock()
        self._inflight: Dict[Path, threading.Event] = {}
        self._seq_lock = threading.Lock()
        self._play_seq = 0
        self._mac_proc: Optional[subprocess.Popen] = None

        self._async_loop = asyncio.new_event_loop()
        self._loop_ready = threading.Event()
        self._loop_thread = threading.Thread(target=self._run_async_loop, name="T2E-TTSAsync", daemon=True)
        self._loop_thread.start()
        self._loop_ready.wait(timeout=1.0)

        self._thread = threading.Thread(target=self._audio_worker, name="T2E-TTSWorker", daemon=True)
        self._thread.start()

    def _run_async_loop(self) -> None:
        asyncio.set_event_loop(self._async_loop)
        self._loop_ready.set()
        self._async_loop.run_forever()

    def speak(self, text: str, force: bool = False) -> None:
        if not text or not text.strip():
            return
        if not force and not self.config.tts_enabled:
            return
        clean = self._clean_tts_text(text)
        if not clean:
            return
        with self._seq_lock:
            self._play_seq += 1
            seq = self._play_seq
        while not self._play_queue.empty():
            try:
                self._play_queue.get_nowait()
            except queue.Empty:
                break
        self._play_queue.put((seq, clean, self.config.tts_voice, self.config.tts_volume))

    def prefetch_async(self, text: str) -> None:
        """No-op: background TTS preloading is disabled to prevent mid-translation audio glitches."""
        return

    def stop(self) -> None:
        self._stop_event.set()
        self._play_queue.put(None)
        if self._mac_proc and self._mac_proc.poll() is None:
            try:
                self._mac_proc.terminate()
            except Exception:
                pass
        try:
            self._async_loop.call_soon_threadsafe(self._async_loop.stop)
        except Exception:
            pass

    @staticmethod
    def _clean_tts_text(text: str) -> str:
        t = re.sub(r"\s+", " ", text).strip()
        return t[:260]

    def get_cache_path(self, text: str, voice: Optional[str] = None) -> Path:
        v = voice or self.config.tts_voice
        digest = hashlib.md5(f"{v}+6%::{text.strip().lower()}".encode("utf-8")).hexdigest()
        return AUDIO_CACHE_DIR / f"tts_{digest}.mp3"

    def ensure_audio_file(self, text: str, voice: Optional[str] = None) -> Optional[Path]:
        """Generate or retrieve cached MP3 file synchronously (deduplicated across threads)."""
        clean = self._clean_tts_text(text)
        if not clean:
            return None
        v = voice or self.config.tts_voice
        out_path = self.get_cache_path(clean, v)
        if out_path.exists() and out_path.stat().st_size > 256:
            return out_path

        wait_ev: Optional[threading.Event] = None
        is_owner = False
        with self._inflight_lock:
            if out_path in self._inflight:
                wait_ev = self._inflight[out_path]
            else:
                wait_ev = threading.Event()
                self._inflight[out_path] = wait_ev
                is_owner = True

        if not is_owner:
            wait_ev.wait(timeout=8.0)
            return out_path if (out_path.exists() and out_path.stat().st_size > 256) else None

        tmp_path = out_path.with_suffix(".mp3.part")
        try:
            async def _gen() -> None:
                comm = edge_tts.Communicate(clean, v, rate="+6%")
                await comm.save(str(tmp_path))

            fut = asyncio.run_coroutine_threadsafe(_gen(), self._async_loop)
            fut.result(timeout=8.0)
            if tmp_path.exists() and tmp_path.stat().st_size > 256:
                tmp_path.replace(out_path)
                return out_path
        except Exception:
            pass
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass
            with self._inflight_lock:
                self._inflight.pop(out_path, None)
            wait_ev.set()
        return None

    @staticmethod
    def _mci(cmd: str) -> int:
        if winmm is None:
            return -1
        buf = ctypes.create_unicode_buffer(256)
        return winmm.mciSendStringW(cmd, buf, 255, 0)

    def _audio_worker(self) -> None:
        alias = "t2e_voice"
        while not self._stop_event.is_set():
            item = self._play_queue.get()
            if item is None or self._stop_event.is_set():
                break
            seq, text, voice, volume = item
            mp3_path = self.ensure_audio_file(text, voice)
            with self._seq_lock:
                latest_seq = self._play_seq
            if seq != latest_seq:
                continue
            if not mp3_path or not mp3_path.exists():
                continue

            safe_path = str(mp3_path.resolve())
            if IS_WIN and winmm is not None:
                self._mci(f"close {alias}")
                if self._mci(f'open "{safe_path}" type mpegvideo alias {alias}') == 0:
                    mci_vol = max(0, min(1000, int(volume) * 10))
                    self._mci(f"setaudio {alias} volume to {mci_vol}")
                    self._mci(f"play {alias}")
            elif IS_MAC:
                if self._mac_proc and self._mac_proc.poll() is None:
                    try:
                        self._mac_proc.terminate()
                    except Exception:
                        pass
                try:
                    vol_f = max(0.0, min(1.0, float(volume) / 100.0))
                    self._mac_proc = subprocess.Popen(
                        ["/usr/bin/afplay", "-v", f"{vol_f:.2f}", safe_path],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                except Exception:
                    pass
        if IS_WIN and winmm is not None:
            self._mci(f"close {alias}")


TupleItem = tuple[int, str, str, int]
