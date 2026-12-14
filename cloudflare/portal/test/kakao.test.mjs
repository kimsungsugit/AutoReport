import worker, { addVisit, cancelVisit, isTelegramQuestion, kakaoAccessToken, kakaoEventBody, kakaoKeepAlive, pickVisit, saveAnswers } from "../src/index.js";
import { sign } from "../src/crypto.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

function fakeEnv(state, extra = {}) {
  const store = new Map(Object.entries(state).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    SIGNING_SECRET: "s", PC_SECRET: "p", TELEGRAM_WEBHOOK_SECRET: "w", TELEGRAM_BOT_TOKEN: "x", NTFY_TOPIC: "t", store, ...extra,
    DB: { prepare(sql) { return { bind(...args) { return {
      async first() { return sql.startsWith("SELECT v FROM state") && store.has(args[0]) ? { v: store.get(args[0]) } : null; },
      async run() { if (sql.startsWith("INSERT INTO state")) store.set(args[0], args[1]); return {}; },
    }; } }; } },
  };
}
const get = (env, k) => (env.store.has(k) ? JSON.parse(env.store.get(k)) : null);
const KEY = "0123456789abcdef0123456789abcdef";
const calls = [];
let tokenResponse = { access_token: "AT1", expires_in: 21599, refresh_token: "RT1", refresh_token_expires_in: 5183999, scope: "talk_calendar" };
globalThis.fetch = async (url, opts = {}) => {
  const u = String(url);
  let body = null;
  if (opts.body) { try { body = JSON.parse(opts.body); } catch { body = Object.fromEntries(new URLSearchParams(opts.body)); } }
  calls.push({ url: u, method: opts.method || "GET", headers: opts.headers || {}, body });
  if (u.startsWith("https://kauth.kakao.com/oauth/token")) return { ok: true, status: 200, json: async () => tokenResponse };
  if (u.includes("/calendar/create/event")) return { ok: true, status: 200, json: async () => ({ event_id: "kev1" }) };
  if (u.includes("/calendar/update/event/host")) return { ok: true, status: 200, json: async () => ({ event_id: "kev1" }) };
  if (u.includes("/calendar/delete/event")) return { ok: true, status: 200, json: async () => ({ event_id: "kev1" }) };
  if (u.includes("dapi.kakao.com/v2/local/search/keyword")) return { ok: true, status: 200, json: async () => ({ documents: [
    { place_name: "그린코어", road_address_name: "경기 화성시 동탄대로 123", address_name: "경기 화성시 오산동 1", x: "127.07", y: "37.2" },
    { place_name: "그린코어 2공장", road_address_name: "경기 화성시 동탄대로 200", x: "127.08", y: "37.21" }] }) };
  if (u.includes("dapi.kakao.com")) return { ok: true, status: 200, json: async () => ({ documents: [] }) };
  return { ok: true, status: 200, json: async () => ({ ok: true }) };
};
const tg = (env, body) => worker.fetch(new Request("https://portal.test/tg/webhook", { method: "POST", headers: { "x-telegram-bot-api-secret-token": "w", "content-type": "application/json" }, body: JSON.stringify(body) }), env);
const lastSend = (from) => calls.slice(from).filter((c) => c.url.includes("sendMessage")).pop();
const now = new Date("2026-12-14T01:00:00Z");

// 키 없을 때 /카카오 → 준비 안내
const env = fakeEnv({ telegram_chat: { chat_id: "42" } });
let mark = calls.length;
await tg(env, { message: { chat: { id: 42 }, message_id: 5, text: "/카카오" } });
check("guide when no key", lastSend(mark) && lastSend(mark).body.text.includes("https://portal.test/kakao/callback"), JSON.stringify(lastSend(mark)));

// 키 저장: 메시지 지우고 저장
mark = calls.length;
await tg(env, { message: { chat: { id: 42 }, message_id: 6, text: `/카카오키 ${KEY}` } });
check("key saved and message deleted", get(env, "kakao_app").rest_key === KEY && calls.slice(mark).some((c) => c.url.includes("deleteMessage") && c.body.message_id === 6));
mark = calls.length;
await tg(env, { message: { chat: { id: 42 }, message_id: 7, text: "/카카오키 짧은값" } });
check("bad key rejected", get(env, "kakao_app").rest_key === KEY && lastSend(mark).body.text.includes("키 모양이 아닙니다"));

