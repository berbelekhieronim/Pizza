# Handoff

The state of the project for whoever works on it next (a person or a new Claude session). Read this, `CLAUDE.md`
(rules for changing the code) and the top of `CHANGELOG.md` first. **Update this file at the end of every working
session**: the snapshot, anything decided, and the open items.

## Snapshot (2026-11-20, task version 0.20.0, server 0.14.0)

- **Repository:** github.com/berbelekhieronim/Pizza, branch `main`. All smoke-test checks pass locally and in CI.
- **Purpose:** an exploratory study of food choice in autistic, ADHD and AuDHD adults (and comparison groups). People
  build a virtual pizza on a computer; everything they do is recorded and analysed to find patterns that can become
  hypotheses for a larger, confirmatory study.
- **Next milestone:** a pilot with an authentic autistic group, run from the study server as study `pilot-asd` with
  personal invite links (README → *Running a pilot with a specific group*).
- **Where it runs:**
  - **Qualtrics:** `qualtrics/*.js` load `pizza-builder.js` from jsDelivr, pinned to commit `2a4ebef` (0.20.0). Re-pin after every
    change to the task.
  - **Study server:** `server/server.py` in a GitHub Codespace (`.devcontainer` starts it). Data is in the SQLite
    database `server/data/study.db` (`server/store.py`). The owner's researcher page is `/admin?key=…` (key in
    `server/data/.admin_key`); each study has its own researcher link, limited to that study.
  - **Cloudflare** (`cloudflare/`, set up by the user per `cloudflare/README.md`): one Worker at
    `https://pizza-study.<subdomain>.workers.dev` with D1 (data) and R2 (reports, downloads). It is deployed by
    `.github/workflows/cloudflare.yml` once the repository has the Cloudflare secrets, and its reports are built by
    `reports.yml` → `tools/cloud_sync.py`. Not deployed yet as of this snapshot: waiting for the user's account,
    token and secrets.
  - **Demo:** `index.html` in the repo. A copy is published as the user's private Claude artifact "Pizza Builder demo";
    republish it after changing `pizza-builder.js` or `preview.js`.

## How the pieces fit

```
participant ──> pizza-builder.js (practice, build, follow-up + About you; desktop only)
                 │  fields pz_*, pzp_*, pzf_* (JSON strings: final pieces, event log, summary, follow-up)
                 ├─> Qualtrics embedded data ──> CSV export ─┐
                 └─> server/server.py ──> server/store.py ──> server/data/study.db (sessions + fields; study, group, source, invite)
                                                             │
analysis/analyse.py  <───────────────────────────────────────┘
   ├─ measures per pizza / topping / piece / removal / event  ──> *.csv (NA, 1/0) + variables.csv + load_pizza.R (R)
   ├─ reports: dashboard, explore (groupings, chance, leads), profiles (clusters), arrangement (symmetry, contact)
   └─ methods.py ──> methods.html (formula of every column + worked examples, checked against the code)
preview.js: the demo's live summary; re-implements face detection, symmetry and the change-of-mind replay
            (the smoke test checks them against analyse.py)
```

## File map

