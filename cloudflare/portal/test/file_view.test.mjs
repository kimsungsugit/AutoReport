import worker, { loginLink, appFileRequest, appMeetingRequest, saveAppSnapshot, takeDevRequests } from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

const store = new Map();
const env = {
  TELEGRAM_BOT_TOKEN: "", SIGNING_SECRET: "s", PC_SECRET: "p", store,
  DB: { prepare(sql) { return { bind(...args) { return {
    async first() { return sql.startsWith("SELECT v FROM state") && store.has(args[0]) ? { v: store.get(args[0]) } : null; },
    async run() { if (sql.startsWith("INSERT INTO state")) store.set(args[0], args[1]); if (sql.startsWith("DELETE FROM state")) store.delete(args[0]); return {}; },
    async all() { return { results: [] }; },
  }; } }; } },
};
const O = "https://portal.test";
const pc = (body) => worker.fetch(new Request(`${O}/api/pc/doc`, { method: "POST", headers: { authorization: "Bearer p", "content-type": "application/json" }, body: JSON.stringify(body) }), env);
const get = (path, cookie = "") => worker.fetch(new Request(`${O}${path}`, { headers: cookie ? { cookie } : {} }), env);

let res = await pc({ key: "file/0123456789ab", html: "<!doctype html><h1>사양서</h1>" });
check("pc uploads file view", res.status === 200 && (await res.json()).ok);
check("attach id ok", (await pc({ key: "file/a-aaaaaaaaaaaa", html: "<p>첨부</p>" })).status === 200);
check("registry id ok", (await pc({ key: "file/r-doc_12", html: "<p>기록부</p>" })).status === 200);
check("bad file id refused", (await pc({ key: "file/../x", html: "x" })).status === 400);
await pc({ key: "dev/0123456789ab/계획서.html", html: "<p>계획</p>" });

res = await get("/hub/file/0123456789ab");
check("logged-out blocked", res.status === 401);
const login = await worker.fetch(new Request(await loginLink(env, O), { redirect: "manual" }), env);
const cookie = (login.headers.get("set-cookie") || "").split(";")[0];
res = await get("/hub/file/0123456789ab", cookie);
check("phone opens file view", res.status === 200 && (await res.text()).includes("사양서"));
check("file view csp", (res.headers.get("content-security-policy") || "").includes("default-src 'none'"));

res = await pc({ keep: ["dev/0123456789ab/계획서.html"] });
check("dev keep leaves file views", (await res.json()).removed === 0 && store.has("doc:file/0123456789ab") && store.has("doc:file/a-aaaaaaaaaaaa"));
res = await pc({ keep_files: ["file/0123456789ab"] });
check("keep_files prunes only files", (await res.json()).removed === 2 && store.has("doc:file/0123456789ab") && !store.has("doc:file/r-doc_12") && store.has("doc:dev/0123456789ab/계획서.html"));

check("summary request ok", (await appFileRequest(env, { id: "a-aaaaaaaaaaaa", act: "summary" })).ok);
check("view request ok", (await appFileRequest(env, { id: "r-doc_12", act: "view" })).ok);
check("bad act refused", !(await appFileRequest(env, { id: "0123456789ab", act: "delete" })).ok);
check("meeting audio request ok", (await appFileRequest(env, { id: "m-0123456789ab", act: "audio" })).ok);
check("audio only for meetings", !(await appFileRequest(env, { id: "0123456789ab", act: "audio" })).ok);
check("bad id refused", !(await appFileRequest(env, { id: "C:/Windows/x", act: "view" })).ok);
const reqs = await takeDevRequests(env);
check("file requests queued for pc", reqs.length === 3 && reqs.every((r) => r.type === "file") && reqs[0].act === "summary", JSON.stringify(reqs));

const post = (path, body, c) => worker.fetch(new Request(`${O}${path}`, { method: "POST", headers: { "content-type": "application/json", origin: O, cookie: c }, body: JSON.stringify(body) }), env);
res = await post("/api/app/file", { id: "0123456789ab", act: "summary" }, cookie);
check("app route ok", res.status === 200 && (await res.json()).ok);
res = await post("/api/app/file", { id: "0123456789ab", act: "summary" }, "");
check("app route needs login", res.status === 401);

await takeDevRequests(env);
await saveAppSnapshot(env, { tasks: [], meetings: [{ id: "0123456789ab", title: "녹음 시험" }] });
check("meeting title needs text", !(await appMeetingRequest(env, { id: "0123456789ab", act: "title", title: "  " })).ok);
check("meeting bad id refused", !(await appMeetingRequest(env, { id: "../x", act: "title", title: "a" })).ok);
const mt = await appMeetingRequest(env, { id: "0123456789ab", act: "title", title: " EOL\n설계   검토 " });
check("meeting title ok", mt.ok && mt.title === "EOL 설계 검토", JSON.stringify(mt));
const snap = JSON.parse(store.get("app_snapshot"));
check("snapshot title updated", snap.app.meetings[0].title === "EOL 설계 검토", JSON.stringify(snap.app.meetings));
const mreq = await takeDevRequests(env);
check("meeting title queued", mreq.length === 1 && mreq[0].type === "meeting" && mreq[0].title === "EOL 설계 검토", JSON.stringify(mreq));
res = await post("/api/app/meeting", { id: "0123456789ab", act: "title", title: "주간 회의" }, cookie);
check("meeting route ok", res.status === 200 && (await res.json()).ok);
await takeDevRequests(env);
const inf = await appMeetingRequest(env, { id: "0123456789ab", act: "info", info: { place: " 2층\n회의실 ", attendees: "", bogus: "x" } });
check("meeting info ok", inf.ok, JSON.stringify(inf));
const snap2 = JSON.parse(store.get("app_snapshot")).app.meetings[0];
check("snapshot info updated", snap2.place === "2층 회의실" && snap2.attendees === "" && !("bogus" in snap2), JSON.stringify(snap2));
check("info title cannot be empty", !(await appMeetingRequest(env, { id: "0123456789ab", act: "info", info: { title: " " } })).ok);
check("pre needs content", !(await appMeetingRequest(env, { act: "pre", info: { place: "" } })).ok);
check("pre ok", (await appMeetingRequest(env, { act: "pre", info: { title: "긴급 회의", attendees: "김성수, 박 과장" } }, new Date("2026-12-17T15:30:00Z"))).ok);
const preq = await takeDevRequests(env);
check("info and pre queued", preq.length === 2 && preq[0].act === "info" && preq[0].info.place === "2층 회의실" && preq[1].act === "pre" && preq[1].day === "2026-12-18" && preq[1].info.title === "긴급 회의", JSON.stringify(preq));

if (failures) { console.log(`${failures} failed`); process.exit(1); }
console.log("ALL PASS");
