from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import re
import sys
import threading
import time
from typing import Callable, List, Optional, Tuple

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if IS_WIN:
    import uiautomation as auto

    WH_KEYBOARD_LL = 13
    WM_KEYDOWN = 0x0100
    WM_SYSKEYDOWN = 0x0104
    WM_KEYUP = 0x0101
    WM_SYSKEYUP = 0x0105
    WM_QUIT = 0x0012

    VK_BACK = 0x08
    VK_RETURN = 0x0D
    VK_SHIFT = 0x10
    VK_CONTROL = 0x11
    VK_MENU = 0x12
    VK_SPACE = 0x20
    VK_LSHIFT = 0xA0
    VK_RSHIFT = 0xA1
    VK_LCONTROL = 0xA2
    VK_RCONTROL = 0xA3
    VK_LMENU = 0xA4
    VK_RMENU = 0xA5
    VK_LWIN = 0x5B
    VK_RWIN = 0x5C
    VK_PROCESSKEY = 0xE5
    VK_PACKET = 0xE7

    WM_GETTEXT = 0x000D
    WM_GETTEXTLENGTH = 0x000E
    SMTO_ABORTIFHUNG = 0x0002
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wintypes.DWORD),
            ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class GUITHREADINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("hwndActive", wintypes.HWND),
            ("hwndFocus", wintypes.HWND),
            ("hwndCapture", wintypes.HWND),
            ("hwndMenuOwner", wintypes.HWND),
            ("hwndMoveSize", wintypes.HWND),
            ("hwndCaret", wintypes.HWND),
            ("rcCaret", wintypes.RECT),
        ]

    HOOKPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
    )

    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
    user32.GetGUIThreadInfo.restype = wintypes.BOOL
    user32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ULONG_PTR),
    ]
    user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    user32.UnhookWindowsHookEx.restype = wintypes.BOOL
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
else:
    user32 = None
    kernel32 = None

ZH_RE = re.compile(r"[\u4e00-\u9fff]")

_WIN_HOTKEY_VK_MAP = {
    "SPACE": 0x20,
    "F1": 0x70,
    "F2": 0x71,
    "F3": 0x72,
    "F4": 0x73,
    "F5": 0x74,
    "F6": 0x75,
    "F7": 0x76,
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
    "F11": 0x7A,
    "F12": 0x7B,
}


def parse_win_hotkey(spec: str) -> Optional[Tuple[bool, bool, bool, int]]:
    """Parse a hotkey string like 'Alt+Z' or 'Ctrl+Shift+Space' -> (ctrl, alt, shift, vk)."""
    clean = (spec or "").strip()
    if not clean or clean == "禁用":
        return None
    parts = [p.strip().upper() for p in clean.split("+") if p.strip()]
    if not parts:
        return None
    need_ctrl = False
    need_alt = False
    need_shift = False
    vk = 0
    for p in parts:
        if p in ("CTRL", "CONTROL"):
            need_ctrl = True
        elif p in ("ALT", "OPTION"):
            need_alt = True
        elif p == "SHIFT":
            need_shift = True
        elif p in _WIN_HOTKEY_VK_MAP:
            vk = _WIN_HOTKEY_VK_MAP[p]
        elif len(p) == 1 and "A" <= p <= "Z":
            vk = ord(p)
        elif len(p) == 1 and "0" <= p <= "9":
            vk = ord(p)
    if vk == 0:
        return None
    return need_ctrl, need_alt, need_shift, vk


def matches_win_hotkey(spec: str, ctrl: bool, alt: bool, shift: bool, win: bool, vk: int) -> bool:
    """Check whether a low-level hook keydown state matches the configured hotkey."""
    if win:
        return False
    parsed = parse_win_hotkey(spec)
    if not parsed:
        return False
    need_ctrl, need_alt, need_shift, target_vk = parsed
    if vk != target_vk:
        return False
    return ctrl == need_ctrl and alt == need_alt and shift == need_shift
COMMENT_PREFIX_RE = re.compile(r"^\s*(?://+|#+|--+|/\*+|\*+|<!--)\s*")
URL_OR_PATH_RE = re.compile(
    r"^(?:https?://|ftp://|file://|[a-zA-Z]:\\|\\\\|/[a-zA-Z0-9._-]+/)", re.IGNORECASE
)
SECRET_TOKEN_RE = re.compile(
    r"(?:sk-[a-zA-Z0-9_-]{16,}|ghp_[a-zA-Z0-9]{20,}|AIza[0-9A-Za-z_-]{25,}|AQ\.[0-9A-Za-z_-]{20,}|[A-Za-z0-9+/=_-]{40,})"
)
CODE_SYNTAX_RE = re.compile(
    r"(?:\{|\}|=>|==|!=|<=|>=|&&|\|\||::|</|/>|\b(?:def|class|import|from|const|let|var|function|return|async|await|SELECT|INSERT|UPDATE)\b)"
)
CLI_CMD_RE = re.compile(
    r"^\s*(?:git|npm|pnpm|yarn|npx|uv|pip|python|py|node|cd|dir|ls|mkdir|rm|cp|mv|docker|kubectl|curl|wget|ssh|adb|cargo|go)\b",
    re.IGNORECASE,
)

