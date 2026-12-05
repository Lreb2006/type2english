from __future__ import annotations

import sys
from typing import Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
)

from core.autostart import (
    is_autostart_enabled,
    is_autostart_supported,
    set_autostart_enabled,
)
from core.config import API_PROVIDERS, APP_DIR, APP_VERSION, AppConfig
from core.updater import (
    GITHUB_RELEASES_URL,
    GITHUB_REPO_URL,
    UpdateInfo,
    detect_install_mode,
    format_builtin_changelog,
    install_mode_label,
)

DIALOG_QSS = """
QDialog {
    background-color: #F6F8FC;
    font-family: 'Inter', 'Segoe UI Variable Display', 'SF Pro Display', 'PingFang SC', 'Microsoft YaHei UI', sans-serif;
    color: #0F172A;
}
QLabel {
    color: #1E293B;
    font-size: 13px;
    font-weight: 400;
}
QFrame#Sheet {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
}
QLineEdit, QComboBox, QDoubleSpinBox {
    background-color: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 7px 11px;
    color: #0F172A;
    font-size: 13px;
    font-weight: 400;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #0F172A;
    background-color: #FFFFFF;
}
QComboBox {
    padding-right: 28px;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    background: transparent;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    color: #0F172A;
    selection-background-color: #F1F5F9;
    selection-color: #0F172A;
    padding: 4px;
}
QDoubleSpinBox {
    padding-right: 12px;
}
QPushButton {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 7px 14px;
    color: #0F172A;
    font-size: 13px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #F1F5F9;
}
QPushButton:disabled {
    color: #94A3B8;
    background-color: #F8FAFC;
    border-color: #E2E8F0;
}
QPushButton#SaveBtn, QPushButton#PrimaryBtn {
    background-color: #0F172A;
    border: 1px solid #0F172A;
    color: #FFFFFF;
}
QPushButton#SaveBtn:hover, QPushButton#PrimaryBtn:hover {
    background-color: #1E293B;
}
QPushButton#TabBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 5px 12px;
    color: #64748B;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#TabBtn:hover {
    color: #0F172A;
    background-color: rgba(15, 23, 42, 0.05);
}
QPushButton#TabBtn:checked {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    color: #0F172A;
}
QPlainTextEdit {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    padding: 8px 10px;
    color: #334155;
    font-size: 12px;
    line-height: 1.45;
}
QProgressBar {
    background-color: #E2E8F0;
    border: none;
    border-radius: 4px;
    height: 8px;
    text-align: center;
}
QProgressBar::chunk {
    background-color: #0F172A;
    border-radius: 4px;
}
QCheckBox {
    spacing: 8px;
    color: #1E293B;
    font-size: 13px;
}
"""


