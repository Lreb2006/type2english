from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import re
import subprocess
import sys
import threading
import time
from typing import Dict, Optional, Tuple

from PySide6.QtCore import QAbstractNativeEventFilter, QByteArray, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from core.autostart import (
    build_macos_plist_payload,
    build_windows_command,
    is_autostart_enabled,
    is_autostart_supported,
    set_autostart_enabled,
)
from core.config import APP_DIR, APP_VERSION, DATA_DIR, AppConfig
from core.grammar_analyzer import ensure_tagger_async
from core.history_anki import AnkiClient, HistoryStore
from core.input_sniffer import InputSniffer
from core.translator import Translator
from core.tts_engine import TTSEngine
from core.updater import AppUpdater, UpdateInfo
from ui.floating_ui import FrostedTranslateCard, MiniDockOrb
from ui.settings_dialog import SettingsDialog, UpdateNotifyDialog

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if IS_WIN:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    WM_T2E_SHOW_CARD = user32.RegisterWindowMessageW("WM_Type2English_ShowCard_v2")
    WM_T2E_QUIT = user32.RegisterWindowMessageW("WM_Type2English_Quit_v4")
else:
    user32 = None
    kernel32 = None
    WM_T2E_SHOW_CARD = 0
    WM_T2E_QUIT = 0

HWND_BROADCAST = 0xFFFF
WM_HOTKEY = 0x0312
HOTKEY_ID_COMMIT = 0x5432

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000

_VK_MAP: Dict[str, int] = {
    "Z": 0x5A,
    "Q": 0x51,
    "X": 0x58,
    "SPACE": 0x20,
    "F8": 0x77,
    "F9": 0x78,
}


def _parse_hotkey(spec: str) -> Optional[Tuple[int, int]]:
    clean = (spec or "").strip()
    if not clean or clean == "禁用":
        return None
    parts = [p.strip().upper() for p in clean.split("+") if p.strip()]
    if not parts:
        return None
    mods = MOD_NOREPEAT
    vk = 0
    for p in parts:
        if p == "ALT":
            mods |= MOD_ALT
        elif p in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif p == "SHIFT":
            mods |= MOD_SHIFT
        elif p in _VK_MAP:
            vk = _VK_MAP[p]
        elif len(p) == 1 and "A" <= p <= "Z":
            vk = ord(p)
    if vk == 0:
        return None
    return mods, vk


def create_tray_icon(paused: bool = False) -> QIcon:
    ico_file = APP_DIR / "assets" / "app_icon.ico"
    if not paused and ico_file.exists():
        return QIcon(str(ico_file))
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#F6F8FC"))
    p.setPen(QColor("#CBD5E1"))
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)

    p.setPen(QColor("#64748B" if paused else "#0F172A"))
    p.setFont(QFont("Inter", 20, QFont.Weight.Bold))
    p.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "EN")
    p.end()
    return QIcon(pix)


