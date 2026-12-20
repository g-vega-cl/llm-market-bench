# Server-fn Transport Debugging (TanStack Start)

## When to use

A user reports a raw runtime error from a flow that calls a `createServerFn` ("Cannot read properties of undefined (reading 'status')", "… (reading 'cadence')", "… (reading 'length')") and you cannot reproduce it locally — typically because the click needs a signed-in session you do not have. This file is the localisation procedure: bound the fault by sweeping property reads, confirm what is actually deployed, then probe the function endpoint directly and read the envelope.

Do not start by rewriting the component. The message names a property, and a property read has exactly one call site chain.

## Step 1 — Sweep the property read, do not guess

```sh
grep -rn "\.status" apps/web/src packages --include=*.ts --include=*.tsx \
  | grep -v "\.test\." \
  | grep -v "status ===\|status !==\|status:"
```

Filtering out `===` / `!==` / `status:` keeps *reads* and drops comparisons, declarations and test fixtures, which is what makes a 100+ hit sweep readable. Rank what is left by what the clicked action actually executes:

- an unguarded read on a server-fn return (`result.status` where `result = await someFn()`) is the site;
- `x?.status` and `reply?.status` on state are not;
- a read inside a TanStack Query option callback (`refetchInterval: (q) => q.state.data?.job.status`) crashes during the observer tick, not in render — the guard must be `?.job?.status`.

Confirm the shape of the sweep in the feature the user named only: on a route with one server-fn call there is usually a single unguarded candidate, which settles it without a repro.

## Step 2 — A raw `TypeError` printed in the page is `err.message`, not an error boundary

When a page renders `Cannot read properties of undefined (reading 'status')` as text (a `role="alert"` paragraph, a red line above the form), the throw came from inside a `try` in the handler that set the error string. That means:

- there is no stack to chase in render, and no crash boundary;
- everything after the throwing line in that `try` did **not** run (analytics, local-draft save, state transitions);
- the fix belongs at that boundary — normalise the value, then set a message a human can act on, and keep the state machine consistent (`isBusy` cleared in `finally`, `reply` left `null`).

A blank page or `DefaultCatchBoundary` is a *different* class (rule 17) — do not treat the two the same.

## Step 3 — Bound the search to the commit that last touched the flow

```sh
cd /home/cv/Documents/Code/llm-market-bench
git log --oneline -15 -- apps/web/src/features/<feature> apps/web/src/routes/<route>.tsx
git show <sha> -- apps/web/src/routes/<route>.tsx apps/web/src/features/<feature>/<hook>.ts
```

A flow that was split or extracted in the last commit is the first suspect: the diff shows which reads the split added (a new loader payload, a new hook, a new shared state machine) and which tests were added alongside — a missing test on the extracted hook is the usual hole.

## Step 4 — Decide "broken for everyone" vs "needs a session"

Run the dev server and SSR-probe the route anonymously:

```sh
cd apps/web && pnpm dev > $SCRATCH/dev.log 2>&1   # serves on 3005, ignore PORT
curl -s -o $SCRATCH/route.html -w 'http=%{http_code} bytes=%{size_download}\n' http://localhost:3005/<route>
```

- `200` with a plausible body ⇒ the route renders for guests, so the failure lives on the authenticated call, not in render. Say so plainly instead of "works on my machine".
- A route whose loader reads `context.user` returns the guest payload here, so this probe cannot clear an authed-only path — it only rules out SSR.
- `apps/web/.env` holds the Supabase / archive-DB keys (`SUPABASE_AUTH_*`, `ARCHIVE_DB_*`); the repo-root `.env` does not, so run the server from `apps/web`.
- Stop it by port: `PID=$(lsof -ti :3005 | head -1); [ -n "$PID" ] && kill "$PID"`.

If no session is available, stop trying to reproduce and go to step 5 — the endpoint answers without one.

## Step 5 — Find the live code and the function id in the deployed chunk

```sh
curl -s -o $SCRATCH/prod.html https://www.benchify.dev/<route>
grep -o '/assets/[A-Za-z0-9_.-]*\.js' $SCRATCH/prod.html | sort -u
curl -s -o $SCRATCH/prod-index.js https://www.benchify.dev/assets/<chunk>.js
grep -o '.\{700\}<a string unique to the handler>' $SCRATCH/prod-index.js | head -1
```

