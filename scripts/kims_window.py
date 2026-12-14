"""킴스 허브 창: 화면 오른쪽에 붙어 뜨는 Windows 창 (pywebview + 알림 영역 아이콘).

실행: pythonw scripts/kims_window.py  (로그인 때 시작 프로그램 바로가기로 자동 실행)
- 닫기(X)를 누르면 끄지 않고 작업표시줄로 내린다. 끝내기는 알림 영역 아이콘 메뉴에서.
- 켤 때와 '오른쪽에 붙이기'를 누를 때는 작업 영역 오른쪽 끝에 세로로 꽉 차게 붙인다. 너비는 마지막으로 쓴 너비를 기억한다.
- 허브(localhost:18923)가 아직 안 떴으면 기다렸다가 열고, 허브가 다시 뜨면 화면을 새로 불러온다.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import time
import traceback
import urllib.request
from ctypes import wintypes
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = REPO_ROOT / "reports" / "schedule"
STATE_JSON = STATE_DIR / "kims_window.json"
LOG_FILE = STATE_DIR / "kims_window.log"
ICON_PATH = STATE_DIR / "kims_hub.ico"
HUB_URL = os.environ.get("KIMS_HUB_URL", "http://localhost:18923/hub")
PING_URL = HUB_URL.rsplit("/hub", 1)[0] + "/api/hub"
TITLE = "킴스 허브"
APP_ID = "Kim.KimsHub.Window"
MUTEX_NAME = "Local\\KimsHubWindow"
DEFAULT_WIDTH = 480
MIN_WIDTH = 360
WAIT_HTML = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>킴스 허브</title>
<body style="margin:0;height:100vh;display:grid;place-items:center;font:15px 'Malgun Gothic',sans-serif;background:#f5f6f8;color:#4a5160">
<div style="text-align:center"><b style="font-size:18px;color:#1b2230">킴스 허브</b><p>허브가 켜지기를 기다리는 중입니다…</p></div></body></html>"""


def log(message: str) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as handle:
            handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except OSError:
        pass


