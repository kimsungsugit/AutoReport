import worker from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

const ID = "0123456789ab";
function fakeEnv(state) {
  const store = new Map(Object.entries(state).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    TELEGRAM_BOT_TOKEN: "x", SIGNING_SECRET: "s", PC_SECRET: "p", TELEGRAM_WEBHOOK_SECRET: "w", store,
    DB: { prepare(sql) { return { bind(...args) { return {
      async first() { return sql.startsWith("SELECT v FROM state") && store.has(args[0]) ? { v: store.get(args[0]) } : null; },
      async run() { if (sql.startsWith("INSERT INTO state")) store.set(args[0], args[1]); return {}; },
    }; } }; } },
  };
}
const calls = [];
globalThis.fetch = async (url, opts = {}) => {
  calls.push({ url: String(url), body: opts.body ? JSON.parse(opts.body) : null });
  return { ok: true, json: async () => ({ ok: true, result: { message_id: 9 } }) };
};

const env = fakeEnv({ telegram_chat: { chat_id: "42" }, app_snapshot: { app: { prep: [{ id: ID, kind: "gw_submit", status: "review", title: "12/18 출장 그린코어" }] } } });
const send = (body) => worker.fetch(new Request("https://portal.test/api/pc/telegram/send", { method: "POST", headers: { authorization: "Bearer p", "content-type": "application/json" }, body: JSON.stringify(body) }), env);
const tg = (body) => worker.fetch(new Request("https://portal.test/tg/webhook", { method: "POST", headers: { "x-telegram-bot-api-secret-token": "w", "content-type": "application/json" }, body: JSON.stringify(body) }), env);

await send({ text: "상신 승인 요청 · 근태\n12/18 출장", buttons: [{ text: "✅ 승인하고 상신", data: `p:${ID}:a` }, { text: "필요 없음", data: `p:${ID}:d` }, { text: "나쁜 버튼", data: "rm -rf" }] });
const sent = calls.find((c) => c.url.includes("sendMessage"));
const rows = sent && sent.body.reply_markup && sent.body.reply_markup.inline_keyboard;
check("approval alert carries prep buttons + hub link", rows && rows[0].length === 2 && rows[0][0].callback_data === `p:${ID}:a` && rows[1][0].url.startsWith("https://portal.test/login?"), JSON.stringify(sent && sent.body));
calls.length = 0;
await send({ text: "그냥 알림" });
check("plain alert has no buttons", !calls[0].body.reply_markup, JSON.stringify(calls[0].body));

calls.length = 0;
await tg({ callback_query: { id: "cb", data: `p:${ID}:a`, message: { message_id: 9, text: "상신 승인 요청 · 근태\n12/18 출장", chat: { id: 42 } } } });
const decisions = JSON.parse(env.store.get("prep_decisions") || "[]");
const answered = calls.find((c) => c.url.includes("answerCallbackQuery"));
const edited = calls.find((c) => c.url.includes("editMessageText"));
check("button queues approve for the PC", decisions.length === 1 && decisions[0].id === ID && decisions[0].action === "approve", JSON.stringify(decisions));
check("button answers and marks the message", answered && answered.body.text.startsWith("승인했습니다") && edited && edited.body.text.includes("✅ 승인함 (텔레그램)") && !edited.body.reply_markup, JSON.stringify(edited && edited.body));

calls.length = 0;
await tg({ callback_query: { id: "cb2", data: `p:ffffffffffff:a`, message: { message_id: 10, text: "x", chat: { id: 42 } } } });
check("unknown item is refused", calls.find((c) => c.url.includes("answerCallbackQuery")).body.text === "준비 항목을 찾지 못했습니다" && JSON.parse(env.store.get("prep_decisions")).length === 1);
calls.length = 0;
await tg({ callback_query: { id: "cb3", data: `p:${ID}:a`, message: { message_id: 9, text: "x", chat: { id: 7 } } } });
check("other chats are ignored", calls.length === 0 && JSON.parse(env.store.get("prep_decisions")).length === 1);

if (failures) { console.log(`${failures} FAILED`); process.exit(1); }
console.log("ALL PASS");
