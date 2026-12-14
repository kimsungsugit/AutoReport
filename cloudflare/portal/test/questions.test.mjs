import { askQuestion, briefAnswer, pendingQuestions, saveAnswers } from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

function fakeEnv(state) {
  const store = new Map(Object.entries(state).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    store,
    DB: {
      prepare(sql) {
        return {
          bind(...args) {
            return {
              async first() { return sql.startsWith("SELECT v FROM state") && store.has(args[0]) ? { v: store.get(args[0]) } : null; },
              async run() { if (sql.startsWith("INSERT INTO state")) store.set(args[0], args[1]); return {}; },
            };
          },
        };
      },
    },
  };
}

const now = new Date("2026-12-11T03:00:00Z");
const brief = { at: "2026-12-11T02:58:00.000Z", brief: { kpis: { overdue: 1, due_today: 2, in_progress: 5, pending: 0 },
  today: [{ key: "APPL-1053", summary: "Greencore 매뉴얼 정리", end: "2026-12-18", bucket: "week" }] } };
const env = fakeEnv({ brief });

let r = await askQuestion(env, "  매뉴얼   언제까지야? ", now);
check("ask stores question with brief answer", r.ok && r.question.q === "매뉴얼 언제까지야?" && r.question.by === "brief" &&
  r.question.answer.includes("지연 1건") && r.question.answer.includes("APPL-1053") && r.question.answer.includes("2분 안에"), JSON.stringify(r));
check("empty question rejected", (await askQuestion(env, "   ", now)).status === 400);

let pending = await pendingQuestions(env);
check("pc sees unanswered question", pending.length === 1 && pending[0].id === r.question.id && !("answer" in pending[0]), JSON.stringify(pending));

const saved = await saveAnswers(env, [{ id: r.question.id, text: "APPL-1053 12/18 마감" }, { id: "zzzzzzzzzzzz", text: "x" }], now);
pending = await pendingQuestions(env);
const stored = JSON.parse(env.store.get("questions"));
check("pc answer replaces brief answer", saved === 1 && pending.length === 0 && stored[0].by === "pc" && stored[0].answer === "APPL-1053 12/18 마감", JSON.stringify(stored));

for (let i = 0; i < 4; i += 1) await askQuestion(env, `질문 ${i}`, now);
check("rate limit 5 per minute", (await askQuestion(env, "하나 더", now)).status === 429);
const later = new Date(now.getTime() + 120000);
for (let i = 0; i < 20; i += 1) await askQuestion(env, `나중 ${i}`, new Date(later.getTime() + i * 61000));
check("keeps last 20", JSON.parse(env.store.get("questions")).length === 20);

check("offline pc noted", briefAnswer("x", { at: "2026-12-11T01:00:00.000Z", brief: {} }, now).includes("꺼져 있는"));
check("never synced", briefAnswer("x", null, now).includes("아직 동기화"));

if (failures) { console.log(`${failures} failed`); process.exit(1); }
console.log("ALL PASS");
