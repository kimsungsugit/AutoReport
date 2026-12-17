"""근태신청서 상신 승인 흐름.

1) 요청(허브 챗·텔레그램·폰): request(intent) → 준비함에 "근태 상신" 승인 대기 항목(신청서.md) + 폰 알림(포털 링크).
   출장이면 출장지를 카카오로 찾아 첫 후보 주소를 함께 보여 준다(전에 고른 주소가 있으면 그것).
2) 사람이 승인(PC 준비함·폰 앱) → on_approved: 확장에 "채우고 결재선 넣고 내용 확인 뒤 상신" 명령(submit=True, prep_id).
   다시 준비에 남긴 말은 출장지·주소 고침으로 보고 주소를 다시 찾는다.
3) 확장이 결과를 알리면 on_command_done: 완료·실패 알림. 출장이 상신되면 after_submit 으로
   그날 방문 일정(출발 알림)을 넣고 고른 주소로 확정하며, 회사·집 주소가 있으면 경로 캡처·유류비까지 만든다.
상신은 이 승인을 거친 것만 한다. 메일 발송·결재 승인은 하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

KIND = "gw_submit"
DOC_NAME = "신청서.md"
FRESH_HOURS = 12
FILL_RE = re.compile(r"^\s*(?P<field>출장\s*목적|사유|목적|출장지|장소)\s*(?:은|는|:|：)?\s*(?P<value>\S.{0,119}?)\s*$")
DIRECT_RE = re.compile(r"^\s*(?P<what>(?:직출|직퇴)(?:\s*(?:하고|,|·|및|과|\+)?\s*(?:직출|직퇴))?(?:\s*(?:없음|안\s*함|아님))?|둘\s*다\s*(?:아님|안\s*함|없음))"
                       r"\s*(?:이에요|입니다|이야|예요|요|해\s*줘|체크)?\s*\.?\s*$")


def _sib(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(f"scripts.{name}" if __package__ == "scripts" else name)


def _source(item: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads((_sib("prep_work").item_dir(item) / "source.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_source(item: dict[str, Any], source: dict[str, Any]) -> None:
    (_sib("prep_work").item_dir(item) / "source.json").write_text(json.dumps(source, ensure_ascii=False, indent=1), encoding="utf-8")


def portal_link() -> str:
    try:
        ps = _sib("portal_sync")
        cfg = ps.portal_config()
        return ps.login_link(cfg) if cfg.get("enabled") else ""
    except Exception:
        return ""


def _md(d: str) -> str:
    return f"{int(d[5:7])}/{int(d[8:10])}" if len(d) >= 10 else d


def summary_md(intent: dict[str, Any], place: dict[str, Any] | None, candidates: list[dict[str, Any]]) -> str:
    trip = intent.get("action") == "trip"
    days = _md(intent["start"]) + (f" ~ {_md(intent['end'])}" if intent.get("end") and intent["end"] != intent["start"] else "")
    reason = " ".join(x for x in (intent.get("place") if trip else "", intent.get("reason")) if x) or "(비움)"
    rows = [("종류", intent.get("form_label") or intent.get("label") or ""), ("날짜", days)]
    if trip or intent.get("start_time"):
        rows.append(("시간", f"{intent.get('start_time') or '08:30'} ~ {intent.get('end_time') or '17:40'}"))
    if trip:
        rows.append(("현지출퇴근", " · ".join(x for x in ("출근(직출)" if intent.get("direct_out") else "", "퇴근(직퇴)" if intent.get("direct_in") else "") if x) or "체크 안 함"))
    rows.append(("사유", reason))
    rows.append(("결재", " → ".join(intent.get("approvers") or []) or "결재선 기본값"))
    lines = [f"# 근태신청서 상신 · {intent.get('label', '')} {days}", "", "승인하면 그룹웨어 근태신청서(관리)에 아래대로 채우고 결재선을 넣은 뒤, 채운 내용을 다시 확인하고 **상신**합니다.", "",
             "| 항목 | 값 |", "|------|-----|"] + [f"| {k} | {v} |" for k, v in rows]
    if trip and intent.get("place"):
        lines += ["", "## 출장지 주소"]
        if place:
            lines += [f"- **{place.get('label', '')}**" + (" (전에 고른 주소)" if place.get("via") == "saved" else "")]
            others = [c for c in candidates[1:3]]
            if others:
                lines += ["- 다른 후보: " + " / ".join(c.get("label", "") for c in others)]
            lines += ["", "주소가 틀리면 \"다시 준비\"에 맞는 주소나 장소 이름을 적어 주세요. 승인하면 이 주소로 그날 방문 일정(출발 알림)과 경로 캡처를 만듭니다."]
        else:
            lines += ["- 주소를 찾지 못했습니다. \"다시 준비\"에 도로명 주소를 적어 주시면 다시 찾습니다. 그냥 승인하면 상신만 합니다."]
    miss, used = missing(intent), defaults_used(intent)
    if miss:
        lines += ["", "## 비어 있는 칸"] + [f"- {m}" for m in miss] + ["", "챗·텔레그램에 \"사유 시료 전달\", \"장소 그린코어\"처럼 보내면 이 신청서에 채웁니다."]
    if used:
        lines += ["", "## 기본값으로 넣은 것"] + [f"- {u}" for u in used]
    warns = intent.get("warnings") or []
    if warns:
        lines += ["", "## 확인할 점"] + [f"- {w}" for w in warns]
    return "\n".join(lines) + "\n"


def _find_place(query: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]], str]:
    if not query:
        return None, [], ""
    try:
        res = _sib("trip_route").lookup([{"role": "stop", "kind": "stop", "name": query, "query": query}])
        pt = res["points"][0]
        cands = pt.get("candidates") or []
        return (cands[0] if cands else None), cands, pt.get("matched", "")
    except Exception:
        return None, [], ""


def missing(intent: dict[str, Any]) -> list[str]:
    """신청서에서 비어 있는 칸(사람이 채워야 할 것). 근태신청서 안내문: 구분·시작·종료 필수, 출장에서 현지출퇴근을 체크하면 사유 필수.
    연차류 사유는 비워도 되므로 묻지 않는다."""
    if intent.get("action") != "trip":
        return []
    out = []
    if not str(intent.get("place") or "").strip():
        out.append("출장지")
    if not str(intent.get("reason") or "").strip():
        out.append("출장 목적(사유)")
    return out


def defaults_used(intent: dict[str, Any]) -> list[str]:
    """말씀이 없어서 기본값으로 넣은 것."""
    if intent.get("action") != "trip":
        return []
    out = []
    if not intent.get("direct_out") and not intent.get("direct_in") and not intent.get("direct_said"):
        out.append("직출·직퇴: 말씀이 없어 둘 다 체크 안 함")
    if not intent.get("start_time") and not intent.get("end_time"):
        out.append("시간: 기본 08:30 ~ 17:40")
    return out


def fill_hint(intent: dict[str, Any]) -> str:
    miss, used = missing(intent), defaults_used(intent)
    lines = []
    if miss:
        ex = (["\"장소 그린코어\""] if "출장지" in miss else []) + (["\"사유 시료 전달\""] if any("사유" in m for m in miss) else [])
        lines.append(f"비어 있는 칸: {', '.join(miss)}. 이어서 {' 또는 '.join(ex)}처럼 보내 주시면 채웁니다. "
                     "비운 채로 승인해도 되지만 그룹웨어가 필수 칸이라고 막을 수 있습니다.")
    if used:
        lines.append("기본값으로 넣은 것: " + " / ".join(used) + (". 다르면 \"직출\", \"직퇴\", \"직출 직퇴\"처럼 보내 주세요." if any("직출" in u for u in used) else ""))
    return "\n".join(lines)


def _title(intent: dict[str, Any]) -> str:
    days = _md(intent["start"]) + (f"~{_md(intent['end'])}" if intent.get("end") and intent["end"] != intent["start"] else "")
    return f"{days} {intent.get('label', '')}" + (f" {intent['place']}" if intent.get("place") else "") + \
        (" (" + "·".join(x for x in ("직출" if intent.get("direct_out") else "", "직퇴" if intent.get("direct_in") else "") if x) + ")" if intent.get("direct_out") or intent.get("direct_in") else "")


def _key(intent: dict[str, Any]) -> str:
    raw = "|".join(str(intent.get(k) or "") for k in ("kind", "start", "end", "start_time", "end_time", "place", "reason", "direct_out", "direct_in"))
    return f"{intent.get('kind')}-{intent.get('start')}-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]


def request(intent: dict[str, Any], via: str = "hub") -> dict[str, Any]:
    if intent.get("action") not in ("leave", "trip"):
        return {"ok": False, "error": intent.get("message") or "근태 내용을 알아듣지 못했습니다"}
    prep = _sib("prep_work")
    place, cands, matched = _find_place(str(intent.get("place") or "")) if intent.get("action") == "trip" else (None, [], "")
    title = _title(intent)
    source = {"intent": intent, "place": place, "candidates": cands[:3], "matched": matched, "via": via}
    item = prep.create(KIND, _key(intent), title, source, due=intent["start"])
    if item is None:
        return {"ok": False, "error": "같은 근태 상신 요청이 이미 승인 대기에 있습니다"}
    (prep.item_dir(item) / DOC_NAME).write_text(summary_md(intent, place, cands), encoding="utf-8")
    item = prep.ready(item["id"], "승인하면 상신합니다")
    prep.flush_notifications()
    return {"ok": True, "item": item, "place": place}


def _latest_open(now: datetime | None = None) -> dict[str, Any] | None:
    now = now or datetime.now()

    def fresh(i: dict[str, Any]) -> bool:
        try:
            return now - datetime.fromisoformat(str(i.get("ready_at") or i.get("created_at") or "")[:19]) < timedelta(hours=FRESH_HOURS)
        except ValueError:
            return False
    items = [i for i in _sib("prep_work").load() if i.get("kind") == KIND and i.get("status") == "review" and fresh(i)]
    return max(items, key=lambda i: str(i.get("ready_at") or i.get("created_at") or ""), default=None)


def fill_reply(text: str, via: str = "hub", now: datetime | None = None) -> str | None:
    """"사유 시료 전달" / "장소 그린코어" / "직퇴" 같은 짧은 말을 가장 최근(12시간 안) 근태 상신 승인 대기 신청서에 채운다. 해당 없으면 None."""
    m, d = FILL_RE.match(text or ""), DIRECT_RE.match(text or "")
    if not m and not d:
        return None
    item = _latest_open(now)
    if not item:
        return None
    source = _source(item)
    intent = dict(source.get("intent") or {})
    trip = intent.get("action") == "trip"
    place_changed = False
    if m:
        field, value = re.sub(r"\s+", "", m.group("field")), m.group("value").strip()
        if field in ("장소", "출장지"):
            if not trip:
                return None
            intent["place"] = value[:60]
            place, cands, matched = _find_place(value)
            source.update(place=place, candidates=cands[:3], matched=matched)
            place_changed = True
        else:
            intent["reason"] = value[:120]
    else:
        if not trip:
            return None
        what = re.sub(r"\s+", "", d.group("what"))
        none = bool(re.search(r"(없음|안함|아님)", what))
        intent.update(direct_out=not none and "직출" in what, direct_in=not none and "직퇴" in what, direct_said=True)
    source["intent"] = intent
    _write_source(item, source)
    prep = _sib("prep_work")
    (prep.item_dir(item) / DOC_NAME).write_text(summary_md(intent, source.get("place"), source.get("candidates") or []), encoding="utf-8")
    prep._update(item["id"], lambda i: i.update(title=_title(intent)[:200]))
    item = prep.ready(item["id"], "빈 칸을 채웠습니다")
    prep.flush_notifications()
    place = source.get("place") or {}
    hint = fill_hint(intent)
    return (f"신청서를 고쳤습니다: {item['title']}"
            + (f"\n출장지 주소: {place.get('label', '')}" if place_changed and place else ("\n출장지 주소를 찾지 못했습니다. 도로명 주소로 다시 보내 주세요." if place_changed else ""))
            + ("" if missing(intent) else "\n빈 칸 없음. 승인하면 상신합니다.") + (f"\n{hint}" if hint else ""))


def ready_message(item: dict[str, Any]) -> str:
    link = portal_link()
    hint = fill_hint((_source(item).get("intent") or {}))
    return (f"{item['title']}\n승인하면 그룹웨어에 바로 상신합니다. 킴스 허브 승인 대기에서 내용을 보고 승인해 주세요."
            + (f"\n{hint}" if hint else "") + (f"\n{link}" if link else ""))


def redo(item: dict[str, Any], comment: str) -> dict[str, Any]:
    """다시 준비에 남긴 말 = 새 출장지·주소. 주소를 다시 찾아 승인 대기로 돌려놓는다(Claude 일 아님)."""
    prep = _sib("prep_work")
    source = _source(item)
    intent = source.get("intent") or {}
    text = str(comment or "").strip()
    if intent.get("action") == "trip" and text:
        place, cands, matched = _find_place(text)
        source.update(place=place, candidates=cands[:3], matched=matched, address_query=text)
        if place and not intent.get("place"):
            intent["place"] = text[:60]
        source["intent"] = intent
        _write_source(item, source)
    (prep.item_dir(item) / DOC_NAME).write_text(summary_md(intent, source.get("place"), source.get("candidates") or []), encoding="utf-8")
    item = prep.ready(item["id"], "주소를 다시 찾았습니다" if text else "다시 준비했습니다")
    prep.flush_notifications()
    return item


def on_approved(item: dict[str, Any], via: str = "hub") -> dict[str, Any]:
    source = _source(item)
    intent = dict(source.get("intent") or {})
    if not intent:
        return {"ok": False, "error": "신청 내용이 없습니다"}
    cmd = _sib("hub_routes").queue_command(intent | {"submit": True, "prep_id": item["id"]})
    run_at = str(cmd.get("run_at") or "")
    later = run_at and datetime.fromisoformat(run_at) > datetime.now()
    when = f"{run_at[5:16].replace('T', ' ')}에" if later else "지금"
    return {"ok": True, "command_id": cmd.get("id"), "note": f"{when} 메일 확장이 채우고 확인한 뒤 상신합니다"}


def on_command_done(command: dict[str, Any], status: str, note: str, submit: dict[str, Any] | None) -> None:
    intent = command.get("intent") or {}
    prep_id = str(intent.get("prep_id") or "")
    if not prep_id:
        return
    prep = _sib("prep_work")
    item = prep.get(prep_id)
    if not item:
        return
    done = status == "filled" and bool((submit or {}).get("submitted"))
    sub = submit or {}
    if not done and (sub.get("login") or sub.get("clicked") is False):
        login = bool(sub.get("login"))
        why = str(sub.get("error") or note or "알 수 없는 이유")[:160]
        back = ("그룹웨어 로그인이 풀려 있어 상신하지 못했습니다. PC 크롬에서 로그인한 뒤 다시 승인해 주세요." if login
                else f"상신 버튼을 누르기 전에 멈췄습니다: {why}. 고칠 게 있으면 '다시 준비'에 적고, 아니면 다시 승인해 주세요.")

        def back_to_review(i: dict[str, Any]) -> None:
            i.update(status="review", note=back[:300])
            i.setdefault("history", []).append({"at": datetime.now().isoformat(timespec="seconds"), "status": "review", "by": "extension",
                                                "error": "login" if login else why})
        prep._update(prep_id, back_to_review)
        prep.notify("상신 못 함 · 그룹웨어 로그인 필요" if login else "상신 못 함 · 다시 승인할 수 있음",
                    f"{item['title']}\n" + back + ("" if login else "\n열려 있는 그룹웨어 작성 창은 닫아 주세요."))
        return
    text = ("상신했습니다" if done else "상신하지 못했습니다: " + (str((submit or {}).get("error") or note) or "알 수 없는 오류"))[:200]
    follow = ""
    if done and intent.get("action") == "trip":
        try:
            follow = after_submit(item)
        except Exception as exc:
            follow = f"방문 일정·캡처 못 함 ({type(exc).__name__})"
    prep._update(prep_id, lambda i: i.update(note=(text + (f" · {follow}" if follow else ""))[:300], submitted=done, submitted_at=datetime.now().isoformat(timespec="seconds")))
    prep.notify(f"{'상신 완료' if done else '상신 실패'} · 근태", f"{item['title']}\n{text}" + (f"\n{follow}" if follow else "")
                + ("" if done else "\n그룹웨어 창이 열려 있으면 내용을 보고 직접 상신하거나 닫아 주세요."))


def after_submit(item: dict[str, Any]) -> str:
    """출장 상신 뒤: 그날 방문 일정(출발 알림) + 고른 주소로 확정 + 경로 캡처(회사·집 주소가 있으면)."""
    source = _source(item)
    intent, place = source.get("intent") or {}, source.get("place")
    out = []
    if intent.get("place"):
        try:
            start, end = intent.get("start_time") or "08:30", intent.get("end_time") or "17:40"
            minutes = max(30, (int(end[:2]) * 60 + int(end[3:5])) - (int(start[:2]) * 60 + int(start[3:5])))
            address = (place or {}).get("label", "")
            text = f"일정: {_md(intent['start'])} {start} {intent['place']} 출장" + (f", {address}" if address else "") + f" ({minutes}분)"
            res = _sib("hub_chat").visit_api("add", text=text)
            v = res.get("item") or {}
            if res.get("ok") and v and not v.get("confirmed") and place:
                _sib("hub_chat").visit_api("pick", id=v.get("id", ""), rev=v.get("rev", 1), index=0)
            out.append("방문 일정·출발 알림 넣음" if res.get("ok") else f"방문 일정 못 넣음: {res.get('error', '')}"[:80])
        except Exception as exc:
            out.append(f"방문 일정 못 넣음 ({type(exc).__name__})")
        tr = _sib("trip_route")
        s = tr.settings()
        need_home = intent.get("direct_out") or intent.get("direct_in")
        if not s.get("origin") and not (intent.get("direct_out") and intent.get("direct_in")):
            out.append("회사 주소가 없어 경로 캡처는 건너뜀")
        elif need_home and not s.get("home"):
            out.append("집 주소가 없어 경로 캡처는 건너뜀")
        else:
            pts = tr.plan_points(intent["place"], s.get("origin", ""), s.get("home", ""), bool(intent.get("direct_out")), bool(intent.get("direct_in")))
            confirmed = [place if p["role"] == "stop" and place else None for p in pts]
            res = tr.make(f"req-{item['id']}", intent["place"], "", "", intent["start"], bool(intent.get("direct_out")), bool(intent.get("direct_in")),
                          confirmed=confirmed if any(confirmed) else None)
            trip = res.get("trip") or {}
            out.append(f"경로 캡처 {trip.get('km_total')} km" + (f", 유류비 {trip['cost']:,}원" if trip.get("cost") is not None else "") if res.get("ok")
                       else f"경로 캡처 못 함: {res.get('error', '')}"[:80])
    return " · ".join(out)
