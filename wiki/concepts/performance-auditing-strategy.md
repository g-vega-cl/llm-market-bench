---
tags: [web, performance, devops, netlify, lighthouse]
category: concept
---

# Performance Auditing Strategy

Establish a high-fidelity, low-friction, cloud-native performance auditing pipeline to protect the application's user experience without dragging down developer velocity.

## Context & Vision

Web performance is a critical factor for trading dashboards and high-interactivity applications. Historically, developers audited performance via local headless browser passes (e.g. Husky pre-commit hooks), which introduced severe velocity bottlenecks and flaky false-positives due to local CPU and network resource variance.

To build a scalable engineering workflow, we offload heavy synthetic auditing to our hosting provider's cloud edge (**Netlify Deploy Previews**) while keeping local developer loops fast and lightweight.

---

## Comparison Matrix: Performance Auditing Strategies

| Strategy | Run Location | Velocity Impact (Developer Flow) | Score Accuracy & Flake Risk | Best Used For |
| :--- | :--- | :--- | :--- | :--- |
| **Pre-Commit Hook** | Local Machine | **High Drag** (+15–45s per commit unless highly optimized) | **Poor** (Extreme variance based on local background CPU tasking) | Small, fast static landing pages; catching layout shifts instantly before pushes. |
| **Netlify Build Plugin** | Staged Build Container | **Moderate Drag** (Fails build on compile phase) | **Incompatible with SSR** (Cannot audit serverless/dynamic routes since serverless functions aren't running yet) | Purely static generated sites with no serverless functions. |
| **Post-Deployment CI/CD** | Production Edge CDN | **Zero Drag** (Runs asynchronously in GitHub Actions after deployment succeeds) | **Excellent** (Audits real live serverless endpoints; highly deterministic) | SSR/serverless frameworks (TanStack Start, Next.js); full production-parity audits. |

---

## Unified Blueprint: Layered Quality Gates

Our pipeline layers validation checks contextually so they do not obstruct developer velocity:

```mermaid
graph TD
    subgraph Local Dev Loop
        A[Developer Commits Code] --> B[Fast Pre-Commit Hook]
        B -->|Checks: Ruff, Biome, Vitest| C[Push to GitHub]
    end

    subgraph GitHub CI/CD Gate
        C --> D[GitHub Actions PR Run]
        D -->|Validates: Types, Engine Tests, Web Tests| E[Netlify Auto-Builds Staging Preview]
    end

    subgraph Post-Deployment Edge Audits
        E --> F[Netlify Staging URL Ready]
        F --> G[GitHub Action Triggered on deployment_status]
        G --> H[Lighthouse CI Audits All 12 Public Routes]
        H -->|Scores >= 90| I[PR Status Turns Green - Safe to Merge]
        H -->|Scores < 90| J[PR Status Turns Red - Block Merge]
    end
    
    style B fill:#e6f4ea,stroke:#137333,stroke-width:2px
    style D fill:#e8f0fe,stroke:#1a73e8,stroke-width:2px
    style H fill:#fef7e0,stroke:#e37400,stroke-width:2px
    style I fill:#ceead6,stroke:#137333,stroke-width:2px
    style J fill:#fce8e6,stroke:#c5221f,stroke-width:2px
```

---

## Technical Implementation

### Post-Deployment Lighthouse CI Workflow

The pipeline utilizes `@lhci/cli` in `.github/workflows/lighthouse.yml`. It runs automatically on successful Netlify deployments and can also be triggered manually via `workflow_dispatch` against any live URL. Threshold budgets are managed dynamically inside `lighthouserc.json`.

#### lighthouserc.json Configuration:
```json
{
  "ci": {
    "collect": {
      "numberOfRuns": 1,
      "settings": {
        "chromeFlags": "--no-sandbox --headless --disable-gpu"
      }
    },
    "assert": {
      "assertions": {
        "categories:performance": ["error", { "minScore": 0.9 }],
        "categories:accessibility": ["error", { "minScore": 0.9 }],
        "categories:best-practices": ["error", { "minScore": 0.9 }],
        "categories:seo": ["error", { "minScore": 0.9 }]
      }
    }
  }
}
```

### Key Mechanisms:
- **Deployment Status Trigger**: The workflow listens to the `deployment_status` event and launches as soon as Netlify marks a deploy state as `success`.
- **Manual Dispatch Trigger**: The workflow also exposes a `workflow_dispatch` trigger with a required `target_url` input (default `https://www.benchify.dev`), so an operator can audit any live URL on demand without waiting for a deployment. The job's `if` guard admits either `github.event_name == 'workflow_dispatch'` or a successful `deployment_status`, and the audited URL resolves as `inputs.target_url || github.event.deployment_status.target_url || 'https://www.benchify.dev'`.
- **Comprehensive Public Audits**: We audit all 12 public routes dynamically against the live deployment target URL:
  - `/` (Root homepage)
  - `/how-it-works` (How it works timeline)
  - `/portfolios` (Trading portfolios dashboard)
  - `/audits` (System status verification logs)
  - `/autoresearch` (Auto-research arena)
  - `/cause-and-effect` (Consensus cause-and-effect charts)
  - `/concepts` (D3 concept relationship map)
  - `/market-overview` (Market sentiment and trends)
  - `/memories` (Consensus memory flow timeline)
  - `/reasoning` (LLM reasoning log explorer)
  - `/login` (User login page)
  - `/signup` (User signup page)
- **Score Assertion Gate**: The pipeline automatically asserts budgets of `0.90` (90%) for Performance, Accessibility, Best Practices, and SEO across all audited pages, blocking merges on budget violations.

---

## Technical Mitigations & Best Practices

To safeguard performance and achieve Good Core Web Vitals at the 75th percentile (`LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` per [[concepts/core-web-vitals]] and `https://web.dev/articles/vitals`), all frontend and backend database implementations must adhere to the following optimized engineering guidelines:

### 1. Eliminating SSR Hydration Mismatches (React Error #418)

Hydration failures occur when the initial HTML rendered on the server differs from the DOM generated by the client during initial hydration. This causes React to throw out the SSR markup, triggering a costly full-page layout reflow and rendering delay.

Date and time operations are the most common and volatile source of hydration errors in Server-Side Rendered (SSR) applications. To resolve these, we adhere strictly to the **5 Core Client/Server Time Best Practices**:

#### Rule 1: The "Zero-Date" Frontend Architecture (Primary Standard)
Completely excise all temporal logic, time zone offsets, and date calculations from frontend components.
Instead, perform all date formatting, status calculations (e.g., checking if the market is open or sentiment is stale), and time formatting **on the server inside the data loaders or server functions**. Pass these down in the JSON payload as simple, static, pre-computed strings and booleans (e.g., `formattedTime: "10:45 AM ET"` or `todayDateString: "Saturday, May 30, 2026"`). Frontend components must render these properties directly without executing any Date parses or timezone-dependent logic, making the view layer 100% immune to time-related hydration errors.

#### Rule 2: Never Instantiate "now" in the Render Phase
Never call `new Date()`, `Date.now()`, or dynamic relative time calculations within React components during the render phase. Because there is a natural time delta between the moment the server compiles the HTML and the moment the client hydrates the DOM, evaluating "now" dynamically on both sides guarantees a values mismatch. A difference of even a single millisecond or second in conditional rendering paths will trigger React Error #418. 

#### Rule 3: Explicitly Normalize ICU Whitespace Characters
Different Javascript environments implement ICU standards differently when formatting dates and times with `.toLocaleTimeString()` or `.toLocaleDateString()` under the `en-US` locale:
*   **Node.js (Server)**: Formats times using a standard space character (`U+0020`, char code `32`) before `AM`/`PM` (e.g., `10:45 AM`).
*   **Modern Browser (Client)**: Formats times using a **Narrow Non-Breaking Space** (`U+202F`, char code `8239`) before `AM`/`PM` (e.g., `10:45 AM`).
To prevent this hidden whitespace mismatch from triggering instant text node hydration failures, formatters must explicitly normalize all whitespace characters using our utility: `str.replace(/\s+/g, ' ')`. Any component rendering dates/times dynamically on the client side must wrap the output in `normalizeWhitespace` (imported from `~/utils/date`) to scrub narrow non-breaking spaces and ensure absolute server-client consistency.

#### Rule 4: Enforce Explicit Timezones for Formatter Output
If a component requires formatting a date/time on the client side, never rely on the local system timezone. Always lock the formatting function to a strict, hardcoded timezone (e.g., `America/New_York` for all market feeds):
```typescript
date.toLocaleDateString('en-US', {
    timeZone: 'America/New_York',
    month: 'short',
    day: 'numeric'
})
```
*Note:* Lock timezones carefully. Parsing timezone-naive date strings (like `"2026-06-15T00:00:00"`) will still shift the calendar day if the server parses in UTC and the client in a local zone. The only absolute mitigation is pre-formatting on the server (Rule 1).

#### Rule 5: Symmetric Server-Client Reference Times & Avoid Client-Only Mount Gates
*   **Symmetric Reference Times (Fallback)**: If a component absolutely requires a runtime Date object for local calculations, capture a static `serverTime` inside the server's API payload. Fall back to this server-provided timestamp rather than calling `new Date()` to guarantee both the server HTML and hydrated client DOM evaluate the exact same reference moment.
*   **Avoid Client-Only Mounting Gates (`useEffect` / `mounted` states)**: Do not use `useEffect` mount gates (rendering empty/loading layouts on the server and only showing content after mounting) to solve timezone mismatches. Doing so causes visible layout shifts (CLS), delays page interactivity, and introduces unnecessary code complexity. Adhere instead to the "Zero-Date" Frontend Architecture.

### 2. Slashing Initial Server Response Times (TTFB)
Initial server response times depend directly on the database queries executed during the loading stage.
*   **Database-Driven Pre-calculation Over Dynamic Computations (Core Architectural Principle)**: When building dynamic, high-volume features (such as rolling 30-day statistical standard deviations, price returns, and volatility regime flags), avoid performing heavy mathematical queries or dynamic loops inside request-handling serverless functions or edge loaders. Instead, **pre-calculate metrics asynchronously** in the background ingestion/update loops (e.g., in scheduled workflows executing `update_prices.py`) and persist them to caching columns in the database (e.g., `today_pct_change`, `stdev_pct`, and `regime_flag` in `market_data_cache`). Decoupling chronological calculations from the hot rendering path simplifies loader operations into high-speed cached selects, dropping TTFB to `<5ms`.
*   **Rolling Lookback Filters**: When querying massive chronological data tables (such as `price_history` for rolling calculations), always enforce a strict lookback date range filter at the database layer (e.g., `.gte('fetched_at', lookbackDate.toISOString())` restricted to the last 45 days). Never fetch the entire historical database table only to filter rows in memory.
*   **Consolidated Single-Query Fetching to Avoid Edge Latency**: Spawning multiple parallel database requests (e.g., 23 separate queries) inside serverless edge functions saturates connection pools and drives up TTFB. Instead, consolidate these fetches into a single network query using `.in('ticker', TICKERS_LIST)` with an explicit `.limit(5000)` constraint to prevent PostgREST's default 1000-row limit truncation. The final grouping, calendar alignment, and 30-day capping are performed extremely quickly in-memory via helper functions (`buildHistoryGroup`), reducing database round-trips to 1 and slashing TTFB by 700ms+.
*   **Recursive DB RPC for Graph Traversal**: When resolving hierarchical relations (like parent/descendant memory trees), avoid executing sequential pagination loops (N+1 database roundtrips) in serverless functions. Instead, define recursive Postgres Common Table Expression (CTE) RPC functions (e.g., `get_memory_chain`) to retrieve the exact relevant subset in a single database call, dropping load times from seconds to <5ms.
*   **Excising Unused High-Volume Queries**: Avoid loading high-volume or heavy tables (such as raw `llm_reasoning_logs` conversation trees containing massive text columns) in primary landing page queries if they are only rendered on secondary pages. Removing unused table loads cuts database scan times by hundreds of milliseconds and completely eliminates high-volume network overhead.

### 3. Progressive Hydration & Code Splitting (LCP & TTI Optimization)
Heavy visualization libraries (like `d3` or `recharts`) and long component trees can inflate the initial JS bundle, blocking the main thread and severely degrading Time To Interactive (TTI).
*   **Suspense Boundaries**: Wrap secondary dashboard modules (e.g. historical timelines, deep analytics panels, or below-the-fold charts) in `React.lazy()` imports and `<Suspense>` boundaries.
*   **Priority Rendering**: The initial SSR payload should contain the fully-rendered critical Hero section (for instant First Contentful Paint) while the heavier components stream in progressively. This ensures the app becomes instantly responsive even on slow connections.

### 4. Eliminating Render-Blocking Resources
*   **Asynchronous Font Loading**: External stylesheets (like Google Fonts) should never be loaded synchronously in the `<head>` using a standard `rel="stylesheet"`. Instead, use the `media="print" onLoad="this.media='all'"` pattern with a `<noscript>` fallback. This allows the browser to download the assets without blocking the critical rendering path, significantly improving First Contentful Paint (FCP).
*   **Third-Party Script Optimization**: Third-party analytics and tracking SDKs (e.g., PostHog) can drastically inflate the initial JavaScript bundle with unused feature modules (such as `surveys.js`). Always configure SDK providers (like `<PostHogProvider>`) to explicitly disable unused features (e.g., `disable_surveys: true`). This prevents the browser from downloading and parsing wasted bytes, protecting the main thread and improving Time To Interactive (TTI).
*   **Deferred Third-Party SDK Initialization**: When integrating heavy third-party providers (like analytics SDKs), NEVER use immediate synchronous client-side initialization (e.g., `posthog.init()` at the top level of the file outside of React). 
    *   *The False Assumption:* We initially implemented immediate initialization outside of the React tree (`if (typeof window !== 'undefined') posthog.init(...)`) because we wanted to guarantee 100% reliable capture of the initial pageview before React hydration finished, and we wanted to avoid double-mounting the router children. We assumed this would be faster and protect FCP since it avoided injecting dynamic script tags during SSR.
    *   *Why We Got It Wrong:* By calling `posthog.init()` synchronously at the top level of the root routing file, we defeated the modern bundler's (Vite/Rollup) code-splitting capabilities. The bundler was forced to statically include the massive `posthog-js` library directly into the critical entry chunk (`main.js`). This bloated the initial payload and destroyed Lighthouse scores due to massive "unused JavaScript" penalties, severely blocking the main thread.
    *   *The Fix:* Always use the deferred, declarative component wrapper provided by the library (e.g., `<PostHogProvider apiKey=... />`). This pattern is explicitly designed to lazy-load the heavy SDK dynamically out of the critical rendering path. It preserves blazing fast main thread performance while still handling page view queuing correctly in the background.

### 5. Layout, SSR Fetch Limiting & Seamless Background Hydration (Data Fetching Philosophy)
When designing dashboards with high-volume event feeds (newsletters, trades, reasoning logs), we strictly prioritize out-of-the-box native behaviors over over-engineered client code to keep the UI snappy and maintainable.
*   **Things we DO NOT like**: 
    *   **Manual "Load More" Buttons**: They introduce user friction, disrupt the reading flow, and require unnecessary local state management.
    *   **Intersection Observers**: Building custom scrolling listeners adds bundle weight, visual layout complexity, and is generally over-engineered.
    *   **Aggregating Total Counts**: Displaying total counts requires fetching unbounded arrays or running expensive `COUNT(*)` aggregations, which blocks the database. 
*   **Things we DO like**:
    *   **Layout Adjustments to Minimize Data**: Evolve the UI design to omit data that isn't strictly necessary. By removing feed "total counts" from the layout, we completely eliminate the need to fetch the entire dataset.
    *   **Strict SSR Fetch Limiting**: For Server-Side Rendering (SSR), always apply an aggressive query constraint (e.g., `.limit(5)`). This guarantees that the SSR loader executes in milliseconds and injects a tiny, lightning-fast HTML payload, eliminating TTFB bottlenecks.
    *   **Seamless Background Hydration (Out-of-the-box Lazy Loading)**: Rather than writing custom observers, leverage native TanStack Query behaviors. By passing the small SSR payload (limit 5) as `initialData` alongside `initialDataUpdatedAt: 0`, the page renders instantly. TanStack Query flags the initial data as stale on mount and executes a silent background refetch using the client `fetchFn` (e.g., `tradesLimit: 200` for full daily executions, `limit: 50` for general feeds). The rest of the data hydrates seamlessly behind the scenes without user interaction, layout shifts, or complex client logic.

---

## Developer Guide

### Manual Whole-Site Audits (Unlighthouse)
To check performance, Core Web Vitals, accessibility, and SEO across the entire sitemap locally without waiting for CI/CD deployments:

```bash
# Run a quick, zero-install audit against a production or preview URL
npx -y @unlighthouse/cli --site https://www.benchify.dev \
  --urls /,/how-it-works,/portfolios,/audits,/autoresearch,/autoresearch-backtest,/cause-and-effect,/concepts,/market-overview,/memories,/reasoning,/leaderboard,/daily-predictions,/daily-predictions-backtest,/generated-newsletters,/companies,/recipes,/renko,/barometer-audit,/earnings-audit,/retired-agents,/lab,/today,/ai-predictions,/login,/signup \
  --reporter json
```
Passing explicit `--urls` scopes the audit to the 26 core application routes and prevents the link crawler from expanding dynamic query permutations (such as `/chat?q=...`).

### Core Web Vitals & Accessibility Guardrails
- **Semantic Main Landmark**: `apps/web/src/routes/__root.tsx` wraps page outlets in `<main id="main-content">` so every route satisfies `[landmark-one-main]`.
- **High-Contrast Solid Accent Fill**: solid Cheddar Gold surfaces (`bg-accent`) pair with `text-voxel-trough` (`#101713`) rather than white, achieving an 11.2:1 AAA contrast ratio. `apps/web/src/test/contrast-audit.test.tsx` enforces this site-wide: it fails the build on any unbacked `text-voxel-trough` / `text-accent-ink`, any dark `-500`..`-950` text shade, any legacy light background (`bg-white`, `bg-zinc-50/100/200`, …), any undefined shadcn/typo token, any duplicate stripped-`dark:` color class, and any `bg-*`/`text-*` override passed to `Button` or `Badge` via `className` (see [[entities/design-system]]).
- **Zero Layout Shift (CLS)**:
  - `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx` renders a fixed-height `Skeleton` block while the first standings payload resolves, so the table and chart do not shove each other on first paint (the `py-48` placeholder left with the deleted `PortfoliosPage`).
  - `apps/web/src/routes/memories/chain/$memoryId.tsx` loads the full event chain directly inside the SSR route loader, avoiding client-side timeline expansion shifts.
- **Bundle Splitting & Main-Thread Budgeting**:
  - `apps/web/vite.config.ts` isolates D3 modules into an asynchronous `vendor-d3` chunk via `build.rollupOptions.output.manualChunks`, keeping visualization weight out of the root entry bundle.
  - `apps/web/src/routes/cause-and-effect/index.tsx` caps initial loader queries to 20 entries without unconditional mount refetches, eliminating main-thread blocking time.

### Mitigating Failures & Regression Debugging
If a deploy check fails because of a score drop:
1. Open the failed check logs on Netlify or the markdown table posted in the GitHub PR comments.
2. Locate which route failed (e.g. `/portfolios`) and which category dropped.
3. Boot your local dev environment (`pnpm dev:web`) and run Chrome DevTools Lighthouse or PageSpeed Insights on your preview server.
4. Check for common regression culprits:
   - Accidental large image imports without sizing constraints.
   - Dynamic imports / code splitting failures (overly large chunk sizes).
   - Missing Alt attributes or aria-labels (accessibility drops).
   - Core Web Vitals issues such as Cumulative Layout Shifts (`CLS`) or Largest Contentful Paint (`LCP`) regressions.

### TDD Zero-Load Regression Testing
To guarantee that high-volume tables (e.g., raw reasoning conversation logs) are never fetched on performance-critical pages (like the homepage loader) and prevent performance regressions during future refactors, write a module-level mock unit test that asserts:
1.  The specific heavy table is **never queried** by the Supabase client (e.g., spy on the client `.from` call and assert `not.toHaveBeenCalledWith('heavy_table')`).
2.  The returned payload does **not contain** the heavy data keys.

Example test block (as implemented in `fetch-today-data.test.ts`):
```typescript
describe('fetchTodayData zero-load TDD checks', () => {
    it('does not load reasoning logs and does not return them', async () => {
        const fromSpy = vi.fn().mockImplementation(() => ({
            select: vi.fn().mockReturnThis(),
            limit: vi.fn().mockImplementation(() => Promise.resolve({ data: [] })),
            // ...
        }));
        mockSupabaseClient = { from: fromSpy };
        const result = await fetchTodayData();
        expect(fromSpy).not.toHaveBeenCalledWith('llm_reasoning_logs');
        expect(result).not.toHaveProperty('logs');
    });
});
```

### TDD Hydration Regression Testing
To guarantee that pages render symmetrically between server-side generation (SSR) and client-side hydration without needing heavy E2E tests, write unit tests leveraging our unified hydration test helper:

1. **Test Helper**: `apps/web/src/test/hydration-test-helper.tsx` (`assertHydrationSymmetry`) simulates the edge SSR step via `ReactDOMServer.renderToString()` and client-side hydration via `hydrateRoot()` in JSDOM. It registers a global event listener to intercept React 19's asynchronous scheduler mismatch exceptions, returning a list of caught errors.
2. **Regression Suite**: Add test cases to `apps/web/src/test/hydration.test.tsx` wrapping your components inside necessary providers (e.g. `QueryClientProvider`).
3. **Execution**: Runs automatically as part of the `pnpm test` script triggered by Husky before every local git commit.

Example hydration check block:
```typescript
import { assertHydrationSymmetry } from '~/test/hydration-test-helper';
import { MarketStatusHero } from './MarketStatusHero';

describe('MarketStatusHero Hydration Check', () => {
    it('hydrates flawlessly with symmetric data', () => {
        const errors = assertHydrationSymmetry(<MarketStatusHero data={mockData} />);
        expect(errors).toEqual([]);
    });
});
```

#### ICU Space Simulation Testing
To guarantee date formatters do not leak unnormalized narrow non-breaking spaces, our test runner runs in JSDOM where both SSR and hydration normally execute under Node.js's same standard whitespace formatting environment.
To address this testing blindspot, `apps/web/src/test/hydration.test.tsx` implements an **ICU Space Simulation Test**. It spies on `ReactDOMServer.renderToString` and `Date.prototype.toLocaleDateString` to dynamically replace all standard spaces with browser-specific narrow non-breaking spaces (`\u202f`) during client hydration, asserting that components like `FutureCatalysts` hydrate flawlessly under browser-like whitespace deltas.


### Bypassing in Emergencies

If a deployment is absolutely critical and blocked by a minor score variance or an external API delay, you can disable the build plugin checks temporarily by modifying `netlify.toml` directly or setting a custom Netlify environment variable, though this should be avoided to preserve main-branch stability.

## Related

- [[concepts/core-web-vitals]]
- [[entities/web-app]]
- [[sources/web-deployment-source]]
- [[concepts/rendering-strategies]]
- [[entities/design-system]]
- [[entities/self-hosted-web-deployment]] — the self-hosted Docker stack whose `/health` and asset caching the manual audit exercises
