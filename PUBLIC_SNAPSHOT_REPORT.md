# Public snapshot: implementation report (2026-12-14)

**Public URLs**
- Interactive dashboard (needs JavaScript): <https://mlacelleconstruction-png.github.io/crypto-intelligence-terminal/>
- JavaScript-free review pages, all 11 sections: <https://mlacelleconstruction-png.github.io/crypto-intelligence-terminal/review/index.html>
- Raw data (JSON), for example: <https://mlacelleconstruction-png.github.io/crypto-intelligence-terminal/snapshot/health.json>
- Source code: <https://github.com/mlacelleconstruction-png/crypto-intelligence-terminal>

**Latest successful data sync:** 2026-12-14 03:06 UTC. It is shown in the dashboard header, in every
review page's banner and as `snapshot_taken` in `snapshot/health.json`.

## 1. Why external readers saw "API offline, no dataset, no events"
- The dashboard is a single-page app that loads every number with JavaScript after the page opens.
- The HTML file itself only holds the **empty pre-load state**: "API offline", "no dataset", "No
  historical backtest yet", "No events yet".
- Readers that do not run JavaScript (ChatGPT's page fetcher, search crawlers) see only that state.
  In a browser the same URL showed the real data.
- Reproduced on 2026-12-14 by fetching the page without JavaScript: exactly the reported text.

## 2. Was the snapshot export working?
**Yes.**
- `frontend/scripts/export_snapshot.py` saved every API response the 11 tabs request: 94 JSON
  files, 7.9 MB.
- Every file was served by GitHub Pages with HTTP 200.
- It uses GET requests only, replaces local file paths with `<local>`, and refuses to finish if any
  path remains.
- One false lead: there is no `paper.json`. The Paper tab's request is saved as
  `paper_decisions_150.json`, which is correct.

## 3–5. What was changed
| Change | Files | Effect |
|---|---|---|
| JavaScript-free review pages | `frontend/scripts/build_review.py` (new) | One plain-HTML page per dashboard tab plus an index, generated only from the snapshot JSON. No new statistics: values are copied, and the only derived numbers are counts of rows that are in the snapshot (e.g. rejection reasons). |
| Notice for non-JavaScript readers | `frontend/app/layout.tsx` | A `<noscript>` block, in the snapshot build only. It says the panels need JavaScript and links the review pages and raw data. Invisible to normal browsers; the local dashboard is unchanged. |
| Snapshot labels | `app/page.tsx`, `components/ui.tsx`, `Overview.tsx`, `NetworkView.tsx`, `PaperView.tsx`, `Scanner.tsx` | Snapshot build only, same layout and styles. The sidebar says "static snapshot", not "online". "Live public data" chips read "frozen at snapshot time" (amber). The Radar and Paper timing lines say they refer to snapshot time. Loading placeholders say "loading snapshot…" instead of "no dataset" / "No events yet". |
| Isolated build | `frontend/scripts/build_snapshot.py` (new) | Builds the site in a temporary copy of the frontend, then exports data, builds review pages and scans for private data. Refuses to publish if the scan finds anything. |

### What each review page contains (all from the snapshot)
| Section | Contents |
|---|---|
| Overview | backend status, latest run headline, simulated portfolio, active strategy, scanner status, engine list |
| Memory | dataset, per asset the latest MEMORY query, class, p_up, expected return, thresholds, 15 nearest neighbours |
| Radar | live scan frozen at snapshot time: prices, spreads, measured round-trip costs, depth, funding, basis, activity, expected edge, tradeable list; historical scanner |
| Intelligence | engine implementation status and data flow, decision tally and 40 decisions of the latest run, the 200 latest system events |
| Backtest | all 12 stored runs with headline metrics; per run: data window, fingerprint, leakage audit, costs, per-split metrics |
| Strategy Lab | built-in and saved strategies, default settings |
| Research | studies 002, 003, 004 and 007: hypotheses, selection, validation, top configurations, best-on-validation (labelled biased); links to every study protocol and results file |
| Evolve | gates, cycles, verdicts, per-run analyses |
| Agents | rule-based agent findings; AI-written drafts in full, labelled as suggestions |
| Paper | loop state, equity, cash, trades (none), calibrator, tally of the latest 150 decisions (all `edge_below_costs`), 60 decisions, 24 h liquidity, study 005 collection progress |
| Risk | GUARDIAN limits, sizing, leverage disabled, live trading not implemented |

## A problem found and fixed on the way
- **What happened:** `next build` writes production files into `frontend/.next` even when the snapshot
  output goes to `.next-snapshot`. That folder belongs to the running local dashboard (`next dev`).
  The 03:01 UTC build broke it: every chunk returned 404, and it showed "API offline".
- **Confirmed** by a controlled rebuild, which created `BUILD_ID` and `export-marker.json` in `.next`.
- **Fixed:** the dev server was restarted with a fresh cache and now shows "online" with data.
  The new `build_snapshot.py` builds in a temporary copy, and was verified to leave `frontend/.next`
  untouched.
- The API (port 8000), the paper loop and all studies were not affected.

## 6. Sync timestamp
`snapshot_taken` comes from the export run, in UTC. It appears in the dashboard header badge, the
review banner ("latest successful sync") and `snapshot/health.json`.

## 7. Automatic synchronisation: options (option A implemented 2026-12-14, see the end of this report)
| Option | How | Security | Cost | Verdict |
|---|---|---|---|---|
| **A. Scheduled task on this PC** | Every 1–6 h: `build_snapshot.py`, then push to `gh-pages` | Nothing new is exposed: the API stays on 127.0.0.1, and export is GET-only and gated by the privacy scan. Needs a GitHub token on the PC: a fine-grained token limited to this repository's contents, stored in Windows Credential Manager. | Free | **Recommended** |
| B. GitHub Actions pulls from the backend | A cloud job calls the API | The backend would have to be reachable from the internet, exposing control endpoints | Free | Rejected |
| C. Data-only commits | Push only `snapshot/` and `review/` when the code is unchanged | Same as A | Free | A refinement of A |

**Notes for option A:**
- Each snapshot is about 8 MB. Publish each one as a single fresh commit on `gh-pages` (replacing
  history), so the branch doesn't grow without limit.
- It only runs while the PC is on and awake, like the paper loop.
- If a scan or build fails, the task should publish nothing and log the error. The previous snapshot
  stays online, with its timestamp.

## 8. Would a continuously hosted backend help?
**Benefits:**
- Paper trading and the study data collection (005/006 order books, the forward ranges of 013 and
  014) would no longer depend on this PC being awake and plugged in. A 61-minute gap on
  2026-12-11 came from battery sleep (`CLAUDE.md`).
- The public view could be refreshed more often.

**Costs and risks:**
- A small virtual server costs money every month. Nothing is purchased without your approval.
- The API has control endpoints (paper start/stop, emergency stop, saving limits). On a server they
  must stay private: bound to localhost or behind authentication, never public. The public view
  should stay a static snapshot.
- The JSONL recordings are the source of truth for studies 005/006, so moving collection mid-study
  risks gaps or a changed collector. Any move should wait until those windows close
  (≥ 2026-12-25) and be recorded in `PROGRESS.md`.
- Binance's public API is not available from some regions; the server's region would need checking
  before any purchase.

**Recommendation:** not now. Automate the snapshot (option A) first. Consider a hosted backend after
studies 005/006 close, as a separate proposal with costs, region and a security plan.

## 9. Historical vs real-time
- Every public page is a **historical snapshot**: the interactive header badge, the review banner
  ("HISTORICAL SNAPSHOT, not real-time") and the frozen-at-snapshot labels on formerly live panels.
- Data kinds keep their labels: HISTORICAL (backtests), PAPER (simulated fills on live public
  data), LIVE PUBLIC (frozen in the snapshot), SYNTHETIC.
- Nothing on the public site is real-time.

## Safety checks
- **Controls stay off:** non-GET requests are refused in snapshot mode. The review pages have no forms
  or controls.
- **Privacy scan:** no e-mail address, local user path or credential in the published data or pages.
  The only match is the public GitHub username in source-code links.
- **Untouched:** trading logic, GUARDIAN, the paper loop, studies and configuration.
- **No fabricated data:** every value comes from the backend's own API at the sync time.

## Follow-up 2026-12-14: the main URL itself now carries the data
**Production check:** every file was exported, committed, deployed and served (all pages, all 25
JS/CSS assets and all snapshot JSON return 200; base path `/crypto-intelligence-terminal` is correct).
In a browser the dashboard loaded the data. The remaining problems were:
1. **Root cause:** the main page's HTML was pre-rendered before any data loaded. A reader that does not
   run JavaScript (ChatGPT's fetcher) saw "0 events", "no run yet" and "loading snapshot", and missed
   the notice inside `<noscript>`.
2. **Caching:** GitHub Pages lets browsers cache files for 10 minutes. After a new deploy, a returning
   visitor's browser reused the previous `health.json`, so the badge fell back to the older time.

**Corrections:**
- `build_snapshot.py` exports once, then pre-renders each section from that export (`CIT_SEED_DIR`,
  `lib/seedServer.ts`). The HTML holds the real values, and the same JSON is published next to it.
- One pre-rendered URL per section: `/`, `/memory/`, `/scanner/` (Radar), `/network/` (Intelligence),
  `/backtest/`, `/lab/`, `/research/`, `/evolve/`, `/agents/`, `/paper/`, `/risk/`. Same components and
  layout; only the section shown first differs.
- `useApi` and `useEvents` start from the seeded values (`lib/seed.tsx`). The local dashboard has no
  seed and behaves as before.
- Snapshot JSON is fetched with `cache: "no-cache"`: the browser revalidates, and unchanged files come
  back as 304.
- The privacy scan now also covers every pre-rendered page and payload.

**Verified on production (gh-pages `ab004be`, snapshot 2026-12-14 13:55 UTC):**
- Raw HTML of all 11 URLs contains the snapshot time and real values, with no empty-state text.
- An independent fetch from outside this PC, without JavaScript, saw the same figures.
- In a browser: every request goes to github.io only (none to localhost), there are no console
  errors, the timestamp stays current even with an older cached copy, and switching sections works.

## Automatic sync (option A, set up 2026-12-14)
`backend/cit/pages_sync.py`, run by the Windows scheduled task "CIT public snapshot sync":
- **When:** every 3 hours, only on mains power (it does not start on battery and stops if the PC
  switches to battery). It runs only while the PC is on and awake.
- **What:** checks the local API answers, then builds the snapshot with `build_snapshot.py` into
  `state/pages/site` and publishes it to `gh-pages` as one fresh commit (no history). The previous
  publish's `_next/static` files are carried into that commit: browsers may keep the old HTML for
  10 minutes and it asks for its own build's script files (content-hashed names, so they never clash).
- **Publishes nothing** (and logs why) if: no token is stored, the API is down, the build or privacy
  scan fails, a core file is missing, or the snapshot has under 90% of the data files of the last one
  published. The previous snapshot then stays online with its own timestamp.
- **Token:** a fine-grained GitHub token limited to this repository (Contents: read and write),
  stored in Windows Credential Manager by `set-token` and checked with GitHub before it is stored
  and before each push. Classic tokens are refused. It reaches git only through a credential helper
  (never on a command line, in a file or in the log); git's other helpers are switched off for the push.
- **Commands** (from `backend/`): `python -m cit.pages_sync status | run | run --dry-run | set-token |
  forget-token | install | uninstall`. Log: `state/pages/sync.log`.

Manual alternative: `python frontend/scripts/build_snapshot.py <output folder>`, then publish the
folder's contents to `gh-pages`, keeping `.nojekyll` and the existing `_next/static` files.

### Follow-up 2026-12-15: hydration error and cached-page script errors
- **React error #418:** the event feed formatted times with the build PC's locale and time zone, so the
  pre-rendered HTML ("9:30:14 a.m.") differed from what a visitor's browser rendered ("9:30:14 AM", or
  another hour elsewhere). React recovered by re-rendering, but the console showed the error. In
  snapshot builds, times are now UTC (`14:30:14Z`), numbers use a fixed locale (`en-US`), and the
  Intelligence graph no longer compares event times with the viewer's clock. The local dashboard is unchanged.
- **ChunkLoadError after a publish:** the manual publish replaced every file, so a browser holding the
  previous HTML asked for script files that were gone (404). Earlier builds' script files were restored
  on gh-pages, and the sync now keeps them (see above).
- Deployed as gh-pages `dbdb469` and `9e96f46` (snapshot 2026-12-15 02:52 UTC). All 11 section pages load
  in a browser with no console errors.

## Limitations
- The snapshot changes only when refreshed (every 3 hours while the PC is on, plugged in and the token is stored).
- Review pages show the newest rows of long lists: 150 paper decisions, 200 events, 40 decisions of
  the latest run. The full JSON holds what the API returned.
- The dashboard's Research tab covers studies 002–007. Later studies are linked as protocol and
  results files.
