"""폰·워치 승인 포털(Cloudflare Worker) 설치·배포 도우미.

Windows 에서 scripts\\setup_portal.cmd 를 더블클릭해 실행한다. 다시 실행해도 안전하다(된 단계는 건너뜀).
순서: Node 확인 → npm 설치 → Cloudflare 로그인(브라우저에서 본인이 허용) → D1 생성·스키마 → 배포
     → 시크릿 등록 → .env 기록 → (선택) 텔레그램 연결 → (선택) 프록시 재시작.
Cloudflare 무료 플랜 안에서만 동작한다 (Workers 하루 10만 요청, D1 무료 한도).
"""
from __future__ import annotations

import getpass
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
PORTAL_DIR = REPO_ROOT / "cloudflare" / "portal"
WRANGLER_TOML = PORTAL_DIR / "wrangler.toml"
ENV_PATH = REPO_ROOT / ".env"
DB_NAME = "autoreport-portal"
PLACEHOLDER_ID = "00000000-0000-0000-0000-000000000000"
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
URL_RE = re.compile(r"https://[A-Za-z0-9.-]+\.workers\.dev")
PROXY = "http://localhost:18923"


def say(message: str = "") -> None:
    print(message, flush=True)
    try:
        log_progress(message)
    except OSError:
        pass


LOGIN_URL_FILE = REPO_ROOT / "reports" / "schedule" / "portal_login_url.txt"
PROGRESS_FILE = REPO_ROOT / "reports" / "schedule" / "portal_setup.log"


def log_progress(message: str) -> None:
    PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with PROGRESS_FILE.open("a", encoding="utf-8") as handle:
        handle.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")


def ask_yes(question: str, *, timeout: int = 60, default: bool = False) -> bool:
    """콘솔에서 Y/N 을 묻는다. 아무도 답하지 않으면 timeout 초 뒤 default 로 진행한다."""
    label = "Y" if default else "N"
    prompt = f"{question} (Y/N, {timeout}초 뒤 자동으로 {label}): "
    if os.name != "nt":
        try:
            return input(prompt).strip().lower().startswith("y")
        except EOFError:
            return default
    import msvcrt

    print(prompt, end="", flush=True)
    typed = ""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if msvcrt.kbhit():
            ch = msvcrt.getwche()
            if ch in ("\r", "\n"):
                print()
                return typed.strip().lower().startswith("y") if typed.strip() else default
            typed += ch
        time.sleep(0.05)
    print()
    return default


def tool(name: str) -> list[str]:
    return ["cmd", "/c", name] if os.name == "nt" else [name]


def wrangler(args: list[str], *, capture: bool = True, input_text: str | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "WRANGLER_SEND_METRICS": "false", "NO_COLOR": "1", "FORCE_COLOR": "0"}
    extra: dict = {"input": input_text} if input_text is not None else ({"stdin": subprocess.DEVNULL} if capture else {})
    return subprocess.run(
        tool("npx") + ["wrangler", *args],
        cwd=str(PORTAL_DIR),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
        env=env,
        **extra,
    )


def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if ENV_PATH.exists():
        for raw in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def set_env(updates: dict[str, str]) -> None:
    lines = ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines() if ENV_PATH.exists() else []
    seen = set()
    for i, raw in enumerate(lines):
        key = raw.split("=", 1)[0].strip() if "=" in raw and not raw.strip().startswith("#") else ""
        if key in updates:
            lines[i] = f"{key}={updates[key]}"
            seen.add(key)
    missing = [k for k in updates if k not in seen]
    if missing:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("# 폰·워치 승인 포털 (scripts/setup_portal.py 가 기록)")
        lines.extend(f"{k}={updates[k]}" for k in missing)
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def step(title: str) -> None:
    say("")
    say(f"== {title}")


