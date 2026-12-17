"""Claude 작업 대기열: 생각이 필요한 일은 Gemini 대신 Claude 예약 작업이 처리한다.

- 스크립트는 enqueue() 로 일을 쌓는다(문서 초안 다듬기, 주간보고 요약 등).
- Claude 예약 작업(평일 하루 몇 번)이 pending 을 읽어 처리하고 complete() 로 닫는다.
  처리 방법은 scripts/claude_jobs_prompt.md 에 적어 둔다.
- fallback_due(): 정해진 시간(기본 6시간) 안에 Claude 가 못 처리한 일은 AI 모드가 켜져 있으면 Gemini 로 대신한다.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
JOBS_DIR = REPO_ROOT / "reports" / "claude_jobs"
QUEUE_JSON = JOBS_DIR / "queue.json"
SEEN_JSON = JOBS_DIR / "claude_seen.json"
CLAUDE_ACTIVE_HOURS = 36
GEMINI_FALLBACK_KINDS = {"polish_draft", "weekly_summary", "mail_triage", "reply_draft", "chat_request", "prep_doc"}
KINDS = {"polish_draft": "문서 초안 다듬기", "weekly_summary": "주간보고 요약 쓰기", "mail_triage": "요청 메일 분류",
         "reply_draft": "완료 회신 초안 다듬기", "chat_request": "챗에서 맡긴 일", "meeting_notes": "회의록 요약·액션 아이템",
         "prep_mail_reply": "회신·첨부 초안 미리 쓰기", "prep_doc": "문서 미리 준비", "prep_code": "코드 변경안 미리 준비",
         "prep_dev_req": "요구사항 분석서 쓰기", "prep_dev_plan": "프로그램 계획서·Jira 계획 쓰기", "prep_dev_design": "SW 설계문서 쓰기",
         "prep_dev_manual": "사용자 매뉴얼 쓰기", "prep_dev_slides": "발표 HTML 원고 쓰기", "prep_dev_change": "요구사항 변경 영향 분석",
         "file_summary": "파일 AI 요약"}
_lock = threading.Lock()


def preference() -> str:
    value = os.environ.get("AUTOREPORT_LLM_PREFERENCE", "claude").strip().lower()
    return value if value in ("claude", "gemini", "off") else "claude"


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def load() -> list[dict[str, Any]]:
    try:
        return list(json.loads(QUEUE_JSON.read_text(encoding="utf-8")).get("jobs") or [])
    except (OSError, json.JSONDecodeError):
        return []


def _save(jobs: list[dict[str, Any]]) -> None:
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    cutoff = (_now() - timedelta(days=30)).isoformat()
    jobs = [j for j in jobs if j.get("status") == "pending" or j.get("updated_at", "") >= cutoff]
    tmp = QUEUE_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, QUEUE_JSON)


def enqueue(kind: str, key: str, payload: dict[str, Any], *, fallback_hours: float = 6) -> dict[str, Any]:
    if kind not in KINDS:
        raise ValueError(f"unknown job kind {kind}")
    now = _now()
    with _lock:
        jobs = load()
        for job in jobs:
            if job.get("status") == "pending" and job.get("kind") == kind and job.get("key") == key:
                job.update(payload=payload, updated_at=now.isoformat())
                _save(jobs)
                return job
        job = {"id": secrets.token_hex(6), "kind": kind, "label": KINDS[kind], "key": str(key)[:80], "payload": payload,
               "status": "pending", "created_at": now.isoformat(), "updated_at": now.isoformat(),
               "fallback_at": (now + timedelta(hours=fallback_hours)).isoformat()}
        jobs.append(job)
        _save(jobs)
        return job


def pending() -> list[dict[str, Any]]:
    return [j for j in load() if j.get("status") == "pending"]


def complete(job_id: str, *, by: str = "claude", note: str = "", status: str = "done") -> dict[str, Any]:
    if status not in ("done", "failed", "skipped"):
        raise ValueError("status 는 done, failed, skipped")
    with _lock:
        jobs = load()
        for job in jobs:
            if job.get("id") == job_id:
                job.update(status=status, done_by=by, note=str(note)[:300], updated_at=_now().isoformat())
                _save(jobs)
                return job
    raise KeyError(job_id)


def _defer(job_id: str, *, hours: float, note: str = "") -> None:
    with _lock:
        jobs = load()
        for job in jobs:
            if job.get("id") == job_id:
                job.update(fallback_at=(_now() + timedelta(hours=hours)).isoformat(), note=note[:300], updated_at=_now().isoformat())
                _save(jobs)
                return


def mark_seen(now: datetime | None = None) -> dict[str, Any]:
    """Claude 예약 작업이 돌 때마다 남긴다. 최근에 Claude 가 돌았으면 Gemini 대체 처리를 미룬다."""
    data = {"at": (now or _now()).isoformat(timespec="seconds")}
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    SEEN_JSON.write_text(json.dumps(data), encoding="utf-8")
    return data


def claude_active(now: datetime | None = None, hours: float = CLAUDE_ACTIVE_HOURS) -> bool:
    now = now or _now()
    stamps = []
    try:
        stamps.append(json.loads(SEEN_JSON.read_text(encoding="utf-8")).get("at", ""))
    except (OSError, json.JSONDecodeError):
        pass
    stamps += [j.get("updated_at", "") for j in load() if j.get("done_by") == "claude"]
    latest = max((s for s in stamps if s), default="")
    if not latest:
        return False
    try:
        return (now - datetime.fromisoformat(latest)).total_seconds() < hours * 3600
    except ValueError:
        return False


def fallback_due(now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or _now()
    return [j for j in pending() if j.get("fallback_at", "") <= now.isoformat()]


def summary() -> dict[str, Any]:
    jobs = load()
    today = _now().date().isoformat()
    return {"pending": len([j for j in jobs if j.get("status") == "pending"]),
            "done_today": len([j for j in jobs if j.get("status") == "done" and j.get("updated_at", "")[:10] == today]),
            "by_claude_today": len([j for j in jobs if j.get("done_by") == "claude" and j.get("updated_at", "")[:10] == today]),
            "preference": preference()}


def _sib(name: str):
    import importlib
    import sys

    for full in (f"scripts.{name}", name):
        if full in sys.modules:
            return sys.modules[full]
    try:
        return importlib.import_module(f"scripts.{name}")
    except ImportError:
        return importlib.import_module(name)


def _register(path: Path, note: str) -> None:
    try:
        _sib("doc_registry").register(path, by="claude", note=note)
    except Exception:
        pass


def _fallback_polish_draft(job: dict[str, Any]) -> tuple[str, str]:
    path = Path(str((job.get("payload") or {}).get("path") or _sib("doc_drafts").DRAFTS_DIR / f"{job['key']}.md"))
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    polished = _sib("doc_drafts").polish_with_ai({"key": job["key"]}, text) if text else ""
    if not polished:
        return "skipped", "다듬을 내용 없음"
    path.write_text(polished, encoding="utf-8")
    _register(path, "Gemini 4 Hydrogen 대체 다듬기")
    return "done", "Claude 처리 시간 초과로 Gemini 4 Hydrogen 대체"


def _fallback_weekly_summary(job: dict[str, Any]) -> tuple[str, str]:
    payload = job.get("payload") or {}
    md_path, json_path = Path(str(payload.get("path") or "")), Path(str(payload.get("json") or ""))
    if not md_path.exists() or not json_path.exists():
        return "skipped", "주간보고 파일 없음"
    summary = _sib("weekly_digest").polish_with_ai(json.loads(json_path.read_text(encoding="utf-8")))
    if not summary:
        return "skipped", "요약을 만들지 못함"
    lines = md_path.read_text(encoding="utf-8").splitlines()
    insert_at = 1 if lines and lines[0].startswith("# ") else 0
    body = lines[:insert_at] + ["", "## 요약", "", summary.strip(), ""] + lines[insert_at:]
    md_path.write_text("\n".join(body).rstrip() + "\n", encoding="utf-8")
    _register(md_path, "Gemini 4 Hydrogen 대체 요약")
    return "done", "주간보고 요약을 Gemini 4 Hydrogen 으로 대체 작성"


def _fallback_mail_triage(job: dict[str, Any]) -> tuple[str, str]:
    payload = job.get("payload") or {}
    prompt = ("회사 메일의 제목과 보낸 사람만 보고, 받는 사람(김성수)에게 할 일을 요청하는 메일인지 판단하라. "
              "JSON 한 줄로만 답한다: {\"request\": true|false, \"summary\": \"할 일 제목 30자 이내\", \"due\": \"YYYY-MM-DD 또는 빈 문자열\"}\n"
              f"제목: {payload.get('subject', '')}\n보낸 사람: {payload.get('sender', '')}")
    raw = _sib("llm_models").generate("reasoning", prompt, max_tokens=300)
    try:
        data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    except (ValueError, json.JSONDecodeError):
        return "skipped", "판단 결과를 읽지 못함, 사람이 허브에서 정함"
    _sib("mail_requests").triage(job["key"], bool(data.get("request")), summary=str(data.get("summary") or ""), due=str(data.get("due") or ""))
    return "done", "Gemini 4 Hydrogen 이 " + ("요청으로 판단" if data.get("request") else "요청 아님으로 판단")


def _fallback_reply_draft(job: dict[str, Any]) -> tuple[str, str]:
    path = Path(str((job.get("payload") or {}).get("path") or ""))
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if not text or "(작성)" not in text:
        return "skipped", "다듬을 내용 없음"
    prompt = ("아래 업무 완료 회신 초안의 '(작성)' 부분을 같은 파일에 있는 Jira 작업 내용과 커밋 사실만으로 채워라. "
              "정중하고 짧게, 모르는 내용은 '(확인 필요)'. 보내지 않는다. Markdown 전체를 그대로 돌려준다.\n\n" + text)
    out = _sib("llm_models").generate("reasoning", prompt, max_tokens=2000)
    if not out.lstrip().startswith("#"):
        return "skipped", "결과 형식이 맞지 않음"
    path.write_text(out.strip() + "\n", encoding="utf-8")
    _register(path, "Gemini 4 Hydrogen 대체 회신 초안")
    return "done", "회신 초안을 Gemini 4 Hydrogen 으로 대체 작성"


def _fallback_chat_request(job: dict[str, Any]) -> tuple[str, str]:
    payload = job.get("payload") or {}
    request, path = str(payload.get("request") or ""), Path(str(payload.get("path") or ""))
    if not request or not str(path):
        return "skipped", "요청 내용 없음"
    tasks = []
    try:
        snap = json.loads((REPO_ROOT / "reports" / "schedule" / "tasks.json").read_text(encoding="utf-8"))
        tasks = [f"{i.get('key')} {i.get('summary')} ({i.get('status_name') or i.get('status')}, ~{i.get('end') or '-'})"
                 for i in snap.get("items") or [] if i.get("type") == "task" and i.get("status") != "done"][:30]
    except (OSError, json.JSONDecodeError):
        pass
    prompt = ("킴스 허브 챗에서 맡긴 일이다. 아래 Jira 작업 목록 같은 주어진 사실만 근거로 처리해 한국어 Markdown 으로 답한다. "
              "맨 위에 '# 제목' 한 줄. 모르는 내용은 '(확인 필요)'. 바깥으로 보내거나 고치는 일이 필요하면 '허브에서 직접 할 일'로 적는다.\n\n"
              f"요청: {request}\n\nJira 작업:\n" + "\n".join(tasks))
    out = _sib("llm_models").generate("reasoning", prompt, max_tokens=4000)
    if not out:
        return "skipped", "결과를 만들지 못함"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(out.strip() + "\n\n> 요청: " + request.replace("\n", " ") + "\n", encoding="utf-8")
    _register(path, "Gemini 4 Hydrogen 대체 처리")
    return "done", "챗 요청을 Gemini 4 Hydrogen 으로 대체 처리"


def _fallback_meeting_notes(job: dict[str, Any]) -> tuple[str, str]:
    return "skipped", "회의 녹음·전사는 PC 밖 Gemini 로 보내지 않음, 요약은 직접 확인"


def _prep_source(job: dict[str, Any]) -> tuple[dict[str, Any], Path]:
    payload = job.get("payload") or {}
    folder = Path(str(payload.get("dir") or ""))
    try:
        source = json.loads(Path(str(payload.get("source") or folder / "source.json")).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        source = {}
    return source, folder


def _fallback_prep_mail_reply(job: dict[str, Any]) -> tuple[str, str]:
    """메일 내용은 Gemini 로 보내지 않으므로 틀만 만든다."""
    source, folder = _prep_source(job)
    if not source or not folder.is_dir():
        return "skipped", "준비 정보 없음"
    sender = str(source.get("sender") or "").split("<")[0].strip()
    lines = [f"# RE: {source.get('subject', '')}", f"받는 사람: {source.get('sender', '')}", "",
             f"{sender}님, 안녕하세요." if sender else "안녕하세요.", "",
             f"보내 주신 '{source.get('summary') or source.get('subject', '')}' 건 잘 받았습니다.", "",
             "- 답변: (작성)", f"- 처리 예정일: {source.get('due') or '(작성)'}", "",
             "확인 후 다시 말씀드리겠습니다.", "", "감사합니다.", "",
             "<!-- Claude 가 시간 안에 처리하지 못해 틀만 만들었습니다. 메일 내용은 PC 밖 AI 로 보내지 않습니다. -->", ""]
    (folder / "reply.md").write_text("\n".join(lines), encoding="utf-8")
    _sib("prep_work").ready(str((job.get("payload") or {}).get("id")), "Claude 차례를 놓쳐 회신 틀만 만듦")
    return "done", "회신 틀만 작성 (메일 내용은 바깥 AI 로 보내지 않음)"


def _fallback_prep_doc(job: dict[str, Any]) -> tuple[str, str]:
    source, folder = _prep_source(job)
    if not source or not folder.is_dir():
        return "skipped", "준비 정보 없음"
    prep_id = str((job.get("payload") or {}).get("id"))
    if source.get("meeting"):
        m = source["meeting"]
        tasks = []
        try:
            snap = json.loads((REPO_ROOT / "reports" / "schedule" / "tasks.json").read_text(encoding="utf-8"))
            tasks = [f"- {i.get('key')} {i.get('summary')} ({i.get('status_name') or i.get('status')}, ~{i.get('end') or '-'})"
                     for i in snap.get("items") or [] if i.get("type") == "task" and i.get("status") != "done"][:12]
        except (OSError, json.JSONDecodeError):
            pass
        text = "\n".join([f"# 준비 자료: {m.get('name', '')}", "", f"- 일시: {m.get('start', '')}", f"- 장소: {m.get('place') or '(확인 필요)'}", "",
                          "## 목적", "(작성)", "", "## 관련 진행 중 작업", *(tasks or ["- (없음)"]), "", "## 확인할 점·질문", "- (작성)", "",
                          "## 준비물", "- (작성)", ""])
        (folder / "prep.md").write_text(text, encoding="utf-8")
    else:
        draft = Path(str(source.get("draft_file") or ""))
        text = draft.read_text(encoding="utf-8") if draft.is_file() else ""
        if not text:
            return "skipped", "초안 없음"
        polished = _sib("doc_drafts").polish_with_ai({"key": source.get("key", "")}, text) or text
        (folder / f"{source.get('key') or 'doc'}.md").write_text(polished, encoding="utf-8")
    _sib("prep_work").ready(prep_id, "Claude 대신 규칙·Gemini(사실만)로 준비")
    return "done", "문서 준비를 대체 처리"


def _fallback_prep_code(job: dict[str, Any]) -> tuple[str, str]:
    return "defer", "개발 산출물·코드 변경안은 Claude 만 쓴다, 다음 회차까지 기다림"


FALLBACKS = {"prep_mail_reply": _fallback_prep_mail_reply, "prep_doc": _fallback_prep_doc, "prep_code": _fallback_prep_code,
             **{k: _fallback_prep_code for k in ("prep_dev_req", "prep_dev_plan", "prep_dev_design", "prep_dev_manual", "prep_dev_slides", "prep_dev_change")},
             "meeting_notes": _fallback_meeting_notes, "polish_draft": _fallback_polish_draft, "weekly_summary": _fallback_weekly_summary,
             "mail_triage": _fallback_mail_triage, "reply_draft": _fallback_reply_draft, "chat_request": _fallback_chat_request}


def run_fallback() -> list[str]:
    """Claude 가 기한 안에 처리하지 못한 추론 일만 Gemini 4 Hydrogen 으로 대신한다 (꼭 API 를 써야 할 때만).
    AUTOREPORT_AI_MODE=off 면 하지 않는다."""
    done = []
    if os.environ.get("AUTOREPORT_AI_MODE", "summary") == "off":
        return done
    active = claude_active()
    for job in fallback_due():
        try:
            if active and job["kind"] in GEMINI_FALLBACK_KINDS:
                _defer(job["id"], hours=12, note="Claude 가 최근에도 돌고 있어 Gemini 대신 다음 Claude 차례를 기다림")
                continue
            handler = FALLBACKS.get(job["kind"])
            status, note = handler(job) if handler else ("skipped", "대체 처리 없음, 규칙 결과 유지")
            if status == "defer":
                _defer(job["id"], hours=24, note=note)
                continue
            complete(job["id"], by="gemini", note=note, status=status)
            done.append(job["id"])
        except Exception as exc:
            complete(job["id"], by="gemini", note=f"대체 실패: {exc}"[:200], status="failed")
    return done


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Claude 작업 대기열")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("list")
    done = sub.add_parser("done")
    done.add_argument("job_id")
    done.add_argument("--note", default="")
    done.add_argument("--status", default="done")
    sub.add_parser("fallback")
    sub.add_parser("seen")
    args = parser.parse_args(argv)
    if args.cmd == "seen":
        print(json.dumps(mark_seen(), ensure_ascii=False))
    elif args.cmd == "done":
        print(json.dumps(complete(args.job_id, note=args.note, status=args.status), ensure_ascii=False))
    elif args.cmd == "fallback":
        print(json.dumps({"fallback": run_fallback()}, ensure_ascii=False))
    else:
        print(json.dumps(pending(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
