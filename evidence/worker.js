// Deploy entry (wrangler.toml main). Serves the DuckDB WASM blobs (>25 MiB
// Workers asset limit) from the jsDelivr npm CDN, bound to the exact hashed
// request paths of the release being packaged: the generated, git-ignored
// map in .evidence/wasm-paths.generated.mjs (scripts/wasm_release.py)
// records each path's kind and SHA-256, and `make wasm-verify` enforces
// CDN == build byte identity before every deploy. An unknown or stale
// duckdb-*.wasm name gets a non-cacheable 404 — never current bytes under
// the wrong name, never the SPA fallback. Everything else falls through to
// Static Assets. (An R2-bucket variant was tried first and abandoned:
// jurisdictional shadowing made uploads invisible to bindings and public
// URLs alike.)
import { WASM_CDN, WASM_PATHS } from "./.evidence/wasm-paths.generated.mjs";
import { createFetchHandler } from "./worker-wasm.js";

const handler = createFetchHandler({
  wasmPaths: WASM_PATHS,
  cdn: WASM_CDN,
  // Resolved inside each handler invocation (see worker-wasm.js): caches is
  // only defined in the Workers runtime, not at module startup.
  cache: () => caches.default,
  fetchImpl: (url, init) => fetch(url, init),
  assetsFetch: (req, env) => env.ASSETS.fetch(req),
});

export default {
  fetch: (req, env, ctx) => handler(req, env, ctx),
};
