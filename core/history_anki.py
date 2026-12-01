from __future__ import annotations

import base64
import contextlib
import html
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Tuple

import httpx

from core.config import AppConfig, HISTORY_DB_PATH
from core.tts_engine import TTSEngine


class HistoryStore:
    """Thread-safe SQLite store for confirmed sentence translations and offline Anki queue."""

    def __init__(self, db_path: Path = HISTORY_DB_PATH) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self._init_db()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sentences (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_text TEXT NOT NULL,
                    english_text TEXT NOT NULL,
                    starred INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS anki_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    deck_name TEXT NOT NULL,
                    front_html TEXT NOT NULL,
                    back_html TEXT NOT NULL,
                    audio_text TEXT DEFAULT '',
                    synced INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                """
            )

    def add_sentence(self, source_text: str, english_text: str) -> Dict[str, Any]:
        src = source_text.strip()
        eng = english_text.strip()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock, self._connect() as conn:
            last = conn.execute(
                "SELECT * FROM sentences ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if last and last["source_text"] == src and last["english_text"] == eng:
                return dict(last)

            cur = conn.execute(
                "INSERT INTO sentences (source_text, english_text, starred, created_at) VALUES (?, ?, 0, ?)",
                (src, eng, now),
            )
            row_id = cur.lastrowid

            # Keep latest 200 confirmed sentences
            conn.execute(
                """
                DELETE FROM sentences
                WHERE id NOT IN (SELECT id FROM sentences ORDER BY id DESC LIMIT 200)
                """
            )
            row = conn.execute("SELECT * FROM sentences WHERE id = ?", (row_id,)).fetchone()
            return dict(row)

    def list_recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Return confirmed sentences in chronological order (oldest -> newest)."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM sentences ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in reversed(rows)]

    def mark_starred(self, sentence_id: int) -> None:
        if sentence_id <= 0:
            return
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE sentences SET starred = 1 WHERE id = ?", (sentence_id,))

    def update_sentence_english(self, sentence_id: int, new_english: str) -> None:
        if sentence_id <= 0 or not new_english.strip():
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE sentences SET english_text = ? WHERE id = ?",
                (new_english.strip(), sentence_id),
            )

    def is_starred(self, source_text: str, english_text: str) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT starred FROM sentences WHERE source_text = ? AND english_text = ? ORDER BY id DESC LIMIT 1",
                (source_text.strip(), english_text.strip()),
            ).fetchone()
            return bool(row and row["starred"])

    def clear_history(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM sentences")

    def enqueue_anki(
        self, deck_name: str, front_html: str, back_html: str, audio_text: str, synced: int = 0
    ) -> int:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO anki_queue (deck_name, front_html, back_html, audio_text, synced, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (deck_name, front_html, back_html, audio_text, synced, now),
            )
            return int(cur.lastrowid or 0)

    def get_pending_anki(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM anki_queue WHERE synced = 0 ORDER BY id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_anki_synced(self, queue_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE anki_queue SET synced = 1 WHERE id = ?", (queue_id,))

    def pending_anki_count(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM anki_queue WHERE synced = 0").fetchone()
            return int(row[0]) if row else 0


class AnkiClient:
    """Minimal AnkiConnect client with warm frosted-paper card styling and offline queue fallback."""

    MODEL_NAME = "Type2English Minimal"
    CARD_CSS = """
    .card {
      font-family: 'Inter', 'Segoe UI Variable Display', 'PingFang SC', 'Microsoft YaHei UI', sans-serif;
      font-size: 16px;
      line-height: 1.6;
      color: #0F172A;
      background-color: #F4F6FA;
      padding: 24px;
      text-align: left;
    }
    .t2e-card {
      background: #FFFFFF;
      border: 1px solid #E2E8F0;
      border-radius: 14px;
      padding: 22px 24px;
      max-width: 600px;
      margin: 0 auto;
    }
    .t2e-zh { font-size: 15px; font-weight: 400; color: #64748B; }
    .t2e-en { font-size: 20px; font-weight: 700; color: #0F172A; margin-top: 4px; }
    hr#answer { border: none; border-top: 1px solid #E2E8F0; margin: 16px 0; }
    """

    def __init__(self, config: AppConfig, store: HistoryStore, tts: TTSEngine) -> None:
        self.config = config
        self.store = store
        self.tts = tts

    def _invoke(self, action: str, **params: Any) -> Any:
        payload = {"action": action, "version": 6, "params": params}
        with httpx.Client(timeout=3.5) as client:
            r = client.post(self.config.anki_url.strip(), json=payload)
            r.raise_for_status()
            data = r.json()
        if data.get("error"):
            raise RuntimeError(str(data["error"]))
        return data.get("result")

    def check_connection(self) -> Tuple[bool, str]:
        try:
            ver = self._invoke("version")
            return True, f"AnkiConnect v{ver} 已连接"
        except Exception:
            return False, "未检测到运行中的 Anki（请安装 AnkiConnect 插件 2055492159，未开时卡片会暂存本地队列）"

    def _ensure_model_and_deck(self, deck_name: str) -> Tuple[str, str, str]:
        self._invoke("createDeck", deck=deck_name)
        models = self._invoke("modelNames") or []
        if self.MODEL_NAME in models:
            return self.MODEL_NAME, "Front", "Back"
        try:
            self._invoke(
                "createModel",
                modelName=self.MODEL_NAME,
                inOrderFields=["Front", "Back"],
                css=self.CARD_CSS,
                cardTemplates=[
                    {
                        "Name": "Card 1",
                        "Front": '<div class="t2e-card">{{Front}}</div>',
                        "Back": '<div class="t2e-card">{{Front}}<hr id="answer">{{Back}}</div>',
                    }
                ],
            )
            return self.MODEL_NAME, "Front", "Back"
        except Exception:
            for candidate in ("Basic", "问答题", "基础"):
                if candidate in models:
                    fields = self._invoke("modelFieldNames", modelName=candidate) or []
                    if len(fields) >= 2:
                        return candidate, fields[0], fields[1]
            if models:
                fields = self._invoke("modelFieldNames", modelName=models[0]) or []
                if len(fields) >= 2:
                    return models[0], fields[0], fields[1]
            raise RuntimeError("未找到可用的 Anki 笔记类型")

    def _upload_audio(self, text: str) -> str:
        if not text or not self.config.anki_attach_audio:
            return ""
        mp3_path = self.tts.ensure_audio_file(text)
        if not mp3_path or not mp3_path.exists():
            return ""
        try:
            b64 = base64.b64encode(mp3_path.read_bytes()).decode("ascii")
            fname = f"t2e_{mp3_path.name}"
            self._invoke("storeMediaFile", filename=fname, data=b64)
            return f"[sound:{fname}]"
        except Exception:
            return ""

    def save_sentence(
        self, source_text: str, english_text: str, sentence_id: int = 0
    ) -> Tuple[bool, str]:
        src = source_text.strip()
        eng = english_text.strip()
        if not eng:
            return False, "当前还没有可收藏的英文句子"

        if sentence_id > 0:
            self.store.mark_starred(sentence_id)

        front_html = f'<div class="t2e-zh">{html.escape(src)}</div>' if src else f'<div class="t2e-en">{html.escape(eng)}</div>'
        back_html = f'<div class="t2e-en">{html.escape(eng)}</div>'
        deck = (self.config.anki_deck or "敲敲英语").strip()

        try:
            model_name, f_front, f_back = self._ensure_model_and_deck(deck)
            audio_tag = self._upload_audio(eng)
            final_back = f"{back_html}<br>{audio_tag}" if audio_tag else back_html
            note = {
                "deckName": deck,
                "modelName": model_name,
                "fields": {f_front: front_html, f_back: final_back},
                "options": {"allowDuplicate": False, "duplicateScope": "deck"},
                "tags": ["Type2English"],
            }
            try:
                self._invoke("addNote", note=note)
            except RuntimeError as re_err:
                if "duplicate" in str(re_err).lower():
                    return True, f"已存在于 Anki「{deck}」"
                raise
            self.store.enqueue_anki(deck, front_html, back_html, eng, synced=1)
            return True, f"已收藏至 Anki「{deck}」"
        except Exception:
            self.store.enqueue_anki(deck, front_html, back_html, eng, synced=0)
            return True, "Anki 未开，已存入待同步队列"

    def sync_pending(self) -> Tuple[int, int, str]:
        pending = self.store.get_pending_anki()
        if not pending:
            return 0, 0, "没有待同步的卡片"
        ok, msg = self.check_connection()
        if not ok:
            return 0, len(pending), msg

        synced = 0
        for card in pending:
            try:
                model_name, f_front, f_back = self._ensure_model_and_deck(card["deck_name"])
                audio_tag = self._upload_audio(card.get("audio_text", ""))
                final_back = f"{card['back_html']}<br>{audio_tag}" if audio_tag else card["back_html"]
                note = {
                    "deckName": card["deck_name"],
                    "modelName": model_name,
                    "fields": {f_front: card["front_html"], f_back: final_back},
                    "options": {"allowDuplicate": False, "duplicateScope": "deck"},
                    "tags": ["Type2English"],
                }
                try:
                    self._invoke("addNote", note=note)
                except RuntimeError as re_err:
                    if "duplicate" not in str(re_err).lower():
                        raise
                self.store.mark_anki_synced(card["id"])
                synced += 1
            except Exception:
                continue

        rem = len(pending) - synced
        return synced, rem, f"已同步 {synced} 张卡片" + (f"，剩余 {rem} 张" if rem else "")