def ensure_node() -> bool:
    if shutil.which("node") and shutil.which("npx" if os.name != "nt" else "npx.cmd"):
        return True
    say("Node.js 가 없습니다. 아래 명령으로 설치한 뒤 이 창을 닫고 다시 실행하세요.")
    say("  winget install OpenJS.NodeJS.LTS")
    return False


def ensure_packages() -> bool:
    if (PORTAL_DIR / "node_modules" / "wrangler").exists():
        say("wrangler 설치되어 있음")
        return True
    result = subprocess.run(tool("npm") + ["install", "--no-audit", "--no-fund"], cwd=str(PORTAL_DIR))
    return result.returncode == 0


def ensure_login() -> bool:
    who = wrangler(["whoami"])
    text = (who.stdout or "") + (who.stderr or "")
    if who.returncode == 0 and "not authenticated" not in text.lower():
        account = re.search(r"associated with the email (\S+)", text)
        say(f"Cloudflare 로그인됨{' · ' + account.group(1) if account else ''}")
        return True
    say("브라우저가 열리면 Cloudflare 에 로그인하고 [Allow] 를 누르세요. 계정이 없으면 무료로 만들면 됩니다.")
    env = {**os.environ, "WRANGLER_SEND_METRICS": "false", "NO_COLOR": "1", "FORCE_COLOR": "0"}
    proc = subprocess.Popen(tool("npx") + ["wrangler", "login", "--browser=false"], cwd=str(PORTAL_DIR), env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")
    import threading
    import webbrowser

    def pump() -> None:
        for line in proc.stdout or []:
            print(line, end="", flush=True)
            match = re.search(r"https://dash\.cloudflare\.com/oauth2/auth\S+", line)
            if match:
                LOGIN_URL_FILE.parent.mkdir(parents=True, exist_ok=True)
                LOGIN_URL_FILE.write_text(match.group(0), encoding="utf-8")
                log_progress("login url ready")
                try:
                    webbrowser.open(match.group(0))
                except Exception:
                    pass

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    try:
        proc.wait(timeout=900)
    except subprocess.TimeoutExpired:
        proc.kill()
        say("15분 안에 로그인이 끝나지 않았습니다.")
    reader.join(timeout=2)
    try:
        LOGIN_URL_FILE.write_text("", encoding="utf-8")
    except OSError:
        pass
    who = wrangler(["whoami"])
    ok = who.returncode == 0 and "not authenticated" not in ((who.stdout or "") + (who.stderr or "")).lower()
    log_progress("login ok" if ok else "login failed")
    return ok


def ensure_database() -> bool:
    toml = WRANGLER_TOML.read_text(encoding="utf-8")
    if PLACEHOLDER_ID not in toml:
        say("D1 데이터베이스 설정되어 있음")
        return True
    database_id = ""
    listed = wrangler(["d1", "list", "--json"])
    if listed.returncode == 0:
        try:
            for db in json.loads(listed.stdout[listed.stdout.find("["):]):
                if db.get("name") == DB_NAME:
                    database_id = db.get("uuid") or db.get("database_id") or ""
        except (ValueError, TypeError):
            database_id = ""
    if not database_id:
        created = wrangler(["d1", "create", DB_NAME, "--location", "apac"])
        match = UUID_RE.search((created.stdout or "") + (created.stderr or ""))
        if not match:
            say((created.stdout or "") + (created.stderr or ""))
            return False
        database_id = match.group(0)
    WRANGLER_TOML.write_text(toml.replace(PLACEHOLDER_ID, database_id), encoding="utf-8", newline="\n")
    say(f"D1 데이터베이스: {database_id}")
    return True


def apply_schema() -> bool:
    result = wrangler(["d1", "execute", "DB", "--remote", "--file", "schema.sql", "--yes"])
    if result.returncode != 0:
        say((result.stdout or "") + (result.stderr or ""))
    return result.returncode == 0


def ensure_secrets_in_env() -> dict[str, str]:
    env = read_env()
    updates = {}
    if not env.get("PORTAL_PC_SECRET"):
        updates["PORTAL_PC_SECRET"] = secrets.token_urlsafe(32)
    if not env.get("PORTAL_SIGNING_SECRET"):
        updates["PORTAL_SIGNING_SECRET"] = secrets.token_urlsafe(32)
    if updates:
        set_env(updates)
    return read_env()


def deploy() -> str:
    result = wrangler(["deploy"])
    output = (result.stdout or "") + (result.stderr or "")
    match = URL_RE.search(output)
    if result.returncode == 0 and match:
        return match.group(0)
    say(output[-1500:])
    log_progress("deploy needs input: " + output[-300:].replace("\n", " "))
    say("배포에 추가 입력이 필요할 수 있습니다 (예: workers.dev 하위 도메인 이름 정하기). 화면 안내를 따라 주세요.")
    wrangler(["deploy"], capture=False)
    result = wrangler(["deploy"])
    match = URL_RE.search((result.stdout or "") + (result.stderr or ""))
    return match.group(0) if result.returncode == 0 and match else ""


def put_secrets(values: dict[str, str]) -> bool:
    result = wrangler(["secret", "bulk"], input_text=json.dumps(values))
    if result.returncode != 0:
        say((result.stdout or "") + (result.stderr or ""))
    return result.returncode == 0


def http_json(url: str, *, data: dict | None = None, token: str = "", timeout: int = 15) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "AutoReport-setup"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None, headers=headers,
                                     method="POST" if data is not None else "GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8") or "{}")


