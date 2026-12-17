import { makeSessionCookie, nowSeconds, readCookie, sign, timingSafeEqual, verify, verifyAccessJwt, verifySessionCookie } from "./crypto.js";
import { ICON_PNGS, ICON_SVG } from "./icons.js";
import { APP_HTML } from "./app.js";
import { HEAD_LINKS, actConfirmPage, loginNeededPage, messagePage, metricsPage, portalPage } from "./pages.js";
import { changeKeyboard, changeMessage, escapeHtml, telegramCall } from "./telegram.js";

const SESSION_COOKIE = "ar_s";
const SESSION_HOURS = 24 * 14;
const LINK_HOURS = 12;
const ID_RE = /^[0-9a-z]{12}$/;
const KEY_RE = /^[A-Z][A-Z0-9_]+-[0-9]+$/;
const TARGET_RE = /^([A-Z][A-Z0-9_]*(-[0-9]+)?|NEW)$/;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const DECISIONS = { approve: "approved", reject: "rejected" };
const SECURITY_HEADERS = {
  "x-content-type-options": "nosniff",
  "referrer-policy": "no-referrer",
  "x-frame-options": "DENY",
  "cache-control": "no-store",
};

function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json; charset=utf-8", ...SECURITY_HEADERS, ...extra } });
}

function html(body, status = 200, extra = {}) {
  return new Response(body, { status, headers: { "content-type": "text/html; charset=utf-8", ...SECURITY_HEADERS, ...extra } });
}

const MANIFEST = {
  name: "킴스 허브",
  short_name: "킴스 허브",
  description: "할 일·일정·간트·메일·내 파일을 한 곳에서",
  lang: "ko",
  start_url: "/",
  scope: "/",
  display: "standalone",
  background_color: "#f5efe4",
  theme_color: "#12343b",
  icons: [
    { src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
    { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
    { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    { src: "/icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" },
  ],
};

function staticAsset(path) {
  const cache = { "cache-control": "public, max-age=86400", "x-content-type-options": "nosniff" };
  if (path === "/icon.svg") return new Response(ICON_SVG, { headers: { "content-type": "image/svg+xml", ...cache } });
  if (path === "/manifest.webmanifest") return new Response(JSON.stringify(MANIFEST), { headers: { "content-type": "application/manifest+json", ...cache } });
  const name = path === "/favicon.ico" ? "icon-192.png" : path.slice(1);
  const b64 = ICON_PNGS[name];
  if (!b64) return null;
  return new Response(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)), { headers: { "content-type": "image/png", ...cache } });
}

async function sessionHeader(env) {
  const cookie = await makeSessionCookie(env.SIGNING_SECRET, SESSION_HOURS);
  return `${SESSION_COOKIE}=${cookie.value}; Max-Age=${cookie.maxAge}; Path=/; HttpOnly; Secure; SameSite=Lax`;
}

function isoNow() {
  return new Date().toISOString();
}

function clip(value, max) {
  return String(value ?? "").slice(0, max);
}

async function readJson(request) {
  try {
    return await request.json();
  } catch {
    return null;
  }
}

function pcAuthorized(request, env) {
  const header = request.headers.get("authorization") || "";
  return Boolean(env.PC_SECRET) && header.startsWith("Bearer ") && timingSafeEqual(header.slice(7), env.PC_SECRET);
}

async function isHuman(request, env) {
  const accessToken = request.headers.get("cf-access-jwt-assertion");
  if (accessToken && (await verifyAccessJwt(accessToken, env.ACCESS_TEAM_DOMAIN, env.ACCESS_AUD))) return true;
  return verifySessionCookie(env.SIGNING_SECRET, readCookie(request, SESSION_COOKIE));
}

function sameOrigin(request) {
  const origin = request.headers.get("origin");
  return !origin || origin === new URL(request.url).origin;
}

async function getState(env, key) {
  const row = await env.DB.prepare("SELECT v FROM state WHERE k = ?").bind(key).first();
  if (!row) return null;
  try {
    return JSON.parse(row.v);
  } catch {
    return null;
  }
}

async function setState(env, key, value) {
  await env.DB.prepare("INSERT INTO state (k, v, updated_at) VALUES (?, ?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at")
    .bind(key, JSON.stringify(value), isoNow())
    .run();
}

async function getChange(env, id) {
  return env.DB.prepare("SELECT * FROM changes WHERE id = ?").bind(id).first();
}

export async function loginLink(env, origin, hours = LINK_HOURS) {
  const exp = nowSeconds() + Math.round(hours * 3600);
  const sig = await sign(env.SIGNING_SECRET, "login", [], exp);
  return `${origin}/login?exp=${exp}&sig=${sig}`;
}

async function telegramChatId(env) {
  if (env.TELEGRAM_CHAT_ID) return String(env.TELEGRAM_CHAT_ID);
  const paired = await getState(env, "telegram_chat");
  return paired && paired.chat_id ? String(paired.chat_id) : "";
}

async function telegramNotifyNew(env, origin, change) {
  const chatId = await telegramChatId(env);
  if (!chatId || !env.TELEGRAM_BOT_TOKEN) return;
  const res = await telegramCall(env, "sendMessage", {
    chat_id: chatId,
    text: changeMessage(change),
    parse_mode: "HTML",
    reply_markup: changeKeyboard(change, await loginLink(env, origin)),
  });
  if (res.ok && res.result) {
    await env.DB.prepare("UPDATE changes SET tg_message_id = ? WHERE id = ?").bind(res.result.message_id, change.id).run();
  }
}

async function telegramRefresh(env, id) {
  const change = await getChange(env, id);
  if (!change || !change.tg_message_id || !env.TELEGRAM_BOT_TOKEN) return;
  const chatId = await telegramChatId(env);
  if (!chatId) return;
  await telegramCall(env, "editMessageText", {
    chat_id: chatId,
    message_id: change.tg_message_id,
    text: changeMessage(change),
    parse_mode: "HTML",
    reply_markup: changeKeyboard(change, ""),
  });
}

export async function decide(env, id, decision, via) {
  const status = DECISIONS[decision];
  if (!status || !ID_RE.test(id)) return { ok: false, error: "잘못된 요청" };
  if (decision === "approve") {
    const current = await getChange(env, id);
    if (current && current.status === "pending" && !current.approvable) return { ok: false, error: "PC에서 보완한 뒤 승인할 수 있는 제안입니다", change: current };
  }
  const result = await env.DB.prepare("UPDATE changes SET status = ?, decided_at = ?, decided_via = ? WHERE id = ? AND status = 'pending'")
    .bind(status, isoNow(), via, id)
    .run();
  const change = await getChange(env, id);
  if (!change) return { ok: false, error: "요청을 찾을 수 없습니다" };
  if (!result.meta || result.meta.changes !== 1) return { ok: false, error: "이미 처리된 요청입니다", change };
  return { ok: true, change };
}

function sanitizeChange(raw) {
  if (!raw || typeof raw !== "object") return null;
  const id = clip(raw.id, 12);
  const kind = raw.kind === "suggestion" ? "suggestion" : "change";
  const key = clip(raw.key, 40).toUpperCase() || (kind === "suggestion" ? "NEW" : "");
  const type = kind === "suggestion" ? "suggestion" : raw.type === "complete" ? "complete" : raw.type === "dates" ? "dates" : "";
  if (!ID_RE.test(id) || !type || !(kind === "suggestion" ? TARGET_RE.test(key) : KEY_RE.test(key))) return null;
  const date = (value) => (DATE_RE.test(String(value || "")) ? String(value) : "");
  return {
    id,
    kind,
    issue_key: key,
    type,
    summary: clip(raw.summary, 200),
    start_date: date(raw.start),
    end_date: date(raw.end),
    current_end: date(raw.current_end),
    label: clip(raw.label, 40),
    project: clip(raw.project, 60),
    revision: clip(raw.revision, 80),
    approvable: kind === "suggestion" ? (raw.approvable === false ? 0 : 1) : 1,
    status: ["pending", "approved", "rejected", "failed"].includes(raw.status) ? raw.status : "pending",
  };
}

function sanitizeBrief(raw) {
  if (!raw || typeof raw !== "object") return {};
  const k = raw.kpis || {};
  const num = (value) => (Number.isFinite(Number(value)) ? Number(value) : 0);
  const today = Array.isArray(raw.today) ? raw.today.slice(0, 30) : [];
  return {
    generated_at: clip(raw.generated_at, 32),
    kpis: { overdue: num(k.overdue), due_today: num(k.due_today), in_progress: num(k.in_progress), pending: num(k.pending), llm_pct: num(k.llm_pct) },
    today: today.map((t) => ({ key: clip(t.key, 40), summary: clip(t.summary, 160), end: clip(t.end, 10), bucket: clip(t.bucket, 10) })),
    refresh: raw.refresh ? { ok: raw.refresh.ok !== false, error: clip(raw.refresh.error, 160), finished_at: clip(raw.refresh.finished_at, 32) } : {},
    off_days: Array.isArray(raw.off_days) ? raw.off_days.filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(String(d))).slice(0, 90) : [],
    recap: clip(raw.recap, 300),
    next3: (Array.isArray(raw.next3) ? raw.next3.slice(0, 3) : []).map((t) => ({ key: clip(t.key, 40), summary: clip(t.summary, 120), end: clip(t.end, 10) })),
    dirty: (Array.isArray(raw.dirty) ? raw.dirty.slice(0, 10) : []).map((d) => ({ project: clip(d.project, 40), count: num(d.count) })),
    places: sanitizePlaces(raw.places),
    projects: (Array.isArray(raw.projects) ? raw.projects.slice(0, 10) : []).map((p) => ({
      name: clip(p.name, 40), open: num(p.open), late: num(p.late), last_commit: clip(p.last_commit, 10),
      items: (Array.isArray(p.items) ? p.items.slice(0, 3) : []).map((t) => ({ key: clip(t.key, 40), summary: clip(t.summary, 100), end: clip(t.end, 10) })),
      recent: (Array.isArray(p.recent) ? p.recent.slice(0, 2) : []).map((r) => clip(r, 80)),
    })),
    metrics: sanitizeMetrics(raw.metrics),
  };
}

function sanitizePlaces(raw) {
  const out = {};
  if (raw && typeof raw === "object") {
    for (const [name, target] of Object.entries(raw).slice(0, 30)) out[clip(name, 40)] = clip(target, 40);
  }
  return out;
}

function sanitizeMetrics(raw) {
  const days = Array.isArray(raw && raw.days) ? raw.days.slice(-31) : [];
  const num = (value) => (Number.isFinite(Number(value)) ? Math.max(0, Math.round(Number(value))) : 0);
  return days.filter((d) => d && /^\d{4}-\d{2}-\d{2}$/.test(String(d.date)))
    .map((d) => ({ date: String(d.date), tokens: num(d.tokens), commits: num(d.commits), decided: num(d.decided) }));
}

// PC 생존 신호: PC 는 2분마다 /api/pc/sync 를 부른다. 근무일 근무 시간에 동기화가 끊기면 폰으로 한 번 알린다.
const PC_SILENT_MINUTES = 40;

async function notifyPhone(env, title, message, priority = 4, link = null) {
  const sent = [];
  if (env.NTFY_TOPIC) {
    const server = String(env.NTFY_SERVER || "https://ntfy.sh").replace(/\/+$/, "");
    const headers = { "content-type": "application/json" };
    if (env.NTFY_TOKEN) headers.authorization = `Bearer ${env.NTFY_TOKEN}`;
    const body = { topic: env.NTFY_TOPIC, title, message, priority, tags: ["computer"] };
    if (link) Object.assign(body, { click: link.url, actions: [{ action: "view", label: link.text, url: link.url }] });
    const res = await fetch(server, { method: "POST", headers, body: JSON.stringify(body) });
    if (res.ok) sent.push("ntfy");
  }
  const chatId = await telegramChatId(env);
  if (env.TELEGRAM_BOT_TOKEN && chatId) {
    const payload = { chat_id: chatId, text: `${title}\n${message}` };
    if (link) payload.reply_markup = { inline_keyboard: [[{ text: link.text, url: link.url }]] };
    const res = await telegramCall(env, "sendMessage", payload);
    if (res && res.ok) sent.push("telegram");
  }
  return sent;
}

function kstParts(now) {
  const k = new Date(now.getTime() + 9 * 3600 * 1000);
  return { day: k.toISOString().slice(0, 10), weekday: k.getUTCDay(), minutes: k.getUTCHours() * 60 + k.getUTCMinutes() };
}

export async function checkHeartbeat(env, now = new Date()) {
  const state = await getState(env, "brief");
  const lastAt = state && state.at ? state.at : "";
  if (!lastAt) return { checked: false, reason: "no sync yet" };
  const { day, weekday, minutes } = kstParts(now);
  const offDays = (state.brief && state.brief.off_days) || [];
  const workTime = weekday >= 1 && weekday <= 5 && minutes >= 9 * 60 && minutes <= 18 * 60 + 30 && !offDays.includes(day);
  const silentMin = Math.floor((now.getTime() - Date.parse(lastAt)) / 60000);
  if (!workTime || silentMin < PC_SILENT_MINUTES) return { checked: true, alert: false, silentMin };
  const alert = await getState(env, "pc_alert");
  if (alert && alert.for === lastAt) return { checked: true, alert: false, already: true, silentMin };
  const sent = await notifyPhone(env, "PC 연결 끊김", `킴스 허브 PC가 ${silentMin}분째 동기화하지 않습니다. PC가 꺼졌거나 잠들었거나 허브가 멈췄는지 확인하세요.`);
  await setState(env, "pc_alert", { for: lastAt, at: isoNow(), sent });
  return { checked: true, alert: true, sent, silentMin };
}

// 위치 브리핑(계획서 D1~D4): OwnTracks 의 지역 진입·이탈만 받는다. 좌표는 저장하지 않고 지역 이름과 시각만 남긴다.
const PLACE_EVENTS_KEY = "place_events";
const INBOX_KEY = "inbox";

export function placeTarget(name, places) {
  const label = String(name || "").trim();
  const mapped = (places || {})[label];
  if (mapped === "work" || (!mapped && /(회사|본사|사무실|office)/i.test(label))) return { kind: "work", project: "" };
  if (mapped) return { kind: "project", project: mapped };
  return { kind: "other", project: "" };
}

function taskLine(t) {
  return `- ${t.key} ${t.summary}${t.end ? ` (${t.end.slice(5).replace("-", "/")} 마감)` : ""}`;
}

export function placeBriefing(event, target, place, briefState) {
  const brief = (briefState && briefState.brief) || {};
  const k = brief.kpis || {};
  if (target.kind === "work" && event === "enter") {
    const urgent = (brief.today || []).filter((t) => t.bucket === "overdue" || t.bucket === "today").slice(0, 5);
    const lines = [`지연 ${k.overdue || 0}건, 오늘 마감 ${k.due_today || 0}건, 승인 대기 ${k.pending || 0}건`];
    if (brief.recap) lines.push(brief.recap);
    lines.push(...urgent.map(taskLine));
    return { title: "출근 브리핑", message: lines.join("\n") };
  }
  if (target.kind === "work" && event === "leave") {
    const lines = [];
    const dirty = (brief.dirty || []).filter((d) => d.count > 0);
    lines.push(dirty.length ? "커밋 안 한 변경: " + dirty.map((d) => `${d.project} ${d.count}개`).join(", ") : "커밋 안 한 변경 없음");
    if ((brief.next3 || []).length) lines.push("내일 할 일", ...brief.next3.map(taskLine));
    lines.push("오늘 한 줄 메모를 이 봇에 보내면 활동 기록에 남깁니다.");
    return { title: "퇴근 마무리", message: lines.join("\n") };
  }
  if (target.kind === "project" && event === "enter") {
    const p = (brief.projects || []).find((x) => x.name.toLowerCase() === target.project.toLowerCase());
    if (!p) return { title: `${place} 도착`, message: `${target.project} 요약이 아직 PC에서 올라오지 않았습니다.` };
    const lines = [`열린 Jira ${p.open}건${p.late ? `, 지연 ${p.late}건` : ""}, 마지막 커밋 ${p.last_commit || "-"}`];
    lines.push(...p.items.map(taskLine));
    if (p.recent.length) lines.push("최근 커밋: " + p.recent.join(" / "));
    return { title: `${place} 도착 · ${p.name}`, message: lines.join("\n") };
  }
  return null;
}

async function pushState(env, key, item, max) {
  const list = (await getState(env, key)) || [];
  list.push(item);
  await setState(env, key, list.slice(-max));
}

function ownTracksAuthorized(request, env) {
  const header = request.headers.get("authorization") || "";
  if (!env.OWNTRACKS_USER || !env.OWNTRACKS_PASS || !header.startsWith("Basic ")) return false;
  let decoded = "";
  try {
    decoded = atob(header.slice(6));
  } catch {
    return false;
  }
  return timingSafeEqual(decoded, `${env.OWNTRACKS_USER}:${env.OWNTRACKS_PASS}`);
}

