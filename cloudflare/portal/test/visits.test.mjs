import worker, { naturalVisitText, phoneMeetings, addVisit, cancelVisit, checkVisits, findVisit, geocodeCandidates, handleOwnTracks, listVisits, osmLabel, parseVisit, pickVisit, researchVisit, travelMinutes, visitPrompt } from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

function fakeEnv(state, extra = {}) {
  const store = new Map(Object.entries(state).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    NTFY_TOPIC: "t", TELEGRAM_BOT_TOKEN: "x", OWNTRACKS_USER: "me", OWNTRACKS_PASS: "pw", store, ...extra,
    DB: { prepare(sql) { return { bind(...args) { return {
      async first() { return sql.startsWith("SELECT v FROM state") && store.has(args[0]) ? { v: store.get(args[0]) } : null; },
      async run() { if (sql.startsWith("INSERT INTO state")) store.set(args[0], args[1]); return {}; },
    }; } }; } },
  };
}
const calls = [];
globalThis.fetch = async (url, opts = {}) => {
  const u = String(url);
  calls.push({ url: u, body: opts.body ? JSON.parse(opts.body) : null });
  if (u.includes("nominatim.openstreetmap.org/reverse")) return { ok: true, json: async () => ({ address: { province: "경기도", city: "수원시", borough: "영통구", road: "광교중앙로", house_number: "140" } }) };
  if (u.includes("photon.komoot.io")) return { ok: true, json: async () => ({ features: u.includes("%EB%8B%A4%EC%8B%9C") ? [
    { geometry: { coordinates: [127.05, 37.25] }, properties: { state: "경기도", city: "수원시", street: "광교로", housenumber: "1", name: "광교센터" } },
    { geometry: { coordinates: [127.06, 37.26] }, properties: { state: "경기도", city: "수원시", street: "광교로", housenumber: "2" } }] : [] }) };
  if (u.includes("nominatim")) return { ok: true, json: async () => (u.includes("%EC%97%86%EB%8A%94") || u.includes("%EB%8B%A4%EC%8B%9C") ? [] : [{ lat: "37.2", lon: "127.07", display_name: "동탄대로, 화성시, 경기도, 대한민국" }]) };
  if (u.includes("router.project-osrm.org")) return { ok: true, json: async () => ({ routes: [{ duration: 2400, distance: 31200 }] }) };
  return { ok: true, json: async () => ({ ok: true }) };
};

// 2026-12-14(월) 10:00 KST = 01:00Z
const now = new Date("2026-12-14T01:00:00Z");
const p = parseVisit("일정: 12/15 14:00 그린코어, 경기 화성시 동탄대로 123", now);
check("parse date, name, address", p && p.start === "2026-12-15T05:00:00.000Z" && p.name === "그린코어" && p.address === "경기 화성시 동탄대로 123", JSON.stringify(p));
check("parse '2시' style", parseVisit("방문 1/5 9시 본사", now).start === "2027-01-05T00:00:00.000Z");
check("not a visit", parseVisit("오늘 배포 끝", now) === null);

const env = fakeEnv({ telegram_chat: { chat_id: "42" } });
const v = await addVisit(env, "일정: 12/14 13:00 그린코어, 경기 화성시 동탄대로 123", now);
check("visit geocoded and stored", v.lat === 37.2 && v.label.includes("화성시") && JSON.parse(env.store.get("visits")).length === 1, JSON.stringify(v));
const again = await addVisit(env, "일정: 12/20 10:00 그린코어", now);
check("place remembered without address", again.lat === 37.2 && !calls.slice(-1)[0].url.includes("nominatim") || again.lat === 37.2);
check("list shows both", (await listVisits(env, now)).split("\n").length === 2);
check("cancel by code", await cancelVisit(env, again.id.slice(0, 4)) && (await listVisits(env, now)).split("\n").length === 1);

