"""회의 녹음 폰 → PC 전달(계획서 W7)용 Syncthing 을 PC 에 설치하고 받는 폴더를 만든다.

- Syncthing(무료, 공식)을 winget 으로 설치한다. winget 이 없으면 GitHub 공식 릴리스 zip 을 받는다.
- 로그인할 때 창 없이 켜지도록 시작 프로그램에 등록하고, 지금도 켠다.
- reports/meetings/inbox 를 '받기 전용' 폴더(meetings-inbox)로 만든다. PC 에서 처리해 옮긴 파일은 폰에서 지워지지 않는다.
- PC 기기 ID 를 reports/meetings/syncthing.json 에 적는다. 폰 Syncthing 앱에서 이 ID 로 PC 를 추가하면 된다.

Windows 기본 Python 으로 실행한다 (허브의 POST /api/meetings/syncthing).
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
INBOX = Path(os.environ.get("MEETING_INBOX") or REPO_ROOT / "reports" / "meetings" / "inbox")
STATE = REPO_ROOT / "reports" / "meetings" / "syncthing.json"
LOCAL = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
APPDATA = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
FOLDER_ID = "meetings-inbox"
GUI = "http://127.0.0.1:8384"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def say(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def find_exe() -> Path | None:
    for cand in (shutil.which("syncthing"), LOCAL / "Microsoft" / "WinGet" / "Links" / "syncthing.exe",
                 LOCAL / "Programs" / "Syncthing" / "syncthing.exe"):
        if cand and Path(cand).is_file():
            return Path(cand)
    pkg = LOCAL / "Microsoft" / "WinGet" / "Packages"
    if pkg.is_dir():
        for hit in pkg.glob("Syncthing.Syncthing*/**/syncthing.exe"):
            return hit
    return None


def install() -> Path:
    exe = find_exe()
    if exe:
        say(f"이미 설치됨: {exe}")
        return exe
    if shutil.which("winget"):
        say("winget 으로 Syncthing 설치")
        r = subprocess.run(["winget", "install", "--id", "Syncthing.Syncthing", "-e", "--silent",
                            "--accept-source-agreements", "--accept-package-agreements"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        say((r.stdout or "")[-800:] + (r.stderr or "")[-400:])
        exe = find_exe()
        if exe:
            return exe
    say("GitHub 공식 릴리스에서 받기")
    req = urllib.request.Request("https://api.github.com/repos/syncthing/syncthing/releases/latest", headers={"User-Agent": "AutoReport"})
    release = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))
    asset = next(a for a in release["assets"] if re.search(r"windows-amd64-v[\d.]+\.zip$", a["name"]))
    data = urllib.request.urlopen(urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": "AutoReport"}), timeout=120).read()
    target = LOCAL / "Programs" / "Syncthing"
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        member = next(n for n in zf.namelist() if n.endswith("/syncthing.exe"))
        (target / "syncthing.exe").write_bytes(zf.read(member))
    say(f"설치됨 {release.get('tag_name')}: {target / 'syncthing.exe'}")
    return target / "syncthing.exe"


def autostart(exe: Path) -> None:
    startup = APPDATA / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    startup.mkdir(parents=True, exist_ok=True)
    vbs = startup / "Syncthing (AutoReport).vbs"
    vbs.write_text(f'CreateObject("WScript.Shell").Run """{exe}"" --no-browser", 0, False\r\n', encoding="utf-16")
    say(f"로그인 시 자동 시작 등록: {vbs.name}")


def api_key() -> str:
    for cfg in (LOCAL / "Syncthing" / "config.xml", Path.home() / ".local" / "state" / "syncthing" / "config.xml"):
        if cfg.is_file():
            m = re.search(r"<apikey>([^<]+)</apikey>", cfg.read_text(encoding="utf-8", errors="replace"))
            if m:
                return m.group(1)
    return ""


