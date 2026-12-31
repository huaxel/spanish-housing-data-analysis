// Offline behavior tests for the WASM exact-path routing. Stubbed
// fetch/cache/ASSETS/ctx only — no network, no Evidence build, no npm.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createFetchHandler } from "../worker-wasm.js";

const EH_PATH = "/_app/immutable/assets/duckdb-eh.9ubY-jlA.wasm";
const MVP_PATH = "/_app/immutable/assets/duckdb-mvp.BP0pRkMH.wasm";
const EH_SHA = "a".repeat(64);
const MVP_SHA = "b".repeat(64);
const EH_BYTES = new TextEncoder().encode("eh-wasm-bytes").byteLength;
const MVP_BYTES = new TextEncoder().encode("mvp-wasm-bytes!").byteLength;
const CDN = "https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.32.0/dist";

const WASM_PATHS = {
  [EH_PATH]: { kind: "eh", sha256: EH_SHA, bytes: String(EH_BYTES) },
  [MVP_PATH]: { kind: "mvp", sha256: MVP_SHA, bytes: String(MVP_BYTES) },
};

function makeStubs({ upstreamBodies = {}, upstreamOk = true, upstreamThrows = false, assetsOk = true } = {}) {
  const cacheStore = new Map();
  const matchCalls = [];
  const cache = {
    match: async (key) => {
      matchCalls.push(key.url ?? key);
      return cacheStore.get(key.url ?? key) ?? null;
    },
    put: async (key, res) => {
      cacheStore.set(key.url ?? key, res);
    },
  };
  const fetchCalls = [];
  // Independent canonical bytes per CDN URL, matching the declared lengths
  // in WASM_PATHS (EH_BYTES / MVP_BYTES).
  const canonicalBodies = {
    [`${CDN}/duckdb-eh.wasm`]: new TextEncoder().encode("eh-wasm-bytes"),
    [`${CDN}/duckdb-mvp.wasm`]: new TextEncoder().encode("mvp-wasm-bytes!"),
  };
  const fetchImpl = async (url, init = {}) => {
    fetchCalls.push({ url, method: init.method ?? "GET" });
    if (upstreamThrows) throw new Error("socket hangup");
    if (!upstreamOk) return new Response("nope", { status: 503 });
    const method = init.method ?? "GET";
    const body = upstreamBodies[url] ?? canonicalBodies[url];
    if (method === "HEAD") {
      // A real HEAD response: no body, but the full canonical Content-Length.
      return new Response(null, {
        status: 200,
        headers: { "content-length": String((body ?? new Uint8Array()).byteLength) },
      });
    }
    return new Response(body, { status: 200, headers: { "content-length": String(body.byteLength) } });
  };
  const assetsCalls = [];
  const assetsFetch = async (req) => {
    assetsCalls.push(req.url);
    return new Response(assetsOk ? "asset" : "missing", { status: assetsOk ? 200 : 404 });
  };
  const waited = [];
  const ctx = { waitUntil: (p) => waited.push(p) };
  const handler = createFetchHandler({ wasmPaths: WASM_PATHS, cdn: CDN, cache, fetchImpl, assetsFetch });
  return { handler, cache, cacheStore, matchCalls, fetchCalls, fetchImpl, assetsCalls, ctx, waited };
}

function req(path, method = "GET", query = "") {
  return new Request(`https://site.example${path}${query}`, { method });
}

test("known path cache miss fetches the exact pinned CDN URL and caches under the digest namespace", async () => {
  const s = makeStubs();
  const res = await s.handler(req(EH_PATH), {}, s.ctx);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("content-type"), "application/wasm");
  assert.equal(res.headers.get("cache-control"), "public, max-age=31536000, immutable");
  assert.equal(res.headers.get("content-length"), String(EH_BYTES));
  assert.deepEqual(s.fetchCalls, [{ url: `${CDN}/duckdb-eh.wasm`, method: "GET" }]);
  await Promise.all(s.waited);
  const keys = [...s.cacheStore.keys()];
  assert.equal(keys.length, 1);
  assert.match(keys[0], new RegExp(`^https://wasm-cache\\.internal/${EH_SHA}${EH_PATH.replace(/[/.]/g, "\\$&")}$`));
});

test("GET response carries the actual upstream bytes, streamed", async () => {
  const body = new TextEncoder().encode("x".repeat(EH_BYTES));
  const s = makeStubs({ upstreamBodies: { [`${CDN}/duckdb-eh.wasm`]: body } });
  const res = await s.handler(req(EH_PATH), {}, s.ctx);
  assert.ok(res.body instanceof ReadableStream, "body stays a stream (no full buffering)");
  const received = new Uint8Array(await res.arrayBuffer());
  assert.deepEqual(received, body);
});