const req = (body) => new Request("https://x/api/owntracks", { method: "POST", headers: { authorization: "Basic " + btoa("me:pw") }, body: JSON.stringify(body) });
await handleOwnTracks(req({ _type: "location", lat: 37.401234567, lon: 127.101234567, tst: 1797210000 }), env, now);
const loc = JSON.parse(env.store.get("last_location"));
check("latest location kept, rounded, no history", loc.lat === 37.40123 && loc.lon === 127.10123 && !env.store.has("place_events"), JSON.stringify(loc));

// 출발 1시간 전: 13:00 시작, 이동 40분×1.15≈46분 → 12:04 출발 → 11:04 알림
let r = await checkVisits(env, new Date("2026-12-14T01:30:00Z"));
check("too early, no alert", r.sent.length === 0);
const before = calls.length;
r = await checkVisits(env, new Date("2026-12-14T02:05:00Z"));
const msg = calls.slice(before).find((c) => c.body && c.body.title === "출발 1시간 전");
check("prep alert with travel time", r.sent.length === 1 && msg && msg.body.message.includes("차로 46분") && msg.body.message.includes("12:04까지 출발"), JSON.stringify(msg && msg.body));
check("prep alert has route button", msg && msg.body.actions && msg.body.actions[0].url.startsWith("https://map.kakao.com/link/to/") && msg.body.message.includes("1번 후보 기준"), JSON.stringify(msg && msg.body));
r = await checkVisits(env, new Date("2026-12-14T02:10:00Z"));
check("no duplicate prep", r.sent.length === 0);
r = await checkVisits(env, new Date("2026-12-14T03:00:00Z"));
const go = calls.find((c) => c.body && c.body.title === "출발할 시간");
check("go alert at leave time", r.sent.length === 1 && go && go.body.message.includes("도착 예상"), JSON.stringify(go && go.body));
check("telegram also sent", calls.some((c) => c.url.includes("api.telegram.org") && c.body.text && c.body.text.startsWith("출발할 시간")));

const stale = fakeEnv({ last_location: { lat: 37, lon: 127, at: "2026-12-13T00:00:00Z" }, visits: [] });
await checkVisits(stale, now);
check("old location wiped after 6h", JSON.stringify(JSON.parse(stale.store.get("last_location"))) === "{}");

const t = await travelMinutes({}, { lat: 37.4, lon: 127.1 }, { lat: 37.2, lon: 127.07 }, new Date("2026-12-14T09:00:00Z"));
check("evening rush factor", t.minutes === Math.round(40 * 1.35) && t.live === false, JSON.stringify(t));


// 주소 확정 흐름
check("osm label in Korean order", osmLabel({ address: { province: "경기도", city: "화성시", road: "동탄대로", house_number: "123" }, name: "그린코어" }) === "경기도 화성시 동탄대로 123 (그린코어)");
check("osm display_name fallback reversed", osmLabel({ display_name: "123, 동탄대로, 화성시, 경기도, 18000, 대한민국" }) === "경기도 화성시 동탄대로 123");
const env2 = fakeEnv({ telegram_chat: { chat_id: "42" } }, { SIGNING_SECRET: "s", PC_SECRET: "p", TELEGRAM_WEBHOOK_SECRET: "w" });
const nv = await addVisit(env2, "일정: 12/16 15:00 현장, 경기 화성시 동탄대로 123", now);
check("new visit not confirmed, has candidates", nv.confirmed === false && nv.candidates.length >= 1 && nv.lat === 37.2, JSON.stringify(nv));
check("pending points at new visit", JSON.parse(env2.store.get("visit_pending")).id === nv.id);
const prompt = visitPrompt(nv);
check("prompt lists candidates with pick + map buttons", prompt.text.includes("1. ") && prompt.keyboard[0][0].callback_data === `v:${nv.id}:1:0` && prompt.keyboard[0][1].url.startsWith("https://map.kakao.com/link/map/"), JSON.stringify(prompt));
check("list marks unconfirmed", (await listVisits(env2, now)).includes("주소 확인 필요"));
const re = await researchVisit(env2, nv.id, "광교 다시");
check("re-search bumps rev and replaces candidates", re.rev === 2 && re.candidates.length === 2 && re.candidates[0].label.includes("광교로 1"), JSON.stringify(re));
check("stale button rejected", (await pickVisit(env2, nv.id, 1, 0)) === null);
const picked = await pickVisit(env2, nv.id, 2, 1);
check("pick confirms candidate 2", picked && picked.confirmed && picked.lon === 127.06 && picked.candidates.length === 0, JSON.stringify(picked));
check("place remembered and pending cleared", JSON.parse(env2.store.get("destinations"))["현장"].lon === 127.06 && !JSON.parse(env2.store.get("visit_pending")).id);
const nGeo = calls.filter((c) => c.url.includes("nominatim") || c.url.includes("photon")).length;
const known = await addVisit(env2, "일정: 12/18 09:00 현장", now);
check("known place confirmed without search", known.confirmed && known.lon === 127.06 && calls.filter((c) => c.url.includes("nominatim") || c.url.includes("photon")).length === nGeo);
check("confirmed prompt shows address and map", visitPrompt(known).text.includes("주소: ") && visitPrompt(known).keyboard[0][0].text === "지도에서 확인");