| path | what |
|---|---|
| `pizza-builder.js` | the task. Toppings (`ING`, `TIER`, `DEFAULT_INGREDIENTS`), `Builder` (practice/build), `Followup` (strong feelings, ratings, About you), desktop gate, logging |
| `analysis/analyse.py` | all measures and reports. Entry point `analyse()`; one function per measure family (see the Methods page for which) |
| `analysis/methods.py` | the Methods page: `SECTIONS` (one entry per column) and the worked examples |
| `analysis/nutrition.json`, `tools/build_nutrition.py` | nutrients per 100 g (USDA SR28) and grams per piece; the script rebuilds the JSON from SR28's ABBREV.txt and copies it into `pizza-builder.js` |
| `analysis/r_export.py`, `analysis/load_pizza.R` | data dictionary and R loader |
| `server/server.py`, `server/participate.html`, `server/study.json` | study server (routes, researcher page, exports, access scopes), participant page, study settings (incl. `"studies"`) |
| `cloudflare/src/worker.js`, `store.js`, `admin.js`, `config.js` | the Cloudflare Worker: the same routes as `server/server.py` on D1/R2, plus Turnstile and rate limits |
| `cloudflare/deploy.py`, `cloudflare/wrangler.json`, `cloudflare/migrations/` | deploy (creates D1/R2 the first time), Worker config, D1 schema (= `store.SCHEMA`) |
| `tools/cloud_sync.py` | the reports job for Cloudflare: download sessions → analyse per study → upload to R2 via the Worker |
| `server/admin.html` | the researcher page (study chooser, one view per study with tabs), served by both servers |
| `server/store.py` | the SQLite store: schema, saving, filters/sorting, personal and researcher links, per-study copies, import of the old JSON files |
| `images/real/` | the realistic look's photographs: `<topping><n>.webp` (cut-out pieces), `dough` / `sauce_*` / `cheese_*` (base layers), `board`; counts in `PHOTOS` in `pizza-builder.js` |
| `preview.js`, `index.html` | demo page and its captured-data preview |
| `docs/BUILDER.md` | the builder for researchers: tray, sauces, cheeses, diet of a pizza, what is recorded, version history, adding a topping |
| `qualtrics/*.js` | paste-in code per survey page (practice, build, build-typical, follow-up) |
| `examples/` | simulator and the reports built from simulated data |
| `tests/smoke_test.py` | end-to-end checks (analysis, server, R, JS, face benchmark). `tests/face_benchmark.py` measures face detection |
| `README.md`, `CODEBOOK.md`, `CHANGELOG.md`, `HANDOFF.md`, `CLAUDE.md` | docs for users, data, history, state, contributors |

## Common tasks

```
python3 tests/smoke_test.py                                       # everything; must pass before pushing
python3 examples/simulate.py /tmp/sim 5 60 AB                     # fake participants
python3 analysis/analyse.py /tmp/sim/*.json --out /tmp/out        # all tables, reports, methods page, R files
python3 analysis/methods.py /tmp/methods.html                     # just the Methods page
python3 server/server.py --port 8000 --data /tmp/data --key test  # local study server: /admin?key=test
python3 analysis/analyse.py /tmp/data/study.db --study pilot-asd --out /tmp/out   # analyse the server's database
python3 tests/face_benchmark.py --n 300                           # face detection accuracy
```

After changing `pizza-builder.js`: commit, re-pin `qualtrics/*.js` to that SHA (`sed` the 40-character SHA), commit,
push, check the GitHub Actions run, and republish the demo artifact.

## Decisions and why

- **Reports describe first, test second, and check the number of pieces** (2026-11-18). Many pizza measures follow how
  many pieces are on it; groups that differ in pieces then "differ" in all of them. Every comparison in the Overview,
  the Explore ideas and leads, and the Profiles links is also shown with the pieces taken into account (analysis/insight.py:
  rank residuals on log pieces). Key points come from fixed rules, never a model, so the same data give the same text.
- **Settings tab = overrides in the database, study.json stays the base** (0.18.0). Layers: study.json main → global
  changes → the study's own study.json lines → the study's changes. Kept in `meta` (`settings:*`, `settings:<study>`),
  no migration; the Worker reads them at the start of the requests that need them (`setOverrides`). Only `nutrition`,
  `survey_when`, `followup`, `survey`, `conditions`, `condition_settings` are editable there; everything else is
  study.json. Global changes: owner or the all-studies link only.
- **Blurred nutrition is frozen while blurred** so the bars under the blur do not leak the pizza's energy; showing it is
  one-way (no hide), so `nutri_open_ms` runs from the reveal to the end.
- **The finish-button pulse is a nudge to finish** and could shorten building; it starts only after 6 s of no action,
  is logged (`done_nudges`), and the version (0.18.0) marks the change, so earlier and later data can be compared.
- **Exploratory framing.** Many measures and groupings are screened. Effects are given as Cliff's δ with BH false
  discovery rates. Leads come with n per group at half the observed effect, because pilot effects are inflated.
  Hypotheses H1a–H2c guide which measures exist but are not tested as such.
