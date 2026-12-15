"""P2 最小屏幕捕获（Windows / ctypes，仅标准库）。

边界：
* 只捕获**已绑定窗口的客户区**；不接受调用方传入任意 hwnd 的 HTTP 抓取。
* 优先 ``PrintWindow(PW_RENDERFULLCONTENT)``；黑屏时仅在目标窗口是前台且非最小化时
  回退 ``BitBlt``，被遮挡不会假装成功。
* 不读内存、不注入、不模拟游戏输入；只在按钮/热键触发时抓一帧。
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import threading
import time
import uuid
from ctypes import wintypes
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "data", "capture-config.json")

IS_WINDOWS = os.name == "nt"

DEFAULT_PROCESS_PATTERNS = ["arknights", "hypergryph", "明日方舟"]
DEFAULT_TITLE_PATTERNS = ["明日方舟", "arknights"]
DEFAULT_HOTKEY = "Ctrl+Shift+F8"

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
else:  # pragma: no cover - 非 Windows 仅用于导入测试
    user32 = gdi32 = kernel32 = None


class CaptureError(Exception):
    def __init__(self, code: str, message: str, detail: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail or {}

    def as_dict(self) -> Dict[str, Any]:
        return {"code": self.code, "message": self.message, **({"detail": self.detail} if self.detail else {})}


# ---------------------------------------------------------------------------
# DPI / 窗口枚举
# ---------------------------------------------------------------------------

def set_dpi_awareness() -> str:
    if not IS_WINDOWS:
        return "non-windows"
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
        return "system-aware"
    except Exception:
        return "unavailable"


_DPI_STATE = {"value": None}


def ensure_dpi() -> str:
    if _DPI_STATE["value"] is None:
        _DPI_STATE["value"] = set_dpi_awareness()
    return _DPI_STATE["value"]


def _process_name(pid: int) -> str:
    if not IS_WINDOWS or not pid:
        return ""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
        return ""
    finally:
        kernel32.CloseHandle(handle)


def list_windows() -> List[Dict[str, Any]]:
    ensure_dpi()
    if not IS_WINDOWS:
        return []
    out: List[Dict[str, Any]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
        title = title_buf.value.strip()
        if not title:
            return True
        cls_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls_buf, 256)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        rect = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(rect))
        out.append({
            "hwnd": int(hwnd),
            "pid": int(pid.value),
            "process": _process_name(int(pid.value)),
            "title": title,
            "className": cls_buf.value,
            "clientWidth": int(rect.right - rect.left),
            "clientHeight": int(rect.bottom - rect.top),
            "minimized": bool(user32.IsIconic(hwnd)),
            "foreground": int(user32.GetForegroundWindow() or 0) == int(hwnd),
        })
        return True

    user32.EnumWindows(_cb, 0)
    return out


DENY_PROCESSES = {
    "chrome.exe", "msedge.exe", "firefox.exe", "iexplore.exe", "opera.exe",
    "explorer.exe", "deepseek harness.exe", "code.exe", "notepad.exe",
}


def is_game_window(win: Dict[str, Any], process_patterns=None, title_patterns=None) -> bool:
    proc = str(win.get("process") or "").lower()
    title = str(win.get("title") or "").lower()
    for pat in (process_patterns or DEFAULT_PROCESS_PATTERNS):
        if pat.lower() in proc:
            return True
    if proc in DENY_PROCESSES:
        return False
    # 标题兜底只用于非常见的启动器/改名进程；浏览器与桌面进程一律拒绝
    for pat in (title_patterns or DEFAULT_TITLE_PATTERNS):
        if pat.lower() in title:
            return True
    return False


def discover_candidates(config: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    config = config or load_config()
    windows = list_windows()
    for win in windows:
        win["gameCandidate"] = is_game_window(
            win, config.get("processPatterns"), config.get("titlePatterns"))
    candidates = [w for w in windows if w["gameCandidate"]]
    # 候选优先：前台 > 客户区面积大
    candidates.sort(key=lambda w: (0 if w.get("foreground") else 1,
                                   -(w.get("clientWidth", 0) * w.get("clientHeight", 0))))
    return candidates


# ---------------------------------------------------------------------------
# 捕获
# ---------------------------------------------------------------------------

def _client_origin(hwnd: int) -> Tuple[int, int]:
    pt = wintypes.POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
        raise CaptureError("client-rect-failed", "无法取得客户区屏幕坐标")
    return int(pt.x), int(pt.y)


def _capture_printwindow(hwnd: int, w: int, h: int) -> bytes:
    screen = user32.GetDC(None)
    mem = gdi32.CreateCompatibleDC(screen)
    bmp = gdi32.CreateCompatibleBitmap(screen, w, h)
    old = gdi32.SelectObject(mem, bmp)
    try:
        ok = user32.PrintWindow(hwnd, mem, 2)  # PW_RENDERFULLCONTENT
        if not ok:
            raise CaptureError("printwindow-failed", "PrintWindow 调用失败")
        return _dib_bits(mem, bmp, w, h)
    finally:
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(None, screen)


def _capture_screen_bitblt(hwnd: int, w: int, h: int) -> bytes:
    if int(user32.GetForegroundWindow() or 0) != int(hwnd):
        raise CaptureError("occluded", "目标窗口不是前台，屏幕 BitBlt 可能抓到遮挡内容")
    x, y = _client_origin(hwnd)
    screen = user32.GetDC(None)
    mem = gdi32.CreateCompatibleDC(screen)
    bmp = gdi32.CreateCompatibleBitmap(screen, w, h)
    old = gdi32.SelectObject(mem, bmp)
    try:
        SRCCOPY = 0x00CC0020
        CAPTUREBLT = 0x40000000
        if not gdi32.BitBlt(mem, 0, 0, w, h, screen, x, y, SRCCOPY | CAPTUREBLT):
            raise CaptureError("bitblt-failed", "屏幕 BitBlt 捕获失败")
        return _dib_bits(mem, bmp, w, h)
    finally:
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(None, screen)


def _dib_bits(mem, bmp, w: int, h: int) -> bytes:
    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.bmiHeader.biWidth = w
    info.bmiHeader.biHeight = -h  # top-down
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = 0  # BI_RGB
    buf = ctypes.create_string_buffer(w * h * 4)
    got = gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(info), 0)
    if got == 0:
        raise CaptureError("dib-failed", "GetDIBits 读取像素失败")
    return buf.raw


def _bgra_to_rgb(raw: bytes, w: int, h: int) -> bytes:
    out = bytearray(w * h * 3)
    j = 0
    for i in range(0, w * h * 4, 4):
        out[j] = raw[i + 2]
        out[j + 1] = raw[i + 1]
        out[j + 2] = raw[i]
        j += 3
    return bytes(out)


def is_black_frame(rgb: bytes, width: int, height: int, threshold: int = 8,
                   ratio: float = 0.995) -> bool:
    total = width * height
    if total <= 0 or len(rgb) < total * 3:
        return True
    step = max(1, total // 20000)
    dark = 0
    seen = 0
    for px in range(0, total, step):
        i = px * 3
        if max(rgb[i], rgb[i + 1], rgb[i + 2]) <= threshold:
            dark += 1
        seen += 1
    return seen > 0 and dark / seen >= ratio


def _thread_id(hwnd: int) -> int:
    return int(user32.GetWindowThreadProcessId(hwnd, None) or 0)


def _activate_for_capture(hwnd: int) -> int:
    """把目标窗口临时切到前台；返回原前台 hwnd（用于恢复）。

    仅做窗口切换（SetForegroundWindow / SwitchToThisWindow），不发送键鼠输入。
    """
    prev = int(user32.GetForegroundWindow() or 0)
    if prev == int(hwnd):
        return prev
    try:
        user32.SwitchToThisWindow(hwnd, True)
        time.sleep(0.22)
    except Exception:
        pass
    if int(user32.GetForegroundWindow() or 0) != int(hwnd):
        try:
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.2)
        except Exception:
            pass
    if int(user32.GetForegroundWindow() or 0) != int(hwnd):
        raise CaptureError("foreground-failed", "无法把游戏窗口切到前台（系统焦点限制）")
    return prev


def mean_luma(rgb: bytes, width: int, height: int) -> float:
    total = width * height
    if total <= 0 or len(rgb) < total * 3:
        return 0.0
    step = max(1, total // 20000)
    acc = 0
    seen = 0
    for px in range(0, total, step):
        i = px * 3
        acc += 0.2126 * rgb[i] + 0.7152 * rgb[i + 1] + 0.0722 * rgb[i + 2]
        seen += 1
    return round(acc / max(1, seen), 1)


def capture_window(hwnd: int, allow_bitblt_fallback: bool = True,
                   allow_activate: bool = False) -> Dict[str, Any]:
    ensure_dpi()
    if not IS_WINDOWS:
        raise CaptureError("unsupported-platform", "仅 Windows 支持屏幕捕获")
    if not hwnd or not user32.IsWindow(hwnd):
        raise CaptureError("window-not-found", "目标窗口不存在")
    if user32.IsIconic(hwnd):
        raise CaptureError("window-minimized", "目标窗口已最小化，无法捕获")
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        raise CaptureError("client-rect-failed", "无法读取客户区尺寸")
    w = int(rect.right - rect.left)
    h = int(rect.bottom - rect.top)
    if w < 32 or h < 32:
        raise CaptureError("window-too-small", f"客户区过小：{w}x{h}")

    errors = []
    # 1) PrintWindow 不改变前台，最安全；DirectX 窗口通常返回 0/黑屏
    try:
        raw = _capture_printwindow(hwnd, w, h)
        rgb = _bgra_to_rgb(raw, w, h)
        if not is_black_frame(rgb, w, h):
            return {"width": w, "height": h, "rgb": rgb, "method": "printwindow",
                    "activated": False, "origin": _client_origin(hwnd),
                    "meanLuma": mean_luma(rgb, w, h), "likelyMap": mean_luma(rgb, w, h) < 55}
        errors.append({"method": "printwindow", "error": "black-frame"})
    except CaptureError as exc:
        errors.append({"method": "printwindow", "error": exc.code})

    if not allow_bitblt_fallback:
        raise CaptureError("capture-failed", "PrintWindow 不可用，且未允许屏幕回退",
                           {"attempts": errors})

    # 2) 屏幕 BitBlt：必须确保目标窗口前台；允许时临时激活并在结束后恢复
    prev_foreground = int(user32.GetForegroundWindow() or 0)
    activated = False
    try:
        if prev_foreground != int(hwnd):
            if not allow_activate:
                raise CaptureError("occluded", "目标窗口不在前台；为避免抓到遮挡内容，拒绝屏幕捕获",
                                   {"attempts": errors})
            _activate_for_capture(hwnd)
            activated = True
        raw = _capture_screen_bitblt(hwnd, w, h)
        rgb = _bgra_to_rgb(raw, w, h)
        if is_black_frame(rgb, w, h):
            raise CaptureError("black-frame", "捕获结果是黑屏（GPU/独占全屏/受保护内容常见）",
                               {"attempts": errors})
        return {"width": w, "height": h, "rgb": rgb, "method": "screen-bitblt",
                "activated": activated, "origin": _client_origin(hwnd),
                "meanLuma": mean_luma(rgb, w, h), "likelyMap": mean_luma(rgb, w, h) < 55}
    finally:
        if activated and prev_foreground:
            try:
                user32.SetForegroundWindow(prev_foreground)
            except Exception:
                pass
            if int(user32.GetForegroundWindow() or 0) != int(prev_foreground):
                try:
                    user32.SwitchToThisWindow(prev_foreground, True)
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# 配置 / 绑定
# ---------------------------------------------------------------------------

def default_config() -> Dict[str, Any]:
    return {
        "window": None,
        "hotkey": {"combo": DEFAULT_HOTKEY},
        "processPatterns": list(DEFAULT_PROCESS_PATTERNS),
        "titlePatterns": list(DEFAULT_TITLE_PATTERNS),
        "allowAnyWindow": False,
        "updatedAt": None,
    }


def load_config(path: Optional[str] = None) -> Dict[str, Any]:
    target = path or CONFIG_PATH
    cfg = default_config()
    try:
        with open(target, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            cfg.update(data)
    except (OSError, ValueError):
        pass
    if not isinstance(cfg.get("hotkey"), dict):
        cfg["hotkey"] = {"combo": DEFAULT_HOTKEY}
    return cfg


def save_config(config: Dict[str, Any], path: Optional[str] = None) -> None:
    target = path or CONFIG_PATH
    os.makedirs(os.path.dirname(target), exist_ok=True)
    config = dict(config)
    config["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(config, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, target)


def bind_window(hwnd: int, path: Optional[str] = None) -> Dict[str, Any]:
    cfg = load_config(path)
    win = next((w for w in list_windows() if w["hwnd"] == int(hwnd)), None)
    if not win:
        raise CaptureError("window-not-found", "窗口不存在或不可见")
    if not is_game_window(win, cfg.get("processPatterns"), cfg.get("titlePatterns")) and not cfg.get("allowAnyWindow"):
        raise CaptureError("not-game-window", "该窗口不像明日方舟官方客户端；如确认无误，请在配置里开启 allowAnyWindow")
    cfg["window"] = {
        "hwnd": win["hwnd"], "pid": win["pid"], "process": win["process"],
        "title": win["title"], "boundAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    save_config(cfg, path)
    return cfg


def validate_binding(config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = config or load_config()
    win = cfg.get("window")
    if not win:
        raise CaptureError("no-binding", "尚未绑定游戏窗口")
    hwnd = int(win.get("hwnd") or 0)
    if not hwnd or not user32.IsWindow(hwnd):
        raise CaptureError("window-not-found", "已绑定窗口已关闭，请重新选择")
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if int(pid.value) != int(win.get("pid") or 0):
        raise CaptureError("window-changed", "窗口句柄被系统复用（pid 不符），请重新绑定")
    proc = _process_name(int(pid.value))
    if win.get("process") and proc and proc.lower() != str(win["process"]).lower():
        raise CaptureError("window-changed", "绑定进程已变化，请重新绑定")
    return win


# ---------------------------------------------------------------------------
# 热键
# ---------------------------------------------------------------------------

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x0001, 0x0002, 0x0004, 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

_VK_MAP = {f"F{i}": 0x6F + i for i in range(1, 13)}
_VK_MAP.update({chr(c): c for c in range(ord("A"), ord("Z") + 1)})
_VK_MAP.update({str(d): ord(str(d)) for d in range(0, 10)})


def parse_hotkey(combo: str) -> Tuple[int, int, str]:
    parts = [p.strip() for p in str(combo or "").split("+") if p.strip()]
    if not parts:
        raise CaptureError("hotkey-invalid", "热键为空")
    mods = 0
    key = None
    for part in parts:
        low = part.lower()
        if low in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif low in ("shift",):
            mods |= MOD_SHIFT
        elif low in ("alt",):
            mods |= MOD_ALT
        elif low in ("win", "meta"):
            mods |= MOD_WIN
        else:
            token = part.upper()
            if token not in _VK_MAP:
                raise CaptureError("hotkey-invalid", f"不支持的按键：{part}")
            if key is not None:
                raise CaptureError("hotkey-invalid", "只能包含一个主键")
            key = _VK_MAP[token]
    if key is None:
        raise CaptureError("hotkey-invalid", "缺少主键（如 F8）")
    if mods == 0:
        raise CaptureError("hotkey-invalid", "至少需要一个修饰键（Ctrl/Shift/Alt/Win）")
    canonical = "+".join(
        [m for m, bit in (("Ctrl", MOD_CONTROL), ("Shift", MOD_SHIFT), ("Alt", MOD_ALT), ("Win", MOD_WIN)) if mods & bit]
        + [next(k for k, v in _VK_MAP.items() if v == key)]
    )
    return mods, key, canonical


class HotkeyManager:
    """独立线程消息泵；同一组合重复注册会返回冲突。"""

    def __init__(self):
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._ready = threading.Event()
        self._stop = threading.Event()
        self.combo: Optional[str] = None
        self.error: Optional[Dict[str, Any]] = None
        self.active = False

    def start(self, combo: str, callback) -> None:
        self.stop()
        mods, vk, canonical = parse_hotkey(combo)
        self.combo = canonical
        self.error = None
        self.active = False
        self._ready.clear()
        self._stop.clear()

        def _loop():
            self._thread_id = int(kernel32.GetCurrentThreadId())
            ok = user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk)
            if not ok:
                self.error = {"code": "hotkey-conflict", "message": f"热键 {canonical} 已被其他程序占用"}
                self._ready.set()
                return
            self.active = True
            self._ready.set()
            msg = wintypes.MSG()
            while not self._stop.is_set():
                got = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if got == 0 or got == -1:
                    break
                if msg.message == WM_HOTKEY:
                    try:
                        callback()
                    except Exception:
                        pass
            user32.UnregisterHotKey(None, 1)
            self.active = False

        self._thread = threading.Thread(target=_loop, name="blackflow-hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=3.0)

    def stop(self) -> None:
        if self._thread and self._thread.is_alive():
            self._stop.set()
            if self._thread_id:
                user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=2.0)
        self._thread = None
        self._thread_id = None
        self.active = False

    def status(self) -> Dict[str, Any]:
        return {"combo": self.combo, "active": self.active, "error": self.error}


# ---------------------------------------------------------------------------
# 捕获服务（按钮/热键共用）
# ---------------------------------------------------------------------------

def new_capture_id() -> str:
    return "cap_" + uuid.uuid4().hex[:16]


HOTKEY_MANAGER = HotkeyManager()