// 키 + 클라이언트 시크릿을 함께 받기
const SECRET = "fedcba9876543210fedcba9876543210";
mark = calls.length;
await tg(env, { message: { chat: { id: 42 }, message_id: 9, text: `/카카오키 ${KEY} ${SECRET}` } });
check("key and client secret saved", get(env, "kakao_app").rest_key === KEY && get(env, "kakao_app").client_secret === SECRET && calls.slice(mark).some((c) => c.url.includes("deleteMessage") && c.body.message_id === 9));

// 키 있을 때 /카카오 → 로그인 버튼
mark = calls.length;
await tg(env, { message: { chat: { id: 42 }, message_id: 8, text: "/카카오" } });
const btn = lastSend(mark).body.reply_markup.inline_keyboard[0][0];
check("login button link", btn.text === "카카오 로그인" && /^https:\/\/portal\.test\/kakao\/start\?exp=\d+&sig=[0-9a-f]{64}$/.test(btn.url), JSON.stringify(btn));

// 시작 링크 → 카카오 인가 주소로
const start = await worker.fetch(new Request(btn.url), env);
const loc = new URL(start.headers.get("location"));
check("start redirects to kakao authorize", start.status === 302 && loc.host === "kauth.kakao.com" && loc.searchParams.get("client_id") === KEY
  && loc.searchParams.get("redirect_uri") === "https://portal.test/kakao/callback" && loc.searchParams.get("scope") === "talk_calendar", loc.toString());
const bad = await worker.fetch(new Request("https://portal.test/kakao/start?exp=9999999999&sig=00"), env);
check("start rejects bad signature", bad.status === 403);

// 콜백 → 토큰 저장, 텔레그램 알림
mark = calls.length;
const cb = await worker.fetch(new Request(`https://portal.test/kakao/callback?code=C1&state=${encodeURIComponent(loc.searchParams.get("state"))}`), env);
const tokenCall = calls.slice(mark).find((c) => c.url.startsWith("https://kauth.kakao.com/oauth/token"));
check("callback exchanges code", cb.status === 200 && tokenCall.body.grant_type === "authorization_code" && tokenCall.body.code === "C1" && tokenCall.body.redirect_uri === "https://portal.test/kakao/callback");
check("token request carries client secret", tokenCall.body.client_secret === SECRET);
check("token stored", get(env, "kakao_token").access_token === "AT1" && get(env, "kakao_token").refresh_token === "RT1");
check("telegram told linked", lastSend(mark).body.text.includes("연결했습니다"));
const badCb = await worker.fetch(new Request("https://portal.test/kakao/callback?code=C1&state=1.2"), env);
check("callback rejects bad state", badCb.status === 403);
const errExp = Math.floor(Date.now() / 1000) + 600;
const errState = `${errExp}.${await sign("s", "kakao-state", [], errExp)}`;
const denied = await worker.fetch(new Request(`https://portal.test/kakao/callback?error=access_denied&error_description=%3Cb%3Ex&state=${encodeURIComponent(errState)}`), env);
check("callback escapes kakao error text", denied.status === 400 && !(await denied.text()).includes("<b>x"));

// 주소 검색이 저장된 키로 카카오를 쓴다
mark = calls.length;
const v = await addVisit(env, "일정: 12/16 15:00 그린코어", now);
const kw = calls.slice(mark).find((c) => c.url.includes("search/keyword"));
check("geocode uses stored kakao key", kw && kw.headers.authorization === `KakaoAK ${KEY}` && v.candidates.length === 2 && v.candidates[0].label === "경기 화성시 동탄대로 123 (그린코어)", JSON.stringify(v.candidates));

