# Web Rollout & SSR Verification Details

Pushing web/package changes queues `docker/archive/watch_web_deploy.sh` via the user timer (about a minute between polls; the docker build and recreate takes several minutes).

- The status file `~/.config/benchify/last-web-deploy` is written as `<sha> failed` at the START of each attempt and flips to `<sha> ok` only after the container reports the matching `APP_COMMIT` — a `failed` line while the journal is still building is not a failed deploy.
- Verify the rollout with `docker inspect market-bench-web-app` (`APP_COMMIT` equal to the pushed SHA, healthy), wait for the `ok` line, then fetch the live page and grep its HTML for the new copy; a matching chunk or `APP_COMMIT` alone does not prove the feature rendered.
- Prove counts from the SSR HTML, not just a copy substring: fetch with `requests` and a browser User-Agent (Cloudflare answers urllib's default 403), count the table rows inside the section's `id`, count the category labels in that slice, and assert removed rows/names are absent.
- Scope a removed-heading check to the `<h1>` elements (`re.findall`), not a raw `count`: the old heading survives in `<title>`/og meta.
- The watcher's journal unit is `benchify-web-deploy.service`.
- React SSR splits text nodes with `<!-- -->` comments (`…cohort: <!-- -->6<!-- --> books`), so a raw-HTML grep for the visible sentence misses — strip tags inside a slice bounded by the next section's `id` (or allow `(?:<!-- -->)?`); never slice by a fixed character count.
- After the primary, the watcher also rebuilds and recreates the MiniPC secondary web containers (`market-bench-web-app-secondary` + its `:3005` proxy), so `<sha> failed` can stand for ~3–4 minutes across two builds — the deploy is done only when the journal shows the second smoke check and the file flips `ok`.
