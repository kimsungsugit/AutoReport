import worker, { loginLink, appDevRequest, takeDevRequests } from "../src/index.js";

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
const pc = (body, auth = "Bearer p") => worker.fetch(new Request(`${O}/api/pc/doc`, { method: "POST", headers: { authorization: auth, "content-type": "application/json" }, body: JSON.stringify(body) }), env);

const key = "dev/0123456789ab/프로그램계획서.html";
let res = await pc({ key, html: "<!doctype html><h1>계획서</h1><svg></svg>" });
check("pc uploads doc", res.status === 200 && (await res.json()).ok);
check("bad key refused", (await pc({ key: "../etc/passwd", html: "x" })).status === 400);
check("needs pc secret", (await pc({ key, html: "x" }, "Bearer no")).status !== 200);
await pc({ key: "prep/aaaaaaaaaaaa/doc/0", html: "<p>초안</p>" });

const get = (path, cookie = "") => worker.fetch(new Request(`${O}${path}`, { headers: cookie ? { cookie } : {} }), env);
res = await get("/hub/dev/0123456789ab/" + encodeURIComponent("프로그램계획서.html"));
check("logged-out blocked", res.status === 401);
const link = await loginLink(env, O);
const login = await worker.fetch(new Request(link, { redirect: "manual" }), env);
const cookie = (login.headers.get("set-cookie") || "").split(";")[0];
check("login cookie", cookie.startsWith("ar_s="), login.headers.get("set-cookie"));
res = await get("/hub/dev/0123456789ab/" + encodeURIComponent("프로그램계획서.html"), cookie);
const body = await res.text();
check("phone opens approved doc", res.status === 200 && body.includes("<h1>계획서</h1>"), `${res.status} ${body.slice(0, 80)}`);
check("doc csp blocks scripts", (res.headers.get("content-security-policy") || "").includes("default-src 'none'"));
res = await get("/hub/prep/aaaaaaaaaaaa/doc/0", cookie);
check("phone opens draft", res.status === 200 && (await res.text()).includes("초안"));
res = await get("/hub/dev/0123456789ab/" + encodeURIComponent("SW설계문서.html"), cookie);
check("missing doc explained", res.status === 404 && (await res.text()).includes("아직 폰에 올라오지 않은"));

res = await pc({ keep: [key] });
check("keep prunes others", (await res.json()).removed === 1 && !store.has("doc:prep/aaaaaaaaaaaa/doc/0") && store.has("doc:" + key));

check("stage request ok", (await appDevRequest(env, { id: "0123456789ab", stage: "design" }, "stage")).ok);
check("stage request bad stage", !(await appDevRequest(env, { id: "0123456789ab", stage: "plan" }, "stage")).ok);
const reqs = await takeDevRequests(env);
check("stage queued for pc", reqs.length === 1 && reqs[0].type === "stage" && reqs[0].stage === "design", JSON.stringify(reqs));

if (failures) { console.log(`${failures} failed`); process.exit(1); }
console.log("ALL PASS");
