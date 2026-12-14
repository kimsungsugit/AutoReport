"""USB 로 연결한 폰을 adb 로 보고 누른다 (사용자가 요청한 폰 앱 설정용). 허브의 POST /api/phone/ctl 에서만 부른다.
할 수 있는 일: 화면 캡처, 좌표 누르기, 밀기, 영문·숫자 입력, 뒤로·홈 키, 앱 열기, 화면 글자 읽기, 설치 앱 확인,
Play 스토어 페이지 열기(정해 둔 앱만), OwnTracks 지역 보내기, 녹음 폴더 이름 보기·동기화 제외 목록 넣기(통화 녹음 폴더는 안 봄)."""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
import shutil
import subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SHOT = REPO_ROOT / "reports" / "schedule" / "phone.png"
LOCAL = Path(os.environ.get("LOCALAPPDATA") or (Path(os.environ.get("USERPROFILE", str(Path.home()))) / "AppData" / "Local"))
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
KEYS = {"back": "4", "home": "3", "enter": "66", "tab": "61", "del": "67"}
APPS = {"owntracks": "org.owntracks.android", "syncthing": "com.github.catfriend1.syncthingandroid",
        "macrodroid": "com.arlosoft.macrodroid", "ntfy": "io.heckel.ntfy", "recorder": "com.sec.android.app.voicenote",
        "meetingrec": "com.autoreport.recorder"}
REC_ROOT = "/sdcard/Recordings"
REC_DIR_RE = re.compile(r"[^/\\.'][^/\\']{0,60}")
BLOCKED_DIRS = {"call", "tphonecallrecordings", "통화", "통화 녹음"}


def adb_path() -> str:
    for cand in (shutil.which("adb"), LOCAL / "Android" / "Sdk" / "platform-tools" / "adb.exe",
                 Path("C:/Users/kss11/AppData/Local/Android/Sdk/platform-tools/adb.exe"), LOCAL / "Programs" / "platform-tools" / "adb.exe"):
        if cand and Path(cand).is_file():
            return str(cand)
    raise FileNotFoundError("adb 를 찾지 못했습니다")


