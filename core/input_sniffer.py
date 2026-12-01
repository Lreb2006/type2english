from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import re
import threading
import time
from typing import Callable, List, Optional, Tuple

import uiautomation as auto

# Win32 Constants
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
VK_V = 0x56
VK_X = 0x58
VK_Z = 0x5A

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

ZH_RE = re.compile(r"[\u4e00-\u9fff]")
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


def get_hwnd_process_name(hwnd: int) -> str:
    if not hwnd:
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
    if not hwnd:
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


def clean_and_validate_input(raw_text: str) -> Optional[str]:
    """Filter out code syntax, URLs, CLI commands, secrets, and UI placeholders while keeping natural Chinese/English."""
    if not raw_text:
        return None
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return None
    text = lines[-1]

    text = COMMENT_PREFIX_RE.sub("", text).strip()
    if text.endswith("*/") or text.endswith("-->"):
        text = re.sub(r"(?:\*/|-->)\s*$", "", text).strip()

    if len(text) < 1 or len(text) > 360:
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
    Pure testable state machine for 2-stage live translation & explicit sentence boundary commit:
    1. Live typing -> emits live text immediately, does NOT advance baseline.
    2. Pause >= pause_delay_sec -> emits pause-translation for full current sentence, does NOT advance baseline.
    3. Commit (Enter / manual 断句 button / window switch) -> commits confirmed sentence and advances baseline.
    """

    def __init__(self, pause_delay_sec: float = 1.1) -> None:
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
    ) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Process one sampler tick.
        Returns (live_text_or_none, pause_translate_text_or_none, committed_text_or_none).
        """
        live_out: Optional[str] = None
        pause_out: Optional[str] = None
        commit_out: Optional[str] = None

        # Handle chat input box clearing on Enter (e.g. WeChat/Feishu sent message)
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
        if len(delta) > 220:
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
            # User backspaced all newly typed characters back to baseline
            if self.active_sentence:
                self.active_sentence = ""
                self.last_live_emitted = ""
                self.last_pause_translated = ""
                live_out = ""

        if (
            self.active_sentence
            and self.last_typing_ts > 0
            and (now - self.last_typing_ts) >= max(0.3, self.pause_delay_sec)
            and self.active_sentence != self.last_pause_translated
        ):
            self.last_pause_translated = self.active_sentence
            pause_out = self.active_sentence

        return live_out, pause_out, None


