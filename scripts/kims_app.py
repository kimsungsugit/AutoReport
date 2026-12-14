"""킴스 허브 화면: PC 허브(/hub)와 폰·웹 포털(/)이 같은 이 화면을 쓴다.

- render_app_html(mode): mode="pc" 면 허브 API, "cloud" 면 포털 API 를 부른다. CSS 는 design_system.APP_CSS 하나에서 온다.
- 스크롤 없이 한 화면에 요약을 보이고, 자세한 내용은 눌러서 들어가 본다. 긴 목록은 화면 높이에 맞춰 쪽으로 나눈다.
- scripts/build_portal_assets.py 가 render_app_html("cloud") 를 cloudflare/portal/src/app.js 로 내보낸다.
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

APP_NAME = "킴스 허브"

LOGO_SVG = (
    '<svg class="hub-logo" viewBox="0 0 256 256" aria-hidden="true"><rect class="hub-logo-bg" x="8" y="8" width="240" height="240" rx="56"/><rect class="hub-logo-dot" x="150" y="40" width="66" height="66" rx="20"/><path class="hub-logo-k" d="M83.5 189H105.5V158.1L119.9 139.6L148.4 189H172.5L133 122.3L166.6 79H142.3L105.9 126.8H105.5V79H83.5Z"/></svg>'
)

NAV = [
    ("home", "홈", '<path d="M3.5 10.5 12 4l8.5 6.5"/><path d="M5.5 9v10.5h13V9"/><path d="M10 19.5v-5h4v5"/>'),
    ("calendar", "캘린더", '<rect x="3.5" y="5" width="17" height="15" rx="2.5"/><path d="M3.5 9.5h17M8 3v4M16 3v4"/><path d="M8 13.5h2M12 13.5h2M8 16.5h2"/>'),
    ("gantt", "간트", '<path d="M4 4v16h16"/><path d="M7.5 8h6M10 12h7.5M8.5 16h5"/>'),
    ("mail", "메일", '<rect x="3.5" y="5.5" width="17" height="13" rx="2.5"/><path d="m4.5 7 7.5 6 7.5-6"/>'),
    ("files", "파일", '<path d="M6 3.5h8l4.5 4.5v12.5H6z"/><path d="M13.5 3.5V8.5h5"/><path d="M9 13h6M9 16.5h6"/>'),
    ("dev", "개발", '<path d="m8.5 8-4 4 4 4M15.5 8l4 4-4 4M13.5 5.5l-3 13"/>'),
    ("chat", "챗", '<path d="M4 5.5h16v10H11l-4.5 3.5v-3.5H4z"/><path d="M8 10.5h8"/>'),
]


def _nav_html() -> str:
    items = []
    for key, label, path in NAV:
        items.append(f'<a class="kh-nav-item" href="#{key}" data-nav="{key}"><span class="kh-nav-icon">'
                     f'<svg viewBox="0 0 24 24" aria-hidden="true">{path}</svg><i class="kh-nav-badge" data-badge="{key}" hidden></i></span>'
                     f'<span class="kh-nav-label">{label}</span></a>')
    return "\n    ".join(items)


def render_app_html(mode: str = "pc") -> str:
    from design_system import APP_CSS, THEME_BUTTON, hub_head

    mode = "pc" if mode == "pc" else "cloud"
    head = hub_head(APP_NAME, APP_CSS)
    if mode == "cloud":
        head = head.replace('<link rel="icon" type="image/svg+xml" href="/hub/icon.svg">', '<link rel="icon" type="image/svg+xml" href="/icon.svg">')
    body = (APP_BODY.replace("<!--LOGO-->", LOGO_SVG).replace("<!--NAV-->", _nav_html())
            .replace("<!--THEME_BUTTON-->", THEME_BUTTON).replace("__KH_MODE__", mode))
    return head + body


APP_BODY = r"""
<body class="hub-body kh" data-mode="__KH_MODE__">
<div class="kh-app">
  <header class="kh-top">
    <a class="kh-brand" href="#home" aria-label="킴스 허브 홈"><!--LOGO-->
      <span class="kh-brand-text"><span class="kh-title">킴스 허브</span><span class="kh-sub" id="khSub">불러오는 중</span></span>
    </a>
    <div class="kh-lamps kh-lamps--top" id="khLampsTop" aria-label="오늘 상태"></div>
    <div class="kh-top-actions">
      <button class="kh-icon-btn" id="khReload" type="button" title="새로 불러오기" aria-label="새로 불러오기">
        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M13.5 8a5.5 5.5 0 1 1-1.7-4"/><path d="M12.4 1.6v2.8H9.6"/></svg></button>
      <button class="kh-icon-btn kh-pc-only" id="khPhone" type="button" title="폰에서 열 링크를 텔레그램으로 보내기" aria-label="폰으로 링크 보내기">
        <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="4.5" y="1.5" width="7" height="13" rx="1.8"/><path d="M7 12h2"/></svg></button>
      <a class="kh-icon-btn kh-pc-only" href="/hub/classic" title="기존 허브 화면 (간트에서 날짜 끌어 바꾸기, 근태 신청 등)" aria-label="기존 허브 화면">
        <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2" y="2.5" width="12" height="11" rx="2"/><path d="M2 6h12M6 6v7.5"/></svg></a>
      <!--THEME_BUTTON-->
    </div>
  </header>
  <nav class="kh-nav" aria-label="화면">
    <!--NAV-->
  </nav>
  <main class="kh-main">
    <section class="kh-view" data-view="home" aria-label="홈">
      <div class="kh-lamps kh-lamps--home" id="khLampsHome"></div>
      <div class="kh-home" id="khHome"></div>
    </section>

    <section class="kh-view" data-view="tasks" aria-labelledby="tTitle">
      <div class="kh-vhead"><a class="kh-back" href="#home" aria-label="홈으로"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3 5 8l5 5"/></svg></a>
        <h2 class="kh-vtitle" id="tTitle">할 일</h2><div class="kh-seg" id="tSeg"></div><a class="kh-btn kh-btn--sm" href="#projects">프로젝트별</a><div class="kh-pager" id="tPager"></div></div>
      <ul class="kh-list" id="tList" data-empty="해당하는 작업이 없습니다"></ul>
    </section>

    <section class="kh-view" data-view="approvals" aria-labelledby="aTitle">
      <div class="kh-vhead"><a class="kh-back" href="#home" aria-label="홈으로"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3 5 8l5 5"/></svg></a>
        <h2 class="kh-vtitle" id="aTitle">승인 대기</h2><div class="kh-seg" id="aSeg"></div><span class="kh-vnote" id="aNote"></span>
        <button class="kh-btn kh-btn--sm kh-pc-only" id="aScan" type="button" title="메일·Jira·캘린더에서 미리 준비할 일을 지금 찾습니다">지금 찾기</button><div class="kh-pager" id="aPager"></div></div>
      <ul class="kh-list kh-list--tall" id="aList" data-empty="승인할 것이 없습니다"></ul>
    </section>

    <section class="kh-view" data-view="leave" aria-labelledby="lTitle">
      <div class="kh-vhead"><a class="kh-back" href="#home" aria-label="홈으로"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3 5 8l5 5"/></svg></a>
        <h2 class="kh-vtitle" id="lTitle">근태</h2>
        <div class="kh-stepper kh-pc-only"><button class="kh-icon-btn kh-icon-btn--sm" type="button" data-l-year="-1" aria-label="지난해"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3 5 8l5 5"/></svg></button>
          <button class="kh-icon-btn kh-icon-btn--sm" type="button" data-l-year="1" aria-label="다음 해"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m6 3 5 5-5 5"/></svg></button></div>
        <div class="kh-seg" id="lSeg"></div><div class="kh-pager" id="lPager"></div></div>
      <div class="kh-leave">
        <div class="kh-stats" id="lStats"></div>
        <div class="kh-months" id="lMonths" aria-label="달마다 쓴 연차와 출장"></div>
        <ul class="kh-list" id="lList" data-empty="해당하는 근태가 없습니다"></ul>
      </div>
    </section>

    <section class="kh-view" data-view="projects" aria-labelledby="pTitle">
      <div class="kh-vhead"><a class="kh-back" href="#home" aria-label="홈으로"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3 5 8l5 5"/></svg></a>
        <h2 class="kh-vtitle" id="pTitle">프로젝트</h2><span class="kh-vnote" id="pNote"></span><div class="kh-pager" id="pPager"></div></div>
      <div class="kh-cards" id="pCards"></div>
    </section>

    <section class="kh-view" data-view="calendar" aria-labelledby="cTitle">
      <div class="kh-vhead">
        <h2 class="kh-vtitle" id="cTitle">캘린더</h2>
        <div class="kh-stepper"><button class="kh-icon-btn kh-icon-btn--sm" type="button" data-cal-step="-1" aria-label="이전"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3 5 8l5 5"/></svg></button>
          <button class="kh-btn kh-btn--sm" type="button" data-cal-today>오늘</button>
          <button class="kh-icon-btn kh-icon-btn--sm" type="button" data-cal-step="1" aria-label="다음"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m6 3 5 5-5 5"/></svg></button></div>
        <div class="kh-seg" id="cMode"></div>
        <div class="kh-filters" id="cFilters"></div>
        <div class="kh-pager" id="cPager"></div>
      </div>
      <div class="kh-cal" id="cBody"></div>
    </section>

    <section class="kh-view" data-view="gantt" aria-labelledby="gTitle">
      <div class="kh-vhead">
        <h2 class="kh-vtitle" id="gTitle">간트</h2>
        <div class="kh-stepper"><button class="kh-icon-btn kh-icon-btn--sm" type="button" data-g-step="-1" aria-label="앞으로"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3 5 8l5 5"/></svg></button>
          <button class="kh-btn kh-btn--sm" type="button" data-g-today>오늘</button>
          <button class="kh-icon-btn kh-icon-btn--sm" type="button" data-g-step="1" aria-label="뒤로"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m6 3 5 5-5 5"/></svg></button></div>
        <div class="kh-seg" id="gSpan"></div>
        <div class="kh-seg" id="gOnly"></div>
        <div class="kh-legend" aria-hidden="true"><span><i class="kh-dot kh-dot--red"></i>지연</span><span><i class="kh-dot kh-dot--beam"></i>진행</span><span><i class="kh-dot kh-dot--soft"></i>예정</span><span><i class="kh-dot kh-dot--green"></i>완료</span></div>
        <div class="kh-pager" id="gPager"></div>
      </div>
      <div class="kh-gantt" id="gBody"></div>
    </section>

    <section class="kh-view" data-view="mail" aria-labelledby="mTitle">
      <div class="kh-vhead">
        <h2 class="kh-vtitle" id="mTitle">메일</h2>
        <div class="kh-seg" id="mSeg"></div>
        <input class="kh-search" id="mSearch" type="search" placeholder="제목·보낸 사람 찾기" aria-label="메일 찾기">
        <div class="kh-pager" id="mPager"></div>
      </div>
      <div class="kh-split">
        <ul class="kh-list kh-list--two" id="mList" data-empty="메일 확장이 그룹웨어 메일함 목록을 보내면 여기에 보입니다"></ul>
        <article class="kh-reader" id="mReader" aria-live="polite"><p class="kh-empty">메일을 고르면 여기에 미리보기가 보입니다</p></article>
      </div>
    </section>

    <section class="kh-view" data-view="files" aria-labelledby="fTitle">
      <div class="kh-vhead">
        <h2 class="kh-vtitle" id="fTitle">내 파일</h2>
        <div class="kh-seg" id="fSeg"></div>
        <input class="kh-search" id="fSearch" type="search" placeholder="파일 이름 찾기" aria-label="파일 찾기">
        <div class="kh-pager" id="fPager"></div>
      </div>
      <ul class="kh-list kh-list--two" id="fList" data-empty="파일이 없습니다"></ul>
    </section>

    <section class="kh-view" data-view="dev" aria-labelledby="dTitle">
      <div class="kh-vhead">
        <h2 class="kh-vtitle" id="dTitle">개발</h2>
        <span class="kh-vnote">요구사항 → 계획서(승인하면 Jira·회의) → 설계 → 코드 → 매뉴얼 → 발표 HTML, 단계마다 준비함에서 승인</span>
        <a class="kh-btn kh-btn--sm" href="#projects">프로젝트 활동</a>
        <button class="kh-btn kh-btn--sm kh-btn--primary" id="dNew" type="button">새 개발</button>
        <div class="kh-pager" id="dPager"></div>
      </div>
      <div class="kh-devs" id="dList"></div>
    </section>

    <section class="kh-view" data-view="chat" aria-labelledby="chTitle">
      <div class="kh-vhead"><h2 class="kh-vtitle" id="chTitle">챗</h2><span class="kh-vnote" id="chNote"></span></div>
      <div class="kh-chat">
        <ol class="kh-chat-log" id="chLog" aria-live="polite"></ol>
        <div class="kh-chat-tips" id="chTips"></div>
        <form class="kh-chat-form" id="chForm" autocomplete="off">
          <input class="kh-input" id="chInput" maxlength="2000" placeholder="예: 내일 오후 2시 그린코어 회의 (90분)" aria-label="킴스 허브에 말하기">
          <button class="kh-btn kh-btn--primary" type="submit">보내기</button>
        </form>
      </div>
    </section>
  </main>
</div>

<div class="kh-sheet" id="khSheet" hidden>
  <div class="kh-sheet-scrim" data-close></div>
  <article class="kh-sheet-panel" role="dialog" aria-modal="true" aria-labelledby="khSheetTitle">
    <header class="kh-sheet-head"><div class="kh-sheet-kicker" id="khSheetKicker"></div><h2 class="kh-sheet-title" id="khSheetTitle"></h2>
      <button class="kh-icon-btn kh-icon-btn--sm kh-sheet-x" type="button" data-close aria-label="닫기"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 4 8 8M12 4l-8 8"/></svg></button></header>
    <div class="kh-sheet-body" id="khSheetBody"></div>
  </article>