def wait_health(url: str) -> bool:
    for _ in range(15):
        try:
            if http_json(f"{url}/health").get("ok"):
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


def setup_telegram(url: str, pc_secret: str, token: str = "") -> None:
    if not token:
        say("텔레그램에서 @BotFather 를 열고 /newbot 으로 봇을 만든 뒤 받은 토큰을 붙여 넣으세요.")
        say("(토큰은 Cloudflare 시크릿에만 저장되고 이 PC의 파일에는 남지 않습니다)")
        token = getpass.getpass("봇 토큰 (입력해도 화면에 안 보임, 건너뛰려면 Enter): ").strip()
    if not token:
        say("텔레그램 연결을 건너뜁니다.")
        return
    try:
        me = http_json(f"https://api.telegram.org/bot{token}/getMe")
    except Exception:
        me = {}
    if not me.get("ok"):
        say("토큰이 올바르지 않습니다. 다시 실행해서 시도하세요.")
        return
    bot = me["result"].get("username", "")
    if not put_secrets({"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_WEBHOOK_SECRET": secrets.token_urlsafe(24)}):
        return
    time.sleep(3)
    try:
        res = http_json(f"{url}/api/pc/telegram/setup", data={}, token=pc_secret)
    except Exception as exc:
        say(f"웹훅 등록 실패: {exc}")
        return
    code = res.get("pairing_code", "")
    try:
        log = REPO_ROOT / "reports" / "schedule" / "telegram_setup.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} bot=@{bot} pairing=/start {code} (15분 유효)\n", encoding="utf-8")
    except OSError:
        pass
    say("")
    say(f"텔레그램에서 @{bot} 에게 다음 메시지를 보내세요 (15분 안에):")
    say(f"    /start {code}")
    sys.path.insert(0, str(SCRIPTS_DIR))
    import portal_sync

    for _ in range(60):
        time.sleep(5)
        status = portal_sync.sync_once()
        if status.get("telegram"):
            say("텔레그램 연결 완료. 승인 요청이 텔레그램으로도 옵니다.")
            return
    say("아직 연결 확인이 안 됐습니다. 나중에 /start 코드를 보내도 되고, 코드가 만료됐으면 이 스크립트를 다시 실행하세요.")


