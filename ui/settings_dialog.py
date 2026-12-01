from __future__ import annotations

from PySide6.QtCore import Qt, Signal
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
    QPushButton,
    QVBoxLayout,
)

from core.config import API_PROVIDERS, AppConfig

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
QPushButton#SaveBtn {
    background-color: #0F172A;
    border: 1px solid #0F172A;
    color: #FFFFFF;
}
QPushButton#SaveBtn:hover {
    background-color: #1E293B;
}
QCheckBox {
    spacing: 8px;
    color: #1E293B;
    font-size: 13px;
}
"""


class SettingsDialog(QDialog):
    """Compact single-sheet settings dialog opened from the floating card or tray."""

    settingsSaved = Signal()
    testConnectionRequested = Signal()
    syncAnkiRequested = Signal()
    clearHistoryRequested = Signal()

    def __init__(self, config: AppConfig, pending_anki_count: int = 0, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("设置")
        self.setMinimumWidth(460)
        self.setStyleSheet(DIALOG_QSS)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        title = QLabel("设置")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #0F172A;")
        root.addWidget(title)

        sheet = QFrame()
        sheet.setObjectName("Sheet")
        form = QFormLayout(sheet)
        form.setContentsMargins(18, 16, 18, 16)
        form.setSpacing(12)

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

        self.chk_auto_tts = QCheckBox("输出英文译句后自动朗读")
        self.chk_auto_tts.setChecked(self.config.auto_tts)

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
        form.addRow("Anki 牌组", self.edit_anki_deck)
        form.addRow("", self.chk_grammar)
        form.addRow("", self.chk_semi_hide)
        form.addRow("", self.chk_auto_tts)
        root.addWidget(sheet)

        self._sync_provider_ui(self.cmb_provider.currentIndex())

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
            self.lbl_test_msg.setText(
                f'{msg}<br><a href="{url}" style="color:#2563EB;">{url}</a>'
            )
        else:
            self.lbl_test_msg.setText(msg)
        self.lbl_test_msg.show()

    def set_anki_sync_status(self, msg: str, remaining: int = 0) -> None:
        self.btn_sync_anki.setText(f"同步 Anki 队列 ({remaining})")
        self.lbl_test_msg.setStyleSheet("color: #0F172A; font-size: 12px;")
        self.lbl_test_msg.setText(msg)
        self.lbl_test_msg.show()

    def _on_clear_clicked(self) -> None:
        self.clearHistoryRequested.emit()
        QMessageBox.information(self, "提示", "已清空历史翻译记录。")

    def _on_save_clicked(self) -> None:
        self._apply_to_config()
        self.settingsSaved.emit()
        self.accept()
