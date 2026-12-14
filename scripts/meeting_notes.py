"""회의 녹음 → 회의록 (계획서 F1).

녹음 파일을 reports/meetings/inbox 에 넣으면 PC 안에서 faster-whisper 로 받아 적고,
reports/meetings/<날짜>-<이름>.md 회의록을 만들어 문서 기록부에 올린다.
요약과 액션 아이템은 Claude 대기열(meeting_notes)이 채우고, 내 몫의 액션 아이템은
허브 '승인 대기'에 요청으로 올라가 사람이 '작업 만들기'를 눌러야 Jira 가 생긴다.
녹음과 전사는 PC 밖 Gemini 로 보내지 않는다.

faster-whisper 는 Windows 기본 Python(WIN_PYTHON)에 설치해 그 Python 으로 실행한다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable
try:
    import quiet_subprocess  # Windows: git·cmd 실행 때 검은 창이 뜨지 않게
except ImportError:
    from scripts import quiet_subprocess
quiet_subprocess.install()

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
MEETINGS_DIR = REPO_ROOT / "reports" / "meetings"
AUDIO_EXT = {".m4a", ".mp3", ".wav", ".ogg", ".opus", ".webm", ".mp4", ".aac", ".flac", ".amr", ".3gp"}
ME_NAMES = ("김성수", "나", "본인")


def inbox_dir() -> Path:
    return Path(os.environ.get("MEETING_INBOX") or MEETINGS_DIR / "inbox")


def model_name() -> str:
    return os.environ.get("WHISPER_MODEL", "small").strip() or "small"


def _sib(name: str):
    import importlib

    for full in (f"scripts.{name}", name):
        if full in sys.modules:
            return sys.modules[full]
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        return importlib.import_module(f"scripts.{name}")
    except ImportError:
        return importlib.import_module(name)


def pending_audio() -> list[Path]:
    folder = inbox_dir()
    if not folder.exists():
        return []
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT and not p.name.startswith("."))


def _stamp(seconds: float) -> str:
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def decode_audio(path: Path):
    """16kHz 모노 float32 로 푼다. faster-whisper 내장 디코더는 새 PyAV 와 맞지 않는 옵션을 써서 직접 푼다."""
    import av  # type: ignore
    import numpy as np  # type: ignore

    chunks = []
    with av.open(str(path)) as container:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in container.decode(audio=0):
            chunks.extend(f.to_ndarray().reshape(-1) for f in resampler.resample(frame))
        chunks.extend(f.to_ndarray().reshape(-1) for f in resampler.resample(None))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def transcribe(path: Path, model: str | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from faster_whisper import WhisperModel  # type: ignore

    whisper = WhisperModel(model or model_name(), device="cpu", compute_type="int8")
    segments, info = whisper.transcribe(decode_audio(path), language="ko", vad_filter=True, beam_size=5)
    out = [{"start": float(s.start), "end": float(s.end), "text": str(s.text).strip()} for s in segments if str(s.text).strip()]
    return out, {"duration": float(getattr(info, "duration", 0) or 0), "language": getattr(info, "language", "ko")}


def note_text(title: str, recorded: str, segments: Iterable[dict[str, Any]], info: dict[str, Any], model: str) -> str:
    segs = list(segments)
    lines = [f"# 회의록 {title}", "", f"녹음 {recorded}, 길이 {_stamp(info.get('duration') or 0)}, 자동 전사(faster-whisper {model}). 이름·숫자는 녹음을 듣고 확인하세요.", "",
             "## 회의 개요", "", f"- 일시: {recorded} ({_stamp(info.get('duration') or 0)})", "- 회의명: (작성)", "- 장소: (작성)", "- 참석자: (작성)", "- 목적: (작성)", "",
             "## 요약", "", "(작성)", "", "## 안건별 논의", "", "(작성)", "", "## 결정 사항", "", "(작성)", "",
             "## 액션 아이템", "", "(작성)", "", "## 다음 일정", "", "(작성)", "", "## 전사", ""]
    if not segs:
        lines.append("(말소리를 찾지 못했습니다)")
    for seg in segs:
        lines.append(f"[{_stamp(seg['start'])}] {seg['text']}")
    lines.append("")
    return "\n".join(lines)


def _slug(text: str) -> str:
    text = re.sub(r"[^\w가-힣 .-]", "", text).strip().replace(" ", "_")
    return text[:60] or "회의"


def process_file(audio: Path, *, transcriber=transcribe, today: date | None = None, enqueue: bool = True) -> dict[str, Any]:
    today = today or date.today()
    model = model_name()
    recorded = datetime.fromtimestamp(audio.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    segments, info = transcriber(audio, model)
    title = f"{recorded[:10]} {audio.stem}"
    MEETINGS_DIR.mkdir(parents=True, exist_ok=True)
    note = MEETINGS_DIR / f"{recorded[:10]}-{_slug(audio.stem)}.md"
    if note.exists():
        note = MEETINGS_DIR / f"{recorded[:10]}-{_slug(audio.stem)}-{hashlib.sha1(str(audio).encode()).hexdigest()[:4]}.md"
    note.write_text(note_text(title, recorded, segments, info, model), encoding="utf-8")
    done_dir = inbox_dir() / "done"
    done_dir.mkdir(parents=True, exist_ok=True)
    target = done_dir / audio.name
    if target.exists():
        target = done_dir / f"{audio.stem}-{int(time.time())}{audio.suffix}"
    shutil.move(str(audio), str(target))
    doc_id = job_id = None
    try:
        doc_id = (_sib("doc_registry").register(note, by="claude", title=f"회의록 {title}", kind="meeting", note="녹음 자동 전사") or {}).get("id")
    except Exception:
        pass
    if enqueue and segments:
        try:
            job_id = (_sib("claude_jobs").enqueue("meeting_notes", note.stem, {"path": str(note), "title": title}, fallback_hours=24 * 14) or {}).get("id")
        except Exception:
            pass
    return {"audio": audio.name, "note": str(note), "doc_id": doc_id, "job": job_id, "segments": len(segments),
            "duration": round(info.get("duration") or 0)}


def _telegram(text: str) -> bool:
    """회의록이 생기면 폰(텔레그램)에 제목·길이만 알린다. 전사 내용은 보내지 않는다."""
    try:
        ps = _sib("portal_sync")
        cfg = ps.portal_config()
        if not cfg.get("enabled"):
            return False
        return bool(ps._post(cfg, "/api/pc/telegram/send", {"text": text[:1000]}).get("ok"))
    except Exception:
        return False


def _lock_path() -> Path:
    return MEETINGS_DIR / ".running"


def run(*, transcriber=transcribe) -> dict[str, Any]:
    files = pending_audio()
    if not files:
        return {"processed": [], "note": "받은 녹음 없음"}
    MEETINGS_DIR.mkdir(parents=True, exist_ok=True)
    lock = _lock_path()
    if lock.exists() and time.time() - lock.stat().st_mtime < 3 * 3600:
        return {"processed": [], "note": "이미 전사 중"}
    lock.write_text(str(os.getpid()), encoding="utf-8")
    results, errors = [], []
    try:
        for audio in files:
            try:
                results.append(process_file(audio, transcriber=transcriber))
            except Exception as exc:
                errors.append({"audio": audio.name, "error": f"{type(exc).__name__}: {exc}"[:300]})
                if audio.exists() and not isinstance(exc, ImportError):
                    failed = inbox_dir() / "failed"
                    failed.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(audio), str(failed / audio.name))
    finally:
        try:
            lock.unlink()
        except OSError:
            pass
    for r in results:
        minutes = max(1, round((r.get("duration") or 0) / 60))
        name = Path(r.get("note", "")).stem
        if r.get("segments"):
            _telegram(f"회의록을 만들었습니다: {name} ({minutes}분 녹음)\n요약과 할 일은 Claude가 채우고, 내 몫의 할 일은 PC 허브 승인 대기에 올라옵니다.")
        else:
            _telegram(f"녹음을 받았지만 말소리를 찾지 못했습니다: {name} ({minutes}분 녹음)\n마이크가 가려졌거나 조용한 곳이었는지 확인하세요.")
    for e in errors:
        _telegram(f"녹음을 회의록으로 만들지 못했습니다: {e.get('audio', '')}")
    status_path = MEETINGS_DIR / "last_run.json"
    status_path.write_text(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "processed": results, "errors": errors},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
    return {"processed": results, "errors": errors}


ACTION_RE = re.compile(r"^\s*[-*]\s*(?:\[[ xX]\]\s*)?(?:\[(?P<owner>[^\]]+)\]|(?P<owner2>[^:：]{1,12})[:：])\s*(?P<text>.+?)\s*$")
DUE_RE = re.compile(r"\(?\s*마감\s*[:：]?\s*(\d{4}-\d{2}-\d{2})\s*\)?")


def parse_actions(text: str) -> list[dict[str, str]]:
    m = re.search(r"^## 액션 아이템\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        return []
    out = []
    for line in m.group(1).splitlines():
        hit = ACTION_RE.match(line)
        if not hit:
            continue
        owner = (hit.group("owner") or hit.group("owner2") or "").strip()
        body = hit.group("text")
        due = DUE_RE.search(body)
        body = DUE_RE.sub("", body).strip(" -,")
        if body:
            out.append({"owner": owner, "text": body, "due": due.group(1) if due else ""})
    return out


def is_mine(owner: str) -> bool:
    return any(name in owner for name in ME_NAMES)


def add_actions(note_path: str | Path) -> list[dict[str, Any]]:
    note = Path(note_path)
    text = note.read_text(encoding="utf-8")
    title = (text.splitlines() or ["회의록"])[0].lstrip("# ").strip()
    requests = _sib("mail_requests")
    added = []
    for idx, action in enumerate(parse_actions(text)):
        if not is_mine(action["owner"]):
            continue
        item = requests.add({"subject": action["text"], "sender": title[:80], "due": action["due"], "source": "meeting",
                             "mail_key": "meeting|" + hashlib.sha1(f"{note.name}|{idx}|{action['text']}".encode("utf-8")).hexdigest()[:16],
                             "excerpt": f"{title} 액션 아이템", "reasons": ["회의록"]})
        added.append({"id": item.get("id"), "summary": item.get("summary"), "due": item.get("due")})
    return added


def notes(limit: int = 20) -> list[dict[str, Any]]:
    if not MEETINGS_DIR.exists():
        return []
    out = []
    for path in sorted(MEETINGS_DIR.glob("*.md"), reverse=True)[:limit]:
        text = path.read_text(encoding="utf-8", errors="replace")
        out.append({"name": path.stem, "filled": "(작성)" not in text, "actions": len(parse_actions(text))})
    return out


def setup() -> dict[str, Any]:
    """faster-whisper 를 이 Python 에 설치하고 모델을 미리 받아 둔다 (무료, PC 안에서만 실행)."""
    import subprocess

    MEETINGS_DIR.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {"python": sys.executable, "model": model_name(), "at": datetime.now().isoformat(timespec="seconds")}
    pip = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "faster-whisper"], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    print(pip.stdout[-3000:], pip.stderr[-2000:], sep="\n", flush=True)
    result["pip_exit"] = pip.returncode
    if pip.returncode == 0:
        try:
            from faster_whisper import WhisperModel  # type: ignore

            WhisperModel(model_name(), device="cpu", compute_type="int8")
            result["ok"] = True
        except Exception as exc:
            result.update(ok=False, error=f"{type(exc).__name__}: {exc}"[:300])
    else:
        result.update(ok=False, error="pip 설치 실패")
    (MEETINGS_DIR / "setup.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def setup_state() -> dict[str, Any]:
    try:
        return json.loads((MEETINGS_DIR / "setup.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def status() -> dict[str, Any]:
    last = {}
    try:
        last = json.loads((MEETINGS_DIR / "last_run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {"inbox": str(inbox_dir()), "waiting": [p.name for p in pending_audio()], "running": _lock_path().exists(),
            "model": model_name(), "setup": setup_state(), "last_run": last, "notes": notes()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="회의 녹음 → 회의록")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("run")
    sub.add_parser("status")
    sub.add_parser("setup")
    act = sub.add_parser("actions")
    act.add_argument("path")
    args = parser.parse_args(argv)
    if args.cmd == "run":
        result = run()
    elif args.cmd == "setup":
        result = setup()
    elif args.cmd == "actions":
        result = {"added": add_actions(args.path)}
    else:
        result = status()
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