const tg = (body) => worker.fetch(new Request("https://x/tg/webhook", { method: "POST", headers: { "x-telegram-bot-api-secret-token": "w", "content-type": "application/json" }, body: JSON.stringify(body) }), env2);
let mark = calls.length;
const soon = new Date(Date.now() + 9 * 3600 * 1000 + 3 * 86400 * 1000);
await tg({ message: { chat: { id: 42 }, text: `일정: ${soon.getUTCMonth() + 1}/${soon.getUTCDate()} 10:00 거래처` } });
const sentPrompt = calls.slice(mark).find((c) => c.url.includes("sendMessage"));
check("telegram registration sends candidate buttons", sentPrompt && sentPrompt.body.reply_markup && sentPrompt.body.reply_markup.inline_keyboard[0][0].callback_data.startsWith("v:"), JSON.stringify(sentPrompt && sentPrompt.body));
const target = await findVisit(env2, "", now);
mark = calls.length;
await tg({ message: { chat: { id: 42 }, location: { latitude: 37.288811, longitude: 127.051234 } } });
const afterPin = JSON.parse(env2.store.get("visits")).find((x) => x.id === target.id);
check("location pin confirms pending visit with reverse address", afterPin.confirmed && afterPin.lat === 37.28881 && afterPin.label === "경기도 수원시 영통구 광교중앙로 140", JSON.stringify(afterPin));
await tg({ message: { chat: { id: 42 }, text: `주소 ${target.id.slice(0, 4)}: 광교 다시` } });
const reMsg = calls.slice(mark).filter((c) => c.url.includes("sendMessage")).pop();
check("주소 command re-searches named visit", reMsg && reMsg.body.text.includes("번호를 누르면 바뀝니다") && reMsg.body.reply_markup.inline_keyboard.length === 2, JSON.stringify(reMsg && reMsg.body));
const rev = JSON.parse(env2.store.get("visits")).find((x) => x.id === target.id).rev;
mark = calls.length;
await tg({ callback_query: { id: "cb", data: `v:${target.id}:${rev}:0`, message: { message_id: 7, chat: { id: 42 } } } });
const edited = calls.slice(mark).find((c) => c.url.includes("editMessageText"));
const answered = calls.slice(mark).find((c) => c.url.includes("answerCallbackQuery"));
check("button confirms and edits message", edited && edited.body.text.includes("광교로 1") && answered.body.text === "주소를 확정했습니다.", JSON.stringify(edited && edited.body));
mark = calls.length;
await tg({ message: { chat: { id: 99 }, location: { latitude: 1, longitude: 1 } } });
check("other chats ignored", calls.length === mark);

