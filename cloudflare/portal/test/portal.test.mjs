import { spawn, spawnSync } from "node:child_process";
import { createHmac } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const PORT = 8799;
const BASE = `http://127.0.0.1:${PORT}`;
const PC_SECRET = "test-pc-secret-0123456789";
const SIGNING_SECRET = "test-signing-secret-0123456789";
const PERSIST = join(ROOT, ".wrangler-test", String(Date.now()));
const NPX = process.platform === "win32" ? "npx.cmd" : "npx";

let failures = 0;
function check(name, condition, detail = "") {
  if (condition) console.log(`PASS ${name}`);
  else {
    failures += 1;
    console.log(`FAIL ${name} ${detail}`);
  }
}

function sign(purpose, parts, exp) {
  return createHmac("sha256", SIGNING_SECRET).update([purpose, ...parts, String(exp)].join("|")).digest("hex");
}

const pcHeaders = { authorization: `Bearer ${PC_SECRET}`, "content-type": "application/json" };
const post = (path, body, headers = pcHeaders) => fetch(BASE + path, { method: "POST", headers, body: JSON.stringify(body) });

function change(id, overrides = {}) {
  return { id, key: "APPL-12", type: "dates", summary: "테스트 작업", start: "2026-12-01", end: "2026-12-19", current_end: "2026-12-12", status: "pending", ...overrides };
}

