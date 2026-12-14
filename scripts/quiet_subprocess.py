"""Windows 에서 콘솔 없이 도는 프로세스가 git·cmd·powershell 같은 콘솔 프로그램을 실행할 때 검은 창이 뜨지 않게 한다.

허브(jira_proxy)는 다시 켜질 때 콘솔 없이(DETACHED) 뜨고, 그 상태에서 subprocess 로 git 을 부르면 Windows 가 매번 새 cmd 창을 연다.
install() 은 이 프로세스의 모든 subprocess 에 CREATE_NO_WINDOW 를 붙인다. 새 콘솔·분리 실행을 일부러 고른 호출은 그대로 둔다.
Windows 가 아니면 아무것도 하지 않는다.
"""
from __future__ import annotations

import os
import subprocess

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_CONSOLE = 0x00000010
DETACHED_PROCESS = 0x00000008


def install() -> bool:
    if os.name != "nt" or getattr(subprocess.Popen, "_quiet_installed", False):
        return False
    original = subprocess.Popen.__init__

    def __init__(self, *args, **kwargs):
        flags = kwargs.get("creationflags") or 0
        if not flags & (CREATE_NEW_CONSOLE | DETACHED_PROCESS):
            kwargs["creationflags"] = flags | CREATE_NO_WINDOW
        original(self, *args, **kwargs)

    subprocess.Popen.__init__ = __init__
    subprocess.Popen._quiet_installed = True
    return True
