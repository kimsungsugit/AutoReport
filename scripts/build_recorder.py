"""폰 회의 녹음 앱(android/recorder)을 노트북 안드로이드 SDK 기본 도구로 빌드하고 USB(adb)로 설치·설정한다.

Gradle 없이 aapt2 → javac → d8 → zipalign → apksigner 순서로 만든다(인터넷에서 받을 것 없음).
  python scripts/build_recorder.py check     도구 찾기만 (reports/android/recorder_env.json)
  python scripts/build_recorder.py build     빌드 (reports/android/recorder.apk)
  python scripts/build_recorder.py install   빌드 + 설치 + 권한 + 포털 연결 설정
서명 키는 reports/android/recorder.jks (비밀번호는 같은 폴더 keystore.json, 이 PC 안에만 둔다).
"""

from __future__ import annotations

import glob
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "android" / "recorder"
OUT = ROOT / "reports" / "android"
APK = OUT / "recorder.apk"
ENV_JSON = OUT / "recorder_env.json"
KEYSTORE = OUT / "recorder.jks"
KEY_JSON = OUT / "keystore.json"
PKG = "com.autoreport.recorder"
MIN_SDK = 31
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCAL = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))


def say(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def run(args: list[str], timeout: int = 300, **kw) -> subprocess.CompletedProcess:
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=NO_WINDOW, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{Path(str(args[0])).name} 실패: {(r.stderr or r.stdout).strip()[-600:]}")
    return r


def _ver(name: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", name))


def find_sdk() -> Path | None:
    for cand in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"), LOCAL / "Android" / "Sdk"):
        if cand and (Path(cand) / "platforms").is_dir():
            return Path(cand)
    return None


def find_jdk() -> Path | None:
    cands = [os.environ.get("JAVA_HOME"), "C:/Program Files/Android/Android Studio/jbr", "C:/Program Files/Android/Android Studio/jre"]
    for pattern in ("C:/Program Files/Java/jdk*", "C:/Program Files/Eclipse Adoptium/jdk*", "C:/Program Files/Microsoft/jdk*",
                    str(LOCAL / "Programs" / "Android Studio" / "jbr"), str(Path.home() / ".jdks" / "*")):
        cands += sorted(glob.glob(pattern), reverse=True)
    for cand in cands:
        if cand and (Path(cand) / "bin" / "javac.exe").is_file() and (Path(cand) / "bin" / "keytool.exe").is_file():
            return Path(cand)
    return None


def find_tools() -> dict:
    sdk = find_sdk()
    info: dict = {"at": datetime.now().isoformat(timespec="seconds"), "sdk": str(sdk or ""), "jdk": "", "platform": "", "build_tools": "",
                  "platforms": [], "build_tools_all": [], "adb": ""}
    jdk = find_jdk()
    info["jdk"] = str(jdk or "")
    if sdk:
        plats = sorted((p for p in (sdk / "platforms").glob("android-*") if (p / "android.jar").is_file()),
                       key=lambda p: _ver(p.name.split("-", 1)[1]))
        info["platforms"] = [p.name for p in plats]
        good = [p for p in plats if p.name.split("-", 1)[1].isdigit() and int(p.name.split("-", 1)[1]) >= MIN_SDK]
        if good:
            info["platform"] = str(good[-1])
        bts = sorted((b for b in (sdk / "build-tools").glob("*") if all((b / f).exists() for f in ("aapt2.exe", "d8.bat", "zipalign.exe", "apksigner.bat"))),
                     key=lambda b: _ver(b.name))
        info["build_tools_all"] = [b.name for b in bts]
        if bts:
            info["build_tools"] = str(bts[-1])
        adb = sdk / "platform-tools" / "adb.exe"
        info["adb"] = str(adb) if adb.is_file() else ""
    missing = [k for k in ("sdk", "jdk", "platform", "build_tools") if not info[k]]
    info["ok"] = not missing
    info["missing"] = missing
    return info


def check() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    info = find_tools()
    ENV_JSON.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    say("도구 확인: " + ("모두 있음" if info["ok"] else "없는 것 " + ", ".join(info["missing"])))
    return info


def keystore(jdk: Path) -> str:
    if KEYSTORE.is_file() and KEY_JSON.is_file():
        return json.loads(KEY_JSON.read_text(encoding="utf-8"))["password"]
    pw = secrets.token_urlsafe(18)
    run([jdk / "bin" / "keytool.exe", "-genkeypair", "-keystore", KEYSTORE, "-alias", "recorder", "-keyalg", "RSA", "-keysize", "2048",
         "-validity", "36500", "-storepass", pw, "-keypass", pw, "-dname", "CN=AutoReport Recorder"])
    KEY_JSON.write_text(json.dumps({"password": pw, "alias": "recorder"}), encoding="utf-8")
    return pw


def build() -> Path:
    info = check()
    if not info["ok"]:
        raise RuntimeError("빌드 도구가 없습니다: " + ", ".join(info["missing"]) + " (Android Studio 의 SDK Manager 에서 설치)")
    jdk, plat, bt = Path(info["jdk"]), Path(info["platform"]), Path(info["build_tools"])
    android_jar = plat / "android.jar"
    target = min(int(plat.name.split("-", 1)[1]), 35)
    work = OUT / "build"
    shutil.rmtree(work, ignore_errors=True)
    (work / "obj").mkdir(parents=True)
    (work / "dex").mkdir()
    version = int(time.time() // 60) - 29_000_000
    say(f"aapt2 링크 (플랫폼 {plat.name}, target {target})")
    run([bt / "aapt2.exe", "link", "-o", work / "base.apk", "-I", android_jar, "--manifest", SRC / "AndroidManifest.xml",
         "--min-sdk-version", str(MIN_SDK), "--target-sdk-version", str(target), "--version-code", str(version),
         "--version-name", datetime.now().strftime("%Y.%m.%d.%H%M")])
    sources = [str(p) for p in (SRC / "src").rglob("*.java")]
    say(f"javac ({len(sources)}개 파일)")
    run([jdk / "bin" / "javac.exe", "-proc:none", "-encoding", "UTF-8", "-source", "11", "-target", "11", "-Xlint:-options",
         "-classpath", android_jar, "-d", work / "obj", *sources])
    classes = [str(p) for p in (work / "obj").rglob("*.class")]
    say("d8")
    env = dict(os.environ, JAVA_HOME=str(jdk), PATH=str(jdk / "bin") + os.pathsep + os.environ.get("PATH", ""))
    run([bt / "d8.bat", "--release", "--min-api", str(MIN_SDK), "--lib", android_jar, "--output", work / "dex", *classes], env=env)
    unsigned = work / "unsigned.apk"
    shutil.copy(work / "base.apk", unsigned)
    with zipfile.ZipFile(unsigned, "a", zipfile.ZIP_DEFLATED) as z:
        z.write(work / "dex" / "classes.dex", "classes.dex")
    say("zipalign · apksigner")
    run([bt / "zipalign.exe", "-f", "-p", "4", unsigned, work / "aligned.apk"])
    pw = keystore(jdk)
    run([bt / "apksigner.bat", "sign", "--ks", KEYSTORE, "--ks-pass", f"pass:{pw}", "--key-pass", f"pass:{pw}",
         "--out", APK, work / "aligned.apk"], env=env)
    say(f"빌드 완료: {APK} ({APK.stat().st_size // 1024} KB)")
    return APK


def read_env() -> dict[str, str]:
    env: dict[str, str] = {}
    path = ROOT / ".env"
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$", line)
            if m:
                env[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return env


def install() -> None:
    apk = build()
    adb = find_tools()["adb"] or shutil.which("adb")
    if not adb:
        raise RuntimeError("adb 가 없습니다")
    devices = [line.split("\t") for line in run([adb, "devices"]).stdout.splitlines()[1:] if "\t" in line]
    if not any(state == "device" for _, state in devices):
        raise RuntimeError("USB 로 연결된 폰이 없거나 USB 디버깅 허용이 안 됐습니다")
    say("설치")
    run([adb, "install", "-r", "-g", apk], timeout=180)
    for perm in ("android.permission.RECORD_AUDIO", "android.permission.POST_NOTIFICATIONS"):
        subprocess.run([adb, "shell", "pm", "grant", PKG, perm], capture_output=True, creationflags=NO_WINDOW)
    subprocess.run([adb, "shell", "appops", "set", PKG, "SCHEDULE_EXACT_ALARM", "allow"], capture_output=True, creationflags=NO_WINDOW)
    subprocess.run([adb, "shell", "cmd", "deviceidle", "whitelist", f"+{PKG}"], capture_output=True, creationflags=NO_WINDOW)
    env = read_env()
    url, user, pw = env.get("PORTAL_URL", ""), env.get("OWNTRACKS_USER", "kss"), env.get("OWNTRACKS_PASS", "")
    if not (url.startswith("https://") and pw):
        raise RuntimeError(".env 에 PORTAL_URL, OWNTRACKS_PASS 가 없습니다")
    say("포털 연결 설정 넣기")
    run([adb, "shell", f"am start -n {PKG}/.MainActivity --es url '{url}' --es user '{user}' --es pass '{pw}'"])
    say("설치·설정 완료. 폰에 '회의 녹음' 앱이 열립니다")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "check"
    try:
        if cmd == "check":
            return 0 if check()["ok"] else 1
        if cmd == "build":
            build()
            return 0
        if cmd == "install":
            install()
            return 0
    except Exception as exc:
        say(f"실패: {exc}")
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
