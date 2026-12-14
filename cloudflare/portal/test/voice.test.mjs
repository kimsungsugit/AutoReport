import worker from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

function fakeEnv(state, extra = {}) {
  const store = new Map(Object.entries(state).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    SIGNING_SECRET: "s", PC_SECRET: "p", TELEGRAM_WEBHOOK_SECRET: "w", TELEGRAM_BOT_TOKEN: "BOT", store, ...extra,
    DB: { prepare(sql) { return { bind(...args) { return {
      async first() { return sql.startsWith("SELECT v FROM state") && store.has(args[0]) ? { v: store.get(args[0]) } : null; },
      async run() { if (sql.startsWith("INSERT INTO state")) store.set(args[0], args[1]); return {}; },
    }; } }; } },
  };
}
const calls = [];
globalThis.fetch = async (url, opts = {}) => {
  const u = String(url);
  let body = null;
  try { body = opts.body ? JSON.parse(opts.body) : null; } catch { body = opts.body; }
  calls.push({ url: u, body });
  if (u.endsWith("/getFile")) return { ok: true, json: async () => (body.file_id === "AwACAgUAAxkBAAIB_missing" ? { ok: false, description: "file not found" } : { ok: true, result: { file_path: "voice/file_7.oga", file_size: 5000 } }) };
  if (u.startsWith("https://api.telegram.org/file/botBOT/voice/file_7.oga")) return new Response(new Uint8Array([79, 103, 103, 83]), { status: 200 });
  if (u.includes("nominatim")) return { ok: true, json: async () => [{ lat: "37.2", lon: "127.07", display_name: "동탄대로, 화성시, 경기도, 대한민국" }] };
  return { ok: true, json: async () => ({ ok: true }) };
};
const tg = (env, message) => worker.fetch(new Request("https://p.test/tg/webhook", { method: "POST", headers: { "x-telegram-bot-api-secret-token": "w" }, body: JSON.stringify({ message: { chat: { id: 42 }, ...message } }) }), env);
const pc = (env, path, body) => worker.fetch(new Request(`https://p.test${path}`, { method: "POST", headers: { authorization: "Bearer p" }, body: JSON.stringify(body) }), env);
const sends = (from) => calls.slice(from).filter((c) => c.url.endsWith("/sendMessage"));

const env = fakeEnv({ telegram_chat: { chat_id: "42" } });
let mark = calls.length;
await tg(env, { voice: { file_id: "AwACAgUAAxkBAAIB_voice1", duration: 4, file_size: 9000 } });
const inbox = JSON.parse(env.store.get("inbox"));
check("voice queued for PC", inbox.length === 1 && inbox[0].kind === "voice" && inbox[0].file_id === "AwACAgUAAxkBAAIB_voice1" && !inbox[0].pc);
check("voice acknowledged", sends(mark).some((c) => c.body.text.includes("음성을 받았습니다")));
mark = calls.length;
await tg(env, { voice: { file_id: "AwACAgUAAxkBAAIB_long", duration: 900 } });
check("long voice refused", JSON.parse(env.store.get("inbox")).length === 1 && sends(mark).some((c) => c.body.text.includes("10분")));

const file = await pc(env, "/api/pc/telegram/file", { file_id: "AwACAgUAAxkBAAIB_voice1" });
const bytes = new Uint8Array(await file.arrayBuffer());
check("pc downloads voice through worker", file.status === 200 && bytes.length === 4 && bytes[0] === 79 && file.headers.get("x-file-path") === "file_7.oga");
check("bad file id rejected", (await pc(env, "/api/pc/telegram/file", { file_id: "../../etc" })).status === 400);
check("missing file 404", (await pc(env, "/api/pc/telegram/file", { file_id: "AwACAgUAAxkBAAIB_missing" })).status === 404);
const unauth = await worker.fetch(new Request("https://p.test/api/pc/telegram/file", { method: "POST", body: "{}" }), env);
check("file endpoint needs pc secret", unauth.status === 401);

mark = calls.length;
const sent = await (await pc(env, "/api/pc/telegram/send", { text: "받아 적음: 테스트" })).json();
check("pc can message the paired chat", sent.ok && sends(mark).length === 1 && sends(mark)[0].body.chat_id === "42");
const noChat = await (await pc(fakeEnv({}), "/api/pc/telegram/send", { text: "x" })).json();
check("send fails without telegram", noChat.ok === false);

mark = calls.length;
const added = await (await pc(env, "/api/pc/visit", { action: "add", text: "일정: 12/20 10:00 그린코어", notify: true })).json();
const prompt = sends(mark).pop();
check("visit add with notify sends candidate buttons", added.ok && prompt && prompt.body.reply_markup.inline_keyboard[0][0].callback_data.startsWith(`v:${added.item.id}:`), JSON.stringify(prompt && prompt.body));
mark = calls.length;
await pc(env, "/api/pc/visit", { action: "add", text: "일정: 12/21 10:00 그린코어" });
check("visit add without notify stays quiet", sends(mark).length === 0);

if (failures) { console.log(`${failures} failed`); process.exit(1); }
console.log("ALL PASS");
