import { checkHeartbeat } from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

function fakeEnv(state) {
  const store = new Map(Object.entries(state).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    NTFY_TOPIC: "topic-x",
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

const posts = [];
globalThis.fetch = async (url, opts) => { posts.push({ url, body: JSON.parse(opts.body) }); return { ok: true, json: async () => ({ ok: true }) }; };

// 2026-12-11(금) 11:00 KST = 02:00 UTC
const now = new Date("2026-12-11T02:00:00Z");
const fresh = fakeEnv({ brief: { at: "2026-12-11T01:50:00.000Z", brief: { off_days: [] } } });
let r = await checkHeartbeat(fresh, now);
check("recent sync does not alert", r.alert === false && posts.length === 0, JSON.stringify(r));

const stale = fakeEnv({ brief: { at: "2026-12-11T01:00:00.000Z", brief: { off_days: [] } } });
r = await checkHeartbeat(stale, now);
check("60 min silent in work hours alerts once", r.alert === true && posts.length === 1 && posts[0].body.topic === "topic-x" && posts[0].body.title === "PC 연결 끊김", JSON.stringify(r));
r = await checkHeartbeat(stale, new Date("2026-12-11T02:15:00Z"));
check("same outage not repeated", r.alert === false && posts.length === 1, JSON.stringify(r));

const offDay = fakeEnv({ brief: { at: "2026-12-11T01:00:00.000Z", brief: { off_days: ["2026-12-11"] } } });
r = await checkHeartbeat(offDay, now);
check("leave day skipped", r.alert === false && posts.length === 1, JSON.stringify(r));

const night = fakeEnv({ brief: { at: "2026-12-11T09:00:00.000Z", brief: { off_days: [] } } });
r = await checkHeartbeat(night, new Date("2026-12-11T12:00:00Z"));
check("after 18:30 KST skipped", r.alert === false && posts.length === 1, JSON.stringify(r));

const weekend = fakeEnv({ brief: { at: "2026-12-12T00:00:00.000Z", brief: { off_days: [] } } });
r = await checkHeartbeat(weekend, new Date("2026-12-12T03:00:00Z"));
check("weekend skipped", r.alert === false && posts.length === 1, JSON.stringify(r));

if (failures) { console.log(`${failures} failed`); process.exit(1); }
console.log("ALL PASS");
