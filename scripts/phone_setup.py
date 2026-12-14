"""USB 로 연결한 폰의 OwnTracks 를 포털에 맞게 설정한다 (계획서 D1~D4).

- adb(Android 공식 platform-tools)가 없으면 Google 공식 주소에서 받아 %LOCALAPPDATA%\\Programs\\platform-tools 에 둔다.
- 폰이 'USB 디버깅 허용' 상태여야 한다. 아니면 상태만 기록하고 끝낸다.
- OwnTracks 설정(HTTP 모드, 포털 주소, 사용자·비밀번호)을 USB 로만 폰에 넘긴다 (owntracks:///config 가져오기 화면이 뜨면 폰에서 '가져오기'를 누른다).
  비밀번호는 로그·결과 파일에 남기지 않는다.

Windows 기본 Python 으로 실행한다 (허브의 POST /api/meetings/phone).
"""
from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
STATE = REPO_ROOT / "reports" / "schedule" / "phone_setup.json"
LOCAL = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PLATFORM_TOOLS = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"


def say(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    env = REPO_ROOT / ".env"
    if env.exists():
        for raw in env.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def find_adb() -> Path | None:
    for cand in (shutil.which("adb"), LOCAL / "Android" / "Sdk" / "platform-tools" / "adb.exe",
                 LOCAL / "Programs" / "platform-tools" / "adb.exe", Path("C:/platform-tools/adb.exe"),
                 Path("C:/Android/platform-tools/adb.exe")):
        if cand and Path(cand).is_file():
            return Path(cand)
    return None


def ensure_adb() -> Path:
    adb = find_adb()
    if adb:
        return adb
    say("adb 가 없어 Google 공식 platform-tools 를 받습니다")
    data = urllib.request.urlopen(urllib.request.Request(PLATFORM_TOOLS, headers={"User-Agent": "AutoReport"}), timeout=120).read()
    target = LOCAL / "Programs"
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        zf.extractall(target)
    adb = target / "platform-tools" / "adb.exe"
    say(f"설치됨: {adb}")
    return adb


def adb_run(adb: Path, *args: str, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run([str(adb), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=NO_WINDOW)


def device_state(adb: Path) -> tuple[str, str]:
    out = adb_run(adb, "devices").stdout
    rows = [ln.split("\t") for ln in out.splitlines()[1:] if "\t" in ln]
    if not rows:
        return "none", ""
    serial, state = rows[0][0], rows[0][1].strip()
    return state, serial


def owntracks_uri(env: dict[str, str], waypoints: list[dict[str, object]] | None = None) -> str:
    config = {"_type": "configuration", "mode": 3, "url": env["PORTAL_URL"].rstrip("/") + "/api/owntracks",
              "auth": True, "username": env.get("OWNTRACKS_USER", "kss"), "password": env["OWNTRACKS_PASS"],
              "deviceId": "phone", "tid": "KS", "monitoring": 1}
    if waypoints:
        config["waypoints"] = waypoints
    inline = base64.b64encode(json.dumps(config, ensure_ascii=False).encode("utf-8")).decode("ascii")
    return "owntracks:///config?inline=" + urllib.parse.quote(inline, safe="")


def main() -> int:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    result: dict[str, object] = {"at": datetime.now().isoformat(timespec="seconds")}
    try:
        env = read_env()
        if not env.get("PORTAL_URL") or not env.get("OWNTRACKS_PASS"):
            raise RuntimeError(".env 에 PORTAL_URL 또는 OWNTRACKS_PASS 가 없습니다")
        adb = ensure_adb()
        adb_run(adb, "start-server", timeout=60)
        state, serial = device_state(adb)
        result.update(adb=str(adb), device_state=state)
        say(f"폰 상태: {state}")
        if state != "device":
            result.update(ok=False, need="usb_debugging" if state in ("none", "offline") else "allow_prompt")
        else:
            model = adb_run(adb, "-s", serial, "shell", "getprop", "ro.product.model").stdout.strip()
            pkgs = adb_run(adb, "-s", serial, "shell", "pm", "list", "packages").stdout
            installed = {name: (pkg in pkgs) for name, pkg in (("owntracks", "org.owntracks.android"),
                                                              ("syncthing", "syncthingandroid"))}
            result.update(model=model, installed=installed)
            if not installed["owntracks"]:
                raise RuntimeError("폰에 OwnTracks 가 아직 설치되지 않았습니다")
            uri = owntracks_uri(env)
            r = adb_run(adb, "-s", serial, "shell", f"am start -a android.intent.action.VIEW -d '{uri}' org.owntracks.android")
            ok = "Error" not in (r.stdout + r.stderr)
            result.update(ok=ok, owntracks_config_sent=ok, note="폰에 뜬 OwnTracks 설정 가져오기 화면에서 가져오기를 누르세요" if ok else (r.stderr or r.stdout)[-300:])
            say("OwnTracks 설정 보냄" if ok else "OwnTracks 설정 실패")
    except Exception as exc:
        result.update(ok=False, error=f"{type(exc).__name__}: {exc}"[:300])
        say(f"실패: {exc}")
    STATE.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
