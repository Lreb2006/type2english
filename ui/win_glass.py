from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import platform
import random
import sys
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPixmap

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if IS_WIN:
    user32 = ctypes.windll.user32
    dwmapi = ctypes.windll.dwmapi

    GWL_EXSTYLE = -20
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_TOPMOST = 0x00000008
    SWP_NOMOVE = 0x0002
    SWP_NOSIZE = 0x0001
    SWP_NOACTIVATE = 0x0010
    HWND_TOPMOST = -1

    GetWindowLongPtr = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    SetWindowLongPtr = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)

    # Windows 11 DWM attributes
    DWMWA_USE_IMMERSIVE_DARK_MODE = 20
    DWMWA_WINDOW_CORNER_PREFERENCE = 33
    DWMWCP_ROUND = 2  # Native GPU-antialiased 8px rounded corners + native soft drop shadow
    DWMWA_BORDER_COLOR = 34
    FROST_BORDER_COLORREF = 0x00F2EFEF  # Soft luminous white-frost rim (BGR)

    # SetWindowCompositionAttribute constants
    WCA_ACCENT_POLICY = 19
    ACCENT_ENABLE_BLURBEHIND = 3
    ACCENT_ENABLE_ACRYLICBLURBEHIND = 4

    # AABBGGRR: alpha=0x8E (~56%) white luminosity layer over DWM live 30px Gaussian blur
    WHITE_ACRYLIC_GRADIENT = 0x8EFFFFFF

    class ACCENT_POLICY(ctypes.Structure):
        _fields_ = [
            ("AccentState", ctypes.c_int),
            ("AccentFlags", ctypes.c_int),
            ("GradientColor", ctypes.c_uint32),
            ("AnimationId", ctypes.c_int),
        ]

    class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
        _fields_ = [
            ("Attribute", ctypes.c_int),
            ("Data", ctypes.POINTER(ACCENT_POLICY)),
            ("SizeOfData", ctypes.c_size_t),
        ]


def _mac_uses_stret_for_rect(machine: str = "") -> bool:
    """On x86_64 macOS, returning CGRect (32 bytes > 16B) requires objc_msgSend_stret; arm64 uses objc_msgSend."""
    arch = (machine or platform.machine() or "").strip().lower()
    return arch in ("x86_64", "amd64", "i386")