def restart_proxy() -> None:
    try:
        with urllib.request.urlopen(f"{PROXY}/hub", timeout=5) as response:
            page = response.read().decode("utf-8", errors="replace")
    except Exception:
        say("킴스 허브 프록시가 꺼져 있습니다. 다음 로그인 때 자동으로 켜집니다.")
        return
    match = re.search(r'__PROXY_TOKEN__=("[^"]+")', page)
    if not match:
        say("프록시 토큰을 찾지 못했습니다. PC를 다시 로그인하면 새 설정이 적용됩니다.")
        return
    if not ask_yes("킴스 허브 프록시를 다시 시작해 포털 동기화를 켤까요?", timeout=45, default=True):
        say("나중에 PC를 다시 로그인하면 적용됩니다.")
        return
    request = urllib.request.Request(f"{PROXY}/api/proxy/restart", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json", "X-Proxy-Token": json.loads(match.group(1))})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            say("프록시 재시작: " + response.read().decode("utf-8", errors="replace")[:200])
    except Exception as exc:
        say(f"프록시 재시작 실패: {exc}")


def main() -> int:
    say("폰·워치 승인 포털 설치 (Cloudflare 무료 플랜)")
    step("1/7 Node.js 확인")
    if not ensure_node():
        return 1
    step("2/7 포털 화면 생성 + 패키지 설치")
    sys.path.insert(0, str(SCRIPTS_DIR))
    import build_portal_assets

    build_portal_assets.main()
    if not ensure_packages():
        say("npm install 실패")
        return 1
    log_progress("start")
    step("3/7 Cloudflare 로그인")
    if not ensure_login():
        say("로그인이 확인되지 않았습니다. 다시 실행하세요.")
        return 1
    step("4/7 D1 데이터베이스")
    if not ensure_database() or not apply_schema():
        say("D1 설정 실패")
        return 1
    step("5/7 배포")
    env = ensure_secrets_in_env()
    url = deploy()
    if not url:
        say("배포 주소를 확인하지 못했습니다. 위 출력을 확인하세요.")
        return 1
    if not put_secrets({"PC_SECRET": env["PORTAL_PC_SECRET"], "SIGNING_SECRET": env["PORTAL_SIGNING_SECRET"]}):
        say("시크릿 등록 실패")
        return 1
    set_env({"PORTAL_URL": url})
    log_progress(f"deployed {url}")
    say(f"포털 주소: {url}")
    say("상태 확인: " + ("정상" if wait_health(url) else "응답 없음 (몇 분 뒤 다시 확인)"))
    step("6/7 텔레그램 (선택)")
    if ask_yes("텔레그램 봇으로도 승인 요청을 받을까요?", timeout=45, default=False):
        setup_telegram(url, env["PORTAL_PC_SECRET"])
    else:
        say("건너뜀. 승인 알림은 ntfy(폰·워치 버튼)로 옵니다. 나중에 이 스크립트를 다시 실행해 연결할 수 있습니다.")
    step("7/7 킴스 허브에 적용")
    restart_proxy()
    say("")
    log_progress("done")
    say("완료. 킴스 허브의 [폰 링크] 로 폰에서 포털을 열 수 있습니다.")
    say("Jira 변경 요청이 생기면 ntfy 알림의 [승인]/[거절] 버튼을 폰이나 워치에서 바로 누르면 됩니다.")
    return 0


def telegram_only() -> int:
    """포털이 이미 배포된 뒤 텔레그램 봇만 연결한다 (setup_telegram.cmd)."""
    env = read_env()
    url, pc_secret = env.get("PORTAL_URL", "").rstrip("/"), env.get("PORTAL_PC_SECRET", "")
    if not url or not pc_secret:
        say("포털이 아직 설치되지 않았습니다. setup_portal.cmd 를 먼저 실행하세요.")
        return 1
    say("폰 포털에 텔레그램 봇 연결")
    setup_telegram(url, pc_secret, env.get("TELEGRAM_BOT_TOKEN", ""))
    return 0


if __name__ == "__main__":
    try:
        code = telegram_only() if "--telegram" in sys.argv[1:] else main()
    except KeyboardInterrupt:
        code = 1
    raise SystemExit(code)