class WakeupMessageFilter(QAbstractNativeEventFilter):
    def __init__(self, on_show_card, on_commit_hotkey, on_quit_msg) -> None:
        super().__init__()
        self.on_show_card = on_show_card
        self.on_commit_hotkey = on_commit_hotkey
        self.on_quit_msg = on_quit_msg

    def nativeEventFilter(self, eventType: QByteArray | bytes, message: int) -> Tuple[bool, int]:
        if IS_WIN and eventType in (b"windows_generic_MSG", "windows_generic_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if WM_T2E_SHOW_CARD and msg.message == WM_T2E_SHOW_CARD:
                self.on_show_card()
                return True, 0
            if WM_T2E_QUIT and msg.message == WM_T2E_QUIT:
                self.on_quit_msg()
                return True, 0
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID_COMMIT:
                self.on_commit_hotkey()
                return True, 0
        return False, 0


class AsyncSignals(QObject):
    typingActivity = Signal()
    liveTyping = Signal(str)
    pauseTranslate = Signal(str)
    sentenceCommitted = Signal(str)
    hotkeyCommit = Signal()
    permissionState = Signal(bool, str)
    captureHint = Signal(str)
    translationResult = Signal(int, str, str, bool)
    wordLookupResult = Signal(int, object)
    ankiSaved = Signal(bool, str)
    apiTestResult = Signal(bool, str, object)
    ankiSyncResult = Signal(str, int)
    updateCheckResult = Signal(bool, str, object, bool)  # (ok, msg, UpdateInfo|None, is_silent)
    updateDownloadProgress = Signal(int, int)
    updateApplyResult = Signal(bool, str)


class Type2EnglishApp:
    def __init__(self, app: QApplication) -> None:
        self.app = app
        self.config = AppConfig.load()
        self.store = HistoryStore()
        self.translator = Translator(self.config)
        self.tts = TTSEngine(self.config)
        self.anki = AnkiClient(self.config, self.store, self.tts)
        self.updater = AppUpdater()

        self._req_seq = 0
        self._commit_in_flight_source = ""
        self._last_hotkey_fire_ts = 0.0
        self._settings_dlg: Optional[SettingsDialog] = None
        self._update_dlg: Optional[UpdateNotifyDialog] = None
        self._hotkey_registered = False
        self._hotkey_hwnd: int = 0
        self._hotkey_conflict = False

        self.sig = AsyncSignals()
        self.orb = MiniDockOrb(
            get_semi_hide=lambda: self.config.edge_semi_hide,
            get_paused=lambda: self.config.paused,
        )
        self.card = FrostedTranslateCard(
            get_auto_hide_sec=lambda: self.config.auto_hide_sec,
            get_pinned=lambda: self.config.pinned,
            get_show_grammar=lambda: self.config.show_grammar,
            get_commit_hotkey=lambda: self.config.commit_hotkey,
        )
        self.card.set_history(self.store.list_recent(50))

        self.sniffer = InputSniffer(
            on_live_typing=self.sig.liveTyping.emit,
            on_pause_translate=self.sig.pauseTranslate.emit,
            on_sentence_committed=self.sig.sentenceCommitted.emit,
            get_ignored_processes=lambda: self.config.ignored_processes,
            get_pause_delay_sec=lambda: self.config.pause_delay_sec,
            on_typing_activity=self.sig.typingActivity.emit,
            get_commit_mode=lambda: self.config.commit_mode,
            get_commit_hotkey=lambda: self.config.commit_hotkey,
            on_hotkey_commit=self.sig.hotkeyCommit.emit,
            on_permission_state=self.sig.permissionState.emit,
            on_capture_hint=self.sig.captureHint.emit,
        )
        self.sniffer.paused = self.config.paused

        self._connect_signals()
        self._setup_tray()
        if IS_WIN:
            self._wakeup_filter = WakeupMessageFilter(
                self.expand_card,
                self._on_global_commit_hotkey,
                self.quit_app,
            )
            self.app.installNativeEventFilter(self._wakeup_filter)

    def _connect_signals(self) -> None:
        self.sig.typingActivity.connect(self._on_typing_activity)
        self.sig.liveTyping.connect(self._on_live_typing)
        self.sig.pauseTranslate.connect(self._on_pause_translate)
        self.sig.sentenceCommitted.connect(self._on_sentence_committed)
        self.sig.hotkeyCommit.connect(self._on_global_commit_hotkey)
        self.sig.permissionState.connect(self._on_permission_state)
        self.sig.captureHint.connect(self._on_capture_hint)

        self.sig.translationResult.connect(self._on_translation_result)
        self.sig.wordLookupResult.connect(self._on_word_lookup_result)
        self.sig.ankiSaved.connect(self._on_anki_saved)
        self.sig.apiTestResult.connect(self._on_api_test_result)
        self.sig.ankiSyncResult.connect(self._on_anki_sync_result)
        self.sig.updateCheckResult.connect(self._on_update_check_result)
        self.sig.updateDownloadProgress.connect(self._on_update_download_progress)
        self.sig.updateApplyResult.connect(self._on_update_apply_result)

        self.orb.expandRequested.connect(self.expand_card)
        self.orb.settingsRequested.connect(self.open_settings)
        self.orb.togglePauseRequested.connect(self.toggle_pause)
        self.orb.toggleSemiHideRequested.connect(self._set_semi_hide)
        self.orb.quitRequested.connect(self.quit_app)
        self.orb.positionSaved.connect(self._save_orb_pos)

        self.card.commitRequested.connect(self._on_manual_commit_clicked)
        self.card.speakRequested.connect(lambda t: self.tts.speak(t, force=True))
        self.card.favoriteAnkiRequested.connect(self._save_to_anki_async)
        self.card.settingsRequested.connect(self.open_settings)
        self.card.collapseRequested.connect(self.collapse_to_orb)
        self.card.positionSaved.connect(self._save_card_pos)
        self.card.cardPlacementSaved.connect(self._save_card_placement)
        self.card.togglePinRequested.connect(self._set_pinned)
        self.card.toggleGrammarRequested.connect(self._set_show_grammar)
        self.card.wordLookupRequested.connect(self._lookup_word_async)
        self.card.sentenceEdited.connect(self._on_sentence_edited)
        self.card.openPermissionSettingsRequested.connect(self._open_mac_accessibility_settings)

    def _on_permission_state(self, trusted: bool, detail: str) -> None:
        self.card.set_permission_state(trusted, detail)

    def _on_capture_hint(self, hint: str) -> None:
        if self.orb.isVisible():
            self.orb.hide()
        if not self.card.isVisible():
            self.card.place_smartly(self.config.card_x, self.config.card_y, self.config.card_docked_edge)
        self.card.show_capture_hint(hint)

    def _open_mac_accessibility_settings(self) -> None:
        if IS_MAC:
            try:
                subprocess.Popen(
                    ["/usr/bin/open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"]
                )
            except Exception:
                pass

    def _setup_tray(self) -> None:
        icon = create_tray_icon(self.config.paused)
        self.app.setWindowIcon(icon)

        self.tray = QSystemTrayIcon(icon, self.app)
        self.tray.setToolTip("敲敲英语")

        menu = QMenu()
        act_expand = QAction("展开翻译窗", menu)
        act_expand.triggered.connect(self.expand_card)
        menu.addAction(act_expand)

        self.act_pause = QAction("恢复监听" if self.config.paused else "暂停监听", menu)
        self.act_pause.triggered.connect(self.toggle_pause)
        menu.addAction(self.act_pause)

        self.act_autostart = QAction("开机自动启动", menu)
        self.act_autostart.setCheckable(True)
        self.act_autostart.setEnabled(is_autostart_supported())
        self.act_autostart.setChecked(is_autostart_enabled() if is_autostart_supported() else False)
        self.act_autostart.triggered.connect(self._on_tray_autostart_toggled)
        menu.addAction(self.act_autostart)

        act_settings = QAction("设置...", menu)
        act_settings.triggered.connect(lambda: self.open_settings("general"))
        menu.addAction(act_settings)

        act_about = QAction(f"关于与更新 (v{APP_VERSION})...", menu)
        act_about.triggered.connect(lambda: self.open_settings("about"))
        menu.addAction(act_about)

        if IS_MAC:
            act_perm = QAction("辅助功能权限设置...", menu)
            act_perm.triggered.connect(self._open_mac_accessibility_settings)
            menu.addAction(act_perm)

        menu.addSeparator()
        act_quit = QAction("退出", menu)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _register_commit_hotkey(self) -> None:
        if not IS_WIN or user32 is None:
            return
        if self._hotkey_registered:
            try:
                user32.UnregisterHotKey(self._hotkey_hwnd or None, HOTKEY_ID_COMMIT)
            except Exception:
                pass
            self._hotkey_registered = False
            self._hotkey_hwnd = 0

        self._hotkey_conflict = False
        parsed = _parse_hotkey(self.config.commit_hotkey)
        if parsed:
            mods, vk = parsed
            try:
                hwnd = int(self.card.winId())
                if user32.RegisterHotKey(hwnd, HOTKEY_ID_COMMIT, mods, vk):
                    self._hotkey_registered = True
                    self._hotkey_hwnd = hwnd
                elif user32.RegisterHotKey(None, HOTKEY_ID_COMMIT, mods, vk):
                    self._hotkey_registered = True
                    self._hotkey_hwnd = 0
                else:
                    # System app holds RegisterHotKey; WH_KEYBOARD_LL in InputSniffer still handles it
                    self._hotkey_conflict = True
            except Exception:
                self._hotkey_conflict = True

    def start(self, smoke_test: bool = False, autostart: bool = False) -> None:
        self.sniffer.start()
        if not smoke_test:
            self._register_commit_hotkey()
            self.translator.warmup_async()
            ensure_tagger_async()
            self.card.set_idle_message("已就绪，开始打字将同步显示英文")
            if autostart:
                self.collapse_to_orb()
            else:
                self.expand_card()
            if self.config.auto_check_update:
                QTimer.singleShot(3500, lambda: self._check_update_async(silent=True))
        else:
            self.orb.place_at(self.config.orb_x, self.config.orb_y, tuck_if_edge=True)
            self.orb.show()

    # ------------------------------------------------------------------
    # Live Translation, Word Dictionary & Editing Pipeline
    # ------------------------------------------------------------------
    def _on_typing_activity(self) -> None:
        if self.orb.isVisible():
            self.orb.hide()
        if not self.card.isVisible():
            self.card.place_smartly(self.config.card_x, self.config.card_y, self.config.card_docked_edge)
        self.card.on_typing_activity()

    def _on_live_typing(self, text: str) -> None:
        if self.orb.isVisible():
            self.orb.hide()
        if not self.card.isVisible():
            self.card.place_smartly(self.config.card_x, self.config.card_y, self.config.card_docked_edge)
        self.card.on_live_typing(text)

    def _on_pause_translate(self, text: str) -> None:
        self._dispatch_translation(text, is_committed=False)

    def _on_sentence_committed(self, text: str) -> None:
        clean = text.strip()
        if not clean:
            return
        if self._commit_in_flight_source == clean:
            return

        cur_eng = (self.card._active_english or "").strip()
        if (
            self.card._translated_for_source == clean
            and cur_eng
            and cur_eng != "..."
        ):
            row = self.store.add_sentence(clean, cur_eng)
            sid = int(row.get("id") or 0)
            self.card.set_history(self.store.list_recent(50))
            self.card.mark_current_committed(sentence_id=sid)
            if self.config.auto_tts:
                self.tts.speak(cur_eng, force=False)
            return

        self._commit_in_flight_source = clean
        if self.card.isVisible():
            self.card.show_flash_status("正在断句翻译...")
        self._dispatch_translation(clean, is_committed=True)

    def _fallback_ui_commit(self, notify_empty: bool = False) -> None:
        src = (self.card._active_source or "").strip()
        if src and not self.card._last_was_committed and self._commit_in_flight_source != src:
            self._on_sentence_committed(src)
        elif notify_empty and not src and not self._commit_in_flight_source and self.card.isVisible():
            self.card.show_flash_status("当前暂无待断句文本")

    def _on_manual_commit_clicked(self) -> None:
        self.sniffer.commit_manual()
        QTimer.singleShot(70, lambda: self._fallback_ui_commit(notify_empty=True))

    def _on_global_commit_hotkey(self) -> None:
        now = time.monotonic()
        if (now - self._last_hotkey_fire_ts) < 0.25:
            return
        self._last_hotkey_fire_ts = now
        self.sniffer.commit_manual()
        QTimer.singleShot(70, lambda: self._fallback_ui_commit(notify_empty=False))

    def _dispatch_translation(self, text: str, is_committed: bool) -> None:
        self._req_seq += 1
        seq = self._req_seq

        def _worker() -> None:
            try:
                eng, _ = self.translator.translate(text)
            except Exception:
                eng = ""
            self.sig.translationResult.emit(seq, text, eng or "", is_committed)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_translation_result(self, seq: int, source: str, english: str, is_committed: bool) -> None:
        if not is_committed and seq < self._req_seq:
            return

        if is_committed and self._commit_in_flight_source == source.strip():
            self._commit_in_flight_source = ""

        if self.orb.isVisible():
            self.orb.hide()
        if not self.card.isVisible():
            self.card.place_smartly(self.config.card_x, self.config.card_y, self.config.card_docked_edge)

        if not (english or "").strip():
            self.card.on_translation_failed(source, is_committed=is_committed)
            return

        sid = 0
        if is_committed:
            row = self.store.add_sentence(source, english)
            sid = int(row.get("id") or 0)
            self.card.set_history(self.store.list_recent(50))

        self.card.on_translation_ready(source, english, is_committed=is_committed, sentence_id=sid)

        if self.config.auto_tts and is_committed:
            self.tts.speak(english, force=False)

    def _lookup_word_async(self, req_id: int, word: str) -> None:
        def _worker() -> None:
            data = self.translator.lookup_word(word)
            self.sig.wordLookupResult.emit(req_id, data)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_word_lookup_result(self, req_id: int, data: object) -> None:
        if isinstance(data, dict):
            self.card.on_word_lookup_ready(req_id, data)

    def _on_sentence_edited(self, sentence_id: int, new_english: str) -> None:
        if sentence_id > 0:
            self.store.update_sentence_english(sentence_id, new_english)
            self.card.set_history(self.store.list_recent(50))

    # ------------------------------------------------------------------
    # Anki, Pin, Grammar Toggle & Settings
    # ------------------------------------------------------------------
    def _save_to_anki_async(self, source: str, english: str, sentence_id: int) -> None:
        def _worker() -> None:
            ok, msg = self.anki.save_sentence(source, english, sentence_id)
            self.sig.ankiSaved.emit(ok, msg)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_anki_saved(self, ok: bool, msg: str) -> None:
        self.card.show_flash_status(msg, starred=True if ok else None)

    def expand_card(self) -> None:
        if self.orb.isVisible():
            self.orb.hide()
        self.card._recompute_dynamic_height()
        self.card.place_smartly(self.config.card_x, self.config.card_y, self.config.card_docked_edge)
        self.card.prepare_and_show()
        self.card._restart_auto_hide()

    def collapse_to_orb(self) -> None:
        self.card.hide()
        self.orb.place_at(self.config.orb_x, self.config.orb_y, tuck_if_edge=True)
        self.orb.show()

    def open_settings(self, initial_tab: str = "general") -> None:
        tab = initial_tab if isinstance(initial_tab, str) else "general"
        if self._settings_dlg and self._settings_dlg.isVisible():
            self._settings_dlg._switch_tab(1 if tab == "about" else 0)
            self._settings_dlg.raise_()
            self._settings_dlg.activateWindow()
            return
        dlg = SettingsDialog(
            config=self.config,
            pending_anki_count=self.store.pending_anki_count(),
            hotkey_conflict=self._hotkey_conflict,
            initial_tab=tab,
        )
        dlg.settingsSaved.connect(self._on_settings_saved)
        dlg.testConnectionRequested.connect(self._test_api_async)
        dlg.syncAnkiRequested.connect(self._sync_anki_async)
        dlg.clearHistoryRequested.connect(self._clear_history)
        dlg.checkUpdateRequested.connect(lambda: self._check_update_async(silent=False))
        dlg.hotUpdateRequested.connect(self._start_hot_update_async)
        self._settings_dlg = dlg
        dlg.exec()

    def _check_update_async(self, silent: bool = False) -> None:
        def _worker() -> None:
            ok, msg, info = self.updater.check_for_update()
            self.sig.updateCheckResult.emit(ok, msg, info, silent)

        threading.Thread(target=_worker, name="T2E-UpdateCheck", daemon=True).start()

    def _on_update_check_result(self, ok: bool, msg: str, info_obj: object, is_silent: bool) -> None:
        info = info_obj if isinstance(info_obj, UpdateInfo) else None
        if self._settings_dlg and self._settings_dlg.isVisible():
            self._settings_dlg.set_update_check_result(ok, msg, info)
            return
        if is_silent and ok and info and info.has_update:
            if (self.config.skipped_update_version or "").strip() == info.latest_version:
                return
            self._show_update_notify_dialog(info)

    def _show_update_notify_dialog(self, info: UpdateInfo) -> None:
        if self._update_dlg and self._update_dlg.isVisible():
            self._update_dlg.raise_()
            self._update_dlg.activateWindow()
            return
        dlg = UpdateNotifyDialog(info)
        dlg.skipVersionRequested.connect(self._on_skip_update_version)
        dlg.hotUpdateRequested.connect(self._start_hot_update_async)
        self._update_dlg = dlg
        dlg.exec()

    def _on_skip_update_version(self, ver: str) -> None:
        self.config.skipped_update_version = ver.strip()
        self.config.save()

    def _start_hot_update_async(self, info_obj: object) -> None:
        if not isinstance(info_obj, UpdateInfo):
            return
        info = info_obj

        def _worker() -> None:
            ok_dl, msg_dl, staged = self.updater.download_and_stage(
                info,
                on_progress=lambda d, t: self.sig.updateDownloadProgress.emit(d, t),
            )
            if not ok_dl or not staged:
                self.sig.updateApplyResult.emit(False, msg_dl)
                return
            ok_apply, msg_apply = self.updater.apply_staged_update(info, staged)
            self.sig.updateApplyResult.emit(ok_apply, msg_apply)

        threading.Thread(target=_worker, name="T2E-HotUpdate", daemon=True).start()

    def _on_update_download_progress(self, done: int, total: int) -> None:
        if self._settings_dlg and self._settings_dlg.isVisible():
            self._settings_dlg.set_update_download_progress(done, total)
        if self._update_dlg and self._update_dlg.isVisible():
            self._update_dlg.set_download_progress(done, total)

    def _on_update_apply_result(self, ok: bool, msg: str) -> None:
        if self._settings_dlg and self._settings_dlg.isVisible():
            self._settings_dlg.set_update_apply_status(ok, msg)
        if self._update_dlg and self._update_dlg.isVisible():
            self._update_dlg.set_apply_status(ok, msg)
        if ok:
            QTimer.singleShot(500, self.quit_app)

    def _on_settings_saved(self) -> None:
        self.translator.clear_cache()
        self._register_commit_hotkey()
        self.card.sync_controls_from_config()
        self.card._recompute_dynamic_height()
        if hasattr(self, "act_autostart") and is_autostart_supported():
            self.act_autostart.blockSignals(True)
            self.act_autostart.setChecked(is_autostart_enabled())
            self.act_autostart.blockSignals(False)
        if self.orb.isVisible():
            self.orb.place_at(self.config.orb_x, self.config.orb_y, tuck_if_edge=True)

    def _on_tray_autostart_toggled(self, checked: bool) -> None:
        _, msg = set_autostart_enabled(checked)
        actual = is_autostart_enabled()
        self.act_autostart.blockSignals(True)
        self.act_autostart.setChecked(actual)
        self.act_autostart.blockSignals(False)
        self.config.auto_start = actual
        self.config.save()
        if self.card.isVisible():
            self.card.show_flash_status(msg)

    def _test_api_async(self) -> None:
        def _worker() -> None:
            ok, msg, url = self.translator.test_api()
            self.sig.apiTestResult.emit(ok, msg, url)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_api_test_result(self, ok: bool, msg: str, url: object) -> None:
        if self._settings_dlg and self._settings_dlg.isVisible():
            self._settings_dlg.set_test_result(ok, msg, str(url) if url else None)

    def _sync_anki_async(self) -> None:
        def _worker() -> None:
            _, rem, msg = self.anki.sync_pending()
            self.sig.ankiSyncResult.emit(msg, rem)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_anki_sync_result(self, msg: str, rem: int) -> None:
        if self._settings_dlg and self._settings_dlg.isVisible():
            self._settings_dlg.set_anki_sync_status(msg, rem)

    def _clear_history(self) -> None:
        self.store.clear_history()
        self.card.on_history_cleared()

    def toggle_pause(self) -> None:
        self.config.paused = not self.config.paused
        self.config.save()
        self.sniffer.paused = self.config.paused
        self.act_pause.setText("恢复监听" if self.config.paused else "暂停监听")
        self.tray.setIcon(create_tray_icon(self.config.paused))
        self.orb.update()

    def _set_semi_hide(self, enabled: bool) -> None:
        self.config.edge_semi_hide = enabled
        self.config.save()
        self.orb.place_at(self.config.orb_x, self.config.orb_y, tuck_if_edge=True)

    def _set_pinned(self, pinned: bool) -> None:
        self.config.pinned = pinned
        self.config.save()

    def _set_show_grammar(self, enabled: bool) -> None:
        self.config.show_grammar = enabled
        self.config.save()

    def _save_orb_pos(self, x: int, y: int) -> None:
        self.config.orb_x = x
        self.config.orb_y = y
        self.config.save()

    def _save_card_pos(self, x: int, y: int) -> None:
        self.config.card_x = x
        self.config.card_y = y
        self.config.save()

    def _save_card_placement(self, x: int, y: int, docked_edge: str) -> None:
        self.config.card_x = x
        self.config.card_y = y
        self.config.card_docked_edge = docked_edge
        self.config.save()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.expand_card()

    def quit_app(self) -> None:
        if IS_WIN and user32 is not None and self._hotkey_registered:
            try:
                user32.UnregisterHotKey(self._hotkey_hwnd or None, HOTKEY_ID_COMMIT)
            except Exception:
                pass
            self._hotkey_registered = False
            self._hotkey_hwnd = 0
        self.sniffer.stop()
        self.tts.stop()
        self.translator.close()
        self.tray.hide()
        self.orb.close()
        self.card.close()
        self.app.quit()


def _get_desktop_mutex_name() -> str:
    """Scope singleton mutex to the current Win32 desktop so sandbox tests never block user's real desktop."""
    if not IS_WIN:
        return "Local_Type2English"
    try:
        UOI_NAME = 2
        tid = kernel32.GetCurrentThreadId()
        hdesk = user32.GetThreadDesktop(tid)
        buf = ctypes.create_unicode_buffer(256)
        needed = wintypes.DWORD(0)
        if hdesk and user32.GetUserObjectInformationW(
            hdesk, UOI_NAME, buf, ctypes.sizeof(buf), ctypes.byref(needed)
        ):
            safe = re.sub(r"[^A-Za-z0-9_-]", "_", buf.value) or "Default"
            return f"Local\\Type2English_Singleton_{safe}"
    except Exception:
        pass
    return "Local\\Type2English_Singleton_Default"


def _terminate_older_instances() -> None:
    """Ask any running Type2English instance to exit cleanly."""
    if not IS_WIN:
        return
    if WM_T2E_QUIT:
        user32.PostMessageW(HWND_BROADCAST, WM_T2E_QUIT, 0, 0)
        time.sleep(0.35)

    my_pid = os.getpid()
    try:
        ps_cmd = (
            f"Get-CimInstance Win32_Process | "
            f"Where-Object {{ ($_.Name -eq 'Type2English.exe' -or "
            f"(($_.Name -eq 'pythonw.exe' -or $_.Name -eq 'python.exe') -and $_.CommandLine -like '*type2english*main.py*')) "
            f"-and $_.ProcessId -ne {my_pid} }} | "
            f"ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }}"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
            capture_output=True,
            timeout=3,
            creationflags=0x08000000,
        )
        time.sleep(0.25)
    except Exception:
        pass


def _run_self_check(app: QApplication, include_online: bool = False) -> int:
    """Deterministic verification entrypoint for frozen release bundles and clean runners."""
    import json
    import certifi
    from core.config import IS_FROZEN
    from core.grammar_analyzer import _get_tagger, analyze_sentence
    from core.input_sniffer import (
        SentenceStateMachine,
        is_mac_ax_password_field,
        is_process_ignored,
        matches_mac_hotkey,
        matches_win_hotkey,
    )
    from ui.icons import get_icon

    errors: list[str] = []

    cert_path = certifi.where()
    if not os.path.exists(cert_path):
        errors.append(f"certifi CA missing: {cert_path}")

    tagger = _get_tagger()
    if tagger is None:
        errors.append("NLTK PerceptronTagger failed to load offline")
    else:
        analysis = analyze_sentence("When users type in Chinese, it translates the sentence into English.")
        if not analysis.chunks or not analysis.clauses:
            errors.append("Grammar analyzer produced empty chunks/clauses")

    if not is_process_ignored("1Password.app", ["1password.exe"], "1Password"):
        errors.append("is_process_ignored failed .app/.exe normalization")
    if not is_mac_ax_password_field("AXTextField", "AXSecureTextField", False):
        errors.append("is_mac_ax_password_field failed AXSecureTextField")
    if not matches_win_hotkey("Alt+Z", False, True, False, False, 0x5A):
        errors.append("matches_win_hotkey failed Alt+Z")
    if not matches_mac_hotkey("Alt+Z", False, True, False, False, 6):
        errors.append("matches_mac_hotkey failed Option+Z")

    win_cmd = build_windows_command()
    if "--autostart" not in win_cmd:
        errors.append(f"build_windows_command missing --autostart: {win_cmd}")
    mac_payload = build_macos_plist_payload()
    if not mac_payload.get("RunAtLoad") or "--autostart" not in (mac_payload.get("ProgramArguments") or []):
        errors.append(f"build_macos_plist_payload invalid: {mac_payload}")

    sm = SentenceStateMachine(pause_delay_sec=0.45)
    live, _, _ = sm.update(1.0, "你好世界")
    _, _, committed = sm.update(1.2, "你好世界", manual_commit=True)
    if live != "你好世界" or committed != "你好世界":
        errors.append(f"SentenceStateMachine failed: live={live!r}, committed={committed!r}")

    if IS_WIN:
        try:
            import uiautomation as auto

            with auto.UIAutomationInitializerInThread():
                root = auto.GetRootControl()
                if not root:
                    errors.append("UIA GetRootControl returned None")
        except Exception as exc:
            errors.append(f"UIA failed: {exc}")

    ico_pm = get_icon("speaker", "#475569", 16)
    if ico_pm.isNull():
        errors.append("SVG icon render failed")

    ctrl = Type2EnglishApp(app)
    if not ctrl.card or not ctrl.orb:
        errors.append("UI windows failed to initialize")

    online_info: Dict[str, str] = {}
    if include_online:
        eng, engine = ctrl.translator.translate("今天天气真好")
        if not eng:
            errors.append("Online translation returned empty string")
        else:
            online_info["translated"] = eng
            online_info["engine"] = engine
        mp3_path = ctrl.tts.ensure_audio_file(eng or "The weather is nice today.")
        if not mp3_path or not mp3_path.exists():
            errors.append("TTS ensure_audio_file failed")
        else:
            online_info["tts_bytes"] = str(mp3_path.stat().st_size)

    ctrl.sniffer.stop()
    ctrl.tts.stop()
    ctrl.translator.close()
    ctrl.tray.hide()
    ctrl.orb.close()
    ctrl.card.close()

    summary = {
        "version": APP_VERSION,
        "frozen": IS_FROZEN,
        "data_dir": str(DATA_DIR),
        "tagger_loaded": tagger is not None,
        "certifi": cert_path,
        **online_info,
        "errors": errors,
    }
    print(("SELF_CHECK_OK " if not errors else "SELF_CHECK_FAIL ") + json.dumps(summary, ensure_ascii=False), flush=True)
    return 0 if not errors else 1


def main() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(DATA_DIR / "error.log", "a", encoding="utf-8")

    if IS_WIN:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Type2English.Desktop.App.5")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    if "--self-check" in sys.argv:
        sys.exit(_run_self_check(app, include_online=("--online" in sys.argv)))

    smoke_test = "--smoke-test" in sys.argv
    autostart = "--autostart" in sys.argv
    mutex = None
    unix_lock_fh = None

    if IS_WIN:
        mutex_name = _get_desktop_mutex_name()
        mutex = kernel32.CreateMutexW(None, False, mutex_name)
        if kernel32.GetLastError() == 183 and not smoke_test:
            kernel32.CloseHandle(mutex)
            _terminate_older_instances()
            mutex = kernel32.CreateMutexW(None, False, mutex_name)
            if kernel32.GetLastError() == 183:
                if WM_T2E_SHOW_CARD:
                    user32.PostMessageW(HWND_BROADCAST, WM_T2E_SHOW_CARD, 0, 0)
                sys.exit(0)
        elif kernel32.GetLastError() == 183 and smoke_test:
            sys.exit(0)
    else:
        try:
            import fcntl

            lock_path = DATA_DIR / "type2english.lock"
            unix_lock_fh = open(lock_path, "w")
            fcntl.flock(unix_lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except Exception:
            if smoke_test:
                sys.exit(0)

    controller = Type2EnglishApp(app)
    controller.start(smoke_test=smoke_test, autostart=autostart)

    if smoke_test:
        QTimer.singleShot(900, controller.quit_app)

    ret = app.exec()
    if IS_WIN and mutex:
        kernel32.CloseHandle(mutex)
    if unix_lock_fh:
        try:
            unix_lock_fh.close()
        except Exception:
            pass
    sys.exit(ret)


if __name__ == "__main__":
    main()
