// The pizza study on Cloudflare: one Worker serves the participant page, saving, and the researcher page, at one
// address. The same behaviour as server/server.py (the Python study server), with these differences:
// - sessions live in D1 (env.DB, the schema of server/store.py);
// - the reports, the R download, the raw sessions and the database copy are built by a GitHub Actions job
//   (.github/workflows/reports.yml -> tools/cloud_sync.py) and kept in R2 (env.FILES), one set per study and one for
//   all studies; this Worker serves them and asks GitHub to build them on "Build reports" (or, with REPORTS_AUTO, when sessions finish).
// Static files (index.html = server/participate.html, pizza-builder.js) are in ./public (env.ASSETS).
import { Store, STAGES, ACTIVITY, ANALYSIS, now, randomToken, storageUsed, fileSizes, countOp, opsThisMonth } from './store.js';
import { adminState, deniedPage, notBuilt, syntheticN, ALL_KEY } from './admin.js';
import ADMIN_HTML from '../../server/admin.html';      // the researcher page, shared with server/server.py
import { STUDY_RE, STUDY_KEYS, FILTER_KEYS, SYNTHETIC_CHOICES, loadStudy, studies, scopeName, setOverrides, overrides, fileSettings } from './config.js';
import * as ovr from './settings.js';
import { Router } from './router.js';

const PID_RE = /^[A-Za-z0-9_-]{4,64}$/;
const MAX_BODY = 2_000_000;

// A per-session ownership token: HMAC(ADMIN_KEY, "pzb1:" + pid), base64url, first 24 chars. Stateless, so it costs one
// HMAC and no database read. The participant's page keeps it beside the pid (sessionStorage) and sends it to resume a
// session with its content or to save to it; an invite session needs none (its pid is itself a 30^8 secret). Without
// it, knowing only a participant id (e.g. a Prolific id) tells nobody that id's progress and lets nobody overwrite it.
let HMAC_KEY = null, HMAC_FOR = null;
async function sessionToken(env, pid) {
  const secret = env.ADMIN_KEY || '';
  if (HMAC_FOR !== secret) {
    HMAC_KEY = await crypto.subtle.importKey('raw', new TextEncoder().encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
    HMAC_FOR = secret;
  }
  const sig = new Uint8Array(await crypto.subtle.sign('HMAC', HMAC_KEY, new TextEncoder().encode('pzb1:' + pid)));
  let s = '';
  for (let i = 0; i < sig.length; i++) s += String.fromCharCode(sig[i]);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '').slice(0, 24);
}
// R2 is the only part that bills by use (Workers and D1 on the free plan just stop at their limits): the Worker keeps
// R2 under its free tier (10 GB stored, 1 million writes and 10 million reads a month) with HARD CAPS. The vars
// R2_LIMIT_BYTES, R2_WRITES_PER_MONTH and R2_READS_PER_MONTH can only lower them. If the counters cannot be read or
// written (e.g. D1 is at its own daily limit), the R2 operation does not happen: the caps fail closed.
const CAPS = { bytes: 8e9, writes: 800000, reads: 8000000, db: 450e6 };   // db: D1's size (free plan maximum 500 MB)
export { ghToken };
export function limits(env) {
  const n = (v, cap) => Math.min(cap, Number.isFinite(+v) && +v > 0 ? +v : cap);
  return { bytes: n(env.R2_LIMIT_BYTES, CAPS.bytes), writes: n(env.R2_WRITES_PER_MONTH, CAPS.writes), reads: n(env.R2_READS_PER_MONTH, CAPS.reads),
    db: n(env.D1_LIMIT_BYTES, CAPS.db) };
}

function ghToken(env) {
  // the GitHub token, under whichever name it was saved (deploy secret, or added in the Cloudflare dashboard)
  return env.GITHUB_TOKEN || env.PIZZA_GITHUB_TOKEN || env.PIZZA_GITHUB_TOKEN_PIZZA || '';
}

