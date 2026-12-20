import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/worker.js";

const ORIGIN = "https://thesisdg.com";
let calls, relayResponse;
const realFetch = globalThis.fetch;
test.beforeEach(() => {
  calls = [];
  relayResponse = () => new Response('{"ok":true}', { status: 200 });
  globalThis.fetch = async (url, init) => { calls.push({ url, init }); return relayResponse(); };
});
test.after(() => { globalThis.fetch = realFetch; });

const mkEnv = (success = true) => ({
  ASSETS: { fetch: async () => new Response("asset") },
  CONTACT_LIMIT: { limit: async () => ({ success }) },
  RELAY_URL: "https://relay.example",
  RELAY_TOKEN: "sekret",
});
const good = { form: "contacto", subject: "Hola", reply_to: "a@b.com", fields: { Nombre: "Ana", _x: "no" } };
const req = (body, o = {}) => new Request("https://thesisdg.com/api/contacto", {
  method: o.method || "POST",
  headers: { "Content-Type": "application/json", Origin: ORIGIN, ...(o.headers || {}) },
  body: o.method === "GET" ? undefined : (typeof body === "string" ? body : JSON.stringify(body)),
});

test("forwards valid payload", async () => {
  const r = await worker.fetch(req(good), mkEnv());
  assert.equal(r.status, 200);
  assert.deepEqual(await r.json(), { ok: true });
  assert.equal(r.headers.get("Cache-Control"), "no-store");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "https://relay.example/send");
  assert.equal(calls[0].init.headers.Authorization, "Bearer sekret");
  assert.deepEqual(JSON.parse(calls[0].init.body), {
    form: "contacto", subject: "Hola", reply_to: "a@b.com", fields: [["Nombre", "Ana"]],
  });
});
test("array fields kept, underscore keys dropped, subject built", async () => {
  const r = await worker.fetch(req({ form: "proyecto", reply_to: "a@b.com", fields: [["A", "1"], ["_b", "2"]] }), mkEnv());
  assert.equal(r.status, 200);
  const b = JSON.parse(calls[0].init.body);
  assert.deepEqual(b.fields, [["A", "1"]]);
  assert.ok(b.subject.length > 0);
});
test("honeypot silently dropped", async () => {
  const r = await worker.fetch(req({ ...good, _honey: "x" }), mkEnv());
  assert.equal(r.status, 200);
  assert.equal(calls.length, 0);
});
test("bad origin 403", async () => {
  const r = await worker.fetch(req(good, { headers: { Origin: "https://evil.com" } }), mkEnv());
  assert.equal(r.status, 403);
  assert.equal(calls.length, 0);
});
test("GET 405", async () => {
  const r = await worker.fetch(req(null, { method: "GET" }), mkEnv());
  assert.equal(r.status, 405);
  assert.equal(r.headers.get("Allow"), "POST");
});
test("non-JSON 415", async () => {
  const r = await worker.fetch(req("x", { headers: { "Content-Type": "text/plain" } }), mkEnv());
  assert.equal(r.status, 415);
});
test("oversized 413", async () => {
  const r = await worker.fetch(req("x".repeat(70000)), mkEnv());
  assert.equal(r.status, 413);
  assert.equal(calls.length, 0);
});
test("rate limited 429", async () => {
  const r = await worker.fetch(req(good), mkEnv(false));
  assert.equal(r.status, 429);
  assert.equal(calls.length, 0);
});
test("malformed reply_to rejected like the relay does", async () => {
  for (const bad of ["a(b@x.com", "a@x..com", "a@-x.com", "ñoño@x.com", "a@x.c"]) {
    const r = await worker.fetch(req({ ...good, reply_to: bad }), mkEnv());
    assert.equal(r.status, 400, bad);
  }
  assert.equal(calls.length, 0);
});
test("invalid reply_to 400", async () => {
  const r = await worker.fetch(req({ ...good, reply_to: "nope" }), mkEnv());
  assert.equal(r.status, 400);
  assert.equal((await r.json()).ok, false);
  assert.equal(calls.length, 0);
});
test("relay 500 -> 502 no leak", async () => {
  relayResponse = () => new Response("secret detail sekret", { status: 500 });
  const r = await worker.fetch(req(good), mkEnv());
  assert.equal(r.status, 502);
  const t = await r.text();
  assert.deepEqual(JSON.parse(t), { ok: false, error: "delivery failed" });
  assert.ok(!t.includes("sekret"));
});
test("fetch throws -> 502", async () => {
  relayResponse = () => { throw new Error("boom sekret"); };
  const r = await worker.fetch(req(good), mkEnv());
  assert.equal(r.status, 502);
  assert.ok(!(await r.text()).includes("sekret"));
});
test("other paths go to ASSETS", async () => {
  const r = await worker.fetch(new Request("https://thesisdg.com/"), mkEnv());
  assert.equal(await r.text(), "asset");
});

const geo = (cf) => {
  const r = new Request("https://thesisdg.com/api/pais");
  if (cf) Object.defineProperty(r, "cf", { value: cf });
  return r;
};
test("GET /api/pais returns the visitor's country code", async () => {
  const r = await worker.fetch(geo({ country: "AR", city: "Rosario" }), mkEnv());
  assert.equal(r.status, 200);
  assert.deepEqual(await r.json(), { country: "AR" });
  assert.equal(r.headers.get("Cache-Control"), "no-store");
  assert.equal(calls.length, 0);
});
test("GET /api/pais without geo data returns null", async () => {
  for (const cf of [undefined, {}, { country: "XX" }, { country: "T1" }]) {
    const r = await worker.fetch(geo(cf), mkEnv());
    assert.deepEqual(await r.json(), { country: null });
  }
});
