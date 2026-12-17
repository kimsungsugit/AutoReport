import worker, { isTelegramQuestion } from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

check("file find is a question", isTelegramQuestion("EOL 사양서 파일 찾아줘") && isTelegramQuestion("견적서 어디 있어") && isTelegramQuestion("도면 첨부 찾아 줘"));
check("pick is a question", isTelegramQuestion("1번 보내줘") && isTelegramQuestion("12 번 파일 보내 줘") && isTelegramQuestion("2번 열어줘"));
check("questions without ? go to PC", isTelegramQuestion("지라에 올라갈 서브eol 작업이랑 서브작업이뭐니") && isTelegramQuestion("EOL 개발 어떻게 돼 가")
  && isTelegramQuestion("승인할 거 있어") && isTelegramQuestion("다음 주 일정 알려줘") && isTelegramQuestion("연차 몇 개 남았지"));
check("plain notes stay notes", !isTelegramQuestion("견적서 보내기 내일까지") && !isTelegramQuestion("1번 회의실 예약함") && !isTelegramQuestion("할 일: 파일 찾아줘"));

const store = new Map([["telegram_chat", JSON.stringify({ chat_id: "42" })]]);
const env = {
  TELEGRAM_BOT_TOKEN: "x", SIGNING_SECRET: "s", PC_SECRET: "p", TELEGRAM_WEBHOOK_SECRET: "w",
  DB: { prepare(sql) { return { bind(...args) { return {
    async first() { return sql.startsWith("SELECT v FROM state") && store.has(args[0]) ? { v: store.get(args[0]) } : null; },
    async run() { return {}; }, async all() { return { results: [] }; },
  }; } }; } },
};
const calls = [];
globalThis.fetch = async (url, opts = {}) => {
  calls.push({ url: String(url), body: opts.body });
  return { ok: true, status: 200, json: async () => ({ ok: true, result: { message_id: 9 } }) };
};
const post = (body, auth = "Bearer p") => worker.fetch(new Request("https://portal.test/api/pc/telegram/document", {
  method: "POST", headers: { authorization: auth, "content-type": "application/json" }, body: JSON.stringify(body) }), env);

let res = await post({ name: "EOL 사양서.pdf", b64: btoa("%PDF-hello"), caption: "EOL 사양서.pdf" });
let out = await res.json();
const call = calls.pop();
check("document sent", out.ok && call && call.url.endsWith("/sendDocument") && call.body instanceof FormData, JSON.stringify(out));
const doc = call.body.get("document");
check("multipart fields", call.body.get("chat_id") === "42" && doc && doc.name === "EOL 사양서.pdf" && (await doc.text()) === "%PDF-hello" && call.body.get("caption") === "EOL 사양서.pdf");
res = await post({ name: "x", b64: "" });
check("empty refused", res.status === 400 && calls.length === 0);
res = await post({ name: "x", b64: btoa("a") }, "Bearer wrong");
check("needs pc secret", res.status === 401 || res.status === 403, String(res.status));

if (failures) { console.log(`${failures} failed`); process.exit(1); }
console.log("all passed");