_UI_PLACEHOLDERS = {
    "message input",
    "type a message",
    "send a message",
    "write a message",
    "ask anything",
    "type here",
    "enter message",
    "enter text",
    "search",
    "chat input",
    "prompt",
    "reply",
    "message",
}


def _is_ui_placeholder(text: str) -> bool:
    if not text:
        return False
    norm = re.sub(r"\s+", " ", text.strip()).lower().rstrip(".…:：")
    return norm in _UI_PLACEHOLDERS


def _sanitize_box_text(txt: Optional[str]) -> Optional[str]:
    if txt is not None and not ZH_RE.search(txt) and _is_ui_placeholder(txt):
        return ""
    return txt


def get_hwnd_process_name(hwnd: int) -> str:
    if not IS_WIN or not hwnd:
        return ""
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    pid_val = pid.value
    if not pid_val:
        return ""
    h_proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid_val)
    if not h_proc:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(h_proc)
    return ""


def get_hwnd_pid(hwnd: int) -> int:
    if not IS_WIN or not hwnd:
        return 0
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def extract_new_delta(baseline: str, current: str) -> str:
    """Extract newly typed substring relative to sentence baseline without losing mid-box edits."""
    if not current:
        return ""
    if not baseline:
        return current
    if current == baseline:
        return ""
    if len(current) < len(baseline) and current in baseline:
        return ""

    min_len = min(len(baseline), len(current))
    prefix_len = 0
    while prefix_len < min_len and baseline[prefix_len] == current[prefix_len]:
        prefix_len += 1

    suffix_len = 0
    max_suffix = min_len - prefix_len
    while (
        suffix_len < max_suffix
        and baseline[len(baseline) - 1 - suffix_len] == current[len(current) - 1 - suffix_len]
    ):
        suffix_len += 1

    end_idx = len(current) - suffix_len if suffix_len > 0 else len(current)
    return current[prefix_len:end_idx]


def clean_and_validate_input(raw_text: str) -> Optional[str]:
    """Filter out code syntax, URLs, CLI commands, secrets, and UI placeholders while keeping multi-line text."""
    if not raw_text:
        return None
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return None
    text = " ".join(lines)

    text = COMMENT_PREFIX_RE.sub("", text).strip()
    if text.endswith("*/") or text.endswith("-->"):
        text = re.sub(r"(?:\*/|-->)\s*$", "", text).strip()

    if len(text) < 1 or len(text) > 800:
        return None
    if _is_ui_placeholder(text):
        return None
    if URL_OR_PATH_RE.search(text):
        return None
    if SECRET_TOKEN_RE.search(text):
        return None

    zh_chars = ZH_RE.findall(text)
    if len(zh_chars) >= 1:
        return text

    if CLI_CMD_RE.search(text) or CODE_SYNTAX_RE.search(text):
        return None
    if any(sym in text for sym in ("=", "_", "/", "\\", "[", "]", "(", ")", "<", ">", "@", "$", "%")):
        return None
    words = re.findall(r"[a-zA-Z']+", text)
    if 2 <= len(words) <= 45:
        return text

    return None


