import { HEAD } from "./head.js";
import { changeDetail, escapeHtml } from "./telegram.js";

export const HEAD_LINKS = [
  '<link rel="icon" type="image/svg+xml" href="/icon.svg">',
  '<link rel="apple-touch-icon" href="/apple-touch-icon.png">',
  '<link rel="manifest" href="/manifest.webmanifest">',
  '<meta name="theme-color" content="#12343b">',
  '<meta name="robots" content="noindex, nofollow">',
].join("\n  ");

const LOGO = '<svg class="hub-logo" viewBox="0 0 256 256" aria-hidden="true"><rect class="hub-logo-bg" x="8" y="8" width="240" height="240" rx="56"/><rect class="hub-logo-dot" x="150" y="40" width="66" height="66" rx="20"/><path class="hub-logo-k" d="M83.5 189H105.5V158.1L119.9 139.6L148.4 189H172.5L133 122.3L166.6 79H142.3L105.9 126.8H105.5V79H83.5Z"/></svg>';

function topBar(title, sub) {
  return `<header class="portal-top"><div class="portal-top-row"><div class="portal-brand">${LOGO}<div><h1 class="hub-title">${escapeHtml(title)}</h1>${sub ? `<p class="hub-sub">${escapeHtml(sub)}</p>` : ""}</div></div></div></header>`;
}

function page(title, body) {
  const head = HEAD.replace("<title>업무 승인</title>", `<title>${escapeHtml(title)}</title>`).replace("</head>", `  ${HEAD_LINKS}\n</head>`);
  return `${head}\n${body}\n</html>`;
}

export function messagePage(title, message, tone = "info") {
  return page(title, `<body class="portal-body">
${topBar(title, "")}
<main class="portal-main portal-main--single"><section class="portal-card portal-card--fit portal-card--${tone}"><p class="portal-message">${message}</p></section></main>
</body>`);
}

export function loginNeededPage() {
  return messagePage(
    "로그인이 필요합니다",
    "이 포털은 본인만 열 수 있습니다. PC 킴스 허브의 <b>폰 링크</b> 버튼을 누르거나, 텔레그램 봇에 <code>/link</code>를 보내 받은 링크로 다시 여세요. 링크는 12시간 동안 유효합니다.",
    "warn",
  );
}

export function actConfirmPage(change, decision, actionUrl) {
  const approve = decision === "approve";
  const verb = approve ? "승인" : "거절";
  const body = `<body class="portal-body">
${topBar(`Jira 변경 ${verb}`, "버튼을 누르면 바로 처리됩니다")}
<main class="portal-main portal-main--single">
  <section class="portal-card portal-card--fit">
    <div class="portal-ticket">
      <div class="portal-ticket-meta"><span class="portal-ticket-key">${escapeHtml(change.issue_key)}</span></div>
      <div class="portal-ticket-title">${escapeHtml(change.summary)}</div>
      <div class="portal-ticket-change">${escapeHtml(changeDetail(change))}</div>
      <form method="post" action="${escapeHtml(actionUrl)}" class="portal-actions portal-actions--single">
        <button type="submit" class="hub-btn portal-btn ${approve ? "hub-btn--ok" : "portal-btn--danger"}">${verb}하기</button>
      </form>
    </div>
  </section>
</main>
</body>`;
  return page(`Jira 변경 ${verb}`, body);
}

const METRICS = [
  ["commits", "커밋", "건"],
  ["decided", "승인·거절 처리", "건"],
  ["tokens", "Gemini 토큰", ""],
];

function bars(days, field) {
  const w = 300, h = 64, gap = 2;
  const max = Math.max(1, ...days.map((d) => d[field]));
  const bw = days.length ? (w - gap * (days.length - 1)) / days.length : w;
  return `<svg class="portal-metric-chart" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="최근 ${days.length}일">${days.map((d, i) => {
    const bh = d[field] ? Math.max(2, Math.round((d[field] / max) * (h - 2))) : 0;
    return `<rect class="portal-metric-bar${i === days.length - 1 ? " portal-metric-bar--today" : ""}" x="${(i * (bw + gap)).toFixed(1)}" y="${h - bh}" width="${bw.toFixed(1)}" height="${bh}"><title>${escapeHtml(d.date)} ${d[field]}</title></rect>`;
  }).join("")}</svg>`;
}