export async function handleOwnTracks(request, env, now = new Date()) {
  if (!ownTracksAuthorized(request, env)) return new Response("unauthorized", { status: 401, headers: { "www-authenticate": 'Basic realm="owntracks"' } });
  const body = (await readJson(request)) || {};
  if (Number.isFinite(Number(body.lat)) && Number.isFinite(Number(body.lon)) && ["location", "transition"].includes(body._type)) {
    const at = Number.isFinite(Number(body.tst)) ? new Date(Number(body.tst) * 1000).toISOString() : now.toISOString();
    await setState(env, LAST_LOC_KEY, { lat: Math.round(Number(body.lat) * 1e5) / 1e5, lon: Math.round(Number(body.lon) * 1e5) / 1e5, at });
  }
  if (body._type !== "transition" || !["enter", "leave"].includes(body.event)) return json([]);
  const place = clip(String(body.desc || "").trim(), 40);
  if (!place) return json([]);
  const briefState = await getState(env, "brief");
  const target = placeTarget(place, briefState && briefState.brief && briefState.brief.places);
  const at = Number.isFinite(Number(body.tst)) ? new Date(Number(body.tst) * 1000).toISOString() : now.toISOString();
  await pushState(env, PLACE_EVENTS_KEY, { id: newId(), at, place, event: body.event, kind: target.kind, project: target.project }, 200);
  const brief = placeBriefing(body.event, target, place, briefState);
  if (brief) await notifyPhone(env, brief.title, brief.message, 3);
  if (target.kind === "work" && body.event === "enter") await setState(env, "pc_requests", { refresh: true, at: now.toISOString() });
  return json([]);
}

export function inboxKind(text) {
  const m = /^(?:\/todo|할\s*일|할일|todo)\s*[:：]?\s*(.+)$/is.exec(String(text || "").trim());
  if (m) return { kind: "todo", text: m[1].trim() };
  return { kind: "memo", text: String(text || "").trim() };
}

export async function takeForPc(env) {
  const places = ((await getState(env, PLACE_EVENTS_KEY)) || []).filter((e) => !e.pc);
  const inbox = ((await getState(env, INBOX_KEY)) || []).filter((e) => !e.pc);
  const requests = (await getState(env, "pc_requests")) || {};
  return { places, inbox, requests };
}

export async function markTaken(env, ids) {
  const want = new Set((Array.isArray(ids) ? ids : []).slice(0, 300).map((id) => clip(id, 12)));
  let marked = 0;
  for (const key of [PLACE_EVENTS_KEY, INBOX_KEY]) {
    const list = (await getState(env, key)) || [];
    let changed = false;
    for (const item of list) {
      if (want.has(item.id) && !item.pc) {
        item.pc = true;
        changed = true;
        marked += 1;
      }
    }
    if (changed) await setState(env, key, list);
  }
  return marked;
}

// 출장·방문 이동 시간 알림: 텔레그램 "일정: 12/15 14:00 장소, 주소" 로 등록하면 출발 1시간 전과 출발할 때 알린다.
// 주소는 후보를 최대 5개 보여 주고 번호 버튼(지도 확인 버튼 포함)으로 확정한다. 목록에 없으면 "주소: …" 로 다시 찾거나
// 텔레그램 위치 첨부로 지도에서 찍어 보낸다. 확정한 장소는 이름별로 기억해 다음부터 바로 쓴다.
// 이동 시간은 카카오모빌리티 키(KAKAO_REST_KEY)가 있으면 실시간 교통, 없으면 OpenStreetMap(OSRM) 추정치.
// 내 위치는 OwnTracks 의 가장 최근 한 점만 덮어써 두고 6시간이 지나면 지운다 (이력 없음).
const VISITS_KEY = "visits";
const RECORDER_SEEN_KEY = "recorder_seen";
const RECORDER_STALE_MIN = 90;
const PLACES_MEMO_KEY = "destinations";
const VISIT_PENDING_KEY = "visit_pending";
const LAST_LOC_KEY = "last_location";
const LOC_FRESH_MIN = 180;
const MAX_CANDIDATES = 5;
const KR_BBOX = "124.5,33.0,131.9,38.7";
const UA = { "user-agent": "autoreport-portal/1.0 (personal work assistant)" };

function kstLabel(date) {
  const k = new Date(date.getTime() + 9 * 3600 * 1000);
  return `${k.getUTCMonth() + 1}/${k.getUTCDate()} ${String(k.getUTCHours()).padStart(2, "0")}:${String(k.getUTCMinutes()).padStart(2, "0")}`;
}

function hhmm(date) {
  return kstLabel(date).split(" ")[1];
}

const VISIT_KINDS = { 회의: "meeting", 약속: "appt" };

function splitDuration(rest, start) {
  let text = rest;
  let end = 0;
  const until = /\s*[~\-]\s*(\d{1,2})\s*[:시]\s*(\d{2})?\s*분?\s*$/.exec(text);
  const span = /\s*\(?\s*(?:(\d{1,2})\s*시간)?\s*(?:(\d{1,3})\s*분)?\s*\)?\s*$/.exec(text);
  if (until) {
    const k = new Date(start + 9 * 3600 * 1000);
    let t = Date.UTC(k.getUTCFullYear(), k.getUTCMonth(), k.getUTCDate(), Number(until[1]) - 9, Number(until[2] || 0));
    if (t <= start) t += 12 * 3600 * 1000;
    if (t > start && t - start <= 12 * 3600 * 1000) end = t;
    text = text.slice(0, until.index);
  } else if (span && (span[1] || span[2]) && span[0].trim()) {
    const minutes = Number(span[1] || 0) * 60 + Number(span[2] || 0);
    if (minutes >= 5 && minutes <= 720) end = start + minutes * 60000;
    text = text.slice(0, span.index);
  }
  return { text: text.trim(), end };
}

export function parseVisit(text, now = new Date()) {
  const m = /^(일정|방문|출장|약속|미팅|회의)\s*[:：]?\s*(\d{1,2})[/.\-](\d{1,2})\s+(\d{1,2})[:시](\d{2})?분?(?:\s+(.+))?$/s.exec(String(text || "").trim());
  if (!m) return null;
  const kind = VISIT_KINDS[m[1]] || "visit";
  m.splice(1, 1);
  if (!m[5] && kind !== "meeting") return null;
  const [month, day, hour, minute] = [Number(m[1]), Number(m[2]), Number(m[3]), Number(m[4] || 0)];
  if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59) return null;
  const k = new Date(now.getTime() + 9 * 3600 * 1000);
  let year = k.getUTCFullYear();
  let start = new Date(Date.UTC(year, month - 1, day, hour - 9, minute));
  if (start.getTime() < now.getTime() - 6 * 3600 * 1000) start = new Date(Date.UTC(++year, month - 1, day, hour - 9, minute));
  const dur = splitDuration(String(m[5] || "").trim(), start.getTime());
  const rest = dur.text;
  const comma = rest.search(/[,，]/);
  const name = clip((comma >= 0 ? rest.slice(0, comma) : rest).trim(), 60) || (kind === "meeting" ? "회의" : "");
  const address = comma >= 0 ? clip(rest.slice(comma + 1).trim(), 120) : "";
  if (!name) return null;
  const end = new Date(dur.end || start.getTime() + 60 * 60000).toISOString();
  return { start: start.toISOString(), end, name, address, kind };
}

function visitEnd(v) {
  return Date.parse(v.end || "") || Date.parse(v.start) + 60 * 60000;
}

const VISIT_NATURAL_RE = /^(?:(?<rel>오늘|내일|모레)|(?<m>\d{1,2})[/.\-](?<d>\d{1,2})|(?<m2>\d{1,2})월\s*(?<d2>\d{1,2})일)\s*(?:(?<ampm>오전|오후)\s*)?(?<h>\d{1,2})\s*(?::(?<min>\d{2})|시(?:\s*(?<min2>\d{1,2})\s*분|\s*(?<half>반))?)\s*(?:에\s+|에(?=\S))?(?<rest>.*?)\s*(?:에서|에|으로|로)?\s*(?<kind>방문|출장|미팅|약속|회의)\s*(?<dur>\(?\s*\d{1,3}\s*(?:분|시간)(?:\s*\d{1,2}\s*분)?\s*\)?)?\s*(?:일정\s*)?(?:잡아\s*줘|등록(?:해\s*줘)?|넣어\s*줘|추가(?:해\s*줘)?|해\s*줘)?\s*$/s;

// "내일 오후 2시 그린코어 방문", "12/15 2시 반 화성 출장" 같은 말을 "일정: 12/15 14:30 …" 으로 바꾼다. 오전·오후가 없으면 1~6시는 오후로 본다.
export function naturalVisitText(text, now = new Date()) {
  const m = VISIT_NATURAL_RE.exec(String(text || "").trim());
  if (!m) return null;
  const g = m.groups;
  let month;
  let day;
  if (g.rel) {
    const k = new Date(now.getTime() + 9 * 3600 * 1000 + { 오늘: 0, 내일: 1, 모레: 2 }[g.rel] * 86400000);
    month = k.getUTCMonth() + 1;
    day = k.getUTCDate();
  } else {
    month = Number(g.m || g.m2);
    day = Number(g.d || g.d2);
  }
  let hour = Number(g.h);
  const minute = Number(g.min || g.min2 || (g.half ? 30 : 0));
  if (g.ampm === "오후" && hour < 12) hour += 12;
  else if (!g.ampm && hour >= 1 && hour <= 6) hour += 12;
  const place = g.rest.trim().replace(/(?:에서|에|으로|로)$/, "").trim();
  if (hour > 23 || minute > 59) return null;
  const when = `${month}/${day} ${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
  const dur = g.dur ? ` (${g.dur.replace(/[()\s]/g, "")})` : "";
  if (g.kind === "회의") return `회의: ${when} ${place ? (/회의$/.test(place) ? place : `${place} 회의`) : "회의"}${dur}`;
  if (!place) return null;
  return `${g.kind === "약속" ? "약속" : "일정"}: ${when} ${place}${dur}`;
}

export function haversineKm(a, b) {
  const rad = (d) => (d * Math.PI) / 180;
  const dLat = rad(b.lat - a.lat);
  const dLon = rad(b.lon - a.lon);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLon / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.sqrt(h));
}

function uniqueParts(parts) {
  const out = [];
  for (const p of parts) {
    const s = String(p || "").trim();
    if (s && !out.includes(s)) out.push(s);
  }
  return out;
}

export function osmLabel(hit) {
  const a = (hit && hit.address) || {};
  const parts = uniqueParts([a.province || a.state, a.city || a.county, a.borough || a.city_district, a.suburb || a.quarter || a.town || a.village, a.road, a.house_number]);
  const name = hit && hit.name && !parts.includes(hit.name) ? ` (${hit.name})` : "";
  if (parts.length >= 2) return clip(parts.join(" ") + name, 80);
  const pieces = String((hit && hit.display_name) || "").split(",").map((s) => s.trim())
    .filter((s) => s && s !== "대한민국" && s !== "South Korea" && !/^\d{5}$/.test(s));
  return clip(pieces.reverse().join(" "), 80);
}

function photonLabel(p) {
  const parts = uniqueParts([p.state, p.city || p.county, p.district, p.street, p.housenumber]);
  const name = p.name && !parts.includes(p.name) ? ` (${p.name})` : "";
  return clip(parts.join(" ") + name, 80);
}

export async function geocodeCandidates(env, query, limit = MAX_CANDIDATES) {
  const q = String(query || "").trim();
  const out = [];
  if (!q) return out;
  const add = (c) => {
    if (!Number.isFinite(c.lat) || !Number.isFinite(c.lon) || !c.label || out.length >= limit) return;
    if (out.some((x) => Math.abs(x.lat - c.lat) < 0.0005 && Math.abs(x.lon - c.lon) < 0.0005)) return;
    out.push(c);
  };
  const key = await kakaoKey(env);
  if (key) {
    const looksAddress = /(로|길|동|읍|면|리|가)\s*\d/.test(q);
    const paths = looksAddress ? ["search/address.json", "search/keyword.json"] : ["search/keyword.json", "search/address.json"];
    for (const path of paths) {
      try {
        const res = await fetch(`https://dapi.kakao.com/v2/local/${path}?query=${encodeURIComponent(q)}&size=${limit}`, { headers: { authorization: `KakaoAK ${key}` } });
        const docs = res.ok ? (await res.json()).documents || [] : [];
        for (const d of docs) {
          const addr = d.road_address_name || (d.road_address && d.road_address.address_name) || d.address_name || "";
          add({ lat: Number(d.y), lon: Number(d.x), label: clip(d.place_name ? `${addr} (${d.place_name})` : addr, 80), via: "kakao" });
        }
      } catch {
        // 카카오 실패 시 OSM 으로 넘어간다
      }
    }
    if (out.length) return out;
  }
  try {
    const res = await fetch(`https://nominatim.openstreetmap.org/search?format=json&addressdetails=1&limit=${limit}&countrycodes=kr&accept-language=ko&q=${encodeURIComponent(q)}`, { headers: UA });
    const hits = res.ok ? await res.json() : [];
    for (const hit of Array.isArray(hits) ? hits : []) add({ lat: Number(hit.lat), lon: Number(hit.lon), label: osmLabel(hit), via: "osm" });
  } catch {
    // Photon 으로 넘어간다
  }
  if (out.length < 3) {
    try {
      const res = await fetch(`https://photon.komoot.io/api/?limit=${limit}&bbox=${KR_BBOX}&q=${encodeURIComponent(q)}`, { headers: UA });
      const features = res.ok ? (await res.json()).features || [] : [];
      for (const f of features) {
        const [lon, lat] = (f.geometry && f.geometry.coordinates) || [];
        add({ lat: Number(lat), lon: Number(lon), label: photonLabel(f.properties || {}), via: "osm" });
      }
    } catch {
      // 찾지 못함
    }
  }
  return out;
}

export async function geocode(env, query) {
  return (await geocodeCandidates(env, query, 1))[0] || null;
}