def _run(args: list[str], timeout: int = 20, binary: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run([adb_path(), *args], capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
                          **({} if binary else {"text": True, "encoding": "utf-8", "errors": "replace"}))


def act(body: dict[str, Any]) -> dict[str, Any]:
    action = str(body.get("action") or "")
    if action == "shot":
        r = _run(["exec-out", "screencap", "-p"], timeout=30, binary=True)
        if not r.stdout.startswith(b"\x89PNG"):
            return {"ok": False, "error": (r.stderr or b"")[-200:].decode("utf-8", "replace")}
        SHOT.parent.mkdir(parents=True, exist_ok=True)
        SHOT.write_bytes(r.stdout)
        return {"ok": True, "path": str(SHOT), "bytes": len(r.stdout)}
    if action == "tap":
        x, y = int(body["x"]), int(body["y"])
        r = _run(["shell", "input", "tap", str(x), str(y)])
    elif action == "swipe":
        pts = [str(int(body[k])) for k in ("x1", "y1", "x2", "y2")]
        r = _run(["shell", "input", "swipe", *pts, str(int(body.get("ms", 300)))])
    elif action == "text":
        text = str(body.get("text") or "")
        if not re.fullmatch(r"[A-Za-z0-9_\-.:/@]{1,200}", text):
            return {"ok": False, "error": "영문·숫자와 _-.:/@ 만 입력할 수 있습니다"}
        r = _run(["shell", "input", "text", text])
    elif action == "key":
        code = KEYS.get(str(body.get("key")))
        if not code:
            return {"ok": False, "error": "알 수 없는 키"}
        r = _run(["shell", "input", "keyevent", code])
    elif action == "open":
        pkg = APPS.get(str(body.get("app")))
        if not pkg:
            return {"ok": False, "error": "알 수 없는 앱"}
        r = _run(["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"])
    elif action == "dump":
        r = _run(["shell", "uiautomator", "dump", "/sdcard/window_dump.xml"], timeout=30)
        x = _run(["exec-out", "cat", "/sdcard/window_dump.xml"], timeout=30)
        texts = re.findall(r'(?:text|content-desc)="([^"]+)"', x.stdout or "")
        bounds = re.findall(r'text="([^"]+)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', x.stdout or "")
        return {"ok": bool(texts), "texts": texts[:300],
                "boxes": [{"text": t, "x": (int(a) + int(c)) // 2, "y": (int(b) + int(d)) // 2} for t, a, b, c, d in bounds][:300]}
    elif action == "packages":
        r = _run(["shell", "pm", "list", "packages"])
        installed = {line.split(":", 1)[1].strip() for line in (r.stdout or "").splitlines() if line.startswith("package:")}
        return {"ok": r.returncode == 0, "apps": {name: pkg in installed for name, pkg in APPS.items()}}
    elif action == "uninstall":
        if str(body.get("app")) != "macrodroid":
            return {"ok": False, "error": "지울 수 있는 앱은 MacroDroid 뿐입니다"}
        r = _run(["uninstall", APPS["macrodroid"]], timeout=60)
    elif action == "battery_exempt":
        pkgs = [APPS[a] for a in ("owntracks", "syncthing", "ntfy") if a in APPS] + ["com.autoreport.recorder"]
        outs = [_run(["shell", "cmd", "deviceidle", "whitelist", f"+{p}"]) for p in pkgs]
        return {"ok": all(o.returncode == 0 for o in outs), "out": " ".join((o.stdout or o.stderr or "").strip()[-60:] for o in outs)}
    elif action == "market":
        pkg = APPS.get(str(body.get("app")))
        if not pkg:
            return {"ok": False, "error": "알 수 없는 앱"}
        r = _run(["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", f"market://details?id={pkg}"])
    elif action == "owntracks_region":
        desc = str(body.get("desc") or "").strip()
        lat, lon, rad = float(body["lat"]), float(body["lon"]), int(body.get("rad", 150))
        if not (1 <= len(desc) <= 30) or not (-90 <= lat <= 90 and -180 <= lon <= 180 and 30 <= rad <= 2000):
            return {"ok": False, "error": "지역 이름(30자), 좌표, 반경(30~2000m)을 확인하세요"}
        import importlib.util  # noqa: PLC0415

        spec = importlib.util.spec_from_file_location("phone_setup", Path(__file__).resolve().parent / "phone_setup.py")
        phone_setup = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(phone_setup)  # type: ignore[union-attr]

        waypoint = {"_type": "waypoint", "desc": desc, "lat": round(lat, 6), "lon": round(lon, 6), "rad": rad, "tst": int(time.time())}
        uri = phone_setup.owntracks_uri(phone_setup.read_env(), [waypoint])
        r = _run(["shell", f"am start -a android.intent.action.VIEW -d '{uri}' org.owntracks.android"])
    elif action == "rec_list":
        sub = str(body.get("dir") or "").strip()
        if sub and (not REC_DIR_RE.fullmatch(sub) or sub.lower() in BLOCKED_DIRS):
            return {"ok": False, "error": "그 폴더는 볼 수 없습니다"}
        r = _run(["shell", f"ls -1 '{REC_ROOT}/{sub}'" if sub else f"ls -1 '{REC_ROOT}'"])
        names = [n for n in (r.stdout or "").splitlines() if n.strip()]
        if not sub:
            return {"ok": r.returncode == 0, "dirs": names}
        return {"ok": r.returncode == 0, "count": len(names), "names": names}
    elif action == "rec_ignore":
        sub = str(body.get("dir") or "").strip()
        if not REC_DIR_RE.fullmatch(sub) or sub.lower() in BLOCKED_DIRS:
            return {"ok": False, "error": "그 폴더에는 넣을 수 없습니다"}
        listing = _run(["shell", f"ls -1 '{REC_ROOT}/{sub}'"])
        names = [n for n in (listing.stdout or "").splitlines() if n.strip() and not n.startswith(".")]
        escape = lambda n: re.sub(r"([\\*?\[\]{}])", r"\\\1", n)  # noqa: E731
        lines = ["// AutoReport: 공유를 시작할 때 이미 있던 녹음은 보내지 않는다", ".trashed-*", *(f"/{escape(n)}" for n in names)]
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".stignore", delete=False) as fh:
            fh.write("\n".join(lines) + "\n")
            tmp = fh.name
        try:
            r = _run(["push", tmp, f"{REC_ROOT}/{sub}/.stignore"], timeout=30)
        finally:
            os.unlink(tmp)
        return {"ok": r.returncode == 0, "ignored": len(names), "out": ((r.stdout or "") + (r.stderr or ""))[-200:]}
    else:
        return {"ok": False, "error": "알 수 없는 동작"}
    return {"ok": r.returncode == 0, "out": ((r.stdout or "") + (r.stderr or ""))[-300:]}
