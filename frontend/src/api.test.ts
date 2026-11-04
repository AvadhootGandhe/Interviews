import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { stripTypeScriptTypes } from "node:module";
import { afterEach, test } from "node:test";

// api.ts uses a TypeScript parameter property, which Node's default type stripping
// cannot load, so it is transformed here (the source stays untouched).
const src = readFileSync(new URL("./api.ts", import.meta.url), "utf8");
const js = stripTypeScriptTypes(src, { mode: "transform" });
const { api, ApiError } = await import(`data:text/javascript,${encodeURIComponent(js)}`);

type Call = { url: string; init: RequestInit };
const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

function stubFetch(respond: (url: string, init: RequestInit) => Response | Promise<Response>): Call[] {
  const calls: Call[] = [];
  globalThis.fetch = (async (url: string, init: RequestInit = {}) => {
    calls.push({ url, init });
    return respond(url, init);
  }) as typeof fetch;
  return calls;
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

test("GET has no JSON header and no body", async () => {
  const calls = stubFetch(() => json({ companies: [], voice: false }));
  const r = await api.companies();
  assert.deepEqual(r, { companies: [], voice: false });
  assert.equal(calls[0].url, "/api/companies");
  assert.equal(calls[0].init.headers, undefined);
  assert.equal(calls[0].init.body, undefined);
});

test("POST with a body sends JSON with the JSON header", async () => {
  const calls = stubFetch(() => json({ message: "ok", done: false, ends_at: 1, is_final_question: false }));
  await api.answer("abc", "I led the migration \"fast\" 🙂");
  assert.equal(calls[0].url, "/api/sessions/abc/answer");
  assert.equal(calls[0].init.method, "POST");
  assert.deepEqual(calls[0].init.headers, { "Content-Type": "application/json" });
  assert.deepEqual(JSON.parse(calls[0].init.body as string), { text: "I led the migration \"fast\" 🙂" });
});

test("POST with no body (end, voiceToken) sends no JSON header", async () => {
  const calls = stubFetch(() => json({}));
  await api.end("abc");
  await api.voiceToken("abc");
  for (const c of calls) {
    assert.equal(c.init.method, "POST");
    assert.equal(c.init.body, undefined);
    assert.equal(c.init.headers, undefined);
  }
});

test("FormData upload never sets Content-Type (keeps the multipart boundary)", async () => {
  const calls = stubFetch(() => json({ resume_id: "r1", resume: { headline: "", skills: [], items: [] } }));
  const file = new File([new Uint8Array([37, 80, 68, 70])], "cv.pdf", { type: "application/pdf" });
  const r = await api.uploadResume(file);
  assert.equal(r.resume_id, "r1");
  assert.ok(calls[0].init.body instanceof FormData);
  assert.equal(calls[0].init.headers, undefined);
  assert.equal((calls[0].init.body as FormData).get("file") instanceof File, true);
});

test("empty answer text is still sent as a string body", async () => {
  const calls = stubFetch(() => json({}));
  await api.answer("abc", "");
  assert.deepEqual(JSON.parse(calls[0].init.body as string), { text: "" });
});

test("non-2xx with a string detail surfaces that detail and the status", async () => {
  stubFetch(() => json({ detail: "That interview has ended." }, 409));
  await assert.rejects(api.answer("abc", "hi"), (e: InstanceType<typeof ApiError>) => {
    assert.ok(e instanceof ApiError);
    assert.equal(e.status, 409);
    assert.equal(e.message, "That interview has ended.");
    return true;
  });
});

test("non-2xx with a validation-error list (FastAPI 422) falls back to a readable default", async () => {
  stubFetch(() => json({ detail: [{ loc: ["body", "text"], msg: "field required" }] }, 422));
  await assert.rejects(api.answer("abc", "hi"), (e: InstanceType<typeof ApiError>) => {
    assert.equal(e.status, 422);
    assert.equal(e.message, "Something went wrong. Please try again.");
    return true;
  });
});

test("non-2xx with a non-JSON body (proxy HTML) falls back to a readable default", async () => {
  stubFetch(() => new Response("<html>502 Bad Gateway</html>", { status: 502 }));
  await assert.rejects(api.report("abc"), (e: InstanceType<typeof ApiError>) => {
    assert.equal(e.status, 502);
    assert.equal(e.message, "Something went wrong. Please try again.");
    return true;
  });
});

test("non-2xx with an empty body falls back to the default", async () => {
  stubFetch(() => new Response(null, { status: 500 }));
  await assert.rejects(api.journey("abc"), (e: InstanceType<typeof ApiError>) => e.status === 500 && /try again/.test(e.message));
});

test("network failure becomes status 0 with a 'can't reach' message", async () => {
  stubFetch(() => { throw new TypeError("Failed to fetch"); });
  await assert.rejects(api.companies(), (e: InstanceType<typeof ApiError>) => {
    assert.ok(e instanceof ApiError);
    assert.equal(e.status, 0);
    assert.match(e.message, /Can't reach the interview server/);
    return true;
  });
});

test("voiceSpeak returns the audio as a Blob", async () => {
  stubFetch(() => new Response(new Uint8Array([1, 2, 3]), { status: 200, headers: { "Content-Type": "audio/mpeg" } }));
  const blob = await api.voiceSpeak("abc", "Hello");
  assert.ok(blob instanceof Blob);
  assert.equal(blob.size, 3);
});

test("voiceSpeak errors surface the server detail", async () => {
  stubFetch(() => json({ detail: "Voice is not set up." }, 503));
  await assert.rejects(api.voiceSpeak("abc", "Hello"), (e: InstanceType<typeof ApiError>) => e.status === 503 && e.message === "Voice is not set up.");
});

test("session ids with special characters are URL-encoded in the path", { todo: "BUG: api.ts:83-90 interpolates sessionId into the path without encodeURIComponent; an id with '/' or '?' would hit the wrong route (ids are server UUIDs today, so low risk)" }, async () => {
  const calls = stubFetch(() => json({}));
  await api.report("a/b?c");
  assert.equal(calls[0].url, "/api/sessions/a%2Fb%3Fc/report");
});

// ---------- accounts and history ----------

test("every call sends the sign-in cookie (same-origin credentials)", async () => {
  const calls = stubFetch(() => json({ user: null }));
  await api.me();
  await api.companies();
  for (const c of calls) assert.equal(c.init.credentials, "same-origin");
});

test("login and signup POST JSON credentials", async () => {
  const calls = stubFetch(() => json({ user: { id: "u1", email: "a@b.co" } }, 201));
  const r = await api.signup({ email: "a@b.co", password: "longenough" });
  await api.login({ email: "a@b.co", password: "longenough" });
  assert.equal(r.user.email, "a@b.co");
  assert.equal(calls[0].url, "/api/auth/signup");
  assert.equal(calls[1].url, "/api/auth/login");
  assert.deepEqual(calls[1].init.headers, { "Content-Type": "application/json" });
  assert.deepEqual(JSON.parse(calls[1].init.body as string), { email: "a@b.co", password: "longenough" });
});

test("logout handles 204 No Content", async () => {
  const calls = stubFetch(() => new Response(null, { status: 204 }));
  assert.equal(await api.logout(), undefined);
  assert.equal(calls[0].init.method, "POST");
});

test("login errors surface the server detail (401, 429)", async () => {
  stubFetch(() => json({ detail: "Email or password is wrong." }, 401));
  await assert.rejects(api.login({ email: "a@b.co", password: "x" }), (e: InstanceType<typeof ApiError>) => e.status === 401 && e.message === "Email or password is wrong.");
});

test("putProfile sends PUT with the profile wrapped, CGPA included", async () => {
  const calls = stubFetch((_u, init) => json(JSON.parse(init.body as string)));
  const r = await api.putProfile({ kind: "student", cgpa: "8.4", cgpaScale: 10 });
  assert.equal(calls[0].url, "/api/me/profile");
  assert.equal(calls[0].init.method, "PUT");
  assert.deepEqual(calls[0].init.headers, { "Content-Type": "application/json" });
  assert.deepEqual(r, { profile: { kind: "student", cgpa: "8.4", cgpaScale: 10 } });
});

test("history list and saved interview paths (id encoded)", async () => {
  const calls = stubFetch(() => json({ interviews: [] }));
  await api.interviews();
  await api.interview("a/b");
  assert.equal(calls[0].url, "/api/me/interviews");
  assert.equal(calls[1].url, "/api/me/interviews/a%2Fb");
  assert.equal(calls[1].init.headers, undefined);
});
