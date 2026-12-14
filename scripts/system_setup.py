"""킴스 허브 PC 설정 도우미 (Windows 기본 Python 으로 실행). 허브 POST /api/system/<cmd> 가 부른다.

window: 창 프로그램 패키지(pywebview, pystray, pillow) 설치 + 시작 프로그램·시작 메뉴 바로가기 + 창 띄우기
power:  전원에 연결되어 있을 때만 절전·최대 절전 안 함, 덮개를 닫아도 아무것도 안 함 (배터리 설정은 그대로)
check:  허브 자동 시작 작업, 바로가기, 창 실행 여부, 전원 설정을 보고
"""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
WINDOW_SCRIPT = SCRIPTS / "kims_window.py"
SHORTCUT_NAME = "킴스 허브.lnk"
PACKAGES = ["pywebview", "pystray", "pillow"]
HUB_TASK = "AutoReport_HubProxy_AtLogon"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def say(message: str) -> None:
    print(message, flush=True)


def run(args: list[str], timeout: int = 300) -> tuple[int, str]:
    result = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    raw = (result.stdout or b"") + (result.stderr or b"")
    for encoding in ("utf-8", "cp949"):
        try:
            return result.returncode, raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return result.returncode, raw.decode("utf-8", errors="replace")


def pythonw() -> str:
    candidate = Path(sys.executable).with_name("pythonw.exe")
    return str(candidate if candidate.exists() else Path(sys.executable))


def powershell(script: str) -> tuple[int, str]:
    """한국어 경로가 깨지지 않게 UTF-8 BOM 으로 임시 .ps1 을 써서 실행한다."""
    handle, path = tempfile.mkstemp(suffix=".ps1")
    os.close(handle)
    Path(path).write_text(script, encoding="utf-8-sig")
    try:
        return run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path], timeout=60)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def folders() -> dict[str, Path]:
    code, out = powershell("[Console]::OutputEncoding=[Text.Encoding]::UTF8\n"
                           "Write-Output ([Environment]::GetFolderPath('Startup'))\n"
                           "Write-Output ([Environment]::GetFolderPath('Programs'))\n")
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    return {"startup": Path(lines[0]), "programs": Path(lines[1])} if code == 0 and len(lines) >= 2 else {}


def make_shortcut(target_dir: Path, icon: Path | None) -> Path:
    link = target_dir / SHORTCUT_NAME
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('" + str(link).replace("'", "''") + "')\n"
        "$s.TargetPath = '" + pythonw().replace("'", "''") + "'\n"
        "$s.Arguments = '\"" + str(WINDOW_SCRIPT).replace("'", "''") + "\"'\n"
        "$s.WorkingDirectory = '" + str(REPO_ROOT).replace("'", "''") + "'\n"
        + ("$s.IconLocation = '" + str(icon).replace("'", "''") + "'\n" if icon else "")
        + "$s.Description = '킴스 허브 (오른쪽에 붙는 창)'\n$s.Save()\n"
    )
    code, out = powershell(script)
    if code != 0:
        raise RuntimeError(out.strip()[-300:])
    return link


def window_running() -> bool:
    handle = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, "Local\\KimsHubWindow")
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    return False


def cmd_window() -> int:
    missing = []
    for name, module in (("pywebview", "webview"), ("pystray", "pystray"), ("pillow", "PIL")):
        try:
            __import__(module)
        except ImportError:
            missing.append(name)
    if missing:
        say(f"[설치] {', '.join(missing)}")
        code, out = run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *missing], timeout=600)
        say(out.strip()[-800:])
        if code != 0:
            say("[실패] 패키지 설치")
            return 1
    else:
        say("[확인] 패키지 이미 설치됨")
    sys.path.insert(0, str(SCRIPTS))
    import kims_window  # noqa: E402

    icon = kims_window.ensure_icon()
    say(f"[아이콘] {icon or '만들지 못함'}")
    places = folders()
    if not places:
        say("[실패] 시작 프로그램 폴더를 찾지 못했습니다")
        return 1
    for key, label in (("startup", "시작 프로그램(로그인 때 자동 실행)"), ("programs", "시작 메뉴")):
        link = make_shortcut(places[key], icon)
        say(f"[바로가기] {label}: {link}")
    if window_running():
        say("[확인] 창이 이미 떠 있습니다 (오른쪽에 붙이려면 알림 영역 아이콘 > 오른쪽에 붙이기)")
        return 0
    subprocess.Popen(["explorer.exe", str(places["programs"] / SHORTCUT_NAME)], creationflags=NO_WINDOW)
    for _ in range(30):
        time.sleep(1)
        if window_running():
            say("[실행] 킴스 허브 창을 띄웠습니다")
            return 0
    say("[확인 필요] 창이 뜨지 않았습니다. reports/schedule/kims_window.log 를 보세요")
    return 1