class SentenceStateMachine:
    """
    Pure testable state machine for 2-stage live translation & sentence boundary commit:
    - Live typing -> emits live text immediately, does NOT advance baseline.
    - Pause >= pause_delay_sec -> emits pause-translation for full current sentence.
    - Commit (Enter / window switch in 'auto' mode, or ONLY manual 断句 button/hotkey in 'manual' mode).
    """

    def __init__(self, pause_delay_sec: float = 0.45) -> None:
        self.pause_delay_sec = pause_delay_sec
        self.baseline_text = ""
        self.latest_raw_text = ""
        self.active_sentence = ""
        self.last_live_emitted = ""
        self.last_pause_translated = ""
        self.last_typing_ts = 0.0

    def reset_for_new_window(self, initial_raw: Optional[str]) -> None:
        self.baseline_text = initial_raw or ""
        self.latest_raw_text = self.baseline_text
        self.active_sentence = ""
        self.last_live_emitted = ""
        self.last_pause_translated = ""
        self.last_typing_ts = 0.0

    def update(
        self,
        now: float,
        cur_raw: Optional[str],
        enter_pressed: bool = False,
        manual_commit: bool = False,
        allow_clear_on_empty: bool = True,
    ) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Process one sampler tick.
        Returns (live_text_or_none, pause_translate_text_or_none, committed_text_or_none).
        """
        live_out: Optional[str] = None
        pause_out: Optional[str] = None
        commit_out: Optional[str] = None

        # Handle chat input box clearing on Enter (in 'auto' mode)
        if enter_pressed and cur_raw is not None and cur_raw.strip() == "" and self.latest_raw_text.strip() != "":
            delta = extract_new_delta(self.baseline_text, self.latest_raw_text)
            cleaned = clean_and_validate_input(delta) or self.active_sentence
            self.baseline_text = ""
            self.latest_raw_text = ""
            self.active_sentence = ""
            self.last_live_emitted = ""
            self.last_pause_translated = ""
            return None, None, cleaned or None

        if cur_raw is not None:
            if len(cur_raw) < len(self.baseline_text):
                self.baseline_text = cur_raw
            self.latest_raw_text = cur_raw

        delta = extract_new_delta(self.baseline_text, self.latest_raw_text)
        # Huge paste guard
        if len(delta) > 600:
            self.baseline_text = self.latest_raw_text
            self.active_sentence = ""
            self.last_live_emitted = ""
            self.last_pause_translated = ""
            return None, None, None

        cleaned = clean_and_validate_input(delta)

        if enter_pressed or manual_commit:
            to_commit = cleaned or self.active_sentence
            self.baseline_text = self.latest_raw_text
            self.active_sentence = ""
            self.last_live_emitted = ""
            self.last_pause_translated = ""
            if to_commit:
                commit_out = to_commit
            return None, None, commit_out

        if cleaned:
            self.active_sentence = cleaned
            if cleaned != self.last_live_emitted:
                self.last_live_emitted = cleaned
                live_out = cleaned
        elif not delta.strip():
            # Only wipe active UI sentence if user actually backspaced to empty (in manual mode, keep sentence on chat submit!)
            if self.active_sentence and allow_clear_on_empty:
                self.active_sentence = ""
                self.last_live_emitted = ""
                self.last_pause_translated = ""
                live_out = ""

        if (
            self.active_sentence
            and self.last_typing_ts > 0
            and (now - self.last_typing_ts) >= max(0.2, self.pause_delay_sec)
            and self.active_sentence != self.last_pause_translated
        ):
            self.last_pause_translated = self.active_sentence
            pause_out = self.active_sentence

        return live_out, pause_out, None


class InputSniffer:
    """
    Cross-platform typing sniffer:
    - Windows: Zero-lag WH_KEYBOARD_LL hook + dedicated COM STA UI Automation sampler (25ms micro-poll)
    - macOS: Quartz CGEventSource + Cocoa AXUIElement Accessibility sampler
    - Supports both 'auto' (Enter / window-switch / manual) and 'manual' (ONLY button/hotkey 断句) commit modes
    """

    def __init__(
        self,
        on_live_typing: Callable[[str], None],
        on_pause_translate: Callable[[str], None],
        on_sentence_committed: Callable[[str], None],
        get_ignored_processes: Callable[[], List[str]],
        get_pause_delay_sec: Callable[[], float],
        on_typing_activity: Optional[Callable[[], None]] = None,
        get_commit_mode: Optional[Callable[[], str]] = None,
        get_commit_hotkey: Optional[Callable[[], str]] = None,
        on_hotkey_commit: Optional[Callable[[], None]] = None,
    ) -> None:
        self.on_live_typing = on_live_typing
        self.on_pause_translate = on_pause_translate
        self.on_sentence_committed = on_sentence_committed
        self.get_ignored_processes = get_ignored_processes
        self.get_pause_delay_sec = get_pause_delay_sec
        self.on_typing_activity = on_typing_activity
        self.get_commit_mode = get_commit_mode or (lambda: "auto")
        self.get_commit_hotkey = get_commit_hotkey or (lambda: "Alt+Z")
        self.on_hotkey_commit = on_hotkey_commit

        self.paused = False
        self._own_pid = os.getpid()
        self._stop_event = threading.Event()
        self._sample_event = threading.Event()

        self._ctrl_down = False
        self._shift_down = False
        self._alt_down = False
        self._win_down = False
        self._last_typing_ts = 0.0
        self._last_ime_vk_ts = 0.0
        self._last_activity_emit_ts = 0.0
        self._last_hotkey_ts = 0.0
        self._last_was_backspace = False
        self._enter_triggered = False
        self._manual_commit_requested = False

        self._ascii_lock = threading.Lock()
        self._ascii_fallback_buf = ""
        self._woken_hwnds: List[int] = []

        self._hook_thread: Optional[threading.Thread] = None
        self._hook_thread_id: int = 0
        self._worker_thread: Optional[threading.Thread] = None
        self._hook_ref = None

    def start(self) -> None:
        self._stop_event.clear()
        if IS_WIN:
            self._hook_thread = threading.Thread(target=self._run_keyboard_hook, name="T2E-KeyHook", daemon=True)
            self._worker_thread = threading.Thread(target=self._run_uia_sampler, name="T2E-UIASampler", daemon=True)
            self._hook_thread.start()
            self._worker_thread.start()
        elif IS_MAC:
            self._worker_thread = threading.Thread(target=self._run_macos_sampler, name="T2E-MacAX", daemon=True)
            self._worker_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._sample_event.set()
        if IS_WIN and self._hook_thread_id:
            user32.PostThreadMessageW(self._hook_thread_id, WM_QUIT, 0, 0)

    def commit_manual(self) -> None:
        """Called when user clicks the 断句 button or triggers the global 断句 hotkey."""
        self._manual_commit_requested = True
        self._sample_event.set()

    # ------------------------------------------------------------------
    # Windows Keyboard Hook + UIA Sampler
    # ------------------------------------------------------------------
    def _run_keyboard_hook(self) -> None:
        self._hook_thread_id = kernel32.GetCurrentThreadId()

        def _proc(nCode: int, wParam: int, lParam: int) -> int:
            if nCode >= 0 and not self.paused:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                vk = kb.vkCode
                is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                is_up = wParam in (WM_KEYUP, WM_SYSKEYUP)

                if vk in (VK_CONTROL, VK_LCONTROL, VK_RCONTROL):
                    self._ctrl_down = is_down
                elif vk in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT):
                    self._shift_down = is_down
                elif vk in (VK_MENU, VK_LMENU, VK_RMENU):
                    self._alt_down = is_down
                elif vk in (VK_LWIN, VK_RWIN):
                    self._win_down = is_down
                elif is_down and matches_win_hotkey(
                    self.get_commit_hotkey(),
                    self._ctrl_down,
                    self._alt_down,
                    self._shift_down,
                    self._win_down,
                    vk,
                ):
                    now = time.monotonic()
                    if (now - self._last_hotkey_ts) >= 0.28:
                        self._last_hotkey_ts = now
                        if self.on_hotkey_commit:
                            try:
                                self.on_hotkey_commit()
                            except Exception:
                                pass
                        else:
                            self.commit_manual()
                elif is_down and not self._ctrl_down and not self._alt_down and not self._win_down:
                    now = time.monotonic()
                    if vk == VK_PROCESSKEY:
                        self._last_ime_vk_ts = now
                    if vk == VK_RETURN:
                        if self._shift_down or self.get_commit_mode() == "manual":
                            # Shift+Enter newline or manual-only commit mode: never auto-split on Enter!
                            self._last_was_backspace = False
                            self._last_typing_ts = now
                            self._sample_event.set()
                        else:
                            self._enter_triggered = True
                            self._sample_event.set()
                    elif (
                        vk in (VK_PROCESSKEY, VK_PACKET, VK_SPACE, VK_BACK)
                        or (0x30 <= vk <= 0x5A)
                        or (0x60 <= vk <= 0x6F)
                        or (0xBA <= vk <= 0xE2)
                    ):
                        self._last_was_backspace = vk == VK_BACK
                        self._last_typing_ts = now
                        self._update_ascii_buffer(vk)
                        self._sample_event.set()
                elif is_up and not self._ctrl_down and not self._alt_down:
                    if vk in (VK_SPACE, VK_PROCESSKEY, VK_PACKET) or (0x30 <= vk <= 0x39):
                        self._last_was_backspace = False
                        self._last_typing_ts = time.monotonic()
                        self._sample_event.set()

            return user32.CallNextHookEx(None, nCode, wParam, lParam)

        self._hook_ref = HOOKPROC(_proc)
        hmod = kernel32.GetModuleHandleW(None)
        hhook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_ref, hmod, 0)
        if not hhook:
            hhook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_ref, None, 0)
        if not hhook:
            return

        msg = wintypes.MSG()
        try:
            while not self._stop_event.is_set():
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            user32.UnhookWindowsHookEx(hhook)

    def _update_ascii_buffer(self, vk: int) -> None:
        with self._ascii_lock:
            if vk in (VK_PROCESSKEY, VK_PACKET):
                return
            if vk == VK_BACK:
                self._ascii_fallback_buf = self._ascii_fallback_buf[:-1]
            elif vk == VK_SPACE:
                if self._ascii_fallback_buf and not self._ascii_fallback_buf.endswith(" "):
                    self._ascii_fallback_buf += " "
            elif 0x41 <= vk <= 0x5A:
                ch = chr(vk)
                self._ascii_fallback_buf += ch if self._shift_down else ch.lower()
            elif 0x30 <= vk <= 0x39 and not self._shift_down:
                self._ascii_fallback_buf += chr(vk)
            elif vk == 0xBE and not self._shift_down:
                self._ascii_fallback_buf += "."
            elif vk == 0xBC and not self._shift_down:
                self._ascii_fallback_buf += ","
            elif vk == 0xBF and self._shift_down:
                self._ascii_fallback_buf += "?"
            if len(self._ascii_fallback_buf) > 400:
                self._ascii_fallback_buf = self._ascii_fallback_buf[-400:]

    @staticmethod
    def _get_window_class(hwnd: int) -> str:
        if not IS_WIN or not hwnd:
            return ""
        buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, buf, 128)
        return buf.value

    def _wake_chromium_accessibility(self, hwnd: int) -> None:
        """Chromium/Electron windows lazily enable UIA only after IAccessible is touched."""
        if not IS_WIN or not hwnd or hwnd in self._woken_hwnds:
            return
        cls = self._get_window_class(hwnd)
        if not (cls.startswith("Chrome_WidgetWin") or cls.startswith("CefBrowserWindow")):
            return
        self._woken_hwnds.append(hwnd)
        if len(self._woken_hwnds) > 32:
            self._woken_hwnds.pop(0)
        try:
            ctrl = auto.ControlFromHandle(hwnd)
            if ctrl:
                ctrl.GetLegacyIAccessiblePattern()
            child = user32.FindWindowExW(hwnd, None, "Chrome_RenderWidgetHostHWND", None)
            if child:
                c_ctrl = auto.ControlFromHandle(child)
                if c_ctrl:
                    c_ctrl.GetLegacyIAccessiblePattern()
        except Exception:
            pass

    @staticmethod
    def _read_win32_gui_focus_text(fg_hwnd: int) -> Optional[str]:
        if not IS_WIN:
            return None
        try:
            tid = user32.GetWindowThreadProcessId(fg_hwnd, None)
            if not tid:
                return None
            gti = GUITHREADINFO()
            gti.cbSize = ctypes.sizeof(GUITHREADINFO)
            if not user32.GetGUIThreadInfo(tid, ctypes.byref(gti)) or not gti.hwndFocus:
                return None
            f_hwnd = gti.hwndFocus
            res = ULONG_PTR(0)
            if user32.SendMessageTimeoutW(f_hwnd, WM_GETTEXTLENGTH, 0, 0, SMTO_ABORTIFHUNG, 80, ctypes.byref(res)) == 0:
                return None
            tlen = min(int(res.value), 1200)
            if tlen == 0:
                return ""
            buf = ctypes.create_unicode_buffer(tlen + 2)
            if user32.SendMessageTimeoutW(
                f_hwnd, WM_GETTEXT, tlen + 1, ctypes.addressof(buf), SMTO_ABORTIFHUNG, 100, ctypes.byref(res)
            ):
                return buf.value
        except Exception:
            pass
        return None

    def _read_focused_text(self, fg_hwnd: int = 0) -> Tuple[Optional[str], bool, Tuple[int, ...]]:
        """
        Read full text (including multi-line chat boxes) and runtime_id from focused UI element.
        Returns (text_or_none, is_password, runtime_id).
        """
        try:
            elem = auto.GetFocusedControl()
            if not elem:
                txt = self._read_win32_gui_focus_text(fg_hwnd) if fg_hwnd else None
                return _sanitize_box_text(txt), False, ()

            try:
                if elem.IsPassword:
                    return None, True, ()
            except Exception:
                pass

            runtime_id: Tuple[int, ...] = ()
            try:
                rid = elem.GetRuntimeId()
                if rid:
                    runtime_id = tuple(int(x) for x in rid)
            except Exception:
                pass

            try:
                if elem.ControlTypeName in ("WindowControl", "TitleBarControl", "PaneControl"):
                    if elem.ClassName == "#32769":
                        return None, False, runtime_id
            except Exception:
                pass

            # 1. Fast ValuePattern for standard edit boxes (<=1200 chars)
            vp_val: Optional[str] = None
            try:
                vp = elem.GetPattern(auto.PatternId.ValuePattern)
                if vp and vp.Value is not None:
                    vp_val = str(vp.Value)
                    if 0 < len(vp_val) <= 1200:
                        return _sanitize_box_text(vp_val), False, runtime_id
            except Exception:
                pass

            # 2. TextPattern: prefer full DocumentRange for chat boxes (<=1800 chars)
            try:
                tp = elem.GetPattern(auto.PatternId.TextPattern)
                if tp:
                    doc_range = tp.DocumentRange
                    if doc_range:
                        doc_text = doc_range.GetText(2000)
                        if doc_text is not None and len(doc_text) <= 1800:
                            cleaned_doc = doc_text.rstrip("\r\n")
                            if cleaned_doc or vp_val is None:
                                return _sanitize_box_text(cleaned_doc), False, runtime_id
                    sels = tp.GetSelection()
                    if sels and len(sels) > 0:
                        rng = sels[0].Clone()
                        rng.ExpandToEnclosingUnit(auto.TextUnit.Paragraph)
                        para_text = rng.GetText(800)
                        if para_text is not None and para_text.rstrip("\r\n"):
                            return _sanitize_box_text(para_text.rstrip("\r\n")), False, runtime_id
            except Exception:
                pass

            if vp_val is not None:
                if len(vp_val) > 1200:
                    return _sanitize_box_text("\n".join(vp_val.splitlines()[-4:])), False, runtime_id
                return _sanitize_box_text(vp_val), False, runtime_id

            # 3. LegacyIAccessible fallback
            try:
                lp = elem.GetPattern(auto.PatternId.LegacyIAccessiblePattern)
                if lp and lp.Value is not None and len(lp.Value) <= 1000:
                    return _sanitize_box_text(str(lp.Value)), False, runtime_id
            except Exception:
                pass

            # 4. Win32 WM_GETTEXT fallback
            if fg_hwnd:
                w32_txt = self._read_win32_gui_focus_text(fg_hwnd)
                if w32_txt is not None:
                    return _sanitize_box_text(w32_txt), False, runtime_id

            return None, False, runtime_id
        except Exception:
            if fg_hwnd:
                return _sanitize_box_text(self._read_win32_gui_focus_text(fg_hwnd)), False, ()
            return None, False, ()

    def _run_uia_sampler(self) -> None:
        with auto.UIAutomationInitializerInThread():
            auto.Logger.SetLogFile("")
            auto.SetGlobalSearchTimeout(0.1)

            active_hwnd = 0
            active_rid: Tuple[int, ...] = ()
            sm = SentenceStateMachine(pause_delay_sec=self.get_pause_delay_sec())

            while not self._stop_event.is_set():
                now_loop = time.monotonic()
                dt_key = now_loop - self._last_typing_ts
                wait_sec = 0.025 if dt_key < 0.35 else (0.06 if dt_key < 1.2 else 0.15)
                self._sample_event.wait(timeout=wait_sec)
                self._sample_event.clear()

                if self._stop_event.is_set():
                    break
                if self.paused:
                    continue

                sm.pause_delay_sec = self.get_pause_delay_sec()
                commit_mode = self.get_commit_mode()
                manual_now = self._manual_commit_requested
                self._manual_commit_requested = False

                hwnd = int(user32.GetForegroundWindow() or 0)
                if not hwnd:
                    continue

                if get_hwnd_pid(hwnd) == self._own_pid:
                    if manual_now:
                        to_commit = sm.active_sentence
                        sm.active_sentence = ""
                        sm.last_live_emitted = ""
                        sm.last_pause_translated = ""
                        sm.baseline_text = sm.latest_raw_text
                        with self._ascii_lock:
                            self._ascii_fallback_buf = ""
                        if to_commit:
                            self.on_sentence_committed(to_commit)
                    continue

                exe_name = get_hwnd_process_name(hwnd)
                if exe_name and exe_name in [p.lower() for p in self.get_ignored_processes()]:
                    sm.reset_for_new_window(None)
                    with self._ascii_lock:
                        self._ascii_fallback_buf = ""
                    continue

                now = time.monotonic()

                if hwnd != active_hwnd:
                    if commit_mode == "auto" and sm.active_sentence:
                        self.on_sentence_committed(sm.active_sentence)
                    active_hwnd = hwnd
                    self._wake_chromium_accessibility(hwnd)
                    cur_txt, is_pwd, rid = self._read_focused_text(hwnd)
                    active_rid = rid
                    with self._ascii_lock:
                        self._ascii_fallback_buf = ""
                    just_typed = (now - self._last_typing_ts) <= 0.4
                    sm.reset_for_new_window(None if (is_pwd or just_typed) else cur_txt)
                    self._enter_triggered = False
                    continue

                # Emit immediate typing activity wakeup
                if (
                    self.on_typing_activity
                    and self._last_typing_ts > 0
                    and (now - self._last_typing_ts) <= 0.35
                    and (now - self._last_activity_emit_ts) >= 0.35
                ):
                    self._last_activity_emit_ts = now
                    try:
                        self.on_typing_activity()
                    except Exception:
                        pass

                enter_now = self._enter_triggered and (commit_mode != "manual")
                self._enter_triggered = False

                if enter_now and not manual_now and (now - self._last_ime_vk_ts) <= 1.0:
                    time.sleep(0.02)
                    probe_txt, is_pwd, _ = self._read_focused_text(hwnd)
                    if (
                        not is_pwd
                        and probe_txt
                        and not probe_txt.endswith(("\n", "\r"))
                        and sm.latest_raw_text
                        and probe_txt.startswith(sm.latest_raw_text)
                    ):
                        appended = probe_txt[len(sm.latest_raw_text) :]
                        if appended and re.fullmatch(r"[A-Za-z0-9_'-]+", appended):
                            enter_now = False
                            self._last_typing_ts = now

                if enter_now or manual_now:
                    cur_txt, is_pwd, _ = self._read_focused_text(hwnd)
                    if not is_pwd:
                        delta = extract_new_delta(sm.baseline_text, cur_txt or "") if cur_txt is not None else ""
                        cleaned = clean_and_validate_input(delta)
                        if sm.active_sentence and (
                            not cleaned
                            or (ZH_RE.search(sm.active_sentence) and not ZH_RE.search(cleaned))
                        ):
                            to_commit = sm.active_sentence
                        else:
                            to_commit = cleaned or sm.active_sentence

                        sm.baseline_text = cur_txt if cur_txt is not None else sm.latest_raw_text
                        sm.latest_raw_text = sm.baseline_text
                        sm.active_sentence = ""
                        sm.last_live_emitted = ""
                        sm.last_pause_translated = ""
                        sm.last_typing_ts = 0.0
                        self._last_typing_ts = 0.0
                        self._last_was_backspace = False
                        with self._ascii_lock:
                            self._ascii_fallback_buf = ""
                        if to_commit:
                            self.on_sentence_committed(to_commit)
                    continue

                if (now - self._last_typing_ts) > max(4.0, sm.pause_delay_sec + 1.5):
                    continue

                cur_txt, is_pwd, rid = self._read_focused_text(hwnd)
                if is_pwd:
                    sm.reset_for_new_window(None)
                    with self._ascii_lock:
                        self._ascii_fallback_buf = ""
                    continue

                # Only treat RuntimeId change as a brand-new input box if there's NO active mid-sentence
                # AND the box didn't simply extend the existing text (Chromium changes RuntimeId on DOM edits!)
                if (
                    rid
                    and active_rid
                    and rid != active_rid
                    and not sm.active_sentence
                    and (now - self._last_typing_ts) > 3.0
                    and not (cur_txt or "").startswith(sm.latest_raw_text or "\x00")
                ):
                    active_rid = rid
                    sm.reset_for_new_window(cur_txt)
                    with self._ascii_lock:
                        self._ascii_fallback_buf = ""
                    continue
                if rid:
                    active_rid = rid

                effective_txt = cur_txt
                if effective_txt is None:
                    with self._ascii_lock:
                        if self._ascii_fallback_buf:
                            effective_txt = self._ascii_fallback_buf

                sm.last_typing_ts = self._last_typing_ts
                allow_clear = (commit_mode == "auto") or self._last_was_backspace
                live_txt, pause_txt, commit_txt = sm.update(
                    now,
                    effective_txt,
                    enter_pressed=False,
                    manual_commit=False,
                    allow_clear_on_empty=allow_clear,
                )

                # If user submitted chat box on Enter in manual mode (text cleared without backspace),
                # keep sm.active_sentence & UI visible while resetting raw baseline for the next box input.
                if (
                    commit_mode == "manual"
                    and effective_txt is not None
                    and effective_txt.strip() == ""
                    and not self._last_was_backspace
                ):
                    sm.baseline_text = ""
                    sm.latest_raw_text = ""

                if live_txt is not None:
                    self.on_live_typing(live_txt)
                if pause_txt is not None:
                    self.on_pause_translate(pause_txt)
                if commit_txt is not None:
                    self.on_sentence_committed(commit_txt)

    # ------------------------------------------------------------------
    # macOS Native Quartz + Cocoa Accessibility Sampler
    # ------------------------------------------------------------------
    def _run_macos_sampler(self) -> None:
        """
        Zero-dependency macOS typing & text reader using ApplicationServices (AXUIElement)
        and CoreGraphics (CGEventSource). Works across browsers, WeChat, Slack, VS Code, Notes.
        """
        try:
            app_svc = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
            )
            cf = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
            )
        except Exception:
            return

        # CoreFoundation helpers
        cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        cf.CFStringGetCString.restype = ctypes.c_bool
        cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        cf.CFStringGetLength.restype = ctypes.c_long
        cf.CFStringGetLength.argtypes = [ctypes.c_void_p]
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        cf.CFGetTypeID.restype = ctypes.c_ulong
        cf.CFGetTypeID.argtypes = [ctypes.c_void_p]
        cf.CFStringGetTypeID.restype = ctypes.c_ulong

        kCFStringEncodingUTF8 = 0x08000100

        def _cfstr(s: str) -> ctypes.c_void_p:
            return cf.CFStringCreateWithCString(None, s.encode("utf-8"), kCFStringEncodingUTF8)

        def _to_py_str(ref: ctypes.c_void_p) -> Optional[str]:
            if not ref:
                return None
            if cf.CFGetTypeID(ref) != cf.CFStringGetTypeID():
                return None
            n = int(cf.CFStringGetLength(ref))
            buf_len = max(64, n * 4 + 8)
            buf = ctypes.create_string_buffer(buf_len)
            if cf.CFStringGetCString(ref, buf, buf_len, kCFStringEncodingUTF8):
                return buf.value.decode("utf-8", errors="ignore")
            return None

        app_svc.AXUIElementCreateSystemWide.restype = ctypes.c_void_p
        app_svc.AXUIElementCopyAttributeValue.restype = ctypes.c_int32
        app_svc.AXUIElementCopyAttributeValue.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
        ]
        app_svc.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
        app_svc.CGEventSourceSecondsSinceLastEventType.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        app_svc.CGEventSourceKeyState.restype = ctypes.c_bool
        app_svc.CGEventSourceKeyState.argtypes = [ctypes.c_uint32, ctypes.c_uint16]

        try:
            app_svc.AXIsProcessTrusted.restype = ctypes.c_bool
            if not app_svc.AXIsProcessTrusted():
                # Prompt macOS Accessibility sheet once if not yet granted
                pass
        except Exception:
            pass

        sys_wide = app_svc.AXUIElementCreateSystemWide()
        kAXFocused = _cfstr("AXFocusedUIElement")
        kAXValue = _cfstr("AXValue")
        kAXRole = _cfstr("AXRole")

        # macOS virtual keycodes
        MAC_KEYCODES = {"Z": 6, "Q": 12, "X": 7, "SPACE": 49, "F8": 100, "F9": 101}
        VK_RET = 36
        VK_DEL = 51
        VK_SHIFT_L, VK_SHIFT_R = 56, 60
        VK_OPT_L, VK_OPT_R = 58, 61
        VK_CTRL_L = 59
        VK_CMD_L, VK_CMD_R = 55, 54

        def _hotkey_down() -> bool:
            hk = (self.get_commit_hotkey() or "").strip().upper()
            if not hk or hk == "禁用":
                return False
            parts = [p.strip() for p in hk.split("+") if p.strip()]
            opt_req = "ALT" in parts or "OPTION" in parts
            ctrl_req = "CTRL" in parts or "CONTROL" in parts
            shift_req = "SHIFT" in parts
            key_name = parts[-1] if parts else ""
            code = MAC_KEYCODES.get(key_name)
            if code is None:
                return False
            if opt_req and not (app_svc.CGEventSourceKeyState(1, VK_OPT_L) or app_svc.CGEventSourceKeyState(1, VK_OPT_R)):
                return False
            if ctrl_req and not (app_svc.CGEventSourceKeyState(1, VK_CTRL_L) or app_svc.CGEventSourceKeyState(1, VK_CMD_L) or app_svc.CGEventSourceKeyState(1, VK_CMD_R)):
                return False
            if shift_req and not (app_svc.CGEventSourceKeyState(1, VK_SHIFT_L) or app_svc.CGEventSourceKeyState(1, VK_SHIFT_R)):
                return False
            return bool(app_svc.CGEventSourceKeyState(1, code))

        def _read_mac_focused() -> Tuple[Optional[str], bool]:
            if not sys_wide:
                return None, False
            foc = ctypes.c_void_p()
            if app_svc.AXUIElementCopyAttributeValue(sys_wide, kAXFocused, ctypes.byref(foc)) != 0 or not foc.value:
                return None, False
            try:
                role_ref = ctypes.c_void_p()
                if app_svc.AXUIElementCopyAttributeValue(foc, kAXRole, ctypes.byref(role_ref)) == 0 and role_ref.value:
                    role_s = _to_py_str(role_ref) or ""
                    cf.CFRelease(role_ref)
                    if "Secure" in role_s:
                        return None, True
                val_ref = ctypes.c_void_p()
                if app_svc.AXUIElementCopyAttributeValue(foc, kAXValue, ctypes.byref(val_ref)) == 0 and val_ref.value:
                    val_s = _to_py_str(val_ref)
                    cf.CFRelease(val_ref)
                    return _sanitize_box_text(val_s), False
                return None, False
            finally:
                cf.CFRelease(foc)

        sm = SentenceStateMachine(pause_delay_sec=self.get_pause_delay_sec())
        prev_ret = False
        prev_hk = False
        prev_raw: Optional[str] = None
        last_activity_emit = 0.0

        try:
            while not self._stop_event.is_set():
                time.sleep(0.045)
                if self._stop_event.is_set():
                    break
                if self.paused:
                    continue

                now = time.monotonic()
                sm.pause_delay_sec = self.get_pause_delay_sec()
                commit_mode = self.get_commit_mode()

                hk_now = _hotkey_down()
                if hk_now and not prev_hk and self.on_hotkey_commit:
                    self.on_hotkey_commit()
                prev_hk = hk_now

                manual_now = self._manual_commit_requested
                self._manual_commit_requested = False

                ret_down = bool(app_svc.CGEventSourceKeyState(1, VK_RET))
                shift_down = bool(app_svc.CGEventSourceKeyState(1, VK_SHIFT_L) or app_svc.CGEventSourceKeyState(1, VK_SHIFT_R))
                del_down = bool(app_svc.CGEventSourceKeyState(1, VK_DEL))
                enter_edge = ret_down and not prev_ret and not shift_down and (commit_mode != "manual")
                prev_ret = ret_down

                secs_since_key = float(app_svc.CGEventSourceSecondsSinceLastEventType(1, 10))
                if secs_since_key < 0.3:
                    self._last_typing_ts = now - secs_since_key
                    if self.on_typing_activity and (now - last_activity_emit) >= 0.35:
                        last_activity_emit = now
                        try:
                            self.on_typing_activity()
                        except Exception:
                            pass

                cur_txt, is_pwd = _read_mac_focused()
                if is_pwd:
                    sm.reset_for_new_window(None)
                    continue

                if manual_now or enter_edge:
                    to_commit = clean_and_validate_input(
                        extract_new_delta(sm.baseline_text, cur_txt or "")
                    ) or sm.active_sentence
                    sm.baseline_text = cur_txt if cur_txt is not None else sm.latest_raw_text
                    sm.latest_raw_text = sm.baseline_text
                    sm.active_sentence = ""
                    sm.last_live_emitted = ""
                    sm.last_pause_translated = ""
                    if to_commit:
                        self.on_sentence_committed(to_commit)
                    prev_raw = cur_txt
                    continue

                if cur_txt is not None and cur_txt != prev_raw:
                    self._last_typing_ts = now
                    prev_raw = cur_txt

                sm.last_typing_ts = self._last_typing_ts
                live_txt, pause_txt, commit_txt = sm.update(
                    now,
                    cur_txt,
                    enter_pressed=False,
                    manual_commit=False,
                    allow_clear_on_empty=(commit_mode == "auto" or del_down),
                )
                if (
                    commit_mode == "manual"
                    and cur_txt is not None
                    and cur_txt.strip() == ""
                    and not del_down
                ):
                    sm.baseline_text = ""
                    sm.latest_raw_text = ""

                if live_txt is not None:
                    self.on_live_typing(live_txt)
                if pause_txt is not None:
                    self.on_pause_translate(pause_txt)
                if commit_txt is not None:
                    self.on_sentence_committed(commit_txt)
        finally:
            for ref in (sys_wide, kAXFocused, kAXValue, kAXRole):
                if ref:
                    try:
                        cf.CFRelease(ref)
                    except Exception:
                        pass
