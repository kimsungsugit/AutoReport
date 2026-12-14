"""텔레그램 음성 메모 → PC 안에서 받아 적기 → 방문 일정 / 할 일 / 메모 (계획서 확장 아이디어 "음성 메모").

- 음성 파일은 폰 포털 Worker 가 텔레그램에서 대신 받아 넘긴다(POST /api/pc/telegram/file). PC 에 봇 토큰이 없어도 된다.
- 받아 적기는 회의록과 같은 faster-whisper(Windows 기본 Python, CPU int8)로 PC 안에서만 한다. 음성 파일은 받아 적은 뒤 지운다.
- 받아 적은 글은 텔레그램 글과 같은 규칙으로 나눈다:
  "내일 오후 2시 그린코어 방문" → 방문 일정(주소 후보 버튼이 텔레그램으로 감), "할 일 …" → 허브 승인 대기, 그 밖 → 오늘 활동 메모.
- 결과는 텔레그램으로 알린다(POST /api/pc/telegram/send). 기록은 reports/voice/voice.jsonl (글만, 음성 없음).

  python scripts/voice_memo.py transcribe <파일>   (Windows 기본 Python 이 부른다: 받아 적은 글을 JSON 한 줄로)
"""

from __future__ import annotations

import json
import os
import re
import ssl
import subprocess
import sys
import threading
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
VOICE_DIR = ROOT / "reports" / "voice"
VOICE_LOG = VOICE_DIR / "voice.jsonl"
MAX_BYTES = 20 * 1024 * 1024
_lock = threading.Lock()


def _sib(name: str):
    import importlib

    for full in (f"scripts.{name}", name):
        if full in sys.modules:
            return sys.modules[full]
    try:
        return importlib.import_module(f"scripts.{name}")
    except ImportError:
        return importlib.import_module(name)


# --- 말로 한 숫자를 글자 숫자로 ------------------------------------------------------------