- **Desktop only** (user's decision). Mobile and touch layouts are frozen: do not work on them. The touch code is still
  there, but untested from 0.8.0 on.
- **Symmetry counts pieces.** The share of pieces with a same-topping partner is compared against chance. This replaced
  a distance ratio that gave misleading numbers (user noticed "symmetric pizzas don't feel symmetric number-wise").
- **Default follow-up = strong feelings.** The user wanted a short, clickable list, with at most five questions
  relevant to ASD, ADHD and AuDHD per ingredient tapped.
- **A personal invite link is the participant id.** Reopening resumes the session, the links spreadsheet shows status,
  and no separate login is needed. Unknown study or invite links are refused, so no unlabelled data comes in.
- **Nutrition from USDA SR28, frozen in the repository.** The study must not depend on a live API. SR28 (2015) is
  public domain and complete for these foods. The USDA hosts were blocked from the build environment, so the table was
  taken from SR28's ABBREV.txt as redistributed in the npm package `fda-nutrient-database` 1.0.2. Weight follows the
  area of a piece (size²); piece weights are estimates, listed in README.
- **Adjustments are judged against the finished pizza's own symmetry.** That is the arrangement the person was working
  towards, and judging every move against one fixed axis makes moves comparable and cheap to test against chance
  (12 random moves of the same length).
- **R-ready output.** Tables use `NA` and 1/0, and `variables.csv` gives every column's type and levels. Descriptions
  come from the Methods page, so there is one source of truth.
- **SQLite is the server's source of truth** (user's decision, for larger data). One file, no database server, safe
  with concurrent saves (WAL, `BEGIN IMMEDIATE`), readable from R. `sessions` keeps a few summary columns for sorting
  and filtering; `fields` keeps everything the task saved, unchanged. Old JSON files are imported once, never written.
- **Access by key, per study.** The owner key sees all; a study key is forced to its study in every route (filters,
  reports, exports, invites) and cannot reach owner-only routes (researcher-link reset). Keys stay in the URL so the
  page works inside the Codespace preview; logs mask them and pages send no referrer.