A distinctive string — an analytics event name, a thrown message, a UI label — printed with a wide window gives you the minified equivalent of the source line, which proves production is running HEAD before you reason about behaviour. The client stub is visible in that window:

```js
<fnVar> = Ae({method:"POST"}).handler(De("<sha256>"))
function De(e){ const t = "/_serverFn/"+e; ... }
```

So the wire endpoint is `POST https://<host>/_serverFn/<sha256>`, and `.validator(...)` is absent from the client bundle (it is a server-side detail only). The id is build-derived: a dev server's id differs from the deployed one, so always lift the id from the chunk you are probing.

## Step 6 — Probe the endpoint with curl

```sh
curl -s -i -X POST 'https://www.benchify.dev/_serverFn/<sha256>' \
  -H 'content-type: application/json' \
  -H 'x-tsr-serverFn: true' \
  -H 'accept: application/json, application/x-ndjson' \
  -H 'origin: https://www.benchify.dev' \
  --data '{"data":{"messages":[{"role":"user","content":"hi"}]}}'
```

The `origin` header is mandatory: `apps/web/src/start.ts` installs `createCsrfMiddleware({ filter: ({ handlerType }) => handlerType === 'serverFn' })`, so a bare POST answers `403` with `content-type: text/plain` and body `Forbidden`. That 403 is a CSRF/origin rejection — not an auth failure, not a broken function; never report it as either.

A handler throw comes back as HTTP 500 with `x-tss-serialized: true` and a seroval error envelope, e.g.

```json
{"t":25,"i":0,"s":{"message":{"t":1,"s":"…"}},"c":"$TSR/Error"}
```

which the client deserializes and **throws**, so a handler failure always reaches the caller's `catch` with the original message. That is the fact that makes step 1's conclusion safe: if the caller saw `undefined` rather than an `Error`, the serialized value itself was `undefined` — nothing was swallowed.

## Response semantics of the client fetcher

From `node_modules/.pnpm/@tanstack+start-client-core*/node_modules/@tanstack/start-client-core/dist/esm/client-rpc/serverFnFetcher.js` — read it, the behaviour is version-specific:

| Wire response | What the caller gets |
| :--- | :--- |
| `x-tss-serialized` + `application/json` | seroval-deserialized handler value; an `Error` value is **thrown** |
| `x-tss-serialized` + framed content type | frame-decoder path (streams / `RawStream`); ends before the first object ⇒ throws |
| JSON **without** `x-tss-serialized` | the raw `jsonPayload` returned as-is (a `{}` or `{status:…}` body arrives unnormalised) |
| non-JSON, `response.ok` true | the **`Response` object** itself — `result.status` then reads `200`, a silently wrong shape, and the next field access is what throws |
| non-JSON, not ok | `new Error(await response.text())` |
| `x-tss-raw-response: true` | the raw `Response` |

The last-JSON and Response-object rows are why a boundary guard is mandatory: `normalizeReply(value: unknown)` (or the feature's equivalent) must check `typeof` / `Array.isArray` and map anything unrecognised to an explicit error state, rather than letting the first property read decide.

## Pitfalls

- **A `403 Forbidden` from the probe is the CSRF middleware, not the app.** Send `origin` (and `referer`) before concluding the function is unreachable; the same header the browser sends is what makes the probe comparable.
- **The server-fn hash is build-derived.** A dev-server id will 404 or 500 against production and vice versa; grep the deployed chunk for the id you intend to call instead of reusing one from another build.
- **An anonymous `200` does not clear the flow.** Loaders return guest payloads; the failing step may be the only authenticated call on the page. State which half of the flow is proven and which is inferred.
- **`undefined` at the caller means the value was `undefined` on the wire.** Errors are thrown, not returned, by the serialized path — so do not invent a "platform swallowed the error" story without the network entry that shows it.
- **Never present the guarded patch as the fix for an unproven transport cause.** Harden the boundary (it is correct regardless), add the always-visible status so the next occurrence is legible, and name what remains unproven plus the one probe that would settle it (the browser's `POST /_serverFn/…` status code and `x-tss-serialized` header).