test("known path cache hit serves from cache without upstream", async () => {
  const s = makeStubs();
  await s.handler(req(EH_PATH), {}, s.ctx);
  await Promise.all(s.waited);
  const res = await s.handler(req(EH_PATH), {}, s.ctx);
  assert.equal(res.status, 200);
  assert.equal(s.fetchCalls.length, 1);
});

test("query string cannot select or poison a cache entry", async () => {
  const s = makeStubs();
  await s.handler(req(EH_PATH, "GET", "?v=legacy"), {}, s.ctx);
  await Promise.all(s.waited);
  const res = await s.handler(req(EH_PATH, "GET", "?v=other"), {}, s.ctx);
  assert.equal(res.status, 200);
  assert.equal(s.fetchCalls.length, 1, "same digest-namespaced key regardless of query");
});

test("seeded legacy path-only cache entry on an unknown path is never served (cache.match spy)", async () => {
  const s = makeStubs();
  const stale = "/_app/immutable/assets/duckdb-eh.OLD0LD000.wasm";
  // Legacy entry keyed by the raw request URL, as the old worker wrote it.
  s.cacheStore.set(`https://site.example${stale}`, new Response("legacy-bytes", { status: 200 }));
  const res = await s.handler(req(stale), {}, s.ctx);
  assert.equal(res.status, 404);
  assert.equal(res.headers.get("cache-control"), "no-store");
  assert.equal(s.fetchCalls.length, 0);
  assert.equal(s.assetsCalls.length, 0, "must not fall through to ASSETS/SPA");
  assert.ok(
    s.matchCalls.every((k) => !String(k).includes(stale)),
    "unknown wasm path must not even consult the legacy key"
  );
});

test("obsolete hash of the same kind: 404 no-store, no cache, no upstream, no SPA passthrough", async () => {
  const s = makeStubs();
  const stale = "/_app/immutable/assets/duckdb-eh.OLD0LD000.wasm";
  const res = await s.handler(req(stale), {}, s.ctx);
  assert.equal(res.status, 404);
  assert.equal(res.headers.get("cache-control"), "no-store");
  assert.equal(s.fetchCalls.length, 0);
  assert.equal(s.assetsCalls.length, 0, "must not fall through to ASSETS/SPA");
  assert.equal(s.cacheStore.size, 0);
});

test("unknown kind under the wasm directory is also 404 no-store", async () => {
  const s = makeStubs();
  const res = await s.handler(req("/_app/immutable/assets/duckdb-xyz.abc.wasm"), {}, s.ctx);
  assert.equal(res.status, 404);
  assert.equal(s.fetchCalls.length, 0);
  assert.equal(s.assetsCalls.length, 0);
});

test("unsupported method on a known path is 405 without cache writes or upstream", async () => {
  const s = makeStubs();
  const res = await s.handler(req(MVP_PATH, "POST"), {}, s.ctx);
  assert.equal(res.status, 405);
  assert.equal(res.headers.get("cache-control"), "no-store");
  assert.equal(s.fetchCalls.length, 0);
  assert.equal(s.cacheStore.size, 0);
});

test("cold HEAD: upstream HEAD (no body, full Content-Length) yields a bodyless 200, never cached", async () => {
  const s = makeStubs();
  const head = await s.handler(req(EH_PATH, "HEAD"), {}, s.ctx);
  assert.equal(head.status, 200);
  assert.equal(head.headers.get("content-type"), "application/wasm");
  assert.equal(head.headers.get("content-length"), String(EH_BYTES), "nonzero length, no body");
  assert.equal(await head.text(), "");
  assert.equal(s.cacheStore.size, 0, "HEAD is never cached");
  assert.deepEqual(s.fetchCalls, [{ url: `${CDN}/duckdb-eh.wasm`, method: "HEAD" }]);
  const get = await s.handler(req(EH_PATH), {}, s.ctx);
  assert.equal(get.status, 200);
  assert.equal(s.fetchCalls.length, 2, "GET after HEAD is a real upstream fetch");
});

test("warm HEAD: cached GET is returned bodyless with its headers, no upstream call", async () => {
  const s = makeStubs();
  await s.handler(req(EH_PATH), {}, s.ctx);
  await Promise.all(s.waited);
  assert.equal(s.cacheStore.size, 1);
  const head = await s.handler(req(EH_PATH, "HEAD"), {}, s.ctx);
  assert.equal(head.status, 200);
  assert.equal(head.headers.get("content-length"), String(EH_BYTES));
  assert.equal(await head.text(), "", "HEAD response must not carry the GET body");
  assert.equal(s.fetchCalls.length, 1, "warm HEAD served from cache headers, no upstream");
});