async function dispatchBuild(env, wait, only = '') {
  // asks GitHub to run the reports job (needs the GITHUB_TOKEN secret); true when GitHub accepted. It builds only the
  // studies whose sessions changed (a full rebuild: Actions -> reports -> Run workflow with force). wait: first wait
  // for 5 quiet minutes after the last save (automatic builds).
  const r = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/reports.yml/dispatches`, {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + ghToken(env), Accept: 'application/vnd.github+json', 'User-Agent': 'pizza-study-worker',
      'Content-Type': 'application/json' },
    body: JSON.stringify({ ref: env.GITHUB_BRANCH || 'main', inputs: { force: 'false', wait: wait ? 'true' : 'false', only } }),
  });
  return r.ok;
}


function headers(ctype, extra = {}) {
  return { 'Content-Type': ctype, 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer',
    'X-Robots-Tag': 'noindex, nofollow', ...extra };
}
const ROBOTS = 'User-agent: *\nDisallow: /\n';     // nothing here is for search engines

async function limited(limiter, key) {
  // Cloudflare's rate limiting (wrangler.json -> ratelimits); true when this key went over its limit
  if (!limiter || !key) return false;
  try { return !(await limiter.limit({ key })).success; } catch (e) { return false; }
}

async function turnstileOk(env, token, ip) {
  // Cloudflare Turnstile: the participant page's invisible "are you a person" check
  if (!token) return false;
  try {
    const r = await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', {
      method: 'POST', body: new URLSearchParams({ secret: env.TURNSTILE_SECRET, response: token, remoteip: ip || '' }),
    });
    return r.ok && (await r.json()).success === true;
  } catch (e) {
    return false;
  }
}
const html = (body, code = 200) => new Response(body, { status: code, headers: headers('text/html; charset=utf-8') });
const json = (obj, code = 200) => new Response(JSON.stringify(obj), { status: code, headers: headers('application/json') });
const text = (body, code = 200) => new Response(body, { status: code, headers: headers('text/plain; charset=utf-8') });

function sameKey(a, b) {
  // constant-time comparison of two keys
  if (typeof a !== 'string' || typeof b !== 'string' || !b) return false;
  const x = new TextEncoder().encode(a), y = new TextEncoder().encode(b);
  let d = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) d |= (x[i] || 0) ^ (y[i] || 0);
  return d === 0;
}

function stamp() {
  return new Date().toISOString().slice(0, 16).replace(/[-:]/g, '').replace('T', '-');
}

export function filterSlug(f) {
  return f.study === null || f.study === undefined ? '' : (f.study || 'main');
}

function csvCell(v) {
  const s = v === null || v === undefined ? '' : String(v);
  return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}
const csvRow = (cells) => cells.map(csvCell).join(',') + '\r\n';

export function warsaw(t) {
  // a stored UTC time ('2026-11-10T13:35:12Z') as Warsaw time ('2026-11-10 14:35:12'): CET (UTC+1), CEST (UTC+2) from
  // the last Sunday of March to the last Sunday of October, 01:00 UTC (the EU rule; same as warsaw() in server.py)
  const u = Date.parse(String(t).slice(0, 19) + 'Z');
  if (Number.isNaN(u)) return null;
  const y = new Date(u).getUTCFullYear();
  const lastSunday = (m) => { const d = new Date(Date.UTC(y, m + 1, 0, 1)); return d.getTime() - d.getUTCDay() * 86400000; };
  const summer = u >= lastSunday(2) && u < lastSunday(9);
  return new Date(u + (summer ? 2 : 1) * 3600000).toISOString().slice(0, 19).replace('T', ' ');
}
const SESSION_CSV = ['pid', 'study', 'grp', 'source', 'invite', 'cond', 'stage', 'started', 'updated', 'finished', 'started_warsaw', 'finished_warsaw',
  'seconds', 'restarts', 'consent', 'n_pieces', 'neuro', 'status', 'analysis', 'inclusion', 'browser', 'os', 'tz', 'browser_flags', 'translated', 'save_fails', 'n_client_errors'];
function sessionCsvRow(r0) {
  // one row of the session list download (as server.py session_csv_row): times in UTC as stored, and in Warsaw time
  const r = { ...r0, started_warsaw: r0.started ? warsaw(r0.started) : null, finished_warsaw: r0.finished ? warsaw(r0.finished) : null };
  try { r.n_client_errors = JSON.parse(r0.client_errors || '[]').length; } catch (e) { r.n_client_errors = null; }
  return SESSION_CSV.map((c) => (c === 'study' && !r[c] ? 'main' : c === 'inclusion' && !r[c] ? 'auto' : r[c] === null || r[c] === undefined ? 'NA' : r[c]));
}

class Request_ {
  constructor(request, env, ctx) {
    this.req = request;
    this.env = env;
    this.ctx = ctx;
    this.url = new URL(request.url);
    this.store = new Router(env);          // the database of each study (router.js: one D1 per project, the main one by default)
  }

  arg(k, d = '') {
    const v = this.url.searchParams.get(k);
    return v === null ? d : v;
  }

  ip() {
    return this.req.headers.get('CF-Connecting-IP') || '';
  }

  base() {
    return this.env.SITE_URL || this.url.origin;
  }

  async scope() {
    const key = this.arg('key');
    if (!key) return null;
    if (sameKey(key, this.env.ADMIN_KEY)) return ['owner', null];
    const sid = await this.store.studyForKey(key);
    if (sid === ALL_KEY) return ['all', null];         // the researcher link for all studies: sees every study, manages no links
    return sid === null ? null : ['study', sid];
  }

  filters(scope) {
    const f = {};
    for (const k of FILTER_KEYS) f[k] = this.arg(k).trim().slice(0, k === 'pids' ? 3000 : 80);
    if (scope[0] === 'study') f.study = scope[1];
    else if (f.study === '' || f.study === 'all' || !(f.study === 'main' || STUDY_RE.test(f.study))) f.study = null;
    else f.study = f.study === 'main' ? '' : f.study;
    if (!STAGES.includes(f.stage) && !ACTIVITY.includes(f.stage) && !ANALYSIS.includes(f.stage)) f.stage = '';
    for (const k of ['since', 'until']) if (!/^\d{4}-\d\d-\d\d$/.test(f[k])) f[k] = '';
    return f;
  }

  qs(f, extra = {}, owner = true) {
    const d = new URLSearchParams({ key: this.arg('key') });
    for (const k of FILTER_KEYS) {
      const v = f[k];
      if (k === 'study') { if (v !== null && v !== undefined && owner) d.set('study', v || 'main'); } else if (v) d.set(k, v);
    }
    for (const [k, v] of Object.entries(extra)) if (v !== null && v !== undefined && v !== '') d.set(k, String(v));
    return d.toString();
  }

  download(body, ctype, name) {
    return new Response(body, { headers: headers(ctype, { 'Content-Disposition': `attachment; filename="${name}"` }) });
  }

  resolve(invite, study) {
    return (async () => {
      if (invite) {
        const inv = await this.store.invite(invite);
        return inv ? [inv.study, inv, null] : ['', null, 'This personal link is not valid. Please check that you copied all of it.'];
      }
      if (study && !studies().includes(study)) return ['', null, 'This study link is not valid. Please check that you copied all of it.'];
      return [study || '', null, null];
    })();
  }

  async start() {
    const g = (k) => this.arg(k);
    let [study, inv, err] = await this.resolve(g('i'), g('study'));
    if (err) return json({ error: err });
    let pid = g('pid') || g('PROLIFIC_PID'), group = g('group'), source = g('source'), cond = g('cond');
    if (inv) [pid, group, source] = [g('i'), inv.grp, inv.source];
    pid = pid && PID_RE.test(pid) ? pid : 'P' + randomToken(4, '0123456789abcdef') + randomToken(4, '0123456789abcdef');
    let rec = await this.store.get(pid);
    if (rec && !inv && (rec.study || '') !== study) {           // an id from another study: start afresh
      pid = 'P' + randomToken(8, '0123456789abcdef');
      rec = null;
    }
    if (!rec && !inv && this.env.TURNSTILE_SECRET && this.env.TURNSTILE_SITE_KEY && !(await turnstileOk(this.env, g('ts'), this.ip()))) {
      return json({ verify: this.env.TURNSTILE_SITE_KEY });        // a new session needs the person check first
    }
    if (!rec && !this.store.of(study)) {
      return json({ error: 'This study is not taking new participants at the moment. Thank you for your interest.' });   // its database is not deployed yet
    }
    if (!rec && (await this.store.size(study)) > limits(this.env).db) {
      return json({ error: 'This study is not taking new participants at the moment. Thank you for your interest.' });   // the data cap
    }
    let created = false;
    if (!rec) {
      const conds = loadStudy(study).conditions || [];
      if (!cond && conds.length) cond = await this.store.nextCondition(study, conds);
      await this.store.create(pid, study, group || '', source || '', inv ? g('i') : '', cond || '');
      rec = await this.store.get(pid);
      created = true;
    }
    // the caller owns this session when they just created it, when it is an invite session (its pid is the secret), or
    // when they present its token. Otherwise an existing id is answered like a fresh start: its progress stays hidden.
    const tok = await sessionToken(this.env, rec.pid);
    const authed = created || !!rec.invite || (g('rt') ? sameKey(g('rt'), tok) : false);
    if (!authed) {
      return json({ pid: rec.pid, cond: rec.cond || '', stage: 'intro', counts: '', restarts: '0', answered: false, rt: tok });
    }
    return json({ pid: rec.pid, cond: rec.cond || '', stage: rec.stage || 'intro', counts: rec.pz_counts || '', restarts: String(rec.restarts || 0),
      answered: !!rec.pzf_data, rt: tok, completion_redirect: loadStudy(study).completion_redirect || '' });   // answered: the questions (wherever they came)
  }

  async save() {
    const n = parseInt(this.req.headers.get('Content-Length') || '0', 10);
    if (n > MAX_BODY) return json({ ok: false }, 400);
    let body;
    try { body = JSON.parse(await this.req.text()); } catch (e) { body = null; }
    if (!body || typeof body !== 'object' || !body.fields || typeof body.fields !== 'object') return json({ ok: false }, 400);
    if (!PID_RE.test(body.pid || '')) return json({ ok: false }, 404);
    if (await limited(this.env.SAVE_LIMIT, body.pid)) return json({ ok: false }, 429);   // a session saves about once a second at most
    // only the session's owner may write to it: an invite session (pid is the secret) or the token from /api/start.
    // One HMAC, no extra database read (store.save already fetches the row and checks the invite column).
    const res = await this.store.save(body.pid, body.fields, body.stage, { rt: body.rt || '', expected: await sessionToken(this.env, body.pid) });
    if (res.denied) return json({ ok: false }, 403);
    if (res.finishedNow) this.ctx.waitUntil(this.queueBuild());   // the data is the trigger: no schedules, no polling here
    return json({ ok: res.ok }, res.ok ? 200 : 404);
  }

  async queueBuild(why = 'A session finished') {
    // only with automatic reports switched on (REPORTS_AUTO = 1, cloudflare/README.md); by default the reports are
    // built when a researcher presses "Build reports", so nothing runs between visits
    if (this.env.REPORTS_AUTO !== '1') return;
    // a session finished: queue one reports build on GitHub, unless one is already queued or waiting (it will include
    // this session: it waits for 5 quiet minutes after the last save before building). One D1 read and, at most, one
    // request to GitHub per finished session; nothing else runs on Cloudflare.
    if (!ghToken(this.env) || !this.env.GITHUB_REPO) return;
    let st = {};
    try { st = JSON.parse((await this.store.meta('reports_status')) || '{}'); } catch (e) { st = {}; }
    if (['queued', 'waiting'].includes(st.state) && Date.now() - Date.parse(st.updated) < 40 * 60 * 1000) return;
    const t = new Date().toISOString().slice(0, 19) + 'Z';
    st = { ...st, state: 'queued', updated: t, step: 'Queued: ' + why.toLowerCase(), log: (st.log || []).concat([t.slice(11, 19) + '  ' + why + ': build queued.']).slice(-40) };
    await this.store.setMeta('reports_status', JSON.stringify(st));
    await dispatchBuild(this.env, true);
  }

  async requestReports(force, only = '') {
    // "Build reports": marks a build as wanted (shown on the page until it is done) and, with the GitHub token, asks
    // GitHub to start it at once. The job analyses the studies whose sessions changed since the last build; from a
    // study's page (only = its id, 'main' or 'all') that study only.
    if (force) await this.store.setMeta('reports_wanted', new Date().toISOString().slice(0, 19) + 'Z');
    if (!ghToken(this.env) || !this.env.GITHUB_REPO) {
      return 'Build requested, but the site cannot start GitHub without the PIZZA_GITHUB_TOKEN secret (cloudflare/README.md). '
        + 'It runs at the next build: start one from GitHub, Actions -> reports -> Run workflow.';
    }
    await this.store.setMeta('reports_requested', String(Date.now()));
    return (await dispatchBuild(this.env, false, only)) ? 'Build started on GitHub' + (only && only !== 'all' ? ' for this study only' : '') + '; its progress shows here.'
      : 'GitHub refused to start the rebuild: check the GitHub token (PIZZA_GITHUB_TOKEN, cloudflare/README.md).';
  }

  async r2get(key) {
    // an R2 read, counted; refused (null) once the month's reads reach the limit
    if ((await countOp(this.env.DB, 'reads')) > limits(this.env).reads) return null;
    return this.env.FILES.get(key);
  }

  async r2put(key) {
    // an R2 write from the reports job: refused when it would take storage or the month's writes over the limit
    const lim = limits(this.env);
    const size = parseInt(this.req.headers.get('Content-Length') || '', 10);
    if (!Number.isFinite(size) || size < 0) return json({ ok: false, error: 'Content-Length is required.' }, 411);
    const { used } = await storageUsed(this.env.DB);
    const old = (await this.env.DB.prepare('SELECT size FROM files WHERE key = ?').bind(key).first()) || { size: 0 };
    if (used - old.size + size > lim.bytes) {
      return json({ ok: false, error: `Storage limit: ${key} (${size} bytes) would take R2 storage to ${used - old.size + size} bytes, over the limit of ${lim.bytes}.` }, 507);
    }
    if ((await countOp(this.env.DB, 'writes')) > lim.writes) return json({ ok: false, error: `This month's R2 writes reached the limit of ${lim.writes}.` }, 507);
    // the size is recorded before the upload (the larger of old and new until it is done), so storage is never undercounted
    await this.env.DB.prepare('INSERT OR REPLACE INTO files VALUES (?, ?, ?)').bind(key, Math.max(size, old.size), new Date().toISOString().slice(0, 19) + 'Z').run();
    await this.env.FILES.put(key, this.req.body);
    await this.env.DB.prepare('UPDATE files SET size = ? WHERE key = ?').bind(size, key).run();
    return json({ ok: true });
  }

  async dbSize() {
    // the D1 database's size in bytes (every D1 result reports it)
    const r = await this.env.DB.prepare('SELECT 1').run();
    return (r.meta && r.meta.size_after) || 0;
  }

  async storageInfo() {
    return { ...(await storageUsed(this.env.DB)), ...(await opsThisMonth(this.env.DB)), db: await this.dbSize(), limits: limits(this.env) };
  }

  async builtInfo(scope) {
    const o = await this.r2get(`reports/${scope}/.built`);
    if (!o) return null;
    try { return JSON.parse(await o.text()); } catch (e) { return null; }
  }

  async fileFromR2(key, name, ctype, f, scope, missing, gzipped = false) {
    const o = await this.r2get(key);
    if (!o) return this.back(f, missing, scope);
    if (!gzipped) return this.download(o.body, ctype, name);
    // stored compressed (to save storage); the browser unpacks it while downloading
    return new Response(o.body, { encodeBody: 'manual', headers: headers(ctype, { 'Content-Encoding': 'gzip', 'Content-Disposition': `attachment; filename="${name}"` }) });
  }

  async admin() {
    const route = this.url.pathname;
    const scope = await this.scope();
    if (!scope) {
      // only wrong keys are rate-limited (against guessing); a valid key's requests (the reports job makes hundreds) are not
      if (await limited(this.env.ADMIN_LIMIT, this.ip())) return text('Too many requests: wait a minute.', 429);
      return html(deniedPage(), 403);
    }
    const owner = scope[0] === 'owner';
    if (this.req.method === 'PUT' || route === '/admin/signatures' || route === '/admin/storage' || route === '/admin/status' || route === '/admin/synthetic-sync'
        || route.startsWith('/admin/export') || route.startsWith('/admin/files/')) {
      if (!owner) return text('Not found', 404);
      return this.machine(route);
    }
    const f = this.filters(scope);
    const sc = scopeName(f);
    const st = this.store;
    if (this.req.method === 'POST') return this.post(route, scope, f);
    if (route === '/admin') return html(ADMIN_HTML);
    if (route === '/admin/api/state') return json(await adminState(this, scope, f));
    if (route === '/admin/api/settings') {
      // the Settings tab: what is set where, and what is in force (server.py settings_view)
      let sid = ['', 'main'].includes(this.arg('study')) ? '' : this.arg('study');
      if (scope[0] === 'study') sid = scope[1];
      if (sid && !studies().includes(sid)) return json({ error: 'no such study' }, 404);
      const log = async (k) => { try { const v = JSON.parse((await st.meta('setlog:' + k)) || '[]'); return Array.isArray(v) ? v : []; } catch (e) { return []; } };
      return json({ ...settingsView(scope, sid), log: (await log('*')).concat(sid ? await log(sid) : []) });
    }
    if (route === '/admin/api/session') {
      // one session with every field (the Sessions tab's session panel); a study's researchers see their own study only
      const rec = await st.get(this.arg('pid'));
      if (!rec || (scope[0] === 'study' && (rec.study || '') !== scope[1])) return json({ error: 'no such session' }, 404);
      const { rows } = await st.query({ study: rec.study || '', pids: rec.pid }, 'started', true, 1, 0);
      return json({ record: rec, row: rows[0] || {} });
    }
    if (route === '/admin/api/sessions') {
      const page = Math.max(1, parseInt(this.arg('page', '1'), 10) || 1);
      const { rows, total, done, folded } = await st.query(f, this.arg('sort', 'started'), this.arg('dir', 'desc') !== 'asc', 100, (page - 1) * 100, this.arg('flat') !== '1', this.arg('thumbs') === '1');
      return json({ rows, total, done, folded, page, pages: Math.max(1, Math.ceil(total / 100)) });
    }
    if (route === '/admin/sessions.csv') {
      const { rows } = await st.query(f, this.arg('sort', 'started'), this.arg('dir', 'desc') !== 'asc', 1e9);
      let out = csvRow(SESSION_CSV.map((c) => (c === 'grp' ? 'group' : c)));
      for (const r of rows) out += csvRow(sessionCsvRow(r));
      return this.download(out, 'text/csv; charset=utf-8', `sessions-${filterSlug(f) || 'all'}-${stamp()}.csv`);
    }
    if (route === '/admin/invites.csv') {
      let out = '﻿' + csvRow(['invite', 'link', 'study', 'group', 'source', 'note', 'created', 'status', 'started', 'last_saved']);
      for (const inv of await st.invites(f.study)) {
        const status = inv.stage === 'done' ? 'finished' : inv.stage ? 'started' : 'not opened';
        out += csvRow([inv.token, this.base() + '/?i=' + inv.token, inv.study || 'main', inv.grp, inv.source, inv.note, inv.created, status, inv.started || '', inv.updated || '']);
      }
      return this.download(out, 'text/csv; charset=utf-8', `invite-links-${filterSlug(f) || 'all'}-${stamp()}.csv`);
    }
    const missing = 'Not built yet: press "Build reports" above; the bar shows the progress.';
    if (route === '/admin/r.zip') return this.fileFromR2(`exports/${sc}/pizza-data-R.zip`, `pizza-data-R-${sc}-${stamp()}.zip`, 'application/zip', f, scope, missing);
    if (route === '/admin/data.zip') return this.fileFromR2(`exports/${sc}/sessions.zip`, `pizza-sessions-${sc}-${stamp()}.zip`, 'application/zip', f, scope, missing);
    if (route === '/admin/database.sqlite') return this.fileFromR2(`exports/${sc}/study.sqlite.gz`, `pizza-study-${sc}-${stamp()}.sqlite`, 'application/vnd.sqlite3', f, scope, missing, true);
    if (route === '/admin/methods') {
      const o = await this.r2get('methods.html');
      return html(o ? await o.text() : notBuilt(missing));
    }
    const m = route.match(/^\/admin\/reports\/([A-Za-z0-9_-][A-Za-z0-9_.-]*)$/);
    if (m) {
      const o = await this.r2get(`reports/${sc}/${m[1]}`);
      if (!o) return html(notBuilt(missing));
      if (m[1].endsWith('.html')) return html(await o.text());
      return new Response(o.body, { headers: headers('text/csv; charset=utf-8') });
    }
    return text('Not found', 404);
  }

  async post(route, scope, f) {
    let msg = '';
    if (route === '/admin/api/settings') {
      // the Settings tab: save the changes of one layer ('*' = every study, or a study id) after checking them
      let body = null;
      try { body = JSON.parse((await this.req.text()).slice(0, 100000)); } catch (e) { body = null; }
      const where = body && body.scope, changes = body && body.settings;
      const fail = (p) => json({ ok: false, problems: [p] }, 400);
      if (where === '*') { if (!['owner', 'all'].includes(scope[0])) return fail('only the owner changes the settings of every study'); }
      else if (typeof where !== 'string' || !studies().includes(where) || (scope[0] === 'study' && scope[1] !== where)) return fail('no such study');
      if (!changes || typeof changes !== 'object' || Array.isArray(changes)) return fail('no settings sent');
      const clean = Object.fromEntries(Object.entries(changes).filter(([, v]) => v !== null && v !== undefined));
      const base = loadStudy(where === '*' ? '' : where, false);
      const conds = clean.conditions || ovr.apply(base, where === '*' ? {} : overrides('*')).conditions || [];
      const probs = ovr.problems(clean, conds);
      if (probs.length) return json({ ok: false, problems: probs }, 400);
      const before = overrides(where);
      if (JSON.stringify(sortKeys(before)) !== JSON.stringify(sortKeys(clean))) {
        // the history of the changes (when, who, what, why): a protocol record (server.py save_settings)
        let log = [];
        try { log = JSON.parse((await this.store.meta('setlog:' + where)) || '[]'); if (!Array.isArray(log)) log = []; } catch (e) { log = []; }
        log.push({ t: now(), layer: where, by: scope[0], reason: String((body && typeof body.reason === 'string' && body.reason) || '').trim().slice(0, 300), before, after: clean });
        await this.store.setMeta('setlog:' + where, JSON.stringify(log.slice(-SETTINGS_LOG_MAX)));
      }
      await this.store.setMeta('settings:' + where, JSON.stringify(clean));
      return json({ ok: true });
    }
    if (route === '/admin/api/synthetic') {
      // a test study's synthetic sessions: how many. Saved now; the next build adds or removes them and rebuilds
      const form = Object.fromEntries(new URLSearchParams((await this.req.text()).slice(0, 2000)));
      const sid = form.study || '', n = parseInt(form.n, 10);
      const ok = studies().includes(sid) && !!loadStudy(sid).synthetic && SYNTHETIC_CHOICES.includes(n) && (scope[0] !== 'study' || scope[1] === sid);
      if (ok) {
        await this.store.setMeta('synthetic_n:' + sid, String(n));
        await this.store.setMeta('synthetic_at:' + sid, now());
        if (form.build) await this.requestReports(true);
      }
      return json({ ok }, ok ? 200 : 404);
    }
    if (route === '/admin/api/inclusion') {
      // the Sessions tab: analyse this session or not. The choice counts as new data (signatures), so the reports show
      // as out of date until the next build; with automatic reports, one build is queued (several choices = one build).
      const form = Object.fromEntries(new URLSearchParams((await this.req.text()).slice(0, 2000)));
      const ok = await this.store.setInclusion(form.pid || '', form.value || '', scope[0] === 'study' ? scope[1] : null);
      if (ok) await this.queueBuild('Inclusion changed');
      return json({ ok }, ok ? 200 : 404);
    }
    const form = route === '/admin/reports' ? {} : Object.fromEntries(new URLSearchParams((await this.req.text()).slice(0, 10000)));
    if (route === '/admin/reports') {
      msg = await this.requestReports(true, scopeName(f));
    } else if (route === '/admin/invites') {
      let sid = form.study === 'main' ? '' : (form.study || '');
      if (scope[0] === 'study') sid = scope[1];               // a study's researchers make links for their study only
      const count = Math.max(0, Math.min(500, parseInt(form.count || '0', 10) || 0));
      if (sid && !studies().includes(sid)) msg = `Unknown study ${sid}: add it to "studies" in server/study.json first.`;
      else if (!count) msg = 'Say how many links to make (1-500).';
      else {
        await this.store.createInvites(sid, (form.group || '').trim(), (form.source || '').trim(), (form.note || '').trim(), count);
        msg = `Made ${count} personal link${count === 1 ? '' : 's'} for ${sid || 'the main study'}. Download them with "Personal links (.csv)".`;
      }
    } else if (route === '/admin/study-key' && scope[0] === 'owner') {
      const sid = form.study === 'all' ? ALL_KEY : form.study === 'main' ? '' : (form.study || '');
      await this.store.resetStudyKey(sid);
      msg = `Made a new researcher link for ${sid === ALL_KEY ? 'all studies' : sid || 'the main study'}: the old one no longer works.`;
    } else {
      return text('Not found', 404);
    }
    // redirect so that reloading the page does not repeat the action
    return this.back(f, msg, scope);
  }

  back(f, msg, scope) {
    // back to the researcher page (same study and tab) with a message
    const tab = /^[a-z]{1,20}$/.test(this.arg('tab')) ? '#' + this.arg('tab') : '';
    return new Response('', { status: 303, headers: headers('text/plain', { Location: '/admin?' + this.qs(f, { msg }, scope[0] !== 'study') + tab }) });
  }

  async machine(route) {
    // owner-only routes for the reports job (tools/cloud_sync.py): what changed, the data, and storing the results
    if (route === '/admin/signatures') {
      const synthetic = {};
      for (const sid of studies()) if (loadStudy(sid).synthetic) synthetic[sid] = { n: await syntheticN(this.store, sid), version: await this.store.meta('synthetic_version:' + sid) };
      return json({ signatures: await this.store.signatures(), studies: studies(), wanted: await this.store.meta('reports_wanted'), synthetic });
    }
    if (route === '/admin/synthetic-sync' && this.req.method === 'POST') {
      // the reports job brings a test study's synthetic sessions to the chosen number (body: {study, add: [...], keep})
      let b;
      try { b = JSON.parse(await this.req.text()); } catch (e) { return json({ ok: false }, 400); }
      if (!loadStudy(b.study).synthetic || !studies().includes(b.study) || !Array.isArray(b.add) || b.add.length > 60) return json({ ok: false }, 400);
      return json({ ok: true, stored: await this.store.syncSynthetic(b.study, b.add, Math.max(0, parseInt(b.keep, 10) || 0), b.version) });
    }
    if (route === '/admin/status' && this.req.method === 'POST') {
      // progress of the reports job, shown on the researcher page: {state: running|done|failed, line, run_url}
      let b;
      try { b = JSON.parse((await this.req.text()).slice(0, 4000)); } catch (e) { return json({ ok: false }, 400); }
      const t = new Date().toISOString().slice(0, 19) + 'Z';
      let st = {};
      try { st = JSON.parse((await this.store.meta('reports_status')) || '{}'); } catch (e) { st = {}; }
      if (b.state === 'running' && st.state !== 'running') st = { started: t, log: (st.state === 'waiting' || st.state === 'queued') ? (st.log || []).slice(-6) : [] };
      st.state = ['waiting', 'running', 'done', 'failed'].includes(b.state) ? b.state : st.state;
      st.updated = t;
      if (b.run_url) st.run_url = String(b.run_url).slice(0, 300);
      if (b.step) st.step = String(b.step).slice(0, 200);
      if (b.line) st.log = (st.log || []).concat([t.slice(11, 19) + '  ' + String(b.line).slice(0, 300)]).slice(-40);
      await this.store.setMeta('reports_status', JSON.stringify(st));
      if (b.state === 'done' && b.clear_wanted) await this.env.DB.prepare("DELETE FROM meta WHERE k = 'reports_wanted' AND v <= ?").bind(b.clear_wanted).run();
      if (b.state === 'done' && b.built_upto) {          // what the reports now include: the minute check waits for newer saves
        await this.store.setMeta('reports_built_upto', String(b.built_upto).slice(0, 30));
      }
      return json({ ok: true });
    }
    if (route === '/admin/export') {
      const limit = Math.max(1, Math.min(200, parseInt(this.arg('limit', '25'), 10) || 25));
      return json(await this.store.exportPage(this.arg('after'), limit));
    }
    if (route === '/admin/storage') {
      return json({ ...(await this.storageInfo()), files: await fileSizes(this.env.DB) });
    }
    if (route === '/admin/export/tables') {
      return json({ invites: await this.store.table('invites'), meta: await this.store.table('meta') });
    }
    const m = route.match(/^\/admin\/files\/((?:reports|exports)\/[a-z0-9-]{1,40}\/[A-Za-z0-9_.-]{1,80}|methods\.html|state\.json)$/);
    if (!m) return text('Not found', 404);
    if (this.req.method === 'PUT') return this.r2put(m[1]);
    const o = await this.r2get(m[1]);
    return o ? new Response(o.body, { headers: headers('application/octet-stream') }) : text('Not found', 404);
  }

  async route() {
    const p = this.url.pathname;
    // the Settings tab's changes, for the routes that read the study settings (saves do not)
    if (p === '/study.json' || p === '/api/start' || p.startsWith('/admin')) setOverrides(await this.store.settingsAll());
    if (p === '/study.json') {
      const [sid] = await this.resolve(this.arg('i'), this.arg('study'));
      const s = loadStudy(sid);
      // completion_redirect is left out here (it can hold a reward/completion code): it is returned by /api/start to a
      // caller who owns the session, so the participant's page still redirects at the end
      return json(Object.fromEntries(STUDY_KEYS.filter((k) => !['conditions', 'groups', 'completion_redirect'].includes(k)).map((k) => [k, s[k] === undefined ? null : s[k]])));
    }
    if (p === '/robots.txt') return new Response(ROBOTS, { headers: headers('text/plain; charset=utf-8', { 'Cache-Control': 'public, max-age=86400' }) });
    if (p === '/api/start') {
      if (await limited(this.env.START_LIMIT, this.ip())) return json({ error: 'Too many new sessions from this connection. Please wait a minute and reload the page.' }, 429);
      return this.start();
    }
    if (p === '/api/save' && this.req.method === 'POST') return this.save();
    if (p === '/admin' || p.startsWith('/admin/')) return this.admin();
    if (p.startsWith('/api/')) return text('Not found', 404);
    const res = await this.env.ASSETS.fetch(this.req);    // index.html (the participant page), pizza-builder.js, ...
    const out = new Response(res.body, res);
    out.headers.set('X-Robots-Tag', 'noindex, nofollow');
    // the realistic look's photographs change only with a new set: let browsers keep them a day
    if (p.startsWith('/images/') && res.ok) out.headers.set('Cache-Control', 'public, max-age=86400');
    return out;
  }
}

