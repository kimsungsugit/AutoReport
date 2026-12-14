import { appChat, appDevRequest, appPrepDecide, appSnapshot, appVisitPick, saveAppSnapshot, takeDevRequests, takePrepDecisions } from "../src/index.js";
import worker from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

function fakeEnv(state, rows = []) {
  const store = new Map(Object.entries(state).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    NTFY_TOPIC: "", TELEGRAM_BOT_TOKEN: "", SIGNING_SECRET: "s", PC_SECRET: "p", store,
    DB: { prepare(sql) {
      const api = {
        async first() { return null; }, async run() { return {}; },
        async all() { return { results: sql.includes("FROM changes WHERE status = 'pending'") ? rows : [] }; },
      };
      return { ...api, bind(...args) { return {
        async first() { return sql.startsWith("SELECT v FROM state") && store.has(args[0]) ? { v: store.get(args[0]) } : null; },
        async run() { if (sql.startsWith("INSERT INTO state")) store.set(args[0], args[1]); return {}; },
        async all() { return { results: [] }; },
      }; } };
    } },
  };
}
globalThis.fetch = async (url) => {
  const u = String(url);
  if (u.includes("nominatim")) return { ok: true, json: async () => [{ lat: "37.2", lon: "127.07", display_name: "동탄대로, 화성시, 경기도, 대한민국" }] };
  if (u.includes("photon")) return { ok: true, json: async () => ({ features: [] }) };
  return { ok: true, json: async () => ({ ok: true }) };
};

const now = new Date("2026-12-14T01:00:00Z");
const env = fakeEnv({ brief: { at: "2026-12-14T00:58:00Z", brief: { kpis: { overdue: 9 } } } }, [
  { id: "abcdef012345", kind: "change", issue_key: "APPL-1", type: "task", summary: "배포", start_date: "2026-12-01", end_date: "2026-12-20", current_end: "2026-12-10", label: "마감 변경", project: "P", approvable: 1 },
]);

check("rejects bad snapshot", !(await saveAppSnapshot(env, { tasks: "x" })));
const app = { app: "kims-hub", tasks: [{ key: "APPL-1", type: "task", status: "pending", end: "2026-12-10" }], mails: [{ id: "m1", subject: "제목", preview: "미리보기" }],
  files: [{ id: "f1", source: "folder", title: "보고서.docx" }], events: [{ id: "l-1", kind: "leave", start: "2026-12-22", end: "2026-12-22", all_day: true }, { id: "v-old", kind: "visit" }],
  dashboard: { kpis: { overdue: 9, unread: 1 } } };
check("saves snapshot", await saveAppSnapshot(env, app));
check("too big snapshot refused", !(await saveAppSnapshot(env, { tasks: [], blob: "x".repeat(1900000) })));

const added = await appChat(env, "회의: 12/20 15:00 주간 회의 (30분)", now);
check("chat adds meeting", added.ok && added.text.includes("주간 회의") && added.text.includes("일정 취소"), JSON.stringify(added));
const snap = await appSnapshot(env, now);
check("snapshot merges pc data", snap.ok && snap.source === "cloud" && snap.tasks.length === 1 && snap.mails[0].preview === "미리보기" && snap.files.length === 1);
check("snapshot adds live visit, drops pc visits", snap.events.length === 2 && snap.events.some((e) => e.kind === "meeting" && e.title === "주간 회의") && !snap.events.some((e) => e.id === "v-old"), JSON.stringify(snap.events));
check("snapshot approvals from D1", snap.approvals.length === 1 && snap.approvals[0].key === "APPL-1" && snap.approvals[0].approvable === true && snap.dashboard.kpis.pending === 1);