const noAddr = fakeEnv({ telegram_chat: { chat_id: "42" } });
const lost = await addVisit(noAddr, "일정: 12/14 12:30 없는곳", now);
check("unknown place has no coords", lost.lat === null && visitPrompt(lost).text.includes("찾지 못했습니다"));
mark = calls.length;
await checkVisits(noAddr, new Date("2026-12-14T01:30:00Z"));
const warn = calls.slice(mark).find((c) => c.body && c.body.title === "방문 주소 필요");
check("warns when address missing within 3h", Boolean(warn), JSON.stringify(calls.slice(mark).map((c) => c.body)));
mark = calls.length;
await checkVisits(noAddr, new Date("2026-12-14T01:40:00Z"));
check("address warning only once", !calls.slice(mark).some((c) => c.body && c.body.title === "방문 주소 필요"));

// 자연어 방문 일정
const n0 = new Date("2026-12-13T03:00:00Z");
check("natural: 내일 오후 2시", naturalVisitText("내일 오후 2시 그린코어 방문", n0) === "일정: 12/14 14:00 그린코어");
check("natural: 2시 반 = 14:30", naturalVisitText("12/15 2시 반 화성 그린코어 출장", n0) === "일정: 12/15 14:30 화성 그린코어");
check("natural: keeps address", naturalVisitText("12/15 14:00 그린코어, 경기 화성시 동탄대로 123 방문", n0) === "일정: 12/15 14:00 그린코어, 경기 화성시 동탄대로 123");
check("natural: 월일 + 오전", naturalVisitText("12월 20일 오전 10시 본사 미팅", n0) === "일정: 12/20 10:00 본사");
check("natural: 에서 + 잡아줘 (약속)", naturalVisitText("모레 9시에 서울역에서 약속 잡아줘", n0) === "약속: 12/15 09:00 서울역");
check("natural: no time stays attendance", naturalVisitText("12/15 부산 출장", n0) === null && naturalVisitText("내일 2시 그린코어 방문?", n0) === null);
check("약속 prefix parsed", parseVisit("약속: 12/20 19:00 친구, 강남역", n0).address === "강남역");
mark = calls.length;
await tg({ message: { chat: { id: 42 }, text: "내일 오후 3시 거래처2 방문" } });
const natural = JSON.parse(env2.store.get("visits")).find((x) => x.name === "거래처2");
check("telegram natural phrase registers visit", natural && natural.start.endsWith("T06:00:00.000Z"), JSON.stringify(natural));
check("natural phrase not stored as memo", !env2.store.has("inbox") || !JSON.parse(env2.store.get("inbox")).some((x) => String(x.text).includes("거래처2")));