- **Cloudflare hosting (user's request: "fully workable from Cloudflare and GitHub, one www").** One Worker at one
  address. D1 because it is SQLite: the same schema and downloads as the Codespace server. The analysis is too heavy
  for a Worker (minutes of CPU), so GitHub Actions builds the reports per study and stores them in R2 through
  owner-only Worker routes (`/admin/export`, `/admin/files/...`). Reports therefore follow study scopes, not every
  filter. The Worker starts the job when sessions finish (`PIZZA_GITHUB_TOKEN`, at most every 10 minutes).
- **Bot protection** (user's request): Turnstile on new sessions (not on personal links or resumes), rate limits
  (`ratelimits` in wrangler.json), no indexing. The Python server has no Turnstile; it is for pilots in a Codespace.
- **Hard caps (user: "never get billed").** R2 is capped in the Worker below the free tier (8 GB, 800k writes and
  8M reads a month; `limits()` in worker.js, clamped so settings can only lower them). D1 at 450 MB turns new
  participants away. Workers and D1 must stay on the free plans, which stop at their limits rather than bill.
- **Setup reduced to one token and two secrets.** deploy.py finds the account, registers the workers.dev subdomain
  and creates the Turnstile widget through Cloudflare's API. The user found the manual Turnstile and token steps
  confusing.
- **Nutrition on request (user's request).** A *Show nutrition information* button under the build, and the
  nutrition in the *I'm done* dialog with *Bake it for me* / *I changed my mind*. The user replaced an earlier idea:
  a question after *I'm done*. Every sight is logged with what was shown. The analysis replays the log to the first
  sight and compares that pizza with the final one (`reveal_measures`, `replay_pieces`). The table shrinks the pizza
  rather than scrolling the page (everything in one window).
- **Participant-only view (user's request).** Participants see the task only: no part counter, and no data preview or
  steps in the demo unless *Researcher view* is ticked.
- **One researcher page for both servers** (`server/admin.html`, a small client app; data from `/admin/api/state` and
  `/admin/api/sessions`), so the page is written once. Reports are shown inside it per study scope. Scopes: owner
  (password), all (researcher link for all studies, `study_keys` row `*`), study.
- **Two servers, one behaviour.** `server/server.py` (Codespace, local) and `cloudflare/src/` (Cloudflare) must stay
  in step: same routes, page and schema. The smoke test runs the same kinds of checks against both.
- **Standard library only** (Python 3.10+, base R, no JS dependencies). The repository must run in a fresh Codespace,
  and in CI without installs beyond R.
- **Trans and non-binary participants pooled for tests** (`gender_diverse`, idea 15). Each group alone is small, and
  testing the subgroups too would test the same people again; they are described separately in Explore instead. When
  neurodivergence and gender identity overlap, the reports repeat the neurotype comparison among cisgender participants.
- **Every picture follows the project's look.** The researcher page and a study's reports draw every pizza in the
  study's current look (switching it switches them all); each pizza still records what its participant saw.
- **One crust for every base.** The 20 sauce × cheese bases are layers on one dough photo (sauce, then cheese), not 20
  separate photos, so changing the sauce or cheese never changes the crust or the pizza's size.
- **A session is owned by the browser that started it** (security hardening). `/api/start` / `/api/save` used to trust
  the participant id alone → anyone who knew an id (a Prolific id is externally known) could read that session's
  condition + topping counts, confirm study membership, or overwrite it, with no researcher key. Fix: a stateless
  per-session token `HMAC(admin key, "pzb1:"+pid)` (one HMAC, no DB read → no latency), returned by `/api/start`, kept
  in `sessionStorage` beside the id, required to resume content or save. Unauthed resume looks like a fresh start (no
  membership oracle); unauthed save → 403. **Invite sessions need no token** (the id is a 30⁸ secret), so the
  invite-based pilot is byte-for-byte unchanged. `completion_redirect` dropped from public `/study.json` (owner-only via
  `/api/start`). `worker.js sessionToken` == `server.py Study.token`. Future Prolific/known-id studies get the full
  protection. Not fixed (accepted): the per-IP start limit still allows some id probing; a stronger per-id limit was
  skipped to avoid a KV round-trip per request.
- **One D1 database per project, free plan only** (user: "stay inside the free limits"). Chosen over Durable Objects:
  on the free plan they add 100k requests/day of their own (each Worker → object call is one) and other tooling; D1
  needs no extra requests and has 7-day Time Travel. Limits (checked 2026-11-20): 10 databases, 500 MB each, 5 GB, 50
  queries per request. The main database is the control database and keeps the pilot. `router.js`; README → *One
  database per project*. The Python server is local mode with a frozen scope (user's decision): one database.
- **The look is a setting, not a new task.** The realistic look repeats the drawn toppings' shapes, sizes and random
  draws, so positions and every measure mean the same in both; only the picture differs, and each pizza records it.

## Known limitations and open questions

- **The realistic look uses generated photographs (0.20.0).** The toppings, base layers and board in `images/real/`
  were made with an image model (Canva), cut out locally and checked by eye; the image-model sources and cut-out
  scripts are not in the repository (only the finished WebP files). A new topping needs new photos (the smoke test
  fails without them). Sizes follow the drawn pieces (which are close to real sizes on a 30 cm pizza). Not yet tried
  with participants; compare the looks before pooling them (Explore: Look of the pizza).
- **Neurotype and gender identity overlap in the pilot.** 6 of its 9 neurodivergent participants are trans or
  non-binary and none of the 6 others, so a neurotype difference there is also a gender-identity difference. Explore →
  *Neurotype and gender identity* repeats the comparison among cisgender participants (3 and 6 in the pilot). The main
  study should recruit cisgender neurodivergent and trans or non-binary neurotypical participants to separate the two.
- **Turnstile and lab networks (decision pending).** When the person check cannot run in a browser (blocked, failing),
  the participant still cannot start; and new sessions are limited to 30 requests a minute per address (a lab shares
  one). Options and trade-offs: `docs/BROWSERS.md` → *Open decision*. The page already sends the reason (`nocheck=`).
- **Phones and tablets leave no trace.** The task is desktop only and starts no session on a phone, so people who open
  the link on a phone are not counted anywhere. If the pilot is advertised where people read on phones, consider
  recording these visits (a count, or a session in a stage of its own) to know how many are lost.
- **Live data seen from the reports job only.** The GitHub reports log on 2026-11-10 showed 533 sessions (510 synthetic
  in the test study), 3 finished pizzas in Pizza Pilot 11.2026. Device and trouble fields start with server 0.13.0.
- **Questions before or after the pizza in the pilot.** From task 0.17.0 the pilot asks the metryczka first; its
  earlier sessions answered after building. `survey_when` tells them apart; compare before pooling (answers can prime
  the pizza and the other way round).
- **Tofu and the pilot.** Pizza Pilot 11.2026 had participants before tofu and the vegan mark (task 0.14.0) and has
  them after (0.15.0). Their pizzas are analysed together (tofu NA where not offered; `docs/BUILDER.md`), but the
  stimulus differs: compare or control for `summary.v` (task version) before pooling sauce choice or vegan share.
- **Taller tray.** 21 toppings make a sixth tray row: "I'm done" now ends ~870 px from the top of the page (was ~785),
  so screens under ~900 px tall scroll a little more to reach it (1366×768 laptops already had to).
- **Demo reference.** `preview.js`'s simulated `REF` has no tofu (it was made by an earlier simulator and cannot be
  rebuilt the same way), so the demo's normality score leaves tofu out. The analysis is unaffected.
- **Faces.** Two different eye toppings are found only 51% of the time, and faces with eyebrows or hair 70%. Validate
  `face_detected` against human coding on pilot pizzas before using it.
- **Chance level.** Symmetry chance comes from 12 random layouts per pizza (fixed seed), so it is slightly noisy, and the
  preview uses its own random numbers. Its chance figure can differ a little from the analysis; the match counts and
  axes agree exactly.
- **Speed.** The analysis takes ~0.3 s per pizza, mostly symmetry. 300 participants take ~2 minutes; the server allows
  15.
- **Hosting.** The study server in a Codespace is not production hosting. Data lives in the Codespace until downloaded,
  and Codespaces stop when idle. "About you" collects health-related data (neurotype, diagnoses, eating disorders), so
  storage, retention and hosting must match the ethics approval. Download and delete data regularly.
- **Qualtrics.** Qualtrics has no invites or studies of its own here. To label a Qualtrics pilot, set embedded data
  `study` and `source` in the survey flow; `analyse.py` reads them as columns.
- **Older data.** Logs from before 0.9.0 have no ids for *Start over*. The replay then treats a cleared pizza as a whole,
  which still works.
- **Nutrition.**
  - Piece weights (grams per standard piece) are estimates; weigh real toppings if the nutrition outcomes matter.
  - SR28 values are US foods; for example, US bread is folate-fortified.
  - The panel is shown only during the build, not in the practice or the typical-participant build, unless
    `condition_settings` or `nutrition_panel` apply to those.
- **Resuming restarts the part.** A part is not restored mid-way, so a returning participant's half-built pizza is
  lost. `restarts` flags these sessions; restoring the exact pizza would need the task to rebuild state from its log.
- **Adjustment reasons.** The categories are tested against chance for symmetry only; the others (grouping, spacing,
  ...) are descriptive.
- **Cloudflare free-tier limits** (cloudflare/README.md): roughly 50–150 participants a day. A larger study needs Workers
  Paid ($5/month). The participant page saves about once a second; batching saves less often would cut requests and
  writes.
- **GitHub processes data** in the reports job (public repo, logs show counts only). If ethics does not allow it,
  disable `reports.yml` and run `tools/cloud_sync.py` on an approved computer.
- **Hosting** still matters with the database: `study.db` lives in the Codespace. Download *Database (.sqlite)*
  regularly as a backup.
- **Undecided:**
  - which comparison sample the pilot gets (a second study on the server, or a Prolific general sample);
  - which reference distribution to use for normality (`--reference`);
  - whether to add the "typical participant" build (`typical_build`) for the pilot.

## Suggested next steps

0. **Development plan (2026-11-20): `docs/PLAN.html`** (Polish; also published as the user's private artifact "Pizza
   study: plan rozwoju"). Architecture: a control plane (projects, roles, versioned settings, audit) and one database
   per project; the pilot stays in the current database, untouched, until it closes (stages E0–E5, each behind a flag,
   with a byte-for-byte "pilot replay" of the reports before any switch). Methodology: P0 items before the main study
   (blocked stratified randomisation instead of round-robin, protocol freeze with waves, a frozen analysis plan with a
   data lock, validated scales and covariates such as hunger and mouse/trackpad, pre-set exclusions and blind manual
   exclusions, composite primary outcomes, simulation-based power, report provenance: code SHA + data hash). Open
   decisions for the user are listed at its end; start with E1 and the "now" P0 items once they are answered.
1. Cloudflare: the user creates the account, the token and Turnstile, and adds the GitHub secrets
   (cloudflare/README.md). Then run *Actions → cloudflare*, open `/admin`, and do a dry run there.
2. Pilot dry run: make 3 invite links for `pilot-asd`, run them on two computers, check *Personal links (.csv)*, the
   per-study reports and *Download for R* → `load_pizza()`.
3. Confirm the pilot's intro, consent and completion text in `server/study.json` → `studies.pilot-asd` with the ethics
   wording.
4. After the pilot: code faces by hand on a subset, read `explore.html` → *Against chance* and *Leads*, and
   preregister the chosen leads for the larger study.

## Session log

| date | session | what was done |
| 2026-11-30 | Claude Code (cloud) | Security: per-session ownership token (stateless HMAC) gates resume-with-content and save on both servers; invite pilot unchanged; completion_redirect out of public study.json; ownership smoke check; no VERSION/data change |
| 2026-11-20 | Claude Code (cloud) | Cloudflare: a D1 database per project (router.js, deploy.py, free-plan guards, smoke test with pilot-asd in its own D1); Settings switches; plan updated with the decisions (docs/PLAN.html) |
| 2026-11-20 | Claude Code (cloud) | Settings tab: review before saving, required reason once people took part, history of changes (meta setlog:<layer>, both servers, smoke-tested), unsaved-changes bar, live question check; photos fitted to the drawn footprints; docs/PLAN.html (architecture, methodology, UX plan, Polish) |
| 2026-11-20 | Claude Code (cloud) | 0.20.0: the realistic look in photographs (images/real: 134 topping cut-outs, dough + 3 sauce + 4 cheese layers, board; Canva-generated, cut out locally); every picture follows the project's look (researcher page, reports via /study.json); both servers serve /images/real; photo fallback to the painted look |
| 2026-11-20 | Claude Code (cloud) | 0.19.0: realistic (photo-like) look as a setting (`look`: drawn default / realistic; global, per study, per condition; Settings tab preview; both servers); canvas renderer `REAL` in pizza-builder.js (painters per topping, lit height fields, base layers); `look` column, Explore grouping; test study uses it |
| 2026-11-18 | Claude Code (cloud) | Neurodivergence and gender identity: gender_diverse column and grouping, Explore section (overlap table, neurotype comparison among cisgender only, trans / non-binary described separately), Overview line + key point + cisgender column, ideas 14 (ND overall) and 15 (trans and non-binary, pooled) |
| 2026-11-18 | Claude Code (cloud) | Fixed Explore blinking (reload loop after a build); AuDHD one definition (idea 6 vs autistic-only / ADHD-only, nd_identified mixed, Sessions label + filter on both servers); Explore outline and explanations, verdicts discount piece-driven differences; independent recount of the pilot matched; recount added to the smoke test |
| 2026-11-18 | Claude Code (cloud) | Reports reworked after a full review on the pilot: Overview (key points, who took part, how it ran, every pizza, measure check, first look with the piece-count check), Explore (how to read, ideas in words with dots, stats folded, piece check on leads), Profiles (partial ρ, hidden empty columns), Symmetry purpose, Methods reading guide; analysis/insight.py; per-person diet shares; thumbnails with own base |
| 2026-11-17 | Claude Code (cloud) | 0.18.2: Explore ideas follow the study's questions (not-asked ideas set apart outside the correction; ideas 10-13 for diet, formal vs self ID, age, gender; diet_plant; explore notes on own questions, checked by both servers); report miniatures drawn by PizzaBuilder.picture; reports rebuild on opening when out of date; Non-spicy label |
| 2026-11-17 | Claude Code (cloud) | 0.18.1: lost saves fixed (keepalive quota: one save at a time, timeout, save_seq stale guard on both servers, past-the-build = submitted, Data check saves_lost); live scan of 32 sessions, Pad0b44f1 recovered (included); small window covers the task until it fits (small-window info only); plain-language ⚠/ℹ tooltips; ResizeObserver notice ignored |
| 2026-11-17 | Claude Code (cloud) | 0.18.0: nutrition hidden until asked (blurred + button, reveal measures, nutrition_mode); Settings tab (nutrition, questions, conditions; global and per study; both servers, settings.py = settings.js); defaults shown + before; green pulsing Gotowe (nudges); whole flow fits 1366×657 |
| 2026-11-17 | Claude Code (cloud) | 0.17.1 (task): three-column layout with the nutrition table (pizza / toppings + buttons / nutrition) fitted to the window height, no scrolling from 1280×610; Sessions tab: status and include/exclude in one dropdown, column tooltips |
| 2026-11-17 | Claude Code (cloud) | One status per session (STATUS_SQL, both servers): tiles add up, Status badge + Your choice on the Sessions tab, pizza thumbnails toggle; live data read (11 of 20 pilot sessions excluded by hand explained the counts) |
| 2026-11-17 | Claude Code (cloud) | Unfinished pizzas pending for 24 h (listed with those in progress), then abandoned (left out, folded); both servers + analysis |
| 2026-11-17 | Claude Code (cloud) | Overview / Sessions simplified: six tiles, empty filters and constant columns hidden, short report intro, nutrition and normality sections fit small pilots |
| 2026-11-17 | Claude Code (cloud) | Sessions tab grouped (analysed / in progress / folded rest); overview lists every started pizza (in progress shown, rest folded); live strip of new pizzas since the reports |
| 2026-11-16 | Claude Code (cloud) | 0.17.0 (task): pilot asks the metryczka before the pizza (survey_when, stage survey, pzf_data.when / survey_when, Data check: mix and answered-but-left; old-flow participants still asked) |
| 2026-11-10 | Claude Code (cloud) | Review: declined consent tile (not stopped), Codespace reports rebuilt on analysis-code change, Data check wording, texts sheet per survey |
| 2026-11-10 | Claude Code (cloud) | 0.16.0 (task): post-pizza survey per study (study.json survey, docs/SURVEY.md), q_<id> columns, Explore groupings from it; build per study; To review links + session panel (#sessions/<id>) |
| 2026-11-10 | Claude Code (cloud) | Counter fix (built = finished pizza, as the analysis; stage never moves back); asked/flagged/auto-excluded browser conditions; Sessions filter needs a look |
| 2026-11-10 | Claude Code (cloud) | Server 0.14.0: browsers and blockers (docs/BROWSERS.md): storage-blocked start fixed (blank page before), leave-page save via fetch keepalive, start retries, Turnstile never hangs, colour lock, noscript; browser_flags / translated recorded; tests/browser_matrix.js. Asked the user about letting sessions start when Turnstile cannot run and raising START_LIMIT (not changed) |
| 2026-11-10 | Claude Code (cloud) | Server 0.13.0: data-capture check (logs, save path, limits); device (browser, os, tz, client), save_fails, client_errors; whole event log kept; leaving the page sends unsaved fields only; Warsaw time on the researcher page and in the session list |
| 2026-11-10 | Claude Code (cloud) | meat_or_fish fixed (seafood was never flagged); smoke check against diet_class |
| 2026-11-10 | Claude Code (cloud) | 0.15.0 (task): tofu on every tray, vegan mark on tomato and BBQ sauces; n_<topping> NA when not offered, sample comparisons over offered toppings; explicit sauce/cheese diet tables (preview fixed for vegan cheese); docs/BUILDER.md; reports signature counts inclusion choices |
| 2026-11-08 | Claude Code (cloud) | R download: raw/ now holds only the analysed sessions (excluded, declined and unfinished ones left out), both servers; smoke check |
|---|---|---|
| 2026-11-08 | Claude Code (cloud) | tools/texts.py: export / import every participant-facing text of a study (xlsx/csv); study "texts" overrides on the page and in the task |
| 2026-11-08 | Claude Code (cloud) | 0.14.0 (task): Pizza Pilot 11.2026 (pilot-2026-11): Polish flow, consent TAK/NIE (declined stage), vegan cheese, metryczka, baked pizza at the end; per-study flow settings on both servers |
| 2026-10-27 | Claude Code (cloud) | Type search in four families vs Gaussian-copula no-types nulls (Bonferroni), synthetic latent styles, behaviour x preference correlations |
| 2026-10-27 | Claude Code (cloud) | Synthetic test data (analysis/synthetic.py) for the tests study: chooser bar (0-500, default 100), ground-truth group differences, flagged everywhere, real-only counts, both servers |
| 2026-10-27 | Claude Code (cloud) | Analysis audit (docs/analysis-audit.md): FDR per family of questions, CIs for 5+, no chance tests, spacing-aware symmetry chance, neurotype vs Not ND, normality bands need 20+, clusters only with structure + compare two clusters, pruned screen, nd_any + idea 9 |
| 2026-10-27 | Claude Code (cloud) | Explore refactor (status line, ideas first, evidence-ranked leads from research groupings, folded demographics, no self-defining comparisons); researcher page flags reports built with older analysis code |
| 2026-10-27 | Claude Code (cloud) | Explore: Ideas to test 1-8 (expected directions, own FDR family, tests per idea and people needed with the correction) |
| 2026-10-27 | Claude Code (cloud) | Reports on request (Build reports; PIZZA_REPORTS_AUTO=1 for automatic), builds only changed studies, inclusion counts as new data on Cloudflare; docs/sample-sizes.md |
| 2026-10-27 | Claude Code (cloud) | Sessions tab: per-session Analysis choice (auto / include / exclude) on both servers, honoured by the analysis and the data check |
| 2026-10-27 | Claude Code (cloud) | Analysis: unfinished builds left out (excluded.csv), data check on the Overview and the researcher page (pizzas vs sessions), task_version column |
| 2026-10-27 | Claude Code (cloud) | 0.13.1 (task): hold-to-resize easier (20 px drift allowed, 0.3 s delay, ring and "let go" tip, clearer instructions, tip on click) after participants got stuck on it |
| 2026-10-27 | Claude Code (cloud) | 0.13.0 (task): nutrition on request (reveal button, end dialog with bake / changed my mind), reveal measures, participant-only view |
| 2026-10-27 | Claude Code (cloud) | 0.12.1: hard caps on R2 and D1 (never billed), setup reduced to one token and two GitHub secrets (deploy creates address and Turnstile) |
| 2026-10-27 | Claude Code (cloud) | 0.12.0: Cloudflare version (Worker + D1 + R2, deploy and reports workflows, bot protection), tested in the local Workers runtime |
| 2026-10-27 | Claude Code (cloud) | 0.11.0: SQLite database for the study server, session browser (filter, sort, pages) with filtered exports, per-study researcher links, `analyse.py` reads `study.db` |
| 2026-10-27 | Claude Code (cloud) | 0.10.1: participant flow reviewed in a browser and tightened (resume mid-study, fit to window, compact follow-up, mouse wording); researcher page tidied |
| 2026-10-26 | Claude Code (cloud) | 0.10.0: nutrition panel (study setting / condition), nutrients per pizza, adjustment classification, faster explore |
| 2026-10-26 | Claude Code (cloud) | Built 0.1–0.9 (see CHANGELOG): task, analysis, study server, Methods page, symmetry rework, desktop-only, R export, pilot studies with invite links, changes-of-mind replay, CI summary and this handoff |