def _mac_configure_floating_glass(ns_view_ptr: int, add_vibrancy: bool = True) -> None:
    """Configure macOS NSWindow / NSPanel / NSVisualEffectView safely via ctypes Objective-C runtime."""
    if not IS_MAC or not ns_view_ptr:
        return
    try:
        objc = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]

        def _call(ret_t, *arg_t, use_stret: bool = False):
            sym = getattr(objc, "objc_msgSend_stret", objc.objc_msgSend) if use_stret else objc.objc_msgSend
            return ctypes.cast(sym, ctypes.CFUNCTYPE(ret_t, *arg_t))

        msg_id0 = _call(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        msg_id_ulong = _call(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong)
        msg_bool_id = _call(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        msg_ulong0 = _call(ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)
        msg_void_long = _call(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)
        msg_void_bool = _call(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool)
        msg_void_ulong = _call(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong)

        sel_window = objc.sel_registerName(b"window")
        ns_win = msg_id0(ctypes.c_void_p(ns_view_ptr), sel_window)
        if not ns_win:
            return

        # NSFloatingWindowLevel = 3
        msg_void_long(ns_win, objc.sel_registerName(b"setLevel:"), 3)
        msg_void_bool(ns_win, objc.sel_registerName(b"setHidesOnDeactivate:"), False)
        # NSWindowCollectionBehaviorCanJoinAllSpaces (1) | Stationary (16) | FullScreenAuxiliary (256)
        msg_void_ulong(ns_win, objc.sel_registerName(b"setCollectionBehavior:"), 1 | 16 | 256)
        msg_void_bool(ns_win, objc.sel_registerName(b"setHasShadow:"), True)

        # Ensure clicks on the floating card do not steal keyboard focus if window is NSPanel
        cls_panel = objc.objc_getClass(b"NSPanel")
        if cls_panel and msg_bool_id(ns_win, objc.sel_registerName(b"isKindOfClass:"), cls_panel):
            cur_mask = int(msg_ulong0(ns_win, objc.sel_registerName(b"styleMask")))
            msg_void_ulong(ns_win, objc.sel_registerName(b"setStyleMask:"), cur_mask | (1 << 7))
            msg_void_bool(ns_win, objc.sel_registerName(b"setBecomesKeyOnlyIfNeeded:"), True)
            msg_void_bool(ns_win, objc.sel_registerName(b"setFloatingPanel:"), True)

        if add_vibrancy:
            cls_vev = objc.objc_getClass(b"NSVisualEffectView")
            if cls_vev:
                arr = msg_id0(ctypes.c_void_p(ns_view_ptr), objc.sel_registerName(b"subviews"))
                cnt = int(msg_ulong0(arr, objc.sel_registerName(b"count"))) if arr else 0
                already = False
                sel_obj_at = objc.sel_registerName(b"objectAtIndex:")
                sel_is_kind = objc.sel_registerName(b"isKindOfClass:")
                for idx in range(cnt):
                    sub = msg_id_ulong(arr, sel_obj_at, idx)
                    if sub and msg_bool_id(sub, sel_is_kind, cls_vev):
                        already = True
                        break
                if not already:
                    class CGRect(ctypes.Structure):
                        _fields_ = [
                            ("x", ctypes.c_double),
                            ("y", ctypes.c_double),
                            ("w", ctypes.c_double),
                            ("h", ctypes.c_double),
                        ]

                    sel_bounds = objc.sel_registerName(b"bounds")
                    if _mac_uses_stret_for_rect() and hasattr(objc, "objc_msgSend_stret"):
                        bounds = CGRect()
                        fn_stret = _call(
                            None, ctypes.POINTER(CGRect), ctypes.c_void_p, ctypes.c_void_p, use_stret=True
                        )
                        fn_stret(ctypes.byref(bounds), ctypes.c_void_p(ns_view_ptr), sel_bounds)
                    else:
                        fn_rect = _call(CGRect, ctypes.c_void_p, ctypes.c_void_p)
                        bounds = fn_rect(ctypes.c_void_p(ns_view_ptr), sel_bounds)

                    alloc_vev = msg_id0(cls_vev, objc.sel_registerName(b"alloc"))
                    fn_init = _call(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, CGRect)
                    vev = fn_init(alloc_vev, objc.sel_registerName(b"initWithFrame:"), bounds)
                    if vev:
                        # Material 12 = HUD/Popover light frost; State 1 = Active; Blending 0 = BehindWindow
                        msg_void_long(vev, objc.sel_registerName(b"setMaterial:"), 12)
                        msg_void_long(vev, objc.sel_registerName(b"setState:"), 1)
                        msg_void_long(vev, objc.sel_registerName(b"setBlendingMode:"), 0)
                        msg_void_ulong(vev, objc.sel_registerName(b"setAutoresizingMask:"), 2 | 16)
                        fn_add = _call(
                            None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p
                        )
                        fn_add(
                            ctypes.c_void_p(ns_view_ptr),
                            objc.sel_registerName(b"addSubview:positioned:relativeTo:"),
                            vev,
                            -1,  # NSWindowBelow
                            None,
                        )
    except Exception:
        pass


def enable_white_acrylic_glass(hwnd: int, dragging: bool = False) -> None:
    """
    Enable real-time white frosted glass across Windows 11 (DWM Acrylic) and macOS (Vibrancy/translucent).
    """
    if not hwnd:
        return
    if IS_MAC:
        _mac_configure_floating_glass(hwnd, add_vibrancy=not dragging)
        return
    if not IS_WIN:
        return

    try:
        dark = ctypes.c_int(0)
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            ctypes.c_uint(DWMWA_USE_IMMERSIVE_DARK_MODE),
            ctypes.byref(dark),
            ctypes.sizeof(dark),
        )
    except Exception:
        pass

    try:
        pref = ctypes.c_int(DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            ctypes.c_uint(DWMWA_WINDOW_CORNER_PREFERENCE),
            ctypes.byref(pref),
            ctypes.sizeof(pref),
        )
    except Exception:
        pass

    try:
        border_col = ctypes.c_uint32(FROST_BORDER_COLORREF)
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            ctypes.c_uint(DWMWA_BORDER_COLOR),
            ctypes.byref(border_col),
            ctypes.sizeof(border_col),
        )
    except Exception:
        pass

    try:
        set_comp = getattr(user32, "SetWindowCompositionAttribute", None)
        if set_comp:
            if dragging:
                policy = ACCENT_POLICY(ACCENT_ENABLE_BLURBEHIND, 0, 0, 0)
            else:
                policy = ACCENT_POLICY(ACCENT_ENABLE_ACRYLICBLURBEHIND, 0, WHITE_ACRYLIC_GRADIENT, 0)
            data = WINDOWCOMPOSITIONATTRIBDATA(
                WCA_ACCENT_POLICY, ctypes.pointer(policy), ctypes.sizeof(policy)
            )
            set_comp(wintypes.HWND(hwnd), ctypes.byref(data))
    except Exception:
        pass


_NOISE_TILE: Optional[QPixmap] = None


def get_frosted_noise_tile() -> QPixmap:
    """Return a deterministic 128x128 sandblasted matte frosted-glass micro-grain tile."""
    global _NOISE_TILE
    if _NOISE_TILE is not None:
        return _NOISE_TILE
    size = 128
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    rng = random.Random(20261201)
    for y in range(size):
        for x in range(size):
            v = rng.randint(0, 19)
            if v <= 3:
                img.setPixelColor(x, y, QColor(255, 255, 255, 16))
            elif v <= 6:
                img.setPixelColor(x, y, QColor(100, 116, 139, 7))
    _NOISE_TILE = QPixmap.fromImage(img)
    return _NOISE_TILE


def set_no_activate(hwnd: int, no_activate: bool = True) -> None:
    """Keep floating window topmost without stealing keyboard focus from user's active app."""
    if not hwnd:
        return
    if IS_MAC:
        _mac_configure_floating_glass(hwnd, add_vibrancy=False)
        return
    if not IS_WIN:
        return

    ex_style = GetWindowLongPtr(hwnd, GWL_EXSTYLE)
    if no_activate:
        new_style = ex_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
    else:
        new_style = (ex_style & ~WS_EX_NOACTIVATE) | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
    SetWindowLongPtr(hwnd, GWL_EXSTYLE, new_style)
    user32.SetWindowPos(
        hwnd,
        HWND_TOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | (SWP_NOACTIVATE if no_activate else 0),
    )
