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
    ("meet", "회의", '<rect x="9" y="3.5" width="6" height="10.5" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V20.5M8.5 20.5h7"/>'),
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
        <button class="kh-btn kh-btn--sm" type="button" id="gPick">큰틀 고르기</button>
        <div class="kh-legend" aria-hidden="true"><span><i class="kh-dot kh-dot--red"></i>지연</span><span><i class="kh-dot kh-dot--beam"></i>진행</span><span><i class="kh-dot kh-dot--soft"></i>예정</span><span><i class="kh-dot kh-dot--green"></i>완료</span></div>
        <div class="kh-pager" id="gPager"></div>
      </div>
      <div class="kh-gantt" id="gBody"></div>
    </section>

    <section class="kh-view" data-view="mail" aria-labelledby="mTitle">
      <div class="kh-vhead">
        <h2 class="kh-vtitle" id="mTitle">메일</h2>
        <button class="kh-btn kh-btn--sm kh-btn--primary" type="button" data-mail-sum aria-haspopup="dialog">메일 요약</button>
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

    <section class="kh-view" data-view="meet" aria-labelledby="meTitle">
      <div class="kh-vhead">
        <h2 class="kh-vtitle" id="meTitle">회의</h2>
        <span class="kh-vnote">녹음하면 PC가 받아 적고, Claude가 요약·결정·액션 아이템을 채웁니다</span>
        <span class="kh-count" id="meCount"></span>
        <button class="kh-btn kh-btn--sm kh-btn--primary" id="meRec" type="button">지금 녹음</button>
      </div>
      <ul class="kh-list kh-list--two" id="meList" data-empty="회의록이 없습니다. 폰 '회의 녹음' 앱으로 녹음하면 여기에 생깁니다"></ul>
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
<div class="kh-viewer" id="khViewer" hidden role="dialog" aria-modal="true" aria-labelledby="khViewerTitle">
  <header class="kh-viewer-head"><h2 class="kh-viewer-title" id="khViewerTitle"></h2>
    <a class="kh-btn kh-btn--sm" id="khViewerOut" href="#" target="_blank" rel="noopener">새 창으로 열기</a>
    <button class="kh-btn kh-btn--sm kh-btn--primary" type="button" data-vclose>닫기</button></header>
  <iframe class="kh-viewer-frame" id="khViewerFrame" title="문서 보기"></iframe>
</div>
<div class="kh-rec" id="khRec" hidden><span class="kh-rec-dot" aria-hidden="true"></span><span class="kh-rec-text" id="khRecText">녹음 중</span><button class="kh-btn kh-btn--sm" type="button" id="khRecStop">녹음 종료</button></div>
<div class="kh-toast" id="khToast" role="status" aria-live="polite"></div>

