# Changelog

What changed, newest first. The task stores its version with every pizza (`summary.v` in `pz_summary`), so data can be
matched to the format below. Add an entry for every change that reaches participants or the analysis.

## Unreleased

**Security: a session belongs to the browser that started it (both servers; the invite-based pilot is unchanged).**
- Before, `/api/start` and `/api/save` trusted the participant id alone. Anyone who knew an id (for a Prolific study the
  id *is* the Prolific id, which is externally known) could, with no researcher key, read that session's condition and
  topping counts, confirm the person was in the study, or overwrite their pizza and answers.
- Now each session has a stateless token: `HMAC(admin key, "pzb1:" + pid)`, base64url, 24 chars — one HMAC, no extra
  database read, so no added latency. `/api/start` returns it; the participant page keeps it beside the id
  (`sessionStorage`) and sends it to resume a session's content or to save. A resume without the token is answered like
  a brand-new start (no progress revealed, so a known id is not a membership oracle); a save without it is refused
  (403). An **invite** session needs no token — its id is itself a 30⁸ secret — so the pilot and cross-device invite
  resume are untouched. Works with cookies blocked (the token travels like the id, not as a cookie).
- `completion_redirect` (which can hold a reward/completion code) is no longer in the public `/study.json`; `/api/start`
  returns it to the session's owner, so the page still redirects at the end.
- `worker.js` `sessionToken` == `server.py` `Study.token`; `store.save` takes the invite column + token and refuses a
  write it does not own. Smoke test: a known id without its token reveals nothing and cannot be written; the owner can.

**Cloudflare: one database per project, inside the free plan (the task is unchanged; the pilot stays where it is).**
- A study can keep its sessions and personal links in a D1 database of its own (`"database": "DB_<NAME>"` in
  `server/study.json`, before its first participant); `deploy.py` creates it (in the EU), applies the migrations and
  binds it. The main database stays the control database (settings, history, keys, R2 accounting, condition counters,
  where each new session and link lives) and keeps every study without its own database: the pilot, untouched.
- `cloudflare/src/router.js` picks the database for each request: by the study, by a session's or link's home, or over
  every database for "all studies" (lists merged in the same order, exports merged by id).
- **Free plan** (checked against Cloudflare's docs on 2026-11-20: 10 D1 databases, 500 MB each, 5 GB in all, 50
  queries per request): `deploy.py` refuses an 11th database and refuses to give a study its own database while it has
  sessions in the main one; the researcher page reads every study's numbers in one batch per database (14 queries
  with two databases, was several per study); the owner's storage line lists the databases and their sizes.
- The smoke test runs the whole Worker suite with pilot-asd in its own database (sessions and links land there, none in
  the main one, the page lists both, the reports job and exports work) and fails if the overview needs more than 25
  queries. The Python study server (local mode) keeps one database and ignores `"database"`.

**Settings tab: safer changes and a record of them (both servers; the task is unchanged).**
- **Review before saving**: the changes in words (old → new, with what "default" is), for whom, and from when. Once
  people have taken part, it says so and asks why (required; a few words); before that the reason is optional.
- **History of changes** under the settings: every saved change with its time, who made it (owner, all-studies or study
  link), the reason, and before → after; a study shows the global changes too. "Put back the settings from before
  this change" loads them into the form, to be reviewed and saved like any change. Kept in the database
  (`meta` `setlog:<layer>`, the last 200 per layer; no migration): a record of the protocol for the methods section and
  ethics amendments.
- **Switches**: each choice (nutrition, look, when and what is asked, this study / every study) is a switch with one
  button per option and "Default · …" naming what the default is; the line under it says what the chosen option does.
- **Unsaved changes** bar (what is changed, Discard, Review and save); leaving the tab or the page asks first.
- Own questions are checked as you type (✓ the questions / ✗ what is wrong); the condition boxes follow the list of
  conditions as it is typed (no extra button); "As inherited" now reads "Default: … (set in …)"; a note when people
  have already taken part; a "Saved at …" message after saving.

**0.20.0 (task): the realistic look in photographs.**
- **Photographs** (`images/real/`, 1.6 MB in all; a build page loads about 0.6 MB of it, cached for a day): every
  topping as cut-out photos of single pieces (4 to 8 per topping; which one a piece shows follows its id, so it keeps it
  when moved, and every piece is turned to its own rotation), and the base as layers on one crust: dough, then the
  chosen sauce (tomato, white, BBQ), then the chosen cheese (light, normal, extra, vegan), so all 20 sauce and cheese
  combinations share the same crust and only the chosen layer changes. The pizza lies on a floured wooden board, with a
  soft shadow; baking warms the colours. Generated with an image model (Canva), each piece cut out and checked by eye.
- **Sizes and footprints**: each photo is turned and scaled as fitted to its drawn piece (the same orientation and
  exactly the same area; a pepperoni slice about 4 cm across on a 30 cm pizza, an olive ring 1.8 cm, a pinch of three
  corn kernels). The analysis' footprints (`FOOT`: coverage, touching, stacking, area in cm²) were made for the drawn
  pieces; the photos agree with them as well as the drawn pieces do (mean overlap with the footprint 0.78 vs 0.77, area
  0.93 of it in both), so every measure means the same in both looks. Nutrition follows the recorded piece sizes, not
  the picture.