const visit = await appChat(env, "내일 오후 2시 그린코어 방문", now);
check("chat adds visit with candidate buttons", visit.ok && Array.isArray(visit.buttons) && visit.buttons.some((b) => b.pick) && visit.buttons.some((b) => b.url), JSON.stringify(visit));
const pick = visit.buttons.find((b) => b.pick).pick;
const picked = await appVisitPick(env, pick);
check("pick confirms address", picked.ok && picked.text.includes("등록"), JSON.stringify(picked));
check("pick validates id", !(await appVisitPick(env, { id: "../x", rev: 1, index: 0 })).ok);

const list = await appChat(env, "일정 목록", now);
check("list visits", list.ok && list.text.includes("주간 회의"), list.text);
const q = await appChat(env, "이번 주 금요일 마감 뭐 있어?", now);
check("other text becomes question for PC", q.ok && q.question && q.question.q.includes("금요일"), JSON.stringify(q));
check("question appears in snapshot", (await appSnapshot(env, now)).questions[0].id === q.question.id);
check("empty message refused", !(await appChat(env, "  ", now)).ok);

// 폰에서 준비함 결정 → PC 로 넘김
await saveAppSnapshot(env, { ...app, prep: [{ id: "aaaaaaaaaaaa", kind: "mail_reply", title: "RE: 자료 요청", status: "review", files: [{ role: "reply", text: "안녕하세요" }] },
  { id: "bbbbbbbbbbbb", kind: "code", title: "APPL-9 기능", status: "preparing", files: [] }] });
let s1 = await appSnapshot(env, now);
check("prep in snapshot counts as pending", s1.prep.length === 2 && s1.dashboard.kpis.pending === 2, JSON.stringify(s1.dashboard.kpis));
check("approve needs review state", !(await appPrepDecide(env, { id: "bbbbbbbbbbbb", action: "approve" }, now)).ok);
check("bad action refused", !(await appPrepDecide(env, { id: "aaaaaaaaaaaa", action: "send" }, now)).ok);
const dec = await appPrepDecide(env, { id: "aaaaaaaaaaaa", action: "approve" }, new Date(Date.now()));
check("phone approve queued", dec.ok && dec.message.includes("PC"), JSON.stringify(dec));
s1 = await appSnapshot(env, now);
check("snapshot marks pending phone action", s1.prep[0].pending_action === "approve" && s1.dashboard.kpis.pending === 1, JSON.stringify(s1.prep[0]));
const taken = await takePrepDecisions(env);
check("pc takes decisions once", taken.length === 1 && taken[0].id === "aaaaaaaaaaaa" && (await takePrepDecisions(env)).length === 0);

// 폰에서 새 개발·요구사항 변경 → PC 로 넘김
check("new dev needs details", !(await appDevRequest(env, { name: "a/b", requirements: "충분히 긴 요구사항입니다" }, "new", now)).ok && !(await appDevRequest(env, { name: "검사기", requirements: "짧음" }, "new", now)).ok);
check("new dev queued", (await appDevRequest(env, { name: "검사기 SW", requirements: "바코드를 읽어 검사 결과를 저장한다", repo: "AutoReport", start: "2026-12-15" }, "new", now)).ok);
check("change needs id", !(await appDevRequest(env, { id: "x", text: "바꿔 주세요" }, "change", now)).ok);
check("change queued", (await appDevRequest(env, { id: "cccccccccccc", text: "결과를 CSV 로도 저장" }, "change", now)).ok);
const devReqs = await takeDevRequests(env);
check("pc takes dev requests once", devReqs.length === 2 && devReqs[0].type === "new" && devReqs[0].start === "2026-12-15" && devReqs[1].type === "change" && (await takeDevRequests(env)).length === 0, JSON.stringify(devReqs));

const home = await worker.fetch(new Request("https://x.test/"), env);
check("app page needs login", home.status === 401);
const snapReq = await worker.fetch(new Request("https://x.test/api/app/snapshot"), env);
check("snapshot api needs login", snapReq.status === 401);

if (failures) { console.log(`${failures} FAILED`); process.exit(1); }
console.log("ALL PASS");