test("upstream failure is 502 no-store and never cached", async () => {
  const s = makeStubs({ upstreamOk: false });
  const res = await s.handler(req(EH_PATH), {}, s.ctx);
  assert.equal(res.status, 502);
  assert.equal(res.headers.get("cache-control"), "no-store");
  assert.equal(s.cacheStore.size, 0);
  const again = await s.handler(req(EH_PATH), {}, s.ctx);
  assert.equal(again.status, 502);
  assert.equal(s.fetchCalls.length, 2, "no negative caching");
});

test("upstream exception is an uncached 502 no-store", async () => {
  const s = makeStubs({ upstreamThrows: true });
  const res = await s.handler(req(EH_PATH), {}, s.ctx);
  assert.equal(res.status, 502);
  assert.equal(res.headers.get("cache-control"), "no-store");
  assert.equal(s.cacheStore.size, 0);
  const head = await s.handler(req(EH_PATH, "HEAD"), {}, s.ctx);
  assert.equal(head.status, 502);
  assert.equal(s.cacheStore.size, 0);
});

test("real 206 with internally consistent length is rejected, not served as a cached 200", async () => {
  const s = makeStubs();
  const realFetch = s.fetchImpl;
  const handler = createFetchHandler({
    wasmPaths: WASM_PATHS,
    cdn: CDN,
    cache: s.cache,
    assetsFetch: async () => new Response("asset"),
    fetchImpl: async (url, init) => {
      await realFetch(url, init);
      const partial = new TextEncoder().encode("part");
      return new Response(partial, {
        status: 206,
        headers: {
          "content-length": String(partial.byteLength),
          "content-range": `bytes 0-${partial.byteLength - 1}/${EH_BYTES}`,
        },
      });
    },
  });
  const res = await handler(req(EH_PATH), {}, s.ctx);
  assert.equal(res.status, 502);
  assert.equal(res.headers.get("cache-control"), "no-store");
  assert.equal(s.cacheStore.size, 0, "a 206 is never cached as a 200");
});

test("truncated upstream stream errors instead of serving short bytes and is never cached", async () => {
  const s = makeStubs();
  const realFetch = s.fetchImpl;
  // Acceptable headers (no Content-Length to pre-reject) followed by a
  // genuinely short body. The stub put consumes its clone like a real cache
  // would and stores only if consumption succeeds.
  const stored = new Map();
  const consumingCache = {
    match: async (key) => stored.get(key.url ?? key) ?? null,
    put: async (key, res) => {
      await res.clone().arrayBuffer();
      stored.set(key.url ?? key, res);
    },
  };
  const handler = createFetchHandler({
    wasmPaths: WASM_PATHS,
    cdn: CDN,
    cache: consumingCache,
    assetsFetch: async () => new Response("asset"),
    fetchImpl: async (url, init) => {
      await realFetch(url, init);
      const short = new ReadableStream({
        start(c) {
          c.enqueue(new TextEncoder().encode("tiny"));
          c.close();
        },
      });
      return new Response(short, { status: 200 });
    },
  });
  const res = await handler(req(EH_PATH), {}, s.ctx);
  assert.equal(res.status, 200, "headers are sent before the body is known complete");
  await assert.rejects(res.arrayBuffer(), /truncated wasm reply/);
  await assert.rejects(Promise.all(s.waited), /truncated wasm reply/);
  assert.equal(stored.size, 0, "a truncated body must not be stored in the cache");
});

test("non-WASM immutable path keeps existing ASSETS passthrough and caching", async () => {
  const s = makeStubs();
  const path = "/_app/immutable/chunks/abc.js";
  const res = await s.handler(req(path), {}, s.ctx);
  assert.equal(res.status, 200);
  assert.deepEqual(s.assetsCalls, [`https://site.example${path}`]);
  await Promise.all(s.waited);
  const res2 = await s.handler(req(path), {}, s.ctx);
  assert.equal(res2.headers.get("cache-control"), "public, max-age=31536000, immutable");
  assert.equal(s.assetsCalls.length, 1, "second hit served from cache");
});

// not_found_handling = "single-page-application" answers a missing file with
// index.html and status 200, or 304 when the validator matches index.html.
function spaStubs() {
  const s = makeStubs();
  const state = { present: false };
  const assetsFetch = async (request) => {
    if (state.present) {
      return new Response("export {}", { headers: { "content-type": "text/javascript" } });
    }
    if (request.headers.get("if-none-match") === '"index"') return new Response(null, { status: 304 });
    return new Response("<html>", {
      headers: { "content-type": "text/html; charset=utf-8", etag: '"index"' },
    });
  };
  const handler = createFetchHandler({
    wasmPaths: WASM_PATHS, cdn: CDN, cache: s.cache, fetchImpl: s.fetchImpl, assetsFetch,
  });
  return { ...s, handler, state };
}