export default {
  async fetch(request, env, ctx) {
    const r = new Request_(request, env, ctx);
    const res = await r.route();
    if (env.QUERY_COUNT !== '1') return res;
    // tests: how many D1 queries this request made (the free plan allows 50 per request; a batch counts as one)
    const out = new Response(res.body, res);
    out.headers.set('X-D1-Queries', String(r.store.count.n));
    return out;
  },
};


// the Settings tab's data: per layer, what study.json sets and what was changed here; what is in force
const SETTINGS_LOG_MAX = 200;      // changes kept per layer in the settings history (server.py SETTINGS_LOG_MAX)
function sortKeys(v) {             // the same value with its keys in order, so two settings compare by content
  if (Array.isArray(v)) return v.map(sortKeys);
  if (v && typeof v === 'object') return Object.fromEntries(Object.keys(v).sort().map((k) => [k, sortKeys(v[k])]));
  return v;
}
function settingsView(scope, sid) {
  const f = fileSettings();
  const pick = (d) => Object.fromEntries(ovr.EDITABLE.filter((k) => d[k] !== undefined).map((k) => [k, d[k]]));
  const eff = loadStudy(sid);
  return {
    study: sid || 'main', can_global: ['owner', 'all'].includes(scope[0]), editable: ovr.EDITABLE, cond_keys: ovr.COND_KEYS, choices: ovr.CHOICES,
    global: { file: pick(f), changed: overrides('*') },
    own: sid ? { file: pick((f.studies || {})[sid] || {}), changed: overrides(sid) } : null,
    effective: pick(eff), groups: eff.groups || [],
  };
}