export function metricsPage(days, at) {
  const fmt = (n) => Number(n).toLocaleString("ko-KR");
  const cards = days.length ? METRICS.map(([field, label, unit]) => {
    const total = days.reduce((s, d) => s + d[field], 0);
    const week = days.slice(-7).reduce((s, d) => s + d[field], 0);
    return `<section class="portal-card portal-card--fit portal-metric"><div class="hub-card-head"><h2 class="hub-card-title">${label}</h2><span class="hub-card-meta">${days.length}일 ${fmt(total)}${unit}</span></div>
  <div class="portal-metric-num">${fmt(days[days.length - 1][field])}${unit}<span class="portal-metric-sub">오늘, 최근 7일 ${fmt(week)}${unit}</span></div>${bars(days, field)}
  <div class="portal-metric-axis"><span>${escapeHtml(days[0].date.slice(5))}</span><span>${escapeHtml(days[days.length - 1].date.slice(5))}</span></div></section>`;
  }).join("\n") : '<section class="portal-card portal-card--fit"><p class="portal-message">PC가 아직 지표를 올리지 않았습니다.</p></section>';
  return page("업무 지표", `<body class="portal-body portal-body--scroll">
${topBar("업무 지표", at ? `PC 동기화 ${new Date(at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })}` : "")}
<main class="portal-main portal-main--single">${cards}<a class="hub-btn portal-btn portal-back" href="/">승인 화면으로</a></main>
</body>`);
}