// 확정하면 톡캘린더에 장소와 함께 생성
mark = calls.length;
const picked = await pickVisit(env, v.id, 1, 1);
const created = calls.slice(mark).find((c) => c.url.includes("/calendar/create/event"));
const ev = created && JSON.parse(created.body.event);
check("confirm creates talk calendar event", created && created.headers.authorization === "Bearer AT1" && created.body.calendar_id === "primary"
  && ev.location.latitude === 37.21 && ev.time.start_at === "2026-12-16T06:00:00Z" && ev.time.end_at === "2026-12-16T07:00:00Z", JSON.stringify(created && created.body));
check("event id kept", picked.kakao_event_id === "kev1" && JSON.parse(env.store.get("visits")).find((x) => x.id === v.id).kakao_event_id === "kev1");
check("5-minute alignment", kakaoEventBody({ name: "a", start: "2026-12-16T06:03:00.000Z", lat: null }).time.start_at === "2026-12-16T06:00:00Z");

// 다시 같은 장소 일정 → 바로 확정 + 생성, 주소 바꾸면 수정, 취소하면 삭제
mark = calls.length;
const again = await addVisit(env, "일정: 12/18 09:00 그린코어", now);
check("known place goes straight to kakao", again.confirmed && again.kakao_event_id === "kev1" && calls.slice(mark).some((c) => c.url.includes("/create/event")));
mark = calls.length;
await pickVisit(env, again.id, 1, 0);
mark = calls.length;
await worker.fetch(new Request("https://portal.test/tg/webhook", { method: "POST", headers: { "x-telegram-bot-api-secret-token": "w" }, body: JSON.stringify({ message: { chat: { id: 42 }, location: { latitude: 37.3, longitude: 127.1 } } }) }), env);
mark = calls.length;
const { confirmVisit } = await import("../src/index.js");
await confirmVisit(env, again.id, { lat: 37.31, lon: 127.11, label: "새 주소" });
check("re-confirm updates event", calls.slice(mark).some((c) => c.url.includes("/update/event/host") && c.body.event_id === "kev1"));
mark = calls.length;
check("cancel deletes event", (await cancelVisit(env, again.id.slice(0, 4))) && calls.slice(mark).some((c) => c.method === "DELETE" && c.url.includes("event_id=kev1")));
check("cancel ignores junk codes", (await cancelVisit(env, "")) === false && (await cancelVisit(env, "zz")) === false);

// 토큰 만료 → 갱신
const env2 = fakeEnv({ kakao_app: { rest_key: KEY }, kakao_token: { access_token: "OLD", expires_at: "2026-12-14T01:02:00Z", refresh_token: "RT1", refresh_expires_at: "2027-02-01T00:00:00Z" } });
tokenResponse = { access_token: "AT2", expires_in: 21599 };
mark = calls.length;
const fresh = await kakaoAccessToken(env2, now);
check("expired access token refreshed", fresh === "AT2" && calls.slice(mark).some((c) => c.body && c.body.grant_type === "refresh_token") && get(env2, "kakao_token").refresh_token === "RT1");

// 리프레시 토큰 미리 갱신: 25일 넘게 남으면 안 함, 적게 남으면 하루 한 번
const env3 = fakeEnv({ kakao_app: { rest_key: KEY }, kakao_token: { access_token: "A", expires_at: "2026-12-14T05:00:00Z", refresh_token: "RT1", refresh_expires_at: "2027-01-30T00:00:00Z" } });
check("keepalive idle when far", (await kakaoKeepAlive(env3, now)).refreshed === false);
const env4 = fakeEnv({ kakao_app: { rest_key: KEY }, kakao_token: { access_token: "A", expires_at: "2026-12-14T05:00:00Z", refresh_token: "RT1", refresh_expires_at: "2026-12-30T00:00:00Z" } });
tokenResponse = { access_token: "AT3", expires_in: 21599, refresh_token: "RT2", refresh_token_expires_in: 5183999 };
check("keepalive refreshes when near", (await kakaoKeepAlive(env4, now)).refreshed === true && get(env4, "kakao_token").refresh_token === "RT2");
mark = calls.length;
check("keepalive once a day", (await kakaoKeepAlive(env4, new Date("2026-12-14T02:00:00Z"))).refreshed === false || calls.slice(mark).length === 0);
const env5 = fakeEnv({ telegram_chat: { chat_id: "42" }, kakao_token: { access_token: "A", expires_at: "2026-12-01T00:00:00Z", refresh_token: "RT1", refresh_expires_at: "2026-12-10T00:00:00Z" } });
mark = calls.length;
await kakaoKeepAlive(env5, now);
await kakaoKeepAlive(env5, now);
check("expired link warned once", calls.slice(mark).filter((c) => c.body && c.body.title === "카카오 연결 끊김").length === 1);
check("no kakao calls without login", (await kakaoAccessToken(fakeEnv({}), now)) === "");