def call(key: str, method: str, path: str, body: object | None = None) -> object:
    req = urllib.request.Request(GUI + path, method=method, headers={"X-API-Key": key, "Content-Type": "application/json"},
                                 data=json.dumps(body).encode("utf-8") if body is not None else None)
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw) if raw.strip() else {}


def ensure_running(exe: Path) -> str:
    key = api_key()
    if key:
        try:
            call(key, "GET", "/rest/system/ping")
            return key
        except Exception:
            pass
    say("Syncthing 켜기")
    subprocess.Popen([str(exe), "--no-browser"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=NO_WINDOW | getattr(subprocess, "DETACHED_PROCESS", 0))
    for _ in range(60):
        time.sleep(2)
        key = api_key()
        if key:
            try:
                call(key, "GET", "/rest/system/ping")
                return key
            except Exception:
                continue
    raise RuntimeError("Syncthing 이 켜지지 않았습니다")


def main() -> int:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    result: dict[str, object] = {"at": datetime.now().isoformat(timespec="seconds")}
    try:
        exe = install()
        autostart(exe)
        key = ensure_running(exe)
        my_id = str(call(key, "GET", "/rest/system/status").get("myID") or "")
        INBOX.mkdir(parents=True, exist_ok=True)
        folder = {"id": FOLDER_ID, "label": "회의 녹음 (AutoReport)", "path": str(INBOX), "type": "receiveonly",
                  "devices": [{"deviceID": my_id}], "fsWatcherEnabled": True, "rescanIntervalS": 3600}
        call(key, "PUT", f"/rest/config/folders/{FOLDER_ID}", folder)
        call(key, "POST", f"/rest/db/ignores?folder={FOLDER_ID}", {"ignore": ["done", "failed", ".running"]})
        result.update(ok=True, device_id=my_id, folder_id=FOLDER_ID, folder=str(INBOX), exe=str(exe))
        say(f"완료. PC 기기 ID: {my_id}")
    except Exception as exc:
        result.update(ok=False, error=f"{type(exc).__name__}: {exc}"[:300])
        say(f"실패: {exc}")
    STATE.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if result.get("ok") else 1


def accept(device_id: str) -> int:
    """폰 기기 ID 하나만 승인하고 회의 녹음 폴더(meetings-inbox)를 그 기기와 공유한다. 다른 대기 기기는 건드리지 않는다."""
    if not re.fullmatch(r"[A-Z0-9]{7}(?:-[A-Z0-9]{7}){7}", device_id or ""):
        say("기기 ID 형식이 아닙니다")
        return 2
    try:
        result = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        result = {}
    try:
        exe = find_exe() or install()
        key = ensure_running(exe)
        pending = call(key, "GET", "/rest/cluster/pending/devices") or {}
        name = str((pending.get(device_id) or {}).get("name") or "폰")
        known = {d.get("deviceID") for d in call(key, "GET", "/rest/config/devices") or []}
        if device_id not in known:
            call(key, "PUT", f"/rest/config/devices/{device_id}",
                 {"deviceID": device_id, "name": name, "addresses": ["dynamic"], "autoAcceptFolders": False})
        folder = call(key, "GET", f"/rest/config/folders/{FOLDER_ID}") or {}
        devices = [d for d in folder.get("devices") or [] if d.get("deviceID")]
        if device_id not in {d["deviceID"] for d in devices}:
            devices.append({"deviceID": device_id})
            call(key, "PATCH", f"/rest/config/folders/{FOLDER_ID}", {"devices": devices})
        result.update(at=datetime.now().isoformat(timespec="seconds"), ok=True, phone_id=device_id, phone_name=name,
                      phone_was_pending=device_id in pending, folder_devices=len(devices))
        say(f"폰({name}) 승인, 회의 녹음 폴더 공유 완료")
    except Exception as exc:
        result.update(ok=False, error=f"{type(exc).__name__}: {exc}"[:300])
        say(f"실패: {exc}")
    STATE.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "accept":
        sys.exit(accept(sys.argv[2]))
    sys.exit(main())