<script>
(function () {
  'use strict';
  var MODE = document.body.getAttribute('data-mode') === 'pc' ? 'pc' : 'cloud';
  var VIEWS = ['home', 'tasks', 'approvals', 'projects', 'leave', 'calendar', 'gantt', 'mail', 'files', 'meet', 'dev', 'chat'];
  var NAV_OF = { tasks: 'home', approvals: 'home', projects: 'dev', leave: 'home' };
  var DOW = ['일', '월', '화', '수', '목', '금', '토'];
  var S = {
    data: null, view: 'home', err: '',
    tasks: { seg: 'late', page: 0 }, appr: { page: 0, seg: '' }, proj: { page: 0 }, leave: { seg: 'leave', page: 0, month: 0, year: 0, data: null }, dev: { page: 0 },
    cal: { mode: 'month', cursor: null, f: { task: true, meet: true, leave: true }, page: 0 },
    gantt: { span: 42, start: null, only: 'open', open: {}, page: 0, pick: loadPick() },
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
  var PREP_TONE = { mail_reply: 'green', doc: 'beam', code: 'violet', dev_req: 'amber', dev_plan: 'amber', dev_design: 'beam', dev_manual: 'beam', dev_slides: 'beam', dev_change: 'red', gw_submit: 'amber' };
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
      '<div class="kh-appr-actions">' + (p.status === 'review' && !p.pending_action ? '<button class="kh-btn kh-btn--primary" type="button" data-prep-act="approve" data-id="' + esc(p.id) + '">' + (p.kind === 'gw_submit' ? '승인하고 상신' : '최종 완료 승인') + '</button>' : '') +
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
      html += '<div class="kh-plan"><p class="kh-plan-lead">' + (p.status === 'review' ? '최종 완료 승인하면 Jira에 ' + (pl.epic_key ? '큰틀 ' + esc(pl.epic_key) + '(이미 있음) 아래' : '큰틀 1개' + (pl.epic ? ' (' + esc(pl.epic) + ')' : '') + ',') + ' 작업 ' + pl.tasks.length + '개, 부작업 ' + pl.subtask_count + '개를 만들고 ' + ((pl.meetings || []).length ? '회의 ' + pl.meetings.length + '개를 예약합니다.' : '회의는 잡지 않습니다.') : 'Jira 등록과 회의 예약을 마쳤습니다.') + '</p>' +
        '<table class="kh-plan-table"><thead><tr><th>작업</th><th>기간</th><th>부작업</th></tr></thead><tbody>' + pl.tasks.map(function (t) {
          var done = function (x) { return x.done ? ' <span class="kh-chip kh-chip--green">완료로 등록</span>' : ''; };
          return '<tr><td>' + (t.code ? '<span class="kh-chip kh-chip--violet">코드</span> ' : '') + esc(t.summary) + done(t) + '</td><td>' + esc(md(t.start)) + '~' + esc(md(t.end)) + '</td><td>' + (t.subtasks || '') + '</td></tr>' +
            (t.subs || []).map(function (s) { return '<tr class="kh-plan-sub"><td>└ ' + esc(s.summary) + done(s) + '</td><td>' + esc(md(s.start)) + '~' + esc(md(s.end)) + '</td><td></td></tr>'; }).join('');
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
      if (String(p.kind || '').indexOf('dev_') === 0 && /\.md$/i.test(f.name || '')) acts += '<a class="kh-btn kh-btn--sm kh-btn--primary" href="/hub/prep/' + esc(p.id) + '/doc/' + fileIdx + '" target="_blank" rel="noopener">문서로 보기 (그림 포함)</a>';
      if (MODE === 'pc') acts += '<button class="kh-btn kh-btn--sm" type="button" data-prep-fopen="' + esc(p.id) + '" data-i="' + fileIdx + '">PC에서 열어 고치기</button>';
      html += '<div class="kh-actions kh-actions--tight">' + acts + '</div>';
    } else html += '<p class="kh-soft">' + (p.status === 'preparing' ? 'Claude 예약 작업(평일 8:40·12:40·17:40)이 준비하는 중입니다.' : '파일이 없습니다.') + '</p>';
    if (!p.pending_action && (p.status === 'review' || p.status === 'preparing' || p.status === 'failed')) {
      html += '<label class="kh-label" for="prepComment">다시 준비할 때 남길 말 (선택)</label><textarea class="kh-textarea" id="prepComment" rows="2" maxlength="300" placeholder="예: 기한을 12/20으로, 표를 더 짧게"></textarea>' +
        '<div class="kh-actions">' + (p.status === 'review' ? '<button class="kh-btn kh-btn--primary" type="button" data-prep-act="approve" data-id="' + esc(p.id) + '">' + (p.kind === 'gw_submit' ? '승인하고 상신' : '최종 완료 승인') + '</button>' : '') +
        '<button class="kh-btn" type="button" data-prep-act="redo" data-id="' + esc(p.id) + '">다시 준비</button>' +
        '<button class="kh-btn kh-btn--danger" type="button" data-prep-act="dismiss" data-id="' + esc(p.id) + '">필요 없음</button></div>' +
        (p.kind === 'code' && p.status === 'review' ? '<p class="kh-soft">승인하면 PC가 <code>prep/' + esc(p.key) + '</code> 브랜치에 커밋만 합니다. 지금 작업 폴더와 main은 그대로입니다.</p>' : '') +
        (p.kind === 'mail_reply' ? '<p class="kh-soft">메일은 자동으로 보내지 않습니다. 복사해서 그룹웨어에서 보내세요.</p>' : '') +
        (p.kind === 'gw_submit' ? '<p class="kh-soft">승인하면 메일 확장이 근태신청서를 채우고 결재선을 넣은 뒤, 채운 내용이 이 표와 같은지 다시 확인하고 상신합니다. 출장지 주소가 틀리면 남길 말에 맞는 주소를 적고 "다시 준비"를 누르세요.</p>' : '');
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
      return '<a class="kh-btn kh-btn--sm" href="/hub/dev/' + esc(d.id) + '/' + encodeURIComponent(f.html) + '" target="_blank" rel="noopener">' + esc(f.label) + ' 열기</a>';
    }).join('') + (MODE === 'pc' && d.files.some(function (f) { return f.stage === 'slides'; }) ? '<a class="kh-btn kh-btn--sm" href="/hub/dev/' + esc(d.id) + '/' + encodeURIComponent('발표자료.json') + '" target="_blank" rel="noopener">PPT용 JSON</a>' : '') + '</div>' +
      (MODE === 'cloud' ? '<p class="kh-soft">폰에서도 그림까지 열립니다. 방금 승인한 문서는 PC가 다음 동기화(2분 안)에 올린 뒤 열립니다.</p>' : '');
    if ((d.meetings || []).length) html += '<p class="kh-label">잡은 회의</p><ul class="kh-sheet-list">' + d.meetings.map(function (m) { return '<li><i class="kh-dot kh-dot--' + (m.ok ? 'violet' : 'red') + '"></i><span>' + esc(md(m.date)) + ' ' + esc(m.time || '') + ' ' + esc(m.title) + (m.ok ? '' : '<small>' + esc(m.error || '예약 실패') + '</small>') + '</span></li>'; }).join('') + '</ul>';
    if ((d.code || []).length) html += '<p class="kh-label">코드 변경안</p><ul class="kh-sheet-list">' + d.code.map(function (c) { return '<li><i class="kh-dot kh-dot--' + (c.status === 'approved' ? 'green' : 'amber') + '"></i><span><b>' + esc(c.key) + '</b>' + (c.branch ? ' <code>' + esc(c.branch) + '</code>' : ' ' + esc(c.status)) + '</span></li>'; }).join('') + '</ul>';
    if ((d.changes || []).length) html += '<p class="kh-label">요구사항 변경</p><ul class="kh-sheet-list">' + d.changes.map(function (c) { return '<li><i class="kh-dot kh-dot--' + (c.status === 'approved' ? 'green' : 'amber') + '"></i><span>변경 ' + c.n + ' · ' + esc(c.text) + '</span></li>'; }).join('') + '</ul>';
    html += '<label class="kh-label" for="devChange">요구사항이 바뀌었나요?</label><textarea class="kh-textarea" id="devChange" rows="3" maxlength="4000" placeholder="예: 검사 결과를 CSV로도 저장해야 함, 마감이 1/20으로 당겨짐"></textarea>' +
      '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="button" data-dev-change="' + esc(d.id) + '">변경 영향 분석 맡기기</button></div>';
    html += '<p class="kh-label">다시 만들기</p><div class="kh-actions kh-actions--tight">' + [['design', 'SW 설계문서'], ['manual', '사용자 매뉴얼'], ['slides', '발표 HTML']].map(function (x) {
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
      var sub = x.kind === 'trip' ? (x.place ? esc(x.place) + (x.place_by === 'visit' ? ' <span class="kh-soft">(방문 일정에서)</span>' : '') + (x.route && x.route.cost != null ? ' · 유류비 ' + won(x.route.cost) + '원' : '') : '<span class="kh-soft">장소 기록 없음' + (MODE === 'pc' ? ' · 눌러서 입력' : '') + '</span>')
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
    if (x.kind === 'trip') {
      rows.push(['장소', esc(x.place || '기록 없음') + (x.place_by === 'visit' ? ' <span class="kh-soft">(그날 방문·회의 일정에서 가져옴)</span>' : x.place_by === 'doc' ? ' <span class="kh-soft">(근태신청서에 쓴 출장지)</span>' : '')]);
      if (x.doc_read) rows.push(['신청서', (x.times ? esc(x.times) + ' · ' : '') + ([x.direct_out ? '직출' : '', x.direct_in ? '직퇴' : ''].filter(Boolean).join(' · ') || '직출·직퇴 없음')]);
      else rows.push(['신청서', '<span class="kh-soft">아직 못 읽음 — 그룹웨어에서 이 근태신청서를 한 번 열면 출장지·직출·직퇴를 가져옵니다</span>']);
    }
    rows.push(['출처', x.source === 'hr' ? '인사 연차 기록' : '그룹웨어 근태 문서 ' + esc(x.id)]);
    var html = dl(rows);
    if (x.kind === 'trip') html += tripRouteHtml(x);
    sheet('근태', x.label + ' ' + md(x.date), html);
  }
  function won(n) { return Math.round(+n || 0).toLocaleString('ko-KR'); }
  function tripRouteHtml(x) {
    var rt = x.route, dfl = leaveData().trip_defaults || {}, html = '<h4 class="kh-sum-h">출장 경로 · 유류비</h4>';
    if (rt) {
      if (MODE === 'pc') html += '<a href="/hub/trip/' + encodeURIComponent(x.id) + '.png?v=' + encodeURIComponent(rt.made_at || '') + '" target="_blank" rel="noopener" aria-label="경로 캡처 크게 보기">' +
        '<img class="kh-trip-img" src="/hub/trip/' + encodeURIComponent(x.id) + '.png?v=' + encodeURIComponent(rt.made_at || '') + '" alt="' + esc(rt.stops) + ' 경로 지도"></a>';
      var legRows = (rt.legs || []).map(function (g, i) {
        return ['구간 ' + (i + 1), esc(g.from) + ' → ' + esc(g.to) + ' <b>' + g.km + ' km</b>' + (g.minutes ? ' <span class="kh-soft">· 약 ' + g.minutes + '분</span>' : '') +
          ((g.roads || []).length ? '<br><span class="kh-soft">' + esc(g.roads.join(' › ')) + ((g.ics || []).length ? ' (' + esc(g.ics.join(', ')) + ')' : '') + '</span>' : '')];
      });
      var flags = [rt.direct_out ? '직출' : '', rt.direct_in ? '직퇴' : ''].filter(Boolean).join(' · ');
      html += dl([['들른 곳', esc(rt.stops) + (flags ? ' <span class="kh-chip kh-chip--amber">' + flags + '</span>' : '')]].concat(legRows).concat([
        ['총 거리', rt.km_total + ' km' + (rt.minutes ? ' <span class="kh-soft">· 차로 약 ' + rt.minutes + '분</span>' : '')],
        ['계산', rt.km_total + ' km ÷ ' + rt.km_per_l + ' km/L = ' + rt.liters + ' L' + (rt.price_per_l ? ' × ' + won(rt.price_per_l) + '원' +
          (rt.price_source ? ' <span class="kh-soft">(' + esc(rt.price_source) + ')</span>' : '') : '')],
        ['유류비', rt.cost != null ? '<b>' + won(rt.cost) + '원</b>' : '<span class="kh-soft">유가를 찾지 못했습니다. 유가 칸에 넣고 다시 계산해 주세요</span>']])) +
        (MODE === 'pc' ? '<p class="kh-soft kh-sum-sub">캡처 파일: reports/trips/' + esc(rt.png_name) + '</p>' : '');
    }
    if (MODE !== 'pc') return html + '<p class="kh-soft">' + (rt ? '캡처 그림은 PC에 있습니다. ' : '') + '출장지 주소 확인과 경로 캡처는 PC의 킴스 허브에서 합니다.</p>';
    var dest = x.place_by === 'me' || x.place_by === 'doc' ? x.place : ((/\(([^)]+)\)/.exec(x.place || '') || [])[1] || x.place || '');
    var kpl = rt ? rt.km_per_l : (dfl.km_per_l || 7), price = rt && rt.price_source === '직접 입력' ? rt.price_per_l : '', fuelSel = (rt && rt.fuel) || dfl.fuel || 'gasoline';
    var dOut = rt ? rt.direct_out : !!x.direct_out, dIn = rt ? rt.direct_in : !!x.direct_in;
    return html + '<label class="kh-label" for="tripPlace">출장지 <span class="kh-soft">(여러 곳이면 들르는 순서대로 → 로 이어서)</span></label><input class="kh-input" id="tripPlace" maxlength="200" value="' + esc(rt ? rt.to_query : dest) + '" placeholder="예: 그린코어 화성공장 → 현대모비스 의왕연구소">' +
      '<label class="kh-check"><input type="checkbox" id="tripOut"' + (dOut ? ' checked' : '') + '> 직출 — 집에서 출장지로 바로 출발</label>' +
      '<label class="kh-check"><input type="checkbox" id="tripIn"' + (dIn ? ' checked' : '') + '> 직퇴 — 출장지에서 집으로 바로 퇴근</label>' +
      '<div class="kh-trip-grid"><div><label class="kh-label" for="tripOffice">회사 주소</label><input class="kh-input" id="tripOffice" maxlength="120" value="' + esc((rt && rt.office) || dfl.origin || '') + '" placeholder="회사 도로명 주소"></div>' +
      '<div><label class="kh-label" for="tripHome">집 주소 <span class="kh-soft">(직출·직퇴)</span></label><input class="kh-input" id="tripHome" maxlength="120" value="' + esc((rt && rt.home) || dfl.home || '') + '" placeholder="집 도로명 주소"></div></div>' +
      '<div class="kh-trip-grid"><div><label class="kh-label" for="tripKpl">연비 (km/L)</label><input class="kh-input" id="tripKpl" type="number" inputmode="decimal" min="1" max="50" step="0.1" value="' + esc(kpl) + '"></div>' +
      '<div><label class="kh-label" for="tripFuel">유종</label><select class="kh-input" id="tripFuel">' + [['gasoline', '휘발유'], ['diesel', '경유'], ['lpg', 'LPG']].map(function (f) {
        return '<option value="' + f[0] + '"' + (f[0] === fuelSel ? ' selected' : '') + '>' + f[1] + '</option>'; }).join('') + '</select></div>' +
      '<div><label class="kh-label" for="tripPrice">유가 (원/L) <span class="kh-soft">비우면 자동</span></label><input class="kh-input" id="tripPrice" type="number" inputmode="numeric" min="0" max="10000" step="1" value="' + esc(price || '') + '" placeholder="오피넷 그날 전국 평균"></div></div>' +
      '<label class="kh-check"><input type="checkbox" id="tripKeep"> 이 연비를 다음부터 기본값으로 (지금 기본 ' + esc(dfl.km_per_l || 7) + ' km/L)</label>' +
      '<div id="tripConfirm"></div>' +
      '<div class="kh-actions" id="tripActs"><button class="kh-btn kh-btn--primary" type="button" data-trip-lookup="' + esc(x.id) + '">주소 확인</button>' +
      (rt ? '<button class="kh-btn" type="button" data-trip-route="' + esc(x.id) + '" data-date="' + esc(x.date) + '">주소 그대로 다시 계산</button>' : '') +
      '<button class="kh-btn" type="button" data-trip-save="' + esc(x.id) + '">장소만 저장</button></div>' +
      '<p class="kh-soft kh-sum-sub">"주소 확인"을 누르면 곳마다 찾은 주소를 보여 드립니다. 맞는 주소를 고른 뒤에 경로를 찾아 캡처합니다.</p>';
  }
  function tripForm() {
    return { to: $('tripPlace').value, office: $('tripOffice').value, home: $('tripHome').value, direct_out: $('tripOut').checked, direct_in: $('tripIn').checked,
      km_per_l: $('tripKpl').value, price_per_l: $('tripPrice').value, fuel: $('tripFuel').value, keep_default: $('tripKeep').checked };
  }
  var ROLE = { start: '출발', stop: '출장지', end: '도착' };
  function tripConfirmHtml(id, date, pts) {
    S.tripPts = pts;
    var miss = pts.filter(function (p) { return !(p.candidates || []).length; });
    var html = '<div class="kh-trip-confirm" role="group" aria-label="주소 확인"><p class="kh-sum-lead">이 주소가 맞나요?</p>' + pts.map(function (p, i) {
      var c = p.candidates || [];
      return '<fieldset class="kh-trip-pt"><legend>' + ROLE[p.role] + ' · ' + esc(p.name) + (p.name !== p.query ? ' <span class="kh-soft">(' + esc(p.query) + ')</span>' : '') +
        (p.matched && p.matched !== p.query ? ' <span class="kh-soft">— "' + esc(p.matched) + '"(으)로 찾음</span>' : '') + '</legend>' +
        (c.length ? c.map(function (cand, j) {
          return '<label class="kh-check kh-check--addr"><input type="radio" name="tripPt' + i + '" value="' + j + '"' + (j ? '' : ' checked') + '> ' + esc(cand.label || (cand.lat + ', ' + cand.lon)) + '</label>';
        }).join('') : '<p class="kh-soft">' + (p.query ? '찾지 못했습니다. 위 칸에 도로명 주소로 고쳐 적고 다시 "주소 확인"을 눌러 주세요.' : esc(p.name) + ' 주소가 비어 있습니다. 위 ' + esc(p.name) + ' 주소 칸에 적어 주세요.') + '</p>') + '</fieldset>';
    }).join('') + '</div>';
    html += '<div class="kh-actions">' + (miss.length ? '' : '<button class="kh-btn kh-btn--primary" type="button" data-trip-route="' + esc(id) + '" data-date="' + esc(date) + '" data-confirmed="1">맞아요, 경로 찾아 캡처 저장</button>') +
      '<button class="kh-btn" type="button" data-trip-lookup-cancel>고치기</button></div>' +
      '<p class="kh-soft kh-sum-sub">후보에 맞는 주소가 없으면 "고치기"를 눌러 출장지·주소 칸을 도로명 주소로 고쳐 주세요.</p>';
    return html;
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
    var pick = S.gantt.pick || [];
    var groups = order.map(function (k) { return epics[k]; }).filter(function (g) {
      return pick.length ? pick.indexOf(g.epic.key) >= 0 : (g.tasks.length || only === 'all' || g.epic.status !== 'done'); });
    groups.forEach(function (g) {
      var s = g.epic.start, e = g.epic.end;
      g.tasks.forEach(function (t) { if (t.start && (!s || t.start < s)) s = t.start; if (t.end && (!e || t.end > e)) e = t.end; });
      g.start = s; g.end = e;
      g.late = g.tasks.filter(function (t) { return tone(t) === 'red'; }).length;
    });
    groups.sort(function (a, b) { return (b.late - a.late) || ((a.start || '9') < (b.start || '9') ? -1 : 1); });
    if (loose.length && (!pick.length || pick.indexOf('_loose') >= 0)) groups.push({ epic: { key: '', summary: '큰틀 없음', type: 'epic' }, tasks: loose, start: '', end: '', late: 0, loose: true });
    var rows = [];
    groups.forEach(function (g) {
      var id = g.epic.key || '_loose';
      rows.push({ kind: 'epic', g: g, id: id });
      if (S.gantt.open[id]) g.tasks.slice().sort(function (a, b) { return (a.end || '9') < (b.end || '9') ? -1 : 1; }).forEach(function (t) { rows.push({ kind: 'task', t: t, id: id }); });
    });
    return rows;
  }
  function loadPick() { try { var v = JSON.parse(localStorage.getItem('khGanttPick') || '[]'); return Array.isArray(v) ? v.filter(function (x) { return typeof x === 'string'; }) : []; } catch (e) { return []; } }
  function savePick(list) { S.gantt.pick = list; try { localStorage.setItem('khGanttPick', JSON.stringify(list)); } catch (e) {} }
  function ganttJump(sd, ed, rowId) {
    var G = S.gantt, a = parseDay(sd) || parseDay(ed), b = parseDay(ed) || a; if (!a) return;
    var from = diff(a, b) + 1 <= G.span * 0.8 ? addDays(a, -Math.round(G.span * 0.1)) : addDays(b, -Math.round(G.span * 0.7));
    G.start = addDays(from, -((from.getDay() + 6) % 7));
    if (rowId) G.open[rowId] = true;
    render();
  }
  function ganttPickSheet() {
    var items = D().tasks.filter(function (t) { return t.type === 'epic'; }), pick = S.gantt.pick || [];
    items.sort(function (a, b) { return ((a.status === 'done') - (b.status === 'done')) || String(a.summary).localeCompare(String(b.summary), 'ko'); });
    if (D().tasks.some(function (t) { return t.type !== 'epic' && !t.epic_key; })) items = items.concat([{ key: '_loose', summary: '큰틀 없음', status: '' }]);
    var list = items.map(function (e) {
      return '<label class="kh-pick"><input type="checkbox" value="' + esc(e.key) + '"' + (pick.indexOf(e.key) >= 0 ? ' checked' : '') + '><span>' + esc(e.summary) + '</span>' +
        (e.key && e.key !== '_loose' ? '<em>' + esc(e.key) + (e.status === 'done' ? ' · 완료' : '') + '</em>' : '') + '</label>';
    }).join('');
    sheet('간트', '보고 싶은 큰틀 고르기', '<p class="kh-soft">고른 큰틀만 간트에 보입니다. 아무것도 고르지 않으면 모두 보입니다. 이 기기에 기억합니다.</p><div class="kh-picks" id="gPickList">' + (list || '<p class="kh-empty">큰틀이 없습니다</p>') + '</div>' +
      '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="button" id="gPickApply">이것만 보기</button><button class="kh-btn" type="button" id="gPickAll">모두 보기</button></div>');
    $('gPickApply').addEventListener('click', function () {
      var on = Array.prototype.slice.call($('gPickList').querySelectorAll('input:checked')).map(function (i) { return i.value; });
      savePick(on); S.gantt.page = 0; closeSheet(); render(); toast(on.length ? '고른 큰틀 ' + on.length + '개만 봅니다' : '모두 봅니다');
    });
    $('gPickAll').addEventListener('click', function () { savePick([]); S.gantt.page = 0; closeSheet(); render(); toast('모두 봅니다'); });
  }
  function renderGantt() {
    var G = S.gantt, span = G.span, td = today();
    $('gPick').textContent = (G.pick || []).length ? '고른 큰틀 ' + G.pick.length + '개만' : '큰틀 고르기';
    $('gPick').classList.toggle('kh-btn--primary', !!(G.pick || []).length);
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
    function bar(s, e, cls, attr, label, rowId) {
      var sd = parseDay(s), ed = parseDay(e) || sd; sd = sd || ed;
      if (!sd) return '<span class="kh-g-nodate">날짜 없음</span>';
      var jump = ' data-gjump="' + esc((s || e) + '|' + (e || s) + '|' + (rowId || '')) + '" title="' + esc(label + ' 일정으로 이동 (' + md(sd) + '~' + md(ed) + ')') + '"';
      if (ed < ws) return '<button type="button" class="kh-g-out kh-g-out--l"' + jump + '>◀ ' + esc(md(ed)) + '</button>';
      if (sd > we) return '<button type="button" class="kh-g-out kh-g-out--r"' + jump + '>' + esc(md(sd)) + ' ▶</button>';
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
          '<div class="kh-g-track">' + bar(g.start, g.end, 'kh-g-bar--epic' + (g.late ? ' kh-g-bar--epic-late' : ''), g.epic.key ? 'data-task="' + esc(g.epic.key) + '"' : 'data-gopen="' + esc(r.id) + '"', g.epic.summary, r.id) + '</div></div>';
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
      '<p class="kh-soft kh-reader-note">미리보기는 앞 300자입니다. 전체 내용과 답장은 그룹웨어 메일에서 보세요.</p>' + mailFilesHtml(m) + mailActsHtml(m);
  }
  function mailFilesHtml(m) {
    var files = m.files || [];
    if (!files.length) return m.attach ? '<p class="kh-soft kh-sum-sub">첨부는 그룹웨어에서 이 메일을 열면 PC 문서\\메일첨부 폴더에 저장됩니다.</p>' : '';
    var kb = function (n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + 'MB' : Math.max(1, Math.round(n / 1024)) + 'KB'; };
    return '<div class="kh-mfiles"><h4 class="kh-sum-h">첨부 ' + files.length + '개 (PC에 저장됨)</h4><ul>' + files.map(function (f) {
      return '<li><span>' + esc(f.name) + ' <span class="kh-soft">' + kb(f.size || 0) + (f.text ? ' · 내용 검색됨' : '') + '</span></span>' +
        '<span class="kh-mf-acts">' + (MODE === 'pc' ? '<button class="kh-btn kh-btn--sm" type="button" data-attopen="' + esc(f.id) + '">열기</button>' : '') +
        fileBtns('a-' + f.id, f.ai, f.view, true, true) + '</span></li>' + (f.ai ? '<li class="kh-mf-ai">' + aiHtml(f.ai, true) + '</li>' : '');
    }).join('') + '</ul>' + (MODE === 'pc' ? '' : '<p class="kh-soft">폰으로 받으려면 텔레그램에 "' + esc(String(files[0].name).replace(/\.[^.]+$/, '').slice(0, 20)) + ' 파일 찾아줘" → "1번 보내줘"</p>') + '</div>';
  }

  /* ---------- 메일 → 다음 할 일 (일정 등록 · 회신 초안 · 새 개발, 단계마다 묻기) ---------- */
  var MSTYLES = ['알아서', '확인·수락', '일정 조율', '자료 요청'];
  var MDONE = { reply: '회신 초안을 Claude에게 맡겼습니다.', reply_docs: '회신 + 자료 초안을 Claude에게 맡겼습니다.', dev: '새 개발로 만들었습니다.', event: '일정을 넣었습니다.', skip: '괜찮다고 하셨습니다.' };
  function mailById(id) { return (D().mails || []).filter(function (x) { return x.id === id; })[0]; }
  function mailActsHtml(m) {
    if (!m || m.box === 'SENT') return '';
    var id = esc(m.id), ask = (m.reply || []).length && !m.answer;
    var btn = function (act, label, extra, primary) { return '<button class="kh-btn' + (primary ? ' kh-btn--primary' : '') + '" type="button" data-mact="' + act + '" data-mid="' + id + '"' + (extra || '') + '>' + label + '</button>'; };
    return '<div class="kh-mact">' +
      (ask ? '<div class="kh-mact-ask"><p><b>회신이 필요해 보입니다</b> <span class="kh-soft">(' + esc(m.reply.join(' · ')) + ')</span><br>회신 초안을 만들까요?</p><div class="kh-actions">' +
        btn('reply', '✉️ 회신 초안', ' data-docs="0"', true) + btn('reply', '📎 회신 + 자료 초안', ' data-docs="1"') + btn('skip', '괜찮아요') + '</div></div>' : '') +
      (MDONE[m.answer] ? '<p class="kh-soft kh-sum-sub">' + MDONE[m.answer] + '</p>' : '') +
      '<h4 class="kh-sum-h">이 메일로 무엇을 할까요?</h4><div class="kh-actions">' +
      btn('event', '📅 일정 등록') + btn('reply', '✉️ 회신 초안', ' data-docs="0"') + btn('dev', '🧩 새 개발') + '</div></div>';
  }
  function mailDevName(s) {
    return String(s || '').replace(/^\s*((re|fw|fwd|회신|답장|전달)\s*[:：]\s*|\[[^\]]{1,24}\]\s*)+/gi, '').replace(/[\\/:*?"<>|]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 40) || '메일 개발';
  }
  function mailHead(m) { return '<p class="kh-mact-head"><b>' + esc(m.from || m.email) + '</b> · ' + esc(m.subject) + '</p>'; }
  function mailNoBody(m) { return m.has_body ? '' : '<p class="kh-soft kh-sum-sub">이 메일 본문이 아직 PC에 없어 앞 300자만 씁니다. 그룹웨어에서 메일을 한 번 열면 전체 본문이 저장됩니다.</p>'; }
  function mailStep(act, m, docs) {
    var id = esc(m.id), back = '<button class="kh-btn" type="button" data-mback>뒤로</button>';
    if (act === 'reply') {
      sheet('회신 초안', '어떤 회신인가요?', mailHead(m) + '<div class="kh-sum-opts">' + MSTYLES.map(function (s, i) {
          return '<label class="kh-check"><input type="radio" name="mStyle" value="' + i + '"' + (i ? '' : ' checked') + '> ' + s + '</label>'; }).join('') + '</div>' +
        '<label class="kh-check"><input type="checkbox" id="mDocs"' + (docs ? ' checked' : '') + '> 회신에 필요할 것 같은 자료 초안도 만들기</label>' +
        '<label class="kh-label" for="mNote">한 줄 지시 <span class="kh-soft">(선택)</span></label><textarea class="kh-input" id="mNote" rows="2" maxlength="300" placeholder="예: 다음 주 화요일로 미루자고"></textarea>' +
        mailNoBody(m) + '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="button" data-mgo="reply" data-mid="' + id + '">Claude에게 맡기기</button>' + back + '</div>' +
        '<p class="kh-soft kh-sum-sub">Claude가 다음 차례(평일 08:40·12:40·17:40)에 PC에 저장된 본문으로 써서 승인 대기에 둡니다. 메일은 보내지 않습니다.</p>');
      return;
    }
    if (act === 'dev') {
      sheet('새 개발', '이 메일로 새 개발을 만들까요?', mailHead(m) + '<label class="kh-label" for="mDevName">개발 이름</label><input class="kh-input" id="mDevName" maxlength="60" value="' + esc(mailDevName(m.subject)) + '">' +
        '<p class="kh-soft kh-sum-sub">메일 본문이 요구사항 원문이 되고, Claude가 요구사항 분석서부터 준비해 승인 대기로 알려 드립니다.</p>' + mailNoBody(m) +
        '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="button" data-mgo="dev" data-mid="' + id + '">만들기</button>' + back + '</div>');
      return;
    }
    var fill = function (g) {
      g = g || {};
      sheet('일정 등록', g.date ? '이 일정으로 넣을까요?' : '일정을 넣어 주세요', mailHead(m) +
        '<p class="kh-soft kh-sum-sub">' + (g.date ? '메일에서 찾은 날짜' + (g.time ? '·시간' : '') + '입니다. 맞는지 보고 고쳐 주세요.' : '메일에서 날짜를 찾지 못했습니다.') + '</p>' +
        '<div class="kh-trip-grid"><div><label class="kh-label" for="mDate">날짜</label><input class="kh-input" id="mDate" type="date" value="' + esc(g.date || '') + '"></div>' +
        '<div><label class="kh-label" for="mTime">시간</label><input class="kh-input" id="mTime" type="time" value="' + esc(g.time || '') + '"></div></div>' +
        '<label class="kh-label" for="mTitle">제목</label><input class="kh-input" id="mTitle" maxlength="50" value="' + esc(g.title || mailDevName(m.subject)) + '">' +
        '<div class="kh-trip-grid"><div><label class="kh-label" for="mPlace">장소 <span class="kh-soft">(있으면 출발 알림)</span></label><input class="kh-input" id="mPlace" maxlength="60" value="' + esc(g.place || '') + '"></div>' +
        '<div><label class="kh-label" for="mMin">길이</label><select class="kh-input" id="mMin">' + [30, 60, 90, 120, 180].map(function (n) {
          return '<option value="' + n + '"' + (n === (g.minutes || 60) ? ' selected' : '') + '>' + n + '분</option>'; }).join('') + '</select></div></div>' +
        '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="button" data-mgo="event" data-mid="' + id + '">넣기</button>' + back + '</div>' +
        '<p class="kh-soft kh-sum-sub">방문·회의 일정으로 넣고 시작 전에 폰으로 알려 드립니다. 장소가 있으면 주소를 확인해 출발 알림도 겁니다.</p>');
    };
    if (MODE === 'pc') api('/api/mail/guess', { id: m.id }).then(function (res) { fill((res && res.guess) || m.guess); }).catch(function () { fill(m.guess); });
    else fill(m.guess);
  }
  function mailGo(act, m, el) {
    var body = { id: m.id, action: act };
    if (act === 'reply') {
      var pick = document.querySelector('input[name="mStyle"]:checked');
      body.style = pick ? +pick.value : 0; body.docs = $('mDocs').checked; body.note = $('mNote').value;
    } else if (act === 'dev') {
      body.name = $('mDevName').value.trim();
      if (!body.name) { toast('개발 이름을 적어 주세요'); return; }
    } else if (act === 'event') {
      body.date = $('mDate').value; body.time = $('mTime').value; body.title = $('mTitle').value; body.place = $('mPlace').value; body.minutes = +$('mMin').value;
      if (!body.date || !body.time) { toast('날짜와 시간을 넣어 주세요'); return; }
    }
    if (el) el.disabled = true;
    api(MODE === 'pc' ? '/api/mail/action' : '/api/app/mail-action', body).then(function (res) {
      if (el) el.disabled = false;
      if (!res || !res.ok) { toast((res && res.error) || '하지 못했습니다'); return; }
      m.answer = act === 'reply' ? (body.docs ? 'reply_docs' : 'reply') : act;
      toast(res.message || '했습니다'); closeSheet(); render();
    }).catch(function () { if (el) el.disabled = false; toast('보내지 못했습니다'); });
  }

  /* ---------- 메일 요약 (이 화면에서 바로, Gemini 안 씀) ---------- */
  var MSUM_AUTO_FROM = /(no-?reply|donotreply|mailer|발신전용|newsletter|webmaster|알림)/i;
  var MSUM_AUTO_SUBJ = /(^\s*[\[(]\s*광고\s*[\])]|스팸\s*관리|뉴스레터|웹진|webzine|수신\s*거부|근태\s*알림|발신\s*전용)/i;
  var MSUM_NOTICE = /(공\s*지|웨비나|webinar|설문|세미나|콘테스트|공모|응모|모집|이벤트|시스템\s*점검)/i;
  var MSUM_TAGS = [
    ['긴급', 'red', /(긴급|급히|시급|ASAP|필독|오늘\s*중)/i],
    ['요청', 'amber', /(요청|부탁|요망|바랍니다|주시기|해\s*주세요|해\s*주십시오|협조|제출)/],
    ['회신', 'amber', /(회신|답변|답장|의견\s*(을\s*)?(주|부탁|요청))/],
    ['검토', 'beam', /(검토|리뷰|확인\s*(부탁|요청|바랍|해\s*주))/],
    ['결재', 'violet', /(결재|품의|기안|승인\s*요청)/],
    ['회의', 'beam', /(회의|미팅|meeting|참석|일정\s*(안내|공유|조율|변경))/i]
  ];
  var MSUM_DUE = /(\d{1,2}\s*[\/.]\s*\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일)\s*(\([월화수목금토일]\))?\s*(까지|마감|중|전)|(오늘|금일|내일|명일|이번\s*주|금주|차주|다음\s*주)\s*(중|까지|내)|(마감|기한|due)\s*[:：]?\s*(\d{1,2}\s*[\/.]\s*\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일)/i;
  function mailDay(m) { return String(m.date || '').slice(0, 10); }
  function msumAuto(m) { return MSUM_AUTO_FROM.test((m.email || '') + ' ' + (m.from || '')) || MSUM_AUTO_SUBJ.test(m.subject || ''); }
  function msumTopic(s) { return String(s || '').replace(/^\s*((re|fw|fwd|회신|답장|전달)\s*[:：]\s*|\[[^\]]{1,24}\]\s*)+/ig, '').replace(/\s+/g, ' ').trim(); }
  function msumScopes() {
    var t = today(), ti = iso(t), yi = iso(addDays(t, -1)), wi = iso(addDays(t, -6));
    var inbox = D().mails.filter(function (m) { return m.box !== 'SENT'; });
    var segName = { all: '전체', unread: '안 읽음', attach: '첨부' }[S.mail.seg] || '전체', q = S.mail.q.trim();
    return [
      { key: 'today', name: '오늘 받은 메일', sub: md(t), ask: md(t) + '에 받은', list: inbox.filter(function (m) { return mailDay(m) === ti; }) },
      { key: 'unread', name: '안 읽은 메일', sub: '받은 메일 중', ask: '안 읽은', list: inbox.filter(function (m) { return !m.seen; }) },
      { key: 'yesterday', name: '어제 받은 메일', sub: md(addDays(t, -1)), ask: md(addDays(t, -1)) + '에 받은', list: inbox.filter(function (m) { return mailDay(m) === yi; }) },
      { key: 'week', name: '최근 7일', sub: md(addDays(t, -6)) + '~' + md(t), ask: md(addDays(t, -6)) + '~' + md(t) + '에 받은', list: inbox.filter(function (m) { var d = mailDay(m); return d >= wi && d <= ti; }) },
      { key: 'attach', name: '첨부 있는 메일', sub: '받은 메일 중', ask: '첨부 있는 받은', list: inbox.filter(function (m) { return m.attach; }) },
      { key: 'view', name: '지금 목록 그대로', sub: segName + (q ? ' · "' + q + '"' : ''), ask: '메일 목록(' + segName + (q ? ', 검색 "' + q + '"' : '') + ')의', list: mailItems() }
    ];
  }
  function mailSumPick() {
    S.msum = null;
    var html = '<p class="kh-soft">제목과 앞 300자로 바로 정리합니다. Gemini는 쓰지 않습니다.</p><div class="kh-sum-opts">' + msumScopes().map(function (sc) {
      return '<button type="button" class="kh-sum-opt" data-msum="' + sc.key + '"' + (sc.list.length ? '' : ' disabled') + '><span class="kh-sum-opt-name">' + esc(sc.name) +
        '<span class="kh-sum-opt-sub">' + esc(sc.sub) + '</span></span><span class="kh-sum-opt-n">' + sc.list.length + '통</span></button>';
    }).join('') + '</div>';
    sheet('메일', '무엇을 요약할까요?', html);
  }
  function msumDigest(list) {
    var people = [], auto = [], notice = [];
    list.forEach(function (m) { (msumAuto(m) ? auto : MSUM_NOTICE.test(m.subject || '') ? notice : people).push(m); });
    var tagged = function (m) {
      var reply = /^\s*(re|회신|답장)\s*[:：]/i.test(m.subject || ''), text = (reply ? '' : (m.subject || '') + ' ') + (m.preview || ''), due = text.match(MSUM_DUE);
      var tags = MSUM_TAGS.filter(function (t) { return t[2].test(text); });
      return { m: m, tags: tags, due: due ? due[0].replace(/\s+/g, ' ').trim() : '', score: tags.length * 2 + (due ? 3 : 0) + (m.seen ? 0 : 2) + (m.attach ? 1 : 0) };
    };
    var items = people.map(tagged);
    var byDate = function (a, b) { return a.m.date < b.m.date ? 1 : a.m.date > b.m.date ? -1 : 0; };
    var first = items.filter(function (x) { return x.tags.length || x.due; }).sort(function (a, b) { return b.score - a.score || byDate(a, b); });
    var rest = items.filter(function (x) { return first.indexOf(x) < 0; }).sort(byDate);
    var topics = {}, order = [];
    people.forEach(function (m) {
      var k = msumTopic(m.subject).toLowerCase(); if (!k) return;
      if (!topics[k]) { topics[k] = { title: msumTopic(m.subject), mails: [] }; order.push(k); }
      topics[k].mails.push(m);
    });
    var threads = order.map(function (k) { return topics[k]; }).filter(function (t) { return t.mails.length > 1; }).sort(function (a, b) { return b.mails.length - a.mails.length; });
    var count = {};
    people.forEach(function (m) { var n = m.from || m.email || '?'; count[n] = (count[n] || 0) + 1; });
    var senders = Object.keys(count).map(function (n) { return [n, count[n]]; }).sort(function (a, b) { return b[1] - a[1]; });
    return { people: people, auto: auto, notice: notice.map(tagged).sort(byDate), first: first, rest: rest, threads: threads, senders: senders,
      unread: list.filter(function (m) { return !m.seen; }).length, attach: list.filter(function (m) { return m.attach; }).length };
  }
  function msumItem(x) {
    var m = x.m, chips = x.tags.map(function (t) { return '<span class="kh-chip kh-chip--' + t[1] + '">' + t[0] + '</span>'; });
    if (x.due) chips.push('<span class="kh-chip kh-chip--red">' + esc(x.due) + '</span>');
    if (m.attach) chips.push('<span class="kh-chip">첨부</span>');
    return '<li><button type="button" class="kh-sum-item" data-msum-mail="' + esc(m.id) + '"><span class="kh-sum-item-top"><b>' + esc(m.from || m.email) + '</b><span>' + esc(whenLabel(m.date)) + '</span>' +
      (m.seen ? '' : '<span class="kh-sum-new">안 읽음</span>') + '</span><span class="kh-sum-item-title">' + esc(m.subject) + '</span>' +
      (chips.length ? '<span class="kh-sum-tags">' + chips.join('') + '</span>' : '') + '</button></li>';
  }
  function mailSumShow(key) {
    var sc = msumScopes().filter(function (s) { return s.key === key; })[0]; if (!sc) return;
    var g = msumDigest(sc.list), n = sc.list.length;
    S.msum = key;
    var html = '<p class="kh-sum-lead">' + esc(sc.name) + ' ' + n + '통 — 사람이 보낸 메일 ' + g.people.length + '통' + (g.notice.length ? ', 공지·안내 ' + g.notice.length + '통' : '') + ', 알림·광고 ' + g.auto.length + '통</p>' +
      '<p class="kh-soft kh-sum-sub">안 읽음 ' + g.unread + ' · 첨부 ' + g.attach + ' · ' + (g.first.length ? '처리가 필요해 보이는 메일 ' + g.first.length + '통' : '따로 처리할 것은 안 보입니다') + '</p>';
    if (g.first.length) html += '<h4 class="kh-sum-h">먼저 볼 메일</h4><ul class="kh-sum-list">' + g.first.slice(0, 8).map(msumItem).join('') + '</ul>';
    if (g.notice.length) html += '<h4 class="kh-sum-h">공지·안내 ' + g.notice.length + '통</h4><ul class="kh-sum-list">' + g.notice.slice(0, 5).map(msumItem).join('') + '</ul>' +
      (g.notice.length > 5 ? '<p class="kh-soft kh-sum-sub">외 ' + (g.notice.length - 5) + '통</p>' : '');
    if (g.threads.length) html += '<h4 class="kh-sum-h">같은 주제로 여러 통</h4><ul class="kh-sum-text">' + g.threads.slice(0, 5).map(function (t) {
      var who = t.mails.map(function (m) { return m.from || m.email; }).filter(function (v, i, a) { return a.indexOf(v) === i; }).slice(0, 3).join(', ');
      return '<li>' + esc(t.title) + ' <span class="kh-soft">— ' + t.mails.length + '통, ' + esc(who) + '</span></li>';
    }).join('') + '</ul>';
    if (g.rest.length) html += '<h4 class="kh-sum-h">그 밖의 메일 ' + g.rest.length + '통</h4><ul class="kh-sum-list">' + g.rest.slice(0, 8).map(msumItem).join('') + '</ul>' +
      (g.rest.length > 8 ? '<p class="kh-soft kh-sum-sub">외 ' + (g.rest.length - 8) + '통은 메일 목록에서 보세요.</p>' : '');
    if (g.senders.length > 1) html += '<h4 class="kh-sum-h">보낸 사람</h4><p class="kh-sum-sub">' + g.senders.slice(0, 6).map(function (s) { return esc(s[0]) + ' ' + s[1] + '통'; }).join(' · ') + '</p>';
    if (g.auto.length) html += '<h4 class="kh-sum-h">알림·광고 ' + g.auto.length + '통</h4><p class="kh-soft kh-sum-sub">' + g.auto.slice(0, 5).map(function (m) { return esc(msumTopic(m.subject) || m.subject); }).join(' · ') + (g.auto.length > 5 ? ' 외' : '') + '</p>';
    html += '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="button" data-msum-claude="' + key + '">Claude에게 본문까지 정리 맡기기</button>' +
      '<button class="kh-btn" type="button" data-msum-pick>다른 범위</button></div>' +
      '<p class="kh-soft kh-sum-sub" id="msumNote">요약은 제목과 앞 300자로 이 화면에서 만들었습니다. Claude는 저장된 본문까지 읽고 다음 차례(평일 08:40·12:40·17:40)에 정리해 둡니다.</p>';
    sheet('메일 요약', sc.name + (sc.sub && sc.key !== 'view' ? ' (' + sc.sub + ')' : ''), html);
  }
  function mailSumClaude(key, btn) {
    var sc = msumScopes().filter(function (s) { return s.key === key; })[0]; if (!sc) return;
    var text = '클로드에게: 메일 요약 — ' + sc.ask + ' 메일 ' + sc.list.length + '통(' + iso(today()) + ' 기준). 메일 기록과 저장된 본문까지 읽고 한 줄 요약, 먼저 처리할 것(누가·무엇·언제까지), 주제별 정리, 내 할 일, 참고만 할 것으로. 알림·광고는 한 줄로.';
    btn.disabled = true;
    var p = MODE === 'pc' ? api('/api/chat', { message: text, history: [] }) : api('/api/app/chat', { message: text });
    p.then(function (res) {
      var note = $('msumNote'), msg = res && res.text ? res.text : (res && res.error) || '맡기지 못했습니다';
      if (note) note.textContent = msg; toast(MODE === 'pc' ? 'Claude에게 맡겼습니다' : 'PC로 보냈습니다');
    }).catch(function () { btn.disabled = false; toast('보내지 못했습니다'); });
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
  function kbs(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + 'MB' : Math.max(1, Math.round((n || 0) / 1024)) + 'KB'; }
  function renderMeet() {
    var list = D().meetings || [];
    $('meCount').textContent = list.length + '건';
    $('meList').innerHTML = list.map(function (m) {
      var sub = [m.recorded, m.length, m.audio ? '녹음 있음' : '', (m.actions || []).length ? '할 일 ' + m.actions.length : ''].filter(Boolean).join(' · ');
      return '<li class="kh-row" data-meet="' + esc(m.id) + '"><span class="kh-row-main"><span class="kh-row-title">' + esc(m.title) + '</span><span class="kh-row-sub">' + esc(sub) + '</span></span>' +
        '<span class="kh-row-side">' + (m.filled ? '<span class="kh-chip kh-chip--green">요약됨</span>' : '<span class="kh-chip kh-chip--amber">정리 전</span>') + '</span></li>';
    }).join('');
  }
  function meetSheet(id) {
    var m = (D().meetings || []).filter(function (x) { return x.id === id; })[0]; if (!m) return;
    var rows = [['일시', esc(m.recorded) + (m.length ? ' (' + esc(m.length) + ')' : '')]];
    if (m.place) rows.push(['장소', esc(m.place)]);
    if (m.attendees) rows.push(['참석자', esc(m.attendees)]);
    if (m.purpose) rows.push(['목적', esc(m.purpose)]);
    if (m.audio) rows.push(['녹음', esc(m.audio.name) + ' · ' + kbs(m.audio.size)]);
    var body = dl(rows);
    if (MODE === 'pc' && m.audio) body += '<audio class="kh-audio" controls preload="metadata"></audio>';
    body += '<div class="kh-ai"><h4 class="kh-sum-h">요약</h4>' + (m.summary ? sumHtml(m.summary) : '<p class="kh-soft">아직 정리 전입니다. Claude 작업 시간(평일 08:40·12:40·17:40)에 요약·결정·액션 아이템을 채웁니다.</p>') + '</div>';
    if (m.decisions) body += '<div class="kh-ai"><h4 class="kh-sum-h">결정 사항</h4>' + sumHtml(m.decisions) + '</div>';
    if ((m.actions || []).length) body += '<div class="kh-ai"><h4 class="kh-sum-h">액션 아이템</h4><ul class="kh-ai-ul">' + m.actions.map(function (a) {
      return '<li>' + (a.owner ? '[' + esc(a.owner) + '] ' : '') + esc(a.text) + (a.due ? ' (~' + esc(a.due) + ')' : '') + '</li>'; }).join('') + '</ul></div>';
    if (m.open && !/^-\s*없음\s*$/.test(m.open)) body += '<div class="kh-ai"><h4 class="kh-sum-h">미결 · 확인 필요</h4>' + sumHtml(m.open) + '</div>';
    if (m.next) body += '<div class="kh-ai"><h4 class="kh-sum-h">다음 일정</h4>' + sumHtml(m.next) + '</div>';
    body += '<form class="kh-meet-info" id="meInfoForm" hidden><p class="kh-soft">비워 두면 회의록에서 그 칸을 뺍니다. 요약은 사람이 넣은 칸을 바꾸지 않습니다.</p>' + infoFields('me', m) +
      '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="submit">저장</button></div></form>';
    var acts = '';
    if (MODE === 'pc') acts += '<a class="kh-btn kh-btn--primary" href="/hub/meeting/' + esc(m.id) + '" target="_blank" rel="noopener">회의록 전체 보기 (전사 포함)</a>';
    else {
      acts += m.view ? '<a class="kh-btn kh-btn--primary" href="/hub/file/m-' + esc(m.id) + '" target="_blank" rel="noopener">회의록 전체 보기</a><button class="kh-btn kh-btn--sm" type="button" data-fview="m-' + esc(m.id) + '">새로 올리기</button>'
        : '<button class="kh-btn kh-btn--primary" type="button" data-fview="m-' + esc(m.id) + '">회의록 전체 보기</button>';
      if (m.audio) acts += '<button class="kh-btn" type="button" data-maudio="m-' + esc(m.id) + '">녹음을 텔레그램으로 받기</button>';
    }
    acts += '<button class="kh-btn" type="button" id="meInfoEdit">회의 정보 고치기</button>';
    sheet('회의', m.title, body + '<div class="kh-actions">' + acts + '</div>');
    var au = $('khSheetBody').querySelector('.kh-audio');
    if (au) setTimeout(function () { au.src = '/hub/meeting/' + m.id + '/audio'; }, 340);
    $('meInfoEdit').addEventListener('click', function () { var f = $('meInfoForm'); f.hidden = !f.hidden; if (!f.hidden) { $('me_title').focus(); f.scrollIntoView({ block: 'nearest' }); } });
    $('meInfoForm').addEventListener('submit', function (ev) {
      ev.preventDefault();
      var now = infoValues('me'), info = {}, btn = this.querySelector('button[type=submit]');
      INFO_KEYS.forEach(function (k) { if (now[k] !== (m[k] || '')) info[k] = now[k]; });
      if (!now.title) { toast('회의 제목은 비울 수 없습니다'); return; }
      if (!Object.keys(info).length) { toast('바뀐 내용이 없습니다'); return; }
      btn.disabled = true;
      api('/api/app/meeting', { id: m.id, act: 'info', info: info }).then(function (res) {
        btn.disabled = false;
        if (!res || !res.ok) { toast((res && res.error) || '회의 정보를 바꾸지 못했습니다'); return; }
        INFO_KEYS.forEach(function (k) { if (k in info) m[k] = info[k]; }); renderMeet(); meetSheet(m.id); toast(res.message || '회의 정보를 고쳤습니다');
      }).catch(function () { btn.disabled = false; toast('연결할 수 없습니다'); });
    });
  }
  var INFO_KEYS = ['title', 'place', 'attendees', 'purpose'];
  var INFO_UI = { title: ['회의 제목', 60, '예: 협력사 긴급 회의'], place: ['장소', 80, '예: 2층 회의실, 화상'], attendees: ['참석자', 200, '예: 김성수, 박 과장, 협력사 2명'], purpose: ['목적 · 안건', 200, '예: 납기 지연 대응 협의'] };
  function infoFields(pre, v) {
    return INFO_KEYS.map(function (k) { var u = INFO_UI[k];
      return '<label class="kh-field"><span class="kh-soft">' + u[0] + '</span><input class="kh-input" id="' + pre + '_' + k + '" maxlength="' + u[1] + '" placeholder="' + esc(u[2]) + '" value="' + esc((v && v[k]) || '') + '"></label>'; }).join('');
  }
  function infoValues(pre) { var o = {}; INFO_KEYS.forEach(function (k) { var el = $(pre + '_' + k); o[k] = el ? el.value.replace(/\s+/g, ' ').trim() : ''; }); return o; }
  var REC = null;
  function recClock() { var s = Math.floor((Date.now() - REC.started) / 1000); return (s >= 3600 ? Math.floor(s / 3600) + ':' : '') + ('0' + Math.floor(s % 3600 / 60)).slice(-2) + ':' + ('0' + s % 60).slice(-2); }
  function recUi() {
    var bar = $('khRec'); bar.hidden = !REC;
    $('meRec').textContent = REC ? '녹음 중' : '지금 녹음';
    if (!REC) return;
    $('khRecText').textContent = (REC.stopping ? '저장 중 ' : '녹음 중 ') + recClock() + (REC.title ? ' · ' + REC.title : '') + (REC.failed > 2 ? ' · PC로 보내는 중 문제가 있습니다' : '');
    $('khRecStop').disabled = REC.stopping;
  }
  function recWarn(ev) { if (REC) { ev.preventDefault(); ev.returnValue = '녹음 중입니다'; return ev.returnValue; } }
  function recDone(msg) {
    if (REC) { clearInterval(REC.timer); REC.stream.getTracks().forEach(function (t) { t.stop(); }); }
    REC = null; window.removeEventListener('beforeunload', recWarn); recUi(); if (msg) toast(msg);
  }
  function recPump() {
    if (!REC || REC.busy) return;
    if (!REC.queue.length) {
      if (!REC.stopping || REC.finishing) return;
      REC.finishing = true;
      api('/api/meetings/rec', { act: 'finish', id: REC.id, title: REC.title }).then(function (res) {
        recDone(res && res.ok ? '녹음을 저장했습니다. PC가 받아 적어 회의록을 만듭니다' : ((res && res.error) || '녹음을 저장하지 못했습니다'));
        if (res && res.ok) setTimeout(load, 3000);
      }).catch(function () { REC.finishing = false; REC.failed++; setTimeout(recPump, 3000); });
      return;
    }
    REC.busy = true;
    var rd = new FileReader();
    rd.onload = function () {
      var b64 = String(rd.result).split(',')[1] || '';
      api('/api/meetings/rec', { act: 'chunk', id: REC.id, seq: REC.seq, b64: b64 }).then(function (res) {
        if (!REC) return;
        REC.busy = false;
        if (res && res.ok) { REC.seq = res.seq; REC.queue.shift(); REC.failed = 0; recPump(); }
        else { REC.failed++; if (res && typeof res.seq === 'number' && res.seq < REC.seq) REC.seq = res.seq; setTimeout(recPump, 3000); }
      }).catch(function () { if (!REC) return; REC.busy = false; REC.failed++; setTimeout(recPump, 3000); });
    };
    rd.readAsDataURL(REC.queue[0]);
  }
  function recStartPc(title, info) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) { toast('이 브라우저에서는 녹음할 수 없습니다. Chrome에서 허브를 여세요'); return; }
    var stream = null;
    navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: true } }).then(function (st) {
      stream = st;
      return api('/api/meetings/rec', { act: 'start', title: title, info: info || {} });
    }).then(function (res) {
      if (!res || !res.ok) throw new Error((res && res.error) || '녹음을 시작하지 못했습니다');
      var mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus'].filter(function (t) { return MediaRecorder.isTypeSupported(t); })[0];
      var mr = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 48000 } : undefined);
      REC = { id: res.id, mr: mr, stream: stream, seq: 0, queue: [], busy: false, started: Date.now(), title: title, stopping: false, finishing: false, failed: 0 };
      mr.ondataavailable = function (e) { if (REC && e.data && e.data.size) { REC.queue.push(e.data); recPump(); } };
      mr.onstop = function () { if (!REC) return; REC.stopping = true; recUi(); recPump(); };
      mr.start(15000);
      REC.timer = setInterval(recUi, 1000);
      window.addEventListener('beforeunload', recWarn);
      recUi(); closeSheet(); toast('녹음을 시작했습니다. 허브 창을 닫지 마세요');
    }).catch(function (e) {
      if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
      toast(e && e.name === 'NotAllowedError' ? '마이크를 쓸 수 없습니다. 주소창의 마이크 권한을 허용하세요' : e && e.name === 'NotFoundError' ? '이 PC에서 마이크를 찾지 못했습니다' : ((e && e.message) || '녹음을 시작하지 못했습니다'));
    });
  }
  function recStop() { if (REC && !REC.stopping) { REC.stopping = true; recUi(); try { REC.mr.stop(); } catch (e) { recPump(); } } }
  function recLink(kind, title) {
    var fall = encodeURIComponent(location.origin + '/?norec=1#meet');
    location.href = 'intent://' + kind + (kind === 'start' ? '?name=' + encodeURIComponent(title || '회의') : '') + '#Intent;scheme=autoreport-rec;package=com.autoreport.recorder;S.browser_fallback_url=' + fall + ';end';
  }
  function recSheet() {
    if (REC) { recStop(); return; }
    var pc = MODE === 'pc';
    sheet('회의', '지금 녹음', '<form id="recForm"><label class="kh-field"><span class="kh-soft">회의 제목</span><input class="kh-input" id="recTitle" maxlength="40" placeholder="예: 협력사 긴급 회의 (안 넣으면 \'회의\')"></label>' +
      '<details class="kh-rec-more"><summary>장소 · 참석자 · 목적 미리 넣기 (안 넣어도 됩니다)</summary>' + infoFields('rec', null).replace(/<label class="kh-field">.*?<\/label>/, '') + '</details>' +
      '<p class="kh-soft">' + (pc ? '이 PC의 마이크로 녹음합니다. 끝날 때까지 허브 창을 닫지 마세요. 끝나면 PC가 받아 적어 회의록을 만들고, 요약은 Claude가 채웁니다.'
        : "폰의 '회의 녹음' 앱이 열려 한 번 더 묻고 녹음합니다. 끝낼 때는 폰 알림의 [녹음 종료]나 아래 [녹음 종료]를 누르세요. 녹음은 PC로 넘어가 회의록이 됩니다.") + '</p>' +
      '<div class="kh-actions"><button class="kh-btn kh-btn--primary" type="submit">녹음 시작</button>' + (pc ? '' : '<button class="kh-btn" type="button" id="recStopLink">녹음 종료</button>') + '</div></form>');
    $('recForm').addEventListener('submit', function (ev) {
      ev.preventDefault();
      var title = $('recTitle').value.replace(/\s+/g, ' ').trim(), more = infoValues('rec'), info = {};
      ['place', 'attendees', 'purpose'].forEach(function (k) { if (more[k]) info[k] = more[k]; });
      if (pc) { recStartPc(title, info); return; }
      closeSheet();
      var go = function () { recLink('start', title); }, sent = false, done = function () { if (!sent) { sent = true; go(); } };
      if (!Object.keys(info).length) { go(); return; }
      api('/api/app/meeting', { act: 'pre', info: Object.assign({ title: title || '회의' }, info) }).then(done, done);
      setTimeout(done, 2500);
    });
    if (!pc) $('recStopLink').addEventListener('click', function () { closeSheet(); recLink('stop'); });
    $('recTitle').focus();
  }
  function sumHtml(t) {
    var out = [], list = false, rows = [];
    function flush() { if (list) { out.push('</ul>'); list = false; } if (rows.length) { out.push('<table class="kh-ai-t">' + rows.join('') + '</table>'); rows = []; } }
    String(t || '').split('\n').forEach(function (ln) {
      var s = ln.trim();
      if (/^\|/.test(s)) { if (list) { out.push('</ul>'); list = false; } if (!/^\|[\s:|-]+\|$/.test(s)) rows.push('<tr>' + s.replace(/^\||\|$/g, '').split('|').map(function (c) { return '<td>' + fmt(c.trim()) + '</td>'; }).join('') + '</tr>'); return; }
      if (rows.length) flush();
      if (!s || /^#\s/.test(s)) { flush(); return; }
      var h = /^#{2,4}\s+(.*)$/.exec(s);
      if (h) { flush(); out.push('<h5 class="kh-ai-h">' + fmt(h[1]) + '</h5>'); return; }
      var li = /^[-*]\s+(.*)$/.exec(s);
      if (li) { if (!list) { out.push('<ul class="kh-ai-ul">'); list = true; } out.push('<li>' + fmt(li[1]) + '</li>'); return; }
      flush(); out.push('<p>' + fmt(s) + '</p>');
    });
    flush();
    return out.join('');
  }
  function aiHtml(ai, small) {
    var a = ai || {}, body = '';
    if (a.status === 'done') body = small ? '<details><summary>AI 요약 보기</summary>' + sumHtml(a.text) + '</details>' : '<h4 class="kh-sum-h">AI 요약 <span class="kh-soft">Claude · ' + esc(String(a.at || '').replace('T', ' ').slice(5, 16)) + '</span></h4>' + sumHtml(a.text);
    else if (a.status === 'pending') body = '<p class="kh-soft">AI 요약: Claude가 ' + esc(a.next || '다음 작업 시간') + '쯤 요약합니다. 끝나면 텔레그램으로 알려 드립니다.</p>';
    else if (a.status === 'failed') body = '<p class="kh-warn">AI 요약을 하지 못했습니다: ' + esc(a.error || '') + '</p>';
    return body ? '<div class="kh-ai' + (small ? ' kh-ai--sm' : '') + '">' + body + '</div>' : '';
  }
  function fileBtns(id, ai, view, canRead, small) {
    if (!canRead) return '';
    var st = (ai || {}).status, sm = small ? ' kh-btn--sm' : '';
    var b = '<button class="kh-btn' + sm + '" type="button" data-fsum="' + esc(id) + '"' + (st === 'pending' ? ' disabled' : '') + '>' + (st === 'pending' ? '요약 대기 중' : st === 'done' ? '다시 요약' : 'AI 요약') + '</button>';
    if (MODE === 'cloud') b += view ? '<a class="kh-btn' + sm + (small ? '' : ' kh-btn--primary') + '" href="/hub/file/' + encodeURIComponent(id) + '" target="_blank" rel="noopener">폰에서 보기</a>'
      : '<button class="kh-btn' + sm + (small ? '' : ' kh-btn--primary') + '" type="button" data-fview="' + esc(id) + '">폰에서 보기</button>';
    return b;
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
    var canRead = f.source === 'folder' || (f.source === 'registry' && !f.missing);
    acts += fileBtns(f.id, f.ai, f.view, canRead);
    if (MODE === 'cloud' && f.view) acts += '<button class="kh-btn kh-btn--sm" type="button" data-fview="' + esc(f.id) + '">새로 올리기</button>';
    if (MODE === 'cloud' && !f.cloud_url && !canRead) acts += '<p class="kh-soft">파일은 PC에 있습니다. PC의 킴스 허브에서 열 수 있습니다.</p>';
    sheet(SRC[f.source], f.title, dl(rows) + aiHtml(f.ai) + '<div class="kh-actions">' + acts + '</div>');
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
  var RENDER = { home: renderHome, tasks: renderTasks, approvals: renderApprovals, projects: renderProjects, leave: renderLeave, dev: renderDev, calendar: renderCalendar, gantt: renderGantt, mail: renderMail, files: renderFiles, meet: renderMeet, chat: chatInit };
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
      ['tasks', 'events', 'mails', 'files', 'meetings'].forEach(function (k) { S.data[k] = S.data[k] || []; });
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
  /* 문서 보기: Claude 데스크톱 앱 안의 브라우저처럼 새 창이 막힌 곳에서도 열리도록 허브 안에서 연다 (2026-12-17). */
  var VIEW_RE = /^\/hub\/(?:prep|dev|doc|file|meeting)\//;
  function openViewer(href, label) {
    $('khViewerTitle').textContent = label || '문서';
    $('khViewerOut').setAttribute('href', href);
    var fr = $('khViewerFrame');
    fr.onload = function () { try { var d = fr.contentDocument; if (d && d.title) $('khViewerTitle').textContent = d.title; } catch (e) { /* 다른 출처 */ } };
    fr.src = href;
    $('khViewer').hidden = false;
  }
  function closeViewer() { $('khViewer').hidden = true; $('khViewerFrame').src = 'about:blank'; }
  document.addEventListener('click', function (ev) {
    var t = ev.target, el;
    if ((el = t.closest('[data-vclose]'))) { closeViewer(); return; }
    if ((el = t.closest('a[target="_blank"]')) && el.id !== 'khViewerOut' && MODE === 'pc' && VIEW_RE.test(el.getAttribute('href') || '')) {
      ev.preventDefault(); openViewer(el.getAttribute('href'), el.textContent.trim()); return;
    }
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
    if ((el = t.closest('[data-gjump]'))) { var gj = el.getAttribute('data-gjump').split('|'); ganttJump(gj[0], gj[1], gj[2]); return; }
    if ((el = t.closest('[data-gopen]'))) { var id = el.getAttribute('data-gopen'); S.gantt.open[id] = !S.gantt.open[id]; render(); return; }
    if ((el = t.closest('[data-task]'))) { taskSheet(el.getAttribute('data-task')); return; }
    if ((el = t.closest('[data-day]'))) { daySheet(el.getAttribute('data-day')); return; }
    if ((el = t.closest('[data-mact]'))) {
      var mam = mailById(el.getAttribute('data-mid')), mact = el.getAttribute('data-mact');
      if (!mam) { toast('메일을 찾지 못했습니다'); return; }
      if (mact === 'skip') { mailGo('skip', mam, el); return; }
      mailStep(mact, mam, el.getAttribute('data-docs') === '1'); return;
    }
    if ((el = t.closest('[data-attopen]'))) {
      el.disabled = true;
      api('/api/mail/attach-open', { id: el.getAttribute('data-attopen') }).then(function (res) { el.disabled = false; toast((res && (res.message || res.error)) || '열지 못했습니다'); });
      return;
    }
    if ((el = t.closest('[data-mgo]'))) { var mgm = mailById(el.getAttribute('data-mid')); if (mgm) mailGo(el.getAttribute('data-mgo'), mgm, el); return; }
    if ((el = t.closest('[data-mback]'))) { closeSheet(); return; }
    if ((el = t.closest('[data-mail-sum],[data-msum-pick]'))) { mailSumPick(); return; }
    if ((el = t.closest('[data-msum]'))) { mailSumShow(el.getAttribute('data-msum')); return; }
    if ((el = t.closest('[data-msum-claude]'))) { mailSumClaude(el.getAttribute('data-msum-claude'), el); return; }
    if ((el = t.closest('[data-msum-back]'))) { mailSumShow(S.msum); return; }
    if ((el = t.closest('[data-msum-mail]'))) {
      var mid = el.getAttribute('data-msum-mail'), mm = D().mails.filter(function (x) { return x.id === mid; })[0], back = S.msum;
      closeSheet();
      S.mail.sel = mid; S.mail.seg = 'all'; S.mail.q = ''; if ($('mSearch')) $('mSearch').value = '';
      if (location.hash !== '#mail') location.hash = '#mail';
      var at = mailItems().map(function (x) { return x.id; }).indexOf(mid); if (at >= 0) S.mail.page = Math.floor(at / perPage($('mList')));
      if (getComputedStyle($('mReader')).display === 'none' && mm) sheet(mm.from, mm.subject, mailHtml(mm).replace(/<h3>[\s\S]*?<\/h3>/, '') +
        (back ? '<div class="kh-actions"><button class="kh-btn" type="button" data-msum-back>요약으로 돌아가기</button></div>' : ''));
      render(); return;
    }
    if ((el = t.closest('[data-mail]'))) {
      S.mail.sel = el.getAttribute('data-mail');
      var m = D().mails.filter(function (x) { return x.id === S.mail.sel; })[0];
      if (getComputedStyle($('mReader')).display === 'none' && m) sheet(m.from, m.subject, mailHtml(m).replace(/<h3>[\s\S]*?<\/h3>/, ''));
      render(); return;
    }
    if ((el = t.closest('[data-file]'))) { fileSheet(el.getAttribute('data-file')); return; }
    if ((el = t.closest('[data-meet]'))) { meetSheet(el.getAttribute('data-meet')); return; }
    if ((el = t.closest('[data-maudio]'))) {
      var mab = el; mab.disabled = true;
      api('/api/app/file', { id: el.getAttribute('data-maudio'), act: 'audio' }).then(function (res) { toast((res && (res.message || res.error)) || '요청하지 못했습니다'); if (!(res && res.ok)) mab.disabled = false; })
        .catch(function () { mab.disabled = false; toast('연결할 수 없습니다'); });
      return;
    }
    if ((el = t.closest('[data-fsum]')) || (el = t.closest('[data-fview]'))) {
      var fact = el.hasAttribute('data-fsum') ? 'summary' : 'view', fbtn = el;
      fbtn.disabled = true;
      api('/api/app/file', { id: el.getAttribute(fact === 'summary' ? 'data-fsum' : 'data-fview'), act: fact }).then(function (res) {
        toast((res && (res.message || res.error)) || '맡기지 못했습니다');
        if (res && res.ok) { if (fact === 'summary') fbtn.textContent = '요약 대기 중'; load(); } else fbtn.disabled = false;
      }).catch(function (e) { fbtn.disabled = false; toast(e && e.login ? '다시 로그인해 주세요' : '연결할 수 없습니다'); });
      return;
    }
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
      var dsid = el.getAttribute('data-dev-stage'), dstage = el.getAttribute('data-stage');
      api(MODE === 'pc' ? '/api/dev/' + dsid + '/stage' : '/api/app/dev-stage', { id: dsid, stage: dstage }).then(function (res) { toast(res.ok ? '다시 만들도록 맡겼습니다' : (res.error || '맡기지 못했습니다')); if (res.ok) { closeSheet(); load(); } });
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
    if ((el = t.closest('[data-trip-lookup]'))) {
      var lid = el.getAttribute('data-trip-lookup'), lx = (leaveData().items || []).filter(function (r) { return r.id === lid; })[0];
      el.disabled = true; el.textContent = '주소 찾는 중…';
      api('/api/trips/lookup', tripForm()).then(function (res) {
        el.disabled = false; el.textContent = '주소 확인';
        if (!res.ok) { toast(res.error || '주소를 찾지 못했습니다'); return; }
        $('tripConfirm').innerHTML = tripConfirmHtml(lid, lx ? lx.date : '', res.points || []) +
          (res.kakao_error || res.portal_error ? '<p class="kh-soft kh-sum-sub">카카오 장소 검색을 못 써서 OpenStreetMap으로 찾았습니다 (' + esc(res.kakao_error || res.portal_error) + ').</p>' : '');
        $('tripActs').hidden = true;
        $('tripConfirm').scrollIntoView({ block: 'nearest' });
      }).catch(function () { el.disabled = false; el.textContent = '주소 확인'; toast('보내지 못했습니다'); });
      return;
    }
    if ((el = t.closest('[data-trip-lookup-cancel]'))) { $('tripConfirm').innerHTML = ''; $('tripActs').hidden = false; $('tripPlace').focus(); return; }
    if ((el = t.closest('[data-trip-route]'))) {
      var trid = el.getAttribute('data-trip-route'), body = tripForm(), label = el.textContent;
      body.id = trid; body.date = el.getAttribute('data-date');
      if (el.getAttribute('data-confirmed')) body.confirmed = (S.tripPts || []).map(function (p, i) {
        var pick = document.querySelector('input[name="tripPt' + i + '"]:checked'), c = (p.candidates || [])[pick ? +pick.value : 0];
        return c ? { query: p.query, lat: c.lat, lon: c.lon, label: c.label, via: c.via } : null;
      });
      el.disabled = true; el.textContent = '경로 찾는 중…';
      api('/api/trips/route', body).then(function (res) {
        if (!res.ok) { el.disabled = false; el.textContent = label; toast(res.error || '경로를 찾지 못했습니다'); return; }
        toast(res.warning || ('유류비 ' + (res.trip.cost != null ? won(res.trip.cost) + '원' : '계산') + ', 캡처를 저장했습니다'));
        api('/api/app/leave?year=' + (S.leave.year || leaveData().year || today().getFullYear())).then(function (r2) { if (r2.leave && r2.leave.year) { S.leave.year = r2.leave.year; S.leave.data = r2.leave; leaveSheet(trid); render(); } });
      }).catch(function () { el.disabled = false; el.textContent = label; toast('보내지 못했습니다'); });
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
    if (ev.key === 'Escape' && !$('khViewer').hidden) { closeViewer(); return; }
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
  $('meRec').addEventListener('click', recSheet);
  $('gPick').addEventListener('click', ganttPickSheet);
  $('khRecStop').addEventListener('click', recStop);
  if (/[?&]norec=1/.test(location.search)) { setTimeout(function () { toast("폰에 새 '회의 녹음' 앱이 없습니다. PC 허브에서 USB로 다시 설치하세요"); }, 800); try { history.replaceState(null, '', location.pathname + location.hash); } catch (e) {} }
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