def load_state() -> dict:
    try:
        return json.loads(STATE_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(**values) -> None:
    data = load_state()
    data.update(values)
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        STATE_JSON.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def ensure_icon() -> Path | None:
    """작업표시줄·알림 영역에 쓸 아이콘(.ico)을 한 번 만들어 둔다."""
    if ICON_PATH.exists():
        return ICON_PATH
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    size = 256
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 8, size - 8, size - 8), radius=56, fill=(15, 76, 92, 255))
    draw.rounded_rectangle((150, 40, 216, 106), radius=20, fill=(209, 122, 34, 255))
    font = None
    for name in ("malgunbd.ttf", "segoeuib.ttf", "arialbd.ttf"):
        try:
            font = ImageFont.truetype(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / name), 150)
            break
        except OSError:
            continue
    font = font or ImageFont.load_default()
    box = draw.textbbox((0, 0), "K", font=font)
    draw.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1] + 6), "K", font=font, fill=(255, 255, 255, 255))
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    image.save(ICON_PATH, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ICON_PATH


def hub_alive(timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(PING_URL, timeout=timeout) as response:
            return response.status == 200
    except Exception:
        return False


user32 = ctypes.windll.user32 if os.name == "nt" else None


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def own_window() -> int:
    """이 프로세스가 만든, 보이는 최상위 창 중 제목이 킴스 허브인 것."""
    found: list[int] = []
    pid = os.getpid()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            length = user32.GetWindowTextLengthW(hwnd)
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            if buffer.value == TITLE:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(callback, 0)
    return found[0] if found else 0


def window_scale(hwnd: int) -> float:
    try:
        return max(1.0, user32.GetDpiForWindow(hwnd) / 96.0)
    except Exception:
        return 1.0


def work_area() -> RECT:
    rect = RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
    return rect


def dock_right(hwnd: int, width_logical: int | None = None) -> None:
    if not hwnd:
        return
    scale = window_scale(hwnd)
    width = int(max(MIN_WIDTH, width_logical or load_state().get("width") or DEFAULT_WIDTH) * scale)
    area = work_area()
    width = min(width, area.right - area.left)
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, 0, area.right - width, area.top, width, area.bottom - area.top, 0x0004 | 0x0040)
    log(f"docked right: width={width}px scale={scale} area=({area.left},{area.top},{area.right},{area.bottom})")


def set_icon(hwnd: int) -> None:
    icon = ensure_icon()
    if not (hwnd and icon):
        return
    for which, size in ((1, 32), (0, 16)):
        handle = user32.LoadImageW(None, str(icon), 1, size, size, 0x0010)
        if handle:
            user32.SendMessageW(hwnd, 0x0080, which, handle)


def bring_front(hwnd: int) -> None:
    if hwnd:
        user32.ShowWindow(hwnd, 9)
        user32.SetForegroundWindow(hwnd)


def single_instance() -> bool:
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if kernel32.GetLastError() == 183:
        hwnd = user32.FindWindowW(None, TITLE)
        bring_front(hwnd)
        return False
    return True


def main() -> int:
    if os.name != "nt":
        print("Windows 에서만 실행합니다")
        return 1
    if not single_instance():
        return 0
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass
    import webview

    state = {"quitting": False, "on_top": bool(load_state().get("on_top")), "hwnd": 0, "tray": None}
    window = webview.create_window(TITLE, html=WAIT_HTML, width=DEFAULT_WIDTH, height=900, resizable=True,
                                   min_size=(MIN_WIDTH, 480), on_top=state["on_top"], background_color="#F5F6F8")

    def hwnd() -> int:
        if not state["hwnd"] or not user32.IsWindow(state["hwnd"]):
            state["hwnd"] = own_window()
        return state["hwnd"]

    def on_closing():
        if state["quitting"]:
            return True
        try:
            window.minimize()
        except Exception:
            user32.ShowWindow(hwnd(), 6)
        return False

    resize_timer: dict = {"t": None}

    def on_resized(width, height):
        def remember():
            handle = hwnd()
            rect = RECT()
            if not handle or not user32.GetWindowRect(handle, ctypes.byref(rect)) or user32.IsIconic(handle):
                return
            logical = int((rect.right - rect.left) / window_scale(handle))
            if logical >= MIN_WIDTH:
                save_state(width=logical)
        if resize_timer["t"]:
            resize_timer["t"].cancel()
        resize_timer["t"] = threading.Timer(1.0, remember)
        resize_timer["t"].start()

    window.events.closing += on_closing
    window.events.resized += on_resized

    def show():
        try:
            window.restore()
            window.show()
        except Exception:
            pass
        bring_front(hwnd())

    def quit_app():
        state["quitting"] = True
        if state["tray"]:
            try:
                state["tray"].stop()
            except Exception:
                pass
        window.destroy()

    def start_tray():
        try:
            import pystray
            from PIL import Image
        except ImportError:
            log("pystray 없음: 알림 영역 아이콘 없이 실행")
            return
        icon_file = ensure_icon()
        image = Image.open(icon_file) if icon_file else Image.new("RGB", (64, 64), (15, 76, 92))

        def toggle_top(icon, item):
            state["on_top"] = not state["on_top"]
            window.on_top = state["on_top"]
            save_state(on_top=state["on_top"])

        menu = pystray.Menu(
            pystray.MenuItem("열기", lambda icon, item: show(), default=True),
            pystray.MenuItem("오른쪽에 붙이기", lambda icon, item: dock_right(hwnd())),
            pystray.MenuItem("항상 위에", toggle_top, checked=lambda item: state["on_top"]),
            pystray.MenuItem("새로고침", lambda icon, item: window.load_url(HUB_URL)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("끝내기", lambda icon, item: quit_app()),
        )
        state["tray"] = pystray.Icon("kims_hub", image, TITLE, menu)
        threading.Thread(target=state["tray"].run, daemon=True).start()

    def after_start():
        try:
            for _ in range(100):
                if hwnd():
                    break
                time.sleep(0.1)
            set_icon(hwnd())
            dock_right(hwnd())
            start_tray()
            while not hub_alive():
                time.sleep(3)
            window.load_url(HUB_URL)
            log("hub loaded")
            was_up = True
            while not state["quitting"]:
                time.sleep(20)
                up = hub_alive()
                if up and not was_up:
                    window.load_url(HUB_URL)
                    log("hub came back: reloaded")
                was_up = up
        except Exception:
            log("error: " + traceback.format_exc())

    storage = Path(os.environ.get("LOCALAPPDATA", str(STATE_DIR))) / "KimsHub" / "webview"
    storage.mkdir(parents=True, exist_ok=True)
    log("start")
    webview.start(after_start, gui="edgechromium", private_mode=False, storage_path=str(storage))
    log("exit")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        log("fatal: " + traceback.format_exc())
        raise