- **Everything follows the project's look**: the tray, the piece being dragged, the follow-up cards, the end page, the
  researcher page's pictures (Overview, Sessions, the session drawer) and the reports' small pizzas. On the researcher
  page and in a study's reports they follow the study's current setting, so switching it switches every picture (All
  studies: each in its own study's look; a report opened as a file: drawn).
- **Fallback**: where the photographs cannot load (blocked host, an inline copy of the script) the painted realistic
  look of 0.19.0 is used; where canvas is blocked too, the drawn look (recorded in `summary.look`).
- Both study servers serve `/images/real/*.webp` (the Worker's deploy copies them into `public/`); Qualtrics loads them
  from jsDelivr next to the script. The pilot keeps the drawn look (off by default); the test study uses the realistic.

**0.19.0 (task): a realistic, photo-like look of the pizza, as a setting (off by default).**
- **Look of the pizza** (`look`: `drawn`, the default, or `realistic`), on the Settings tab for every study, one study
  or one condition (a between-subjects test of the look is possible). The Settings tab shows the same pizza in both looks.
  The pilot keeps the drawn look; the test study (`tests`) uses the realistic one.
- **The realistic look** paints every topping, the crust, the three sauces and the cheeses on canvas in the
  participant's browser: the same shapes, sizes and random variation as the drawn toppings, then light from the top
  left over a height field (rounded edges, bumps, raised details such as the yolk and seeds, gloss), each piece at its
  own rotation so the light is the same on every piece; soft shadows under the toppings; baking turns the cheese and
  crust golden. Tray icons, the piece being dragged, the follow-up cards and the end page's baked pizza use it too.
  Nothing to download; starting the task takes about 0.5 s more (0.9 s on high-density screens), placing toppings is
  as fast as before. A browser without canvas, or one that blocks reading canvas pixels (privacy settings such as
  Firefox's resistFingerprinting), gets the drawn look, and the data say so.
- **Recorded:** `summary.look` (what was shown), the `look` column (`drawn` before 0.19.0), an Explore grouping (Look of
  the pizza, with the study's groupings), a line in Who took part and a key point when both looks were used. Positions,
  sizes and every measure are computed the same way for both looks. Both servers check the new setting the same way.

**Neurodivergence and gender identity: new explorations.**
- **Trans or non-binary** (`gender_diverse`, a new column): non-binary or another gender, or transgender; `0` = a
  cisgender woman or man (said no to transgender); empty when not known. An Explore grouping in the study's family of
  tests, a line in Who took part (with how many of the neurodivergent and of the other participants), the codebook and
  Methods.
- **Neurotype and gender identity** (Explore, new section): neurodivergence by gender identity as a table. When the two
  overlap (the share of trans or non-binary people differs by 30 points or more), the neurodivergent / not comparison is
  repeated among cisgender participants only, marking differences that vanish there (*gone among cisgender*) or reverse
  (*the other way*). Overview adds the same column to its first look and a key point. Trans women, trans men and
  non-binary participants are also described separately (medians for groups of 3 or more), not tested.
- **Idea 14**, neurodivergence as a whole, with no expected direction (animal products, unusual combination, symmetry,
  resizing, decision time, changes of mind); **idea 15**, trans and non-binary participants together (energy, kinds of
  topping, animal products, decision time). Pooled: each group alone is too small, and testing the subgroups as well
  would test the same people again and widen the correction.
- Counts read as whole numbers and the diet class in words in the sentences and tables ("vegan against meat", not
  "0.00 against 3.00"); every cisgender-only difference says which way it goes.
- In the pilot, 6 of the 9 neurodivergent participants are trans or non-binary and none of the 6 others. Among
  cisgender participants (3 and 6) most neurotype differences hold, except coverage.

**Explore, second pass: outlined and explained; the data checked independently.**
- **One opening box:** what the page does, where these pizzas stand (the largest comparison and what it can and cannot
  show), an outline of the sections with one line each, and "how to read the numbers" (δ, pairs, the piece check, p, q,
  intervals, the dots) folded.
- **Ideas:** a colour legend (strong lead, against the idea, too few yet, no clear sign; "no clear sign" no longer
  shares the red of "against"); a shorter introduction; and verdicts that discount differences that are mostly the
  number of pieces (idea 2, foods kept apart, now reads "against at first sight, but mostly the pieces"). Idea 11
  compares people diagnosed for every condition with people self-identified for every one; mixed AuDHD are set aside.
- **Each grouping** opens with its three clearest differences in words (who is higher, how much, with the pieces taken
  into account, and whether chance could explain it), and says what its table holds.
- **Checked by hand:** an independent recount of the pilot from the raw sessions (without the analysis code) matched
  the analysis on who is analysed, neurotype and how it was identified, age, pieces, kinds of topping, base, diet
  class, time on the pizza, δ, the permutation p (exact 0.0047 against 0.0045), the q correction and the piece check.
  A compact version of the recount now runs in the smoke test.

**AuDHD: one definition everywhere.** AuDHD = yes to both the autism and the ADHD question (diagnosed by a specialist or
self-identified; the short card asks them as two questions, the longer follow-up as ticks); autistic only / ADHD only =
yes to one. This was already how the task and the analysis worked; now everything says so and follows it:
- **Explore idea 6** compares AuDHD people with autistic people without ADHD and with people with ADHD who are not
  autistic, as designed in docs/sample-sizes.md (it compared them with everyone else).
- **How it was identified** (`nd_identified`): AuDHD people diagnosed for one and self-identified for the other are now
  `mixed` (they counted as `self or waiting`); 2 of the pilot's 5 AuDHD participants.
- **The reports** say what each group means: under the neurotype groupings in Explore, in Who took part, the folded
  charts and the Symmetry page; group words read "autistic participants without ADHD", "AuDHD (autistic and ADHD)".
- **Sessions tab:** a person who is both reads *AuDHD* (it read "Autistic, ADHD"); the neurotype filter has *AuDHD
  (autistic and ADHD)*, and *Autistic* / *ADHD* say they include AuDHD people (both servers).

**Fix: Explore (and the other reports) blinked and jumped to the top.** When a report build finished, reloading the report re-ran the status check, which saw the same finished build again and reloaded again, dozens of times (98 reloads in 16 s in a test). The finished build is now noted before reloading, a reload touches only the report frames, and opening a tab only updates the out-of-date note. Checked: one reload per finished build, none while a build runs.

**The reports, reworked for reading (analysis).** A review of every report on the pilot's 16 pizzas found them organised by
measure family (a wall of near-identical charts), statistics-first, and blind to one fact that explains much of the
pilot: neurodivergent participants put about twice as many pieces on their pizza (median 36 vs 16), and touching,
stacking, coverage, the number of toppings, "grouped by topping" and build time all rise with pieces (ρ ≈ .5–.9), so
several "leads" were one difference repeated. Now:
- **Overview** leads with *key points* in plain sentences (fixed rules in `analysis/analyse.py` key_points, not an AI
  model), then *who took part*, *how the study ran* (how many reached each part, where the others stopped, how long each
  part took, retried saves, small windows), *every pizza* drawn by group, *do the measures work?* (spread, floor /
  ceiling, link with the number of pieces, a verdict per measure), and a *first look* at the leading comparison (each
  difference in words, "in 8 of 10 pairs", as it is and with the number of pieces taken into account). The detailed
  charts by group are folded; table columns nobody has are hidden.
- **Unit of analysis:** the diet chart pooled pieces across people (one 89-piece pizza outweighed others); it now
  averages each person's shares, so each person counts once.
- **Explore** opens with a plain "how to read this page" (δ, "in 8 of 10 pairs", the piece check, p and q, overlapping
  groupings); each idea says what was seen, in words, with the people as dots, marks results that go against the
  idea, and folds the statistics; leads name the groups in words and show the piece check.
- **Profiles:** links between build behaviour and preferences show ρ with the pieces taken into account (the strongest
  link, grouped by topping × pieces, is amount itself); the profile picture leaves out measures not asked.
- **Symmetry** says what it is for: checking the measures by eye.
- **Methods** opens with *How to read these reports* (the person is the unit, description before tests, small groups,
  the piece-count issue, effect sizes in words, p and q) and documents the piece check (rank residuals on log pieces;
  not done for near-constant measures or when the groups barely overlap in pieces).
- **Fixes:** the report miniatures now use each person's own sauce and cheese; the Data check's "1 of them answered…"
  sat under the wrong line and said "1 pizzas"; empty values in session JSON files ("null") no longer count as consent.

**The reports' small pizzas look like the Sessions tab's.** The overview (and the other reports) drew its miniatures as simple dots and lines; they are now drawn by the task's own picture code (`PizzaBuilder.picture`, loaded from the study server), the same as on the Sessions tab; the simple drawing stays where the script cannot load (a report opened as a file).

**Explore follows the study's questions (task 0.18.2).** The *Ideas to test* now run only where the study asked what
they need; the rest are listed as *not asked in this study* (with what they would need) and left out of the correction,
so the ideas that can run get the full benefit. Four new ideas for the short card's questions: a stated vegetarian /
vegan diet shows on the pizza (new column `diet_plant`; a check that the task captures real preferences), formal vs
self-identified autism / ADHD, age (now a covariate), and gender. Any study's own question can carry an `explore` note
(measures, direction, answer; on the Settings tab or in study.json, checked by both servers), which becomes its own idea;
the note is saved with the answers. In the pilot: 10 ideas run (6 built-in, 4 new), 3 set apart (they need the
standard follow-up, nutrition hidden until asked, or the typical pizza). The rules are fixed, not an AI model, so the
same data always give the same tests (docs/SURVEY.md).

**Reports never quietly out of date.** On the Cloudflare site the reports are built from the sessions at one moment;
pizzas that came in later reached them only at the next "Build reports", so Explore could say 5 pizzas while 8 were in.
Now opening a report while it is out of date starts the build by itself (once per visit), and each report says above it
that it is out of date, which pizzas it holds and how many are in now, until the new build replaces it.

**Sessions tab:** a participant who reported neither autism nor ADHD reads *Non-spicy* (was *None*), in the column and the filter. Display only; the data keep `none`.

**Task 0.18.1: saves never pile up; the task is always seen whole.**
- **"Utracono połączenie" while the connection was fine.** Every save was sent as a *keepalive* request; browsers allow
  those only up to 64 KB in flight altogether and refuse the rest as a network error. A pilot session now saves 15-25 KB
  each time (questions, practice and pizza), so two or three overlapping saves (a slow reply, a stage change) failed,
  showed the message and kept retrying (one session: 213 failures). Worse, an older save could land after a newer one:
  one participant's finished pizza was stored as unfinished. Now: one save at a time (a save asked for meanwhile goes
  right after), regular saves are ordinary requests (keepalive only when leaving the page, measured in bytes), each
  save gives up after 20 s, the note shows only when the browser is offline or three saves in a row failed, and saves
  are numbered (`save_seq`): both servers ignore one that arrives after a newer one from the same page.
- **A pizza is submitted once the session is past it.** The next part opens only after "I'm done", so a session at the
  typical pizza, the questions after or the end counts its pizza as finished even when its last save was lost; it is
  analysed as last saved and listed in the Data check (`saves_lost`). Both servers (`FINISHED_SQL`) and the analysis.
- **Recovered:** live session Pad0b44f1 (finished, stored as unfinished) is in the reports. All 32 real pizza sessions
  were checked; no other one lost its end (P27dec2c4, P94f8aeeb and P1e445dd3 have a gap between their last pizza
  event and their last save, maybe idle time; already decided by hand).
- **Too small a window: the task waits, it is not flagged.** When the task cannot fit the window even after shrinking
  (more topping columns, a compact nutrition table), a screen covers it and asks for a bigger window or a smaller zoom,
  and goes away by itself when it fits. `small-window` is now for information only (ℹ), with how long the screen was up
  (`small_window_ms`). The "welcome back" note floats over the task for 6 s instead of taking room above it.
- **⚠ / ℹ on the Sessions tab say why in plain words** (e.g. "the browser translated the page…"). Chrome's harmless
  "ResizeObserver loop" notice, which the window fitting set off, is no longer recorded nor counted as a page error.

**Task 0.18.0: nutrition hidden until asked; a Settings tab; the finish button stands out.**
- **Nutrition hidden until asked** (`nutrition: "hidden"`): the nutrition table next to the pizza is blurred, with
  *Pokaż wartości odżywcze* over it; it is not updated while blurred, so the blur gives nothing away, and one click shows
  it for the rest of the build. The click is logged as `nshow`, so the reveal measures apply: whether and when they
  showed it (`nutri_revealed`, `nutri_first_reveal_ms`, `nutri_reveal_share`) and what changed after (`post_nutri_*`:
  pieces added / removed, energy and nutrients, meat / vegan pieces, base, lighter / heavier). New column
  `nutrition_mode` (visible / hidden / button / none); Explore groups by it; the overview's nutrition section says how
  it was offered and compares the energy of the pizzas by mode; the session panel shows it and when it was shown.
- **Settings tab** on the researcher page, for every study (global) and for each study: the nutrition table (shown,
  hidden until asked, not shown), the questions (before or after the pizza, the short card / own questions / the
  standard follow-up, the questions themselves) and a between-subjects design (conditions assigned in turn, each with
  its own nutrition setting and questions). Changes are kept in the database on both servers on top of
  `server/study.json` (a study's own lines win over the global settings), checked before saving
  (`server/settings.py` = `cloudflare/src/settings.js`), and apply to new sessions and reloads. `study.json` now
  says `"nutrition"` (the earlier `nutrition_panel` / `nutrition_reveal` still read).
- **Defaults** for every study: the nutrition table shown, the questions before the pizza (the standard follow-up still
  comes after, as it asks about the pizza). Pilot ASD, which set neither, now shows the table and asks first.
- **The finish button** (*Gotowe*) is green and pulses gently (a soft ring, no movement) when the pizza can be finished
  and the participant has paused for 6 s; their next action stops it. Logged (`nudge`; `done_nudges`,
  `done_first_nudge_ms`).
- **Fits the window everywhere:** the questions card (the age box beside its question) and the practice no longer
  scroll at 1366×657; the task's pages have less padding.

**Task 0.17.1: the pizza task fits the window, nutrition included.** With the nutrition table (Pizza Pilot 11.2026),
the table sat under the pizza and the toppings ran below the window, so people had to scroll to reach *Gotowe* and the
table. Now, on a computer window at least about 1100 px wide, the page widens and the task is three columns (pizza |
toppings, sauce, cheese and buttons | nutrition, one line per nutrient), sized to the window height: the toppings use
5 or 6 columns and the largest bowls that fit, the pizza the remaining height. Text sizes are unchanged (names 11.5 px,
nutrition 13.6 px). No scrolling at 1280×610 up to 1920×945. Recorded as `summary.layout = "columns"`; positions are
stored relative to the pizza as before, so the data compare across layouts. Narrower windows keep the earlier layout.

**One status per session; the tiles add up.** The top tiles counted different things that did not add up (finished =
reached the thank-you page; pizzas in the reports = analysed; stopped = whatever was left), and sessions excluded by
hand appeared in none of them. Now every session has exactly one status, computed in one place on both servers
(`STATUS_SQL`): **in the reports**, **in progress** (now, or a pizza not finished yet saved in the last 24 hours),
**excluded** (by you, or an automated browser), **abandoned**, **left before the pizza**, **declined consent**. The
tiles show "opened the link = …" one tile per status (a click lists those sessions); the line under them says how
many reached the thank-you page. The study cards on the start page use the same counts.
Sessions tab: one **Status** column (in plain words: in the reports, building now, pending, excluded by you, abandoned,
left before the pizza…); where there is a pizza the status is itself the dropdown to include or exclude it (auto = the
rule; a dashed border marks your own decision). Every column header explains itself on hover; *Says they are* is now
*Neurotype (self-reported)* and *Where* is *Last step* (the last part of the study reached);
groups follow the statuses; **show the pizzas** (on by default; switching it off is remembered in this browser) draws each session's pizza small in the list. The
*Status / last step* filter starts with the statuses. The session list download has a `status` column.

**Unfinished pizzas are pending for 24 hours, then abandoned.** An unfinished pizza (no "I'm done" yet) was called
"Excluded: not finished (auto)" and folded away as soon as its session had been quiet for 30 minutes, although the
participant could still come back and finish it. Now it is **Pending: not finished yet** (blue) and listed with the
sessions in progress, newest first, for 24 hours after its last save (`ABANDON_HOURS`, both servers and the
analysis); after that it is **Excluded: abandoned**, left out automatically and folded with the rest. Pending pizzas
are not analysed (an unfinished pizza is not a choice) but are listed as pending on the overview and in
`excluded.csv` ("not finished yet (pending)" / "not finished (abandoned)"); the session list's `analysis` column has
`pending`; the Sessions filter *pizza pending*.

**Overview and Sessions, simpler.**
- Researcher page: six tiles in the order a session goes (opened the link, finished, pizzas in the reports, in
  progress, stopped, declined consent when any); "built a pizza" is now "pizzas in the reports" (what it counts);
  last start and median time in one line under them; the reports-status tile is gone (the bar above the report says
  it). The empty synthetic-data bar no longer shows for studies without synthetic data.
- Sessions tab: filters with nothing to choose from (no groups, sources, conditions) are left out; the Study column
  is left out inside one study, Restarts when nobody came back.
- Overview report: a one-line introduction; no "compared by" or group count with a single group; Nutrition says the
  table was in view while building (instead of "not offered") when the study shows it without the reveal button;
  "How normal is each pizza?" is one line until there are 20 pizzas to compare with (no empty chart or list). The
  bar above it says "N left out" (not all of them are unfinished).

**Excluded sessions folded away; every started pizza on the overview.**
- Sessions tab: three groups, sorted by the servers (both): the analysed pizzas, then the sessions in progress now
  (a pizza being built shows at once, marked), then the rest (left out, stopped, no pizza, declined consent), folded
  behind *Show the N sessions not analysed* below the others. A filter that asks for them (where / ids / participant)
  shows them open.
- Overview report, *Every participant*: after the analysed pizzas, every own pizza that was started but is not
  analysed: in progress when the report was made (shown, with where they are and when they last saved, Warsaw time),
  and stopped or left out ones folded behind a button. Every session id there opens the session.
- Overview tab, live: *New since these reports were built*: every pizza started or changed after the last build
  (including ones being built now), newest first, with its picture and state; a click opens the session. So new
  trials show at once, also on Cloudflare before the reports are built again.

**Task 0.17.0: Pizza Pilot 11.2026 asks its questions before the pizza** (`"survey_when": "before"`,
`docs/SURVEY.md`). Consent, then the metryczka (*Najpierw kilka pytań o Ciebie*, *Dalej*), then the practice, the pizza
and the baked pizza. What that touched, so nothing breaks:
- a new stage `survey` before the practice (both servers; the rule that a save never moves a session back ranks it
  there), shown as "questions (before the pizza)" on the researcher page; the consent now goes to the next part of
  the study's own order instead of always the practice.
- `pzf_data.when` (`before` / `after`) and the column `survey_when`; earlier pilot data is `after`. The Data check
  lists a mix of the two as a point to review (answers before building can change the pizza) and the people who
  answered and then left before building.
- people already past the consent when the setting changed who have not answered are asked after the pizza, with
  the after wording, and whoever was at the questions after the pizza comes back to them (the start response now
  says whether the session has answers).
- new texts `task.metSubBefore`, `task.metNext` (Polish and English), in the texts sheet of a study that asks first
  (the pilot's sheet: 132 rows).

**Review fixes.**
- *Declined consent* is its own tile on the researcher page (both servers) and no longer counted as "stopped"; the
  "finished" percentage is of those who agreed to take part. The *stopped* filter leaves refusals out (they have the
  *declined consent* filter).
- The Codespace server rebuilds reports made with older analysis code (its build stamp now includes the analysis
  code's hash, as the Cloudflare job does); before, an updated server kept showing reports made the old way until a
  session changed.
- The Data check says what it compares ("sessions whose pizza was finished", the researcher page's *built a pizza*),
  with the right singular / plural.
- The texts sheet lists only the metryczka texts of the questions a study's survey asks.

**Task 0.16.0: the post-pizza survey is set per study** (`docs/SURVEY.md`). The metryczka is now a list of questions
in the study's settings (`"survey"` in `server/study.json`: number, one answer, several answers with an optional
"other" box, or text; required or not), so each study can ask its own. Pizza Pilot 11.2026 lists its six questions
explicitly and asks exactly what it asked before; its data keeps the same shape (`met.<id>`), plus `survey` (what
was asked). A study's own questions: wording in the study's language or per language, in the texts sheet for
translation (`survey.<id>.text`, `survey.<id>.options.<code>`), checked by `tools/texts.py check`. When a survey
leaves out the autism / ADHD questions, nobody is recorded as "not autistic". The analysis reads every other question
into `q_<id>` (+ `q_<id>_<code>`, `q_<id>_text`).

**Explore and the overview follow the study's questions**: Explore groups by the study's own one-answer questions
and uses its number questions (and age in years) as covariates; new groupings: transgender, a stated special diet
(`diet_special`). The overview leaves out "Strong feelings" when the study did not ask it, and its diet note now says
that tomato / BBQ sauce and vegan cheese keep a pizza vegan.

**To review, actionable; every session one click away.** The Data check's *To review* box (overview report) pulses
until opened and lists every item with its sessions as links; browser flags (translated, coarse clock, high contrast,
small window, automated) are among the items. In the researcher page a session link opens that session; *show … on
the Sessions tab* lists those sessions there (new filter `pids`). Opened on its own, a report jumps to the
participant's row, which flashes. On the Sessions tab every participant id opens the **session panel**: the pizza,
where they got to, times (Warsaw), device and browser flags, the answers, every saved field, and the analysis choice;
each session has its own address (`#sessions/<id>`), so a session can be linked to and opened directly. Both servers
(`/admin/api/session`, within the link's scope).

**"Build reports" builds the study you are looking at** (Cloudflare): pressed on a study's page it analyses that
study's data only (`tools/cloud_sync.py --only <study>`, workflow input `only`), not "all" and the other studies (for
the pilot: its own sessions, not the test study's synthetic ones). Builds started by a finished session or by hand
from GitHub still bring every changed study up to date. (The Codespace server already built per study.)

**The "built a pizza" counter agrees with the reports.** The counter, the Sessions tab and the session list decided by
the stage a session was last saved at; the analysis by the pizza itself (finished = the participant pressed "I'm
done"). A participant who closed the tab while the pizza was baking, or whose last saves arrived out of order, has a
finished pizza at stage "build": the reports analysed it, the counter did not count it and the Sessions tab said
"Excluded: not finished". All of them now use the analysis's rule (both servers, `AUTO_IN_SQL`), and a save never moves
a session back to an earlier part (an older save arriving late no longer turns "questions" into "building"; "done"
and "declined" are final).

**Asked, flagged or left out** (`docs/BROWSERS.md`): the participant page asks the participant to switch a browser
translation back to the original and to enlarge a window that is too small for the task (flags `translated`,
`small-window`; fields `translated`, `small_window`); a browser driven by a program (flag `automated`) is left out
automatically (both servers and the analysis; a researcher can include it); the rest are flagged: ⚠ for what needs a
look (filter *needs a look* on the Sessions tab, and the Data check), ℹ for information only.

**Study server 0.14.0: browsers, privacy settings and blockers** (`docs/BROWSERS.md`). Each case run in Chromium
before and after (`tests/browser_matrix.js`). The participant page:
- **works with cookies / storage blocked.** Before, the page stopped on its first read of `sessionStorage` and stayed
  blank (no session, no trace). Now storage is optional; without it the session id goes into the address, so a reload
  still resumes.
- **saves on leaving without relying on beacons**: unsaved fields go with `fetch(keepalive)` when the page is hidden
  or closed (the beacon is the fallback; ad blockers can block beacons and some settings remove them). Before, without
  `sendBeacon` the last seconds were lost.
- **retries a start** for about two minutes when the server is busy or limits new sessions from one network (a
  computer lab), or the connection drops, instead of "this link does not work".
- **never waits forever on the person check** (Turnstile): when it is blocked, errors, is unsupported or takes 45 s,
  the page asks the server again with the reason; the Worker still requires the check (unchanged), and the message
  now says what to do (switch off ad blocking / privacy extensions for this page, or another browser).
- **explains** instead of a blank page without JavaScript or in a very old browser; **keeps its colours** (no automatic
  dark mode, no Dark Reader).
- **records** what the browser refused or changed: `browser_flags` (`storage-blocked`, `no-beacon`, `coarse-timer`,
  `automated`, `forced-colors`, `brave`, `translated`) and `translated` (when the page was machine-translated); a ⚠ on
  the Sessions tab, in the session list download and `participants.csv`.
- New page text `page.retrying` (texts sheet: 130 rows).

**Study server 0.13.0: the device, trouble while saving, and Warsaw time.** Checked first that nothing is being lost:
every field the task saves is accepted by both servers (string values, names the servers allow), the save rate and size
limits are far above what a session sends, a session that goes offline keeps its answers and sends them when the
connection is back, and leaving the page sends what is not saved yet. Then, without changing the pilot's flow:
- **The participant's device** is saved when a session starts: `browser` (e.g. Chrome 130), `os` (e.g. Windows 11),
  `tz` (time zone) and `client` (the full user agent, languages, screen, window, pixel ratio, touch points, cores). No IP
  address or location. Shown on the Sessions tab (*Device*), in the session list download, and as `browser`, `os`, `tz`
  in `participants.csv`. Read from the saved fields, so no database change on either server.
- **Trouble is recorded**: `save_fails` (saves that had to be retried) and `client_errors` (errors in the page, at
  most 20); a ⚠ on the Sessions tab, `save_fails` and `n_client_errors` in the session list download.
- **No more trimming on the study server**: the task drops hover events once its log passes 60,000 characters (a
  limit for Qualtrics' embedded data); the study server's page now allows 500,000, so the whole log is kept.
- **Leaving the page** sends only the fields the server has not confirmed yet: a browser sends at most 64 KB as the
  page closes, and a whole record can be more, so the last seconds before closing could be lost.
- **Warsaw time** on the researcher page (times, "last saved", build times; stored times stay UTC). The session list
  download keeps the UTC columns and adds `started_warsaw` and `finished_warsaw` (CET / CEST, checked against the
  time-zone database around both changes of the clock). The Sessions tab leaves out the group, source, "says they are"
  and condition columns when nobody on the page has a value in them.

**`meat_or_fish` now flags seafood.** It is defined (Methods page, codebook) as 1 when a pizza has any meat or
seafood, but the code looked for a category `fish` that the analysis never uses (anchovies, shrimp and tuna are
`seafood`), so it was 1 only for meat. Pizzas with seafood and no meat change from 0 to 1; nothing else changes. The
smoke test checks it against `diet_class` (1 exactly for meat and pescatarian pizzas).

**Task 0.15.0: tofu, and a vegan mark on the tomato and BBQ sauces (every study).** Described in full in the new
`docs/BUILDER.md` (the builder: tray, sauces, cheeses, the diet of a pizza, what a build records, its version history,
and how to add a topping without breaking earlier data).
- **Tofu** (`tof`): a cube of firm tofu, on the default tray of every study (21 toppings), tier *mid*, category `soy`,
  vegan; Polish *Tofu*. Nutrition: USDA SR28 16426 (tofu, raw, firm, with calcium sulfate), 3 g per cube.
- **Vegan mark**: a small green leaf with *vegan* (*wegański*) under the tomato and BBQ sauce names. Information for the
  participant only; nothing new is recorded. Its word is a text of its own (`task.vegan`), in the texts sheet
  (`docs/texts/teksty-pilot-2026-11.xlsx`, now 129 rows: also `names.tof`).
- **Earlier pizzas stay valid.** Every pizza stores its tray and the task version, so pizzas from before tofu are
  recognised: `n_<topping>` is now **NA when that topping was not on the person's tray** (was 0; this also turns
  `n_par`, `n_ban`, `n_wal` into NA where they were not offered), they have no tofu row in `ingredients_long.csv`, and
  topping popularity in the reports is a share of the people offered the topping. `sample_norm_dev`,
  `sample_count_dev`, `ingredient_rarity` and `combo_rarity` compare each topping only with the others who were offered
  it. `sample_norm_dev` therefore averages over the offered toppings only: before, its mean also ran over pear,
  banana and walnuts (never offered, always 0), so earlier values were 20/23 of today's. The other columns are
  unchanged for pizzas without tofu.
- **The diet of the whole pizza takes the base into account explicitly** (`SAUCE_DIET`, `CHEESE_DIET` in
  `analyse.py`): tomato and BBQ sauce, no sauce, no cheese and vegan cheese keep a pizza vegan; white sauce and dairy
  cheese make it vegetarian; an unknown value counts as vegetarian, never vegan. This is how the analysis already
  worked (no `diet_class` changes); the **demo preview** (`preview.js`) had counted vegan cheese as dairy and is fixed.
  The smoke test checks that the sauces marked vegan in the task are the vegan ones in the analysis, and that the
  preview and the analysis agree on 180 combinations of base and toppings.
- The simulated participants (`examples/simulate.py`) and the test study's synthetic data (`analysis/synthetic.py`,
  version 3, regenerated on the next start) offer tofu too; the example reports are rebuilt.

**Reports rebuilt when an inclusion choice is undone within the same second** (Codespace server): the reports'
signature now also counts the sessions excluded and included by hand, so excluding a session and putting it back
within one second no longer leaves the reports built without it.

**The R download holds analysed sessions only.** Its `raw/` folder used to hold every session of the study
(excluded, declined and unfinished ones too); it now holds the same participants as `participants.csv`, on both
servers. `excluded.csv` still lists the left-out ids with the reason. The session list, the raw sessions zip and the
database copy remain full archives.

**Texts checked in every language** (`tools/texts.py check`, run by the smoke test): every text a participant can see
exists in each language with the same placeholders and answer codes, and is not left in English (a short list of
names that read the same in both is allowed); every study's own `"texts"` use existing keys, are not empty and keep
their placeholders. `tools/texts.py diff <study> [other]` lists the texts a study changed (from the built-in wording or
from another study). The metryczka now has English texts too. Reports and downloads stay in English (column names,
codes, labels); only what participants see is translated.

**The wording of a study, as a spreadsheet** (`tools/texts.py`): `export` writes every text a participant of a study
sees (127 for Pizza Pilot 11.2026: consent, practice, building, nutrition table, metryczka, end page, messages, topping
names), with where it is shown and an empty column for the new text; `import` loads the edited sheet back into
`server/study.json` (the study's settings and its new `"texts"`), checking that placeholders such as `{x}` stay. The
participant page and the task (`texts` option, `PizzaBuilder.texts(lang, texts)`) use a study's own wording over the
built-in texts. The sheet for Pizza Pilot 11.2026: `docs/texts/teksty-pilot-2026-11.xlsx`.

**Task 0.14.0 and Pizza Pilot 11.2026: each version of the study is a study of its own**
- New study `pilot-2026-11`, *Pizza Pilot 11.2026*, listed on the researcher page with its title; open link
  `/?study=pilot-2026-11`. Its flow, in Polish:
  1. **Świadoma zgoda** (the SWPS pilot consent) with **TAK / NIE**; NIE ends the study (new stage `declined`, never
     counted as "in progress").
  2. The practice round (instructions) in Polish.
  3. Making the pizza in Polish, toppings in a new random order for everyone, cheeses: bez sera / light / extra ser /
     wegański ser, and the nutrition table with calories under the pizza.
  4. **Metryczka**: age in years, autism and ADHD (no / diagnosed by a specialist / self-diagnosed), gender, transgender,
     special diets (any number or none, with a text box).
  5. **Dziękujemy za pomoc! Oto Twoja upieczona pizza** with a picture of the participant's own pizza, baked.
- New study settings (both servers): `lang`, `consent_choice`, `decline_message`, `followup`, `sauces`, `sauce`,
  `cheeses`, `cheese`, `completion_title`, `bake_picture`, `show_code` (README).
- Task: a `lang` option (Polish texts and topping names built in), **vegan cheese** (`vegan`: 100 g, nutrition from
  typical product labels, as SR28 has none; drawn paler; it keeps a pizza vegan in `diet_class`), the `metryczka`
  follow-up style, and `PizzaBuilder.picture()` for the baked pizza.
- Analysis: new columns `age_years` and `transgender`; the metryczka also fills neurotype, gender, diet and
  `health_allergy`. Data recorded by task 0.14.0 have `summary.v` = 0.14.0.

**Profiles: searching for types, honestly** (and synthetic people with real types)
- Clusters were judged by a fixed silhouette of 0.25. Tested on synthetic data: clustering on 2 components gave 0.37-0.40
  on data with no types, and a plain normal "no types" comparison let skewed measures pass as clustered at 500 people.
- Now four families of measures are searched (all; build behaviour; preferences; arrangement). Each is clustered and
  compared with 79 datasets that have no types but the same values of each measure and the same correlations (a
  Gaussian copula null); a family finds types only when none of them splits as well (p = .0125 = .05 / 4). The search
  stops early when a family cannot pass. Types found are described, with how neurodivergent and not neurodivergent
  people spread across them (permutation test). Larger samples are tested on a random 200.
- New on the Profiles page: **Build behaviour and preferences**, the best-supported correlations between how people
  build and what they choose (Spearman, BH over the pairs; total time left out, as it mostly counts the pieces).
- Synthetic people now have a latent eating style (selective / abundant / typical) that depends on their neurotype.
  With 100 of them, types are found in preferences and arrangement, and the arrangement types differ between
  neurodivergent and not (p ≈ .02); all the measures together show no types (the styles are mixed with other variation).

**Synthetic test data for the test study** (`analysis/synthetic.py`)
- A bar at the top of the researcher page (test study, and "all studies"): **Include [0 / 25 / 50 / 100 / 200 / 500]
  simulated pizzas → Generate and build**. Default 100 (study.json `"synthetic": 100`, only on `tests`). On Cloudflare
  the build adds or removes synthetic sessions to match; on the codespace server it happens at once.
- The synthetic people have **known, built-in group differences** (autistic: fewer and more familiar toppings, kept
  apart, in order, more sensory reasons; ADHD: quicker, more changes of mind, more unusual toppings), so the reports
  show what every comparison looks like and whether the analysis finds a difference that is really there. The same
  number always gives the same people (200 = the first 100 + 100 more).
- **Flagged everywhere**: ids SYN-…; a "synthetic" badge and a "real / synthetic only" filter on the Sessions tab;
  "+100 synthetic" on the study picker and the tiles, which count real sessions only (also last started and median
  time); a banner on every report ("Includes 100 synthetic pizzas … nothing here describes real people"); a
  `synthetic` column in participants.csv; synthetic and real counts in the Data check.
- 500 synthetic sessions take about 1.6 MB of the database.

**Analysis audit: no smoke and mirrors** (`docs/analysis-audit.md` lists every change and its reason)
- **One correction per family of questions.** The false discovery rate was corrected within each grouping while the
  page made about 3,400 comparisons. Now the study's groupings and the self-reports are corrected together (about 900
  tests); demographics (gender, age, link group, source) are a separate family; the ideas to test are their own.
  The thresholds quoted on the page ("pass the correction from n per group") are computed from its own number of tests.
- **Bootstrap intervals only for groups of 5 or more**; no sample sizes "at the effect seen" (winner's curse): leads
  plan for half the effect.
- **"Against chance" removed**: its chance layouts piled pieces up at random, so even spacing and some symmetry were
  "beyond chance" for everyone. The symmetry chance level now comes from random layouts spaced like the pizza itself.
- **Neurotype: each group against Not ND**, not against "everyone else"; yes/no groupings read "yes vs no".
- **"How normal" percentiles and bands only with 20+ reference pizzas**; the profiles use the continuous surprise.
- **Clusters only when they are real**: 20+ pizzas and a mean silhouette of 0.25+; otherwise "no clear clusters".
  Clusters × groups uses a permutation test. **"Compare two participants" is now "Compare two clusters"**: two
  clusters' average profiles side by side, ordered by how much they differ, with their group make-up and typical pizzas.
- **Pruned from the screen** (kept in the data): mouse movement, hovering as "considering", interface counters,
  adjustment-reason counts, nutrient totals other than the toppings' energy, secondary reveal measures, and measures
  that are parts of other measures. Explore now screens about 90 measures per grouping instead of about 180; the
  profiles have 30 features (no mouse movement).
- **New grouping `nd_any`** (any self-described neurodivergence) and **idea 9: neurodivergent people make more unusual
  pizzas** (unusualness = surprise of the topping set, rarity of the toppings), against autistic selectivity (idea 1).
- The example reports in `examples/` are rebuilt with the audited analysis.

**Explore, tidied up** (it highlighted odd things: device, gender and cheese differences from groups of 2-3)
- A status line at the top says what the data can do now: describe only (smaller group under 8), screen, or test (24+
  per group), for the study's best grouping.
- Order: Ideas to test, then Leads, then each of the study's groupings (neurotype, autistic, ADHD, diagnosis, eating,
  nutrition, study, condition). Demographic and recruitment groupings (gender, age, link group, source) are folded under
  "Other groupings"; the device grouping is gone (the task is desktop only). Correlations and clusters are folded.
- **Leads** come only from the study's groupings, need 5+ people in each group, leave out single toppings, base choices
  and low-level timings, and are ranked by evidence (p) rather than by the size of the difference. With too few people
  the page says there are no leads yet instead of listing noise. Each grouping's table is ranked the same way.
- A grouping is no longer compared on the measures that define it (people who revealed the nutrition do not "reveal
  it more often").
- **"Analysis updated"**: each deploy records the analysis code's fingerprint, and reports built with older code show
  as out of date ("The analysis was updated … press Build reports"), so a code change is not missed now that builds
  are on request.

**Explore: ideas to test.** The eight leads from `docs/sample-sizes.md` (fewer and more familiar toppings, foods
kept apart, order and symmetry, sensory reasons and safe foods, quicker choices and changes of mind, AuDHD's own
pattern, the effect of seeing the nutrition, own vs typical pizza) open the Explore page as **ideas**, not hypotheses
(nothing is preregistered; two have no expected direction). They are tested as one small family (false discovery rate
over these tests only). Each shows a verdict (strong lead / too few yet / no sign yet), whether the effect goes the
expected way, its number of tests (measures × comparisons) and the people per group a large effect needs with the
correction for those tests (alone, and as part of all the ideas), with a bar for how close the groups are. Also in
`explore.csv` (grouping = planned) and on the Methods page.
- **Methods → Sample sizes: how they are worked out**: every formula behind the sample sizes (two groups via Noether
  with Cliff's δ, correlations via Fisher's z, changes within a person via the sign test, the correction for several
  tests, unequal groups, the smallest possible p, what "large" means), with its assumptions and worked examples that the
  page build checks against the code, and a table of what each group size can detect. Explore shows the formula when you
  hover a sample size (ⓘ).

**Reports are built on request, to save compute**
- On Cloudflare the reports are built when a researcher presses **Build reports** (the button turns solid when there
  is new data). No build per finished session, no build after each deploy, no 5-minute waiting runner. Automatic builds
  stay available: repository variable `PIZZA_REPORTS_AUTO` = `1` (cloudflare/README.md).
- A build analyses only the studies whose sessions changed (before, the button rebuilt everything), skips studies with
  no pizza yet, and finishes in seconds when nothing changed. A change to the analysis code still rebuilds everything
  once; a full rebuild is *Actions → reports → Run workflow* with *force*.
- An include/exclude choice on the Sessions tab now counts as new data on Cloudflare too, so the page shows the reports
  as out of date until the next build (the Codespace server already did this).

**Sample sizes per analysis:** `docs/sample-sizes.md` lists every analysis from the fewest to the most participants it
needs, with the reason and the formula, what each participant contributes (333 measures per pizza, 517 variables), and
the most promising analyses for the study's groups.

**Sessions tab: choose which sessions are analysed**
- A new **Analysis** column shows each session's status: Included, Left out (not finished), or No pizza.
- A dropdown overrides it: **Auto** (the rule: analysed once they pressed "I'm done"), **Include** (e.g. keep a pizza
  someone nearly finished) or **Exclude** (e.g. a test run or a participant you know should not count).
- The choice is stored with the session (field `inclusion`, which a participant's save can never set), the reports
  rebuild (on Cloudflare: one queued build, so several choices in a row are one build), and the analysis applies it:
  excluded sessions go to `excluded.csv` with the reason "excluded by the researcher"; kept-in unfinished pizzas have
  `inclusion` = researcher in `participants.csv`. The Data check lists both.
- The Analysis column sits next to the participant id. It is one coloured dropdown that is also the indicator:
  green "Included" or amber "Excluded", marked "(auto)" when the automatic rule decided and "(your choice)" when
  overridden.
- The "Where" filter has "pizza in the analysis" and "pizza left out of the analysis". The session list download has
  `analysis` (included / left_out / no_pizza) and `inclusion` (auto / include / exclude); Links & data explains how the
  choices reach each download (R tables: analysed pizzas only, the rest in `excluded.csv`; raw sessions and database:
  every session).

**Only finished pizzas are analysed, with a data check** (the reports counted more pizzas than "built a pizza")
- **Why the numbers differed:** the task saves the pizza every few seconds while it is being built, so a participant
  who stopped part-way left a half-built pizza. The reports analysed it as if it were a choice, and also counted the
  "typical participant" pizza in the same total. "Built a pizza" counts only people who pressed "I'm done".
- **Now:** a build that never reached "I'm done" is left out of every report and download and listed in
  `excluded.csv`. The pizza count on the researcher page is the finished own pizzas, with the typical pizzas and the
  left-out builds named beside it, and a ✓ when it matches the sessions past the build (a warning when it does not).
- **Data check** at the top of the Overview: where every session is now, what was analysed and left out, and what to
  review before deciding on exclusions (very fast builds, empty pizzas, tab hidden, came back mid-study, mixed task
  versions, test sessions mixed with real ones). Also in `data_check.json`. New column `task_version`.

**Task 0.13.1: hold-to-resize is easier to find and to do** (participants got stuck on it in the practice and the build)
- **More forgiving:** the pointer may drift up to 20 px (`growStillPx`) while holding; before, 8 px of hand tremor
  restarted the hold. The pulse starts after 0.3 s (was 0.5 s) and is a little slower (3.6 s per cycle, was 3 s),
  so it is easier to let go at the size wanted. The movement measures (pauses, `stillPx` 8 px) are unchanged.
- **Visible feedback:** a ring appears round a held topping, and a "Let go when it is the size you want" tip follows
  the pointer while it grows and shrinks.
- **Clearer words:** the build instruction and the practice step say "press it and keep the mouse button down without
  moving"; clicking a topping on the pizza (instead of holding it) now shows a tip on how to resize.

**Reports rebuild by themselves, with progress on the page**
- **Triggered by the data, not a schedule.**
  - When a session finishes, the Cloudflare site queues one reports build on GitHub (needs `PIZZA_GITHUB_TOKEN`).
  - The build waits until nobody has saved for 5 minutes (at most 30), then builds.
  - Sessions finishing in the meantime join the queued build.
  - Cloudflare does nothing in between: one flag and one request per finished session.
  - "Rebuild reports" queues a full rebuild the same way.
- **Progress on the researcher page:** a spinner with the current step ("Analysing tests (3 of 9)"), elapsed time, a
  live log and a link to the GitHub run. Reports reload by themselves when the build is done. The page refreshes only
  while a build is queued or running, and not when its tab is hidden.
- **Status tile in the top bar:** green "✓ All analysed" when every session so far is in the reports; amber while
  new data waits or is being analysed. The last-started date is shortened (27 Oct 13:55).
- **Faster iteration.**
  - A push to `main` deploys at once, after a one-minute test of the Cloudflare part (`smoke_test.py --only
    cloudflare`); the full checks run alongside.
  - The reports job analyses studies side by side, and a study holding the same sessions as "all studies" reuses
    that analysis instead of repeating it.
- **Sessions: opened, built a pizza, finished, in progress, stopped.** An unfinished session with no save for 30
  minutes counts as stopped. This is worked out from the time of its last save, so nothing runs in the background,
  and it turns back to in progress if the person returns. The top bar shows all five counts. The Sessions list
  marks "stopped at …" with the last save, and **Where** can filter "in progress now" or "stopped".
- **Less computing, same numbers.**
  - Each pizza's symmetry chance level (and the random moves of the adjustment test) is seeded by the pizza itself,
    so a pizza's numbers no longer depend on which other pizzas are analysed with it. Before, the same pizza could
    differ slightly between "all studies" and its own study.
  - The slow per-pizza measures are cached between report builds.
  - The data dictionary and the Methods page are no longer rebuilt from scratch for every study (2.7× faster for 8
    pizzas; identical output).
  - Participant pages save every 4 seconds instead of every second (a quarter of the requests and writes).
  - CI skips documentation-only pushes, runs R and the Cloudflare tests in one job, and uses current action versions.
- **Fixed:** the reports job could be refused partway through many studies, because the per-connection limit counted
  its uploads. The limit now applies to wrong keys only, and the job retries if refused.

**The researcher page, rebuilt; clearer reports**
- **One page for both servers** (`server/admin.html`, data from `/admin/api/state` and `/admin/api/sessions`).
  - **Study chooser first:** a card per study, and "All studies together".
  - **Then one view per study:** counts at the top, with tabs for Overview (the dashboard), Sessions (filter, sort,
    pages), Explore, Profiles, Symmetry, Methods, and Links & data (participant and personal links, researcher links,
    downloads, storage).
- **Researcher link for all studies.** It sees every study but manages no links. It sits next to each study's own link
  under Links & data, and can be replaced like them. Use it instead of the owner password in links.
- **Reports.**
  - **Dot plots:** one colour; median and interquartile range written out for groups of 5 or more; smaller groups drawn
    but not summarised; axis units.
  - **Stacked bars:** counts instead of percentages under 10.
  - **Strong feelings:** shares of everyone who answered, one row per ingredient, group counts beside it.
  - **Explore:**
    - typical values labelled as medians, with times in seconds;
    - δ size words (Romano 2006);
    - p &lt; 0.001 shown as such;
    - each grouping states how many comparisons pass the false discovery rate, and those rows are marked ✓;
    - leads warn about groups under 5 and selection.
  - **New Nutrition section** in the overview: energy of every pizza, who looked (while building or only at the end),
    changes of mind, and which way pizzas changed after the first sight.
  - **Contents bar** at the top of the overview.

  The Methods page documents the new summaries.

- Study `tests` (the team's test runs; nutrition button on). *Actions → move sessions* moves sessions between
  studies in the Cloudflare database (`deploy.py move`). Everything collected before was moved to `tests`.

## 0.13.0 (2026-10-27) – task: seeing the nutrition on request; participant-only view

Task data changes, so pizzas now record `summary.v` 0.13.0. The task jumps from 0.10.1 to 0.13.0 because 0.11 and
0.12 were server versions.
- **New study setting `nutrition_reveal`** (`nutritionReveal` in Qualtrics; also per condition):
  - while building, a *Show nutrition information* button under the pizza;
  - the table is shown below the pizza, with kcal per slice of a pizza cut into 8;
  - at *I'm done*, a dialog with the pizza's nutrition offers *Bake it for me* or *I changed my mind* (back to
    building).

  The build and the dialog fit 1366×768 and 1280×720 without scrolling.
- **Logged.**
  - New events: `nshow` and `nmodal` (each with the pieces, kcal, sauce and cheese shown), `nhide`, `changemind`,
    `bake`.
  - `add` events now carry the piece's drawn size, so the pizza at any moment can be rebuilt exactly.
  - New `summary.reveal`.
- **Analysis.**
  - New columns: `nutrition_reveal`, `nutri_*`, `n_changed_mind`, `post_nutri_*` (changes after the nutrition was first
    seen: pieces, energy and nutrients, diet classes, direction, pace and removals before and after),
    `rebuilt_after_done`, `post_done_*`.
  - All on the Methods page, with a worked example. explore.html gets measures and the grouping "revealed the
    nutrition".
  - The simulator gives every other participant the setting.
- **The participant sees only the task.** The "Part i of n" counter is gone from the participant page. The demo is
  participant-first: the steps, the settings and the captured-data preview sit behind a small *Researcher view*
  switch, remembered per browser.
- **Fix:** a dialog's dark backdrop now covers the whole window.

## 0.12.1 (2026-10-27) – Cloudflare: hard caps, simpler setup

- **Hard caps so Cloudflare never bills.** R2 is the only product that bills by use, so the Worker caps it below the
  free tier:
  - 8 GB stored, 800,000 writes and 8 million reads a month;
  - the database at 450 MB: new participants are then turned away, and people already in can finish.

  Settings can lower the caps, never raise them. The caps fail closed. The reports job checks for room before it
  uploads anything. Database copies are stored compressed. The owner's page shows usage against each cap.
- **Setup: one token and two GitHub secrets** (`CLOUDFLARE_API_TOKEN`, `PIZZA_ADMIN_KEY`). The deploy itself:
  - finds the account;
  - registers a workers.dev address if there is none;
  - creates the Turnstile bot check for the site's address.

  The workflow first lists what the token can reach, with a FAIL line naming any missing permission.

## 0.12.0 (2026-10-27) – Cloudflare hosting

**The study on Cloudflare, deployed from GitHub, at one address.** The task and its data are unchanged (pizzas still
record `summary.v` 0.10.1).
- **`cloudflare/`**: one Worker serves the participant page, saving, resuming and the researcher page.
  - Data goes to D1 (the schema of `server/store.py`), reports and downloads to R2 (EU jurisdiction).
  - `server/study.json` is bundled in.
  - `deploy.py` creates the database and storage the first time, then deploys.
- **GitHub workflows.**
  - `cloudflare.yml` deploys after every push to `main` whose checks pass. It does nothing until the Cloudflare
    secrets are added.
  - `reports.yml` runs `tools/cloud_sync.py`, which downloads the sessions, runs `analyse.py` for all studies and per
    study, and stores the reports, R, raw and database downloads on the site. It runs when sessions finish, on
    "Rebuild now", after deploys, and every 6 hours, and skips when nothing changed.
- **Bot and abuse protection** (Cloudflare):
  - Turnstile check before a new session (personal links and returning participants skip it);
  - rate limits per connection and per session;
  - `robots.txt` and `noindex` (also on the Codespace server);
  - no request logging.
- **Tests.** The smoke test runs the Worker in the local Workers runtime (wrangler dev with local D1 and R2):
  - every participant and researcher route;
  - access per study;
  - the reports job;
  - the bot check;
  - rate limits;
  - that the D1 schema matches `store.py`.

  CI installs wrangler for it.

## 0.11.0 (2026-10-27) – study server

**A database, a session browser, and a researcher link per study.** The task and its data are unchanged (pizzas still
record `summary.v` 0.10.1); only the study server changed.
- **SQLite database** `server/data/study.db` (standard library `sqlite3`, WAL mode): sessions, their saved fields,
  personal links, researcher links, condition counters. Schema in CODEBOOK.md. Sessions, invites and counters saved as
  files by earlier servers are imported on the first start (the files are kept).
- **Session browser.** The researcher page filters by study, group, source, condition, where people are, what they say
  they are, start dates and id; sorts by any column; pages through 100 at a time. Reports and every export follow the
  filter: *Download for R*, *Session list (.csv)* (new), *Raw sessions (.zip)*, *Database (.sqlite)* (new; a
  consistent copy, or one study's).
- **Per-study researcher links.** Each study has its own key, which opens the researcher page limited to that study
  (sessions, reports, exports, personal links). The owner's key sees everything and can replace a study's link.
  Keys are masked in the server log, and pages send `Referrer-Policy: no-referrer`.
- **`analyse.py` reads the database** (`analyse.py study.db --study pilot-asd`).

## 0.10.1 (2026-10-27)

**The participant flow, reviewed and tightened.** Each step was measured in a browser at 1366×768 and 1280×720.
- **Coming back mid-study** (reload, closed tab, personal link reopened): no second consent. The participant returns
  to the part they were on, the follow-up keeps the build's counts, a "welcome back" note shows, and `restarts` is
  recorded (new column).
- **Every step fits the window.**
  - The pizza takes the height left below its top edge.
  - The page margins are smaller.
  - Practice, build, strong-feelings list and ingredient cards need no scrolling at 1366×768 (they needed 50–750 px
    before).
- **Compact follow-up on computers.** Answer options are rows of chips on a wider card, and About you has two columns,
  cutting its scrolling from 1,650 px to 190 px.
- **Mouse wording.** "Click" instead of "tap" and "press"; clearer practice steps for moving and resizing.
- **Researcher page.**
  - Open links sit in tidy rows with a Copy button beside each.
  - Sessions are newest first, with where each person is and the time taken.

## 0.10.0 (2026-10-26)

**Nutrition panel, nutrients of every pizza, why pieces were moved**
- **Nutrition panel.** A study setting, off by default: `nutrition_panel` in study.json, or per condition through
  `condition_settings`; `nutrition: true` in Qualtrics; a switch in the demo. It shows live energy, macros, sugars,
  saturates, fibre, salt, vitamins and minerals for the whole pizza, against reference intakes.
  - Data: USDA SR28, public domain, via `tools/build_nutrition.py` → `analysis/nutrition.json`, which the task embeds.
    Stand-ins: kangaroo → venison, pizza crust → Italian bread, red onion → onion, nori → laver.
  - Size rule: grams = standard piece grams × (drawn size)², so a tomato slice at double size weighs 4×.
  - Every pizza stores whether the panel was shown (`summary.nutrition`).
- **Nutrients of every pizza** (shown or not): `nut_*` for the whole pizza with its base, `top_kcal`, `top_grams`,
  `top_kcal_share`, `nutrition_panel`. Per topping: `grams`, `kcal`. explore.html screens them and groups by panel
  shown or not.
- **Adjustments.** Every move or in-place resize of a placed piece is replayed (undos included) and classed by what it
  did:
  - symmetry: more pieces with a partner at the finished pizza's best axis or rotation, compared with 12 random moves
    of the same length;
  - otherwise grouping, spreading, spacing, unstacking, inward or outward moves, nudges, or size matching.

  New table `adjustments_long.csv`; per pizza `n_adj_*`, `adj_symmetry_excess` (a profile measure: 33 in all) and
  `adj_reasons`.
- **Faster explore.** The permutation null distributions are shared between tests (same results); 40 pizzas went from
  36 s to ~10 s.

## 0.9.0 (2026-10-26)

**Pilot studies, changes of mind, data for R**
- **Pilot studies.** `server/study.json` → `"studies"`: per-study intro, consent, completion text, groups and
  conditions (example: `pilot-asd`). Personal invite links (`/?i=…`) per study, group and recruitment source, made on
  the researcher page and downloaded as a spreadsheet with opened / finished status. An invite is the participant's id,
  so reopening it resumes the session, and unknown links are refused. Open study links (`/?study=…&group=…&source=…`).
  The researcher page, reports, R download and raw download can be filtered by study. `study` and `source` are columns
  and groupings in the analysis.
- **Changes of mind.** The log now records which pieces *Start over* removed (`clear` + ids), the topping of each
  *Undo*, and a declined *Start over* (`clearno`). The analysis replays the log piece by piece:
  - new table `removals_long.csv`;
  - per-pizza columns `n_removed_*`, `removed_list`, `revision_rate`, `dropped_list`, `n_restored`, start overs,
    moves, edits after *I'm done*, sauce/cheese changes after toppings, toppings hovered but never picked
    (`considered_list`) and `rejected_list`;
  - per-topping columns `added_pieces`, `removed_pieces`, `dropped`, `moves`, `resizes`, `considered_not_picked`;
  - `replay_matches_final` checks that the replay ends with the finished pizza.

  `revision_rate` joins the profiles (32 measures).
- **explore.html.** *Leads for a larger study* lists the largest differences, with the n per group needed for 80% power
  at the observed effect and at half of it. *Against chance* tests one group against the chance level of each systematic
  measure. Per-topping "changed mind" and "considered" rows.
- **R.** All tables use `NA` and 1/0. New `pieces_long.csv`, `variables.csv` (data dictionary) and `load_pizza.R`
  (base R: types, factor levels, labels; `pizza_wide()`). The researcher page has *Download for R*. CI checks the loader
  in R.
- **CI.** Every check is listed on the run's summary page with the face benchmark. The log and the reports built from
  simulated data are kept as run artifacts.

## 0.8.0

**Methods page, count-based symmetry, desktop only, new toppings**
- **Methods page** (`analysis/methods.py`, researcher page → *Methods*). Every output column and test has a formula and
  names its function and line. Worked examples are computed by the code and checked against the hand calculation. The
  smoke test fails on any undocumented column.
- **Symmetry redefined.**
  - Old: `sym_*`, a distance ratio searched every 10°, which scored a perfectly mirrored pizza 0.37 when its axis was at 45°.
  - New: `mirror_match` / `mirror_chance` / `mirror_score` and `rot_*` count the pieces whose mirror or rotated image
    lands on a piece of the same topping. The best axis is searched to 0.25°, and the count is compared against random
    layouts. `pieces_long` marks each piece's partner.
- **Desktop and laptop only.** Phones and tablets get a notice and no data is recorded (`desktopOnly`). The tray has
  4 columns on computers.
- **Toppings.** Added tuna (common), kangaroo (exotic meat) and fig (sweet-savoury). Pear left the default tray, which
  now has 20 toppings.

## 0.7.0

**Exploratory study**
- An "About you" card ends the follow-up. It asks:
  - self-described neurotype, and for autism and ADHD whether it is formally diagnosed, self-identified or awaiting
    assessment;
  - eating history and diet;
  - two 1-7 self-ratings, age band and gender.

  From these the analysis derives `neurotype` (AuDHD / Autistic / ADHD / Other ND / Not ND).
- **Movement of every drag** (event field 10): path, straightness, pauses, dwell, hold, edge crossings. Columns `mv_*`.
- **explore.html.** Every measure is compared across every grouping (Cliff's δ, bootstrap CI, Mann-Whitney or
  permutation p, BH q), with correlations with the self-ratings and `--covariates`, a correlation map, and clusters ×
  groups. `--group` takes several columns.

## 0.6.0

**Face detection**
- Touching pieces merge into features. Eyes can have pupils, be heaps, or be two different toppings. Mouths can be
  rows of mixed toppings. Eyebrows and cheeks count as part of the face.
- `tests/face_benchmark.py` finds 81% of faces and flags 1.5% of non-faces (was 61% / 1.2%). `preview.js` runs the same
  detector, checked by the smoke test.

## 0.5.0

**Strong-feelings follow-up; researcher page fixes**
- The default follow-up is one list ("strong feelings about any of these?"), then five ASD/ADHD/AuDHD-relevant
  questions per ingredient tapped: feeling, sensory reasons, safe food, sameness, craving. The old ratings remain as
  `style: 'ratings'`.
- One button per step: the task's own button moves the survey on.
- The researcher page works inside the codespace preview: the key is in every link, and reports rebuild on demand.

## 0.4.0

**Study server and stand-alone repository**
- `server/server.py`: participant page, saving as people go, a researcher page with reports and a zip download, and a
  one-click Codespace with fixed links.
- Profiles and clusters (Ward, silhouette, PCA), face and crust/border analysis, size matching, time to completion.

## 0.3.0

**Hold-to-resize pulse; diet classes, normality, dashboard**
- Holding a piece makes its size pulse between 0.5× and 2.5×.
- Diet class of each pizza, normality against a reference distribution, the data dashboard and the demo's captured-data
  preview.

## 0.2.0

**Symmetry and contact**
- No-sauce option.
- Contact and stacking of pieces; symmetry drawn on every pizza.

## 0.1.0

**First version**
- Practice → build → follow-up for Qualtrics (embedded data). Records ingredients, quantities, positions, order and
  timings.
- Analysis of variety, avoidance, symmetry/clustering and norms.