async function reverseLabel(env, lat, lon) {
  const key = await kakaoKey(env);
  if (key) {
    try {
      const res = await fetch(`https://dapi.kakao.com/v2/local/geo/coord2address.json?x=${lon}&y=${lat}`, { headers: { authorization: `KakaoAK ${key}` } });
      const d = res.ok ? ((await res.json()).documents || [])[0] : null;
      const label = d && ((d.road_address && d.road_address.address_name) || (d.address && d.address.address_name));
      if (label) return clip(label, 80);
    } catch {
      // OSM 으로 넘어간다
    }
  }
  try {
    const res = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&zoom=18&addressdetails=1&accept-language=ko&lat=${lat}&lon=${lon}`, { headers: UA });
    const hit = res.ok ? await res.json() : null;
    if (hit && !hit.error) return osmLabel(hit);
  } catch {
    // 이름 없이 좌표만 쓴다
  }
  return "";
}

function linkName(name) {
  return encodeURIComponent(String(name || "목적지").replace(/,/g, " ").slice(0, 40));
}

export function mapLink(name, lat, lon) {
  return `https://map.kakao.com/link/map/${linkName(name)},${lat},${lon}`;
}

export function routeLink(name, lat, lon) {
  return `https://map.kakao.com/link/to/${linkName(name)},${lat},${lon}`;
}

function round5(n) {
  return Math.round(Number(n) * 1e5) / 1e5;
}

function compactCandidates(list) {
  return list.map(({ lat, lon, label, via }) => ({ lat: round5(lat), lon: round5(lon), label, via }));
}

async function saveVisits(env, list) {
  await setState(env, VISITS_KEY, list.slice(-30));
}

async function rememberPlace(env, name, place) {
  const memo = (await getState(env, PLACES_MEMO_KEY)) || {};
  delete memo[name];
  memo[name] = { lat: place.lat, lon: place.lon, label: place.label };
  await setState(env, PLACES_MEMO_KEY, Object.fromEntries(Object.entries(memo).slice(-100)));
}

export async function addVisit(env, text, now = new Date()) {
  const v = parseVisit(text, now);
  if (!v) return null;
  const memo = (await getState(env, PLACES_MEMO_KEY)) || {};
  const known = !v.address && memo[v.name] && Number.isFinite(memo[v.name].lat) ? memo[v.name] : null;
  const noPlace = v.kind === "meeting" && !v.address && !known;
  let candidates = [];
  if (!known && !noPlace) {
    candidates = await geocodeCandidates(env, v.address || v.name);
    if (!candidates.length && v.address) candidates = await geocodeCandidates(env, v.name);
  }
  const first = known || candidates[0] || null;
  const item = {
    id: newId(), ...v,
    lat: first ? round5(first.lat) : null, lon: first ? round5(first.lon) : null, label: first ? first.label : "",
    confirmed: Boolean(known) || noPlace, candidates: compactCandidates(candidates), rev: 1, stage: "",
  };
  const list = ((await getState(env, VISITS_KEY)) || []).filter((x) => visitEnd(x) > now.getTime() - 3600000);
  list.push(item);
  list.sort((a, b) => Date.parse(a.start) - Date.parse(b.start));
  await saveVisits(env, list);
  if (!item.confirmed) await setState(env, VISIT_PENDING_KEY, { id: item.id, at: now.toISOString() });
  return item.confirmed ? syncVisitToKakao(env, item) : item;
}

export async function findVisit(env, code = "", now = new Date()) {
  const list = ((await getState(env, VISITS_KEY)) || []).filter((x) => Date.parse(x.start) > now.getTime());
  const c = String(code || "").trim().toLowerCase();
  if (c) return list.find((x) => x.id.startsWith(c)) || null;
  const pending = await getState(env, VISIT_PENDING_KEY);
  const hit = pending && pending.id ? list.find((x) => x.id === pending.id) : null;
  return hit || list.filter((x) => !x.confirmed).slice(-1)[0] || null;
}

async function updateVisit(env, id, change) {
  const list = (await getState(env, VISITS_KEY)) || [];
  const v = list.find((x) => x.id === id);
  if (!v) return null;
  change(v);
  await saveVisits(env, list);
  return v;
}

async function syncVisitToKakao(env, v) {
  const res = await kakaoSyncVisit(env, v);
  if (res.skipped) return v;
  return (await updateVisit(env, v.id, (x) => Object.assign(x, res.ok ? { kakao_event_id: res.event_id, kakao_error: "" } : { kakao_error: res.error }))) || v;
}

export async function confirmVisit(env, id, place) {
  const v = await updateVisit(env, id, (x) => Object.assign(x, {
    lat: round5(place.lat), lon: round5(place.lon), label: clip(place.label, 80), confirmed: true, candidates: [], est: null, est_at: null, warned: false,
  }));
  if (!v) return null;
  await rememberPlace(env, v.name, v);
  const pending = await getState(env, VISIT_PENDING_KEY);
  if (pending && pending.id === v.id) await setState(env, VISIT_PENDING_KEY, {});
  return syncVisitToKakao(env, v);
}

export async function pickVisit(env, id, rev, index) {
  const list = (await getState(env, VISITS_KEY)) || [];
  const v = list.find((x) => x.id === id);
  const place = v && v.rev === rev ? (v.candidates || [])[index] : null;
  return place ? confirmVisit(env, id, place) : null;
}

export async function researchVisit(env, id, query) {
  const candidates = compactCandidates(await geocodeCandidates(env, query));
  const v = await updateVisit(env, id, (x) => {
    x.candidates = candidates;
    x.rev = (x.rev || 1) + 1;
    if (!x.confirmed && candidates[0]) Object.assign(x, { lat: candidates[0].lat, lon: candidates[0].lon, label: candidates[0].label, est: null, est_at: null });
  });
  if (v) await setState(env, VISIT_PENDING_KEY, { id: v.id, at: isoNow() });
  return v;
}

const RECORD_LINE = "시작 시각에 폰의 '회의 녹음' 앱이 녹음할지 묻고, 녹음은 PC로 넘어가 회의록이 됩니다.";

export function visitPrompt(item) {
  const when = kstLabel(new Date(item.start));
  const code = item.id.slice(0, 4);
  if (item.kind === "meeting" && item.lat == null) {
    const kakao = item.kakao_event_id ? "\n카카오톡 캘린더에도 넣었습니다." : item.kakao_error ? `\n카카오톡 캘린더에는 넣지 못했습니다: ${item.kakao_error}` : "";
    return { text: `${when}~${hhmm(new Date(visitEnd(item)))} ${item.name} 등록\n${RECORD_LINE}${kakao}\n취소는 "일정 취소 ${code}"`, keyboard: [] };
  }
  const how = `목록에 없으면 "주소: 정확한 주소"를 보내거나, 📎 → 위치에서 지도로 찍어 보내 주세요.`;
  const candidates = item.candidates || [];
  if (item.confirmed && !candidates.length) {
    const kakao = item.kakao_event_id ? "\n카카오톡 캘린더에도 넣었습니다." : item.kakao_error ? `\n카카오톡 캘린더에는 넣지 못했습니다: ${item.kakao_error}` : "";
    return {
      text: `${when} ${item.name} 등록\n주소: ${item.label}\n출발 1시간 전과 출발할 때 이동 시간을 알려 드립니다.${item.kind === "appt" ? "" : "\n" + RECORD_LINE}${kakao}\n주소가 다르면 "주소 ${code}: 정확한 주소"를 보내세요. 취소는 "일정 취소 ${code}"`,
      keyboard: [[{ text: "지도에서 확인", url: mapLink(item.name, item.lat, item.lon) }]],
    };
  }
  if (!candidates.length) {
    return { text: `${when} ${item.name} 일정을 받았지만 위치를 찾지 못했습니다.\n"주소: 경기 화성시 동탄대로 123"처럼 도로명 주소를 보내거나, 📎 → 위치에서 지도로 찍어 보내 주세요.`, keyboard: [] };
  }
  const lines = [`${when} ${item.name}`, "어느 곳이 맞나요? 지도로 확인하고 번호를 누르면 확정됩니다."];
  candidates.forEach((c, i) => lines.push(`${i + 1}. ${c.label}`));
  lines.push("", how);
  if (candidates.every((c) => c.via === "osm")) lines.push("(무료 지도 검색이라 건물 번호까지는 틀릴 수 있으니 지도에서 꼭 확인하세요)");
  lines.push(item.confirmed ? `지금 주소는 ${item.label} 입니다. 번호를 누르면 바뀝니다.` : `확정 전에는 1번 기준으로 계산합니다. 취소는 "일정 취소 ${code}"`);
  const keyboard = candidates.map((c, i) => [
    { text: `${i + 1}번으로 확정`, callback_data: `v:${item.id}:${item.rev || 1}:${i}` },
    { text: `${i + 1}번 지도`, url: mapLink(item.name, c.lat, c.lon) },
  ]);
  return { text: lines.join("\n"), keyboard };
}

export function visitReply(item) {
  return visitPrompt(item).text;
}

export async function listVisits(env, now = new Date()) {
  const list = ((await getState(env, VISITS_KEY)) || []).filter((x) => Date.parse(x.start) > now.getTime());
  if (!list.length) return "예정된 회의·방문 일정이 없습니다.";
  const mark = (x) => (x.kind === "meeting" && x.lat == null ? "" : x.lat == null ? " (위치 모름)" : x.confirmed === false ? " (주소 확인 필요)" : "");
  const tag = (x) => (x.kind === "meeting" ? "[회의] " : "");
  return list.map((x) => `- ${kstLabel(new Date(x.start))} ${tag(x)}${x.name}${mark(x)} [${x.id.slice(0, 4)}]`).join("\n");
}

export async function cancelVisit(env, code) {
  const c = String(code || "").trim().toLowerCase();
  if (!/^[0-9a-f]{4,12}$/.test(c)) return false;
  const list = (await getState(env, VISITS_KEY)) || [];
  const gone = list.filter((x) => x.id.startsWith(c));
  if (!gone.length) return false;
  await saveVisits(env, list.filter((x) => !x.id.startsWith(c)));
  for (const v of gone) await kakaoDeleteVisit(env, v);
  return true;
}

// 폰 '회의 녹음' 앱이 15분마다 부른다 (OwnTracks 와 같은 Basic 계정). 회의·업무 방문만, 제목과 시각만 준다.
export async function phoneMeetings(env, now = new Date()) {
  const list = (await getState(env, VISITS_KEY)) || [];
  const meetings = list
    .filter((x) => x.kind !== "appt" && visitEnd(x) > now.getTime() - 10 * 60000 && Date.parse(x.start) < now.getTime() + 7 * 86400000)
    .map((x) => ({ id: x.id, name: x.name, start: x.start, end: new Date(visitEnd(x)).toISOString(), kind: x.kind === "meeting" ? "meeting" : "visit" }));
  await setState(env, RECORDER_SEEN_KEY, { at: now.toISOString() });
  return meetings;
}

async function freshLocation(env, now) {
  const loc = await getState(env, LAST_LOC_KEY);
  if (!loc || !Number.isFinite(loc.lat) || now.getTime() - Date.parse(loc.at) > LOC_FRESH_MIN * 60000) return null;
  return loc;
}

export async function travelMinutes(env, origin, dest, now = new Date()) {
  const key = await kakaoKey(env);
  if (key) {
    try {
      const res = await fetch(`https://apis-navi.kakaomobility.com/v1/directions?origin=${origin.lon},${origin.lat}&destination=${dest.lon},${dest.lat}&priority=RECOMMEND`, { headers: { authorization: `KakaoAK ${key}` } });
      const route = res.ok ? ((await res.json()).routes || [])[0] : null;
      if (route && route.result_code === 0) return { minutes: Math.round(route.summary.duration / 60), km: Math.round(route.summary.distance / 100) / 10, live: true };
    } catch {
      // OSM 으로 넘어간다
    }
  }
  try {
    const res = await fetch(`https://router.project-osrm.org/route/v1/driving/${origin.lon},${origin.lat};${dest.lon},${dest.lat}?overview=false`, { headers: UA });
    const route = res.ok ? ((await res.json()).routes || [])[0] : null;
    if (route) return { minutes: Math.round((route.duration / 60) * rushFactor(now)), km: Math.round(route.distance / 100) / 10, live: false };
  } catch {
    // 직선거리로 넘어간다
  }
  const km = haversineKm(origin, dest) * 1.4;
  return { minutes: Math.round((km / 35) * 60), km: Math.round(km * 10) / 10, live: false, rough: true };
}

// 출장 경로(PC 가 유류비 캡처를 만든다): 들르는 곳들을 찾아 구간마다 차 경로·주요 도로와 선을 돌려준다. 좌표는 저장하지 않는다.
export function thinPath(points, max = 600) {
  if (points.length <= max) return points;
  const step = (points.length - 1) / (max - 1);
  return Array.from({ length: max }, (_, i) => points[Math.round(i * step)]);
}

// 구간의 도로 이름들(순서대로, km)에서 지나가는 주요 도로만 고른다: 같은 이름은 합치고, 짧은 길은 빼고, 최대 6개.
export function majorRoads(items) {
  const merged = [];
  for (const it of items) {
    const name = String(it.name || "").trim();
    if (!name || name === "-" || /^(이름\s*없는|unnamed)/i.test(name)) continue;
    const last = merged[merged.length - 1];
    if (last && last.name === name) last.km += it.km;
    else merged.push({ name, km: it.km });
  }
  const total = merged.reduce((a, b) => a + b.km, 0);
  const keep = merged.filter((r) => r.km >= Math.max(1, total * 0.04));
  const seen = new Set();
  return keep.filter((r) => (seen.has(r.name) ? false : seen.add(r.name))).slice(0, 6).map((r) => r.name);
}

const STOP_GUIDE_RE = /(IC|JC|TG|나들목|분기점|톨게이트|요금소)$/;

// 들를 곳 이름마다 주소 후보(최대 3)를 돌려준다. PC 가 사람에게 "이 주소가 맞나요?" 를 묻는 데 쓴다.
export async function tripPlaces(env, queries) {
  const names = (Array.isArray(queries) ? queries : []).map((x) => clip(String(x || "").trim(), 120)).filter(Boolean).slice(0, 8);
  const found = await Promise.all(names.map((n) => geocodeCandidates(env, n, 3)));
  const out = { ok: true, results: names.map((q, i) => ({ query: q, candidates: found[i] })) };
  if (names.length && found.some((c) => !c.length || c[0].via !== "kakao")) out.kakao = await kakaoLocalProbe(env, names[0]);
  return out;
}

// 카카오 장소 검색이 안 될 때 이유(키 없음, 앱에서 카카오맵 사용 꺼짐 등)를 PC 에 알려 준다. 키 값은 돌려주지 않는다.
export async function kakaoLocalProbe(env, q) {
  const key = await kakaoKey(env);
  if (!key) return { ok: false, reason: "no_key" };
  try {
    const res = await fetch(`https://dapi.kakao.com/v2/local/search/keyword.json?query=${encodeURIComponent(q)}&size=1`, { headers: { authorization: `KakaoAK ${key}` } });
    const body = await res.json().catch(() => ({}));
    return { ok: res.ok, status: res.status, count: ((body.documents || []).length), error: clip(String(body.message || body.msg || body.errorType || ""), 160) };
  } catch (e) {
    return { ok: false, reason: "fetch", error: clip(String(e && e.message), 120) };
  }
}

function givenPlace(x) {
  if (!x || typeof x !== "object") return null;
  const lat = Number(x.lat), lon = Number(x.lon);
  if (!Number.isFinite(lat) || !Number.isFinite(lon) || lat < 33 || lat > 39 || lon < 124 || lon > 132) return null;
  return { lat, lon, label: clip(String(x.label || ""), 80), via: clip(String(x.via || "pc"), 10), query: clip(String(x.query || x.label || ""), 120) };
}

export async function tripRoute(env, from, to, opts = {}) {
  const raw = (Array.isArray(opts.points) && opts.points.length ? opts.points : [from, to]).slice(0, 8);
  const places = [];
  for (const [i, x] of raw.entries()) {
    const given = givenPlace(x);
    if (given) { places.push(given); continue; }
    const name = clip(String((x && typeof x === "object" ? x.query : x) || "").trim(), 120);
    if (!name) continue;
    const c = await geocodeCandidates(env, name, 1);
    if (!c.length) return { ok: false, error: `${i === 0 ? "출발지" : "출장지"} "${name}"를 찾지 못했습니다` };
    places.push({ ...c[0], query: name });
  }
  if (places.length < 2) return { ok: false, error: "출발지와 출장지를 모두 적어 주세요" };
  const stops = opts.round_trip ? [...places, places[0]] : places;
  const base = { ok: true, from: places[0], to: places[places.length - 1], places, round_trip: !!opts.round_trip };
  const key = await kakaoKey(env);
  if (key) {
    try {
      const fmt = (p) => `${p.lon},${p.lat}`;
      const mid = stops.slice(1, -1);
      const url = `https://apis-navi.kakaomobility.com/v1/directions?origin=${fmt(stops[0])}&destination=${fmt(stops[stops.length - 1])}`
        + (mid.length ? `&waypoints=${mid.map(fmt).join("|")}` : "") + "&priority=RECOMMEND&summary=false";
      const res = mid.length <= 5 ? await fetch(url, { headers: { authorization: `KakaoAK ${key}` } }) : null;
      const route = res && res.ok ? ((await res.json()).routes || [])[0] : null;
      if (route && route.result_code === 0) {
        const pts = [];
        const legs = (route.sections || []).map((sec, i) => {
          for (const road of sec.roads || []) {
            const v = road.vertexes || [];
            for (let j = 0; j + 1 < v.length; j += 2) pts.push([Math.round(v[j + 1] * 1e5) / 1e5, Math.round(v[j] * 1e5) / 1e5]);
          }
          const ics = [...new Set((sec.guides || []).map((g) => String(g.name || "").trim()).filter((n) => STOP_GUIDE_RE.test(n)))].slice(0, 6);
          return { from: stops[i].query, to: stops[i + 1].query, km: Math.round(sec.distance / 100) / 10, minutes: Math.round(sec.duration / 60),
            roads: majorRoads((sec.roads || []).map((r) => ({ name: r.name, km: r.distance / 1000 }))), ics };
        });
        return { ...base, legs, km: Math.round(route.summary.distance / 100) / 10, minutes: Math.round(route.summary.duration / 60), path: thinPath(pts), via: "kakao" };
      }
    } catch {
      // OSRM 으로 넘어간다
    }
  }
  try {
    const res = await fetch(`https://router.project-osrm.org/route/v1/driving/${stops.map((p) => `${p.lon},${p.lat}`).join(";")}?overview=full&geometries=geojson&steps=true`, { headers: UA });
    const route = res.ok ? ((await res.json()).routes || [])[0] : null;
    if (route) {
      const pts = ((route.geometry && route.geometry.coordinates) || []).map(([lon, lat]) => [Math.round(lat * 1e5) / 1e5, Math.round(lon * 1e5) / 1e5]);
      const legs = (route.legs || []).map((leg, i) => ({ from: stops[i].query, to: stops[i + 1].query, km: Math.round(leg.distance / 100) / 10, minutes: Math.round(leg.duration / 60),
        roads: majorRoads((leg.steps || []).map((st) => ({ name: st.name || st.ref, km: st.distance / 1000 }))), ics: [] }));
      return { ...base, legs, km: Math.round(route.distance / 100) / 10, minutes: Math.round(route.duration / 60), path: thinPath(pts), via: "osrm" };
    }
  } catch {
    // 경로 없음
  }
  return { ok: false, error: "차 경로를 찾지 못했습니다", from: places[0], to: places[places.length - 1] };
}

function rushFactor(now) {
  const { weekday, minutes } = kstParts(now);
  const weekdayRush = weekday >= 1 && weekday <= 5 && ((minutes >= 420 && minutes <= 570) || (minutes >= 1020 && minutes <= 1170));
  return weekdayRush ? 1.35 : 1.15;
}

export async function checkVisits(env, now = new Date()) {
  const loc = await getState(env, LAST_LOC_KEY);
  if (loc && now.getTime() - Date.parse(loc.at) > 6 * 3600000) await setState(env, LAST_LOC_KEY, {});
  const list = (await getState(env, VISITS_KEY)) || [];
  const sent = [];
  let changed = false;
  for (const v of list) {
    const start = Date.parse(v.start);
    if (v.kind !== "appt" && !v.rec_note && now.getTime() >= start - 60000 && now.getTime() <= start + 10 * 60000) {
      const seen = await getState(env, RECORDER_SEEN_KEY);
      if (!seen || !seen.at || now.getTime() - Date.parse(seen.at) > RECORDER_STALE_MIN * 60000) {
        await notifyPhone(env, "회의 시작", `${hhmm(new Date(start))} ${v.name}\n폰의 '회의 녹음' 앱이 한동안 연결되지 않아 녹음 알림을 못 띄웠을 수 있습니다. 녹음하려면 앱을 열어 '지금 녹음'을 누르세요.`, 4);
        sent.push(v.id);
      }
      v.rec_note = true;
      changed = true;
    }
    if (v.stage === "go" || now.getTime() > start) continue;
    const minsLeft = (start - now.getTime()) / 60000;
    if (minsLeft > 6 * 60) continue;
    if (v.lat == null && v.kind === "meeting") continue;
    if (v.lat == null) {
      if (minsLeft <= 180 && !v.warned) {
        await notifyPhone(env, "방문 주소 필요", `${hhmm(new Date(start))} ${v.name} 위치를 몰라 이동 시간을 알려 드릴 수 없습니다.\n텔레그램에 "주소 ${v.id.slice(0, 4)}: 정확한 주소"를 보내거나 위치를 첨부해 주세요.`, 4);
        v.warned = true;
        changed = true;
        sent.push(v.id);
      }
      continue;
    }
    const origin = await freshLocation(env, now);
    if (!v.est || (!v.stage && minsLeft < 240 && !v.est_at)) {
      if (origin) {
        const t = await travelMinutes(env, origin, v, now);
        Object.assign(v, { est: t.minutes, est_at: now.toISOString() });
        changed = true;
      }
    }
    const travel = v.est || 0;
    const leaveBy = start - (travel + 10) * 60000;
    const nav = { text: "카카오맵 길찾기", url: routeLink(v.name, v.lat, v.lon) };
    if (!v.stage && now.getTime() >= leaveBy - 60 * 60000) {
      let t = null;
      if (origin) t = await travelMinutes(env, origin, v, now);
      const leave = t ? new Date(start - (t.minutes + 10) * 60000) : null;
      const lines = [`${hhmm(new Date(start))} ${v.name} (${v.label})`];
      if (v.confirmed === false) lines.push(`주소를 아직 확정하지 않아 1번 후보 기준입니다. 텔레그램에서 번호를 눌러 확정하세요.`);
      if (t) {
        lines.push(`지금 위치에서 차로 ${t.minutes}분, ${t.km}km${t.live ? " (실시간 교통)" : " (교통 미반영 추정)"}`);
        lines.push(leave.getTime() <= now.getTime() ? "지금 바로 출발하세요." : `${hhmm(leave)}까지 출발 (여유 10분 포함)`);
        Object.assign(v, { est: t.minutes, est_at: now.toISOString() });
      } else {
        lines.push("현재 위치를 몰라 이동 시간을 계산하지 못했습니다. OwnTracks 가 켜져 있는지 확인하세요.");
      }
      await notifyPhone(env, "출발 1시간 전", lines.join("\n"), 4, nav);
      v.stage = leave && leave.getTime() <= now.getTime() + 5 * 60000 ? "go" : "prep";
      changed = true;
      sent.push(v.id);
    } else if (v.stage === "prep" && now.getTime() >= leaveBy - 5 * 60000) {
      const t = origin ? await travelMinutes(env, origin, v, now) : null;
      const arrive = t ? new Date(now.getTime() + t.minutes * 60000) : null;
      await notifyPhone(env, "출발할 시간", `${hhmm(new Date(start))} ${v.name}\n` + (t ? `지금 출발하면 ${t.minutes}분 걸려 ${hhmm(arrive)} 도착 예상${t.live ? "" : " (교통 미반영)"}` : "지금 출발하세요."), 5, nav);
      v.stage = "go";
      changed = true;
      sent.push(v.id);
    }
  }
  const keep = list.filter((x) => visitEnd(x) > now.getTime() - 3600000);
  if (changed || keep.length !== list.length) await saveVisits(env, keep);
  return { sent };
}

// 카카오 톡캘린더: 확정한 방문 일정을 내 카카오톡 캘린더(기본 캘린더)에 장소와 함께 써 넣는다.
// 읽기는 하지 않는다. 카카오는 이 앱이 만들지 않은 일정의 제목·장소를 주지 않기 때문이다.
// 앱 키는 Worker 시크릿 KAKAO_REST_KEY, 또는 텔레그램 "/카카오키 …" 로 받아 D1 state "kakao_app" 에 둔다.
// 로그인 토큰은 D1 state "kakao_token". 텔레그램 /카카오 가 12시간짜리 로그인 링크를 준다.
const KAKAO_APP_KEY = "kakao_app";
const KAKAO_TOKEN_KEY = "kakao_token";
const KAKAO_KEY_RE = /^[0-9A-Za-z]{24,64}$/;
const kakaoKeyCache = new WeakMap();

export async function kakaoKey(env) {
  if (env.KAKAO_REST_KEY) return env.KAKAO_REST_KEY;
  if (!env.DB) return "";
  const cached = kakaoKeyCache.get(env);
  if (cached && Date.now() - cached.at < 60000) return cached.value;
  const app = await getState(env, KAKAO_APP_KEY);
  const value = (app && app.rest_key) || "";
  kakaoKeyCache.set(env, { at: Date.now(), value });
  return value;
}

export async function saveKakaoKey(env, key, secret = "") {
  const k = String(key || "").trim();
  const sec = String(secret || "").trim();
  if (!KAKAO_KEY_RE.test(k) || (sec && !KAKAO_KEY_RE.test(sec))) return false;
  await setState(env, KAKAO_APP_KEY, { rest_key: k, client_secret: sec, saved_at: isoNow() });
  kakaoKeyCache.set(env, { at: Date.now(), value: k });
  return true;
}

export async function kakaoLoginLink(env, origin, hours = LINK_HOURS) {
  const exp = nowSeconds() + Math.round(hours * 3600);
  return `${origin}/kakao/start?exp=${exp}&sig=${await sign(env.SIGNING_SECRET, "kakao", [], exp)}`;
}

export function kakaoSetupGuide(origin) {
  return [
    "카카오 톡캘린더 연결 준비 (한 번만, 폰에서도 됩니다)",
    "1. developers.kakao.com 에 카카오 계정으로 로그인 → 내 애플리케이션 → 애플리케이션 추가 (이름 예: AutoReport)",
    "2. 앱 → 플랫폼 키 → Default Rest API Key 를 눌러 REST API 키와 클라이언트 시크릿(카카오 로그인) 코드를 복사해, 여기에 \"/카카오키 REST키 시크릿코드\" 로 보내기 (보낸 메시지는 바로 지웁니다)",
    `3. 카카오 로그인 → 사용 설정 켜기, 같은 REST API 키 화면의 카카오 로그인 리다이렉트 URI 에 ${origin}/kakao/callback 추가`,
    "4. 카카오 로그인 → 동의항목 → 톡캘린더 및 일정(talk_calendar) 을 '이용 중 동의'로",
    "5. 다시 /카카오 를 보내 로그인 버튼 누르기",
    "카카오 심사는 필요 없습니다(앱 주인 본인만 쓰는 범위).",
  ].join("\n");
}

async function kakaoTokenRequest(env, params, now = new Date()) {
  const key = await kakaoKey(env);
  if (!key) return { ok: false, error: "카카오 앱 키가 없습니다" };
  const body = new URLSearchParams({ client_id: key, ...params });
  const secret = env.KAKAO_CLIENT_SECRET || ((await getState(env, KAKAO_APP_KEY)) || {}).client_secret || "";
  if (secret) body.set("client_secret", secret);
  let data = {};
  try {
    const res = await fetch("https://kauth.kakao.com/oauth/token", { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded;charset=utf-8" }, body: body.toString() });
    data = (await res.json().catch(() => ({}))) || {};
    if (!res.ok || !data.access_token) return { ok: false, error: clip(data.error_description || data.error || `HTTP ${res.status}`, 200) };
  } catch {
    return { ok: false, error: "카카오 서버에 연결하지 못했습니다" };
  }
  const prev = (await getState(env, KAKAO_TOKEN_KEY)) || {};
  const at = now.getTime();
  const token = {
    access_token: data.access_token,
    expires_at: new Date(at + (Number(data.expires_in) || 21599) * 1000).toISOString(),
    refresh_token: data.refresh_token || prev.refresh_token || "",
    refresh_expires_at: data.refresh_token ? new Date(at + (Number(data.refresh_token_expires_in) || 5183999) * 1000).toISOString() : prev.refresh_expires_at || "",
    scope: data.scope || prev.scope || "",
    linked_at: params.grant_type === "refresh_token" && prev.linked_at ? prev.linked_at : now.toISOString(),
    warned: false,
  };
  await setState(env, KAKAO_TOKEN_KEY, token);
  return { ok: true, token };
}

export async function kakaoAccessToken(env, now = new Date()) {
  const t = await getState(env, KAKAO_TOKEN_KEY);
  if (!t || !t.access_token) return "";
  if (Date.parse(t.expires_at) - now.getTime() > 5 * 60000) return t.access_token;
  if (!t.refresh_token || (t.refresh_expires_at && Date.parse(t.refresh_expires_at) <= now.getTime())) return "";
  const res = await kakaoTokenRequest(env, { grant_type: "refresh_token", refresh_token: t.refresh_token }, now);
  return res.ok ? res.token.access_token : "";
}

export async function kakaoStatus(env, now = new Date()) {
  const t = (await getState(env, KAKAO_TOKEN_KEY)) || {};
  const linked = Boolean(t.refresh_token && (!t.refresh_expires_at || Date.parse(t.refresh_expires_at) > now.getTime()));
  return { key: Boolean(await kakaoKey(env)), linked, linked_at: t.linked_at || "", refresh_expires_at: t.refresh_expires_at || "", scope: t.scope || "" };
}

// 카카오 리프레시 토큰은 두 달짜리이고, 남은 기간이 한 달 아래일 때 갱신하면 새로 나온다. 하루 한 번 보고 미리 갱신한다.
export async function kakaoKeepAlive(env, now = new Date()) {
  const t = await getState(env, KAKAO_TOKEN_KEY);
  if (!t || !t.refresh_token) return { skipped: true };
  const left = t.refresh_expires_at ? Date.parse(t.refresh_expires_at) - now.getTime() : Infinity;
  if (left <= 0) {
    if (!t.warned) {
      await notifyPhone(env, "카카오 연결 끊김", "카카오 로그인이 만료돼 방문 일정을 카카오톡 캘린더에 넣지 못합니다. 텔레그램에 /카카오 를 보내 다시 로그인하세요.", 3);
      await setState(env, KAKAO_TOKEN_KEY, { ...t, warned: true });
    }
    return { expired: true };
  }
  if (left > 25 * 86400000) return { ok: true, refreshed: false };
  if (t.keepalive_at && now.getTime() - Date.parse(t.keepalive_at) < 20 * 3600000) return { ok: true, refreshed: false };
  const res = await kakaoTokenRequest(env, { grant_type: "refresh_token", refresh_token: t.refresh_token }, now);
  const after = (await getState(env, KAKAO_TOKEN_KEY)) || t;
  await setState(env, KAKAO_TOKEN_KEY, { ...after, keepalive_at: now.toISOString() });
  return { ok: res.ok, refreshed: res.ok };
}

function kakaoTime(ms) {
  const step = 5 * 60000;
  return new Date(Math.floor(ms / step) * step).toISOString().replace(".000Z", "Z");
}

export function kakaoEventBody(v) {
  const start = Date.parse(v.start);
  const event = {
    title: clip(v.name, 50),
    time: { start_at: kakaoTime(start), end_at: kakaoTime(start + 60 * 60000), time_zone: "Asia/Seoul", all_day: false, lunar: false },
    description: "AutoReport 방문 알림이 넣은 일정입니다. 출발 1시간 전과 출발할 때 텔레그램으로 이동 시간을 알려 드립니다.",
  };
  if (v.lat != null) event.location = { name: clip(v.name, 100), address: clip(v.label, 200), latitude: v.lat, longitude: v.lon };
  return event;
}

export async function kakaoSyncVisit(env, v) {
  const token = await kakaoAccessToken(env);
  if (!token) return { ok: false, skipped: true };
  const headers = { authorization: `Bearer ${token}`, "content-type": "application/x-www-form-urlencoded;charset=utf-8" };
  try {
    if (v.kakao_event_id) {
      const res = await fetch("https://kapi.kakao.com/v2/api/calendar/update/event/host", {
        method: "POST", headers, body: new URLSearchParams({ event_id: v.kakao_event_id, event: JSON.stringify(kakaoEventBody(v)) }).toString(),
      });
      if (res.ok) return { ok: true, event_id: v.kakao_event_id };
    }
    const res = await fetch("https://kapi.kakao.com/v2/api/calendar/create/event", {
      method: "POST", headers, body: new URLSearchParams({ calendar_id: "primary", event: JSON.stringify(kakaoEventBody(v)) }).toString(),
    });
    const data = (await res.json().catch(() => ({}))) || {};
    if (res.ok && data.event_id) return { ok: true, event_id: String(data.event_id) };
    return { ok: false, error: clip(data.msg || data.error || `HTTP ${res.status}`, 160) };
  } catch {
    return { ok: false, error: "카카오 서버에 연결하지 못했습니다" };
  }
}

export async function kakaoDeleteVisit(env, v) {
  if (!v || !v.kakao_event_id) return { ok: false, skipped: true };
  const token = await kakaoAccessToken(env);
  if (!token) return { ok: false, skipped: true };
  try {
    const res = await fetch(`https://kapi.kakao.com/v2/api/calendar/delete/event?event_id=${encodeURIComponent(v.kakao_event_id)}`, { method: "DELETE", headers: { authorization: `Bearer ${token}` } });
    return { ok: res.ok };
  } catch {
    return { ok: false };
  }
}

async function handleKakaoStart(env, url) {
  if (!(await verify(env.SIGNING_SECRET, "kakao", [], url.searchParams.get("exp"), url.searchParams.get("sig")))) {
    return html(messagePage("링크가 만료됐습니다", "텔레그램에 /카카오 를 다시 보내 새 링크를 받으세요.", "warn"), 403);
  }
  const key = await kakaoKey(env);
  if (!key) return html(messagePage("카카오 앱 키가 없습니다", "텔레그램에 <code>/카카오</code> 를 보내면 준비 순서를 알려 드립니다.", "warn"), 400);
  const exp = nowSeconds() + 900;
  const state = `${exp}.${await sign(env.SIGNING_SECRET, "kakao-state", [], exp)}`;
  const params = new URLSearchParams({ client_id: key, redirect_uri: `${url.origin}/kakao/callback`, response_type: "code", scope: "talk_calendar", state });
  return new Response(null, { status: 302, headers: { location: `https://kauth.kakao.com/oauth/authorize?${params}`, ...SECURITY_HEADERS } });
}

async function handleKakaoCallback(env, url) {
  const [exp, sig] = String(url.searchParams.get("state") || "").split(".");
  if (!(await verify(env.SIGNING_SECRET, "kakao-state", [], exp, sig))) {
    return html(messagePage("확인할 수 없는 요청입니다", "텔레그램에 /카카오 를 보내 처음부터 다시 연결하세요.", "warn"), 403);
  }
  if (url.searchParams.get("error")) {
    return html(messagePage("카카오 연결을 하지 않았습니다", `카카오가 알려 준 이유: ${escapeHtml(clip(url.searchParams.get("error_description") || url.searchParams.get("error"), 160))}`, "warn"), 400);
  }
  const res = await kakaoTokenRequest(env, { grant_type: "authorization_code", redirect_uri: `${url.origin}/kakao/callback`, code: url.searchParams.get("code") || "" });
  if (!res.ok) return html(messagePage("카카오 연결 실패", `카카오가 알려 준 이유: ${escapeHtml(res.error)}`, "warn"), 400);
  const chatId = await telegramChatId(env);
  if (env.TELEGRAM_BOT_TOKEN && chatId) {
    const scoped = String(res.token.scope || "").includes("talk_calendar");
    await telegramCall(env, "sendMessage", { chat_id: chatId, text: scoped
      ? "카카오 톡캘린더를 연결했습니다. 이제 확정한 방문 일정이 카카오톡 캘린더에도 들어갑니다."
      : "카카오 로그인은 됐지만 톡캘린더 권한(talk_calendar)이 빠졌습니다. 카카오 개발자 사이트 동의항목에서 톡캘린더를 켠 뒤 /카카오 로 다시 로그인하세요." });
  }
  return html(messagePage("카카오 톡캘린더를 연결했습니다", "확정한 방문 일정이 카카오톡 캘린더에도 들어갑니다. 이 창은 닫아도 됩니다."), 200);
}

// 폰에서 질문(계획서 C4): 올라온 요약본으로 바로 짧게 답하고, PC 가 다음 동기화(2분 안)에 읽기 전용 규칙으로 자세히 답한다.
const QUESTIONS_KEY = "questions";
const MAX_QUESTIONS = 20;

function newId() {
  const bytes = new Uint8Array(6);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function briefAnswer(question, briefState, now = new Date()) {
  const brief = (briefState && briefState.brief) || {};
  const at = briefState && briefState.at ? Date.parse(briefState.at) : NaN;
  if (!Number.isFinite(at)) return "PC와 아직 동기화되지 않았습니다. PC가 켜지면 답합니다.";
  const minutes = Math.max(0, Math.round((now.getTime() - at) / 60000));
  const k = brief.kpis || {};
  const lines = [`PC 요약(${minutes}분 전): 지연 ${k.overdue || 0}건, 오늘 마감 ${k.due_today || 0}건, 진행 중 ${k.in_progress || 0}건, 승인 대기 ${k.pending || 0}건.`];
  const words = String(question || "").toLowerCase().split(/[\s,.?!]+/).filter((w) => w.length >= 2);
  const hits = (brief.today || []).filter((t) => words.some((w) => `${t.key} ${t.summary}`.toLowerCase().includes(w))).slice(0, 5);
  for (const t of hits) lines.push(`- ${t.key} ${t.summary} (${t.end} 마감)`);
  lines.push(minutes <= PC_SILENT_MINUTES ? "PC가 2분 안에 자세히 답합니다." : "PC가 꺼져 있는 것 같습니다. 켜지면 자세히 답합니다.");
  return lines.join("\n");
}

export async function askQuestion(env, text, now = new Date(), via = "portal") {
  const q = clip(String(text ?? "").replace(/\s+/g, " ").trim(), 300);
  if (!q) return { ok: false, status: 400, error: "질문을 입력하세요" };
  const list = (await getState(env, QUESTIONS_KEY)) || [];
  if (list.filter((x) => now.getTime() - Date.parse(x.asked_at) < 60000).length >= 5) return { ok: false, status: 429, error: "잠시 뒤 다시 물어보세요" };
  const item = { id: newId(), q, asked_at: now.toISOString(), answer: briefAnswer(q, await getState(env, "brief"), now), by: "brief", answered_at: now.toISOString(), via: via === "telegram" ? "telegram" : "portal" };
  await setState(env, QUESTIONS_KEY, [...list, item].slice(-MAX_QUESTIONS));
  return { ok: true, question: item };
}

export async function pendingQuestions(env) {
  const list = (await getState(env, QUESTIONS_KEY)) || [];
  return list.filter((x) => x.by !== "pc").map((x) => ({ id: x.id, q: x.q, asked_at: x.asked_at }));
}

export async function saveAnswers(env, answers, now = new Date()) {
  const list = (await getState(env, QUESTIONS_KEY)) || [];
  const byId = new Map((Array.isArray(answers) ? answers : []).slice(0, 20).map((a) => [clip(a && a.id, 12), clip(a && a.text, 3000)]));
  let saved = 0;
  for (const item of list) {
    if (byId.has(item.id) && byId.get(item.id)) {
      item.answer = byId.get(item.id);
      item.by = "pc";
      item.answered_at = now.toISOString();
      saved += 1;
    }
  }
  if (saved) await setState(env, QUESTIONS_KEY, list);
  const toTelegram = list.filter((x) => x.via === "telegram" && x.by === "pc" && x.answered_at === now.toISOString() && byId.has(x.id));
  if (toTelegram.length && env.TELEGRAM_BOT_TOKEN) {
    const chatId = await telegramChatId(env);
    for (const x of toTelegram) if (chatId) await telegramCall(env, "sendMessage", { chat_id: chatId, text: clip(`Q. ${x.q}\n\n${x.answer}`, 3900) });
  }
  return saved;
}

const TELEGRAM_DOC_MAX = 20 * 1024 * 1024;
const DOC_PREFIX = "doc:";
const DOC_INDEX_KEY = "doc_index";
const DOC_MAX_CHARS = 1_900_000;
const DOC_KEY_RE = /^(dev\/[0-9a-f]{12}\/[^/\\]{1,80}\.html|prep\/[0-9a-f]{12}\/doc\/\d{1,2}|file\/(?:[0-9a-f]{12}|r-[A-Za-z0-9_-]{1,40}|[am]-[0-9a-f]{12}))$/;
const FILE_ID_RE = /^(?:[0-9a-f]{12}|r-[A-Za-z0-9_-]{1,40}|[am]-[0-9a-f]{12})$/;
const DOC_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";

function docMissingPage() {
  return '<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>문서 없음</title></head>'
    + '<body style="font-family:system-ui,sans-serif;padding:24px;line-height:1.6"><h1 style="font-size:18px">아직 폰에 올라오지 않은 문서입니다</h1>'
    + '<p>PC 킴스 허브가 켜져 있으면 다음 동기화(2분 안)에 올립니다. 잠시 뒤 다시 열어 보세요.</p></body></html>';
}

export function isTelegramQuestion(text) {
  const t = String(text || "").trim();
  if (!t || /^(메모|할\s*일|todo)\s*[:：]/i.test(t)) return false;
  if (/[?？]\s*$/.test(t) || /^(질문|검색|찾기)\s*[:：]?\s*\S/.test(t)) return true;
  if (/^\d{1,2}\s*번\s*(?:파일\s*)?(?:을|를)?\s*(?:보내|열어|전송|요약)/.test(t)) return true;
  if (/(파일|첨부|문서|자료|도면|견적서|보고서|사양서|엑셀|pdf|ppt|hwp|xlsx|docx|zip)/i.test(t) && /(찾아\s*(줘|봐|주세요)|어디\s*있(?:어|지|나|나요|어요)?|검색해\s*줘)\s*[?？.]?$/.test(t)) return true;
  // 물음표가 없어도 묻거나 부탁하는 말이면 PC 가 답한다 (2026-12-17 "챗이 너무 못 알아들어"). 평서문은 그대로 메모.
  if (ASK_WORD_RE.test(t) || ASK_END_RE.test(t)) return true;
  return t.length <= 25 && /(오늘\s*할\s*일|지연|마감\s*위험|승인\s*대기|연차|결재\s*문서|이번\s*주|이번\s*달|현황)/.test(t);
}
const ASK_WORD_RE = /(뭐|뭔|무엇|무슨|어떻게|어때|언제|어디|누가|누구|몇\s*(?:개|건|명|일|시|번째)|얼마|왜)/;
const ASK_END_RE = /(줘|주세요|줄래(?:요)?|봐(?:요)?|니|나요|냐|까(?:요)?|인가(?:요)?|있어|있나|있니|됐나|됐니|되나|되니|했나|했니|할래|할까)\s*[.!~]*$/;

const TELEGRAM_HELP = [
  "이 봇에 보낼 수 있는 것",
  "- 할 일: … → PC 허브 승인 대기 (작업 만들기를 눌러야 Jira 가 생김)",
  "- 일정: 12/15 14:00 장소, 주소 → 방문·약속 일정 + 출발 알림 (개인 약속도 됩니다)",
  "- 회의: \"내일 오후 2시 주간 회의\", \"회의: 12/15 14:00 설계 리뷰 (90분)\" → 시작 시각에 폰 '회의 녹음' 앱이 녹음할지 묻고, 녹음은 회의록으로",
  "- 주소: 정확한 주소, 또는 📎 → 위치 → 방금 일정의 주소 고치기",
  "- /일정 → 예정 목록, 일정 취소 abcd",
  "- 메일 요약 (또는 /메일) → 먼저 볼 메일과 번호 버튼: 📅 일정 등록 · ✉️ 회신 초안(+자료) · 🧩 새 개발. 회신이 필요해 보이는 새 메일은 먼저 물어봅니다",
  "- 질문·부탁 → PC가 2분 안에 답 (예: 오늘 할 일, GreencoreMaster 이번 주 어때, 지라에 올라갈 EOL 작업 알려줘). 규칙으로 모르면 Gemini 가 조회해서 답합니다",
  "- 파일: \"EOL 사양서 파일 찾아줘\" → 번호 목록 → \"1번 보내줘\" (메일 첨부·PC 파일을 여기로, 20MB까지), \"1번 요약해줘\" (Claude AI 요약)",
  "- 음성 메시지 → PC가 받아 적어 일정·할 일·메모로 (예: \"내일 오후 2시 그린코어 방문\", \"할 일 견적서 보내기\")",
  "- 그 밖의 평서문 → 오늘 활동 메모 (확실히 메모로 남기려면 \"메모: …\")",
  "- /status 승인 대기·지연, /link 포털 링크, /카카오 카카오톡 캘린더 연결",
].join("\n");

function publicVisit(v) {
  return {
    id: v.id, code: v.id.slice(0, 4), start: v.start, end: new Date(visitEnd(v)).toISOString(), until: hhmm(new Date(visitEnd(v))),
    kind: v.kind || "visit", when: kstLabel(new Date(v.start)), name: v.name, address: v.address || "",
    label: v.label || "", lat: v.lat, lon: v.lon, confirmed: Boolean(v.confirmed), rev: v.rev || 1,
    map: v.lat != null ? mapLink(v.name, v.lat, v.lon) : "",
    candidates: (v.candidates || []).map((c, index) => ({ index, label: c.label, map: mapLink(v.name, c.lat, c.lon), via: c.via })),
    kakao: v.kakao_event_id ? "ok" : v.kakao_error ? `실패: ${v.kakao_error}` : "",
  };
}

// 텔레그램 음성 파일을 PC 대신 받아 넘긴다 (PC 에 봇 토큰을 두지 않기 위해).
async function handlePcTelegramFile(request, env) {
  const body = (await readJson(request)) || {};
  const fileId = String(body.file_id || "");
  if (!/^[A-Za-z0-9_-]{10,200}$/.test(fileId)) return json({ ok: false, error: "file_id" }, 400);
  const info = await telegramCall(env, "getFile", { file_id: fileId });
  const file = info && info.ok ? info.result : null;
  if (!file || !file.file_path || !/^[A-Za-z0-9_./-]{1,200}$/.test(file.file_path)) return json({ ok: false, error: (info && info.description) || "텔레그램에서 파일을 찾지 못했습니다" }, 404);
  if (Number(file.file_size || 0) > 20 * 1024 * 1024) return json({ ok: false, error: "too large" }, 413);
  const res = await fetch(`https://api.telegram.org/file/bot${env.TELEGRAM_BOT_TOKEN}/${file.file_path}`);
  if (!res.ok) return json({ ok: false, error: `HTTP ${res.status}` }, 502);
  return new Response(res.body, { status: 200, headers: { "content-type": "application/octet-stream", "x-file-path": file.file_path.split("/").pop() } });
}

async function handlePcVisit(request, env) {
  const body = (await readJson(request)) || {};
  const origin = new URL(request.url).origin;
  const pack = (v) => (v ? { ok: true, item: publicVisit(v), prompt: visitPrompt(v) } : { ok: false, error: "일정을 찾지 못했습니다. 지났거나 취소된 일정일 수 있습니다." });
  switch (String(body.action || "")) {
    case "add": {
      const v = await addVisit(env, body.text);
      if (v && body.notify) {
        const chatId = await telegramChatId(env);
        const prompt = visitPrompt(v);
        if (env.TELEGRAM_BOT_TOKEN && chatId) await telegramCall(env, "sendMessage", { chat_id: chatId, text: prompt.text, ...(prompt.keyboard.length ? { reply_markup: { inline_keyboard: prompt.keyboard } } : {}) });
      }
      return json(v ? pack(v) : { ok: false, error: "날짜·시각을 알아보지 못했습니다. 예: 일정: 12/15 14:00 그린코어, 경기 화성시 동탄대로 123" });
    }
    case "pick":
      return json(pack(await pickVisit(env, clip(body.id, 12), Number(body.rev), Number(body.index))));
    case "address": {
      const target = await findVisit(env, clip(body.code, 12));
      if (!target) return json({ ok: false, error: "어느 일정의 주소인지 모르겠습니다. 일정 번호(4자리)를 붙여 주세요." });
      const v = await researchVisit(env, target.id, clip(body.query, 120));
      return json(v && v.candidates.length ? pack(v) : { ok: false, error: "그 주소로 찾지 못했습니다. 도로명 주소로 다시 써 주세요.", item: v ? publicVisit(v) : null });
    }
    case "list": {
      const list = ((await getState(env, VISITS_KEY)) || []).filter((x) => Date.parse(x.start) > Date.now());
      return json({ ok: true, items: list.map(publicVisit) });
    }
    case "cancel":
      return json({ ok: await cancelVisit(env, body.code) });
    case "places":
      return json(await tripPlaces(env, body.queries));
    case "route": {
      const res = await tripRoute(env, clip(body.from, 120), clip(body.to, 120), { points: Array.isArray(body.points) ? body.points : null, round_trip: !!body.round_trip });
      return json(res, res.ok ? 200 : 404);
    }
    case "kakao": {
      const status = await kakaoStatus(env);
      return json({ ok: true, status, link: status.key ? await kakaoLoginLink(env, origin) : "", guide: kakaoSetupGuide(origin) });
    }
    default:
      return json({ ok: false, error: "action" }, 400);
  }
}

async function handlePcSync(request, env) {
  const body = await readJson(request);
  if (!body || !Array.isArray(body.changes)) return json({ ok: false, error: "changes 배열이 필요합니다" }, 400);
  const origin = new URL(request.url).origin;
  const incoming = body.changes.map(sanitizeChange).filter(Boolean).slice(0, 300);
  const incomingIds = new Set(incoming.map((c) => c.id));
  const inserted = [];
  for (const change of incoming) {
    const existing = await getChange(env, change.id);
    if (!existing) {
      if (change.status !== "pending") continue;
      await env.DB.prepare(
        "INSERT INTO changes (id, issue_key, type, summary, start_date, end_date, current_end, status, created_at, kind, label, project, revision, approvable) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?)",
      )
        .bind(change.id, change.issue_key, change.type, change.summary, change.start_date, change.end_date, change.current_end, isoNow(),
          change.kind, change.label, change.project, change.revision, change.approvable)
        .run();
      inserted.push(change.id);
      continue;
    }
    if (existing.status === "pending" && change.status === "pending") {
      await env.DB.prepare("UPDATE changes SET summary = ?, start_date = ?, end_date = ?, current_end = ?, label = ?, project = ?, revision = ?, approvable = ? WHERE id = ?")
        .bind(change.summary, change.start_date, change.end_date, change.current_end, change.label, change.project, change.revision, change.approvable, change.id)
        .run();
    } else if (existing.status === "pending" && change.status !== "pending") {
      const status = change.status === "rejected" ? "rejected" : "approved";
      const outcome = change.status === "failed" ? "failed" : change.status === "approved" ? "applied" : null;
      await env.DB.prepare("UPDATE changes SET status = ?, decided_at = ?, decided_via = 'pc', consumed = 1, result = ? WHERE id = ?")
        .bind(status, isoNow(), outcome, change.id)
        .run();
      await telegramRefresh(env, change.id);
    }
  }
  const stale = await env.DB.prepare("SELECT id, kind FROM changes WHERE status = 'pending'").all();
  for (const row of stale.results || []) {
    if (row.kind === "suggestion" && body.suggestions_included !== true) continue;
    if (!incomingIds.has(row.id)) {
      await env.DB.prepare("UPDATE changes SET status = 'withdrawn', decided_at = ?, decided_via = 'pc', consumed = 1 WHERE id = ?").bind(isoNow(), row.id).run();
      await telegramRefresh(env, row.id);
    }
  }
  if (body.brief) await setState(env, "brief", { at: isoNow(), brief: sanitizeBrief(body.brief) });
  const pcAlert = await getState(env, "pc_alert");
  if (pcAlert && pcAlert.for && !pcAlert.recovered) {
    await setState(env, "pc_alert", { ...pcAlert, recovered: isoNow() });
    await notifyPhone(env, "PC 다시 연결됨", "킴스 허브 PC 동기화가 다시 시작됐습니다.", 2);
  }
  for (const id of inserted) {
    const change = await getChange(env, id);
    if (change) await telegramNotifyNew(env, origin, change);
  }
  const decisions = await env.DB.prepare(
    "SELECT id, kind, issue_key, status, decided_at, decided_via, revision FROM changes WHERE consumed = 0 AND status IN ('approved', 'rejected') AND decided_via != 'pc' ORDER BY decided_at",
  ).all();
  const forPc = await takeForPc(env);
  if (forPc.requests.refresh) await setState(env, "pc_requests", {});
  const appSaved = body.app ? await saveAppSnapshot(env, body.app) : false;
  const prepDecisions = await takePrepDecisions(env);
  const devRequests = await takeDevRequests(env);
  const mailActions = await takeMailActions(env);
  return json({ ok: true, inserted, decisions: decisions.results || [], questions: await pendingQuestions(env), ...forPc, app_saved: appSaved, prep_decisions: prepDecisions,
    dev_requests: devRequests, mail_actions: mailActions,
    telegram: Boolean(env.TELEGRAM_BOT_TOKEN && (await telegramChatId(env))) });
}

async function handlePcAck(request, env) {
  const body = await readJson(request);
  const results = Array.isArray(body && body.results) ? body.results.slice(0, 200) : [];
  for (const item of results) {
    const id = clip(item && item.id, 12);
    if (!ID_RE.test(id)) continue;
    const outcome = item.ok === false ? "failed" : item.status === "rejected" ? null : "applied";
    await env.DB.prepare("UPDATE changes SET consumed = 1, result = ?, result_error = ? WHERE id = ?")
      .bind(outcome, clip(item.error, 200), id)
      .run();
    await telegramRefresh(env, id);
  }
  return json({ ok: true, acked: results.length });
}

async function handleTelegramSetup(request, env) {
  if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_WEBHOOK_SECRET) return json({ ok: false, error: "TELEGRAM_BOT_TOKEN / TELEGRAM_WEBHOOK_SECRET 시크릿이 없습니다" }, 400);
  const origin = new URL(request.url).origin;
  const hook = await telegramCall(env, "setWebhook", {
    url: `${origin}/tg/webhook`,
    secret_token: env.TELEGRAM_WEBHOOK_SECRET,
    allowed_updates: ["message", "callback_query"],
  });
  const code = String(100000 + (crypto.getRandomValues(new Uint32Array(1))[0] % 900000));
  await setState(env, "telegram_pairing", { code, until: nowSeconds() + 900 });
  return json({ ok: Boolean(hook.ok), webhook: hook.description || "", pairing_code: code });
}

async function handleSendLink(request, env) {
  const chatId = await telegramChatId(env);
  if (!chatId) return json({ ok: false, error: "텔레그램이 연결되지 않았습니다" }, 409);
  const link = await loginLink(env, new URL(request.url).origin);
  const res = await telegramCall(env, "sendMessage", {
    chat_id: chatId,
    text: "킴스 허브 링크 (12시간 유효)",
    reply_markup: { inline_keyboard: [[{ text: "킴스 허브 열기", url: link }]] },
  });
  return json({ ok: Boolean(res.ok) });
}

async function handleTelegramWebhook(request, env) {
  const secret = request.headers.get("x-telegram-bot-api-secret-token") || "";
  if (!env.TELEGRAM_WEBHOOK_SECRET || !timingSafeEqual(secret, env.TELEGRAM_WEBHOOK_SECRET)) return new Response("forbidden", { status: 403 });
  const update = (await readJson(request)) || {};
  const origin = new URL(request.url).origin;
  const chatId = await telegramChatId(env);
  if (update.message && update.message.chat) {
    const from = String(update.message.chat.id);
    const text = String(update.message.text || "").trim();
    const pairing = await getState(env, "telegram_pairing");
    const startMatch = /^\/start\s+(\d{6})$/.exec(text);
    if (startMatch && pairing && pairing.until > nowSeconds() && timingSafeEqual(startMatch[1], pairing.code)) {
      await setState(env, "telegram_chat", { chat_id: from, paired_at: isoNow() });
      await setState(env, "telegram_pairing", { code: "", until: 0 });
      await telegramCall(env, "sendMessage", { chat_id: from, text: "연결됐습니다. Jira 변경 승인 요청이 여기로 옵니다. /link 로 포털 링크를 받을 수 있습니다." });
      return new Response("ok");
    }
    if (from !== chatId) return new Response("ok");
    const send = (prompt) => telegramCall(env, "sendMessage", { chat_id: from, text: prompt.text, ...(prompt.keyboard && prompt.keyboard.length ? { reply_markup: { inline_keyboard: prompt.keyboard } } : {}) });
    const voice = update.message.voice || update.message.audio;
    if (voice && voice.file_id) {
      if (Number(voice.file_size || 0) > 20 * 1024 * 1024 || Number(voice.duration || 0) > 600) {
        await send({ text: "10분, 20MB 넘는 음성은 받지 않습니다. 짧게 나눠 보내 주세요." });
      } else {
        await pushState(env, INBOX_KEY, { id: newId(), at: isoNow(), kind: "voice", text: "", file_id: clip(voice.file_id, 200), duration: Number(voice.duration || 0) }, 50);
        await send({ text: "음성을 받았습니다. PC가 안에서 받아 적은 뒤 일정·할 일·메모로 나눠 넣고 알려 드립니다 (PC가 켜져 있으면 2~3분)." });
      }
      return new Response("ok");
    }
    const venue = update.message.venue;
    const pin = venue ? venue.location : update.message.location;
    const addrMatch = /^주소\s*([0-9a-f]{4,12})?\s*[:：]\s*(.+)$/s.exec(text);
    if (pin && Number.isFinite(pin.latitude) && Number.isFinite(pin.longitude)) {
      const target = await findVisit(env);
      if (!target) {
        await send({ text: "어느 일정의 위치인지 모르겠습니다. 먼저 \"일정: 12/15 14:00 장소\"를 보낸 뒤 위치를 첨부해 주세요." });
      } else {
        const label = venue ? clip([venue.address, venue.title].filter(Boolean).join(" ").trim(), 80) : await reverseLabel(env, pin.latitude, pin.longitude);
        const place = { lat: pin.latitude, lon: pin.longitude, label: label || `지도에서 고른 위치 (${round5(pin.latitude)}, ${round5(pin.longitude)})` };
        const v = await confirmVisit(env, target.id, place);
        await send(v ? visitPrompt(v) : { text: "일정을 찾지 못했습니다. /일정 으로 목록을 보세요." });
      }
      return new Response("ok");
    }
    if (addrMatch) {
      const target = await findVisit(env, addrMatch[1] || "");
      if (!target) {
        await send({ text: "어느 일정의 주소인지 모르겠습니다. /일정 으로 번호를 보고 \"주소 abcd: 정확한 주소\"처럼 보내 주세요." });
      } else {
        const v = await researchVisit(env, target.id, addrMatch[2].trim());
        await send(v && v.candidates.length ? visitPrompt(v)
          : { text: `"${clip(addrMatch[2].trim(), 60)}"(으)로 찾지 못했습니다. 도로명 주소(예: 경기 화성시 동탄대로 123)로 다시 보내거나 📎 → 위치에서 지도로 찍어 보내 주세요.` });
      }
      return new Response("ok");
    }
    const kakaoKeyMatch = /^\/(?:카카오키|kakaokey)\s+(\S+)(?:\s+(\S+))?$/i.exec(text);
    if (kakaoKeyMatch) {
      await telegramCall(env, "deleteMessage", { chat_id: from, message_id: update.message.message_id });
      const ok = await saveKakaoKey(env, kakaoKeyMatch[1], kakaoKeyMatch[2] || "");
      await send({ text: ok ? "카카오 앱 키를 저장했고 보내신 메시지는 지웠습니다. 이제 /카카오 를 보내 로그인하세요. 주소 검색도 카카오 검색으로 바뀝니다." : "키 모양이 아닙니다. 카카오 개발자 사이트 앱 키의 REST API 키를 그대로 붙여 넣어 주세요." });
      return new Response("ok");
    }
    if (/^\/(?:카카오|kakao)$/i.test(text)) {
      const status = await kakaoStatus(env);
      if (!status.key) {
        await send({ text: kakaoSetupGuide(origin) });
      } else {
        const head = status.linked ? `카카오톡 캘린더 연결됨 (${status.linked_at.slice(0, 10)}). 다시 로그인하려면 아래 버튼.` : "아래 버튼으로 카카오 로그인 후 톡캘린더 권한에 동의하세요. 링크는 12시간 유효합니다.";
        await send({ text: head, keyboard: [[{ text: "카카오 로그인", url: await kakaoLoginLink(env, origin) }]] });
      }
      return new Response("ok");
    }
    if (/^\/?메일(?:\s*요약)?\s*[?？]?$/.test(text)) {
      await send(await mailDigest(env));
      return new Response("ok");
    }
    if (/^\/?(?:help|도움말|start)$/i.test(text)) {
      await send({ text: TELEGRAM_HELP });
      return new Response("ok");
    }
    if (text === "/link") {
      const link = await loginLink(env, origin);
      await telegramCall(env, "sendMessage", { chat_id: from, text: "킴스 허브 링크 (12시간 유효)", reply_markup: { inline_keyboard: [[{ text: "킴스 허브 열기", url: link }]] } });
    } else if (/^(?:일정|방문|출장|약속|미팅|회의)\s*[:：]?\s*\d/.test(text) || naturalVisitText(text)) {
      const visit = await addVisit(env, /^(?:일정|방문|출장|약속|미팅|회의)\s*[:：]?\s*\d/.test(text) ? text : naturalVisitText(text));
      await send(visit ? visitPrompt(visit) : { text: "날짜를 알아보지 못했습니다. 예: 일정: 12/15 14:00 그린코어, 경기 화성시 동탄대로 123" });
    } else if (/^일정\s*취소\s+(\S+)$/.test(text)) {
      const ok = await cancelVisit(env, /^일정\s*취소\s+(\S+)$/.exec(text)[1]);
      await telegramCall(env, "sendMessage", { chat_id: from, text: ok ? "취소했습니다." : "그 번호의 일정을 찾지 못했습니다. /일정 으로 목록을 보세요." });
    } else if (text === "/일정" || text === "/visits" || text === "일정") {
      await telegramCall(env, "sendMessage", { chat_id: from, text: await listVisits(env) });
    } else if (isTelegramQuestion(text)) {
      const res = await askQuestion(env, text.replace(/^(질문)\s*[:：]?\s*/, ""), new Date(), "telegram");
      await send({ text: res.ok ? res.question.answer : res.error });
    } else if (text && !text.startsWith("/")) {
      const item = inboxKind(text);
      if (item.text) {
        await pushState(env, INBOX_KEY, { id: newId(), at: isoNow(), kind: item.kind, text: clip(item.text, 300) }, 50);
        await telegramCall(env, "sendMessage", { chat_id: from, text: item.kind === "todo"
          ? "할 일로 받았습니다. PC 킴스 허브의 승인 대기에 올라가고, '작업 만들기'를 눌러야 Jira 가 생깁니다."
          : "메모로 받았습니다. PC가 오늘 활동 기록에 남깁니다. 할 일이면 '할 일: …' 로 보내 주세요." });
      }
    } else if (text === "/status") {
      const pending = await env.DB.prepare("SELECT COUNT(*) AS n FROM changes WHERE status = 'pending'").first();
      const brief = await getState(env, "brief");
      const k = (brief && brief.brief && brief.brief.kpis) || {};
      await telegramCall(env, "sendMessage", { chat_id: from, text: `승인 대기 ${pending ? pending.n : 0}건 · 지연 ${k.overdue ?? "-"} · 오늘 마감 ${k.due_today ?? "-"}` });
    }
    return new Response("ok");
  }
  const query = update.callback_query;
  if (query && query.message && query.message.chat) {
    if (String(query.message.chat.id) !== chatId) return new Response("ok");
    const match = /^([ar]):([0-9a-z]{12})$/.exec(String(query.data || ""));
    let answer = "알 수 없는 버튼입니다";
    const pick = /^v:([0-9a-f]{12}):(\d{1,3}):(\d)$/.exec(String(query.data || ""));
    if (pick) {
      const v = await pickVisit(env, pick[1], Number(pick[2]), Number(pick[3]));
      answer = v ? "주소를 확정했습니다." : "이미 지난 일정이거나 후보가 바뀌었습니다. /일정 으로 확인하세요.";
      if (v) {
        const prompt = visitPrompt(v);
        await telegramCall(env, "editMessageText", { chat_id: chatId, message_id: query.message.message_id, text: prompt.text, reply_markup: { inline_keyboard: prompt.keyboard } });
      }
    }
    const mailPick = MAIL_BUTTON_RE.exec(String(query.data || ""));
    if (mailPick) answer = await mailCallback(env, chatId, query, mailPick[1], mailPick[2]);
    const prepPick = PREP_BUTTON_RE.exec(String(query.data || ""));
    if (prepPick) {
      const action = prepPick[2] === "a" ? "approve" : "dismiss";
      const res = await appPrepDecide(env, { id: prepPick[1], action });
      answer = res.ok ? (action === "approve" ? "승인했습니다. PC가 2분 안에 처리합니다." : "필요 없음으로 넘겼습니다.") : res.error;
      if (res.ok) {
        await telegramCall(env, "editMessageText", { chat_id: chatId, message_id: query.message.message_id,
          text: clip(`${String(query.message.text || "").trim()}\n\n${action === "approve" ? "✅ 승인함 (텔레그램) · PC가 처리하는 중" : "🚫 필요 없음 (텔레그램)"}`, 4000) });
      }
    }
    if (match) {
      const res = await decide(env, match[2], match[1] === "a" ? "approve" : "reject", "telegram");
      answer = res.ok ? (match[1] === "a" ? "승인했습니다. PC가 곧 반영합니다." : "거절했습니다.") : res.error;
      await telegramRefresh(env, match[2]);
    }
    await telegramCall(env, "answerCallbackQuery", { callback_query_id: query.id, text: answer });
  }
  return new Response("ok");
}

async function handleAct(request, env, url, id, decision) {
  const exp = url.searchParams.get("exp") || "";
  const sig = url.searchParams.get("sig") || "";
  if (!ID_RE.test(id) || !DECISIONS[decision] || !(await verify(env.SIGNING_SECRET, "act", [id, decision], exp, sig))) {
    return html(messagePage("링크가 만료됐습니다", "이 버튼은 12시간 동안만 쓸 수 있습니다. 포털이나 PC 허브에서 처리하세요.", "warn"), 403);
  }
  const change = await getChange(env, id);
  if (!change) return html(messagePage("요청을 찾을 수 없습니다", "PC와 아직 동기화되지 않았거나 이미 정리된 요청입니다.", "warn"), 404);
  if (request.method === "GET") {
    if (change.status !== "pending") return html(messagePage("이미 처리됨", `이 요청은 이미 처리됐습니다 (${change.status}).`, "info"));
    if (decision === "approve" && !change.approvable) return html(messagePage("PC에서 보완 필요", "품질 조건을 통과하지 못한 제안이라 PC 대시보드에서 보완한 뒤 승인할 수 있습니다.", "warn"), 409);
    return html(actConfirmPage(change, decision, `${url.pathname}?exp=${exp}&sig=${sig}`));
  }
  const res = await decide(env, id, decision, "act");
  if (res.ok) await telegramRefresh(env, id);
  const message = res.ok ? (decision === "approve" ? "승인했습니다. PC가 곧 Jira에 반영합니다." : "거절했습니다.") : res.error;
  if ((request.headers.get("accept") || "").includes("text/html")) return html(messagePage(res.ok ? "처리 완료" : "처리 안 됨", message, res.ok ? "ok" : "warn"), res.ok ? 200 : 409);
  return json({ ok: res.ok, message }, res.ok ? 200 : 409);
}

async function handlePortalData(request, env) {
  const pending = await env.DB.prepare(
    "SELECT id, kind, issue_key, type, summary, start_date, end_date, current_end, label, project, approvable, created_at FROM changes WHERE status = 'pending' ORDER BY kind, created_at",
  ).all();
  const recent = await env.DB.prepare("SELECT id, kind, issue_key, type, summary, status, decided_via, result FROM changes WHERE status != 'pending' ORDER BY decided_at DESC LIMIT 10").all();
  const brief = await getState(env, "brief");
  const questions = ((await getState(env, QUESTIONS_KEY)) || []).slice(-10).reverse();
  return json({
    ok: true,
    questions,
    pending: pending.results || [],
    recent: recent.results || [],
    brief: brief ? brief.brief : {},
    brief_at: brief ? brief.at : "",
    telegram: Boolean(env.TELEGRAM_BOT_TOKEN && (await telegramChatId(env))),
  });
}

// --- 킴스 허브 앱 (PC 허브와 같은 화면) ---------------------------------------------------
// PC 가 /api/pc/sync 로 올린 앱 자료(작업·근태·메일 미리보기·내 파일·대시보드)에
// 포털이 원본을 가진 방문 일정·승인 대기·질문을 더해 /api/app/snapshot 으로 준다.
const APP_KEY = "app_snapshot";
const APP_MAX_BYTES = 1800000;
const VISIT_START_RE = /^(?:일정|방문|출장|약속|미팅|회의)\s*[:：]?\s*\d/;

export async function saveAppSnapshot(env, app) {
  if (!app || typeof app !== "object" || !Array.isArray(app.tasks)) return false;
  const text = JSON.stringify(app);
  if (text.length > APP_MAX_BYTES) return false;
  await setState(env, APP_KEY, { at: isoNow(), app });
  return true;
}

function appVisit(v) {
  const p = publicVisit(v);
  return { id: `v-${p.id}`, kind: p.kind, title: p.name, start: p.start, end: p.end, all_day: false, place: p.label || p.address,
    code: p.code, confirmed: p.confirmed, map: p.map, kakao: p.kakao };
}

const PREP_DECISIONS_KEY = "prep_decisions";
const PREP_BUTTON_RE = /^p:([0-9a-f]{12}):([ad])$/;
const MAIL_ACTIONS_KEY = "mail_actions";
const MAIL_BUTTON_RE = /^m:([0-9a-f]{12}):(r[01]|q[0-3][01]|x|e|E|d|D|c)$/;
const SEND_BUTTON_RE = /^(?:p:[0-9a-f]{12}:[ad]|m:[0-9a-f]{12}:(?:r[01]|x|e|d))$/;
const MAIL_STYLE = ["알아서", "확인·수락", "일정 조율", "자료 요청"];
const MAIL_AUTO_FROM = /(no-?reply|donotreply|mailer|발신전용|newsletter|webmaster|알림)/i;
const MAIL_AUTO_SUBJ = /(^\s*[\[(]\s*광고\s*[\])]|스팸\s*관리|뉴스레터|웹진|webzine|수신\s*거부|근태\s*알림|발신\s*전용)/i;

async function snapshotMail(env, id) {
  const saved = await getState(env, APP_KEY);
  return ((saved && saved.app && saved.app.mails) || []).find((m) => m.id === id) || null;
}

function mailClean(value, n) {
  return String(value || "").replace(/[,，\n]+/g, " ").replace(/\s+/g, " ").trim().slice(0, n);
}

export function mailEventText(g) {
  const [, mo, d] = String(g.date || "").split("-").map(Number);
  const minutes = Math.max(10, Math.min(Number(g.minutes) || 60, 600));
  const place = mailClean(g.place, 60);
  return `회의: ${mo}/${d} ${g.time} ${mailClean(g.title, 50) || "메일 일정"}${place ? `, ${place}` : ""} (${minutes}분)`;
}

function mailDay(g) {
  const [y, mo, d] = String(g.date || "").split("-").map(Number);
  return `${mo}/${d}(${"일월화수목금토"[new Date(Date.UTC(y, mo - 1, d)).getUTCDay()]})`;
}

export function mailDevName(subject) {
  const s = String(subject || "").replace(/^\s*((re|fw|fwd|회신|답장|전달)\s*[:：]\s*|\[[^\]]{1,24}\]\s*)+/gi, "").replace(/[\\/:*?"<>|]/g, " ");
  return s.replace(/\s+/g, " ").trim().slice(0, 40) || "메일 개발";
}

export async function mailAction(env, body, via = "phone", now = new Date()) {
  const id = clip(body && body.id, 12);
  const action = String((body && body.action) || "");
  if (!/^[0-9a-f]{12}$/.test(id) || !["reply", "dev", "event", "skip"].includes(action)) return { ok: false, error: "잘못된 요청입니다" };
  const mail = await snapshotMail(env, id);
  if (!mail) return { ok: false, error: "메일을 찾지 못했습니다. PC와 동기화된 뒤 다시 해 주세요." };
  if (action === "event") {
    const g = { date: String(body.date || ""), time: String(body.time || ""), title: body.title || (mail.guess && mail.guess.title) || mail.subject, place: body.place || "", minutes: body.minutes || 60 };
    if (!/^\d{4}-\d{2}-\d{2}$/.test(g.date) || !/^\d{2}:\d{2}$/.test(g.time)) return { ok: false, error: "날짜와 시간을 넣어 주세요" };
    const v = await addVisit(env, mailEventText(g), now);
    if (!v) return { ok: false, error: "일정을 넣지 못했습니다" };
    return { ok: true, visit: v, message: `일정을 넣었습니다: ${kstLabel(new Date(v.start))} ${v.name}. 시작 전에 알려 드립니다.` };
  }
  const item = { id, action, via: via === "telegram" ? "telegram" : "phone", at: now.toISOString() };
  if (action === "reply") Object.assign(item, { docs: Boolean(body.docs), style: Math.max(0, Math.min(3, Number(body.style) || 0)), note: clip(String(body.note || ""), 300) });
  if (action === "dev") item.name = clip(String(body.name || "") || mailDevName(mail.subject), 60);
  await pushState(env, MAIL_ACTIONS_KEY, item, 30);
  if (action === "skip") return { ok: true, message: "알겠습니다. 이 메일은 다시 묻지 않습니다." };
  const what = action === "reply" ? `회신 초안${item.docs ? " + 자료 초안" : ""}` : `새 개발 "${item.name}"`;
  return { ok: true, message: `${what}을 PC에 넘겼습니다. 다음 동기화(2분 안)에 처리하고 알려 드립니다.` };
}

export async function takeMailActions(env) {
  const list = (await getState(env, MAIL_ACTIONS_KEY)) || [];
  if (list.length) await setState(env, MAIL_ACTIONS_KEY, []);
  return list;
}

export async function mailDigest(env, now = new Date()) {
  const saved = await getState(env, APP_KEY);
  const mails = ((saved && saved.app && saved.app.mails) || []).filter((m) => m.box !== "SENT" && !MAIL_AUTO_FROM.test(`${m.email || ""} ${m.from || ""}`) && !MAIL_AUTO_SUBJ.test(m.subject || ""));
  if (!mails.length) return { text: "PC에서 받은 메일 기록이 아직 없습니다. PC가 켜져 있고 메일 확장이 메일 탭을 보고 있는지 확인해 주세요." };
  const since = new Date(now.getTime() + 9 * 3600 * 1000 - 2 * 86400000).toISOString().slice(0, 10);
  const open = (m) => (m.reply || []).length && !m.answer;
  const pick = mails.filter((m) => !m.seen || String(m.date || "").slice(0, 10) >= since || open(m))
    .sort((a, b) => (open(b) ? 1 : 0) - (open(a) ? 1 : 0) || (a.seen ? 1 : 0) - (b.seen ? 1 : 0) || String(b.date).localeCompare(String(a.date)));
  const top = pick.slice(0, 6);
  const lines = [`메일 요약 (안 읽음·최근 2일) — ${pick.length}통, 안 읽음 ${pick.filter((m) => !m.seen).length}, 회신 필요해 보임 ${pick.filter(open).length}`, ""];
  top.forEach((m, i) => lines.push(`${i + 1}. ${m.from || m.email} · ${clip(m.subject, 60)}${open(m) ? ` — 회신 필요(${m.reply.join("·")})` : ""}${m.seen ? "" : " · 안 읽음"}`));
  if (pick.length > top.length) lines.push(`외 ${pick.length - top.length}통은 킴스 허브 메일 화면에서 보세요.`);
  lines.push("", "번호 버튼으로 이 메일로 할 일을 고르세요: 📅 일정 등록 · ✉️ 회신 초안 · 🧩 새 개발");
  return { text: lines.join("\n"), keyboard: top.map((m, i) => [
    { text: `${i + 1}. 📅 일정`, callback_data: `m:${m.id}:e` }, { text: `${i + 1}. ✉️ 회신`, callback_data: `m:${m.id}:r0` }, { text: `${i + 1}. 🧩 개발`, callback_data: `m:${m.id}:d` }]) };
}

async function mailCallback(env, chatId, query, mid, code) {
  const mail = await snapshotMail(env, mid);
  const head = mail ? `${mail.from || mail.email} · ${mail.subject}` : "메일";
  const edit = (text, keyboard) => telegramCall(env, "editMessageText", { chat_id: chatId, message_id: query.message.message_id, text: clip(text, 4000), ...(keyboard ? { reply_markup: { inline_keyboard: keyboard } } : {}) });
  if (code === "c") {
    await edit(`${head}\n\n취소했습니다.`);
    return "취소했습니다";
  }
  if (!mail) return "메일을 찾지 못했습니다. PC와 동기화된 뒤(2분 안) 다시 눌러 주세요.";
  if (code === "r0" || code === "r1") {
    const d = code[1];
    await edit(`${head}\n\n어떤 회신인가요?${d === "1" ? "\n(회신에 필요할 것 같은 자료 초안도 같이 만듭니다)" : ""}`, [
      MAIL_STYLE.map((s, i) => ({ text: s, callback_data: `m:${mid}:q${i}${d}` })),
      [{ text: d === "1" ? "자료 초안 빼기" : "📎 자료 초안도 같이", callback_data: `m:${mid}:r${d === "1" ? 0 : 1}` }, { text: "취소", callback_data: `m:${mid}:c` }]]);
    return "어떤 회신인지 골라 주세요";
  }
  if (code[0] === "q") {
    const res = await mailAction(env, { id: mid, action: "reply", style: Number(code[1]), docs: code[2] === "1" }, "telegram");
    if (res.ok) await edit(`${head}\n\n✅ 회신 초안${code[2] === "1" ? " + 자료 초안" : ""} 맡김 (${MAIL_STYLE[Number(code[1])]}). Claude가 PC에 저장된 본문으로 쓰면 승인 대기로 알려 드립니다. 메일은 보내지 않습니다.`);
    return res.ok ? "맡겼습니다" : res.error;
  }
  if (code === "x") {
    const res = await mailAction(env, { id: mid, action: "skip" }, "telegram");
    if (res.ok) await edit(`${head}\n\n괜찮아요 — 이 메일은 다시 묻지 않습니다.`);
    return res.ok ? "알겠습니다" : res.error;
  }
  if (code === "e") {
    const g = mail.guess || {};
    if (g.date && g.time) {
      await edit(`${head}\n\n이 일정으로 넣을까요?\n${mailDay(g)} ${g.time} · ${g.title}${g.place ? ` · ${g.place}` : ""}`,
        [[{ text: "넣기", callback_data: `m:${mid}:E` }, { text: "취소", callback_data: `m:${mid}:c` }]]);
      return "일정을 확인해 주세요";
    }
    const day = g.date ? mailDay(g).replace(/\(.\)/, "") : "12/18";
    await telegramCall(env, "sendMessage", { chat_id: chatId, text: `${head}\n\n메일에서 ${g.date ? "시간" : "날짜와 시간"}을 찾지 못했습니다. "회의: ${day} 14:00 ${mailClean(g.title || mailDevName(mail.subject), 30)}, 장소" 처럼 보내 주시면 넣습니다.` });
    return g.date ? "시간을 찾지 못했습니다" : "날짜를 찾지 못했습니다";
  }
  if (code === "E") {
    const res = await mailAction(env, { id: mid, action: "event", ...(mail.guess || {}) }, "telegram");
    if (res.ok) {
      await edit(`${head}\n\n✅ ${res.message}`);
      const prompt = visitPrompt(res.visit);
      if (prompt.keyboard && prompt.keyboard.length) await telegramCall(env, "sendMessage", { chat_id: chatId, text: prompt.text, reply_markup: { inline_keyboard: prompt.keyboard } });
    }
    return res.ok ? "일정을 넣었습니다" : res.error;
  }
  if (code === "d") {
    await edit(`${head}\n\n새 개발 "${mailDevName(mail.subject)}"을 만들까요?\n메일 본문(PC에 저장된 것)이 요구사항이 되고, Claude가 요구사항 분석서부터 준비해 승인 대기로 알려 드립니다. 이름을 바꾸려면 킴스 허브 메일 화면에서 만드세요.`,
      [[{ text: "만들기", callback_data: `m:${mid}:D` }, { text: "취소", callback_data: `m:${mid}:c` }]]);
    return "개발 이름을 확인해 주세요";
  }
  if (code === "D") {
    const res = await mailAction(env, { id: mid, action: "dev" }, "telegram");
    if (res.ok) await edit(`${head}\n\n✅ ${res.message}`);
    return res.ok ? "맡겼습니다" : res.error;
  }
  return "알 수 없는 버튼입니다";
}
const PREP_MARKS_KEY = "prep_marks";
const PREP_ACTIONS = { approve: "최종 완료 승인", redo: "다시 준비", dismiss: "필요 없음" };

export async function appPrepDecide(env, body, now = new Date()) {
  const id = clip(body && body.id, 12);
  const action = String((body && body.action) || "");
  if (!/^[0-9a-f]{12}$/.test(id) || !PREP_ACTIONS[action]) return { ok: false, error: "잘못된 요청입니다" };
  const saved = await getState(env, APP_KEY);
  const item = ((saved && saved.app && saved.app.prep) || []).find((x) => x.id === id);
  if (!item) return { ok: false, error: "준비 항목을 찾지 못했습니다" };
  if (action === "approve" && item.status !== "review") return { ok: false, error: "승인 대기 상태가 아닙니다" };
  await pushState(env, PREP_DECISIONS_KEY, { id, action, comment: clip(String((body && body.comment) || ""), 300), at: now.toISOString() }, 50);
  const marks = (await getState(env, PREP_MARKS_KEY)) || {};
  marks[id] = { action, at: now.toISOString() };
  await setState(env, PREP_MARKS_KEY, marks);
  return { ok: true, message: `${PREP_ACTIONS[action]}을 PC에 넘겼습니다. 다음 동기화(2분 안)에 처리합니다.` };
}

const DEV_REQUESTS_KEY = "dev_requests";

export async function appDevRequest(env, body, kind, now = new Date()) {
  if (kind === "stage") {
    const id = clip(body && body.id, 12);
    const stage = String((body && body.stage) || "");
    if (!/^[0-9a-f]{12}$/.test(id) || !["design", "manual", "slides"].includes(stage)) return { ok: false, error: "다시 만들 수 있는 단계가 아닙니다" };
    await pushState(env, DEV_REQUESTS_KEY, { type: "stage", id, stage, at: now.toISOString() }, 20);
    return { ok: true, message: "다시 만들기를 PC에 넘겼습니다. 다음 동기화(2분 안)에 Claude에게 맡깁니다." };
  }
  if (kind === "change") {
    const id = clip(body && body.id, 12);
    const text = clip(String((body && body.text) || "").trim(), 4000);
    if (!/^[0-9a-f]{12}$/.test(id) || text.length < 4) return { ok: false, error: "바뀐 요구사항을 적어 주세요" };
    await pushState(env, DEV_REQUESTS_KEY, { type: "change", id, text, at: now.toISOString() }, 20);
    return { ok: true, message: "요구사항 변경을 PC에 넘겼습니다. 다음 동기화(2분 안)에 영향 분석을 맡깁니다." };
  }
  const name = clip(String((body && body.name) || "").trim(), 60);
  const requirements = clip(String((body && body.requirements) || "").trim(), 20000);
  if (!name || /[\\/:*?"<>|]/.test(name)) return { ok: false, error: "개발 이름을 확인해 주세요" };
  if (requirements.length < 10) return { ok: false, error: "요구사항을 조금 더 자세히 적어 주세요" };
  const start = /^\d{4}-\d{2}-\d{2}$/.test(String((body && body.start) || "")) ? body.start : "";
  await pushState(env, DEV_REQUESTS_KEY, { type: "new", name, requirements, repo: clip(String((body && body.repo) || ""), 60), start, at: now.toISOString() }, 20);
  return { ok: true, message: "새 개발을 PC에 넘겼습니다. 다음 동기화(2분 안)에 요구사항 분석을 맡깁니다." };
}

// 파일 [AI 요약]·[폰에서 보기]: PC 가 다음 동기화에 파일을 읽어 Claude 에게 맡기거나 /hub/file/<id> 로 올린다.
export async function appFileRequest(env, body, now = new Date()) {
  const id = String((body && body.id) || "");
  const act = String((body && body.act) || "");
  if (!FILE_ID_RE.test(id) || !["summary", "view", "audio"].includes(act) || (act === "audio" && !id.startsWith("m-"))) return { ok: false, error: "그 파일은 요청할 수 없습니다" };
  await pushState(env, DEV_REQUESTS_KEY, { type: "file", id, act, at: now.toISOString() }, 20);
  if (act === "audio") return { ok: true, message: "PC에 넘겼습니다. 다음 동기화(2분 안)에 PC가 녹음 파일을 텔레그램으로 보냅니다(20MB까지)." };
  return { ok: true, message: act === "summary"
    ? "PC에 넘겼습니다. 다음 동기화(2분 안)에 PC가 파일을 읽어 Claude에게 요약을 맡깁니다."
    : "PC에 넘겼습니다. PC가 파일을 읽어 올리면(2분 안) 텔레그램으로 알려 드립니다." };
}

const MEETING_INFO_MAX = { title: 60, place: 80, attendees: 200, purpose: 200 };

function meetingInfo(raw) {
  const out = {};
  for (const [k, max] of Object.entries(MEETING_INFO_MAX)) {
    if (raw && Object.prototype.hasOwnProperty.call(raw, k) && raw[k] !== null && raw[k] !== undefined) {
      out[k] = String(raw[k]).replace(/[\u0000-\u001f\u007f]/g, " ").replace(/\s+/g, " ").trim().slice(0, max).trim();
    }
  }
  return out;
}

export async function appMeetingRequest(env, body, now = new Date()) {
  const id = String((body && body.id) || "");
  const act = String((body && body.act) || "");
  if (act === "pre") {
    const info = meetingInfo(body && body.info);
    if (!Object.values(info).some(Boolean)) return { ok: false, error: "넣은 내용이 없습니다" };
    await pushState(env, DEV_REQUESTS_KEY, { type: "meeting", act: "pre", info, day: new Date(now.getTime() + 9 * 3600 * 1000).toISOString().slice(0, 10), at: now.toISOString() }, 20);
    return { ok: true, message: "회의 정보를 PC에 넘겼습니다. 녹음이 회의록이 될 때 채웁니다." };
  }
  if (!/^[0-9a-f]{12}$/.test(id) || !["title", "info"].includes(act)) return { ok: false, error: "그 회의는 바꿀 수 없습니다" };
  const info = act === "title" ? meetingInfo({ title: body && body.title }) : meetingInfo(body && body.info);
  if ("title" in info && !info.title) return { ok: false, error: act === "title" ? "제목을 넣어 주세요" : "회의 제목은 비울 수 없습니다" };
  if (!Object.keys(info).length) return { ok: false, error: "바꿀 내용이 없습니다" };
  await pushState(env, DEV_REQUESTS_KEY, act === "title" ? { type: "meeting", id, act, title: info.title, at: now.toISOString() }
    : { type: "meeting", id, act, info, at: now.toISOString() }, 20);
  const saved = await getState(env, APP_KEY);
  const meetings = saved && saved.app && Array.isArray(saved.app.meetings) ? saved.app.meetings : [];
  const hit = meetings.find((m) => m && m.id === id);
  if (hit) {
    Object.assign(hit, info);
    await setState(env, APP_KEY, saved);
  }
  return { ok: true, ...(info.title ? { title: info.title } : {}), message: act === "title"
    ? "제목을 바꿨습니다. PC의 회의록 제목도 다음 동기화(2분 안)에 바뀝니다."
    : "회의 정보를 고쳤습니다. PC의 회의록도 다음 동기화(2분 안)에 바뀝니다." };
}

export async function takeDevRequests(env) {
  const list = (await getState(env, DEV_REQUESTS_KEY)) || [];
  if (list.length) await setState(env, DEV_REQUESTS_KEY, []);
  return list;
}

export async function takePrepDecisions(env) {
  const list = (await getState(env, PREP_DECISIONS_KEY)) || [];
  if (list.length) await setState(env, PREP_DECISIONS_KEY, []);
  return list;
}

export async function appSnapshot(env, now = new Date()) {
  const saved = await getState(env, APP_KEY);
  const app = (saved && saved.app) || {};
  const visits = ((await getState(env, VISITS_KEY)) || []).filter((v) => visitEnd(v) > now.getTime() - 86400000).map(appVisit);
  const pending = await env.DB.prepare(
    "SELECT id, kind, issue_key, type, summary, start_date, end_date, current_end, label, project, approvable FROM changes WHERE status = 'pending' ORDER BY kind, created_at",
  ).all();
  const approvals = (pending.results || []).map((c) => ({ id: c.id, kind: c.kind, key: c.issue_key, type: c.type, summary: c.summary,
    start: c.start_date, end: c.end_date, current_end: c.current_end, label: c.label, project: c.project, approvable: c.approvable !== 0, status: "pending" }));
  const brief = await getState(env, "brief");
  const dash = app.dashboard || {};
  const kpis = { ...((brief && brief.brief && brief.brief.kpis) || {}), ...(dash.kpis || {}), pending: approvals.length };
  const marks = (await getState(env, PREP_MARKS_KEY)) || {};
  const prep = (Array.isArray(app.prep) ? app.prep : []).map((p) => {
    const m = marks[p.id];
    return m && Date.parse(m.at) > Date.parse((saved && saved.at) || 0) - 5 * 60000 && p.status === "review" ? { ...p, pending_action: m.action } : p;
  });
  kpis.pending = approvals.length + prep.filter((p) => p.status === "review" && !p.pending_action).length;
  const events = (Array.isArray(app.events) ? app.events : []).filter((e) => !String(e.id || "").startsWith("v-")).concat(visits)
    .sort((a, b) => String(a.start || "").localeCompare(String(b.start || "")));
  return {
    ok: true, ...app, source: "cloud", synced_at: saved ? saved.at : brief ? brief.at : "",
    tasks: app.tasks || [], mails: app.mails || [], files: app.files || [], events, approvals, prep,
    questions: ((await getState(env, QUESTIONS_KEY)) || []).slice(-20).reverse(),
    dashboard: { ...dash, kpis },
  };
}

function appButtons(prompt) {
  return (prompt.keyboard || []).flat().map((b) => {
    const m = /^v:([0-9a-z]+):(\d+):(\d+)$/.exec(b.callback_data || "");
    if (m) return { label: b.text, pick: { id: m[1], rev: Number(m[2]), index: Number(m[3]) } };
    return b.url ? { label: b.text, url: b.url } : null;
  }).filter(Boolean);
}

export async function appChat(env, message, now = new Date()) {
  const text = clip(String(message || "").replace(/\s+/g, " ").trim(), 500);
  if (!text) return { ok: false, error: "내용을 입력하세요" };
  const reply = (prompt) => ({ ok: true, text: prompt.text, buttons: appButtons(prompt) });
  const addr = /^주소\s*([0-9a-f]{4,12})?\s*[:：]\s*(.+)$/s.exec(text);
  if (addr) {
    const target = await findVisit(env, addr[1] || "");
    if (!target) return { ok: true, text: "어느 일정의 주소인지 모르겠습니다. \"일정 목록\"으로 번호를 보고 \"주소 abcd: 정확한 주소\"처럼 보내 주세요." };
    const v = await researchVisit(env, target.id, addr[2].trim());
    return v && v.candidates.length ? reply(visitPrompt(v))
      : { ok: true, text: `"${clip(addr[2].trim(), 60)}"(으)로 찾지 못했습니다. 도로명 주소(예: 경기 화성시 동탄대로 123)로 다시 보내 주세요.` };
  }
  const cancel = /^일정\s*취소\s+(\S+)$/.exec(text);
  if (cancel) return { ok: true, text: (await cancelVisit(env, cancel[1])) ? "취소했습니다. 출발 알림도 꺼지고, 카카오톡 캘린더에 넣었던 일정이면 함께 지워집니다." : "그 번호의 일정을 찾지 못했습니다. \"일정 목록\"으로 번호를 보세요." };
  if (/^\/?(?:일정|일정\s*목록|방문\s*일정|회의\s*일정|약속\s*일정)$/.test(text)) return { ok: true, text: await listVisits(env, now) };
  if (VISIT_START_RE.test(text) || naturalVisitText(text, now)) {
    const visit = await addVisit(env, VISIT_START_RE.test(text) ? text : naturalVisitText(text, now), now);
    return visit ? reply(visitPrompt(visit)) : { ok: true, text: "날짜를 알아보지 못했습니다. 예: 내일 오후 2시 그린코어 방문, 12/15 14:00 회의 (90분)" };
  }
  const res = await askQuestion(env, text.replace(/^(질문)\s*[:：]?\s*/, ""), now, "app");
  if (!res.ok) return { ok: false, error: res.error };
  return { ok: true, text: `${res.question.answer}`, question: res.question };
}

export async function appVisitPick(env, body) {
  const id = clip(body && body.id, 12);
  if (!/^[0-9a-f]{12}$/.test(id)) return { ok: false, error: "일정 번호가 틀렸습니다" };
  const v = await pickVisit(env, id, Number(body.rev) || 1, Number(body.index) || 0);
  if (!v) return { ok: false, error: "후보가 바뀌었습니다. 일정을 다시 열어 고르세요" };
  const prompt = visitPrompt(v);
  return { ok: true, text: prompt.text, buttons: appButtons(prompt) };
}

async function route(request, env) {
  const url = new URL(request.url);
  const path = url.pathname;
  const method = request.method;

  if (path === "/health") return json({ ok: true, service: "autoreport-portal" });
  if (method === "GET") {
    const asset = staticAsset(path);
    if (asset) return asset;
  }

  if (path.startsWith("/api/pc/")) {
    if (method !== "POST") return json({ ok: false, error: "method" }, 405);
    if (!pcAuthorized(request, env)) return json({ ok: false, error: "unauthorized" }, 401);
    if (path === "/api/pc/sync") return handlePcSync(request, env);
    if (path === "/api/pc/ack") return handlePcAck(request, env);
    if (path === "/api/pc/taken") {
      const body = (await readJson(request)) || {};
      return json({ ok: true, marked: await markTaken(env, body.ids) });
    }
    if (path === "/api/pc/answers") {
      const body = (await readJson(request)) || {};
      return json({ ok: true, saved: await saveAnswers(env, body.answers) });
    }
    if (path === "/api/pc/telegram/setup") return handleTelegramSetup(request, env);
    if (path === "/api/pc/visit") return handlePcVisit(request, env);
    if (path === "/api/pc/telegram/file") return handlePcTelegramFile(request, env);
    if (path === "/api/pc/telegram/send") {
      const body = (await readJson(request)) || {};
      const chatId = await telegramChatId(env);
      if (!env.TELEGRAM_BOT_TOKEN || !chatId) return json({ ok: false, error: "텔레그램이 연결되지 않았습니다" });
      const text = clip(String(body.text || "").trim(), 3900);
      if (!text) return json({ ok: false, error: "text" }, 400);
      const buttons = (Array.isArray(body.buttons) ? body.buttons : []).slice(0, 3)
        .filter((b) => b && SEND_BUTTON_RE.test(String(b.data || "")))
        .map((b) => ({ text: clip(String(b.text || "").trim(), 30) || "승인", callback_data: String(b.data) }));
      const payload = { chat_id: chatId, text };
      if (buttons.length) payload.reply_markup = { inline_keyboard: [buttons, [{ text: "킴스 허브 열기", url: await loginLink(env, url.origin) }]] };
      const res = await telegramCall(env, "sendMessage", payload);
      return json({ ok: Boolean(res && res.ok) });
    }
    if (path === "/api/pc/doc") {
      const body = (await readJson(request)) || {};
      if (Array.isArray(body.keep) || Array.isArray(body.keep_files)) {
        // keep: 개발 문서(파일 보기 제외) 목록, keep_files: 폰에서 보기로 올린 파일(file/…) 목록. 각자 자기 몫만 지운다.
        const files = Array.isArray(body.keep_files);
        const mine = (k) => (files ? k.startsWith("file/") : !k.startsWith("file/"));
        const keep = (files ? body.keep_files : body.keep).map(String).filter((k) => DOC_KEY_RE.test(k) && mine(k)).slice(0, 400);
        const had = (await getState(env, DOC_INDEX_KEY)) || [];
        const gone = had.filter((k) => mine(k) && !keep.includes(k));
        for (const k of gone) await env.DB.prepare("DELETE FROM state WHERE k = ?").bind(DOC_PREFIX + k).run();
        await setState(env, DOC_INDEX_KEY, had.filter((k) => !gone.includes(k)));
        return json({ ok: true, removed: gone.length });
      }
      const key = String(body.key || "");
      const page = String(body.html || "");
      if (!DOC_KEY_RE.test(key) || !page) return json({ ok: false, error: "key/html" }, 400);
      if (page.length > DOC_MAX_CHARS) return json({ ok: false, error: "문서가 너무 큽니다" }, 413);
      await setState(env, DOC_PREFIX + key, { html: page, at: isoNow() });
      const index = (await getState(env, DOC_INDEX_KEY)) || [];
      if (!index.includes(key)) await setState(env, DOC_INDEX_KEY, [...index, key].slice(-400));
      return json({ ok: true });
    }
    if (path === "/api/pc/telegram/document") {
      const body = (await readJson(request)) || {};
      const chatId = await telegramChatId(env);
      if (!env.TELEGRAM_BOT_TOKEN || !chatId) return json({ ok: false, error: "텔레그램이 연결되지 않았습니다" });
      const name = clip(String(body.name || "").replace(/[\\/\r\n"]+/g, " ").trim(), 120) || "file";
      let bytes;
      try {
        bytes = Uint8Array.from(atob(String(body.b64 || "")), (c) => c.charCodeAt(0));
      } catch {
        return json({ ok: false, error: "파일 내용을 읽지 못했습니다" }, 400);
      }
      if (!bytes.length) return json({ ok: false, error: "빈 파일입니다" }, 400);
      if (bytes.length > TELEGRAM_DOC_MAX) return json({ ok: false, error: "20MB 보다 큽니다" }, 413);
      const form = new FormData();
      form.append("chat_id", String(chatId));
      form.append("document", new Blob([bytes]), name);
      const caption = clip(String(body.caption || "").trim(), 900);
      if (caption) form.append("caption", caption);
      const res = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendDocument`, { method: "POST", body: form });
      let out = {};
      try { out = await res.json(); } catch { out = { ok: false, description: `HTTP ${res.status}` }; }
      return json({ ok: Boolean(out && out.ok), error: out && out.ok ? "" : clip(String((out && out.description) || "텔레그램 오류"), 160) });
    }
    if (path === "/api/pc/send-link") return handleSendLink(request, env);
    return json({ ok: false, error: "not found" }, 404);
  }

  if (path === "/tg/webhook" && method === "POST") return handleTelegramWebhook(request, env);
  if (path === "/api/owntracks" && method === "POST") return handleOwnTracks(request, env);

  if (path === "/api/phone/meetings" && method === "GET") {
    if (!ownTracksAuthorized(request, env)) return new Response("unauthorized", { status: 401, headers: { "www-authenticate": 'Basic realm="phone"' } });
    return json({ ok: true, meetings: await phoneMeetings(env) });
  }
  if (path === "/kakao/start" && method === "GET") return handleKakaoStart(env, url);
  if (path === "/kakao/callback" && method === "GET") return handleKakaoCallback(env, url);

  if (path === "/metrics" && method === "GET") {
    if (!(await isHuman(request, env))) return html(loginNeededPage(), 401);
    const brief = await getState(env, "brief");
    return html(metricsPage((brief && brief.brief && brief.brief.metrics) || [], brief ? brief.at : ""));
  }

  const act = /^\/act\/([0-9a-z]{12})\/(approve|reject)$/.exec(path);
  if (act && (method === "GET" || method === "POST")) return handleAct(request, env, url, act[1], act[2]);

  if (path === "/login" && method === "GET") {
    const ok = await verify(env.SIGNING_SECRET, "login", [], url.searchParams.get("exp"), url.searchParams.get("sig"));
    if (!ok) return html(loginNeededPage(), 403);
    return new Response(null, { status: 303, headers: { location: "/", "set-cookie": await sessionHeader(env), ...SECURITY_HEADERS } });
  }

  const docPath = /^\/hub\/(dev\/[0-9a-f]{12}\/[^/]{1,240}|prep\/[0-9a-f]{12}\/doc\/\d{1,2}|file\/[A-Za-z0-9_-]{1,48})$/.exec(path);
  if (docPath && method === "GET") {
    if (!(await isHuman(request, env))) return html(loginNeededPage(), 401);
    let key = docPath[1];
    try { key = decodeURIComponent(key); } catch { return html("<p>잘못된 주소입니다</p>", 400); }
    const doc = DOC_KEY_RE.test(key) ? await getState(env, DOC_PREFIX + key) : null;
    if (!doc || !doc.html) return html(docMissingPage(), 404);
    return new Response(doc.html, { status: 200, headers: { "content-type": "text/html; charset=utf-8", ...SECURITY_HEADERS, "content-security-policy": DOC_CSP } });
  }

  if ((path === "/" || path === "/classic") && method === "GET") {
    if (!(await isHuman(request, env))) return html(loginNeededPage(), 401);
    const page = path === "/" ? APP_HTML.replace("</head>", `  ${HEAD_LINKS}\n</head>`) : portalPage();
    return html(page, 200, { "set-cookie": await sessionHeader(env) });
  }

  if (path === "/api/app/snapshot" && method === "GET") {
    if (!(await isHuman(request, env))) return json({ ok: false, error: "unauthorized" }, 401);
    return json(await appSnapshot(env));
  }

  if (["/api/app/chat", "/api/app/visit-pick", "/api/app/prep-decide", "/api/app/dev-new", "/api/app/dev-change", "/api/app/dev-stage", "/api/app/mail-action", "/api/app/file", "/api/app/meeting"].includes(path) && method === "POST") {
    if (!sameOrigin(request) || !(await isHuman(request, env))) return json({ ok: false, error: "unauthorized" }, 401);
    const body = (await readJson(request)) || {};
    const res = path === "/api/app/chat" ? await appChat(env, body.message)
      : path === "/api/app/mail-action" ? await mailAction(env, body, "phone")
      : path === "/api/app/visit-pick" ? await appVisitPick(env, body)
      : path === "/api/app/prep-decide" ? await appPrepDecide(env, body)
      : path === "/api/app/file" ? await appFileRequest(env, body)
      : path === "/api/app/meeting" ? await appMeetingRequest(env, body)
      : await appDevRequest(env, body, path === "/api/app/dev-change" ? "change" : path === "/api/app/dev-stage" ? "stage" : "new");
    return json(res, res.ok ? 200 : 400);
  }

  if (path === "/api/portal/data" && method === "GET") {
    if (!(await isHuman(request, env))) return json({ ok: false, error: "unauthorized" }, 401);
    return handlePortalData(request, env);
  }

  if (path === "/api/portal/ask" && method === "POST") {
    if (!sameOrigin(request) || !(await isHuman(request, env))) return json({ ok: false, error: "unauthorized" }, 401);
    const body = (await readJson(request)) || {};
    const res = await askQuestion(env, body.question);
    return json(res.ok ? { ok: true, question: res.question } : { ok: false, error: res.error }, res.ok ? 200 : res.status);
  }

  if (path === "/api/portal/decide" && method === "POST") {
    if (!sameOrigin(request) || !(await isHuman(request, env))) return json({ ok: false, error: "unauthorized" }, 401);
    const body = (await readJson(request)) || {};
    const res = await decide(env, clip(body.id, 12), String(body.decision || ""), "portal");
    if (res.ok) await telegramRefresh(env, res.change.id);
    return json({ ok: res.ok, error: res.error || "" }, res.ok ? 200 : 409);
  }

  return json({ ok: false, error: "not found" }, 404);
}

export default {
  async scheduled(event, env, ctx) {
    if (!env.SIGNING_SECRET || !env.PC_SECRET) return;
    ctx.waitUntil(checkHeartbeat(env).catch((error) => console.error("heartbeat", error && error.stack ? error.stack : error)));
    ctx.waitUntil(checkVisits(env).catch((error) => console.error("visits", error && error.stack ? error.stack : error)));
    ctx.waitUntil(kakaoKeepAlive(env).catch((error) => console.error("kakao", error && error.stack ? error.stack : error)));
  },
  async fetch(request, env) {
    if (!env.SIGNING_SECRET || !env.PC_SECRET) return json({ ok: false, error: "PC_SECRET / SIGNING_SECRET 시크릿을 먼저 설정하세요" }, 503);
    try {
      return await route(request, env);
    } catch (error) {
      console.error("portal error", error && error.stack ? error.stack : error);
      return json({ ok: false, error: "internal" }, 500);
    }
  },
};