test("missing immutable asset: SPA HTML becomes an uncached 404, then the real file is served", async () => {
  const s = spaStubs();
  const path = "/_app/immutable/chunks/missing.js";
  const res = await s.handler(req(path), {}, s.ctx);
  assert.equal(res.status, 404);
  assert.equal(res.headers.get("cache-control"), "no-store");
  await Promise.all(s.waited);
  assert.equal(s.cacheStore.size, 0);

  s.state.present = true;
  const later = await s.handler(req(path), {}, s.ctx);
  assert.equal(later.status, 200);
  assert.equal(await later.text(), "export {}");
});

test("HTML already cached under an immutable path is ignored and replaced", async () => {
  const s = spaStubs();
  const path = "/_app/immutable/chunks/poisoned.js";
  const key = `https://site.example${path}`;
  s.cacheStore.set(key, new Response("<html>", { headers: { "content-type": "text/html" } }));
  assert.equal((await s.handler(req(path), {}, s.ctx)).status, 404);

  s.state.present = true;
  const res = await s.handler(req(path), {}, s.ctx);
  assert.equal(await res.text(), "export {}");
  await Promise.all(s.waited);
  assert.equal(s.cacheStore.get(key).headers.get("content-type"), "text/javascript");
});

test("a browser holding the SPA HTML cannot revalidate it under an immutable path", async () => {
  const s = spaStubs();
  const stale = new Request("https://site.example/_app/immutable/chunks/held.js", {
    headers: { "if-none-match": '"index"' },
  });
  assert.equal((await s.handler(stale, {}, s.ctx)).status, 404);
});

test("ordinary route passes through to ASSETS untouched", async () => {
  const s = makeStubs();
  const res = await s.handler(req("/reportaje/"), {}, s.ctx);
  assert.equal(res.status, 200);
  assert.deepEqual(s.assetsCalls, ["https://site.example/reportaje/"]);
});

test("cold HEAD with wrong declared Content-Length is a 502 no-store, never cached", async () => {
  const s = makeStubs();
  const realFetch = s.fetchImpl;
  const handler = createFetchHandler({
    wasmPaths: WASM_PATHS,
    cdn: CDN,
    cache: s.cache,
    assetsFetch: s.assetsFetch,
    fetchImpl: async (url, init) => {
      const res = await realFetch(url, init);
      if ((init.method ?? "GET") === "HEAD") {
        return new Response(null, { status: 200, headers: { "content-length": String(EH_BYTES - 1) } });
      }
      return res;
    },
  });
  const res = await handler(req(EH_PATH, "HEAD"), {}, s.ctx);
  assert.equal(res.status, 502);
  assert.equal(res.headers.get("cache-control"), "no-store");
  assert.equal(s.cacheStore.size, 0);
});

test("GET with wrong declared Content-Length is a 502 no-store, never cached", async () => {
  const s = makeStubs();
  const realFetch = s.fetchImpl;
  const handler = createFetchHandler({
    wasmPaths: WASM_PATHS,
    cdn: CDN,
    cache: s.cache,
    assetsFetch: s.assetsFetch,
    fetchImpl: async (url, init) => {
      const res = await realFetch(url, init);
      return new Response(res.body, {
        status: 200,
        headers: { "content-length": String(EH_BYTES + 100) },
      });
    },
  });
  const res = await handler(req(EH_PATH), {}, s.ctx);
  assert.equal(res.status, 502);
  assert.equal(res.headers.get("cache-control"), "no-store");
  await Promise.allSettled(s.waited);
  assert.equal(s.cacheStore.size, 0);
});

test("GET with null upstream body is a 502 no-store, never cached", async () => {
  const s = makeStubs();
  const realFetch = s.fetchImpl;
  const handler = createFetchHandler({
    wasmPaths: WASM_PATHS,
    cdn: CDN,
    cache: s.cache,
    assetsFetch: s.assetsFetch,
    fetchImpl: async (url, init) => {
      await realFetch(url, init);
      return new Response(null, { status: 200, headers: { "content-length": String(EH_BYTES) } });
    },
  });
  const res = await handler(req(EH_PATH), {}, s.ctx);
  assert.equal(res.status, 502);
  assert.equal(res.headers.get("cache-control"), "no-store");
  await Promise.allSettled(s.waited);
  assert.equal(s.cacheStore.size, 0);
});