class InputSniffer:
    """
    Cross-application Windows typing sniffer:
    - Zero-lag WH_KEYBOARD_LL hook
    - Dedicated COM STA UI Automation sampler
    - Two-stage live mirror + configurable pause translation + Enter/manual 断句 commit
    """

    def __init__(
        self,
        on_live_typing: Callable[[str], None],
        on_pause_translate: Callable[[str], None],
        on_sentence_committed: Callable[[str], None],
        get_ignored_processes: Callable[[], List[str]],
        get_pause_delay_sec: Callable[[], float],
        on_typing_activity: Optional[Callable[[], None]] = None,
    ) -> None:
        self.on_live_typing = on_live_typing
        self.on_pause_translate = on_pause_translate
        self.on_sentence_committed = on_sentence_committed
        self.get_ignored_processes = get_ignored_processes
        self.get_pause_delay_sec = get_pause_delay_sec
        self.on_typing_activity = on_typing_activity

        self.paused = False
        self._own_pid = os.getpid()
        self._stop_event = threading.Event()
        self._sample_event = threading.Event()

        self._ctrl_down = False
        self._shift_down = False
        self._alt_down = False
        self._win_down = False
        self._last_typing_ts = 0.0
        self._last_activity_emit_ts = 0.0
        self._just_pasted_until = 0.0
        self._enter_triggered = False
        self._manual_commit_requested = False
        self._typed_since_commit = False

        self._ascii_lock = threading.Lock()
        self._ascii_fallback_buf = ""
        self._woken_hwnds: List[int] = []

        self._hook_thread: Optional[threading.Thread] = None
        self._hook_thread_id: int = 0
        self._worker_thread: Optional[threading.Thread] = None
        self._hook_ref: Optional[HOOKPROC] = None

    def start(self) -> None:
        self._stop_event.clear()
        self._hook_thread = threading.Thread(target=self._run_keyboard_hook, name="T2E-KeyHook", daemon=True)
        self._worker_thread = threading.Thread(target=self._run_uia_sampler, name="T2E-UIASampler", daemon=True)
        self._hook_thread.start()
        self._worker_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._sample_event.set()
        if self._hook_thread_id:
            user32.PostThreadMessageW(self._hook_thread_id, WM_QUIT, 0, 0)

    def commit_manual(self) -> None:
        """Called when user clicks the 断句 button on the floating card."""
        self._manual_commit_requested = True
        self._sample_event.set()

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
                elif is_down:
                    if self._ctrl_down and vk in (VK_V, VK_X, VK_Z):
                        self._just_pasted_until = time.monotonic() + 0.75
                        self._typed_since_commit = False
                        with self._ascii_lock:
                            self._ascii_fallback_buf = ""
                        self._sample_event.set()
                    elif not self._ctrl_down and not self._alt_down and not self._win_down:
                        now = time.monotonic()
                        if vk == VK_RETURN:
                            self._enter_triggered = True
                            self._sample_event.set()
                        elif (
                            vk == VK_PROCESSKEY
                            or vk == VK_SPACE
                            or vk == VK_BACK
                            or (0x30 <= vk <= 0x5A)
                            or (0xBA <= vk <= 0xDE)
                        ):
                            self._typed_since_commit = True
                            self._last_typing_ts = now
                            self._update_ascii_buffer(vk)
                            self._sample_event.set()
                elif is_up and not self._ctrl_down and not self._alt_down:
                    if vk in (VK_SPACE, VK_PROCESSKEY) or (0x31 <= vk <= 0x39):
                        self._typed_since_commit = True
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
            if vk == VK_PROCESSKEY:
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
            if len(self._ascii_fallback_buf) > 220:
                self._ascii_fallback_buf = self._ascii_fallback_buf[-220:]

    @staticmethod
    def _get_window_class(hwnd: int) -> str:
        if not hwnd:
            return ""
        buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, buf, 128)
        return buf.value

    def _wake_chromium_accessibility(self, hwnd: int) -> None:
        """Chromium/Electron windows lazily enable UIA only after IAccessible is touched."""
        if not hwnd or hwnd in self._woken_hwnds:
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
        """Win32 fallback using GetGUIThreadInfo + SendMessageTimeoutW(WM_GETTEXT)."""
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
            if user32.SendMessageTimeoutW(f_hwnd, WM_GETTEXTLENGTH, 0, 0, SMTO_ABORTIFHUNG, 100, ctypes.byref(res)) == 0:
                return None
            tlen = min(int(res.value), 512)
            if tlen == 0:
                return ""
            buf = ctypes.create_unicode_buffer(tlen + 2)
            if user32.SendMessageTimeoutW(
                f_hwnd, WM_GETTEXT, tlen + 1, ctypes.addressof(buf), SMTO_ABORTIFHUNG, 120, ctypes.byref(res)
            ):
                return buf.value
        except Exception:
            pass
        return None

    def _read_focused_text(self, fg_hwnd: int = 0) -> Tuple[Optional[str], bool, Tuple[int, ...]]:
        """
        Read text and runtime_id from currently focused UI control via UIA GetFocusedControl(),
        with Win32 WM_GETTEXT fallback for classic controls.
        Returns (text_or_none, is_password, runtime_id).
        """
        def _sanitize(txt: Optional[str]) -> Optional[str]:
            if txt is not None and not ZH_RE.search(txt) and _is_ui_placeholder(txt):
                return ""
            return txt

        try:
            elem = auto.GetFocusedControl()
            if not elem:
                txt = self._read_win32_gui_focus_text(fg_hwnd) if fg_hwnd else None
                return _sanitize(txt), False, ()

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

            # 1. Fast ValuePattern for standard single/short edit boxes (<=500 chars)
            vp_val: Optional[str] = None
            try:
                vp = elem.GetPattern(auto.PatternId.ValuePattern)
                if vp and vp.Value is not None:
                    vp_val = str(vp.Value)
                    if 0 < len(vp_val) <= 500:
                        return _sanitize(vp_val), False, runtime_id
            except Exception:
                pass

            # 2. TextPattern (VS Code, Chromium, RichEdit, Word, Notepad, Qt)
            try:
                tp = elem.GetPattern(auto.PatternId.TextPattern)
                if tp:
                    sels = tp.GetSelection()
                    if sels and len(sels) > 0:
                        rng = sels[0].Clone()
                        rng.ExpandToEnclosingUnit(auto.TextUnit.Paragraph)
                        para_text = rng.GetText(500)
                        if para_text is not None and para_text.rstrip("\r\n"):
                            return _sanitize(para_text.rstrip("\r\n")), False, runtime_id
                    doc_range = tp.DocumentRange
                    if doc_range:
                        doc_text = doc_range.GetText(500)
                        if doc_text is not None:
                            cleaned_doc = doc_text.rstrip("\r\n")
                            if cleaned_doc or vp_val is None:
                                return _sanitize(cleaned_doc), False, runtime_id
            except Exception:
                pass

            if vp_val is not None:
                if len(vp_val) > 500:
                    return _sanitize("\n".join(vp_val.splitlines()[-3:])), False, runtime_id
                return _sanitize(vp_val), False, runtime_id

            # 3. LegacyIAccessible fallback
            try:
                lp = elem.GetPattern(auto.PatternId.LegacyIAccessiblePattern)
                if lp and lp.Value is not None and len(lp.Value) <= 600:
                    return _sanitize(str(lp.Value)), False, runtime_id
            except Exception:
                pass

            # 4. Win32 WM_GETTEXT fallback
            if fg_hwnd:
                w32_txt = self._read_win32_gui_focus_text(fg_hwnd)
                if w32_txt is not None:
                    return _sanitize(w32_txt), False, runtime_id

            return None, False, runtime_id
        except Exception:
            if fg_hwnd:
                return _sanitize(self._read_win32_gui_focus_text(fg_hwnd)), False, ()
            return None, False, ()

    def _run_uia_sampler(self) -> None:
        with auto.UIAutomationInitializerInThread():
            auto.Logger.SetLogFile("")
            auto.SetGlobalSearchTimeout(0.1)

            active_hwnd = 0
            active_rid: Tuple[int, ...] = ()
            sm = SentenceStateMachine(pause_delay_sec=self.get_pause_delay_sec())

            while not self._stop_event.is_set():
                self._sample_event.wait(timeout=0.09)
                self._sample_event.clear()

                if self._stop_event.is_set():
                    break
                if self.paused:
                    continue

                sm.pause_delay_sec = self.get_pause_delay_sec()
                manual_now = self._manual_commit_requested
                self._manual_commit_requested = False

                hwnd = int(user32.GetForegroundWindow() or 0)
                if not hwnd:
                    continue

                if get_hwnd_pid(hwnd) == self._own_pid:
                    if manual_now and sm.active_sentence:
                        _, _, committed = sm.update(time.monotonic(), None, enter_pressed=False, manual_commit=True)
                        with self._ascii_lock:
                            self._ascii_fallback_buf = ""
                        if committed:
                            self.on_sentence_committed(committed)
                    continue

                exe_name = get_hwnd_process_name(hwnd)
                if exe_name and exe_name in [p.lower() for p in self.get_ignored_processes()]:
                    sm.reset_for_new_window(None)
                    with self._ascii_lock:
                        self._ascii_fallback_buf = ""
                    continue

                now = time.monotonic()

                if hwnd != active_hwnd:
                    if sm.active_sentence:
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

                # Emit immediate typing activity wakeup (even while Chinese IME Pinyin is still composing)
                if (
                    self.on_typing_activity
                    and self._last_typing_ts > 0
                    and (now - self._last_typing_ts) <= 0.35
                    and (now - self._last_activity_emit_ts) >= 0.4
                ):
                    self._last_activity_emit_ts = now
                    try:
                        self.on_typing_activity()
                    except Exception:
                        pass

                enter_now = self._enter_triggered
                self._enter_triggered = False

                if enter_now or manual_now:
                    # Read IMMEDIATELY with zero artificial sleep so post-Enter DOM clear / placeholder does not race ahead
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

                        sm.baseline_text = cur_txt or ""
                        sm.latest_raw_text = cur_txt or ""
                        sm.active_sentence = ""
                        sm.last_live_emitted = ""
                        sm.last_pause_translated = ""
                        sm.last_typing_ts = 0.0
                        self._typed_since_commit = False
                        self._last_typing_ts = 0.0
                        with self._ascii_lock:
                            self._ascii_fallback_buf = ""
                        if to_commit:
                            self.on_sentence_committed(to_commit)
                    continue

                # If user hasn't typed any character key since commit/window switch, silently sync baseline only
                if not self._typed_since_commit:
                    if (now - self._last_typing_ts) <= 1.2:
                        cur_txt, is_pwd, _ = self._read_focused_text(hwnd)
                        if not is_pwd and cur_txt is not None:
                            sm.baseline_text = cur_txt
                            sm.latest_raw_text = cur_txt
                    continue

                if (now - self._last_typing_ts) > max(4.0, sm.pause_delay_sec + 1.5):
                    continue

                if (now - self._last_typing_ts) < 0.35:
                    time.sleep(0.035)

                cur_txt, is_pwd, rid = self._read_focused_text(hwnd)
                if is_pwd:
                    sm.reset_for_new_window(None)
                    with self._ascii_lock:
                        self._ascii_fallback_buf = ""
                    continue

                # Same-window focus switched to a different input box after a pause
                if rid and active_rid and rid != active_rid and (now - self._last_typing_ts) > 0.6:
                    if sm.active_sentence:
                        self.on_sentence_committed(sm.active_sentence)
                    active_rid = rid
                    sm.reset_for_new_window(cur_txt)
                    with self._ascii_lock:
                        self._ascii_fallback_buf = ""
                    continue
                if rid:
                    active_rid = rid

                if now < self._just_pasted_until:
                    if cur_txt is not None:
                        sm.reset_for_new_window(cur_txt)
                    with self._ascii_lock:
                        self._ascii_fallback_buf = ""
                    continue

                # If UIA & WM_GETTEXT could not read custom canvas input, use ASCII fallback buffer
                effective_txt = cur_txt
                if effective_txt is None:
                    with self._ascii_lock:
                        if self._ascii_fallback_buf:
                            effective_txt = self._ascii_fallback_buf

                sm.last_typing_ts = self._last_typing_ts
                live_txt, pause_txt, commit_txt = sm.update(
                    now, effective_txt, enter_pressed=enter_now, manual_commit=False
                )

                if enter_now:
                    with self._ascii_lock:
                        self._ascii_fallback_buf = ""

                if live_txt is not None:
                    self.on_live_typing(live_txt)
                if pause_txt is not None:
                    self.on_pause_translate(pause_txt)
                if commit_txt is not None:
                    self.on_sentence_committed(commit_txt)
