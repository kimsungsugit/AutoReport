const encoder = new TextEncoder();

function toHex(buffer) {
  return [...new Uint8Array(buffer)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function base64UrlToBytes(value) {
  const base64 = value.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(value.length / 4) * 4, "=");
  return Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
}

export function nowSeconds() {
  return Math.floor(Date.now() / 1000);
}

export function timingSafeEqual(a, b) {
  const left = encoder.encode(String(a));
  const right = encoder.encode(String(b));
  if (left.length !== right.length) return false;
  let diff = 0;
  for (let i = 0; i < left.length; i += 1) diff |= left[i] ^ right[i];
  return diff === 0;
}

export async function hmacHex(secret, message) {
  const key = await crypto.subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return toHex(await crypto.subtle.sign("HMAC", key, encoder.encode(message)));
}

export function signingMessage(purpose, parts, exp) {
  return [purpose, ...parts, String(exp)].join("|");
}

export async function sign(secret, purpose, parts, exp) {
  return hmacHex(secret, signingMessage(purpose, parts, exp));
}

export async function verify(secret, purpose, parts, exp, sig) {
  if (!secret || !sig || !/^\d+$/.test(String(exp || ""))) return false;
  if (Number(exp) < nowSeconds()) return false;
  return timingSafeEqual(await sign(secret, purpose, parts, exp), sig);
}

export async function makeSessionCookie(secret, hours) {
  const exp = nowSeconds() + Math.round(hours * 3600);
  const sig = await sign(secret, "session", [], exp);
  return { value: `${exp}.${sig}`, maxAge: exp - nowSeconds() };
}

export async function verifySessionCookie(secret, value) {
  const match = /^(\d+)\.([0-9a-f]{64})$/.exec(String(value || ""));
  if (!match) return false;
  return verify(secret, "session", [], match[1], match[2]);
}

export function readCookie(request, name) {
  const header = request.headers.get("cookie") || "";
  for (const part of header.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === name) return rest.join("=");
  }
  return "";
}

let accessKeys = { team: "", fetchedAt: 0, keys: [] };

async function loadAccessKeys(team) {
  if (accessKeys.team === team && Date.now() - accessKeys.fetchedAt < 3600_000) return accessKeys.keys;
  const response = await fetch(`https://${team}/cdn-cgi/access/certs`);
  if (!response.ok) return [];
  const body = await response.json();
  accessKeys = { team, fetchedAt: Date.now(), keys: body.keys || [] };
  return accessKeys.keys;
}

export async function verifyAccessJwt(token, team, aud) {
  if (!token || !team || !aud) return false;
  const parts = token.split(".");
  if (parts.length !== 3) return false;
  try {
    const header = JSON.parse(new TextDecoder().decode(base64UrlToBytes(parts[0])));
    const payload = JSON.parse(new TextDecoder().decode(base64UrlToBytes(parts[1])));
    const audiences = Array.isArray(payload.aud) ? payload.aud : [payload.aud];
    if (!audiences.includes(aud) || !payload.exp || payload.exp < nowSeconds()) return false;
    const jwk = (await loadAccessKeys(team)).find((k) => k.kid === header.kid);
    if (!jwk) return false;
    const key = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    return crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, base64UrlToBytes(parts[2]), encoder.encode(`${parts[0]}.${parts[1]}`));
  } catch {
    return false;
  }
}
