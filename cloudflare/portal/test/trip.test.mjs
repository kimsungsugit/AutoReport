import { majorRoads, thinPath, tripPlaces, tripRoute } from "../src/index.js";

let failures = 0;
const check = (name, cond, detail = "") => { console.log(`${cond ? "PASS" : "FAIL"} ${name} ${cond ? "" : detail}`); if (!cond) failures += 1; };

const env = { KAKAO_REST_KEY: "k".repeat(32) };
const XY = { 현보: ["126.93", "37.36", "경기 군포시 공단로"], 그린코어: ["127.09", "37.20", "경기 화성시 동탄대로"], 모비스: ["126.97", "37.34", "경기 의왕시 철도박물관로"] };
let navi = true, lastNavi = "", lastOsrm = "";
const section = (km, roads, guides = []) => ({ distance: km * 1000, duration: km * 70, roads: roads.map(([name, rk, v]) => ({ name, distance: rk * 1000, vertexes: v || [127, 37.3] })), guides });
globalThis.fetch = async (url) => {
  const u = String(url);
  if (u.includes("dapi.kakao.com/v2/local/search/keyword")) {
    const q = decodeURIComponent(u.split("query=")[1].split("&")[0]);
    const hit = XY[q];
    return { ok: true, json: async () => ({ documents: hit ? [{ x: hit[0], y: hit[1], place_name: q, road_address_name: hit[2] }] : [] }) };
  }
  if (u.includes("dapi.kakao.com")) return { ok: true, json: async () => ({ documents: [] }) };
  if (u.includes("apis-navi.kakaomobility.com")) {
    lastNavi = u;
    if (!navi) return { ok: false, json: async () => ({}) };
    const legs = u.includes("waypoints=") ? u.split("waypoints=")[1].split("&")[0].split("|").length + 1 : 1;
    const secs = [section(31.4, [["공단로", 0.8, [126.93, 37.36]], ["영동고속도로", 12], ["영동고속도로", 3], ["서해안고속도로", 10], ["", 0.3], ["동탄대로", 5.3, [127.09, 37.2]]],
      [{ name: "군포IC", type: 1 }, { name: "안산JC", type: 2 }, { name: "좌회전", type: 1 }])];
    for (let i = 1; i < legs; i++) secs.push(section(20, [["동탄대로", 4], ["경부고속도로", 16]]));
    return { ok: true, json: async () => ({ routes: [{ result_code: 0, summary: { distance: secs.reduce((a, s) => a + s.distance, 0), duration: 3000 }, sections: secs }] }) };
  }
  if (u.includes("router.project-osrm.org")) {
    lastOsrm = u;
    return { ok: true, json: async () => ({ routes: [{ distance: 33000, duration: 2500, geometry: { coordinates: [[126.93, 37.36], [127.09, 37.2]] },
      legs: [{ distance: 33000, duration: 2500, steps: [{ name: "공단로", distance: 700 }, { name: "영동고속도로", distance: 20000 }, { name: "", ref: "50", distance: 9000 }, { name: "동탄대로", distance: 3300 }] }] }] }) };
  }
  if (u.includes("nominatim") || u.includes("photon")) return { ok: true, json: async () => (u.includes("photon") ? { features: [] } : []) };
  return { ok: false, json: async () => ({}) };
};

check("major roads merge and drop short", JSON.stringify(majorRoads([{ name: "공단로", km: 0.8 }, { name: "영동고속도로", km: 12 }, { name: "영동고속도로", km: 3 }, { name: "", km: 1 }, { name: "서해안고속도로", km: 10 }, { name: "영동고속도로", km: 4 }]))
  === JSON.stringify(["영동고속도로", "서해안고속도로"]));

const r = await tripRoute(env, "현보", "그린코어");
check("kakao route", r.ok && r.via === "kakao" && r.km === 31.4 && r.legs.length === 1, JSON.stringify(r).slice(0, 200));
check("leg roads and ICs", JSON.stringify(r.legs[0].roads) === JSON.stringify(["영동고속도로", "서해안고속도로", "동탄대로"]) && r.legs[0].ics.join() === "군포IC,안산JC", JSON.stringify(r.legs[0]));
check("path lat,lon", r.path[0][0] === 37.36 && r.path[0][1] === 126.93, JSON.stringify(r.path));

const multi = await tripRoute(env, "", "", { points: ["현보", "그린코어", "모비스"], round_trip: true });
check("waypoints sent", lastNavi.includes("waypoints=127.09,37.2|126.97,37.34") && lastNavi.includes("destination=126.93,37.36"), lastNavi);
check("legs per stop", multi.ok && multi.legs.length === 3 && multi.legs[1].from === "그린코어" && multi.legs[2].to === "현보" && multi.places.length === 3, JSON.stringify(multi.legs));

let geoCalls = 0;
const realFetch = globalThis.fetch;
globalThis.fetch = async (url, o) => { if (String(url).includes("search/keyword")) geoCalls += 1; return realFetch(url, o); };
const given = await tripRoute(env, "", "", { points: [{ query: "회사", lat: 37.36, lon: 126.93, label: "군포 공단로" }, { query: "그린코어", lat: 37.2, lon: 127.09, label: "화성 동탄대로" }, { query: "회사", lat: 37.36, lon: 126.93, label: "군포 공단로" }] });
check("given coordinates skip search", given.ok && geoCalls === 0 && given.legs.length === 2 && given.places[1].label === "화성 동탄대로" && lastNavi.includes("waypoints=127.09,37.2"), JSON.stringify(given).slice(0, 200));
check("bad coordinates are searched", (await tripRoute(env, "", "", { points: [{ query: "현보", lat: 0, lon: 0 }, "그린코어"] })).ok && geoCalls === 2);
const cands = await tripPlaces(env, ["현보", "없는곳", ""]);
check("places candidates", cands.ok && cands.results.length === 2 && cands.results[0].candidates[0].label.includes("군포") && cands.results[1].candidates.length === 0, JSON.stringify(cands));
globalThis.fetch = realFetch;
navi = false;
const o = await tripRoute(env, "현보", "그린코어");
check("osrm fallback with steps", o.ok && o.via === "osrm" && o.km === 33 && lastOsrm.includes("steps=true") && o.legs[0].roads.join() === "영동고속도로,50,동탄대로", JSON.stringify(o.legs));
const miss = await tripRoute(env, "현보", "없는곳");
check("missing place", !miss.ok && miss.error.includes("없는곳"));
check("needs both", !(await tripRoute(env, "", "그린코어")).ok);
const thin = thinPath(Array.from({ length: 2000 }, (_, i) => [i, i]), 600);
check("thin path keeps ends", thin.length === 600 && thin[0][0] === 0 && thin[599][0] === 1999);

if (failures) { console.log(`${failures} FAILED`); process.exit(1); }
console.log("ALL PASS");