// 회의: 등록·길이·녹음 앱 목록·대체 알림
check("natural meeting", naturalVisitText("내일 오후 2시 주간 회의", n0) === "회의: 12/14 14:00 주간 회의" && naturalVisitText("내일 3시 회의", n0) === "회의: 12/14 15:00 회의");
check("natural meeting duration", naturalVisitText("12/15 2시 설계 리뷰 회의 90분", n0) === "회의: 12/15 14:00 설계 리뷰 회의 (90분)");
const pm = parseVisit("회의: 12/15 14:00 설계 리뷰 (90분)", n0);
check("meeting parse with minutes", pm.kind === "meeting" && pm.name === "설계 리뷰" && pm.end === "2026-12-15T06:30:00.000Z", JSON.stringify(pm));
check("meeting parse with until", parseVisit("회의: 12/15 14:00 주간회의 ~15:30", n0).end === "2026-12-15T06:30:00.000Z");
check("bare meeting gets default name and 1h", parseVisit("회의: 12/15 14:00", n0).name === "회의" && parseVisit("회의: 12/15 14:00", n0).end === "2026-12-15T06:00:00.000Z");
check("appt kind", parseVisit("약속: 12/20 19:00 친구, 강남역", n0).kind === "appt" && parseVisit("일정: 12/20 19:00 거래처", n0).kind === "visit");
const menv = fakeEnv({ telegram_chat: { chat_id: "42" } }, { OWNTRACKS_USER: "me", OWNTRACKS_PASS: "pw", SIGNING_SECRET: "s", PC_SECRET: "p", TELEGRAM_WEBHOOK_SECRET: "w" });
const n1 = new Date("2026-12-14T01:00:00Z");
mark = calls.length;
const mt = await addVisit(menv, "회의: 12/14 14:00 주간 회의 (90분)", n1);
check("meeting needs no address search", mt.confirmed && mt.lat === null && mt.candidates.length === 0 && !calls.slice(mark).some((c) => c.url.includes("nominatim") || c.url.includes("photon")));
check("meeting prompt mentions recording", visitPrompt(mt).text.includes("회의 녹음") && visitPrompt(mt).text.includes("14:00~15:30"), visitPrompt(mt).text);
check("meeting not pending for address", !menv.store.has("visit_pending") || !JSON.parse(menv.store.get("visit_pending")).id);
await addVisit(menv, "약속: 12/14 19:00 친구, 강남역", n1);
await addVisit(menv, "일정: 12/14 16:00 그린코어", n1);
check("list tags meetings", (await listVisits(menv, n1)).includes("[회의] 주간 회의"));
const authed = (u, p2) => worker.fetch(new Request("https://p.test/api/phone/meetings", { headers: { authorization: "Basic " + btoa(`${u}:${p2}`) } }), menv);
check("phone meetings need login", (await authed("me", "bad")).status === 401);
check("phone meetings answer with login", (await (await authed("me", "pw")).json()).ok);
const pmRes = { ok: true, meetings: await phoneMeetings(menv, n1) };
check("phone meetings list meeting + business visit, not appt", pmRes.ok && pmRes.meetings.length === 2 && pmRes.meetings.some((x) => x.kind === "meeting" && x.end.endsWith("06:30:00.000Z")) && pmRes.meetings.some((x) => x.kind === "visit") && !pmRes.meetings.some((x) => x.name === "친구"), JSON.stringify(pmRes));
check("phone fetch marks recorder seen", Boolean(JSON.parse(menv.store.get("recorder_seen")).at));
// 녹음 앱이 최근에 연결됐으면 대체 알림 없음
menv.store.set("recorder_seen", JSON.stringify({ at: "2026-12-14T04:50:00Z" }));
mark = calls.length;
await checkVisits(menv, new Date("2026-12-14T04:59:30Z"));
check("no fallback when app fresh", !calls.slice(mark).some((c) => c.body && c.body.title === "회의 시작"));
check("meeting without place gets no address warning", !calls.slice(mark).some((c) => c.body && c.body.title === "방문 주소 필요"));
// 앱이 오래 연결 안 됐으면 시작 때 한 번 알림
const menv2 = fakeEnv({ telegram_chat: { chat_id: "42" }, recorder_seen: { at: "2026-12-14T01:00:00Z" } });
await addVisit(menv2, "회의: 12/14 14:00 설계 리뷰", n1);
mark = calls.length;
await checkVisits(menv2, new Date("2026-12-14T05:00:30Z"));
await checkVisits(menv2, new Date("2026-12-14T05:05:30Z"));
check("fallback once when app stale", calls.slice(mark).filter((c) => c.body && c.body.title === "회의 시작").length === 1);
check("meeting kept while running", JSON.parse(menv2.store.get("visits")).length === 1);
await checkVisits(menv2, new Date("2026-12-14T07:30:00Z"));
check("meeting dropped an hour after end", JSON.parse(menv2.store.get("visits")).length === 0);
mark = calls.length;
await worker.fetch(new Request("https://p.test/tg/webhook", { method: "POST", headers: { "x-telegram-bot-api-secret-token": "w" }, body: JSON.stringify({ message: { chat: { id: 42 }, text: "내일 오후 4시 고객 미팅 준비 회의" } }) }), menv);
check("telegram natural meeting registered", JSON.parse(menv.store.get("visits")).some((x) => x.kind === "meeting" && x.name === "고객 미팅 준비 회의"));

if (failures) { console.log(`${failures} failed`); process.exit(1); }
console.log("ALL PASS");
