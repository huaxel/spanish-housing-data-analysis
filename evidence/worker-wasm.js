// Testable fetch-handler factory for the deploy entry (worker.js).
// WASM routing is bound to the exact release paths in the generated map
// (.evidence/wasm-paths.generated.mjs): a known hashed path proxies the
// pinned npm CDN bytes for its kind (dist/duckdb-<kind>.wasm); an
// unknown/stale duckdb-*.wasm name under the immutable asset directory is a
// non-cacheable 404 — never the SPA fallback (which can return HTML), never
// upstream, never cached.
const WASM_PATH_RE = /^\/_app\/immutable\/assets\/duckdb-[^/]+\.wasm$/;
const IMMUTABLE_PREFIX = "/_app/immutable/";
// Digest-namespaced cache origin: the key is built from the pathname and
// the verified digest only, so caller-supplied query strings cannot select
// legacy path-only cache entries.
const CACHE_ORIGIN = "https://wasm-cache.internal";

// Stream enforcing the exact expected byte count from the generated asset
// metadata: a truncated or over-long upstream body errors the stream instead
// of being silently passed through. This keeps the 33–38 MiB blobs streaming
// (no arrayBuffer() buffering on the 128 MB isolate).
function fixedLengthStream(body, expected) {
  let seen = 0;
  return body.pipeThrough(
    new TransformStream({
      transform(chunk, controller) {
        seen += chunk.byteLength;
        if (seen > expected) {
          throw new Error(`wasm reply exceeds expected ${expected} bytes`);
        }
        controller.enqueue(chunk);
      },
      flush() {
        if (seen !== expected) {
          throw new Error(`truncated wasm reply: ${seen} of ${expected} bytes`);
        }
      },
    })
  );
}

// A non-null upstream Content-Length is only comparable to the expected
// byte count when the body was not compressed (no Content-Encoding or
// identity): a compressed header describes wire bytes, and the decoded
// stream is validated by fixedLengthStream instead.
function advertisedLengthMismatch(upstream, expected) {
  const encoding = upstream.headers.get("content-encoding");
  if (encoding && encoding !== "identity") return false;
  const length = upstream.headers.get("content-length");
  return length !== null && Number(length) !== expected;
}

const WASM_HEADERS = {
  "content-type": "application/wasm",
  "cache-control": "public, max-age=31536000, immutable",
};

function isHtml(res) {
  return (res.headers.get("content-type") ?? "").toLowerCase().startsWith("text/html");
}

function error502(message) {
  // Pre-stream upstream errors are never cached.
  return new Response(message, {
    status: 502,
    headers: { "cache-control": "no-store" },
  });
}

export function createFetchHandler({ wasmPaths, cdn, cache, fetchImpl, assetsFetch }) {
  return async function fetch(req, env, ctx) {
    // Resolve the Cache API inside the handler invocation, not at module
    // startup: caches.default is only defined in the Workers runtime.
    const cacheStore = typeof cache === "function" ? cache() : cache;
    const url = new URL(req.url);
    if (WASM_PATH_RE.test(url.pathname)) {
      const entry = wasmPaths[url.pathname];
      if (!entry) {
        return new Response("unknown wasm path", {
          status: 404,
          headers: { "cache-control": "no-store" },
        });
      }
      if (req.method !== "GET" && req.method !== "HEAD") {
        return new Response("method not allowed", {
          status: 405,
          headers: { "cache-control": "no-store", allow: "GET, HEAD" },
        });
      }
      const cacheKey = new Request(`${CACHE_ORIGIN}/${entry.sha256}${url.pathname}`);
      const cached = await cacheStore.match(cacheKey);
      if (req.method === "HEAD") {
        // A real HEAD has no body but carries the full Content-Length. A
        // warm HEAD reuses the cached GET's headers with a null body; HEAD
        // never populates the cache.
        if (cached) {
          return new Response(null, { status: 200, headers: cached.headers });
        }
        let upstream;
        try {
          upstream = await fetchImpl(`${cdn}/duckdb-${entry.kind}.wasm`, {
            method: "HEAD",
            headers: { "accept-encoding": "identity" },
          });
        } catch {
          return error502("wasm CDN unreachable");
        }
        if (upstream.status !== 200 || upstream.headers.get("content-range")) {
          return error502("wasm missing from CDN");
        }
        const expected = Number(entry.bytes);
        if (advertisedLengthMismatch(upstream, expected)) {
          return error502("wasm CDN length mismatch");
        }
        // The generated metadata is authoritative: never echo an upstream
        // length that conflicts with it.
        const headers = { ...WASM_HEADERS, "content-length": String(expected) };
        return new Response(null, { status: 200, headers });
      }
      if (cached) return cached;
      let upstream;
      try {
        upstream = await fetchImpl(`${cdn}/duckdb-${entry.kind}.wasm`, {
          method: "GET",
          headers: { "accept-encoding": "identity" },
        });
      } catch {
        return error502("wasm CDN unreachable");
      }
      // Only a complete, un ranged 200 may be served or cached; a real 206
      // with an internally consistent length is still rejected.
      if (upstream.status !== 200 || upstream.headers.get("content-range")) {
        return error502("wasm missing from CDN");
      }
      const expected = Number(entry.bytes);
      if (upstream.body === null) {
        return error502("wasm CDN returned no body");
      }
      if (advertisedLengthMismatch(upstream, expected)) {
        return error502("wasm CDN length mismatch");
      }
      const headers = { ...WASM_HEADERS, "content-length": String(expected) };
      const res = new Response(fixedLengthStream(upstream.body, expected), {
        status: 200,
        headers,
      });
      ctx.waitUntil(cacheStore.put(cacheKey, res.clone()));
      return res;
    }
    // Content-hashed build files never change bytes under the same name. No
    // build file here is HTML: an HTML reply is the SPA fallback standing in
    // for a missing file, so it is a 404, and a cached one is ignored.
    if (url.pathname.startsWith(IMMUTABLE_PREFIX)) {
      // Without validators, a browser holding the fallback HTML gets a full
      // reply to check rather than a 304 confirming its copy.
      const assetReq = new Request(req);
      assetReq.headers.delete("if-none-match");
      assetReq.headers.delete("if-modified-since");
      const cached = await cacheStore.match(assetReq);
      if (cached && !isHtml(cached)) return cached;
      const res = await assetsFetch(assetReq, env);
      if (res.ok && isHtml(res)) {
        return new Response("unknown asset path", {
          status: 404,
          headers: { "cache-control": "no-store" },
        });
      }
      if (res.ok) {
        const fixed = new Response(res.body, {
          status: res.status,
          headers: {
            ...Object.fromEntries(res.headers),
            "cache-control": "public, max-age=31536000, immutable",
          },
        });
        ctx.waitUntil(cacheStore.put(assetReq, fixed.clone()));
        return fixed;
      }
      return res;
    }
    return assetsFetch(req, env);
  };
}
