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
import inspect
import json
import os
import re
import shutil
import sys
import time
from datetime import date, datetime, timedelta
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


DEFAULT_MODEL = "medium"
DEFAULT_THREADS = 6


def model_name() -> str:
    return os.environ.get("WHISPER_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL


def model_threads() -> int:
    try:
        return max(1, min(16, int(os.environ.get("WHISPER_THREADS") or DEFAULT_THREADS)))
    except ValueError:
        return DEFAULT_THREADS


def model_path(model: str) -> str:
    """Windows 는 허깅페이스 캐시에 심볼릭 링크를 못 만들어 내려받기가 실패할 수 있어, 큰 모델은 보통 폴더로 받는다."""
    if model in ("tiny", "base", "small") or Path(model).is_dir():
        return model
    from faster_whisper import download_model  # type: ignore

    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AutoReport" / "whisper" / model
    if not (base / "model.bin").is_file():
        download_model(model, output_dir=str(base))
    return str(base)


DEFAULT_GLOSSARY = ["EOL", "튜닝", "SW 설계서", "체크섬", "정상품", "EEPROM", "Read-back", "작업파일", "마스터", "슬레이브", "CSV",
                    "택타임", "합격률", "시뮬레이터", "공정 PC", "그린코어", "마스터지그", "지라", "액션 아이템"]
PROMPT_MAX = 180


def glossary_terms() -> list[str]:
    """받아 적기 힌트 용어: reports/meetings/glossary.txt(한 줄에 하나, 직접 고칠 수 있음) + 진행 중 개발 이름."""
    path = MEETINGS_DIR / "glossary.txt"
    if not path.is_file():
        try:
            MEETINGS_DIR.mkdir(parents=True, exist_ok=True)
            path.write_text("# 회의 받아 적기에 자주 나오는 말 (한 줄에 하나, #은 설명)\n" + "\n".join(DEFAULT_GLOSSARY) + "\n", encoding="utf-8")
        except OSError:
            pass
    terms: list[str] = []
    try:
        terms = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    except OSError:
        terms = list(DEFAULT_GLOSSARY)
    try:
        terms += [str(d.get("name") or "") for d in _sib("dev_flow").listing()[:6]]
    except Exception:
        pass
    out: list[str] = []
    for t in terms:
        t = re.sub(r"\s+", " ", t).strip()[:30]
        if t and t not in out:
            out.append(t)
    return out


def whisper_prompt(title: str = "", meta: dict[str, Any] | None = None) -> str:
    """받아 적기 첫머리 힌트: 회의명·참석자 (모델이 앞 문맥처럼 참고한다)."""
    meta = meta or {}
    head = "회의 녹음입니다."
    if title and title != "회의":
        head += f" 회의명: {title}."
    if meta.get("attendees"):
        head += f" 참석자: {str(meta['attendees'])[:60]}."
    return head[:PROMPT_MAX]


def whisper_hotwords() -> str:
    """자주 나오는 말(용어집): 녹음 전체에 걸쳐 그 낱말로 알아듣게 돕는다."""
    out = ""
    for t in glossary_terms():
        nxt = (out + ", " if out else "") + t
        if len(nxt) > PROMPT_MAX:
            break
        out = nxt
    return out


HALLUCINATIONS = ("시청해 주셔서 감사합니다", "시청해주셔서 감사합니다", "구독과 좋아요", "구독 좋아요", "좋아요와 구독", "MBC 뉴스", "다음 영상에서 만나요",
                  "자막 제공", "자막은 설정에서")


def _norm(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", str(text or "")).lower()


def clean_segments(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """조용한 구간에서 모델이 지어내는 흔한 말(유튜브 인사 등)과 같은 말 되풀이를 걸러낸다."""
    bad = [_norm(h) for h in HALLUCINATIONS]
    out: list[dict[str, Any]] = []
    for seg in segments:
        n = _norm(seg.get("text"))
        if not n or any(b in n and len(n) <= len(b) + 6 for b in bad):
            continue
        if len(out) >= 2 and _norm(out[-1]["text"]) == n == _norm(out[-2]["text"]):
            continue
        out.append(seg)
    return out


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


# stt_bench.py 로 고른 설정 (2026-12-17, 울림·소음 섞은 3명 회의): small 기본값 글자 오류 15.3%·용어 71% →
# medium + 용어집(hotwords) + 회의명 힌트 5.7%·92%, 1시간 녹음에 약 50분(6스레드, 보통 이하 우선순위)
TRANSCRIBE_OPTS: dict[str, Any] = {"vad_filter": True, "beam_size": 5, "condition_on_previous_text": False,
                                   "vad_parameters": {"min_silence_duration_ms": 700, "speech_pad_ms": 300}, "no_speech_threshold": 0.6}


def transcribe(path: Path, model: str | None = None, prompt: str = "", hotwords: str = "") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from faster_whisper import WhisperModel  # type: ignore

    name = model or model_name()
    try:
        where = model_path(name)
    except Exception as exc:
        print(f"[meeting_notes] {name} 모델을 받지 못해 small 로 받아 적습니다: {exc}", flush=True)
        name, where = "small", "small"
    whisper = WhisperModel(where, device="cpu", compute_type="int8", cpu_threads=model_threads())
    opts = dict(TRANSCRIBE_OPTS)
    if prompt:
        opts["initial_prompt"] = prompt
    if hotwords and "hotwords" in inspect.signature(whisper.transcribe).parameters:
        opts["hotwords"] = hotwords
    segments, info = whisper.transcribe(decode_audio(path), language="ko", **opts)
    out = [{"start": float(s.start), "end": float(s.end), "text": str(s.text).strip()} for s in segments if str(s.text).strip()]
    return clean_segments(out), {"duration": float(getattr(info, "duration", 0) or 0), "language": getattr(info, "language", "ko")}


NAME_STAMP_RE = re.compile(r"[_ -](\d{6})_(\d{4})(?:-\d+)?$")


def clean_title(stem: str) -> str:
    """녹음 파일 이름(회의_주간 회의_261217_1430)에서 회의 이름만 꺼낸다."""
    name = NAME_STAMP_RE.sub("", re.sub(r"^회의_", "", str(stem or ""))).replace("_", " ").strip()
    return re.sub(r"\s+", " ", name) or str(stem or "회의")


def started_at(audio: Path) -> datetime:
    """녹음 시작 시각: 파일 이름의 _yymmdd_HHMM, 없으면 파일 시각."""
    m = NAME_STAMP_RE.search(audio.stem)
    if m:
        try:
            return datetime.strptime(m.group(1) + m.group(2), "%y%m%d%H%M")
        except ValueError:
            pass
    return datetime.fromtimestamp(audio.stat().st_mtime)


INFO_FIELDS = ("title", "place", "attendees", "purpose")
INFO_LABEL = {"title": "회의명", "place": "장소", "attendees": "참석자", "purpose": "목적"}
INFO_MAX = {"title": 60, "place": 80, "attendees": 200, "purpose": 200}
SECTIONS = ("요약", "안건별 논의", "결정 사항", "액션 아이템", "미결·확인 필요", "다음 일정")


def _overview_line(key: str, value: str | None) -> str | None:
    """사람이 넣은 값은 그대로, 비워 둔(생략한) 칸은 줄을 빼고, 아직 모르는 칸은 (작성)으로 둔다."""
    if value is None:
        return f"- {INFO_LABEL[key]}: (작성)"
    return f"- {INFO_LABEL[key]}: {value}" if value else None


def note_text(title: str, recorded: str, segments: Iterable[dict[str, Any]], info: dict[str, Any], model: str, name: str = "",
              meta: dict[str, Any] | None = None) -> str:
    segs = list(segments)
    meta = dict(meta or {})
    if "title" not in meta and name and name != "회의":
        meta["title"] = name
    duration = info.get("duration") or 0
    try:
        end = (datetime.strptime(recorded, "%Y-%m-%d %H:%M") + timedelta(seconds=duration)).strftime("%H:%M")
        when = f"{recorded} ~ {end} ({_stamp(duration)})"
    except ValueError:
        when = f"{recorded} ({_stamp(duration)})"
    overview = [f"- 일시: {when}"] + [ln for ln in (_overview_line(k, meta.get(k)) for k in INFO_FIELDS) if ln]
    overview.append(f"- 작성: 자동 전사(faster-whisper {model}) + Claude 정리")
    lines = [f"# 회의록 {title}", "", f"녹음 {recorded}, 길이 {_stamp(duration)}, 자동 전사(faster-whisper {model}). 이름·숫자는 녹음을 듣고 확인하세요.", "",
             "## 회의 개요", "", *overview, ""]
    for sec in SECTIONS:
        lines += [f"## {sec}", "", "(작성)", ""]
    lines += ["## 전사", ""]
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
    recorded = started_at(audio).strftime("%Y-%m-%d %H:%M")
    name = clean_title(audio.stem)
    meta = take_info(audio, name, recorded[:10])
    if meta.get("title"):
        name = meta["title"]
    if transcriber is transcribe:
        segments, info = transcribe(audio, model, prompt=whisper_prompt(name, meta), hotwords=whisper_hotwords())
    else:
        segments, info = transcriber(audio, model)
    title = f"{recorded[:10]} {name}"
    MEETINGS_DIR.mkdir(parents=True, exist_ok=True)
    note = MEETINGS_DIR / f"{recorded[:10]}-{_slug(audio.stem)}.md"
    if note.exists():
        note = MEETINGS_DIR / f"{recorded[:10]}-{_slug(audio.stem)}-{hashlib.sha1(str(audio).encode()).hexdigest()[:4]}.md"
    note.write_text(note_text(title, recorded, segments, info, model, name, meta), encoding="utf-8")
    if meta:
        _save_meta(note.stem, meta)
    done_dir = inbox_dir() / "done"
    done_dir.mkdir(parents=True, exist_ok=True)
    target = done_dir / audio.name
    if target.exists():
        target = done_dir / f"{audio.stem}-{int(time.time())}{audio.suffix}"
    shutil.move(str(audio), str(target))
    side = audio.with_name(audio.name + ".json")
    if side.is_file():
        shutil.move(str(side), str(target.with_name(target.name + ".json")))
    _remember_audio(note.stem, target.name)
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


def _lower_priority() -> None:
    """받아 적기는 CPU 를 오래 쓰므로 Windows 에서 '보통 이하' 우선순위로 돌려 PC 작업이 느려지지 않게 한다."""
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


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
    _lower_priority()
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


def _audio_map() -> dict[str, str]:
    try:
        data = json.loads((MEETINGS_DIR / "audio.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _remember_audio(stem: str, audio_name: str) -> None:
    data = _audio_map()
    data[stem] = audio_name
    try:
        (MEETINGS_DIR / "audio.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def _meta_all() -> dict[str, dict[str, str]]:
    """사람이 넣은 회의 정보(reports/meetings/meta.json): 회의록 이름 → {title, place, attendees, purpose}. 빈 값은 '생략'."""
    data: dict[str, dict[str, str]] = {}
    try:
        raw = json.loads((MEETINGS_DIR / "meta.json").read_text(encoding="utf-8"))
        data = {k: v for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        pass
    try:
        old = json.loads((MEETINGS_DIR / "titles.json").read_text(encoding="utf-8"))
        for stem, title in (old.items() if isinstance(old, dict) else []):
            data.setdefault(stem, {}).setdefault("title", str(title))
    except (OSError, ValueError):
        pass
    return data


def _save_meta(stem: str, values: dict[str, Any]) -> dict[str, str]:
    data = _meta_all()
    cur = data.setdefault(stem, {})
    cur.update({k: str(values[k]) for k in INFO_FIELDS if k in values})
    MEETINGS_DIR.mkdir(parents=True, exist_ok=True)
    (MEETINGS_DIR / "meta.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return cur


TITLE_MAX = 60


def _clean_input(title: str, limit: int = TITLE_MAX) -> str:
    title = re.sub(r"[\x00-\x1f\x7f]", " ", str(title or ""))
    return re.sub(r"\s+", " ", title).strip()[:limit].strip()


def clean_info(values: dict[str, Any] | None) -> dict[str, str]:
    """앱에서 받은 회의 정보 정리. 넘어온 칸만 남기고(빈 값 = 생략), 넘어오지 않은 칸은 건드리지 않는다."""
    values = values or {}
    return {k: _clean_input(values.get(k), INFO_MAX[k]) for k in INFO_FIELDS if k in values and values.get(k) is not None}


def set_info(mid: str, values: dict[str, Any]) -> dict[str, Any]:
    """회의 정보 고치기(회의 뒤): 앱 목록(meta.json)과 회의록의 첫 줄·회의 개요 줄, 문서 기록부 제목을 함께 바꾼다."""
    info = clean_info(values)
    if "title" in info and not info["title"]:
        return {"ok": False, "error": "회의 제목은 비울 수 없습니다"}
    if not info:
        return {"ok": False, "error": "바꿀 내용이 없습니다"}
    note, audio = find(mid)
    if not note:
        return {"ok": False, "error": "그 회의를 찾지 못했습니다"}
    if audio and _audio_map().get(note.stem) != audio.name:
        _remember_audio(note.stem, audio.name)
    saved = _save_meta(note.stem, info)
    text = note.read_text(encoding="utf-8", errors="replace")
    lines = text.split("\n")
    head = re.match(r"# 회의록 (\d{4}-\d{2}-\d{2})", lines[0] if lines else "")
    day = head.group(1) if head else note.stem[:10]
    if "title" in info and lines and lines[0].startswith("# "):
        lines[0] = f"# 회의록 {day} {info['title']}"
    lines = _apply_overview(lines, info)
    new_text = "\n".join(lines)
    if new_text != text:
        note.write_text(new_text, encoding="utf-8")
    try:
        _sib("doc_registry").register(note, by="me", title=f"회의록 {day} {saved.get('title') or clean_title(note.stem[11:])}", kind="meeting",
                                      note="회의 정보 고침")
    except Exception:
        pass
    return {"ok": True, "id": mid, **{k: saved.get(k, "") for k in INFO_FIELDS}}


def _apply_overview(lines: list[str], info: dict[str, str]) -> list[str]:
    """회의 개요 절의 '- 장소:' 같은 줄을 바꾸거나 넣거나(값), 뺀다(빈 값)."""
    try:
        start = lines.index("## 회의 개요")
    except ValueError:
        return lines
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    block = lines[start + 1:end]
    for key, value in info.items():
        label = INFO_LABEL[key]
        idx = next((i for i, ln in enumerate(block) if re.match(rf"^- {label}:", ln)), None)
        if idx is not None:
            if value:
                block[idx] = f"- {label}: {value}"
            else:
                block.pop(idx)
        elif value:
            order = [INFO_LABEL[k] for k in INFO_FIELDS]
            later = [i for i, ln in enumerate(block) if any(re.match(rf"^- {lab}:", ln) for lab in order[order.index(label) + 1:])]
            at = later[0] if later else next((i for i, ln in enumerate(block) if ln.startswith("- 작성:")), None)
            if at is None:
                at = max((i + 1 for i, ln in enumerate(block) if ln.startswith("- ")), default=len(block))
            block.insert(at, f"- {label}: {value}")
    return lines[:start + 1] + block + lines[end:]


def set_title(mid: str, title: str) -> dict[str, Any]:
    res = set_info(mid, {"title": title})
    return {"ok": True, "id": mid, "title": res["title"]} if res.get("ok") else res


PENDING_DAYS = 3


def _pending() -> list[dict[str, Any]]:
    try:
        data = json.loads((MEETINGS_DIR / "pending_info.json").read_text(encoding="utf-8"))
        return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def add_pending(values: dict[str, Any], day: str = "") -> dict[str, Any]:
    """회의 전에 넣은 정보(폰 [지금 녹음]): 녹음이 들어와 회의록을 만들 때 제목·날짜가 맞으면 채운다."""
    info = clean_info(values)
    if not info.get("title"):
        info["title"] = "회의"
    day = day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day or "") else date.today().isoformat()
    keep = [d for d in _pending() if (date.today() - date.fromisoformat(str(d.get("day") or "1970-01-01"))).days <= PENDING_DAYS]
    keep = [d for d in keep if not (d.get("day") == day and d.get("title") == info["title"])]
    keep.append({**info, "day": day, "at": datetime.now().isoformat(timespec="seconds")})
    MEETINGS_DIR.mkdir(parents=True, exist_ok=True)
    (MEETINGS_DIR / "pending_info.json").write_text(json.dumps(keep[-30:], ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, **info, "day": day}


def take_info(audio: Path, name: str, day: str) -> dict[str, str]:
    """녹음과 함께 온 회의 정보: PC 녹음의 옆 파일(.json) 또는 회의 전에 넣어 둔 정보(같은 날·같은 제목)."""
    side = audio.with_name(audio.name + ".json")
    if side.is_file():
        try:
            return clean_info(json.loads(side.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    items = _pending()
    want = _norm(name)
    for i, d in enumerate(items):
        if d.get("day") == day and _norm(d.get("title")) == want:
            items.pop(i)
            try:
                (MEETINGS_DIR / "pending_info.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError:
                pass
            return clean_info(d)
    return {}


REC_ID_RE = re.compile(r"[0-9a-f]{12}")
REC_STALE_SECONDS = 15 * 60
REC_MAX_BYTES = 400 * 1024 * 1024


def _rec_dir() -> Path:
    return MEETINGS_DIR / "recording"


def _rec_meta(rid: str) -> dict[str, Any] | None:
    try:
        return json.loads((_rec_dir() / f"{rid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def rec_start(title: str = "", info: dict[str, Any] | None = None) -> dict[str, Any]:
    """PC 허브에서 바로 녹음: 브라우저가 조각을 보내면 이어 붙이고, 끝나면 inbox 로 넘겨 회의록을 만든다."""
    import secrets

    rec_recover()
    _rec_dir().mkdir(parents=True, exist_ok=True)
    rid = secrets.token_hex(6)
    meta = {"id": rid, "title": _clean_input(title), "info": clean_info(info), "started": datetime.now().isoformat(timespec="seconds"), "seq": 0, "bytes": 0}
    (_rec_dir() / f"{rid}.part").write_bytes(b"")
    (_rec_dir() / f"{rid}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "id": rid, "started": meta["started"]}


def rec_chunk(rid: str, seq: int, data: bytes) -> dict[str, Any]:
    if not REC_ID_RE.fullmatch(str(rid or "")):
        return {"ok": False, "error": "녹음 id 가 잘못됐습니다"}
    meta = _rec_meta(rid)
    if not meta:
        return {"ok": False, "error": "녹음을 찾지 못했습니다(이미 끝났을 수 있습니다)"}
    have = int(meta.get("seq") or 0)
    if int(seq) < have:
        return {"ok": True, "seq": have, "note": "이미 받은 조각"}
    if int(seq) > have:
        return {"ok": False, "seq": have, "error": "조각 순서가 어긋났습니다"}
    if int(meta.get("bytes") or 0) + len(data) > REC_MAX_BYTES:
        return {"ok": False, "error": "녹음이 너무 깁니다"}
    with (_rec_dir() / f"{rid}.part").open("ab") as fh:
        fh.write(data)
    meta.update(seq=have + 1, bytes=int(meta.get("bytes") or 0) + len(data))
    (_rec_dir() / f"{rid}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "seq": meta["seq"], "bytes": meta["bytes"]}


def _rec_close(rid: str, title: str = "") -> dict[str, Any]:
    meta = _rec_meta(rid) or {}
    part = _rec_dir() / f"{rid}.part"
    if not part.is_file():
        return {"ok": False, "error": "녹음을 찾지 못했습니다"}
    try:
        (_rec_dir() / f"{rid}.json").unlink()
    except OSError:
        pass
    if part.stat().st_size < 2048:
        moved = MEETINGS_DIR / "to_delete"
        moved.mkdir(parents=True, exist_ok=True)
        shutil.move(str(part), str(moved / part.name))
        return {"ok": False, "error": "녹음된 소리가 거의 없어 저장하지 않았습니다"}
    try:
        started = datetime.fromisoformat(str(meta.get("started") or ""))
    except ValueError:
        started = datetime.fromtimestamp(part.stat().st_mtime)
    name = re.sub(r"[\\/:*?\"<>|]", " ", _clean_input(title or meta.get("title") or "", 40)).strip() or "회의"
    inbox = inbox_dir()
    inbox.mkdir(parents=True, exist_ok=True)
    target = inbox / f"회의_{name}_{started.strftime('%y%m%d_%H%M')}.webm"
    if target.exists():
        target = inbox / f"회의_{name}_{started.strftime('%y%m%d_%H%M')}-{rid[:4]}.webm"
    side = dict(meta.get("info") or {})
    if title or meta.get("title"):
        side["title"] = _clean_input(title or meta.get("title"))
    if side:
        target.with_name(target.name + ".json").write_text(json.dumps(side, ensure_ascii=False), encoding="utf-8")
    shutil.move(str(part), str(target))
    return {"ok": True, "file": target.name, "bytes": target.stat().st_size}


def rec_finish(rid: str, title: str = "") -> dict[str, Any]:
    if not REC_ID_RE.fullmatch(str(rid or "")):
        return {"ok": False, "error": "녹음 id 가 잘못됐습니다"}
    return _rec_close(rid, title)


def rec_recover() -> list[str]:
    """브라우저가 닫혀 끝나지 못한 녹음(15분 넘게 조각이 안 온 것)을 그대로 회의록 대기열에 넘긴다."""
    out = []
    folder = _rec_dir()
    if not folder.is_dir():
        return out
    for part in folder.glob("*.part"):
        if time.time() - part.stat().st_mtime > REC_STALE_SECONDS:
            res = _rec_close(part.stem)
            if res.get("ok"):
                out.append(res["file"])
    return out


def meeting_id(stem: str) -> str:
    return hashlib.sha1(stem.encode("utf-8")).hexdigest()[:12]


def _section(text: str, name: str) -> str:
    m = re.search(rf"^## {re.escape(name)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    body = (m.group(1) if m else "").strip()
    return "" if not body or body == "(작성)" else body


def _audio_for(stem: str, text: str) -> Path | None:
    done = inbox_dir() / "done"
    known = _audio_map().get(stem)
    if known and (done / known).is_file():
        return done / known
    head = re.match(r"# 회의록 \d{4}-\d{2}-\d{2} (.+)", text)
    want = (head.group(1).strip() if head else "")
    if not want or not done.is_dir():
        return None
    for f in sorted(done.iterdir()):
        if f.suffix.lower() in AUDIO_EXT and (f.stem == want or f.stem.startswith(want + "-")):
            return f
    return None


def listing(limit: int = 30) -> list[dict[str, Any]]:
    """앱의 회의 목록: 회의명·일시·길이·요약·결정·액션 아이템·녹음 파일 (전사 본문은 넣지 않는다)."""
    if not MEETINGS_DIR.exists():
        return []
    out = []
    metas = _meta_all()
    for path in sorted(MEETINGS_DIR.glob("*.md"), reverse=True)[:limit]:
        text = path.read_text(encoding="utf-8", errors="replace")
        first = text.splitlines()[0] if text else ""
        head = re.search(r"녹음 (\d{4}-\d{2}-\d{2} \d{2}:\d{2}), 길이 ([0-9:]+)", text)
        overview = _section(text, "회의 개요")
        user = metas.get(path.stem, {})
        field = lambda key: next((ln.split(":", 1)[1].strip() for ln in overview.splitlines() if ln.lstrip("- ").startswith(key + ":") and "(작성)" not in ln), "")
        pick = lambda k: user[k] if k in user else field(INFO_LABEL[k])
        audio = _audio_for(path.stem, text)
        out.append({"id": meeting_id(path.stem), "name": path.stem,
                    "title": user.get("title") or field("회의명") or clean_title(re.sub(r"^#\s*회의록\s*(\d{4}-\d{2}-\d{2}\s*)?", "", first).strip() or path.stem),
                    "recorded": head.group(1) if head else path.stem[:10], "length": head.group(2) if head else "",
                    "place": pick("place"), "attendees": pick("attendees"), "purpose": pick("purpose"),
                    "edited": sorted(k for k in user if k in INFO_FIELDS), "open": _section(text, "미결·확인 필요")[:500], "filled": "(작성)" not in _section(text, "요약") and bool(_section(text, "요약")),
                    "summary": _section(text, "요약")[:900], "decisions": _section(text, "결정 사항")[:600],
                    "actions": parse_actions(text)[:12], "next": _section(text, "다음 일정")[:300],
                    "audio": {"name": audio.name, "size": audio.stat().st_size} if audio else None})
    return out


def find(mid: str) -> tuple[Path | None, Path | None]:
    """회의 id → (회의록 .md, 녹음 파일)."""
    if not re.fullmatch(r"[0-9a-f]{12}", str(mid or "")) or not MEETINGS_DIR.exists():
        return None, None
    for path in MEETINGS_DIR.glob("*.md"):
        if meeting_id(path.stem) == mid:
            return path, _audio_for(path.stem, path.read_text(encoding="utf-8", errors="replace"))
    return None, None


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