export function portalPage() {
  return page("업무 승인", `<body class="portal-body">
<header class="portal-top">
  <div class="portal-top-row"><div class="portal-brand">${LOGO}<div><h1 class="hub-title">업무 승인</h1><p class="hub-sub" id="sub">불러오는 중</p></div></div></div>
  <div class="portal-kpis" id="kpis" aria-label="오늘 상태"></div>
</header>
<main class="portal-main">
  <section class="portal-card portal-card--fit portal-card--pending" aria-labelledby="pendingTitle">
    <div class="hub-card-head"><h2 class="hub-card-title" id="pendingTitle"><button type="button" class="portal-focus" data-focus="pending" aria-pressed="false" title="이 칸만 크게 보기">승인 대기</button></h2><span class="hub-card-meta">승인하면 PC가 Jira에 반영합니다</span></div>
    <div class="hub-scroll" id="pending"></div>
  </section>
  <section class="portal-card portal-card--grow portal-card--today" aria-labelledby="todayTitle">
    <div class="hub-card-head"><h2 class="hub-card-title" id="todayTitle"><button type="button" class="portal-focus" data-focus="today" aria-pressed="false" title="이 칸만 크게 보기">오늘 할 일</button></h2><span class="hub-card-meta" id="todayMeta"></span></div>
    <div class="hub-scroll" id="today"></div>
  </section>
  <section class="portal-card portal-card--fit portal-card--ask" aria-labelledby="askTitle">
    <div class="hub-card-head"><h2 class="hub-card-title" id="askTitle"><button type="button" class="portal-focus" data-focus="ask" aria-pressed="false" title="이 칸만 크게 보기">질문</button></h2><span class="hub-card-meta">PC가 조회만 해서 답합니다</span></div>
    <form class="portal-ask-form" id="askForm" autocomplete="off">
      <input class="hub-chat-input" id="askInput" name="q" maxlength="300" placeholder="예: GreencoreMaster 이번 주 어때?" aria-label="질문">
      <button type="submit" class="hub-btn hub-btn--ok portal-btn portal-ask-send">묻기</button>
    </form>
    <div class="hub-scroll portal-qa-list" id="answers"></div>
  </section>
</main>
<footer class="portal-foot" id="foot"></footer>
<div class="hub-toast" id="toast" role="status" aria-live="polite"></div>
<script>
(function () {
  function $(id) { return document.getElementById(id); }
  function setFocus(which) {
    var main = document.querySelector('.portal-main');
    if (which) main.setAttribute('data-focus', which); else main.removeAttribute('data-focus');
    document.querySelectorAll('.portal-focus').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-focus') === which)); b.title = b.getAttribute('data-focus') === which ? '두 칸 모두 보기' : '이 칸만 크게 보기'; });
    try { if (which) localStorage.setItem('portalFocus', which); else localStorage.removeItem('portalFocus'); } catch (e) {}
  }
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('.portal-focus'); if (!b) return;
    var which = b.getAttribute('data-focus');
    setFocus(document.querySelector('.portal-main').getAttribute('data-focus') === which ? '' : which);
  });
  try { var saved = localStorage.getItem('portalFocus'); if (saved === 'pending' || saved === 'today' || saved === 'ask') setFocus(saved); } catch (e) {}
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function ago(iso) {
    if (!iso) return '-';
    var m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
    if (m < 1) return '방금'; if (m < 60) return m + '분 전'; var h = Math.round(m / 60); if (h < 48) return h + '시간 전'; return Math.round(h / 24) + '일 전';
  }
  function md(s) { return s ? (+s.slice(5, 7)) + '/' + (+s.slice(8, 10)) : '?'; }
  function toast(msg) { var t = $('toast'); t.textContent = msg; t.classList.add('hub-toast--show'); clearTimeout(toast._t); toast._t = setTimeout(function () { t.classList.remove('hub-toast--show'); }, 2800); }
  function chip(text, tone) { return '<span class="hub-chip' + (tone ? ' hub-chip--' + tone : '') + '">' + esc(text) + '</span>'; }
  function change(c) {
    if (c.kind === 'suggestion') {
      var when = (c.start_date || c.end_date) ? md(c.start_date) + '–' + md(c.end_date) : '';
      return esc(c.label || '제안') + (when ? ', <b>' + esc(when) + '</b>' : '');
    }
    return c.type === 'complete' ? '<b>완료</b>로 바꾸기' : '마감 ' + esc(md(c.current_end)) + ' → <b>' + esc(md(c.end_date)) + '</b>';
  }
  var BUCKET = { overdue: ['지연', 'hub-item--overdue'], today: ['오늘 마감', 'hub-item--today'], week: ['이번 주', ''] };
  function render(d) {
    var b = d.brief || {}; var k = b.kpis || {}; var pend = d.pending || [];
    var kpis = [['지연', k.overdue, k.overdue > 0 ? 'red' : ''], ['오늘 마감', k.due_today, k.due_today > 0 ? 'amber' : ''], ['진행 중', k.in_progress, k.in_progress > 0 ? 'beam' : ''], ['승인 대기', pend.length, pend.length > 0 ? 'amber' : '']];
    $('kpis').innerHTML = kpis.map(function (x) {
      return '<div class="hub-kpi' + (x[2] ? ' hub-kpi--' + x[2] : '') + '"><span class="portal-kpi-top"><span class="hub-lamp" aria-hidden="true"></span><span class="hub-kpi-label">' + esc(x[0]) + '</span></span><span class="hub-kpi-num">' + esc(x[1] == null ? '-' : x[1]) + '</span></div>';
    }).join('');
    $('sub').textContent = d.brief_at ? 'PC와 ' + ago(d.brief_at) + ' 동기화' : 'PC와 아직 동기화되지 않았습니다';
    $('pending').innerHTML = pend.length ? pend.map(function (c) {
      var approve = c.approvable ? '<button class="hub-btn portal-btn hub-btn--ok" data-id="' + esc(c.id) + '" data-d="approve">승인</button>'
        : '<button class="hub-btn portal-btn" disabled title="품질 조건을 PC 대시보드에서 보완해야 합니다">PC에서 보완</button>';
      var meta = '<span class="portal-ticket-key">' + esc(c.issue_key === 'NEW' ? '새 작업' : c.issue_key) + '</span>' +
        (c.kind === 'suggestion' ? chip('작업 제안', '') : chip('일정 변경', '')) + (c.project ? chip(c.project, '') : '');
      return '<div class="portal-ticket"><div class="portal-ticket-meta">' + meta + '</div>' +
        '<div class="portal-ticket-title">' + esc(c.summary) + '</div><div class="portal-ticket-change">' + change(c) + '</div>' +
        '<div class="portal-actions">' + approve + '<button class="hub-btn portal-btn portal-btn--danger" data-id="' + esc(c.id) + '" data-d="reject">거절</button></div></div>';
    }).join('') : '<p class="hub-empty">승인할 변경이 없습니다.</p>';
    var today = b.today || [];
    $('todayMeta').textContent = today.length ? today.length + '건' : '';
    $('today').innerHTML = today.length ? '<ul class="hub-list">' + today.map(function (t) {
      var bk = BUCKET[t.bucket] || ['', ''];
      return '<li class="hub-item ' + bk[1] + '"><span class="hub-item-key">' + esc(t.key) + '</span><span class="hub-item-text">' + esc(t.summary) +
        '<span class="hub-item-sub">' + esc(bk[0]) + ', ' + esc(md(t.end)) + ' 마감</span></span><span></span></li>';
    }).join('') + '</ul>' : '<p class="hub-empty">이번 주에 마감되는 작업이 없습니다.</p>';
    var qs = d.questions || [];
    $('answers').innerHTML = qs.length ? qs.map(function (q) {
      var wait = q.by !== 'pc';
      return '<div class="portal-qa' + (wait ? ' portal-qa--wait' : '') + '"><div class="portal-qa-q">' + esc(q.q) + '</div>' +
        '<p class="portal-qa-a">' + esc(q.answer || '') + '</p><div class="portal-qa-meta">' + (wait ? '요약본 답, PC 답 기다리는 중' : 'PC 답, ' + ago(q.answered_at)) + '</div></div>';
    }).join('') : '<p class="hub-empty">프로젝트 진행, 오늘 할 일, 지연 작업, 연차를 물어볼 수 있습니다.</p>';
    askWaiting = qs.some(function (q) { return q.by !== 'pc'; });
    var r = b.refresh || {};
    $('foot').innerHTML = esc((r.ok === false ? 'Jira 갱신 실패: ' + (r.error || '') + '. ' : '') + (d.telegram ? '텔레그램 연결됨' : '텔레그램은 연결되지 않았습니다')) +
      ' · <a class="portal-foot-link" href="/metrics">지표 30일</a>';
  }
  function load() {
    return fetch('/api/portal/data', { cache: 'no-store', credentials: 'same-origin' }).then(function (r) {
      if (r.status === 401) { location.reload(); throw new Error('auth'); }
      return r.json();
    }).then(render).catch(function () { $('sub').textContent = '불러오지 못했습니다. 잠시 뒤 다시 시도합니다'; });
  }
  document.addEventListener('click', function (e) {
    var btn = e.target.closest('button[data-id]');
    if (!btn) return;
    var buttons = btn.parentNode.querySelectorAll('button'); buttons.forEach(function (x) { x.disabled = true; });
    var approving = btn.getAttribute('data-d') === 'approve';
    fetch('/api/portal/decide', { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ id: btn.getAttribute('data-id'), decision: btn.getAttribute('data-d') }) })
      .then(function (r) { return r.json(); })
      .then(function (res) { toast(res.ok ? (approving ? '승인했습니다. PC가 곧 Jira에 반영합니다.' : '거절했습니다.') : (res.error || '처리하지 못했습니다')); return load(); })
      .catch(function () { toast('처리하지 못했습니다'); buttons.forEach(function (x) { x.disabled = false; }); });
  });
  var askWaiting = false;
  $('askForm').addEventListener('submit', function (e) {
    e.preventDefault();
    var input = $('askInput'); var q = input.value.trim(); if (!q) return;
    var send = e.target.querySelector('button'); send.disabled = true;
    fetch('/api/portal/ask', { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ question: q }) })
      .then(function (r) { return r.json(); })
      .then(function (res) { if (res.ok) { input.value = ''; } else { toast(res.error || '묻지 못했습니다'); } return load(); })
      .catch(function () { toast('묻지 못했습니다'); })
      .then(function () { send.disabled = false; });
  });
  load(); setInterval(load, 60000);
  setInterval(function () { if (askWaiting && !document.hidden) load(); }, 15000);
})();
</script>
</body>`);
}