class SettingsDialog(QDialog):
    """Settings & About/Hot-Update dialog opened from the floating card or tray."""

    settingsSaved = Signal()
    testConnectionRequested = Signal()
    syncAnkiRequested = Signal()
    clearHistoryRequested = Signal()
    checkUpdateRequested = Signal()
    hotUpdateRequested = Signal(object)

    def __init__(
        self,
        config: AppConfig,
        pending_anki_count: int = 0,
        hotkey_conflict: bool = False,
        initial_tab: str = "general",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self._pending_update_info: Optional[UpdateInfo] = None

        self.setWindowTitle("设置与关于")
        self.setMinimumWidth(490)
        self.setStyleSheet(DIALOG_QSS)

        ico_file = APP_DIR / "assets" / "app_icon.ico"
        if ico_file.exists():
            self.setWindowIcon(QIcon(str(ico_file)))

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        # Top header + tab switcher
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(10)
        title = QLabel("设置")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #0F172A;")
        hdr_row.addWidget(title)
        hdr_row.addStretch(1)

        self.btn_tab_general = QPushButton("常规设置")
        self.btn_tab_general.setObjectName("TabBtn")
        self.btn_tab_general.setCheckable(True)
        self.btn_tab_general.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_general.clicked.connect(lambda: self._switch_tab(0))
        hdr_row.addWidget(self.btn_tab_general)

        self.btn_tab_about = QPushButton(f"关于与更新 (v{APP_VERSION})")
        self.btn_tab_about.setObjectName("TabBtn")
        self.btn_tab_about.setCheckable(True)
        self.btn_tab_about.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_about.clicked.connect(lambda: self._switch_tab(1))
        hdr_row.addWidget(self.btn_tab_about)
        root.addLayout(hdr_row)

        self.stack = QStackedWidget()
        root.addWidget(self.stack)

        # ==============================================================
        # Tab 0: General Settings
        # ==============================================================
        sheet = QFrame()
        sheet.setObjectName("Sheet")
        form = QFormLayout(sheet)
        form.setContentsMargins(18, 16, 18, 16)
        form.setSpacing(11)

        self.cmb_provider = QComboBox()
        for p in API_PROVIDERS:
            self.cmb_provider.addItem(p["name"], p["id"])
        for i in range(self.cmb_provider.count()):
            if self.cmb_provider.itemData(i) == self.config.api_provider:
                self.cmb_provider.setCurrentIndex(i)
        self.cmb_provider.currentIndexChanged.connect(self._on_provider_changed)

        self.edit_base_url = QLineEdit(self.config.api_base_url)
        self.edit_api_key = QLineEdit(self.config.api_key)
        self.edit_api_key.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.edit_api_key.setPlaceholderText("填写模型 API Key")
        self.edit_model = QLineEdit(self.config.api_model)

        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        key_row.addWidget(self.edit_api_key, 1)
        btn_test = QPushButton("测试连接")
        btn_test.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_test.clicked.connect(self._on_test_clicked)
        key_row.addWidget(btn_test)

        self.lbl_test_msg = QLabel("")
        self.lbl_test_msg.setWordWrap(True)
        self.lbl_test_msg.setOpenExternalLinks(True)
        self.lbl_test_msg.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.lbl_test_msg.setStyleSheet("color: #64748B; font-size: 12px;")
        self.lbl_test_msg.hide()

        self.spin_pause = QDoubleSpinBox()
        self.spin_pause.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spin_pause.setRange(0.2, 5.0)
        self.spin_pause.setSingleStep(0.05)
        self.spin_pause.setDecimals(2)
        self.spin_pause.setSuffix(" 秒")
        self.spin_pause.setValue(self.config.pause_delay_sec)

        self.spin_autohide = QDoubleSpinBox()
        self.spin_autohide.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spin_autohide.setRange(2.0, 30.0)
        self.spin_autohide.setSingleStep(0.5)
        self.spin_autohide.setDecimals(1)
        self.spin_autohide.setSuffix(" 秒")
        self.spin_autohide.setValue(self.config.auto_hide_sec)

        self.chk_semi_hide = QCheckBox("小图标贴近屏幕边缘时自动半隐藏")
        self.chk_semi_hide.setChecked(self.config.edge_semi_hide)

        self.chk_auto_tts = QCheckBox("确认断句后自动朗读完整英文")
        self.chk_auto_tts.setChecked(self.config.auto_tts)

        self.chk_auto_start = QCheckBox("开机自动启动（登录桌面后静默驻留角落）")
        if is_autostart_supported():
            self.chk_auto_start.setChecked(is_autostart_enabled())
        else:
            self.chk_auto_start.setChecked(bool(self.config.auto_start))
            self.chk_auto_start.setEnabled(False)

        self.chk_grammar = QCheckBox("翻译后标记主谓宾定状补、从句与词组")
        self.chk_grammar.setChecked(self.config.show_grammar)

        self.cmb_commit_mode = QComboBox()
        self.cmb_commit_mode.addItem("自动 + 手动（回车 / 切窗 / 按钮 / 热键）", "auto")
        self.cmb_commit_mode.addItem("仅手动断句（只按快捷键或断句按钮）", "manual")
        idx_cm = self.cmb_commit_mode.findData(self.config.commit_mode)
        if idx_cm >= 0:
            self.cmb_commit_mode.setCurrentIndex(idx_cm)

        self.cmb_hotkey = QComboBox()
        hotkeys = ["Alt+Z", "Alt+Q", "Alt+X", "Ctrl+Shift+Space", "F8", "F9", "禁用"]
        for hk in hotkeys:
            self.cmb_hotkey.addItem(hk, hk)
        idx_hk = self.cmb_hotkey.findData(self.config.commit_hotkey)
        if idx_hk >= 0:
            self.cmb_hotkey.setCurrentIndex(idx_hk)

        self.lbl_hotkey_hint = QLabel("")
        self.lbl_hotkey_hint.setWordWrap(True)
        self.lbl_hotkey_hint.setStyleSheet("color: #B45309; font-size: 11px;")
        has_hk_conflict = bool(hotkey_conflict and self.config.commit_hotkey != "禁用")
        if has_hk_conflict:
            self.lbl_hotkey_hint.setText(
                f"提示：系统热键 {self.config.commit_hotkey} 已被其他应用占用，已自动由底层监听接管（也可改用 Alt+Q 或 F8）。"
            )
            self.lbl_hotkey_hint.show()
        else:
            self.lbl_hotkey_hint.hide()

        self.edit_anki_deck = QLineEdit(self.config.anki_deck)

        form.addRow("翻译接口", self.cmb_provider)
        form.addRow("接口地址", self.edit_base_url)
        form.addRow("API Key", key_row)
        form.addRow("模型名称", self.edit_model)
        form.addRow("", self.lbl_test_msg)
        form.addRow("停顿翻译", self.spin_pause)
        form.addRow("自动隐藏", self.spin_autohide)
        form.addRow("断句方式", self.cmb_commit_mode)
        form.addRow("断句热键", self.cmb_hotkey)
        if has_hk_conflict:
            form.addRow("", self.lbl_hotkey_hint)
        form.addRow("Anki 牌组", self.edit_anki_deck)
        form.addRow("", self.chk_grammar)
        form.addRow("", self.chk_semi_hide)
        form.addRow("", self.chk_auto_tts)
        form.addRow("", self.chk_auto_start)
        self.stack.addWidget(sheet)

        # ==============================================================
        # Tab 1: About, Version & Hot Update
        # ==============================================================
        about_sheet = QFrame()
        about_sheet.setObjectName("Sheet")
        ab_lay = QVBoxLayout(about_sheet)
        ab_lay.setContentsMargins(18, 16, 18, 16)
        ab_lay.setSpacing(12)

        # Brand / Version Card
        brand_row = QHBoxLayout()
        brand_row.setSpacing(12)
        if ico_file.exists():
            lbl_ico = QLabel()
            pm = QPixmap(str(ico_file)).scaled(
                44, 44, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            lbl_ico.setPixmap(pm)
            lbl_ico.setFixedSize(46, 46)
            brand_row.addWidget(lbl_ico)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        lbl_app_name = QLabel("敲敲英语 Type2English")
        lbl_app_name.setStyleSheet("font-size: 16px; font-weight: 700; color: #0F172A;")
        name_row.addWidget(lbl_app_name)

        lbl_ver = QLabel(f"v{APP_VERSION}")
        lbl_ver.setStyleSheet(
            "background-color: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; "
            "border-radius: 6px; padding: 1px 7px; font-size: 11px; font-weight: 600;"
        )
        name_row.addWidget(lbl_ver)
        name_row.addStretch(1)
        info_col.addLayout(name_row)

        plat_name = "macOS" if sys.platform == "darwin" else "Windows"
        mode_lbl = install_mode_label(detect_install_mode())
        lbl_meta = QLabel(
            f"运行环境：{plat_name} · {mode_lbl} · "
            f"<a href='{GITHUB_REPO_URL}' style='color:#2563EB; text-decoration:none;'>GitHub 开源主页</a>"
        )
        lbl_meta.setOpenExternalLinks(True)
        lbl_meta.setStyleSheet("color: #64748B; font-size: 12px;")
        info_col.addWidget(lbl_meta)
        brand_row.addLayout(info_col, 1)
        ab_lay.addLayout(brand_row)

        self.chk_auto_update = QCheckBox("启动时自动检查 GitHub 新版本与修复公告")
        self.chk_auto_update.setChecked(self.config.auto_check_update)
        ab_lay.addWidget(self.chk_auto_update)

        # Update action bar
        upd_row = QHBoxLayout()
        upd_row.setSpacing(8)
        self.btn_check_update = QPushButton("检查更新")
        self.btn_check_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_update.clicked.connect(self._on_check_update_clicked)
        upd_row.addWidget(self.btn_check_update)

        self.btn_apply_update = QPushButton("一键热更新并重启")
        self.btn_apply_update.setObjectName("PrimaryBtn")
        self.btn_apply_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_update.clicked.connect(self._on_hot_update_clicked)
        self.btn_apply_update.hide()
        upd_row.addWidget(self.btn_apply_update)

        self.lbl_update_status = QLabel("点击「检查更新」获取 GitHub 最新发行版状态")
        self.lbl_update_status.setWordWrap(True)
        self.lbl_update_status.setStyleSheet("color: #64748B; font-size: 12px;")
        upd_row.addWidget(self.lbl_update_status, 1)
        ab_lay.addLayout(upd_row)

        self.prog_update = QProgressBar()
        self.prog_update.setRange(0, 100)
        self.prog_update.setTextVisible(False)
        self.prog_update.hide()
        ab_lay.addWidget(self.prog_update)

        lbl_log_hdr = QLabel("版本更新与 Bug 修复记录")
        lbl_log_hdr.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        ab_lay.addWidget(lbl_log_hdr)

        self.txt_changelog = QPlainTextEdit()
        self.txt_changelog.setReadOnly(True)
        self.txt_changelog.setMinimumHeight(210)
        self.txt_changelog.setPlainText(format_builtin_changelog())
        ab_lay.addWidget(self.txt_changelog)
        self.stack.addWidget(about_sheet)

        self._sync_provider_ui(self.cmb_provider.currentIndex())

        # Bottom action buttons
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.btn_sync_anki = QPushButton(f"同步 Anki 队列 ({pending_anki_count})")
        self.btn_sync_anki.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sync_anki.clicked.connect(self.syncAnkiRequested.emit)
        bottom.addWidget(self.btn_sync_anki)

        btn_clear = QPushButton("清空历史")
        btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear.clicked.connect(self._on_clear_clicked)
        bottom.addWidget(btn_clear)

        bottom.addStretch(1)
        btn_save = QPushButton("保存")
        btn_save.setObjectName("SaveBtn")
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.clicked.connect(self._on_save_clicked)
        bottom.addWidget(btn_save)
        root.addLayout(bottom)

        self._switch_tab(1 if initial_tab == "about" else 0)

    def _switch_tab(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.btn_tab_general.setChecked(index == 0)
        self.btn_tab_about.setChecked(index == 1)

    def _on_provider_changed(self, idx: int) -> None:
        if 0 <= idx < len(API_PROVIDERS):
            p = API_PROVIDERS[idx]
            self.edit_base_url.setText(p["base_url"])
            self.edit_model.setText(p["model"])
            self._sync_provider_ui(idx)

    def _sync_provider_ui(self, idx: int) -> None:
        prov_id = str(self.cmb_provider.itemData(idx) or "")
        is_gtx = prov_id == "google_gtx"
        self.edit_api_key.setEnabled(not is_gtx)
        if is_gtx:
            self.edit_api_key.setPlaceholderText("免密钥极速直连（无需填写）")
        else:
            self.edit_api_key.setPlaceholderText("填写模型 API Key")

    def _apply_to_config(self) -> None:
        self.config.api_provider = str(self.cmb_provider.currentData())
        self.config.api_base_url = self.edit_base_url.text().strip()
        self.config.api_key = self.edit_api_key.text().strip()
        self.config.api_model = self.edit_model.text().strip()
        self.config.pause_delay_sec = float(self.spin_pause.value())
        self.config.auto_hide_sec = float(self.spin_autohide.value())
        self.config.commit_mode = str(self.cmb_commit_mode.currentData() or "auto")
        self.config.commit_hotkey = str(self.cmb_hotkey.currentData() or "Alt+Z")
        self.config.show_grammar = self.chk_grammar.isChecked()
        self.config.edge_semi_hide = self.chk_semi_hide.isChecked()
        self.config.auto_tts = self.chk_auto_tts.isChecked()
        want_autostart = self.chk_auto_start.isChecked()
        if is_autostart_supported():
            ok_as, msg_as = set_autostart_enabled(want_autostart)
            if not ok_as:
                want_autostart = is_autostart_enabled()
                self.chk_auto_start.setChecked(want_autostart)
                QMessageBox.warning(self, "开机自启设置失败", msg_as)
        self.config.auto_start = want_autostart
        self.config.auto_check_update = self.chk_auto_update.isChecked()
        self.config.anki_deck = self.edit_anki_deck.text().strip() or "敲敲英语"
        self.config.save()

    def _on_test_clicked(self) -> None:
        self._apply_to_config()
        self.lbl_test_msg.setStyleSheet("color: #64748B; font-size: 12px;")
        self.lbl_test_msg.setText("正在请求测试...")
        self.lbl_test_msg.show()
        self.testConnectionRequested.emit()

    def set_test_result(self, ok: bool, msg: str, url: str | None = None) -> None:
        color = "#059669" if ok else "#DC2626"
        self.lbl_test_msg.setStyleSheet(f"color: {color}; font-size: 12px;")
        if url:
            self.lbl_test_msg.setText(f'{msg}<br><a href="{url}" style="color:#2563EB;">{url}</a>')
        else:
            self.lbl_test_msg.setText(msg)
        self.lbl_test_msg.show()

    def set_anki_sync_status(self, msg: str, remaining: int = 0) -> None:
        self.btn_sync_anki.setText(f"同步 Anki 队列 ({remaining})")
        self.lbl_test_msg.setStyleSheet("color: #0F172A; font-size: 12px;")
        self.lbl_test_msg.setText(msg)
        self.lbl_test_msg.show()

    def _on_check_update_clicked(self) -> None:
        self.btn_check_update.setEnabled(False)
        self.btn_apply_update.hide()
        self.prog_update.hide()
        self.lbl_update_status.setStyleSheet("color: #64748B; font-size: 12px;")
        self.lbl_update_status.setText("正在连接 GitHub Releases 检查更新...")
        self.checkUpdateRequested.emit()

    def set_update_check_result(self, ok: bool, msg: str, info: Optional[UpdateInfo]) -> None:
        self.btn_check_update.setEnabled(True)
        if not ok or info is None:
            self.lbl_update_status.setStyleSheet("color: #DC2626; font-size: 12px;")
            self.lbl_update_status.setText(msg)
            self.btn_apply_update.hide()
            return

        if info.has_update:
            self._pending_update_info = info
            self.lbl_update_status.setStyleSheet("color: #1D4ED8; font-size: 12px; font-weight: 600;")
            size_mb = f" ({info.asset_size / (1024 * 1024):.1f} MB)" if info.asset_size > 0 else ""
            self.lbl_update_status.setText(f"发现新版本 v{info.latest_version}{size_mb}")
            if info.asset_url:
                btn_lbl = (
                    f"下载新版 DMG (v{info.latest_version})"
                    if info.install_mode.startswith(("mac_dmg", "mac_legacy"))
                    else f"热更新至 v{info.latest_version}"
                )
            else:
                btn_lbl = "前往 GitHub 下载新版"
            self.btn_apply_update.setText(btn_lbl)
            self.btn_apply_update.setEnabled(True)
            self.btn_apply_update.show()
            combined = (
                f"【新版本 v{info.latest_version} ({info.published_at}) 更新与修复内容】\n"
                f"{info.release_notes}\n\n"
                f"════════════════════════════\n"
                f"【历史版本记录】\n{format_builtin_changelog()}"
            )
            self.txt_changelog.setPlainText(combined)
        else:
            self._pending_update_info = None
            self.lbl_update_status.setStyleSheet("color: #059669; font-size: 12px;")
            self.lbl_update_status.setText(msg)
            self.btn_apply_update.hide()

    def _on_hot_update_clicked(self) -> None:
        if not self._pending_update_info:
            return
        if not self._pending_update_info.asset_url:
            QDesktopServices.openUrl(QUrl(self._pending_update_info.html_url or GITHUB_RELEASES_URL))
            return
        self.btn_check_update.setEnabled(False)
        self.btn_apply_update.setEnabled(False)
        self.prog_update.setValue(0)
        self.prog_update.show()
        self.lbl_update_status.setStyleSheet("color: #0F172A; font-size: 12px;")
        self.lbl_update_status.setText("正在下载更新包并校验完整性...")
        self.hotUpdateRequested.emit(self._pending_update_info)

    def set_update_download_progress(self, done: int, total: int) -> None:
        self.prog_update.show()
        if total > 0:
            pct = max(1, min(100, int(done * 100 / total)))
            self.prog_update.setValue(pct)
            self.lbl_update_status.setText(
                f"正在下载：{done / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} MB ({pct}%)"
            )
        else:
            self.lbl_update_status.setText(f"正在下载：{done / 1024:.0f} KB...")

    def set_update_apply_status(self, ok: bool, msg: str) -> None:
        if ok:
            self.prog_update.setValue(100)
            self.lbl_update_status.setStyleSheet("color: #059669; font-size: 12px; font-weight: 600;")
            self.lbl_update_status.setText(msg)
        else:
            self.btn_check_update.setEnabled(True)
            self.btn_apply_update.setEnabled(True)
            self.lbl_update_status.setStyleSheet("color: #DC2626; font-size: 12px;")
            self.lbl_update_status.setText(msg)

    def _on_clear_clicked(self) -> None:
        self.clearHistoryRequested.emit()
        QMessageBox.information(self, "提示", "已清空历史翻译记录。")

    def _on_save_clicked(self) -> None:
        self._apply_to_config()
        self.settingsSaved.emit()
        self.accept()


class UpdateNotifyDialog(QDialog):
    """Startup update notification popup showing bug-fix notes and one-click hot update."""

    skipVersionRequested = Signal(str)
    hotUpdateRequested = Signal(object)

    def __init__(self, info: UpdateInfo, parent=None) -> None:
        super().__init__(parent)
        self.info = info
        self.setWindowTitle(f"发现新版本 v{info.latest_version}")
        self.setMinimumWidth(460)
        self.setStyleSheet(DIALOG_QSS)

        ico_file = APP_DIR / "assets" / "app_icon.ico"
        if ico_file.exists():
            self.setWindowIcon(QIcon(str(ico_file)))

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        hdr = QLabel(f"发现新版本 v{info.latest_version}")
        hdr.setStyleSheet("font-size: 17px; font-weight: 700; color: #0F172A;")
        root.addWidget(hdr)

        sub = QLabel(
            f"当前版本 v{info.current_version} → 最新版本 v{info.latest_version}"
            + (f"（发布于 {info.published_at}）" if info.published_at else "")
            + f" · <a href='{info.html_url or GITHUB_RELEASES_URL}' style='color:#2563EB; text-decoration:none;'>查看 Release</a>"
        )
        sub.setOpenExternalLinks(True)
        sub.setStyleSheet("color: #64748B; font-size: 12px;")
        root.addWidget(sub)

        sheet = QFrame()
        sheet.setObjectName("Sheet")
        s_lay = QVBoxLayout(sheet)
        s_lay.setContentsMargins(14, 12, 14, 12)
        s_lay.setSpacing(8)

        lbl_notes = QLabel("本次更新内容与 Bug 修复：")
        lbl_notes.setStyleSheet("font-size: 12px; font-weight: 600; color: #334155;")
        s_lay.addWidget(lbl_notes)

        self.txt_notes = QPlainTextEdit()
        self.txt_notes.setReadOnly(True)
        self.txt_notes.setMinimumHeight(180)
        self.txt_notes.setPlainText(info.release_notes or format_builtin_changelog())
        s_lay.addWidget(self.txt_notes)

        size_txt = f" ({info.asset_size / (1024 * 1024):.1f} MB)" if info.asset_size > 0 else ""
        pkg_name = info.asset_name or "官方更新包"
        self.lbl_status = QLabel(f"适配更新包：{pkg_name}{size_txt} · {install_mode_label(info.install_mode)}")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("color: #64748B; font-size: 12px;")
        s_lay.addWidget(self.lbl_status)

        self.prog = QProgressBar()
        self.prog.setRange(0, 100)
        self.prog.setTextVisible(False)
        self.prog.hide()
        s_lay.addWidget(self.prog)
        root.addWidget(sheet)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.btn_skip = QPushButton("跳过此版本")
        self.btn_skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_skip.clicked.connect(self._on_skip)
        btns.addWidget(self.btn_skip)

        btns.addStretch(1)
        self.btn_later = QPushButton("稍后提醒")
        self.btn_later.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_later.clicked.connect(self.reject)
        btns.addWidget(self.btn_later)

        action_lbl = (
            "下载新版 DMG 并安装"
            if info.install_mode.startswith(("mac_dmg", "mac_legacy")) and info.asset_url
            else ("立即热更新并重启" if info.asset_url else "前往 GitHub 下载新版")
        )
        self.btn_update = QPushButton(action_lbl)
        self.btn_update.setObjectName("PrimaryBtn")
        self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update.clicked.connect(self._on_update)
        btns.addWidget(self.btn_update)
        root.addLayout(btns)

    def _on_skip(self) -> None:
        self.skipVersionRequested.emit(self.info.latest_version)
        self.reject()

    def _on_update(self) -> None:
        if not self.info.asset_url:
            QDesktopServices.openUrl(QUrl(self.info.html_url or GITHUB_RELEASES_URL))
            return
        self.btn_skip.setEnabled(False)
        self.btn_later.setEnabled(False)
        self.btn_update.setEnabled(False)
        self.prog.setValue(0)
        self.prog.show()
        self.lbl_status.setStyleSheet("color: #0F172A; font-size: 12px;")
        self.lbl_status.setText("正在下载更新包并校验完整性...")
        self.hotUpdateRequested.emit(self.info)

    def set_download_progress(self, done: int, total: int) -> None:
        self.prog.show()
        if total > 0:
            pct = max(1, min(100, int(done * 100 / total)))
            self.prog.setValue(pct)
            self.lbl_status.setText(
                f"正在下载：{done / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} MB ({pct}%)"
            )
        else:
            self.lbl_status.setText(f"正在下载：{done / 1024:.0f} KB...")

    def set_apply_status(self, ok: bool, msg: str) -> None:
        if ok:
            self.prog.setValue(100)
            self.lbl_status.setStyleSheet("color: #059669; font-size: 12px; font-weight: 600;")
            self.lbl_status.setText(msg)
        else:
            self.btn_skip.setEnabled(True)
            self.btn_later.setEnabled(True)
            self.btn_update.setEnabled(True)
            self.lbl_status.setStyleSheet("color: #DC2626; font-size: 12px;")
            self.lbl_status.setText(msg)