def cmd_window_restart() -> int:
    """킴스 허브 창(kims_window.py 를 돌리는 pythonw)만 끄고 다시 띄운다."""
    code, out = powershell(
        "Get-CimInstance Win32_Process -Filter \"Name LIKE 'python%'\" | "
        "Where-Object { $_.CommandLine -like '*kims_window.py*' } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Write-Output $_.ProcessId }\n")
    say(f"[종료] 킴스 허브 창 프로세스: {' '.join(out.split()) or '없음'}")
    for _ in range(10):
        if not window_running():
            break
        time.sleep(0.5)
    return cmd_window()


def cmd_mcp_check() -> int:
    """Claude 앱에 연결할 MCP 도구를 실제 허브에 대고 한 번씩 불러 본다 (읽기 도구만)."""
    for package, module in (("mcp", "mcp"), ("pypdf", "pypdf")):
        try:
            __import__(module)
            say(f"[확인] {package} 패키지 있음")
        except ImportError:
            say(f"[설치] {package}")
            code, out = run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", package], timeout=600)
            say(out.strip()[-300:])
    sys.path.insert(0, str(SCRIPTS / "mcp"))
    import hub_tools  # noqa: E402

    checks = [("search_records", {"query": "회의록", "limit": 3}), ("list_meetings", {"limit": 3}), ("list_mails", {"limit": 2}),
              ("get_tasks", {"scope": "overdue"}), ("get_calendar", {"days": 7}), ("get_leave", {}), ("list_files", {"source": "folder", "limit": 3}),
              ("list_prep", {}), ("list_dev", {}), ("read_document", {"path": "reports/meetings/2026-12-11-테스트_회의.md"})]
    failed = 0
    for name, args in checks:
        try:
            out = hub_tools.HANDLERS[name](args)
            say(f"[도구] {name}: {len(out)}자 | " + " ".join(str(out).split())[:140])
        except Exception as exc:
            failed += 1
            say(f"[실패] {name}: {type(exc).__name__}: {exc}"[:300])
    files = hub_tools._snapshot().get("files") or []
    for ext in ("pptx", "pdf", "hwpx", "docx"):
        sample = next((f for f in files if str(f.get("ext") or "").lower() == ext and f.get("path")), None)
        if sample:
            out = hub_tools.HANDLERS["read_document"]({"ref": sample["id"]})
            say(f"[읽기 {ext}] {sample['title'][:40]}: {len(out)}자 | " + " ".join(out.split())[:100])
        else:
            say(f"[읽기 {ext}] PC 파일 목록에 {ext} 파일이 없어 건너뜀")
    say(f"[도구 수] {len(hub_tools.TOOL_SPECS)}개")
    failed += 0 if mcp_handshake() else 1
    return 1 if failed else 0