_NATIVE_HOURS = {"열두": 12, "열한": 11, "열": 10, "아홉": 9, "여덟": 8, "일곱": 7, "여섯": 6, "다섯": 5, "네": 4, "세": 3, "두": 2, "한": 1}
_SINO = {"영": 0, "일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}


def _sino_number(word: str) -> int | None:
    """십이 → 12, 이십오 → 25, 삼십 → 30. 0~59 만."""
    if not word or any(ch not in "영일이삼사오육칠팔구십" for ch in word):
        return None
    if "십" in word:
        head, _, tail = word.partition("십")
        tens = _SINO.get(head, None) if head else 1
        ones = _SINO.get(tail, None) if tail else 0
        if tens is None or ones is None:
            return None
        value = tens * 10 + ones
    else:
        if len(word) != 1:
            return None
        value = _SINO[word]
    return value if value < 60 else None


def normalize_spoken(text: str) -> str:
    """받아 적은 말에서 '일정', 끝 문장부호, 말로 한 시각·날짜를 정리한다."""
    t = re.sub(r"[.!。…]+$", "", str(text or "").strip()).strip()
    t = re.sub(r"^(?:일정|방문\s*일정)\s*[,:]?\s+(?=(?:오늘|내일|모레|\d|[영일이삼사오육칠팔구십]+월))", "", t)
    for word, hour in _NATIVE_HOURS.items():
        t = re.sub(rf"(^|[\s])({word})\s*시", lambda m, h=hour: f"{m.group(1)}{h}시", t)
    t = re.sub(r"([영일이삼사오육칠팔구십]+)\s*분", lambda m: f"{_sino_number(m.group(1))}분" if _sino_number(m.group(1)) is not None else m.group(0), t)
    t = re.sub(r"([영일이삼사오육칠팔구십]+)\s*월\s*([영일이삼사오육칠팔구십]+)\s*일",
               lambda m: (f"{_sino_number(m.group(1))}월 {_sino_number(m.group(2))}일"
                          if _sino_number(m.group(1)) and _sino_number(m.group(2)) else m.group(0)), t)
    t = re.sub(r"(\d+)\s*시\s*(\d+)\s*분", r"\1시 \2분", t)
    return t


# --- 받아 적기 -------------------------------------------------------------------------

def transcribe_cli(path: str) -> int:
    segments, info = _sib("meeting_notes").transcribe(Path(path))
    print(json.dumps({"text": " ".join(s["text"] for s in segments).strip(), "duration": info.get("duration", 0)}, ensure_ascii=False))
    return 0


def transcribe_file(path: Path, runner: Callable[..., Any] = subprocess.run) -> str:
    py = _sib("hub_routes").win_python()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    proc = runner([py, str(Path(__file__).resolve()), "transcribe", str(path)], cwd=str(ROOT), capture_output=True, text=True,
                  encoding="utf-8", timeout=600, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-1:] or ["알 수 없는 오류"]
        raise RuntimeError(tail[0][:200])
    lines = [line for line in (proc.stdout or "").strip().splitlines() if line.startswith("{")]
    if not lines:
        raise RuntimeError("받아 적은 결과가 없습니다")
    return str(json.loads(lines[-1]).get("text") or "").strip()


# --- 나눠 넣기 ------------------------------------------------------------------------

TODO_RE = re.compile(r"^(?:할\s*일|할일|투두|todo)\s*[,:：]?\s*(.+)$", re.I)


def classify(text: str) -> dict[str, Any]:
    t = normalize_spoken(text)
    if not t:
        return {"kind": "empty", "text": ""}
    canon = _sib("hub_chat").canonical_visit(t)
    if canon:
        return {"kind": "visit", "text": t, "visit": canon}
    m = TODO_RE.match(t)
    if m:
        return {"kind": "todo", "text": m.group(1).strip()}
    return {"kind": "memo", "text": t}


def apply(plan: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    item_id = str(item.get("id") or "")
    if plan["kind"] == "visit":
        res = _sib("hub_chat").visit_api("add", text=plan["visit"], notify=True)
        return {"ok": bool(res.get("ok")), "note": "" if res.get("ok") else f"방문 일정을 넣지 못했습니다: {res.get('error', '')}"}
    if plan["kind"] == "todo":
        _sib("mail_requests").add({"subject": plan["text"][:200], "sender": "텔레그램 음성", "source": "telegram", "mail_key": f"tgv|{item_id}",
                                   "received": str(item.get("at") or "")[:10], "reasons": ["텔레그램 음성"]})
        return {"ok": True, "note": "할 일로 PC 허브 승인 대기에 올렸습니다. '작업 만들기'를 눌러야 Jira 가 생깁니다."}
    if plan["kind"] == "memo":
        _sib("hub_routes").record_activity({"type": "memo", "title": plan["text"][:200], "summary": "텔레그램 음성 메모", "dedup": f"voice|{item_id}"})
        return {"ok": True, "note": "오늘 활동 메모로 남겼습니다."}
    return {"ok": False, "note": "말소리를 알아듣지 못했습니다. 조금 더 또렷하게 다시 보내 주세요."}


def _download(cfg: dict[str, Any], file_id: str) -> bytes:
    request = urllib.request.Request(cfg["url"] + "/api/pc/telegram/file", data=json.dumps({"file_id": file_id}).encode("utf-8"), method="POST",
                                     headers={"Authorization": f"Bearer {cfg['pc_secret']}", "Content-Type": "application/json", "User-Agent": "AutoReport-voice"})
    with urllib.request.urlopen(request, timeout=60, context=ssl.create_default_context()) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise RuntimeError("음성 파일이 너무 큽니다")
    return data


def _log(entry: dict[str, Any]) -> None:
    try:
        VOICE_DIR.mkdir(parents=True, exist_ok=True)
        with VOICE_LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), **entry}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def process(cfg: dict[str, Any], item: dict[str, Any], post: Callable[..., dict[str, Any]], *,
            download: Callable[[dict[str, Any], str], bytes] = _download,
            transcriber: Callable[[Path], str] = transcribe_file) -> dict[str, Any]:
    item_id = re.sub(r"[^0-9a-z]", "", str(item.get("id") or ""))[:12] or "voice"
    path = VOICE_DIR / f"{item_id}.oga"
    with _lock:
        try:
            VOICE_DIR.mkdir(parents=True, exist_ok=True)
            path.write_bytes(download(cfg, str(item.get("file_id") or "")))
            text = transcriber(path)
        except Exception as exc:
            post(cfg, "/api/pc/telegram/send", {"text": f"음성 메모를 받아 적지 못했습니다: {exc}"[:300]})
            _log({"id": item_id, "ok": False, "error": str(exc)[:200]})
            return {"ok": False, "error": str(exc)}
        finally:
            try:
                path.unlink()
            except OSError:
                pass
        plan = classify(text)
        if plan["kind"] != "empty":
            post(cfg, "/api/pc/telegram/send", {"text": f"받아 적음: {text}"[:1000]})
        try:
            result = apply(plan, item)
        except Exception as exc:
            result = {"ok": False, "note": f"처리하지 못했습니다: {exc}"[:200]}
        if result.get("note"):
            post(cfg, "/api/pc/telegram/send", {"text": result["note"]})
        _log({"id": item_id, "kind": plan["kind"], "text": text[:500], "ok": result.get("ok")})
        return {"ok": bool(result.get("ok")), "kind": plan["kind"], "text": text}


def start(cfg: dict[str, Any], item: dict[str, Any], post: Callable[..., dict[str, Any]]) -> None:
    threading.Thread(target=lambda: process(cfg, item, post), name="voice-memo", daemon=True).start()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 2 and args[0] == "transcribe":
        return transcribe_cli(args[1])
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
