import { handleOwnTracks, inboxKind, markTaken, placeBriefing, placeTarget, takeForPc } from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

function fakeEnv(state, extra = {}) {
  const store = new Map(Object.entries(state).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    NTFY_TOPIC: "t", OWNTRACKS_USER: "me", OWNTRACKS_PASS: "pw", store, ...extra,
    DB: { prepare(sql) { return { bind(...args) { return {
      async first() { return sql.startsWith("SELECT v FROM state") && store.has(args[0]) ? { v: store.get(args[0]) } : null; },
      async run() { if (sql.startsWith("INSERT INTO state")) store.set(args[0], args[1]); return {}; },
    }; } }; } },
  };
}
const posts = [];
globalThis.fetch = async (url, opts) => { posts.push({ url: String(url), body: JSON.parse(opts.body) }); return { ok: true, json: async () => ({ ok: true }) }; };
const req = (body, auth = "Basic " + btoa("me:pw")) => new Request("https://x/api/owntracks", { method: "POST", headers: { authorization: auth, "content-type": "application/json" }, body: JSON.stringify(body) });

const brief = { at: "2026-12-11T00:00:00Z", brief: { kpis: { overdue: 2, due_today: 1, pending: 3 }, recap: "어제 커밋 12건",
  today: [{ key: "APPL-1", summary: "배포", end: "2026-12-10", bucket: "overdue" }, { key: "APPL-2", summary: "시험", end: "2026-12-11", bucket: "today" }],
  next3: [{ key: "APPL-3", summary: "매뉴얼", end: "2026-12-12" }], dirty: [{ project: "AutoReport", count: 20 }],
  places: { "그린코어": "GreencoreMaster" },
  projects: [{ name: "GreencoreMaster", open: 4, late: 1, last_commit: "2026-12-09", items: [{ key: "APPL-9", summary: "부저", end: "2026-12-15" }], recent: ["BLF 수정"] }] } };

check("place mapping", placeTarget("회사", {}).kind === "work" && placeTarget("그린코어", brief.brief.places).project === "GreencoreMaster" && placeTarget("집", {}).kind === "other");
let b = placeBriefing("enter", { kind: "work" }, "회사", brief);
check("arrive at work briefing", b.title === "출근 브리핑" && b.message.includes("지연 2건") && b.message.includes("APPL-1 배포") && b.message.includes("어제 커밋 12건"), b.message);
b = placeBriefing("leave", { kind: "work" }, "회사", brief);
check("leave work briefing", b.title === "퇴근 마무리" && b.message.includes("AutoReport 20개") && b.message.includes("APPL-3 매뉴얼"), b.message);
b = placeBriefing("enter", { kind: "project", project: "GreencoreMaster" }, "그린코어", brief);
check("customer site briefing", b.title.includes("GreencoreMaster") && b.message.includes("열린 Jira 4건") && b.message.includes("APPL-9"), JSON.stringify(b));
check("other place silent", placeBriefing("enter", { kind: "other" }, "집", brief) === null);

const env = fakeEnv({ brief, telegram_chat: { chat_id: "42" } }, { TELEGRAM_BOT_TOKEN: "x" });
let res = await handleOwnTracks(req({ _type: "transition", event: "enter", desc: "회사", tst: 1765411200, lat: 37.1, lon: 127.1 }, "Basic " + btoa("me:bad")), env);
check("wrong password rejected", res.status === 401);
res = await handleOwnTracks(req({ _type: "location", lat: 37.1, lon: 127.1 }), env);
check("plain location ignored", res.status === 200 && !env.store.has("place_events"));
res = await handleOwnTracks(req({ _type: "transition", event: "enter", desc: "회사", tst: 1765411200, lat: 37.1, lon: 127.1 }), env);
const events = JSON.parse(env.store.get("place_events"));
check("transition stored without coordinates", res.status === 200 && events.length === 1 && events[0].place === "회사" && !("lat" in events[0]) && events[0].at.startsWith("2025-12-11"), JSON.stringify(events));
check("briefing sent to ntfy and telegram", posts.some((p) => p.body.title === "출근 브리핑") && posts.some((p) => p.url.includes("api.telegram.org")), JSON.stringify(posts.map((p) => p.url)));
check("work arrival asks pc refresh", JSON.parse(env.store.get("pc_requests")).refresh === true);

check("todo prefix", inboxKind("할 일: 성적서 보내기").kind === "todo" && inboxKind("할일 성적서").text === "성적서" && inboxKind("오늘 배포 끝").kind === "memo");
let taken = await takeForPc(env);
check("pc takes places", taken.places.length === 1 && taken.requests.refresh === true);
await markTaken(env, [taken.places[0].id]);
taken = await takeForPc(env);
check("taken items not resent", taken.places.length === 0);

if (failures) { console.log(`${failures} failed`); process.exit(1); }
console.log("ALL PASS");
