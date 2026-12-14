"""ntfy push notifications (stdlib only).

Configure with NTFY_TOPIC (required to send), NTFY_SERVER (default https://ntfy.sh)
and optional NTFY_TOKEN. Without a topic every call is a silent no-op so automation
never fails because notifications are not set up yet.
"""
from __future__ import annotations

import json
import os
import ssl
import sys
import urllib.request
from pathlib import Path
from typing import Any


def _load_env() -> None:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(env_path)
        return
    except ImportError:
        pass
    for raw in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def ntfy_config() -> dict[str, str]:
    _load_env()
    return {
        "server": os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/"),
        "topic": os.environ.get("NTFY_TOPIC", "").strip(),
        "token": os.environ.get("NTFY_TOKEN", "").strip(),
    }


def http_action(label: str, url: str, *, method: str = "POST", body: str = "", clear: bool = True) -> dict[str, Any]:
    action: dict[str, Any] = {"action": "http", "label": label, "url": url, "method": method, "clear": clear}
    if body:
        action["body"] = body
    return action


def view_action(label: str, url: str, *, clear: bool = False) -> dict[str, Any]:
    return {"action": "view", "label": label, "url": url, "clear": clear}


def send_notification(
    title: str,
    message: str,
    *,
    priority: int = 3,
    tags: list[str] | None = None,
    click: str = "",
    actions: list[dict[str, Any]] | None = None,
    topic: str = "",
    icon: str = "",
    timeout: float = 10.0,
) -> bool:
    cfg = ntfy_config()
    target_topic = topic or cfg["topic"]
    if not target_topic:
        return False
    payload: dict[str, Any] = {
        "topic": target_topic,
        "title": title[:250],
        "message": message[:4000],
        "priority": max(1, min(5, int(priority))),
    }
    if tags:
        payload["tags"] = tags
    if click:
        payload["click"] = click
    if actions:
        payload["actions"] = actions[:3]
    if icon:
        payload["icon"] = icon
    headers = {"Content-Type": "application/json"}
    if cfg["token"]:
        headers["Authorization"] = f"Bearer {cfg['token']}"
    request = urllib.request.Request(
        cfg["server"],
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=ssl.create_default_context()) as response:
            return 200 <= response.status < 300
    except Exception as exc:
        print(f"[notify] ntfy send failed: {exc}", file=sys.stderr)
        return False


def main(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Send an ntfy notification")
    parser.add_argument("title")
    parser.add_argument("message")
    parser.add_argument("--priority", type=int, default=3)
    parser.add_argument("--tag", action="append", default=[])
    parser.add_argument("--click", default="")
    args = parser.parse_args(argv)
    ok = send_notification(args.title, args.message, priority=args.priority, tags=args.tag, click=args.click)
    print("sent" if ok else "not sent (NTFY_TOPIC unset or request failed)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