def mcp_handshake() -> bool:
    """Claude 앱이 하는 것처럼 MCP 서버를 stdio 로 띄워 initialize → tools/list 를 해 본다."""
    import json as _json

    server = SCRIPTS / "mcp" / "autoreport_mcp_server.py"
    env = dict(os.environ, AUTOREPORT_MCP_SCOPE="hub", PYTHONUTF8="1")
    proc = subprocess.Popen([sys.executable, str(server)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=env, creationflags=NO_WINDOW)
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                                                          "clientInfo": {"name": "check", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    try:
        out, err = proc.communicate(("\n".join(_json.dumps(m) for m in msgs) + "\n").encode("utf-8"), timeout=40)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
    names = []
    for line in out.decode("utf-8", errors="replace").splitlines():
        try:
            msg = _json.loads(line)
        except ValueError:
            continue
        if msg.get("id") == 2:
            names = [t["name"] for t in (msg.get("result") or {}).get("tools") or []]
    if names:
        say(f"[MCP 서버] 시작·응답 정상, 도구 {len(names)}개: {', '.join(names[:6])} …")
        return True
    say("[실패] MCP 서버 응답 없음: " + err.decode("utf-8", errors="replace").strip()[-300:])
    return False


PUBLISH_SPEC = REPO_ROOT / "reports" / "schedule" / "git_publish.json"


def git(repo: str, *args: str, timeout: int = 180) -> tuple[int, str]:
    env_args = ["git", "-c", "core.quotepath=off", "-C", repo, *args]
    result = subprocess.run(env_args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
                            env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    out = (result.stdout or b"") + (result.stderr or b"")
    return result.returncode, out.decode("utf-8", errors="replace").strip()


def cmd_git_publish() -> int:
    """reports/schedule/git_publish.json 에 적힌 저장소마다: 기본 브랜치면 새 브랜치로 바꾸고, 빼기 목록을 뺀 변경을 커밋해 push 한다."""
    import json as _json

    try:
        spec = _json.loads(PUBLISH_SPEC.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        say(f"[실패] 커밋 설명 파일을 읽지 못했습니다: {exc}")
        return 1
    failed = 0
    for item in spec.get("repos") or []:
        repo, branch = str(item["repo"]), str(item["branch"])
        say(f"=== {repo}")
        _, current = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        if current != branch:
            code, out = git(repo, "switch", branch) if git(repo, "rev-parse", "--verify", "--quiet", branch)[0] == 0 else git(repo, "switch", "-c", branch)
            say(f"[브랜치] {current} → {branch}: {out.splitlines()[-1] if out else 'ok'}")
            if code != 0:
                failed += 1
                continue
        pathspec = ["--", "."] + [f":(exclude){p}" for p in item.get("exclude") or []]
        code, out = git(repo, "add", "-A", *pathspec)
        if code != 0:
            say(f"[실패] add: {out[-300:]}")
            failed += 1
            continue
        _, staged = git(repo, "diff", "--cached", "--name-only")
        files = [l for l in staged.splitlines() if l.strip()]
        say(f"[스테이징] {len(files)}개 파일")
        if files:
            msg_file = PUBLISH_SPEC.with_name(f"git_msg_{Path(repo).name}.txt")
            msg_file.write_text(str(item["message"]), encoding="utf-8")
            code, out = git(repo, "commit", "-F", str(msg_file), timeout=300)
            say(f"[커밋] {'성공' if code == 0 else '실패'}: {out.splitlines()[-1] if out else ''}" if code == 0 else f"[커밋 실패] {out[-500:]}")
            if code != 0:
                failed += 1
                continue
        code, out = git(repo, "push", "-u", "origin", branch, timeout=300)
        say(f"[push] {'성공' if code == 0 else '실패'}: " + " | ".join(out.splitlines()[-3:]))
        if code != 0:
            failed += 1
        _, head = git(repo, "log", "-1", "--oneline")
        say(f"[최신 커밋] {head}")
    return 1 if failed else 0


def cmd_git_merge_main() -> int:
    """git_publish.json 의 저장소마다 작업 브랜치를 main 에 앞으로 감기(fast-forward)로만 합치고 push, 노트북은 main 으로 돌린다."""
    import json as _json

    spec = _json.loads(PUBLISH_SPEC.read_text(encoding="utf-8"))
    failed = 0
    for item in spec.get("repos") or []:
        repo, branch = str(item["repo"]), str(item["branch"])
        say(f"=== {repo}")
        code, out = git(repo, "fetch", "origin", timeout=300)
        if code != 0:
            say(f"[실패] fetch: {out[-300:]}")
            failed += 1
            continue
        if git(repo, "merge-base", "--is-ancestor", "origin/main", branch)[0] != 0:
            say("[멈춤] GitHub 의 main 에 이 브랜치에 없는 커밋이 있어 앞으로 감기로 합칠 수 없습니다. 손으로 확인이 필요합니다")
            failed += 1
            continue
        _, dirty = git(repo, "status", "--porcelain", "--untracked-files=no")
        if dirty:
            say(f"[멈춤] 커밋 안 한 변경이 있습니다: {dirty.splitlines()[:5]}")
            failed += 1
            continue
        for args in (("switch", "main"), ("merge", "--ff-only", branch), ("push", "origin", "main")):
            code, out = git(repo, *args, timeout=300)
            say(f"[{' '.join(args)}] {'성공' if code == 0 else '실패'}: " + " | ".join(out.splitlines()[-2:]))
            if code != 0:
                failed += 1
                break
        _, head = git(repo, "log", "-1", "--oneline", "main")
        _, remote = git(repo, "rev-parse", "--short", "origin/main")
        _, current = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        say(f"[결과] 지금 브랜치 {current}, main {head}, origin/main {remote}")
    return 1 if failed else 0


def ac_value(subgroup: str, setting: str) -> str:
    code, out = run(["powercfg", "/qh", "SCHEME_CURRENT", subgroup, setting], timeout=30)
    values = re.findall(r"AC[^\n:]*:\s*(0x[0-9a-fA-F]+)", out)
    if values:
        return values[-1]
    found = re.findall(r"0x[0-9a-fA-F]{8}", out)
    return f"(읽지 못함 {code}: {' '.join(out.split())[:300]})" if not found else f"{found[-2] if len(found) >= 2 else found[-1]}?"


def report_power() -> None:
    say(f"[전원] 전원 연결 시 절전까지: {ac_value('SUB_SLEEP', 'STANDBYIDLE')} (0x00000000 = 안 함)")
    say(f"[전원] 전원 연결 시 최대 절전까지: {ac_value('SUB_SLEEP', 'HIBERNATEIDLE')} (0x00000000 = 안 함)")
    say(f"[전원] 전원 연결 시 덮개 닫으면: {ac_value('SUB_BUTTONS', 'LIDACTION')} (0x00000000 = 아무것도 안 함)")


def cmd_power() -> int:
    steps = [
        ["powercfg", "/change", "standby-timeout-ac", "0"],
        ["powercfg", "/change", "hibernate-timeout-ac", "0"],
        ["powercfg", "/setacvalueindex", "SCHEME_CURRENT", "SUB_BUTTONS", "LIDACTION", "0"],
        ["powercfg", "/setactive", "SCHEME_CURRENT"],
    ]
    failed = 0
    for step in steps:
        code, out = run(step, timeout=30)
        if code != 0:
            failed += 1
            say(f"[실패] {' '.join(step[1:])}: {out.strip()[:200]}")
    report_power()
    say("[완료] 배터리로 쓸 때 설정은 바꾸지 않았습니다" if not failed else "[확인 필요] 일부 설정을 바꾸지 못했습니다")
    return 1 if failed else 0


def cmd_check() -> int:
    code, out = run(["schtasks", "/query", "/tn", HUB_TASK, "/fo", "LIST"], timeout=30)
    say(f"[허브 자동 시작] {HUB_TASK}: {'등록됨' if code == 0 else '없음'}")
    places = folders()
    if places:
        say(f"[창 자동 시작] 시작 프로그램 바로가기: {'있음' if (places['startup'] / SHORTCUT_NAME).exists() else '없음'}")
    say(f"[창] {'떠 있음' if window_running() else '안 떠 있음'}")
    code, out = powershell("Get-CimInstance Win32_Process -Filter \"Name LIKE 'python%'\" | "
                           "Where-Object { $_.CommandLine -like '*autoreport_mcp_server.py*' } | "
                           "ForEach-Object { Write-Output (\"{0} {1}\" -f $_.ProcessId, $_.ParentProcessId) }\n")
    rows = [line.split() for line in out.splitlines() if line.strip()]
    say(f"[Claude 앱 도구 서버] {'실행 중 ' + str(len(rows)) + '개 (pid/부모 ' + ', '.join('/'.join(r) for r in rows) + ')' if rows else '실행 안 됨'}")
    report_power()
    return 0


def main() -> int:
    if os.name != "nt":
        say("Windows 에서만 실행합니다")
        return 1
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    handlers = {"window": cmd_window, "window_restart": cmd_window_restart, "power": cmd_power, "check": cmd_check, "mcp_check": cmd_mcp_check, "git_publish": cmd_git_publish,
                "git_merge_main": cmd_git_merge_main}
    if cmd not in handlers:
        say(f"알 수 없는 명령: {cmd}")
        return 2
    return handlers[cmd]()


if __name__ == "__main__":
    sys.exit(main())
