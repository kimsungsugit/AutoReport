"""킴스 허브 도구를 Claude 데스크톱 앱에 연결한다 (사용자가 직접 실행: scripts\\install_claude_app_mcp.cmd).

Claude 앱 설정 파일(claude_desktop_config.json)의 mcpServers 에 "kims-hub" 하나만 더한다. 다른 설정은 그대로 두고,
바꾸기 전 파일은 같은 폴더에 .bak-<시각> 으로 남긴다. 끝나면 Claude 앱을 완전히 끄고(알림 영역에서 종료) 다시 켠다.

연결되는 도구: 통합 검색, 문서·회의록·PC 파일 읽기, 메일 목록·미리보기, Jira 작업, 일정, 근태, 준비함, 새 개발,
일정 넣기, 근태신청서 확인 카드, Jira 변경 승인 요청. Jira·그룹웨어에 직접 쓰는 도구는 없다.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

SERVER = Path(__file__).resolve().parent / "mcp" / "autoreport_mcp_server.py"
NAME = "kims-hub"


def config_paths() -> list[Path]:
    """설정 폴더: 스토어(MSIX)판은 Packages\\Claude_*\\LocalCache\\Roaming\\Claude, 일반 설치판은 %APPDATA%\\Claude.
    설정 파일이 아직 없을 수 있으니 폴더를 찾는다 (파일은 없으면 새로 만든다)."""
    dirs = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs += sorted(d for d in (Path(local) / "Packages").glob("Claude_*/LocalCache/Roaming/Claude") if d.is_dir())
    appdata = os.environ.get("APPDATA")
    if appdata and (Path(appdata) / "Claude").is_dir():
        dirs.append(Path(appdata) / "Claude")
    return [d / "claude_desktop_config.json" for d in dirs]


def main() -> int:
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    entry = {"command": str(python), "args": [str(SERVER)], "env": {"AUTOREPORT_MCP_SCOPE": "hub", "PYTHONUTF8": "1"}}
    targets = config_paths()
    if not targets:
        print("Claude 데스크톱 앱 설정 폴더를 찾지 못했습니다. Claude 앱을 한 번 켠 뒤 다시 실행하세요.")
        return 1
    for path in targets:
        data = {}
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8") or "{}")
            except json.JSONDecodeError:
                print(f"[건너뜀] 설정 파일을 읽지 못했습니다(형식 오류): {path}")
                continue
            backup = path.with_name(path.name + time.strftime(".bak-%Y%m%d-%H%M%S"))
            shutil.copy2(path, backup)
            print(f"[백업] {backup}")
        data.setdefault("mcpServers", {})[NAME] = entry
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[연결] {path}")
    print()
    print("이제 Claude 앱을 완전히 끄고(작업표시줄 알림 영역의 Claude 아이콘 > 종료) 다시 켜세요.")
    print("새 대화에서 '킴스 허브에서 지난주 회의록 찾아서 결정 사항 정리해줘'처럼 물어보면 됩니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
