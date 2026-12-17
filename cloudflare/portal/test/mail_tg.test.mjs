import worker, { mailEventText, mailDevName, takeMailActions, mailAction } from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

const A = "aaaaaaaaaaa1", B = "bbbbbbbbbbb2", C = "ccccccccccc3";
const mails = [
  { id: A, subject: "[회의] 12/18(목) 오후 2시 EOL 설계 검토", from: "민동욱", email: "d@x.com", date: "2026-12-17 09:00:00", seen: false, box: "INBOX",
    reply: ["요청", "검토"], guess: { date: "2026-12-18", time: "14:00", place: "", title: "EOL 설계 검토", minutes: 60 }, answer: "" },
  { id: B, subject: "(광고) 용어 사전", from: "키엔스", email: "k@x.com", date: "2026-12-17 09:12:00", seen: false, box: "INBOX", reply: [], guess: null },
  { id: C, subject: "RE: 장비 사양 공유", from: "조승민", email: "s@x.com", date: "2026-12-16 11:00:00", seen: true, box: "INBOX", reply: [], guess: { date: "2026-12-19", time: "", place: "", title: "장비 사양", minutes: 60 } },
];
function fakeEnv() {
  const store = new Map(Object.entries({ telegram_chat: { chat_id: "42" }, app_snapshot: { app: { mails } } }).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    TELEGRAM_BOT_TOKEN: "x", SIGNING_SECRET: "s", PC_SECRET: "p", TELEGRAM_WEBHOOK_SECRET: "w", store,
    DB: { prepare(sql) { return { bind(...args) { return {
      async first() { return sql.startsWith("SELECT v FROM state") && store.has(args[0]) ? { v: store.get(args[0]) } : null; },
      async run() { if (sql.startsWith("INSERT INTO state")) store.set(args[0], args[1]); return {}; },
      async all() { return { results: [] }; },
    }; } }; } },
  };
}
const calls = [];
globalThis.fetch = async (url, opts = {}) => {
  calls.push({ url: String(url), body: opts.body ? JSON.parse(opts.body) : null });
  return { ok: true, json: async () => ({ ok: true, result: { message_id: 9 } }) };
};
const env = fakeEnv();
const tg = (body) => worker.fetch(new Request("https://portal.test/tg/webhook", { method: "POST", headers: { "x-telegram-bot-api-secret-token": "w", "content-type": "application/json" }, body: JSON.stringify(body) }), env);
const cb = (data) => tg({ callback_query: { id: "cb", data, message: { message_id: 9, text: "x", chat: { id: 42 } } } });
const last = (method) => calls.filter((c) => c.url.includes(method)).pop();
const state = (k) => JSON.parse(env.store.get(k) || "[]");

check("event text", mailEventText({ date: "2026-12-18", time: "14:00", title: "설계, 검토", place: "", minutes: 90 }) === "회의: 12/18 14:00 설계 검토 (90분)");
check("dev name", mailDevName("RE: [공지] EOL/설계 요청") === "EOL 설계 요청");

await tg({ message: { chat: { id: 42 }, text: "메일 요약" } });
let m = last("sendMessage");
check("digest lists reply-needed first, hides ads", m && m.body.text.includes("1. 민동욱") && m.body.text.includes("회신 필요(요청·검토)") && !m.body.text.includes("광고"), m && m.body.text);
check("digest buttons per mail", m.body.reply_markup.inline_keyboard[0].map((b) => b.callback_data).join() === `m:${A}:e,m:${A}:r0,m:${A}:d`, JSON.stringify(m.body.reply_markup));

calls.length = 0;
await cb(`m:${A}:e`);
check("event asks to confirm guessed time", last("editMessageText").body.text.includes("12/18(금) 14:00 · EOL 설계 검토") || last("editMessageText").body.text.includes("12/18(") , last("editMessageText").body.text);
await cb(`m:${A}:E`);
const visits = state("visits");
check("confirm adds meeting visit", visits.length === 1 && visits[0].name === "EOL 설계 검토" && visits[0].kind === "meeting", JSON.stringify(visits));
check("event message edited", last("editMessageText").body.text.includes("✅ 일정을 넣었습니다"));

calls.length = 0;
await cb(`m:${C}:e`);
check("no time → ask to type", last("sendMessage").body.text.includes("시간을 찾지 못했습니다") && last("sendMessage").body.text.includes("회의: 12/19 14:00"), last("sendMessage") && last("sendMessage").body.text);

await cb(`m:${A}:r0`);
let kb = last("editMessageText").body.reply_markup.inline_keyboard;
check("reply asks style + docs toggle", kb[0].length === 4 && kb[0][2].callback_data === `m:${A}:q20` && kb[1][0].callback_data === `m:${A}:r1`, JSON.stringify(kb));
await cb(`m:${A}:r1`);
kb = last("editMessageText").body.reply_markup.inline_keyboard;
check("docs toggle on", kb[0][0].callback_data === `m:${A}:q01` && kb[1][0].text === "자료 초안 빼기");
await cb(`m:${A}:q21`);
let acts = state("mail_actions");
check("style pick queues reply with docs", acts.length === 1 && acts[0].action === "reply" && acts[0].style === 2 && acts[0].docs === true && acts[0].via === "telegram", JSON.stringify(acts));
check("reply message edited", last("editMessageText").body.text.includes("✅ 회신 초안 + 자료 초안 맡김 (일정 조율)"));

await cb(`m:${A}:d`);
check("dev asks name", last("editMessageText").body.text.includes('새 개발 "EOL 설계 검토"') || last("editMessageText").body.text.includes("새 개발"), last("editMessageText").body.text);
await cb(`m:${A}:D`);
await cb(`m:${C}:x`);
acts = state("mail_actions");
check("dev and skip queued", acts.length === 3 && acts[1].action === "dev" && acts[1].name.includes("EOL 설계 검토") && acts[2].action === "skip", JSON.stringify(acts));
check("take empties queue", (await takeMailActions(env)).length === 3 && state("mail_actions").length === 0);

await cb(`m:ffffffffffff:r0`);
check("unknown mail answered", last("answerCallbackQuery").body.text.startsWith("메일을 찾지 못했습니다"));
check("phone app event", (await mailAction(env, { id: A, action: "event", date: "2026-12-19", time: "10:30" }, "phone")).ok === true && state("visits").length === 2);
check("phone app bad input", (await mailAction(env, { id: A, action: "event", date: "2026-12-19" })).ok === false);

calls.length = 0;
await worker.fetch(new Request("https://portal.test/api/pc/telegram/send", { method: "POST", headers: { authorization: "Bearer p", "content-type": "application/json" },
  body: JSON.stringify({ text: "회신 초안을 만들까요?", buttons: [{ text: "회신", data: `m:${A}:r0` }, { text: "x", data: `m:${A}:q21` }] }) }), env);
kb = last("sendMessage").body.reply_markup.inline_keyboard;
check("offer buttons pass, step buttons refused", kb[0].length === 1 && kb[0][0].callback_data === `m:${A}:r0`, JSON.stringify(kb));

if (failures) { console.log(`${failures} FAILED`); process.exit(1); }
console.log("ALL PASS");