async function waitForServer() {
  for (let i = 0; i < 120; i += 1) {
    try {
      const res = await fetch(`${BASE}/health`);
      if (res.ok) return true;
    } catch {}
    await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}

mkdirSync(PERSIST, { recursive: true });
writeFileSync(join(ROOT, ".dev.vars"), `PC_SECRET=${PC_SECRET}\nSIGNING_SECRET=${SIGNING_SECRET}\n`);
const migrate = spawnSync(NPX, ["wrangler", "d1", "execute", "DB", "--local", "--persist-to", PERSIST, "--file", "schema.sql"], { cwd: ROOT, encoding: "utf8", shell: process.platform === "win32" });
check("schema applied", migrate.status === 0, migrate.stderr);

const server = spawn(NPX, ["wrangler", "dev", "--local", "--port", String(PORT), "--ip", "127.0.0.1", "--persist-to", PERSIST], { cwd: ROOT, stdio: ["ignore", "pipe", "pipe"], shell: process.platform === "win32", detached: process.platform !== "win32" });
let serverLog = "";
server.stdout.on("data", (d) => (serverLog += d));
server.stderr.on("data", (d) => (serverLog += d));

try {
  check("server started", await waitForServer(), serverLog.slice(-800));

  check("pc sync requires auth", (await post("/api/pc/sync", { changes: [] }, { "content-type": "application/json" })).status === 401);

  const brief = { generated_at: "2026-12-10T09:00:00", kpis: { overdue: 2, due_today: 1, in_progress: 5, pending: 2 }, today: [{ key: "APPL-3", summary: "지연 작업", end: "2026-12-08", bucket: "overdue" }], refresh: { ok: true } };
  let res = await (await post("/api/pc/sync", { changes: [change("aaaaaaaaaaaa"), change("bbbbbbbbbbbb", { type: "complete", key: "APPL-13" }), { id: "bad", key: "x" }], brief })).json();
  check("sync inserts valid pending changes only", JSON.stringify(res.inserted) === JSON.stringify(["aaaaaaaaaaaa", "bbbbbbbbbbbb"]), JSON.stringify(res));
  check("telegram off without secrets", res.telegram === false);

  res = await fetch(`${BASE}/`, { redirect: "manual" });
  check("portal requires login", res.status === 401 && (await res.text()).includes("로그인이 필요합니다"));

  res = await fetch(`${BASE}/login?exp=9999999999&sig=${"0".repeat(64)}`, { redirect: "manual" });
  check("bad login link rejected", res.status === 403);

  const exp = Math.floor(Date.now() / 1000) + 600;
  res = await fetch(`${BASE}/login?exp=${exp}&sig=${sign("login", [], exp)}`, { redirect: "manual" });
  const cookie = (res.headers.get("set-cookie") || "").split(";")[0];
  check("login link sets session cookie", res.status === 303 && cookie.startsWith("ar_s=") && /HttpOnly/.test(res.headers.get("set-cookie")));

  res = await fetch(`${BASE}/`, { headers: { cookie } });
  check("portal page renders", res.status === 200 && (await res.text()).includes("승인 대기"));

  let data = await (await fetch(`${BASE}/api/portal/data`, { headers: { cookie } })).json();
  check("portal data has pending + brief", data.pending.length === 2 && data.brief.kpis.overdue === 2 && data.brief.today.length === 1, JSON.stringify(data));
  const appData = await (await fetch(`${BASE}/api/app/snapshot`, { headers: { cookie } })).json();
  check("app snapshot has live approvals and brief kpis", appData.ok && appData.approvals.length === 2 && appData.dashboard.kpis.pending === 2 && appData.dashboard.kpis.overdue === 2, JSON.stringify(appData).slice(0, 300));
  res = await fetch(`${BASE}/`, { headers: { cookie } });
  check("home is the kims hub app", (await res.text()).includes('data-mode="cloud"'));
  res = await fetch(`${BASE}/classic`, { headers: { cookie } });
  check("old portal page kept at /classic", res.status === 200 && (await res.text()).includes("portal-body"));

  res = await post("/api/portal/decide", { id: "aaaaaaaaaaaa", decision: "approve" }, { cookie, "content-type": "application/json", origin: "https://evil.example" });
  check("cross-origin decide blocked", res.status === 401);

  res = await post("/api/portal/decide", { id: "aaaaaaaaaaaa", decision: "approve" }, { cookie, "content-type": "application/json", origin: BASE });
  check("portal approve works", res.status === 200 && (await res.json()).ok === true);
  res = await post("/api/portal/decide", { id: "aaaaaaaaaaaa", decision: "reject" }, { cookie, "content-type": "application/json", origin: BASE });
  check("second decision refused", res.status === 409);

  const actExp = Math.floor(Date.now() / 1000) + 600;
  const actSig = sign("act", ["bbbbbbbbbbbb", "reject"], actExp);
  res = await fetch(`${BASE}/act/bbbbbbbbbbbb/reject?exp=${actExp}&sig=${actSig}`);
  check("act GET shows confirm page without deciding", res.status === 200 && (await res.text()).includes("거절하기"));
  res = await fetch(`${BASE}/act/bbbbbbbbbbbb/approve?exp=${actExp}&sig=${actSig}`, { method: "POST" });
  check("act signature bound to decision", res.status === 403);
  res = await fetch(`${BASE}/act/bbbbbbbbbbbb/reject?exp=${actExp}&sig=${actSig}`, { method: "POST" });
  check("act POST decides", res.status === 200 && (await res.json()).ok === true);
  const oldExp = Math.floor(Date.now() / 1000) - 10;
  res = await fetch(`${BASE}/act/bbbbbbbbbbbb/reject?exp=${oldExp}&sig=${sign("act", ["bbbbbbbbbbbb", "reject"], oldExp)}`, { method: "POST" });
  check("expired act link refused", res.status === 403);

  res = await (await post("/api/pc/sync", { changes: [change("aaaaaaaaaaaa"), change("bbbbbbbbbbbb", { type: "complete", key: "APPL-13" })] })).json();
  const decided = Object.fromEntries(res.decisions.map((d) => [d.id, `${d.status}/${d.decided_via}`]));
  check("sync returns phone decisions", decided.aaaaaaaaaaaa === "approved/portal" && decided.bbbbbbbbbbbb === "rejected/act", JSON.stringify(res.decisions));

  res = await (await post("/api/pc/ack", { results: [{ id: "aaaaaaaaaaaa", ok: true, status: "approved" }, { id: "bbbbbbbbbbbb", ok: true, status: "rejected" }] })).json();
  check("ack accepted", res.acked === 2);
  res = await (await post("/api/pc/sync", { changes: [change("cccccccccccc"), change("dddddddddddd")] })).json();
  check("acked decisions not returned again", res.decisions.length === 0 && res.inserted.length === 2, JSON.stringify(res));

  res = await (await post("/api/pc/sync", { changes: [change("cccccccccccc", { status: "approved" })] })).json();
  check("hub-side decision closes worker row silently", res.decisions.length === 0);
  data = await (await fetch(`${BASE}/api/portal/data`, { headers: { cookie } })).json();
  const recent = Object.fromEntries(data.recent.map((r) => [r.id, `${r.status}/${r.decided_via}/${r.result}`]));
  check("hub decision recorded as pc/applied", recent.cccccccccccc === "approved/pc/applied", JSON.stringify(recent));
  check("missing pending row withdrawn", recent.dddddddddddd && recent.dddddddddddd.startsWith("withdrawn/pc"), JSON.stringify(recent));
  check("no pending left", data.pending.length === 0);

  const sugg = (id, extra = {}) => ({ id, kind: "suggestion", type: "suggestion", key: "APPL", summary: "새 작업 제안", start: "2026-12-14", end: "2026-12-18", label: "신규 작업", project: "AutoReport", revision: "rev-1", approvable: true, status: "pending", ...extra });
  res = await (await post("/api/pc/sync", { changes: [sugg("s0000000000a"), sugg("s0000000000b", { approvable: false })], suggestions_included: true })).json();
  check("suggestions inserted", res.inserted.length === 2, JSON.stringify(res));
  res = await post("/api/portal/decide", { id: "s0000000000b", decision: "approve" }, { cookie, "content-type": "application/json", origin: BASE });
  check("non-approvable suggestion cannot be approved", res.status === 409);
  const sExp = Math.floor(Date.now() / 1000) + 600;
  res = await fetch(`${BASE}/act/s0000000000b/approve?exp=${sExp}&sig=${sign("act", ["s0000000000b", "approve"], sExp)}`);
  check("act approve page refuses non-approvable", res.status === 409);
  res = await post("/api/portal/decide", { id: "s0000000000a", decision: "approve" }, { cookie, "content-type": "application/json", origin: BASE });
  check("approvable suggestion approved", res.status === 200);
  res = await (await post("/api/pc/sync", { changes: [] })).json();
  const sd = res.decisions.find((d) => d.id === "s0000000000a");
  check("suggestion decision carries kind + revision", sd && sd.kind === "suggestion" && sd.revision === "rev-1", JSON.stringify(res.decisions));
  data = await (await fetch(`${BASE}/api/portal/data`, { headers: { cookie } })).json();
  check("suggestions kept when not included in sync", data.pending.some((c) => c.id === "s0000000000b"), JSON.stringify(data.pending));
  await post("/api/pc/sync", { changes: [], suggestions_included: true });
  data = await (await fetch(`${BASE}/api/portal/data`, { headers: { cookie } })).json();
  check("suggestions withdrawn when PC list omits them", !data.pending.some((c) => c.id === "s0000000000b"));

  res = await fetch(`${BASE}/icon-192.png`);
  const bytes = new Uint8Array(await res.arrayBuffer());
  check("icon served as png", res.status === 200 && res.headers.get("content-type") === "image/png" && bytes[1] === 0x50 && bytes[2] === 0x4e);
  res = await fetch(`${BASE}/manifest.webmanifest`);
  const manifest = await res.json();
  check("manifest served", manifest.short_name === "킴스 허브" && manifest.icons.length >= 3);
  res = await fetch(`${BASE}/`, { headers: { cookie } });
  const pageHtml = await res.text();
  check("portal links manifest + icon and refreshes session", pageHtml.includes('rel="manifest"') && pageHtml.includes("apple-touch-icon") && (res.headers.get("set-cookie") || "").startsWith("ar_s="));

  res = await fetch(`${BASE}/tg/webhook`, { method: "POST", body: "{}" });
  check("telegram webhook requires secret", res.status === 403);
  res = await fetch(`${BASE}/api/pc/sync`, { method: "GET", headers: pcHeaders });
  check("pc endpoints are POST only", res.status === 405);
} finally {
  if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(server.pid), "/t", "/f"]);
  else {
    try {
      process.kill(-server.pid, "SIGTERM");
    } catch {}
  }
}

console.log(failures ? `\n${failures} FAILED` : "\nALL PASS");
process.exit(failures ? 1 : 0);