// 텔레그램 질문 → PC 답 → 텔레그램
check("question detection", isTelegramQuestion("오늘 할 일?") && isTelegramQuestion("지연") && isTelegramQuestion("검색 매뉴얼")
  && !isTelegramQuestion("메모: 끝났나?") && !isTelegramQuestion("고객사에서 다음 주 일정을 알려 주기로 함") && !isTelegramQuestion("할 일: 견적서 보내기?"));
const env6 = fakeEnv({ telegram_chat: { chat_id: "42" }, brief: { at: now.toISOString(), brief: { kpis: { overdue: 2 } } } });
mark = calls.length;
await tg(env6, { message: { chat: { id: 42 }, text: "GreencoreMaster 이번 주 어때?" } });
const q = get(env6, "questions")[0];
check("telegram question stored for PC", q && q.via === "telegram" && q.q === "GreencoreMaster 이번 주 어때?" && lastSend(mark).body.text.includes("지연 2건"));
check("not stored as memo", !get(env6, "inbox"));
mark = calls.length;
await saveAnswers(env6, [{ id: q.id, text: "커밋 12건" }]);
check("PC answer relayed to telegram", lastSend(mark) && lastSend(mark).body.text.includes("Q. GreencoreMaster 이번 주 어때?") && lastSend(mark).body.text.includes("커밋 12건"));
mark = calls.length;
await tg(env6, { message: { chat: { id: 42 }, text: "/help" } });
check("help lists commands", lastSend(mark).body.text.includes("일정: 12/15 14:00") && lastSend(mark).body.text.includes("/카카오"));

// PC 허브 챗용 API
const pc = (env, body) => worker.fetch(new Request("https://portal.test/api/pc/visit", { method: "POST", headers: { authorization: "Bearer p", "content-type": "application/json" }, body: JSON.stringify(body) }), env).then((r) => r.json());
const env7 = fakeEnv({}, { KAKAO_REST_KEY: KEY });
const added = await pc(env7, { action: "add", text: "일정: 12/20 10:00 그린코어" });
check("pc add returns candidates with map links", added.ok && added.item.candidates.length === 2 && added.item.candidates[1].map.startsWith("https://map.kakao.com/link/map/") && added.prompt.text.includes("어느 곳이 맞나요"), JSON.stringify(added));
const pickedPc = await pc(env7, { action: "pick", id: added.item.id, rev: added.item.rev, index: 0 });
check("pc pick confirms", pickedPc.ok && pickedPc.item.confirmed && pickedPc.item.label.includes("동탄대로 123"));
const listed = await pc(env7, { action: "list" });
check("pc list", listed.ok && listed.items.length === 1 && listed.items[0].code === added.item.id.slice(0, 4));
const addr = await pc(env7, { action: "address", code: added.item.code, query: "그린코어" });
check("pc address re-search", addr.ok && addr.item.candidates.length === 2 && addr.item.rev === 2);
const kk = await pc(env7, { action: "kakao" });
check("pc kakao status + link", kk.ok && kk.status.key && !kk.status.linked && kk.link.includes("/kakao/start?"));
check("pc cancel", (await pc(env7, { action: "cancel", code: added.item.code })).ok && (await pc(env7, { action: "list" })).items.length === 0);
const unauth = await worker.fetch(new Request("https://portal.test/api/pc/visit", { method: "POST", body: "{}" }), env7);
check("pc api needs secret", unauth.status === 401);

if (failures) { console.log(`${failures} failed`); process.exit(1); }
console.log("ALL PASS");
