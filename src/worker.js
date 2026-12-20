// Cloudflare Worker: POST /api/contacto -> mail relay. Everything else is static assets.
const MAX_BODY = 64 * 1024;
const ORIGINS = ["https://thesisdg.com", "https://www.thesisdg.com"];
const FORMS = ["contacto", "proyecto", "portfolio"];
// Same rule as relay/app.py EMAIL_RE, so the relay never rejects what the Worker accepted.
const EMAIL = /^[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$/;
const LABEL = { contacto: "Cuestionario", proyecto: "Nuevo proyecto", portfolio: "Portfolio" };

const json = (status, body, extra = {}) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...extra },
  });
const bad = (status, error, extra) => json(status, { ok: false, error }, extra);

function normalizeFields(raw) {
  let pairs;
  if (Array.isArray(raw)) pairs = raw;
  else if (raw && typeof raw === "object") pairs = Object.entries(raw);
  else return null;
  const out = [];
  for (const p of pairs) {
    if (!Array.isArray(p) || p.length !== 2) return null;
    const k = String(p[0]).trim();
    const v = String(p[1] ?? "").trim();
    if (!k || k.startsWith("_") || !v) continue;
    out.push([k.slice(0, 80), v.slice(0, 5000)]);
  }
  return out.slice(0, 40);
}

async function handleContact(request, env) {
  if (request.method !== "POST") return bad(405, "method not allowed", { Allow: "POST" });
  if (!ORIGINS.includes(request.headers.get("Origin") || "")) return bad(403, "forbidden");
  if (!(request.headers.get("Content-Type") || "").toLowerCase().includes("application/json"))
    return bad(415, "unsupported media type");
  const declared = Number(request.headers.get("Content-Length") || 0);
  if (declared > MAX_BODY) return bad(413, "payload too large");

  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  const rl = await env.CONTACT_LIMIT.limit({ key: ip });
  if (!rl.success) return bad(429, "too many requests");

  const text = await request.text();
  if (new TextEncoder().encode(text).length > MAX_BODY) return bad(413, "payload too large");
  let data;
  try { data = JSON.parse(text); } catch { return bad(400, "invalid json"); }
  if (!data || typeof data !== "object" || Array.isArray(data)) return bad(400, "invalid payload");

  if (data._honey) return json(200, { ok: true });
  if (!FORMS.includes(data.form)) return bad(400, "invalid form");
  const replyTo = typeof data.reply_to === "string" ? data.reply_to.trim() : "";
  if (!EMAIL.test(replyTo) || replyTo.length > 254) return bad(400, "invalid reply_to");
  const fields = normalizeFields(data.fields);
  if (!fields || !fields.length) return bad(400, "invalid fields");
  let subject = typeof data.subject === "string" ? data.subject.trim() : "";
  if (!subject) subject = `${LABEL[data.form]} · ${replyTo}`;
  subject = subject.replace(/[\r\n]+/g, " ").slice(0, 200);

  try {
    const r = await fetch(`${env.RELAY_URL}/send`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${env.RELAY_TOKEN}` },
      body: JSON.stringify({ form: data.form, subject, reply_to: replyTo, fields }),
    });
    if (r.status === 200) return json(200, { ok: true });
  } catch { /* fall through */ }
  return bad(502, "delivery failed");
}

// Visitor country (ISO 3166 alpha-2) from Cloudflare's geo data, used to preselect the
// contact form country. XX = unknown, T1 = Tor: both reported as null.
function visitorCountry(request) {
  const code = request.cf && typeof request.cf.country === "string" ? request.cf.country : "";
  return json(200, { country: /^[A-Z]{2}$/.test(code) && code !== "XX" ? code : null });
}

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/contacto") return handleContact(request, env);
    if (pathname === "/api/pais") return visitorCountry(request);
    return env.ASSETS.fetch(request);
  },
};