</div>
<div class="kh-toast" id="khToast" role="status" aria-live="polite"></div>

<script>
(function () {
  'use strict';
  var MODE = document.body.getAttribute('data-mode') === 'pc' ? 'pc' : 'cloud';
  var VIEWS = ['home', 'tasks', 'approvals', 'projects', 'leave', 'calendar', 'gantt', 'mail', 'files', 'dev', 'chat'];
  var NAV_OF = { tasks: 'home', approvals: 'home', projects: 'dev', leave: 'home' };
  var DOW = ['일', '월', '화', '수', '목', '금', '토'];
  var S = {
    data: null, view: 'home', err: '',
    tasks: { seg: 'late', page: 0 }, appr: { page: 0, seg: '' }, proj: { page: 0 }, leave: { seg: 'leave', page: 0, month: 0, year: 0, data: null }, dev: { page: 0 },
    cal: { mode: 'month', cursor: null, f: { task: true, meet: true, leave: true }, page: 0 },
    gantt: { span: 42, start: null, only: 'open', open: {}, page: 0 },
    mail: { seg: 'all', q: '', page: 0, sel: '' },
    files: { seg: 'all', q: '', page: 0 },
    chat: { history: [], busy: false, loaded: false, waiting: {} }
  };
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function iso(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function parseDay(s) { var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || ''); return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null; }
  function dayOf(d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()); }
  function addDays(d, n) { return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n); }
  function diff(a, b) { return Math.round((Date.UTC(b.getFullYear(), b.getMonth(), b.getDate()) - Date.UTC(a.getFullYear(), a.getMonth(), a.getDate())) / 86400000); }
  function today() { return dayOf(new Date()); }
  function md(d) { d = typeof d === 'string' ? (parseDay(d) || new Date(d)) : d; return d && !isNaN(d) ? (d.getMonth() + 1) + '/' + d.getDate() : ''; }
  function mdw(d) { return md(d) + ' (' + DOW[d.getDay()] + ')'; }
  function hm(s) { var d = new Date(s); return isNaN(d) ? '' : pad(d.getHours()) + ':' + pad(d.getMinutes()); }
  function ago(s) {
    var t = Date.parse(s); if (isNaN(t)) return '';
    var m = Math.round((Date.now() - t) / 60000);
    return m < 1 ? '방금' : m < 60 ? m + '분 전' : m < 1440 ? Math.round(m / 60) + '시간 전' : md(new Date(t));
  }
  function whenLabel(s) {
    if (!s) return ''; var d = s.length > 10 ? new Date(s) : parseDay(s); if (!d || isNaN(d)) return '';
    var n = diff(today(), dayOf(d));
    if (n === 0) return s.length > 10 ? hm(s) : '오늘';
    if (n === -1) return '어제';
    return md(d);
  }
  function dleft(end) {
    var e = parseDay(end); if (!e) return '';
    var n = diff(today(), e);
    return n < 0 ? (-n) + '일 지남' : n === 0 ? '오늘 마감' : 'D-' + n;
  }
  function toast(msg) { var t = $('khToast'); t.textContent = msg; t.classList.add('is-on'); clearTimeout(toast.t); toast.t = setTimeout(function () { t.classList.remove('is-on'); }, 2600); }
  function staleToken() {
    var last = 0;
    try { last = +sessionStorage.getItem('khTokenReload') || 0; } catch (e) {}
    if (Date.now() - last < 60000) return;
    try { sessionStorage.setItem('khTokenReload', String(Date.now())); } catch (e) {}
    location.reload();
  }
  function api(url, body) {
    var opt = { cache: 'no-store', credentials: 'same-origin', headers: {} };
    if (MODE === 'pc' && window.__PROXY_TOKEN__) opt.headers['X-Proxy-Token'] = window.__PROXY_TOKEN__;
    if (body !== undefined) { opt.method = 'POST'; opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    return fetch(url, opt).then(function (r) {
      if (r.status === 401) { var e = new Error('login'); e.login = true; throw e; }
      if (r.status === 403 && MODE === 'pc') staleToken();
      return r.json();
    });
  }

  /* ---------- 데이터 ---------- */
  function D() { return S.data || { tasks: [], events: [], mails: [], files: [], approvals: [], prep: [], dashboard: { kpis: {} }, questions: [] }; }
  function prepReview() { return (D().prep || []).filter(function (p) { return p.status === 'review' && !p.pending_action; }); }
  function pendingCount() { return D().approvals.length + prepReview().length; }
  function openTasks() { return D().tasks.filter(function (t) { return t.type === 'task' && t.status !== 'done'; }); }
  function tone(t) {
    if (t.status === 'done') return 'green';
    var e = parseDay(t.end), td = today();
    if (e && e < td) return 'red';
    var s = parseDay(t.start);
    if (e && diff(td, e) <= 3) return 'amber';
    return s && s > td ? 'soft' : 'beam';
  }
  function taskBuckets() {
    var td = today(), wk = addDays(td, 7), out = { late: [], today: [], week: [], all: [] };
    openTasks().sort(function (a, b) { return (a.end || '9') < (b.end || '9') ? -1 : 1; }).forEach(function (t) {
      var e = parseDay(t.end); out.all.push(t);
      if (!e) return;
      if (e < td) out.late.push(t); else if (+e === +td) out.today.push(t); else if (e <= wk) out.week.push(t);
    });
    return out;
  }
  var KIND = { meeting: ['회의', 'violet'], visit: ['방문', 'violet'], appt: ['약속', 'violet'], leave: ['근태', 'amber'], trip: ['출장', 'amber'] };
  function evSpan(e) {
    if (e.all_day) { var s = parseDay(e.start); return { s: s, e: parseDay(e.end) || s }; }
    var a = new Date(e.start), b = e.end ? new Date(e.end) : a;
    return { s: dayOf(a), e: dayOf(b) };
  }
  function dayItems(from, to) {
    var map = {}, f = S.cal.f;
    function put(k, it) { (map[k] = map[k] || []).push(it); }
    if (f.meet || f.leave) D().events.forEach(function (e) {
      var k = KIND[e.kind] || ['일정', 'violet'];
      var isLeave = e.kind === 'leave' || e.kind === 'trip';
      if ((isLeave && !f.leave) || (!isLeave && !f.meet)) return;
      var sp = evSpan(e); if (!sp.s) return;
      for (var d = sp.s < from ? from : sp.s; d <= sp.e && d <= to; d = addDays(d, 1)) {
        put(iso(d), { type: 'event', tone: k[1], label: k[0], title: e.title, time: e.all_day ? '' : hm(e.start), ref: e });
      }
    });
    if (f.task) openTasks().forEach(function (t) {
      var e = parseDay(t.end); if (!e || e < from || e > to) return;
      put(iso(e), { type: 'task', tone: tone(t) === 'red' ? 'red' : 'beam', label: '마감', title: t.key + ' ' + t.summary, time: '', ref: t });
    });
    Object.keys(map).forEach(function (k) { map[k].sort(function (a, b) { return (a.time || '00') < (b.time || '00') ? -1 : 1; }); });
    return map;
  }

  /* ---------- 공통: 화면 높이에 맞춰 줄이기·쪽 나누기 ---------- */
  function fit(list, foot, total) {
    if (!list) return;
    var rows = list.children, h = list.clientHeight, hidden = 0;
    for (var i = 0; i < rows.length; i++) rows[i].hidden = false;
    for (i = 0; i < rows.length; i++) {
      if (rows[i].offsetTop + rows[i].offsetHeight > h + 1) { for (var j = i; j < rows.length; j++) { rows[j].hidden = true; hidden++; } break; }
    }
    var more = hidden + Math.max(0, (total || 0) - rows.length);
    if (foot) foot.textContent = more > 0 ? '외 ' + more + '건' : '';
    return more;
  }
  function perPage(list) {
    var rh = parseFloat(getComputedStyle(list).getPropertyValue('--kh-row')) || 52;
    return Math.max(1, Math.floor((list.clientHeight + 1) / rh));
  }
  function paginate(list, pager, items, st, rowFn) {
    var per = perPage(list), pages = Math.max(1, Math.ceil(items.length / per));
    st.page = Math.min(Math.max(0, st.page), pages - 1);
    var slice = items.slice(st.page * per, st.page * per + per);
    list.innerHTML = slice.length ? slice.map(rowFn).join('') : '<li class="kh-empty">' + esc(list.getAttribute('data-empty') || '없습니다') + '</li>';
    pagerHtml(pager, st.page, pages, items.length);
    return slice;
  }
  function pagerHtml(pager, page, pages, count) {
    if (!pager) return;
    pager.innerHTML = (count ? '<span class="kh-count">' + count + '건</span>' : '') + (pages > 1 ?
      '<button class="kh-icon-btn kh-icon-btn--sm" type="button" data-pg="-1" aria-label="이전 쪽"' + (page ? '' : ' disabled') + '><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3 5 8l5 5"/></svg></button>' +
      '<span class="kh-pg">' + (page + 1) + ' / ' + pages + '</span>' +
      '<button class="kh-icon-btn kh-icon-btn--sm" type="button" data-pg="1" aria-label="다음 쪽"' + (page < pages - 1 ? '' : ' disabled') + '><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m6 3 5 5-5 5"/></svg></button>' : '');
  }
  function stOf(view) { return { tasks: S.tasks, approvals: S.appr, projects: S.proj, leave: S.leave, dev: S.dev, calendar: S.cal, gantt: S.gantt, mail: S.mail, files: S.files }[view]; }
  function seg(el, options, value, attr) {
    el.innerHTML = options.map(function (o) {
      return '<button type="button" ' + attr + '="' + esc(o[0]) + '" aria-pressed="' + (o[0] === value) + '">' + esc(o[1]) + (o[2] != null ? '<b>' + o[2] + '</b>' : '') + '</button>';
    }).join('');
  }

  /* ---------- 상단 경고등 ---------- */
  function lamps() {
    var k = D().dashboard.kpis || {};
    var defs = [['overdue', '지연', 'red', '#tasks'], ['due_today', '오늘 마감', 'amber', '#tasks'], ['in_progress', '진행', 'beam', '#gantt'],
      ['pending', '승인', 'violet', '#approvals'], ['unread', '안 읽음', 'green', '#mail']];
    var html = defs.map(function (d) {
      var n = d[0] === 'pending' ? pendingCount() : (k[d[0]] || 0);
      return '<a class="kh-lamp' + (n ? ' kh-lamp--' + d[2] : '') + '" href="' + d[3] + '"><i class="kh-lamp-dot"></i><span>' + d[1] + '</span><b>' + n + '</b></a>';
    }).join('');
    $('khLampsTop').innerHTML = html; $('khLampsHome').innerHTML = html;
    badge('mail', k.unread || 0); badge('home', pendingCount());
  }
  function badge(key, n) { var b = document.querySelector('[data-badge="' + key + '"]'); if (!b) return; b.hidden = !n; b.textContent = n > 99 ? '99+' : n; }

  /* ---------- 홈 ---------- */
  function tile(href, label, num, unit, tone, rows, extra) {
    return '<a class="kh-tile' + (tone ? ' kh-tile--' + tone : '') + '" href="' + href + '">' +
      '<span class="kh-tile-head"><span class="kh-tile-label">' + label + '</span><span class="kh-tile-go" aria-hidden="true"><svg viewBox="0 0 16 16"><path d="m6 3 5 5-5 5"/></svg></span></span>' +
      '<span class="kh-tile-num">' + num + (unit ? '<small>' + unit + '</small>' : '') + '</span>' +
      '<ul class="kh-tile-list">' + rows.join('') + '</ul>' + (extra || '') + '<span class="kh-tile-foot"></span></a>';
  }
  function trow(dot, text, meta) {
    return '<li class="kh-tile-row">' + (dot ? '<i class="kh-dot kh-dot--' + dot + '"></i>' : '') + '<span class="kh-txt">' + text + '</span>' + (meta ? '<span class="kh-meta">' + meta + '</span>' : '') + '</li>';
  }
  function renderHome() {
    var d = D(), b = taskBuckets(), td = today();
    var urgent = b.late.concat(b.today, b.week);
    var t1 = tile('#tasks', '할 일', b.late.length, '건 지연 · 오늘 ' + b.today.length + ' · 이번 주 ' + b.week.length, b.late.length ? 'red' : '',
      urgent.slice(0, 12).map(function (t) { return trow(tone(t), '<b>' + esc(t.key) + '</b> ' + esc(t.summary), esc(dleft(t.end))); }));
    var ap = d.approvals, pr = prepReview(), apRows = pr.map(function (p) { return trow(PREP_TONE[p.kind] || 'violet', '<b>' + esc(p.label) + '</b> ' + esc(p.title), p.due ? esc(md(p.due)) : ''); })
      .concat(ap.map(function (a) { return trow('violet', '<b>' + esc(a.key) + '</b> ' + esc(a.label || a.summary), a.end ? '→ ' + esc(md(a.end)) : ''); }));
    var preparing = (d.prep || []).filter(function (p) { return p.status === 'preparing'; }).length;
    var t2 = tile('#approvals', '승인 대기', ap.length + pr.length, '건' + (preparing ? ' · 준비 중 ' + preparing : ''), ap.length + pr.length ? 'violet' : '',
      apRows.length ? apRows.slice(0, 10) : ['<li class="kh-tile-row kh-tile-row--muted">승인할 것이 없습니다' + (preparing ? ' (Claude가 ' + preparing + '건 준비 중)' : '') + '</li>']);
    var map = dayItems(td, addDays(td, 13)), up = [];
    for (var i = 0; i < 14; i++) { var day = addDays(td, i); (map[iso(day)] || []).forEach(function (it) { if (it.type === 'event') up.push([day, it]); }); }
    var wk = up.filter(function (x) { return diff(td, x[0]) < 7; }).length;
    var t3 = tile('#calendar', '다가오는 일정', wk, '건 이번 7일', '',
      up.length ? up.slice(0, 10).map(function (x) { var n = diff(td, x[0]); return trow(x[1].tone, esc(x[1].title), esc(n === 0 ? '오늘' : n === 1 ? '내일' : mdw(x[0])) + (x[1].time ? ' ' + esc(x[1].time) : '')); })
        : ['<li class="kh-tile-row kh-tile-row--muted">2주 안에 잡힌 회의·방문·근태가 없습니다</li>']);
    var unread = d.mails.filter(function (m) { return !m.seen; });
    var t4 = tile('#mail', '메일', unread.length, '통 안 읽음', '',
      d.mails.slice(0, 10).map(function (m) { return trow(m.seen ? '' : 'green', (m.seen ? '' : '<b>') + esc(m.from) + (m.seen ? '' : '</b>') + ' <span class="kh-soft">' + esc(m.subject) + '</span>', esc(whenLabel(m.date))); }));
    var weekAgo = iso(addDays(td, -7));
    var recent = d.files.filter(function (f) { return (f.modified || '') >= weekAgo; });
    var t5 = tile('#files', '내 파일', recent.length, '개 이번 주 수정', '',
      d.files.slice(0, 10).map(function (f) { return trow('', extBadge(f, true) + esc(f.title), esc(whenLabel(f.modified))); }));
    var lv = d.leave || {}, lvItems = (lv.items || []).slice().sort(function (a, b) { return a.date < b.date ? -1 : 1; });
    var nextLv = lvItems.filter(function (x) { return x.date >= iso(td); }), pastLv = lvItems.filter(function (x) { return x.date < iso(td); }).reverse();
    var lvRows = nextLv.concat(pastLv).slice(0, 10).map(function (x) {
      return trow(x.kind === 'trip' ? 'violet' : x.date >= iso(td) ? 'amber' : '', esc(x.label) + (x.place ? ' <span class="kh-soft">' + esc(x.place) + '</span>' : ''), esc(mdw(parseDay(x.date))) + (x.date >= iso(td) ? ' 예정' : ''));
    });
    var meter = lv.total ? '<span class="kh-tile-meter"><span>' + fmtNum(lv.used) + ' / ' + fmtNum(lv.total) + '일 사용 · 출장 ' + (lv.trip_count || 0) + '회</span><span class="kh-meter"><i style="--v:' + Math.min(100, Math.round((lv.used || 0) * 100 / lv.total)) + '%"></i></span></span>' : '';
    var t6 = tile('#leave', '근태 ' + (lv.year || ''), fmtNum(lv.remaining), '일 연차 남음', '', lvRows.length ? lvRows : ['<li class="kh-tile-row kh-tile-row--muted">올해 근태 기록이 없습니다</li>'], meter);
    var projs = (d.dashboard || {}).projects || [];
    $('khHome').innerHTML = t1 + t2 + t3 + t4 + t5 + t6;
    var tiles = $('khHome').querySelectorAll('.kh-tile'), totals = [urgent.length, apRows.length, up.length, d.mails.length, d.files.length, lvItems.length];
    for (i = 0; i < tiles.length; i++) fit(tiles[i].querySelector('.kh-tile-list'), tiles[i].querySelector('.kh-tile-foot'), totals[i]);
  }
  function fmtNum(n) { n = +n || 0; return Math.round(n * 100) / 100; }

  /* ---------- 할 일 ---------- */
  function renderTasks() {
    var b = taskBuckets();
    seg($('tSeg'), [['late', '지연', b.late.length], ['today', '오늘', b.today.length], ['week', '이번 주', b.week.length], ['all', '전체 진행', b.all.length]], S.tasks.seg, 'data-tseg');
    paginate($('tList'), $('tPager'), b[S.tasks.seg] || [], S.tasks, function (t) {
      return '<li class="kh-row" data-task="' + esc(t.key) + '"><i class="kh-dot kh-dot--' + tone(t) + '"></i><span class="kh-row-main"><span class="kh-row-title"><b>' + esc(t.key) + '</b> ' + esc(t.summary) + '</span>' +
        '<span class="kh-row-sub">' + esc(t.epic || t.project || '') + '</span></span><span class="kh-row-side"><b>' + esc(md(t.end)) + '</b><span>' + esc(dleft(t.end)) + '</span></span></li>';
    });
  }
  function taskSheet(key) {
    var t = D().tasks.filter(function (x) { return x.key === key; })[0]; if (!t) return;
    var sp = parseDay(t.start), ep = parseDay(t.end);
    var rows = [['상태', '<span class="kh-chip kh-chip--' + tone(t) + '">' + esc(t.status_name || t.status) + '</span> ' + esc(dleft(t.end))],
      ['기간', esc(sp ? mdw(sp) : '-') + ' ~ ' + esc(ep ? mdw(ep) : '-') + (sp && ep ? ' <span class="kh-soft">' + (diff(sp, ep) + 1) + '일</span>' : '')],
      ['큰틀', esc(t.epic || '-')], ['프로젝트', esc(t.project || '-')]];
    if (t.note) rows.push(['진척', esc(t.note)]);
    sheet(t.type === 'epic' ? '큰틀 ' + t.key : t.key, t.summary, dl(rows) +
      '<div class="kh-actions">' + (t.url ? '<a class="kh-btn kh-btn--primary" href="' + esc(t.url) + '" target="_blank" rel="noopener">Jira에서 열기</a>' : '') +
      (MODE === 'pc' ? '<a class="kh-btn" href="/hub/classic">기존 화면에서 날짜 바꾸기</a>' : '') + '</div>');
  }
  function dl(rows) { return '<dl class="kh-dl">' + rows.map(function (r) { return '<dt>' + r[0] + '</dt><dd>' + r[1] + '</dd>'; }).join('') + '</dl>'; }

  /* ---------- 승인 ---------- */
  var PREP_TONE = { mail_reply: 'green', doc: 'beam', code: 'violet', dev_req: 'amber', dev_plan: 'amber', dev_design: 'beam', dev_manual: 'beam', dev_slides: 'beam', dev_change: 'red' };
  var PREP_STATUS = { preparing: ['준비 중', ''], review: ['승인 대기', 'violet'], approved: ['완료', 'green'], dismissed: ['필요 없음', ''], failed: ['실패', 'red'] };
  var PREP_ACT = { approve: '최종 완료 승인', redo: '다시 준비', dismiss: '필요 없음' };
  function renderApprovals() {
    var prep = D().prep || [], jira = D().approvals;
    if (!S.appr.seg) S.appr.seg = prepReview().length || !jira.length ? 'prep' : 'jira';
    seg($('aSeg'), [['prep', '준비함', prepReview().length], ['jira', 'Jira 변경', jira.length]], S.appr.seg, 'data-aseg');
    if (S.appr.seg === 'prep') {
      $('aNote').textContent = '미리 만든 회신·첨부·문서·코드 초안입니다. 보고 최종 완료 승인하면 텔레그램·폰으로 완료를 알립니다. 메일은 직접 보내세요.';
      paginate($('aList'), $('aPager'), prep, S.appr, prepRow);
      return;
    }
    $('aNote').textContent = MODE === 'pc' ? '승인하면 PC가 바로 Jira에 반영합니다' : '승인하면 PC가 다음 동기화(2분 안)에 Jira에 반영합니다';
    paginate($('aList'), $('aPager'), jira, S.appr, function (a) {
      var change = a.end ? (a.current_end ? '마감 ' + esc(md(a.current_end)) + ' → <b>' + esc(md(a.end)) + '</b>' : '기간 ' + esc(md(a.start)) + ' ~ <b>' + esc(md(a.end)) + '</b>') : '';
      return '<li class="kh-appr"><div class="kh-appr-main"><span class="kh-appr-meta"><span class="kh-chip kh-chip--violet">' + esc(a.key || '새 작업') + '</span>' + esc(a.label || '') +
        (a.status === 'failed' ? ' <span class="kh-chip kh-chip--red">반영 실패</span>' : '') + '</span>' +
        '<span class="kh-appr-title">' + esc(a.summary) + '</span><span class="kh-appr-change">' + change + (a.error ? ' · ' + esc(a.error) : '') + '</span></div>' +
        '<div class="kh-appr-actions">' + (a.approvable === false ? '' : '<button class="kh-btn kh-btn--primary" type="button" data-decide="approve" data-id="' + esc(a.id) + '">승인</button>') +
        '<button class="kh-btn kh-btn--danger" type="button" data-decide="reject" data-id="' + esc(a.id) + '">거절</button></div></li>';
    });
  }
  function prepRow(p) {
    var st = p.pending_action ? ['폰에서 ' + PREP_ACT[p.pending_action] + ' 보냄', 'amber'] : (PREP_STATUS[p.status] || [p.status, '']);
    var sub = [p.due ? '기한 ' + md(p.due) : '', (p.files || []).length ? '파일 ' + p.files.length + '개' : '', p.branch ? '브랜치 ' + p.branch : '', p.note || ''].filter(Boolean).join(' · ');
    return '<li class="kh-appr" data-prep="' + esc(p.id) + '"><div class="kh-appr-main"><span class="kh-appr-meta"><span class="kh-chip kh-chip--' + (PREP_TONE[p.kind] || 'beam') + '">' + esc(p.label) + '</span>' +
      '<span class="kh-chip' + (st[1] ? ' kh-chip--' + st[1] : '') + '">' + esc(st[0]) + '</span></span><span class="kh-appr-title">' + esc(p.title) + '</span><span class="kh-appr-change">' + esc(sub) + '</span></div>' +
      '<div class="kh-appr-actions">' + (p.status === 'review' && !p.pending_action ? '<button class="kh-btn kh-btn--primary" type="button" data-prep-act="approve" data-id="' + esc(p.id) + '">최종 완료 승인</button>' : '') +
      '<button class="kh-btn" type="button" data-prep-open="' + esc(p.id) + '">자세히</button></div></li>';
  }
  function diffHtml(text) {
    return esc(text).split('\n').map(function (l) {
      var c = /^\+(?!\+\+)/.test(l) ? 'add' : /^-(?!--)/.test(l) ? 'del' : /^@@/.test(l) ? 'hunk' : '';
      return c ? '<span class="kh-diff kh-diff--' + c + '">' + l + '</span>' : l;
    }).join('\n');
  }
  function replyParts(text) {
    var lines = String(text || '').split('\n'), subject = '', i = 0;
    if (/^# /.test(lines[0] || '')) { subject = lines[0].slice(2).trim(); i = 1; }
    while (i < lines.length && (/^받는 사람:/.test(lines[i]) || !lines[i].trim())) i++;
    return { subject: subject, body: lines.slice(i).join('\n').replace(/<!--[\s\S]*?-->/g, '').trim() };
  }
  function prepSheet(id, fileIdx) {
    var p = (D().prep || []).filter(function (x) { return x.id === id; })[0]; if (!p) return;
    fileIdx = fileIdx || 0;
    var files = p.files || [], f = files[fileIdx], st = PREP_STATUS[p.status] || [p.status, ''];
    var html = dl([['상태', '<span class="kh-chip' + (st[1] ? ' kh-chip--' + st[1] : '') + '">' + esc(p.pending_action ? '폰에서 ' + PREP_ACT[p.pending_action] + ' 보냄' : st[0]) + '</span>'],
      ['기한', esc(p.due ? mdw(parseDay(p.due) || new Date(p.due)) : '-')]].concat(p.note ? [['메모', esc(p.note)]] : []).concat(p.branch ? [['브랜치', '<code>' + esc(p.branch) + '</code>']] : []));
    if (p.plan && (p.plan.tasks || []).length) {
      var pl = p.plan;
      html += '<div class="kh-plan"><p class="kh-plan-lead">' + (p.status === 'review' ? '최종 완료 승인하면 Jira에 큰틀 1개' + (pl.epic ? ' (' + esc(pl.epic) + ')' : '') + ', 작업 ' + pl.tasks.length + '개, 부작업 ' + pl.subtask_count + '개를 만들고 회의 ' + (pl.meetings || []).length + '개를 예약합니다.' : 'Jira 등록과 회의 예약을 마쳤습니다.') + '</p>' +
        '<table class="kh-plan-table"><thead><tr><th>작업</th><th>기간</th><th>부작업</th></tr></thead><tbody>' + pl.tasks.map(function (t) {
          return '<tr><td>' + (t.code ? '<span class="kh-chip kh-chip--violet">코드</span> ' : '') + esc(t.summary) + '</td><td>' + esc(md(t.start)) + '~' + esc(md(t.end)) + '</td><td>' + (t.subtasks || '') + '</td></tr>';
        }).join('') + '</tbody></table>' +
        ((pl.meetings || []).length ? '<p class="kh-plan-lead">회의</p><ul class="kh-plan-meet">' + pl.meetings.map(function (m) { return '<li>' + esc(md(m.date)) + ' ' + esc(m.time || '') + ' ' + esc(m.title) + ' (' + (m.minutes || 60) + '분)</li>'; }).join('') + '</ul>' : '') + '</div>';
    }
    if (files.length) {
      html += '<div class="kh-filetabs">' + files.map(function (x, i) { return '<button type="button" class="kh-filetab" data-prep-file="' + esc(p.id) + '" data-i="' + i + '" aria-pressed="' + (i === fileIdx) + '">' + esc(x.title || x.name) + '</button>'; }).join('') + '</div>';
      if (f.pc_only) html += '<p class="kh-soft">코드는 PC 밖으로 올리지 않습니다. PC의 킴스 허브에서 바뀐 부분을 볼 수 있습니다.</p>';
      else html += '<pre class="kh-pre kh-pre--file' + (f.role === 'code' ? ' kh-pre--code' : '') + '">' + (f.role === 'code' ? diffHtml(f.text || '(바뀐 내용 없음)') : esc(f.text || '(내용 없음)')) + '</pre>' + (f.cut ? '<p class="kh-soft">앞부분만 보입니다 (' + f.chars + '자).</p>' : '');
      var acts = '';
      if (f.role === 'reply') acts += '<button class="kh-btn kh-btn--sm" type="button" data-copy="subject">제목 복사</button><button class="kh-btn kh-btn--sm" type="button" data-copy="body">본문 복사</button>';
      else if (f.role === 'attachment' || f.role === 'doc' || f.role === 'plan') acts += '<button class="kh-btn kh-btn--sm" type="button" data-copy="all">내용 복사</button>';
      if (MODE === 'pc') acts += '<button class="kh-btn kh-btn--sm" type="button" data-prep-fopen="' + esc(p.id) + '" data-i="' + fileIdx + '">PC에서 열어 고치기</button>';
      html += '<div class="kh-actions kh-actions--tight">' + acts + '</div>';
    } else html += '<p class="kh-soft">' + (p.status === 'preparing' ? 'Claude 예약 작업(평일 8:40·12:40·17:40)이 준비하는 중입니다.' : '파일이 없습니다.') + '</p>';
    if (!p.pending_action && (p.status === 'review' || p.status === 'preparing' || p.status === 'failed')) {
      html += '<label class="kh-label" for="prepComment">다시 준비할 때 남길 말 (선택)</label><textarea class="kh-textarea" id="prepComment" rows="2" maxlength="300" placeholder="예: 기한을 12/20으로, 표를 더 짧게"></textarea>' +
        '<div class="kh-actions">' + (p.status === 'review' ? '<button class="kh-btn kh-btn--primary" type="button" data-prep-act="approve" data-id="' + esc(p.id) + '">최종 완료 승인</button>' : '') +
        '<button class="kh-btn" type="button" data-prep-act="redo" data-id="' + esc(p.id) + '">다시 준비</button>' +
        '<button class="kh-btn kh-btn--danger" type="button" data-prep-act="dismiss" data-id="' + esc(p.id) + '">필요 없음</button></div>' +
        (p.kind === 'code' && p.status === 'review' ? '<p class="kh-soft">승인하면 PC가 <code>prep/' + esc(p.key) + '</code> 브랜치에 커밋만 합니다. 지금 작업 폴더와 main은 그대로입니다.</p>' : '') +
        (p.kind === 'mail_reply' ? '<p class="kh-soft">메일은 자동으로 보내지 않습니다. 복사해서 그룹웨어에서 보내세요.</p>' : '');
    }
    S.prepOpen = { id: id, i: fileIdx };
    sheet(p.label, p.title, html);
  }
  function prepDecide(id, action, btn) {
    var box = btn.closest('.kh-sheet-body, .kh-appr'), c = $('prepComment');
    var comment = c && btn.closest('.kh-sheet-body') ? c.value.trim() : '';
    if (box) box.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
    var p = MODE === 'pc' ? api('/api/prep/' + id + '/' + action, { comment: comment }) : api('/api/app/prep-decide', { id: id, action: action, comment: comment });
    p.then(function (res) {
      if (res.ok) { toast(res.message || (action === 'approve' ? '최종 완료 승인했습니다' + (res.item && res.item.branch ? ' · ' + res.item.branch : '') : PREP_ACT[action] + ' 했습니다')); closeSheet(); load(); }
      else { toast(res.error || '처리하지 못했습니다'); if (box) box.querySelectorAll('button').forEach(function (b) { b.disabled = false; }); }
    }).catch(function () { toast('연결할 수 없습니다'); if (box) box.querySelectorAll('button').forEach(function (b) { b.disabled = false; }); });
  }
  function copyText(text) {
    var done = function () { toast('복사했습니다'); };
    if (navigator.clipboard && window.isSecureContext !== false) navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
    else { fallbackCopy(text); done(); }
  }
  function fallbackCopy(text) { var t = document.createElement('textarea'); t.value = text; document.body.appendChild(t); t.select(); try { document.execCommand('copy'); } catch (e) {} t.remove(); }
  function decide(id, ok, btn) {
    var row = btn.closest('.kh-appr'); row.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
    var p = MODE === 'pc' ? api('/api/changes/' + id + '/' + (ok ? 'approve' : 'reject'), {}) : api('/api/portal/decide', { id: id, decision: ok ? 'approve' : 'reject' });
    p.then(function (res) {
      if (res.ok) { toast(ok ? '승인했습니다' : '거절했습니다'); D().approvals = D().approvals.filter(function (a) { return a.id !== id; }); render(); load(); }
      else { toast(res.error || (res.change && res.change.error) || '처리하지 못했습니다'); row.querySelectorAll('button').forEach(function (b) { b.disabled = false; }); }
    }).catch(function () { toast('연결할 수 없습니다'); row.querySelectorAll('button').forEach(function (b) { b.disabled = false; }); });
  }

  /* ---------- 개발 ---------- */
  var STEP_MARK = { approved: ['✓', 'green'], review: ['●', 'violet'], preparing: ['…', 'amber'], dismissed: ['–', ''], '': ['○', ''] };
  function devStepStatus(d, step) {
    if (step.stage === 'code' || !step.prep_id) return step.status || '';
    var pi = (D().prep || []).filter(function (x) { return x.id === step.prep_id; })[0];
    return pi && pi.status === 'review' ? 'review' : step.status || '';
  }
  function renderDev() {
    var devs = D().dev || [], box = $('dList');
    var per = Math.max(1, Math.floor((box.clientHeight + 12) / 172)), pages = Math.max(1, Math.ceil(devs.length / per));
    S.dev.page = Math.min(S.dev.page, pages - 1);
    box.innerHTML = devs.slice(S.dev.page * per, S.dev.page * per + per).map(function (d) {
      return '<article class="kh-dev" data-dev="' + esc(d.id) + '"><header class="kh-dev-head"><h3>' + esc(d.name) + '</h3><span class="kh-soft">' + esc(d.repo_name || '저장소 없음') + (d.epic_key ? ' · ' + esc(d.epic_key) : '') + ' · 요구사항 ' + (d.req_version || 1) + '판</span></header>' +
        '<ol class="kh-steps">' + (d.steps || []).map(function (st) {
          var s2 = devStepStatus(d, st), mk = STEP_MARK[s2] || STEP_MARK[''];
          return '<li class="kh-step' + (mk[1] ? ' kh-step--' + mk[1] : '') + '"><i>' + mk[0] + '</i><span>' + esc(st.label) + (st.detail ? ' ' + esc(st.detail) : st.version > 1 ? ' ' + st.version + '판' : '') + '</span></li>';
        }).join('') + '</ol>' +
        '<p class="kh-dev-foot">' + (d.jira_count ? 'Jira ' + d.jira_count + '건' : 'Jira 등록 전') + ' · 회의 ' + (d.meetings || []).filter(function (m) { return m.ok; }).length + '건 · 산출물 ' + (d.files || []).length + '개' + ((d.changes || []).length ? ' · 변경 ' + d.changes.length + '회' : '') + '</p></article>';
    }).join('') || '<div class="kh-empty kh-empty--big">아직 개발이 없습니다.<br>"새 개발"을 눌러 이름과 요구사항을 넣으면 Claude가 요구사항 분석서부터 준비합니다.</div>';
    pagerHtml($('dPager'), S.dev.page, pages, devs.length);
  }
  function devSheet(id) {
    var d = (D().dev || []).filter(function (x) { return x.id === id; })[0]; if (!d) return;
    var html = dl([['저장소', esc(d.repo_name || '없음') + (d.repo_new ? ' (새로 만듦)' : '')], ['시작', esc(d.start || '-')], ['Jira', d.epic_key ? esc(d.epic_key) + ' · ' + d.jira_count + '건' : '계획서 승인 때 만듦'],
      ['단계', (d.steps || []).map(function (st) { var mk = STEP_MARK[devStepStatus(d, st)] || STEP_MARK['']; return mk[0] + ' ' + esc(st.label); }).join(' → ')]]);
    if ((d.files || []).length) html += '<p class="kh-label">산출물</p><div class="kh-actions kh-actions--tight">' + d.files.map(function (f) {
      return MODE === 'pc' ? '<a class="kh-btn kh-btn--sm" href="/hub/dev/' + esc(d.id) + '/' + encodeURIComponent(f.html) + '" target="_blank" rel="noopener">' + esc(f.label) + ' 열기</a>' : '<span class="kh-chip kh-chip--green">' + esc(f.label) + '</span>';
    }).join('') + (MODE === 'pc' && d.files.some(function (f) { return f.stage === 'slides'; }) ? '<a class="kh-btn kh-btn--sm" href="/hub/dev/' + esc(d.id) + '/' + encodeURIComponent('발표자료.json') + '" target="_blank" rel="noopener">PPT용 JSON</a>' : '') + '</div>' +
      (MODE === 'cloud' ? '<p class="kh-soft">산출물 HTML은 PC의 킴스 허브에서 엽니다. 내용 미리보기는 준비함에서 볼 수 있습니다.</p>' : '');
    if ((d.meetings || []).length) html += '<p class="kh-label">잡은 회의</p><ul class="kh-sheet-list">' + d.meetings.map(function (m) { return '<li><i class="kh-dot kh-dot--' + (m.ok ? 'violet' : 'red') + '"></i><span>' + esc(md(m.date)) + ' ' + esc(m.time || '') + ' ' + esc(m.title) + (m.ok ? '' : '<small>' + esc(m.error || '예약 실패') + '</small>') + '</span></li>'; }).join('') + '</ul>';
    if ((d.code || []).length) html += '<p class="kh-label">코드 변경안</p><ul class="kh-sheet-list">' + d.code.map(function (c) { return '<li><i class="kh-dot kh-dot--' + (c.status === 'approved' ? 'green' : 'amber') + '"></i><span><b>' + esc(c.key) + '</b>' + (c.branch ? ' <code>' + esc(c.branch) + '</code>' : ' ' + esc(c.status)) + '</span></li>'; }).join('') + '</ul>';
    if ((d.changes || []).length) html += '<p class="kh-label">요구사항 변경</p><ul class="kh-sheet-list">' + d.changes.map(function (c) { return '<li><i class="kh-dot kh-dot--' + (c.status === 'approved' ? 'green' : 'amber') + '"></i><span>변경 ' + c.n + ' · ' + esc(c.text) + '</span></li>'; }).join('') + '</ul>';
    html += '<label class="kh-label" for="devChange">요구사항이 바뀌었나요?</label><textarea class="kh-textarea" id="devChange" rows="3" maxlength="4000" placeholder="예: 검사 결과를 CSV로도 저장해야 함, 마감이 1/20으로 당겨짐"></textarea>' +
      '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="button" data-dev-change="' + esc(d.id) + '">변경 영향 분석 맡기기</button></div>';
    if (MODE === 'pc') html += '<p class="kh-label">다시 만들기</p><div class="kh-actions kh-actions--tight">' + [['design', 'SW 설계문서'], ['manual', '사용자 매뉴얼'], ['slides', '발표 HTML']].map(function (x) {
      return '<button class="kh-btn kh-btn--sm" type="button" data-dev-stage="' + esc(d.id) + '" data-stage="' + x[0] + '">' + x[1] + '</button>';
    }).join('') + '</div>';
    sheet('개발', d.name, html);
  }
  function devNewSheet() {
    var repos = D().dev_repos || [];
    var html = '<label class="kh-label" for="dnName">개발 이름</label><input class="kh-input" id="dnName" maxlength="60" placeholder="예: EOL 검사기 결과 저장 SW">' +
      '<label class="kh-label" for="dnRepo">코드 저장소</label><select class="kh-input" id="dnRepo"><option value="">저장소 없음 (문서만)</option>' +
      repos.map(function (r) { return '<option value="' + esc(r) + '">' + esc(r) + '</option>'; }).join('') + (MODE === 'pc' ? '<option value="__new">새 폴더 만들기…</option>' : '') + '</select>' +
      (MODE === 'pc' ? '<input class="kh-input kh-input--gap" id="dnFolder" maxlength="60" placeholder="새 폴더 이름 (D:\\Project 아래)" hidden>' : '') +
      '<label class="kh-label" for="dnStart">시작일</label><input class="kh-input" id="dnStart" type="date" value="' + iso(today()) + '">' +
      '<label class="kh-label" for="dnReq">요구사항</label><textarea class="kh-textarea" id="dnReq" rows="7" maxlength="60000" placeholder="받은 요구사항을 그대로 붙여 넣으세요. 메일 내용, 회의 메모, 사양서 문장 모두 좋습니다."></textarea>' +
      '<div class="kh-actions kh-actions--tight"><label class="kh-btn kh-btn--sm kh-file-btn">파일에서 읽기 (.txt .md .csv)<input type="file" id="dnFile" accept=".txt,.md,.csv,.json,.html" hidden></label>' +
      (MODE === 'pc' ? '<input class="kh-input kh-input--grow" id="dnPath" placeholder="또는 PC 파일 경로 (docx·pdf 도 됨)">' : '') + '</div>' +
      '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="button" id="dnGo">요구사항 분석 맡기기</button></div>' +
      '<p class="kh-soft">Claude 예약 작업(평일 8:40·12:40·17:40)이 요구사항 분석서를 쓰면 텔레그램으로 승인 요청이 옵니다. 계획서를 승인할 때 Jira와 회의가 들어갑니다.</p>';
    sheet('개발', '새 개발', html);
    var repoSel = $('dnRepo'), folder = $('dnFolder');
    if (folder) repoSel.addEventListener('change', function () { folder.hidden = repoSel.value !== '__new'; });
    $('dnFile').addEventListener('change', function () {
      var f = this.files && this.files[0]; if (!f) return;
      if (f.size > 500000) { toast('파일이 너무 큽니다 (500KB까지)'); return; }
      var r = new FileReader(); r.onload = function () { $('dnReq').value = String(r.result || ''); if (!$('dnName').value) $('dnName').value = f.name.replace(/\.[^.]+$/, '').slice(0, 60); }; r.readAsText(f, 'utf-8');
    });
    $('dnGo').addEventListener('click', function () {
      var b = this, repo = repoSel.value, body = { name: $('dnName').value.trim(), requirements: $('dnReq').value, start: $('dnStart').value, repo: repo === '__new' ? '' : repo,
        new_folder: repo === '__new' && folder ? folder.value.trim() : '', file_path: $('dnPath') ? $('dnPath').value.trim() : '' };
      if (!body.name) { toast('개발 이름을 적어 주세요'); return; }
      b.disabled = true;
      api(MODE === 'pc' ? '/api/dev' : '/api/app/dev-new', body).then(function (res) {
        if (res.ok) { toast(res.message || '요구사항 분석을 맡겼습니다'); closeSheet(); load(); } else { toast(res.error || '만들지 못했습니다'); b.disabled = false; }
      }).catch(function () { toast('연결할 수 없습니다'); b.disabled = false; });
    });
  }

  /* ---------- 근태 ---------- */
  var LEAVE_TONE = { trip: 'violet', annual: 'amber', sick: 'red' };
  function leaveData() { return S.leave.data && S.leave.year ? S.leave.data : (D().leave || {}); }
  function renderLeave() {
    var lv = leaveData(), items = lv.items || [], st = S.leave, td = iso(today());
    $('lTitle').textContent = '근태 ' + (lv.year || '');
    var leaves = items.filter(function (x) { return x.kind !== 'trip'; }), trips = items.filter(function (x) { return x.kind === 'trip'; });
    seg($('lSeg'), [['leave', '연차·휴가', leaves.length], ['trip', '출장', trips.length], ['all', '전체', items.length]], st.seg, 'data-lseg');
    var off = lv.official;
    var stat = function (label, num, unit, sub, tone, extra) {
      return '<div class="kh-stat' + (tone ? ' kh-stat--' + tone : '') + '"><span class="kh-stat-label">' + label + '</span><span class="kh-stat-num">' + num + '<small>' + unit + '</small></span>' + (extra || '') + '<span class="kh-stat-sub">' + sub + '</span></div>';
    };
    var next = items.filter(function (x) { return x.date >= td; }).sort(function (a, b) { return a.date < b.date ? -1 : 1; })[0];
    $('lStats').innerHTML =
      stat('연차 사용', fmtNum(lv.used), ' / ' + fmtNum(lv.total) + '일', (lv.scheduled ? '예정 ' + fmtNum(lv.scheduled) + '일 별도' : '오늘까지 승인된 것') + (lv.pending ? ' · 결재 대기 ' + fmtNum(lv.pending) + '일' : ''), '',
        lv.total ? '<span class="kh-meter"><i style="--v:' + Math.min(100, Math.round((lv.used || 0) * 100 / lv.total)) + '%"></i></span>' : '') +
      stat('남은 연차', fmtNum(lv.remaining), '일', off ? '인사 ' + esc(md(off.data_until || off.basis)) + ' ' + fmtNum(off.remaining) + '일 − 이후 ' + fmtNum(off.added != null ? off.added : off.after_basis) + '일' : '부여 일수 기준', lv.remaining != null && lv.remaining <= 3 ? 'amber' : '')
        .replace('<div class="kh-stat', '<button type="button" data-leave-calc="1" aria-label="남은 연차 계산 내역 보기" class="kh-stat kh-stat--btn').replace(/<\/div>$/, '</button>') +
      stat('출장', lv.trip_count || 0, '회', (lv.trip_days || 0) + '일 · 장소 ' + trips.filter(function (x) { return x.place; }).length + '/' + trips.length + '건 기록', 'violet') +
      stat('다음 근태', next ? esc(md(next.date)) : '-', next ? ' ' + esc(next.label) : '', next ? esc(DOW[parseDay(next.date).getDay()] + '요일' + (next.status === 'pending' ? ' · 결재 대기' : '')) : '잡힌 근태 없음', next ? 'amber' : '');
    var months = lv.months || [], maxDays = Math.max(1, Math.max.apply(null, months.map(function (m) { return m.days || 0; })));
    $('lMonths').innerHTML = months.map(function (m) {
      return '<button type="button" class="kh-month' + (st.month === m.month ? ' is-on' : '') + '" data-l-month="' + m.month + '" aria-label="' + m.month + '월 연차 ' + fmtNum(m.days) + '일, 출장 ' + m.trips + '회">' +
        '<span class="kh-month-bars"><i class="kh-month-bar" style="--h:' + Math.round((m.days || 0) * 100 / maxDays) + '%"></i></span>' +
        '<span class="kh-month-trips">' + (m.trips ? new Array(Math.min(m.trips, 4) + 1).join('<i></i>') : '') + '</span>' +
        '<span class="kh-month-num">' + (m.days ? fmtNum(m.days) : '') + '</span><span class="kh-month-label">' + m.month + '월</span></button>';
    }).join('');
    var list = (st.seg === 'leave' ? leaves : st.seg === 'trip' ? trips : items).filter(function (x) { return !st.month || +x.date.slice(5, 7) === st.month; });
    paginate($('lList'), $('lPager'), list, st, function (x) {
      var d1 = parseDay(x.date), d2 = parseDay(x.end), range = mdw(d1) + (d2 && +d2 !== +d1 ? ' ~ ' + mdw(d2) : '');
      var sub = x.kind === 'trip' ? (x.place ? esc(x.place) + (x.place_by === 'visit' ? ' <span class="kh-soft">(방문 일정에서)</span>' : '') : '<span class="kh-soft">장소 기록 없음' + (MODE === 'pc' ? ' · 눌러서 입력' : '') + '</span>')
        : esc(x.label) + (x.days ? ' · ' + fmtNum(x.days) + '일' : '') + (x.source === 'hr' ? ' <span class="kh-soft">(인사 기록)</span>' : '');
      return '<li class="kh-row" data-leave="' + esc(x.id) + '"><span class="kh-row-date"><b>' + d1.getDate() + '</b><span>' + (d1.getMonth() + 1) + '월 ' + DOW[d1.getDay()] + '</span></span>' +
        '<span class="kh-row-main"><span class="kh-row-title">' + esc(range) + '</span><span class="kh-row-sub">' + sub + '</span></span>' +
        '<span class="kh-row-side"><span class="kh-chip kh-chip--' + (LEAVE_TONE[x.kind] || 'amber') + '">' + esc(x.label) + '</span>' + (x.status === 'pending' ? '<span>결재 대기</span>' : x.date >= td ? '<span>예정</span>' : '') + '</span></li>';
    });
  }
  function leaveCalcSheet() {
    var lv = leaveData(), off = lv.official, rows = [];
    if (off) {
      rows.push(['인사 안내', esc(md(off.basis)) + ' 메일 · 실제 자료는 ' + esc(md(off.data_until || off.basis)) + '까지']);
      rows.push(['인사 기준', '총 ' + fmtNum(off.total) + '일 중 ' + fmtNum(off.used) + '일 사용, ' + fmtNum(off.remaining) + '일 남음']);
      rows.push(['그 뒤 결재', (off.missing || []).length ? (off.missing || []).map(function (m) { return esc(md(m.date)) + ' ' + esc(m.label) + ' ' + fmtNum(m.days) + '일' + (m.date > iso(today()) ? ' <span class="kh-soft">(예정)</span>' : ''); }).join('<br>') : '없음']);
      rows.push(['계산', fmtNum(off.remaining) + ' − ' + fmtNum(off.added != null ? off.added : off.after_basis) + ' = <b>' + fmtNum(lv.remaining) + '일</b>']);
    } else {
      rows.push(['부여', lv.total != null ? fmtNum(lv.total) + '일' : '설정 안 됨']);
      rows.push(['계산', fmtNum(lv.total) + ' − 사용 ' + fmtNum(lv.used) + ' − 예정 ' + fmtNum(lv.scheduled || 0) + ' = <b>' + fmtNum(lv.remaining) + '일</b>']);
    }
    var html = dl(rows) + '<p class="kh-soft">사용 ' + fmtNum(lv.used) + '일(오늘까지) + 예정 ' + fmtNum(lv.scheduled || 0) + '일 + 남음 ' + fmtNum(lv.remaining) + '일 = 총 ' + fmtNum(lv.total) + '일' +
      (lv.pending ? '. 결재 대기 ' + fmtNum(lv.pending) + '일은 승인되면 빠집니다' : '') + '.</p>' +
      (off && !off.history_complete ? '<p class="kh-soft">인사 메일의 사용 내역 합계가 사용 일수와 맞지 않아, ' + esc(md(off.data_until || off.basis)) + ' 이후 결재만 더했습니다.</p>' : '');
    sheet('근태', '남은 연차 계산', html);
  }
  function leaveSheet(id) {
    var x = (leaveData().items || []).filter(function (r) { return r.id === id; })[0]; if (!x) return;
    var rows = [['종류', esc(x.label)], ['날짜', esc(mdw(parseDay(x.date))) + (x.end && x.end !== x.date ? ' ~ ' + esc(mdw(parseDay(x.end))) : '')],
      ['상태', x.status === 'approved' ? '승인' : x.status === 'pending' ? '결재 대기' : esc(x.status)]];
    if (x.days) rows.push(['일수', fmtNum(x.days) + '일']);
    if (x.kind === 'trip') rows.push(['장소', esc(x.place || '기록 없음') + (x.place_by === 'visit' ? ' <span class="kh-soft">(그날 방문·회의 일정에서 가져옴)</span>' : '')]);
    rows.push(['출처', x.source === 'hr' ? '인사 연차 기록' : '그룹웨어 근태 문서 ' + esc(x.id)]);
    var html = dl(rows);
    if (x.kind === 'trip' && MODE === 'pc') html += '<label class="kh-label" for="tripPlace">출장 장소</label><input class="kh-input" id="tripPlace" maxlength="80" value="' + esc(x.place_by === 'me' ? x.place : '') + '" placeholder="예: 부산 그린코어 본사">' +
      '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="button" data-trip-save="' + esc(x.id) + '">장소 저장</button></div>';
    else if (x.kind === 'trip') html += '<p class="kh-soft">출장 장소는 PC의 킴스 허브에서 적을 수 있습니다.</p>';
    sheet('근태', x.label + ' ' + md(x.date), html);
  }

  /* ---------- 프로젝트 ---------- */
  function renderProjects() {
    var dash = D().dashboard || {}, projs = dash.projects || [], lv = dash.leave || {};
    $('pNote').textContent = (dash.recap || '') + (lv.total ? ' · 연차 ' + fmtNum(lv.used) + ' / ' + fmtNum(lv.total) + '일 사용' : '');
    var box = $('pCards');
    var cols = getComputedStyle(box).gridTemplateColumns.split(' ').length || 1;
    var per = cols * Math.max(1, Math.floor((box.clientHeight + 12) / 212));
    var pages = Math.max(1, Math.ceil(projs.length / per));
    S.proj.page = Math.min(S.proj.page, pages - 1);
    box.innerHTML = projs.slice(S.proj.page * per, S.proj.page * per + per).map(function (p) {
      return '<article class="kh-card"><header class="kh-card-head"><h3>' + esc(p.name) + '</h3><span>' + (p.open ? '<span class="kh-chip kh-chip--beam">열림 ' + p.open + '</span>' : '') +
        (p.late ? '<span class="kh-chip kh-chip--red">늦음 ' + p.late + '</span>' : '') + '</span></header>' +
        '<p class="kh-card-sub">마지막 커밋 ' + esc(p.last_commit ? md(p.last_commit) : '없음') + '</p>' +
        '<ul class="kh-card-list">' + (p.items || []).map(function (j) { return '<li data-task="' + esc(j.key) + '"><b>' + esc(j.key) + '</b> ' + esc(j.summary) + '<span>' + esc(md(j.end)) + '</span></li>'; }).join('') +
        (p.recent || []).map(function (r) { return '<li class="kh-card-commit">' + esc(r) + '</li>'; }).join('') + '</ul></article>';
    }).join('') || '<p class="kh-empty">프로젝트 리포트가 아직 없습니다</p>';
    pagerHtml($('pPager'), S.proj.page, pages, projs.length);
  }

  /* ---------- 캘린더 ---------- */
  function calCursor() { if (!S.cal.cursor) S.cal.cursor = today(); return S.cal.cursor; }
  function renderCalendar() {
    var c = calCursor(), mode = S.cal.mode;
    seg($('cMode'), [['month', '월'], ['week', '주'], ['list', '목록']], mode, 'data-cmode');
    var f = S.cal.f;
    $('cFilters').innerHTML = [['task', '작업 마감', 'beam'], ['meet', '회의·방문', 'violet'], ['leave', '근태', 'amber']].map(function (x) {
      return '<button type="button" class="kh-filter" data-cf="' + x[0] + '" aria-pressed="' + f[x[0]] + '"><i class="kh-dot kh-dot--' + x[2] + '"></i>' + x[1] + '</button>';
    }).join('');
    $('cPager').innerHTML = '';
    var body = $('cBody'); body.className = 'kh-cal kh-cal--' + mode;
    if (mode === 'month') {
      $('cTitle').textContent = c.getFullYear() + '년 ' + (c.getMonth() + 1) + '월';
      var first = new Date(c.getFullYear(), c.getMonth(), 1), start = addDays(first, -first.getDay()), end = addDays(start, 41);
      var map = dayItems(start, end), td = iso(today()), html = '<div class="kh-cal-dow">' + DOW.map(function (w) { return '<span>' + w + '</span>'; }).join('') + '</div><div class="kh-cal-grid">';
      for (var i = 0; i < 42; i++) {
        var d = addDays(start, i), k = iso(d), its = map[k] || [];
        html += '<button type="button" class="kh-cal-cell' + (d.getMonth() !== c.getMonth() ? ' is-out' : '') + (k === td ? ' is-today' : '') + (d.getDay() === 0 || d.getDay() === 6 ? ' is-off' : '') +
          '" data-day="' + k + '" aria-label="' + esc(mdw(d)) + ' ' + its.length + '건"><span class="kh-cal-num">' + d.getDate() + '</span><span class="kh-cal-evs">' +
          its.map(function (it) { return '<span class="kh-cal-ev kh-cal-ev--' + it.tone + '">' + (it.time ? '<em>' + esc(it.time) + '</em> ' : '') + esc(it.title) + '</span>'; }).join('') +
          '</span><span class="kh-cal-more"></span></button>';
      }
      body.innerHTML = html + '</div>';
      body.querySelectorAll('.kh-cal-cell').forEach(function (cell) {
        var n = fit(cell.querySelector('.kh-cal-evs'), null, 0);
        cell.querySelector('.kh-cal-more').textContent = n ? '+' + n : '';
      });
    } else if (mode === 'week') {
      var ws = addDays(c, -c.getDay()), we = addDays(ws, 6);
      $('cTitle').textContent = md(ws) + ' – ' + md(we);
      var wmap = dayItems(ws, we), tdk = iso(today()), wh = '';
      for (var j = 0; j < 7; j++) {
        var wd = addDays(ws, j), wk = iso(wd), wits = wmap[wk] || [];
        wh += '<button type="button" class="kh-week-row' + (wk === tdk ? ' is-today' : '') + (j === 0 || j === 6 ? ' is-off' : '') + '" data-day="' + wk + '">' +
          '<span class="kh-week-date"><b>' + wd.getDate() + '</b><span>' + DOW[j] + '</span></span><span class="kh-week-evs">' +
          (wits.length ? wits.map(function (it) { return '<span class="kh-week-ev kh-week-ev--' + it.tone + '"><i class="kh-dot kh-dot--' + it.tone + '"></i>' + (it.time ? '<em>' + esc(it.time) + '</em>' : '') + esc(it.title) + '</span>'; }).join('') : '<span class="kh-soft">비어 있음</span>') +
          '</span><span class="kh-cal-more"></span></button>';
      }
      body.innerHTML = '<div class="kh-week">' + wh + '</div>';
      body.querySelectorAll('.kh-week-row').forEach(function (row) { var n = fit(row.querySelector('.kh-week-evs'), null, 0); row.querySelector('.kh-cal-more').textContent = n ? '+' + n : ''; });
    } else {
      var ls = today(), le = addDays(ls, 89), lmap = dayItems(ls, le), rows = [];
      $('cTitle').textContent = '앞으로 90일';
      for (var x = 0; x < 90; x++) { var ld = addDays(ls, x); (lmap[iso(ld)] || []).forEach(function (it) { rows.push([ld, it]); }); }
      body.innerHTML = '<ul class="kh-list" id="cList" data-empty="앞으로 90일 동안 일정이 없습니다"></ul>';
      paginate($('cList'), $('cPager'), rows, S.cal, function (r) {
        var it = r[1];
        return '<li class="kh-row" data-day="' + iso(r[0]) + '"><span class="kh-row-date"><b>' + r[0].getDate() + '</b><span>' + (r[0].getMonth() + 1) + '월 ' + DOW[r[0].getDay()] + '</span></span>' +
          '<span class="kh-row-main"><span class="kh-row-title">' + esc(it.title) + '</span><span class="kh-row-sub">' + esc(it.label) + (it.time ? ' · ' + esc(it.time) : '') + (it.ref.place ? ' · ' + esc(it.ref.place) : '') + '</span></span>' +
          '<span class="kh-chip kh-chip--' + it.tone + '">' + esc(it.label) + '</span></li>';
      });
    }
  }
  function daySheet(k) {
    var d = parseDay(k), its = dayItems(d, d)[k] || [];
    var html = its.length ? '<ul class="kh-sheet-list">' + its.map(function (it) {
      var r = it.ref;
      if (it.type === 'task') return '<li data-task="' + esc(r.key) + '" class="is-link"><i class="kh-dot kh-dot--' + it.tone + '"></i><span><b>' + esc(r.key) + '</b> ' + esc(r.summary) + '<small>마감 · ' + esc(r.status_name || '') + '</small></span></li>';
      var sp = evSpan(r);
      return '<li><i class="kh-dot kh-dot--' + it.tone + '"></i><span><b>' + esc(r.title) + '</b><small>' + esc(it.label) +
        (r.all_day ? (sp.s && sp.e && +sp.s !== +sp.e ? ' · ' + esc(md(sp.s)) + '~' + esc(md(sp.e)) : ' · 하루 종일') : ' · ' + esc(hm(r.start)) + (r.end ? '~' + esc(hm(r.end)) : '')) +
        (r.place ? ' · ' + esc(r.place) : '') + (r.status === 'pending' ? ' · 결재 대기' : '') + (r.code ? ' · 번호 ' + esc(r.code) : '') + '</small>' +
        (r.map ? '<a class="kh-link" href="' + esc(r.map) + '" target="_blank" rel="noopener">지도</a>' : '') + '</span></li>';
    }).join('') + '</ul>' : '<p class="kh-soft">이 날은 일정이 없습니다.</p>';
    html += '<div class="kh-actions"><a class="kh-btn" href="#chat" data-prefill="' + esc('회의: ' + (d.getMonth() + 1) + '/' + d.getDate() + ' 14:00 ') + '">이 날 일정 넣기</a></div>';
    sheet(d.getFullYear() + '년', mdw(d), html);
  }

  /* ---------- 간트 ---------- */
  function ganttRows() {
    var only = S.gantt.only, items = D().tasks, epics = {}, order = [], loose = [];
    items.forEach(function (t) { if (t.type === 'epic') { epics[t.key] = { epic: t, tasks: [] }; order.push(t.key); } });
    items.forEach(function (t) {
      if (t.type === 'epic' || (only === 'open' && t.status === 'done')) return;
      if (t.epic_key && epics[t.epic_key]) epics[t.epic_key].tasks.push(t); else loose.push(t);
    });
    var groups = order.map(function (k) { return epics[k]; }).filter(function (g) { return g.tasks.length || only === 'all' || g.epic.status !== 'done'; });
    groups.forEach(function (g) {
      var s = g.epic.start, e = g.epic.end;
      g.tasks.forEach(function (t) { if (t.start && (!s || t.start < s)) s = t.start; if (t.end && (!e || t.end > e)) e = t.end; });
      g.start = s; g.end = e;
      g.late = g.tasks.filter(function (t) { return tone(t) === 'red'; }).length;
    });
    groups.sort(function (a, b) { return (b.late - a.late) || ((a.start || '9') < (b.start || '9') ? -1 : 1); });
    if (loose.length) groups.push({ epic: { key: '', summary: '큰틀 없음', type: 'epic' }, tasks: loose, start: '', end: '', late: 0, loose: true });
    var rows = [];
    groups.forEach(function (g) {
      var id = g.epic.key || '_loose';
      rows.push({ kind: 'epic', g: g, id: id });
      if (S.gantt.open[id]) g.tasks.slice().sort(function (a, b) { return (a.end || '9') < (b.end || '9') ? -1 : 1; }).forEach(function (t) { rows.push({ kind: 'task', t: t, id: id }); });
    });
    return rows;
  }
  function renderGantt() {
    var G = S.gantt, span = G.span, td = today();
    seg($('gSpan'), [[14, '2주'], [42, '6주'], [91, '3달']].map(function (x) { return [String(x[0]), x[1]]; }), String(span), 'data-gspan');
    seg($('gOnly'), [['open', '진행 중'], ['all', '전체']], G.only, 'data-gonly');
    if (!G.start) {
      var lateEnds = openTasks().map(function (t) { return parseDay(t.end); }).filter(function (e) { return e && e < td; });
      var oldest = lateEnds.length ? Math.max.apply(null, lateEnds.map(function (e) { return diff(e, td); })) : 0;
      var back = Math.max(Math.round(span * 0.2), Math.min(Math.round(span * 0.5), oldest + 3));
      G.start = addDays(td, -back - ((addDays(td, -back).getDay() + 6) % 7));
    }
    var ws = G.start, we = addDays(ws, span - 1);
    $('gTitle').textContent = md(ws) + ' – ' + md(we);
    var body = $('gBody');
    body.innerHTML = '<div class="kh-g-head"><div class="kh-g-corner">큰틀 · 작업</div><div class="kh-g-scale" id="gScale"></div></div><div class="kh-g-body" id="gRows"></div>';
    var pct = function (d) { return (diff(ws, d) / span * 100).toFixed(3) + '%'; };
    var scale = '', bg = '';
    for (var i = 0; i < span; i++) {
      var d = addDays(ws, i), wd = d.getDay();
      if (span <= 42 && (wd === 0 || wd === 6)) bg += '<i class="kh-g-off" style="--x:' + pct(d) + ';--w:' + (100 / span).toFixed(3) + '%"></i>';
      if (span === 14) scale += '<span class="kh-g-tick' + (d.getDate() === 1 || i === 0 ? ' kh-g-tick--month' : '') + '" style="--x:' + pct(d) + '">' + (i === 0 || d.getDate() === 1 ? (d.getMonth() + 1) + '/' : '') + d.getDate() + '<small>' + DOW[wd] + '</small></span>';
      else if (wd === 1) scale += '<span class="kh-g-tick" style="--x:' + pct(d) + '">' + (span === 42 ? md(d) : d.getDate()) + '</span>';
      if (span > 14 && d.getDate() === 1) scale += '<span class="kh-g-tick kh-g-tick--month" style="--x:' + pct(d) + '">' + (d.getMonth() + 1) + '월</span>';
    }
    $('gScale').innerHTML = scale;
    var rowsEl = $('gRows');
    var rh = parseFloat(getComputedStyle(body).getPropertyValue('--kh-grow')) || 36;
    var per = Math.max(1, Math.floor(rowsEl.clientHeight / rh));
    var rows = ganttRows(), pages = Math.max(1, Math.ceil(rows.length / per));
    G.page = Math.min(Math.max(0, G.page), pages - 1);
    var slice = rows.slice(G.page * per, G.page * per + per);
    var trackPx = rowsEl.clientWidth - (parseFloat(getComputedStyle(body).getPropertyValue('--kh-label')) || 200);
    function bar(s, e, cls, attr, label) {
      var sd = parseDay(s), ed = parseDay(e) || sd; sd = sd || ed;
      if (!sd) return '<span class="kh-g-nodate">날짜 없음</span>';
      if (ed < ws) return '<span class="kh-g-out kh-g-out--l">◀ ' + esc(md(ed)) + '</span>';
      if (sd > we) return '<span class="kh-g-out kh-g-out--r">' + esc(md(sd)) + ' ▶</span>';
      var a = sd < ws ? ws : sd, b = ed > we ? we : ed;
      return '<button type="button" class="kh-g-bar ' + cls + (sd < ws ? ' is-cut-l' : '') + (ed > we ? ' is-cut-r' : '') + '" ' + attr +
        ' style="--x:' + pct(a) + ';--w:' + ((diff(a, b) + 1) / span * 100).toFixed(3) + '%" title="' + esc(label + ' ' + md(sd) + '~' + md(ed)) + '">' +
        ((diff(a, b) + 1) / span * trackPx > 40 ? '<span class="kh-g-bar-txt">' + esc(md(ed)) + '</span>' : '') + '</button>';
    }
    rowsEl.innerHTML = '<div class="kh-g-bg">' + bg + (td >= ws && td <= we ? '<i class="kh-g-today" style="--x:' + pct(td) + ';--w:' + (100 / span).toFixed(3) + '%"></i>' : '') + '</div>' + slice.map(function (r) {
      if (r.kind === 'epic') {
        var g = r.g, open = !!S.gantt.open[r.id];
        return '<div class="kh-g-row kh-g-row--epic' + (open ? ' is-open' : '') + '"><button type="button" class="kh-g-label" data-gopen="' + esc(r.id) + '" aria-expanded="' + open + '">' +
          '<svg class="kh-g-caret" viewBox="0 0 16 16" aria-hidden="true"><path d="m6 3 5 5-5 5"/></svg><span>' + esc(g.epic.summary) + '</span><em>' + g.tasks.length + (g.late ? ' · <b>' + g.late + '</b>' : '') + '</em></button>' +
          '<div class="kh-g-track">' + bar(g.start, g.end, 'kh-g-bar--epic' + (g.late ? ' kh-g-bar--epic-late' : ''), g.epic.key ? 'data-task="' + esc(g.epic.key) + '"' : 'data-gopen="' + esc(r.id) + '"', g.epic.summary) + '</div></div>';
      }
      var t = r.t;
      return '<div class="kh-g-row kh-g-row--task"><button type="button" class="kh-g-label" data-task="' + esc(t.key) + '"><i class="kh-dot kh-dot--' + tone(t) + '"></i><span>' + esc(t.summary) + '</span><em>' + esc(t.key) + '</em></button>' +
        '<div class="kh-g-track">' + bar(t.start, t.end, 'kh-g-bar--' + tone(t), 'data-task="' + esc(t.key) + '"', t.key) + '</div></div>';
    }).join('');
    pagerHtml($('gPager'), G.page, pages, 0);
  }

  /* ---------- 메일 ---------- */
  function mailItems() {
    var q = S.mail.q.trim().toLowerCase(), segv = S.mail.seg;
    return D().mails.filter(function (m) {
      if (segv === 'unread' && m.seen) return false;
      if (segv === 'attach' && !m.attach) return false;
      return !q || (m.subject + ' ' + m.from + ' ' + m.email).toLowerCase().indexOf(q) >= 0;
    });
  }
  function renderMail() {
    var all = D().mails;
    seg($('mSeg'), [['all', '전체', all.length], ['unread', '안 읽음', all.filter(function (m) { return !m.seen; }).length], ['attach', '첨부', all.filter(function (m) { return m.attach; }).length]], S.mail.seg, 'data-mseg');
    var items = mailItems();
    paginate($('mList'), $('mPager'), items, S.mail, function (m) {
      return '<li class="kh-row kh-row--mail' + (m.seen ? '' : ' is-unread') + (m.id === S.mail.sel ? ' is-sel' : '') + '" data-mail="' + esc(m.id) + '"><i class="kh-dot' + (m.seen ? '' : ' kh-dot--green') + '"></i>' +
        '<span class="kh-row-main"><span class="kh-row-top"><span class="kh-row-from">' + esc(m.from || m.email) + '</span><span class="kh-row-when">' + esc(whenLabel(m.date)) + '</span></span>' +
        '<span class="kh-row-title">' + (m.attach ? '<svg class="kh-clip" viewBox="0 0 16 16" aria-label="첨부"><path d="M11 5.5 6.2 10.3a1.5 1.5 0 0 0 2.1 2.1l5-5a3 3 0 0 0-4.2-4.2l-5 5a4.5 4.5 0 0 0 6.4 6.4L14 11"/></svg>' : '') + esc(m.subject) + '</span></span></li>';
    });
    var sel = all.filter(function (m) { return m.id === S.mail.sel; })[0];
    $('mReader').innerHTML = sel ? mailHtml(sel) : '<p class="kh-empty">메일을 고르면 여기에 미리보기가 보입니다</p>';
  }
  function mailHtml(m) {
    return '<header class="kh-reader-head"><h3>' + esc(m.subject) + '</h3><p>' + esc(m.from) + (m.email ? ' &lt;' + esc(m.email) + '&gt;' : '') + '</p>' +
      '<p class="kh-soft">' + esc((m.date || '').replace('T', ' ').slice(0, 16)) + (m.box ? ' · ' + esc(m.box) : '') + (m.attach ? ' · 첨부 있음' : '') + '</p></header>' +
      '<p class="kh-pre">' + esc(m.preview || '미리보기가 없습니다') + '</p>' +
      '<p class="kh-soft kh-reader-note">미리보기는 앞 300자입니다. 전체 내용과 답장은 그룹웨어 메일에서 보세요.</p>';
  }

  /* ---------- 내 파일 ---------- */
  var SRC = { registry: '문서 기록부', groupware: '그룹웨어', folder: 'PC 폴더' };
  var AUTHOR = { me: '내가 씀', claude: 'Claude가 씀', together: '함께 씀' };
  function extBadge(f, mini) {
    var e = (f.ext || '').toLowerCase(), cls = 'etc', label = (e || '파일').slice(0, 4).toUpperCase();
    if (/^docx?$/.test(e)) cls = 'doc'; else if (/^xls/.test(e) || e === 'csv') cls = 'xls'; else if (/^ppt/.test(e)) cls = 'ppt';
    else if (e === 'pdf') cls = 'pdf'; else if (/^hwp/.test(e)) cls = 'hwp'; else if (e === 'gw') { cls = 'gw'; label = '결재'; } else if (e === 'md' || e === 'txt') cls = 'md';
    return '<span class="kh-ext kh-ext--' + cls + (mini ? ' kh-ext--mini' : '') + '">' + esc(label) + '</span>';
  }
  function fileItems() {
    var q = S.files.q.trim().toLowerCase(), segv = S.files.seg;
    return D().files.filter(function (f) { return (segv === 'all' || f.source === segv) && (!q || (f.title + ' ' + (f.folder || '')).toLowerCase().indexOf(q) >= 0); });
  }
  function renderFiles() {
    var all = D().files, cnt = function (s) { return all.filter(function (f) { return f.source === s; }).length; };
    seg($('fSeg'), [['all', '전체', all.length], ['registry', '문서 기록부', cnt('registry')], ['groupware', '그룹웨어', cnt('groupware')], ['folder', 'PC 폴더', cnt('folder')]], S.files.seg, 'data-fseg');
    paginate($('fList'), $('fPager'), fileItems(), S.files, function (f) {
      var side = f.source === 'groupware' ? '<span class="kh-chip kh-chip--' + (f.status === '완료' ? 'green' : f.status === '반려' ? 'red' : 'amber') + '">' + esc(f.status) + '</span>'
        : f.source === 'registry' ? '<span class="kh-chip">' + esc(AUTHOR[f.author] || '기록') + '</span>' : '';
      return '<li class="kh-row" data-file="' + esc(f.id) + '">' + extBadge(f) + '<span class="kh-row-main"><span class="kh-row-title">' + esc(f.title) + '</span>' +
        '<span class="kh-row-sub">' + esc(f.folder || SRC[f.source]) + ' · ' + esc(whenLabel(f.modified) || md(f.modified)) + (f.missing ? ' · 원본 없음' : '') + '</span></span><span class="kh-row-side">' + side + '</span></li>';
    });
  }
  function fileSheet(id) {
    var f = D().files.filter(function (x) { return x.id === id; })[0]; if (!f) return;
    var rows = [['위치', esc(f.folder || SRC[f.source])], ['수정', esc((f.modified || '').replace('T', ' ').slice(0, 16))]];
    if (f.source === 'registry') { rows.push(['작성', esc(AUTHOR[f.author] || '-')]); rows.push(['버전', (f.versions || 0) + '개' + (f.missing ? ' · 원본 파일이 없습니다' : '')]); }
    if (f.source === 'groupware') rows.push(['결재', esc(f.status)]);
    if (f.size) rows.push(['크기', Math.max(1, Math.round(f.size / 1024)) + ' KB']);
    var acts = '';
    if (MODE === 'pc' && f.source === 'registry' && f.doc) acts += '<a class="kh-btn kh-btn--primary" href="/hub/doc/' + encodeURIComponent(f.doc) + '" target="_blank" rel="noopener">내용·히스토리 보기</a>';
    if (MODE === 'pc' && (f.source === 'folder' || (f.source === 'registry' && !f.missing))) acts += '<button class="kh-btn' + (f.source === 'folder' ? ' kh-btn--primary' : '') + '" type="button" data-open="' + esc(f.id) + '">PC에서 열기</button>';
    if (f.cloud_url) acts += '<a class="kh-btn" href="' + esc(f.cloud_url) + '" target="_blank" rel="noopener">클라우드에서 열기</a>';
    if (MODE === 'cloud' && !f.cloud_url) acts += '<p class="kh-soft">파일은 PC에 있습니다. PC의 킴스 허브에서 열 수 있습니다.</p>';
    sheet(SRC[f.source], f.title, dl(rows) + '<div class="kh-actions">' + acts + '</div>');
  }

  /* ---------- 챗 ---------- */
  var TIPS = ['오늘 할 일', '지연된 작업', '이번 주 일정', '연차 몇 개 남았어', '내일 오후 2시 회의 (60분)'];
  function chatAdd(role, text, extra, wait) {
    var li = document.createElement('li');
    li.className = 'kh-msg kh-msg--' + role + (wait ? ' is-wait' : '');
    li.innerHTML = '<div class="kh-bubble">' + fmt(text) + '</div>' + (extra || '');
    $('chLog').appendChild(li); li.scrollIntoView({ block: 'end' });
    return li;
  }
  function fmt(t) { return esc(t).replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>').replace(/(https:\/\/[^\s<]+)/g, function (u) { return '<a class="kh-link" href="' + u + '" target="_blank" rel="noopener">' + (u.indexOf('map.kakao.com') > 0 ? '카카오맵' : '링크') + '</a>'; }); }
  function cardHtml(c) {
    return '<div class="kh-msg-card"><b>' + esc(c.title) + '</b><p>' + esc(c.detail) + '</p>' + (c.warnings && c.warnings.length ? '<p class="kh-warn">' + esc(c.warnings.join(', ')) + '</p>' : '') +
      '<div class="kh-actions"><button class="kh-btn kh-btn--primary kh-btn--sm" type="button" data-card-ok="' + esc(c.id) + '">' + esc(c.button) + '</button><button class="kh-btn kh-btn--sm" type="button" data-card-no="' + esc(c.id) + '">취소</button></div></div>';
  }
  function pickHtml(b) {
    return '<div class="kh-actions">' + b.map(function (x) {
      return x.url ? '<a class="kh-btn kh-btn--sm" href="' + esc(x.url) + '" target="_blank" rel="noopener">' + esc(x.label) + '</a>'
        : '<button class="kh-btn kh-btn--sm" type="button" data-pick=\'' + esc(JSON.stringify(x.pick)) + '\'>' + esc(x.label) + '</button>';
    }).join('') + '</div>';
  }
  function chatInit() {
    if (S.chat.loaded) return; S.chat.loaded = true;
    $('chTips').innerHTML = TIPS.map(function (t) { return '<button type="button" class="kh-tip" data-tip="' + esc(t) + '">' + esc(t) + '</button>'; }).join('');
    $('chNote').textContent = MODE === 'pc' ? '근태·일정·찾기·보고서를 말로 시킵니다' : '일정은 바로 넣고, 나머지는 PC가 2분 안에 자세히 답합니다';
    if (MODE === 'pc') {
      api('/api/chat/history').then(function (res) {
        (res.items || []).slice(-12).forEach(function (m) { chatAdd(m.role === 'user' ? 'me' : 'bot', m.text || ''); S.chat.history.push({ role: m.role, text: m.text || '' }); });
        if (!(res.items || []).length) chatAdd('bot', '무엇을 도와드릴까요? 아래 예시를 눌러도 됩니다.');
      }).catch(function () { chatAdd('bot', '무엇을 도와드릴까요?'); });
    } else {
      (D().questions || []).slice(0, 8).reverse().forEach(function (q) { chatAdd('me', q.q); chatAdd('bot', q.answer || '', '', q.by !== 'pc'); if (q.by !== 'pc') S.chat.waiting[q.id] = 1; });
      if (!(D().questions || []).length) chatAdd('bot', '무엇을 도와드릴까요? 일정은 "내일 오후 2시 그린코어 방문"처럼 말하면 바로 넣습니다.');
    }
  }
  function chatSend(text) {
    text = String(text || '').trim(); if (!text || S.chat.busy) return;
    chatAdd('me', text); var wait = chatAdd('bot', '처리하는 중', '', true); S.chat.busy = true;
    var p = MODE === 'pc' ? api('/api/chat', { message: text, history: S.chat.history.slice(-10) }) : api('/api/app/chat', { message: text });
    p.then(function (res) {
      wait.remove();
      var extra = (res.cards || []).map(cardHtml).join('') + (res.buttons && res.buttons.length ? pickHtml(res.buttons) : '');
      var li = chatAdd('bot', res.text || res.error || '답을 받지 못했습니다', extra, res.question && res.question.by !== 'pc');
      if (res.question && res.question.by !== 'pc') { S.chat.waiting[res.question.id] = 1; li.setAttribute('data-q', res.question.id); }
      S.chat.history.push({ role: 'user', text: text }, { role: 'assistant', text: res.text || '' });
      load();
    }).catch(function (e) { wait.remove(); chatAdd('bot', e && e.login ? '로그인이 끝났습니다. 텔레그램에서 /link 로 새 링크를 받아 여세요.' : '연결할 수 없습니다. 잠시 뒤 다시 보내 주세요.'); })
      .then(function () { S.chat.busy = false; });
  }
  function chatPoll() {
    if (MODE !== 'cloud') return;
    (D().questions || []).forEach(function (q) {
      if (!S.chat.waiting[q.id] || q.by !== 'pc') return;
      delete S.chat.waiting[q.id];
      var li = document.querySelector('[data-q="' + q.id + '"]');
      if (li) li.classList.remove('is-wait');
      chatAdd('bot', 'PC 답: ' + q.answer);
    });
  }

  /* ---------- 시트(자세히 보기) ---------- */
  var lastFocus = null;
  function sheet(kicker, title, html) {
    lastFocus = document.activeElement;
    $('khSheetKicker').textContent = kicker || ''; $('khSheetTitle').textContent = title || ''; $('khSheetBody').innerHTML = html;
    $('khSheet').hidden = false; $('khSheet').querySelector('.kh-sheet-x').focus();
  }
  function closeSheet() { $('khSheet').hidden = true; if (lastFocus && lastFocus.focus) lastFocus.focus(); }

  /* ---------- 화면 전환 ---------- */
  var RENDER = { home: renderHome, tasks: renderTasks, approvals: renderApprovals, projects: renderProjects, leave: renderLeave, dev: renderDev, calendar: renderCalendar, gantt: renderGantt, mail: renderMail, files: renderFiles, chat: chatInit };
  function route() {
    var v = (location.hash || '#home').slice(1);
    if (VIEWS.indexOf(v) < 0) v = 'home';
    S.view = v;
    document.querySelectorAll('.kh-view').forEach(function (el) { el.classList.toggle('is-active', el.getAttribute('data-view') === v); });
    var nav = NAV_OF[v] || v;
    document.querySelectorAll('.kh-nav-item').forEach(function (a) { if (a.getAttribute('data-nav') === nav) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
    render();
  }
  function render() {
    if (!S.data) return;
    lamps();
    var fn = RENDER[S.view]; if (fn) fn();
    if (S.view === 'chat') chatPoll();
  }
  function sub() {
    var d = S.data; if (!d) return;
    var at = MODE === 'pc' ? d.generated_at : (d.synced_at || d.generated_at);
    $('khSub').textContent = (MODE === 'pc' ? 'PC · ' : 'PC 동기화 ') + ago(at) + (d.visit_error ? ' · 방문 일정 못 가져옴' : '');
  }
  function load() {
    return api('/api/app/snapshot').then(function (res) {
      if (!res || res.ok === false) throw new Error(res && res.error || 'snapshot');
      S.data = res; S.data.approvals = res.approvals || []; S.data.prep = res.prep || []; S.data.questions = res.questions || []; S.data.dev = res.dev || [];
      ['tasks', 'events', 'mails', 'files'].forEach(function (k) { S.data[k] = S.data[k] || []; });
      S.data.dashboard = S.data.dashboard || { kpis: {} };
      sub(); render();
      if (res.loading) setTimeout(load, 6000);
    }).catch(function (e) {
      $('khSub').textContent = e && e.login ? '로그인이 필요합니다' : (MODE === 'pc' ? '허브에 연결할 수 없습니다' : 'PC가 아직 앱 자료를 올리지 않았습니다');
      if (e && e.login) $('khHome').innerHTML = '<p class="kh-empty kh-empty--big">이 앱은 본인만 열 수 있습니다.<br>텔레그램 봇에 <b>/link</b> 를 보내 받은 링크로 다시 여세요.</p>';
      else if (!S.data) $('khHome').innerHTML = '<p class="kh-empty kh-empty--big">' + esc($('khSub').textContent) + '</p>';
    });
  }

  /* ---------- 이벤트 ---------- */
  document.addEventListener('click', function (ev) {
    var t = ev.target, el;
    if ((el = t.closest('[data-close]'))) { closeSheet(); return; }
    if ((el = t.closest('[data-pg]'))) { var st = stOf(S.view); if (st) { st.page += +el.getAttribute('data-pg'); render(); } return; }
    if ((el = t.closest('[data-tseg]'))) { S.tasks.seg = el.getAttribute('data-tseg'); S.tasks.page = 0; render(); return; }
    if ((el = t.closest('[data-mseg]'))) { S.mail.seg = el.getAttribute('data-mseg'); S.mail.page = 0; render(); return; }
    if ((el = t.closest('[data-fseg]'))) { S.files.seg = el.getAttribute('data-fseg'); S.files.page = 0; render(); return; }
    if ((el = t.closest('[data-cmode]'))) { S.cal.mode = el.getAttribute('data-cmode'); S.cal.page = 0; render(); return; }
    if ((el = t.closest('[data-cf]'))) { var k = el.getAttribute('data-cf'); S.cal.f[k] = !S.cal.f[k]; render(); return; }
    if ((el = t.closest('[data-cal-step]'))) {
      var c = calCursor(), n = +el.getAttribute('data-cal-step');
      S.cal.cursor = S.cal.mode === 'month' ? new Date(c.getFullYear(), c.getMonth() + n, 1) : addDays(c, 7 * n); S.cal.page = 0; render(); return;
    }
    if (t.closest('[data-cal-today]')) { S.cal.cursor = today(); render(); return; }
    if ((el = t.closest('[data-gspan]'))) { S.gantt.span = +el.getAttribute('data-gspan'); S.gantt.start = null; render(); return; }
    if ((el = t.closest('[data-gonly]'))) { S.gantt.only = el.getAttribute('data-gonly'); S.gantt.page = 0; render(); return; }
    if ((el = t.closest('[data-g-step]'))) { S.gantt.start = addDays(S.gantt.start || today(), Math.round(S.gantt.span / 2) * +el.getAttribute('data-g-step')); render(); return; }
    if (t.closest('[data-g-today]')) { S.gantt.start = null; render(); return; }
    if ((el = t.closest('[data-gopen]'))) { var id = el.getAttribute('data-gopen'); S.gantt.open[id] = !S.gantt.open[id]; render(); return; }
    if ((el = t.closest('[data-task]'))) { taskSheet(el.getAttribute('data-task')); return; }
    if ((el = t.closest('[data-day]'))) { daySheet(el.getAttribute('data-day')); return; }
    if ((el = t.closest('[data-mail]'))) {
      S.mail.sel = el.getAttribute('data-mail');
      var m = D().mails.filter(function (x) { return x.id === S.mail.sel; })[0];
      if (getComputedStyle($('mReader')).display === 'none' && m) sheet(m.from, m.subject, mailHtml(m).replace(/<h3>[\s\S]*?<\/h3>/, ''));
      render(); return;
    }
    if ((el = t.closest('[data-file]'))) { fileSheet(el.getAttribute('data-file')); return; }
    if ((el = t.closest('[data-open]'))) {
      el.disabled = true;
      api('/api/app/open', { id: el.getAttribute('data-open') }).then(function (res) { toast(res.ok ? 'PC에서 열었습니다' : (res.error || '열지 못했습니다')); })
        .catch(function () { toast('연결할 수 없습니다'); }).then(function () { el.disabled = false; });
      return;
    }
    if ((el = t.closest('[data-dev-change]'))) {
      var did = el.getAttribute('data-dev-change'), txt = $('devChange').value.trim();
      if (txt.length < 4) { toast('바뀐 요구사항을 적어 주세요'); return; }
      el.disabled = true;
      api(MODE === 'pc' ? '/api/dev/' + did + '/change' : '/api/app/dev-change', { id: did, text: txt }).then(function (res) {
        if (res.ok) { toast(res.message || '변경 영향 분석을 맡겼습니다'); closeSheet(); load(); } else { toast(res.error || '맡기지 못했습니다'); el.disabled = false; }
      });
      return;
    }
    if ((el = t.closest('[data-dev-stage]'))) {
      api('/api/dev/' + el.getAttribute('data-dev-stage') + '/stage', { stage: el.getAttribute('data-stage') }).then(function (res) { toast(res.ok ? '다시 만들도록 맡겼습니다' : (res.error || '맡기지 못했습니다')); if (res.ok) { closeSheet(); load(); } });
      return;
    }
    if ((el = t.closest('[data-dev]'))) { devSheet(el.getAttribute('data-dev')); return; }
    if ((el = t.closest('[data-lseg]'))) { S.leave.seg = el.getAttribute('data-lseg'); S.leave.page = 0; render(); return; }
    if ((el = t.closest('[data-l-month]'))) { var mo = +el.getAttribute('data-l-month'); S.leave.month = S.leave.month === mo ? 0 : mo; S.leave.page = 0; render(); return; }
    if ((el = t.closest('[data-l-year]'))) {
      var y = (S.leave.year || leaveData().year || today().getFullYear()) + +el.getAttribute('data-l-year');
      api('/api/app/leave?year=' + y).then(function (res) { if (res.leave && res.leave.year) { S.leave.year = y; S.leave.data = res.leave; S.leave.page = 0; S.leave.month = 0; render(); } else toast(y + '년 기록이 없습니다'); });
      return;
    }
    if ((el = t.closest('[data-trip-save]'))) {
      var tid = el.getAttribute('data-trip-save'), place = $('tripPlace').value;
      api('/api/leave/place', { id: tid, place: place }).then(function (res) { if (res.ok) { toast('출장 장소를 저장했습니다'); closeSheet(); S.leave.data = null; S.leave.year = 0; load(); } else toast(res.error || '저장하지 못했습니다'); });
      return;
    }
    if ((el = t.closest('[data-leave-calc]'))) { leaveCalcSheet(); return; }
    if ((el = t.closest('[data-leave]'))) { leaveSheet(el.getAttribute('data-leave')); return; }
    if ((el = t.closest('[data-aseg]'))) { S.appr.seg = el.getAttribute('data-aseg'); S.appr.page = 0; render(); return; }
    if ((el = t.closest('[data-prep-act]'))) { prepDecide(el.getAttribute('data-id'), el.getAttribute('data-prep-act'), el); return; }
    if ((el = t.closest('[data-prep-file]'))) { prepSheet(el.getAttribute('data-prep-file'), +el.getAttribute('data-i')); return; }
    if ((el = t.closest('[data-prep-fopen]'))) {
      api('/api/prep/' + el.getAttribute('data-prep-fopen') + '/open', { index: +el.getAttribute('data-i') }).then(function (res) { toast(res.ok ? 'PC에서 열었습니다. 고친 뒤 저장하면 여기 미리보기에도 반영됩니다' : (res.error || '열지 못했습니다')); });
      return;
    }
    if ((el = t.closest('[data-copy]'))) {
      var po = S.prepOpen && (D().prep || []).filter(function (x) { return x.id === S.prepOpen.id; })[0], pf = po && po.files[S.prepOpen.i];
      if (pf) { var kind = el.getAttribute('data-copy'), parts = replyParts(pf.text); copyText(kind === 'subject' ? parts.subject : kind === 'body' ? parts.body : pf.text); }
      return;
    }
    if ((el = t.closest('[data-prep-open],[data-prep]'))) { prepSheet(el.getAttribute('data-prep-open') || el.getAttribute('data-prep')); return; }
    if ((el = t.closest('[data-decide]'))) { decide(el.getAttribute('data-id'), el.getAttribute('data-decide') === 'approve', el); return; }
    if ((el = t.closest('[data-tip]'))) { chatSend(el.getAttribute('data-tip')); return; }
    if ((el = t.closest('[data-prefill]'))) { closeSheet(); setTimeout(function () { var i = $('chInput'); i.value = el.getAttribute('data-prefill'); i.focus(); }, 50); return; }
    if ((el = t.closest('[data-card-ok],[data-card-no]'))) {
      var ok = el.hasAttribute('data-card-ok'), cid = el.getAttribute(ok ? 'data-card-ok' : 'data-card-no'), card = el.closest('.kh-msg-card');
      card.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
      api('/api/chat/' + (ok ? 'confirm' : 'cancel') + '/' + cid, {}).then(function (res) {
        var msg = ok ? (res.message || (res.ok ? '실행했습니다' : '실행하지 못했습니다')) : '취소했습니다';
        card.querySelector('.kh-actions').outerHTML = '<p class="kh-soft">' + esc(msg) + '</p>'; if (ok) { toast(msg); load(); }
      }).catch(function () { toast('연결할 수 없습니다'); });
      return;
    }
    if ((el = t.closest('[data-pick]'))) {
      var pick = JSON.parse(el.getAttribute('data-pick')); el.closest('.kh-actions').querySelectorAll('button').forEach(function (b) { b.disabled = true; });
      api('/api/app/visit-pick', pick).then(function (res) { chatAdd('bot', res.text || res.error || '처리했습니다', res.buttons && res.buttons.length ? pickHtml(res.buttons) : ''); load(); })
        .catch(function () { toast('연결할 수 없습니다'); });
    }
  });
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && !$('khSheet').hidden) { closeSheet(); return; }
    if ($('khSheet').hidden && !/INPUT|TEXTAREA/.test((document.activeElement || {}).tagName || '') && (ev.key === 'ArrowLeft' || ev.key === 'ArrowRight')) {
      var st = stOf(S.view); if (st && 'page' in st) { st.page += ev.key === 'ArrowRight' ? 1 : -1; render(); }
    }
  });
  var tx = null;
  document.querySelector('.kh-main').addEventListener('touchstart', function (ev) { tx = ev.touches.length === 1 ? [ev.touches[0].clientX, ev.touches[0].clientY] : null; }, { passive: true });
  document.querySelector('.kh-main').addEventListener('touchend', function (ev) {
    if (!tx || S.view === 'chat') return;
    var dx = ev.changedTouches[0].clientX - tx[0], dy = ev.changedTouches[0].clientY - tx[1]; tx = null;
    if (Math.abs(dx) < 60 || Math.abs(dy) > Math.abs(dx) * 0.7) return;
    var dir = dx < 0 ? 1 : -1;
    if (S.view === 'calendar' && S.cal.mode !== 'list') { var c = calCursor(); S.cal.cursor = S.cal.mode === 'month' ? new Date(c.getFullYear(), c.getMonth() + dir, 1) : addDays(c, 7 * dir); }
    else if (S.view === 'gantt') S.gantt.start = addDays(S.gantt.start || today(), Math.round(S.gantt.span / 2) * dir);
    else { var st = stOf(S.view); if (!st) return; st.page += dir; }
    render();
  }, { passive: true });
  $('chForm').addEventListener('submit', function (ev) { ev.preventDefault(); var i = $('chInput'); chatSend(i.value); i.value = ''; });
  $('mSearch').addEventListener('input', function () { S.mail.q = this.value; S.mail.page = 0; render(); });
  $('fSearch').addEventListener('input', function () { S.files.q = this.value; S.files.page = 0; render(); });
  $('khReload').addEventListener('click', function () {
    var b = this; b.classList.add('is-spin');
    if (MODE === 'pc') api('/api/schedule/refresh', {}).catch(function () { return {}; });
    setTimeout(function () { load().then(function () { b.classList.remove('is-spin'); toast(MODE === 'pc' ? 'Jira 일정까지 새로 받았습니다' : '새로 불러왔습니다'); }); }, MODE === 'pc' ? 4000 : 0);
  });
  $('dNew').addEventListener('click', devNewSheet);
  $('aScan').addEventListener('click', function () {
    var b = this; b.disabled = true;
    api('/api/prep/scan', {}).then(function () { toast('미리 준비할 일을 찾는 중입니다. 찾은 일은 Claude 예약 작업이 준비합니다'); setTimeout(function () { load().then(function () { b.disabled = false; }); }, 5000); })
      .catch(function () { b.disabled = false; toast('연결할 수 없습니다'); });
  });
  $('khPhone').addEventListener('click', function () {
    api('/api/portal/send-link', {}).then(function (res) { toast(res.ok ? '폰으로 링크를 보냈습니다' : (res.error || '보내지 못했습니다')); }).catch(function () { toast('연결할 수 없습니다'); });
  });
  var rz = 0; window.addEventListener('resize', function () { clearTimeout(rz); rz = setTimeout(render, 120); });
  window.addEventListener('hashchange', function () { closeSheet(); route(); });
  document.addEventListener('visibilitychange', function () { if (!document.hidden) load(); });
  setInterval(function () { if (!document.hidden) load(); }, MODE === 'pc' ? 60000 : 45000);
  setInterval(sub, 30000);
  route(); load();
})();
</script>
</body>
</html>
"""
