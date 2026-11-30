#!/usr/bin/env python3
"""Pizza study server: run the pizza task for real participants without Qualtrics, e.g. from a GitHub Codespace.

    python3 server/server.py            # then share the participant link it prints
    python3 server/server.py --links    # print the links again (e.g. in a new terminal)

Participants open the link, read the intro, consent, and do practice -> build -> ratings. Everything they do is
saved as they go into the SQLite database data/study.db (store.py), which analysis/analyse.py reads directly. The
researcher page (/admin, password printed at start) filters and sorts sessions, builds the reports and exports the
data; each study has its own researcher link that sees that study only.

Participant links can carry:  ?pid=<id>  (e.g. a Prolific ID; otherwise a random one is made)
                              &group=<label>  (e.g. ASD / NT; analyse.py can compare groups by it)
                              &cond=<condition>  (otherwise conditions from study.json are assigned in turn)

Edit study.json (next to this file) for the title, intro text, consent sentence, completion message or redirect
(e.g. a Prolific completion URL), conditions, groups (a ready-made link per group on the researcher page), and whether
to add the "typical participant" build and the "About you" questions (about_you).
Standard library only.
"""
import argparse
import base64
import csv
import hashlib
import hmac
import http.server
import io
import json
import os
import re
import secrets
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile
from html import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'analysis'))   # synthetic.py
from store import Store, SORTABLE, STAGES, ACTIVITY, ANALYSIS, STATUSES  # noqa: E402
import settings as ovr  # noqa: E402  (the Settings tab's changes to study.json)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                          # the repository root
PID_RE = re.compile(r'^[A-Za-z0-9_-]{4,64}$')
MAX_BODY = 2_000_000
LOCK = threading.Lock()
BUILD_LOCK = threading.Lock()


STUDY_RE = re.compile(r'^[a-z0-9][a-z0-9-]{0,39}$')
STUDY_KEYS = ('title', 'intro', 'consent', 'completion_message', 'completion_redirect', 'typical_build', 'about_you', 'conditions', 'groups',
              'nutrition', 'nutrition_panel', 'nutrition_show', 'nutrition_base', 'nutrition_reveal', 'condition_settings', 'synthetic',
              # a study's own flow: language, consent with yes/no, the questions at the end, the base choices, the end page
              'lang', 'consent_choice', 'decline_message', 'followup', 'sauces', 'sauce', 'cheeses', 'cheese', 'bake_picture', 'show_code', 'completion_title', 'texts', 'survey', 'survey_when',
              'look')
SYNTHETIC_CHOICES = (0, 25, 50, 100, 200, 500)        # synthetic pizzas a test study can hold (study.json "synthetic" = the default)


def synthetic_n(store, sid):
    """How many synthetic sessions a study holds: the researcher's choice, else its study.json default (0 = none)."""
    cfg = load_study(sid) if sid else {}
    if not cfg.get('synthetic'):
        return 0
    v = store.meta('synthetic_n:' + sid)
    return int(v) if v is not None and v.isdigit() else int(cfg['synthetic'])


SETTINGS_STORE = None      # the open database, for the Settings tab's changes (set by Study)


SETTINGS_LOG_MAX = 200        # changes kept per layer in the settings history


def settings_log(scope):
    """The history of the Settings tab's changes of one layer ('*' or a study id): [{t, layer, by, reason, before, after}]."""
    if SETTINGS_STORE is None:
        return []
    try:
        v = json.loads(SETTINGS_STORE.meta('setlog:' + scope) or '[]')
    except ValueError:
        return []
    return v if isinstance(v, list) else []


def overrides(scope):
    """The Settings tab's changes: scope '*' = every study, else a study id (settings.py says which keys)."""
    if SETTINGS_STORE is None:
        return {}
    try:
        v = json.loads(SETTINGS_STORE.meta('settings:' + scope) or '{}')
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def file_settings():
    try:
        with open(os.path.join(HERE, 'study.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def load_study(study_id='', changes=True):
    """study.json; with a study id, that study's settings ("studies": {id: {...}}) override the main ones. The Settings
    tab's changes (changes=True) apply on top of each layer: the global ones on the main settings, the study's on its own."""
    cfg = file_settings()
    if changes:
        cfg = ovr.apply(cfg, overrides('*'))
    if study_id:
        cfg = dict(cfg, **{k: v for k, v in (cfg.get('studies') or {}).get(study_id, {}).items() if k in STUDY_KEYS + ('description',)})
        if changes:
            cfg = ovr.apply(cfg, overrides(study_id))
    return cfg


def studies():
    """{id: settings} of the studies in study.json (the main study, id '', is always there)."""
    return {k: v for k, v in (load_study().get('studies') or {}).items() if STUDY_RE.match(k)}


class Study:
    """The study server's state: the database (store.py), reports and the Methods page, under one data folder."""
    def __init__(self, data_dir, key):
        self.data = data_dir
        self.key = key
        os.makedirs(self.data, exist_ok=True)
        self.store = Store(os.path.join(self.data, 'study.db'))
        global SETTINGS_STORE
        SETTINGS_STORE = self.store
        n = self.store.import_files(self.data)              # sessions saved as JSON files by earlier versions, once
        if n:
            print('  Imported %d earlier session%s into the database.' % (n, '' if n == 1 else 's'), flush=True)
        for sid in studies():                               # a test study's synthetic sessions (study.json "synthetic")
            if load_study(sid).get('synthetic'):
                self.store.sync_synthetic(sid, synthetic_n(self.store, sid))

    def resolve(self, invite, study):
        """(study id, invite record or None, error message or None) for a link's ?i= / ?study=."""
        if invite:
            inv = self.store.invite(invite)
            return (inv['study'], inv, None) if inv else ('', None, 'This personal link is not valid. Please check that you copied all of it.')
        if study and study not in studies():
            return '', None, 'This study link is not valid. Please check that you copied all of it.'
        return study or '', None, None

    def token(self, pid):
        """A per-session ownership token: HMAC(admin key, "pzb1:" + pid), base64url, 24 chars. Stateless (no database
        read); the participant's page keeps it beside the pid and sends it to resume with content or to save. An invite
        session needs none (its pid is itself a secret). Matches cloudflare/src/worker.js sessionToken."""
        sig = hmac.new(self.key.encode(), ('pzb1:' + (pid or '')).encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(sig).decode().rstrip('=')[:24]

    def new_session(self, pid, group, cond, invite='', study='', source=''):
        """Start (or resume) a participant: assigns a condition in turn when the study lists any. A personal invite
        link is the participant's id, so opening it again (on any device) resumes the same session. Returns
        (record, created): created is True when this call made the session (so the caller owns it)."""
        study, inv, err = self.resolve(invite, study)
        if err:
            return {'error': err}, False
        with LOCK:
            if inv:
                pid, group, source = invite, inv['grp'], inv['source']
            pid = pid if (pid and PID_RE.match(pid)) else 'P' + secrets.token_hex(4)
            rec = self.store.get(pid)
            if rec is not None and not inv and rec.get('study', '') != study:     # an id from another study: start afresh
                pid, rec = 'P' + secrets.token_hex(4), None
            created = rec is None
            if rec is None:
                conds = load_study(study).get('conditions') or []
                if not cond and conds:
                    cond = self.store.next_condition(study, conds)
                self.store.create(pid, study, group or '', source or '', invite if inv else '', cond or '')
                rec = self.store.get(pid)
            return rec, created

    def save(self, pid, fields, stage, rt=''):
        if not (pid and PID_RE.match(pid)):
            return False
        return self.store.save(pid, fields, stage, {'rt': rt or '', 'expected': self.token(pid)})

    def methods_page(self):
        """The Methods page, rebuilt whenever the analysis code is newer than the last copy."""
        path = os.path.join(self.data, 'methods.html')
        src = [os.path.join(ROOT, 'analysis', f) for f in ('analyse.py', 'methods.py')]
        if not os.path.exists(path) or os.path.getmtime(path) < max(os.path.getmtime(f) for f in src):
            with BUILD_LOCK:
                r = subprocess.run([sys.executable, src[1], path], capture_output=True, text=True, timeout=300)
            if r.returncode != 0:
                return '<!doctype html><body><h1>Methods</h1><pre>%s</pre></body>' % escape((r.stderr or r.stdout)[-3000:])
        with open(path, encoding='utf-8') as f:
            return f.read()

    def reports_dir(self, f):
        """Reports are kept per filter: data/reports (everything), data/reports-<study>, or data/reports-<hash> for
        any other filter of the session list."""
        sig = filter_slug(f)
        return os.path.join(self.data, 'reports' + ('-' + sig if sig else ''))

    def build_reports(self, f, force=False):
        """Runs the analysis on the sessions matching the filter. Skipped when none of them changed since the last
        build. Returns (built: bool, message)."""
        out = self.reports_dir(f)
        sig = self.store.signature(f)
        if sig.startswith('0|'):
            return False, 'No sessions match.'
        stamp = os.path.join(out, '.built')
        try:
            with open(stamp, encoding='utf-8') as fh:
                old = fh.read().split('\n')[1]
        except (OSError, IndexError):
            old = None
        if not force and old == sig + '|' + ANALYSIS_CODE:      # same sessions, same analysis code: nothing to do
            return False, ''
        with BUILD_LOCK:
            tmp, src = out + '.new', out + '.in'
            for d in (tmp, src):
                shutil.rmtree(d, ignore_errors=True)
            os.makedirs(src)
            files = []
            for rec in self.store.records(f):                 # the matching sessions, as the analysis reads them
                path = os.path.join(src, rec['pid'] + '.json')
                with open(path, 'w', encoding='utf-8') as fh:
                    json.dump(rec, fh)
                files.append(path)
            try:
                r = subprocess.run([sys.executable, os.path.join(ROOT, 'analysis', 'analyse.py')] + files + ['--out', tmp],
                                   capture_output=True, text=True, timeout=1800)
            except subprocess.TimeoutExpired:
                return False, 'The analysis took longer than 30 minutes and was stopped.'
            finally:
                shutil.rmtree(src, ignore_errors=True)
            if r.returncode != 0 or not os.path.exists(os.path.join(tmp, 'participants.csv')):
                err = (r.stderr or r.stdout).strip()
                if 'No pizza fields found' in err:
                    return False, 'No finished pizzas yet among these sessions: reports need at least one participant who has built a pizza.'
                return False, 'The analysis failed:\n' + err[-1500:]
            shutil.rmtree(out, ignore_errors=True)
            os.replace(tmp, out)                          # swap in the new reports only when they are complete
            with open(stamp, 'w', encoding='utf-8') as fh:
                fh.write(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()) + '\n' + sig + '|' + ANALYSIS_CODE)
            return True, r.stdout.strip().split('\n')[-1]

    def reports_info(self, f):
        try:
            with open(os.path.join(self.reports_dir(f), '.built'), encoding='utf-8') as fh:
                when = fh.read().split('\n')[0]
        except OSError:
            return None
        n, check = 0, {}
        try:
            with open(os.path.join(self.reports_dir(f), 'participants.csv'), encoding='utf-8') as fh:
                n = max(0, sum(1 for _ in fh) - 1)
            with open(os.path.join(self.reports_dir(f), 'data_check.json'), encoding='utf-8') as fh:
                check = json.load(fh)
            n = check['own']
        except (OSError, ValueError, KeyError):
            pass
        return when, n, {k: check[k] for k in ('sessions', 'typical', 'left_out', 'built_sessions', 'ok') if k in check} or None


def analysis_code():
    """The analysis code's hash (as tools/cloud_sync.py code_version): reports built by older code are built again, so
    a server updated with new analysis code does not keep showing reports made the old way."""
    h = hashlib.sha1()
    for name in ('analysis/analyse.py', 'analysis/methods.py', 'analysis/r_export.py', 'analysis/load_pizza.R', 'analysis/nutrition.json'):
        try:
            with open(os.path.join(ROOT, name), 'rb') as fh:
                h.update(fh.read())
        except OSError:
            pass
    return h.hexdigest()[:16]


ANALYSIS_CODE = analysis_code()


FILTER_KEYS = ('study', 'grp', 'source', 'stage', 'neuro', 'cond', 'q', 'since', 'until', 'pids')   # pids: a list of ids (the reports' To review links)


def analysed_pids(folder):
    """The participants the analysis kept (participants.csv): the R download's raw/ holds only these, never an
    excluded, declined or unfinished session."""
    try:
        with open(os.path.join(folder, 'participants.csv'), encoding='utf-8') as fh:
            return {row['pid'] for row in csv.DictReader(fh)}
    except (OSError, KeyError):
        return set()


def warsaw(t):
    """A stored UTC time ('2026-11-10T13:35:12Z') as Warsaw time ('2026-11-10 14:35:12'): CET (UTC+1), CEST (UTC+2) from
    the last Sunday of March to the last Sunday of October, 01:00 UTC (the EU rule; same as warsaw() in the Worker)."""
    import calendar as _cal
    import datetime as _dt
    try:
        u = _dt.datetime.strptime(str(t)[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None
    def last_sunday(month):
        d = _dt.datetime(u.year, month, _cal.monthrange(u.year, month)[1], 1)
        return d - _dt.timedelta(days=(d.weekday() + 1) % 7)
    summer = last_sunday(3) <= u < last_sunday(10)
    return (u + _dt.timedelta(hours=2 if summer else 1)).strftime('%Y-%m-%d %H:%M:%S')


SESSION_CSV = ['pid', 'study', 'grp', 'source', 'invite', 'cond', 'stage', 'started', 'updated', 'finished', 'started_warsaw', 'finished_warsaw',
               'seconds', 'restarts', 'consent', 'n_pieces', 'neuro', 'status', 'analysis', 'inclusion', 'browser', 'os', 'tz', 'browser_flags', 'translated', 'save_fails', 'n_client_errors']


def session_csv_row(r):
    """One row of the session list download (the same in the Worker): times in UTC as stored, and in Warsaw time."""
    r = dict(r, started_warsaw=warsaw(r.get('started')) if r.get('started') else None, finished_warsaw=warsaw(r.get('finished')) if r.get('finished') else None)
    try:
        r['n_client_errors'] = len(json.loads(r.get('client_errors') or '[]'))
    except ValueError:
        r['n_client_errors'] = None
    return ['main' if c == 'study' and not r.get(c) else 'auto' if c == 'inclusion' and not r.get(c) else ('NA' if r.get(c) is None else r[c]) for c in SESSION_CSV]


def filter_slug(f):
    """A short, stable name for a filter (for the reports folder): '' for none, the study for a study only."""
    used = {k: v for k, v in f.items() if v not in (None, '') or (k == 'study' and v == '')}
    if not used:
        return ''
    if list(used) == ['study']:
        return used['study'] or 'main'
    return hashlib.sha1(json.dumps(used, sort_keys=True).encode()).hexdigest()[:12]


R_FILES = ['participants.csv', 'ingredients_long.csv', 'pieces_long.csv', 'removals_long.csv', 'adjustments_long.csv', 'events_long.csv', 'profiles.csv', 'explore.csv',
           'excluded.csv', 'data_check.json', 'variables.csv', 'load_pizza.R', 'methods.html']
R_README = """Pizza study data, ready for R
=============================

In R (no packages needed):

    setwd("pizza-data")                  # this folder
    source("load_pizza.R")
    pz <- load_pizza(".")                # a list of data frames, read with the right types and factor levels
    people <- pizza_wide(pz)             # one row per participant: own pizza (+ typical pizza) + profile scores
    pizza_describe("mirror_score", pz)   # what a column means

Tables (UTF-8 CSV, missing values = NA, yes/no = 1/0, times in ms, positions in pizza radii):
    participants.csv      one row per finished pizza (pid + build: pz = own pizza, pzt = typical-participant pizza)
    ingredients_long.csv  one row per participant x build x topping on the tray
    pieces_long.csv       one row per piece on a finished pizza
    removals_long.csv     one row per piece taken off the pizza: which topping, how, when (changes of mind)
    adjustments_long.csv  one row per piece moved or resized after placing: what it did (symmetry, grouping, spacing, ...)
    events_long.csv       one row per logged action
    profiles.csv          one row per participant: standardised profile scores and cluster
    explore.csv           one row per group comparison shown in explore.html
    excluded.csv          pizzas left out of every table: unfinished ("I'm done" not pressed) or excluded by a researcher
                          on the Sessions tab (column reason); a researcher can also keep an unfinished one in
                          (participants.csv column inclusion = researcher)
    data_check.json       sessions, analysed and left-out pizzas, and whether they add up (also on the Overview page)
    variables.csv         every column of every table: type, factor levels, unit, description
    methods.html          how every number is counted (open in a browser)
    raw/                  each analysed participant's session exactly as the study saved it (JSON);
                          excluded, declined and unfinished sessions are left out
"""
NEURO_NAMES = {'autistic': 'Autistic', 'adhd': 'ADHD', 'dys': 'Dyslexic etc.', 'otherND': 'Other ND', 'none': 'Non-spicy', 'pnts': 'Prefer not to say'}


STAGE_NAMES = {'intro': 'reading the intro', 'survey': 'questions (before the pizza)', 'practice': 'practice', 'build': 'building', 'typical': 'typical pizza', 'followup': 'questions', 'done': 'finished',
               'declined': 'declined consent'}
PAGE = 100
ALL_KEY = '*'                                         # study_keys row of the researcher link for all studies
NOT_BUILT = ('<!doctype html><meta charset="utf-8"><body style="font:15px system-ui,sans-serif;color:#6e635b;max-width:640px;margin:48px auto;'
             'padding:0 16px"><p>%s</p></body>')


class Handler(http.server.BaseHTTPRequestHandler):
    study = None                                      # set in main()
    server_version = 'PizzaStudy/2'

    def log_message(self, fmt, *args):                # keep the terminal for the useful lines only; keys stay out of it
        if not self.path.startswith('/api/save'):
            sys.stderr.write('%s %s\n' % (time.strftime('%H:%M:%S'), re.sub(r'key=[^&\s"]+', 'key=…', fmt % args)))

    # ---- helpers
    def send(self, code, body, ctype='text/html; charset=utf-8', headers=None):
        data = body if isinstance(body, bytes) else body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', (headers or {}).get('Cache-Control', 'no-store'))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')   # researcher links carry their key
        self.send_header('X-Robots-Tag', 'noindex, nofollow')  # nothing here is for search engines
        for k, v in (headers or {}).items():
            if k != 'Cache-Control':
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def file(self, path, ctype, extra=None):
        try:
            with open(path, 'rb') as f:
                self.send(200, f.read(), ctype, extra)
        except OSError:
            self.send(404, 'Not found', 'text/plain')

    def query(self):
        return urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)

    def arg(self, k, default=''):
        return self.query().get(k, [default])[0]

    def scope(self):
        """Who is asking: ('owner', None) with the server's key; ('all', None) with the researcher link for all studies
        (sees every study, manages no links); ('study', id) with a study's researcher link; else None."""
        key = self.arg('key')
        if key and secrets.compare_digest(key, self.study.key):
            return ('owner', None)
        sid = self.study.store.study_for_key(key) if key else None
        if sid == ALL_KEY:
            return ('all', None)
        return ('study', sid) if sid is not None else None

    def filters(self, scope):
        """The session filter from the query; a study researcher always sees their own study only."""
        q = self.query()
        f = {k: q.get(k, [''])[0].strip()[:3000 if k == 'pids' else 80] for k in FILTER_KEYS}
        if scope[0] == 'study':
            f['study'] = scope[1]
        elif f['study'] in ('', 'all') or not (f['study'] == 'main' or STUDY_RE.match(f['study'])):
            f['study'] = None
        else:
            f['study'] = '' if f['study'] == 'main' else f['study']
        if f['stage'] not in STAGES + ACTIVITY + ANALYSIS:
            f['stage'] = ''
        for k in ('since', 'until'):
            if not re.match(r'^\d{4}-\d\d-\d\d$', f[k]):
                f[k] = ''
        return f

    def qs(self, f, **extra):
        """Query string with the key and the filter (and any extra parameters)."""
        d = {'key': self.arg('key')}
        for k in FILTER_KEYS:
            v = f.get(k)
            if k == 'study':
                if v is not None and self.scope()[0] != 'study':
                    d['study'] = v or 'main'
            elif v:
                d[k] = v
        d.update({k: v for k, v in extra.items() if v not in (None, '')})
        return urllib.parse.urlencode(d)

    def denied_page(self):
        return ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Pizza Study Admin</title>'
                '<body style="font:16px system-ui,sans-serif;max-width:640px;margin:40px auto;padding:0 16px"><h1>Researcher page</h1>'
                '<p>This page needs a researcher link, which ends in <code>/admin?key=...</code>. The study owner finds theirs in the codespace '
                'terminal (or with <code>python3 server/server.py --links</code>) and can give each study\'s researchers a link for that study.</p></body>')

    def settings_view(self, scope, sid):
        """The Settings tab's data: per layer, what study.json sets and what was changed here; what is in force."""
        f = file_settings()
        pick = lambda d: {k: d[k] for k in ovr.EDITABLE if k in d}
        eff = load_study(sid)
        return {'study': sid or 'main', 'can_global': scope[0] in ('owner', 'all'), 'editable': list(ovr.EDITABLE), 'cond_keys': list(ovr.COND_KEYS),
                'choices': {k: list(v) for k, v in ovr.CHOICES.items()},
                'global': {'file': pick(f), 'changed': overrides('*')},
                'own': {'file': pick((f.get('studies') or {}).get(sid, {})), 'changed': overrides(sid)} if sid else None,
                'effective': pick(eff), 'groups': eff.get('groups') or [],
                'log': settings_log('*') + (settings_log(sid) if sid else [])}

    def save_settings(self, scope, where, changes, reason=''):
        """Replace the changes of one layer ('*' = every study, or a study id) after checking them."""
        if where == '*':
            if scope[0] not in ('owner', 'all'):
                return False, {'ok': False, 'problems': ['only the owner changes the settings of every study']}
        elif not isinstance(where, str) or where not in studies() or (scope[0] == 'study' and scope[1] != where):
            return False, {'ok': False, 'problems': ['no such study']}
        if not isinstance(changes, dict):
            return False, {'ok': False, 'problems': ['no settings sent']}
        changes = {k: v for k, v in changes.items() if v is not None}
        base = load_study('' if where == '*' else where, changes=False)
        conds = changes.get('conditions', ovr.apply(base, overrides('*') if where != '*' else {}).get('conditions') or [])
        probs = ovr.problems(changes, conds)
        if probs:
            return False, {'ok': False, 'problems': probs}
        before = overrides(where)
        if changes != before:                 # the history of the changes (when, who, what, why): a protocol record
            log = settings_log(where)
            reason = reason if isinstance(reason, str) else ''
            log.append({'t': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'layer': where, 'by': scope[0],
                        'reason': reason.strip()[:300], 'before': before, 'after': changes})
            self.study.store.set_meta('setlog:' + where, json.dumps(log[-SETTINGS_LOG_MAX:], ensure_ascii=False))
        self.study.store.set_meta('settings:' + where, json.dumps(changes, ensure_ascii=False))
        return True, {'ok': True}

    def body_form(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n <= 0 or n > 10000:
            return {}
        return {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(n).decode('utf-8', 'replace')).items()}

    def body_json(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n <= 0 or n > MAX_BODY:
            return None
        try:
            return json.loads(self.rfile.read(n).decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return None

    def download(self, data, ctype, name):
        return self.send(200, data, ctype, {'Content-Disposition': 'attachment; filename="%s"' % name})

    def tag(self, f):
        slug = filter_slug(f)
        return ('-' + slug if slug else '') + '-' + time.strftime('%Y%m%d-%H%M')

    # ---- routes
    def do_GET(self):
        route = urllib.parse.urlparse(self.path).path
        if route in ('/', '/index.html'):
            return self.file(os.path.join(HERE, 'participate.html'), 'text/html; charset=utf-8')
        if route in ('/pizza-builder.js', '/preview.js'):
            return self.file(os.path.join(ROOT, route[1:]), 'application/javascript; charset=utf-8')
        m = re.fullmatch(r'/images/real/([a-z_]+[0-9]*)\.webp', route)
        if m:                                   # the realistic look's photographs
            return self.file(os.path.join(ROOT, 'images', 'real', m.group(1) + '.webp'), 'image/webp', {'Cache-Control': 'public, max-age=86400'})
        if route == '/robots.txt':
            return self.send(200, 'User-agent: *\nDisallow: /\n', 'text/plain; charset=utf-8')
        if route == '/study.json':
            sid, _, _ = self.study.resolve(self.arg('i'), self.arg('study'))
            s = load_study(sid)
            # completion_redirect (may hold a reward/completion code) is returned by /api/start to a session's owner, not here
            return self.send(200, json.dumps({k: s.get(k) for k in STUDY_KEYS if k not in ('conditions', 'groups', 'completion_redirect')}), 'application/json')
        if route == '/api/start':
            g = self.arg
            rec, created = self.study.new_session(g('pid') or g('PROLIFIC_PID'), g('group'), g('cond'), g('i'), g('study'), g('source'))
            if 'error' in rec:
                return self.send(200, json.dumps({'error': rec['error']}), 'application/json')
            # the caller owns this session when they just created it, when it is an invite session (its pid is the
            # secret), or when they present its token. Otherwise an existing id is answered like a fresh start.
            tok = self.study.token(rec['pid'])
            authed = created or bool(rec.get('invite')) or (g('rt') != '' and secrets.compare_digest(g('rt'), tok))
            if not authed:
                return self.send(200, json.dumps({'pid': rec['pid'], 'cond': rec.get('cond', ''), 'stage': 'intro',
                                                  'counts': '', 'restarts': '0', 'answered': False, 'rt': tok}), 'application/json')
            return self.send(200, json.dumps({'pid': rec['pid'], 'cond': rec.get('cond', ''), 'stage': rec.get('stage', 'intro'),
                                              'counts': rec.get('pz_counts', ''), 'restarts': str(rec.get('restarts') or 0),
                                              'answered': bool(rec.get('pzf_data')), 'rt': tok,
                                              'completion_redirect': load_study(rec.get('study', '')).get('completion_redirect', '')}), 'application/json')
        if not route.startswith('/admin'):
            return self.send(404, 'Not found', 'text/plain')
        scope = self.scope()
        if scope is None:
            return self.send(403, self.denied_page())
        f = self.filters(scope)
        st = self.study.store
        if route == '/admin':                            # the researcher page: one app (admin.html), data from the two routes below
            return self.file(os.path.join(HERE, 'admin.html'), 'text/html; charset=utf-8')
        if route == '/admin/api/state':
            return self.send(200, json.dumps(self.state(scope, f)), 'application/json')
        if route == '/admin/api/sessions':
            try:
                page = max(1, int(self.arg('page', '1')))
            except ValueError:
                page = 1
            rows, total, done, folded = st.query(f, self.arg('sort', 'started'), self.arg('dir', 'desc') != 'asc', PAGE, (page - 1) * PAGE, grouped=self.arg('flat') != '1', thumbs=self.arg('thumbs') == '1')
            return self.send(200, json.dumps({'rows': rows, 'total': total, 'done': done, 'folded': folded, 'page': page, 'pages': max(1, -(-total // PAGE))}), 'application/json')
        if route == '/admin/api/settings':                 # the Settings tab: what is set where, and what is in force
            sid = '' if self.arg('study', '') in ('', 'main') else self.arg('study', '')
            if scope[0] == 'study':
                sid = scope[1]
            if sid and sid not in studies():
                return self.send(404, json.dumps({'error': 'no such study'}), 'application/json')
            return self.send(200, json.dumps(self.settings_view(scope, sid)), 'application/json')
        if route == '/admin/api/session':                  # one session with every field (the Sessions tab's session panel)
            rec = st.get(self.arg('pid', ''))
            if not rec or (scope[0] == 'study' and (rec.get('study') or '') != scope[1]):
                return self.send(404, json.dumps({'error': 'no such session'}), 'application/json')
            row = next(iter(st.query({'study': None, 'pids': rec['pid']}, limit=1)[0]), {})
            return self.send(200, json.dumps({'record': rec, 'row': row}), 'application/json')
        if route == '/admin/sessions.csv':                 # the session list as shown (filtered, sorted), quick: no analysis
            rows = st.query(f, self.arg('sort', 'started'), self.arg('dir', 'desc') != 'asc', limit=10 ** 9)[0]
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(['group' if c == 'grp' else c for c in SESSION_CSV])
            for r in rows:
                w.writerow(session_csv_row(r))
            return self.download(buf.getvalue().encode('utf-8'), 'text/csv; charset=utf-8', 'sessions%s.csv' % self.tag(f))
        if route == '/admin/invites.csv':
            sid = f['study']
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(['invite', 'link', 'study', 'group', 'source', 'note', 'created', 'status', 'started', 'last_saved'])
            base = self.base_url() + '/?i='
            for inv in st.invites(sid):
                status = 'finished' if inv['stage'] == 'done' else 'started' if inv['stage'] else 'not opened'
                w.writerow([inv['token'], base + inv['token'], inv['study'] or 'main', inv['grp'], inv['source'], inv['note'], inv['created'], status,
                            inv['started'] or '', inv['updated'] or ''])
            return self.download(('\ufeff' + buf.getvalue()).encode('utf-8'), 'text/csv; charset=utf-8', 'invite-links%s.csv' % self.tag({'study': sid}))
        if route == '/admin/r.zip':
            built, msg = self.study.build_reports(f)
            folder = self.study.reports_dir(f)
            if not os.path.exists(os.path.join(folder, 'variables.csv')):
                return self.back(f, msg or 'No finished pizzas among these sessions, so there is nothing to analyse.')
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
                z.writestr('pizza-data/README.txt', R_README)
                for name in R_FILES:
                    if os.path.exists(os.path.join(folder, name)):
                        z.write(os.path.join(folder, name), 'pizza-data/' + name)
                keep = analysed_pids(folder)
                for rec in st.records(f):
                    if rec['pid'] in keep:
                        z.writestr('pizza-data/raw/%s.json' % rec['pid'], json.dumps(rec))
            return self.download(buf.getvalue(), 'application/zip', 'pizza-data-R%s.zip' % self.tag(f))
        if route == '/admin/data.zip':
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
                for rec in st.records(f):
                    z.writestr('participants/%s.json' % rec['pid'], json.dumps(rec))
            return self.download(buf.getvalue(), 'application/zip', 'pizza-sessions%s.zip' % self.tag(f))
        if route == '/admin/database.sqlite':               # a consistent copy: everything (owner) or one study
            sid = f['study'] if scope[0] == 'study' or f['study'] is not None else None
            fd, tmp = tempfile.mkstemp(suffix='.sqlite')
            os.close(fd)
            try:
                st.backup(tmp, sid)
                with open(tmp, 'rb') as fh:
                    data = fh.read()
            finally:
                os.remove(tmp)
            return self.download(data, 'application/vnd.sqlite3', 'pizza-study%s.sqlite' % self.tag({'study': sid} if sid is not None else {}))
        if route == '/admin/methods':
            return self.send(200, self.study.methods_page())
        m = re.match(r'^/admin/reports/([A-Za-z0-9_.-]+)$', route)
        if m and not m.group(1).startswith('.'):
            built, msg = self.study.build_reports(f)       # brings the reports up to date with the newest matching sessions
            path = os.path.join(self.study.reports_dir(f), m.group(1))
            if not os.path.exists(path):
                return self.send(200, NOT_BUILT % escape(msg or 'There are no finished pizzas in this study yet, so there is nothing to report.'))
            if m.group(1).endswith('.html'):
                return self.file(path, 'text/html; charset=utf-8')
            return self.file(path, 'text/csv; charset=utf-8')
        return self.send(404, 'Not found', 'text/plain')

    def do_POST(self):
        route = urllib.parse.urlparse(self.path).path
        if route == '/api/save':
            body = self.body_json()
            if not isinstance(body, dict) or not isinstance(body.get('fields'), dict):
                return self.send(400, '{"ok":false}', 'application/json')
            res = self.study.save(body.get('pid'), body['fields'], body.get('stage'), body.get('rt', ''))
            if res == 'denied':                          # knows the id but not the session token: not the owner
                return self.send(403, json.dumps({'ok': False}), 'application/json')
            return self.send(200 if res else 404, json.dumps({'ok': bool(res)}), 'application/json')
        if not route.startswith('/admin'):
            return self.send(404, 'Not found', 'text/plain')
        scope = self.scope()
        if scope is None:
            return self.send(403, self.denied_page())
        f = self.filters(scope)
        msg = ''
        if route == '/admin/api/synthetic':                 # a test study's synthetic sessions: how many (the reports rebuild when opened)
            form = self.body_form()
            sid = form.get('study', '')
            try:
                n = int(form.get('n', ''))
            except ValueError:
                n = -1
            ok = (sid in studies() and bool(load_study(sid).get('synthetic')) and n in SYNTHETIC_CHOICES
                  and (scope[0] != 'study' or scope[1] == sid))
            if ok:
                st = self.study.store
                st.set_meta('synthetic_n:' + sid, n)
                st.sync_synthetic(sid, n)
            return self.send(200 if ok else 404, json.dumps({'ok': ok}), 'application/json')
        if route == '/admin/api/settings':                  # the Settings tab: save the changes of one layer (global or a study)
            body = self.body_json() or {}
            where = body.get('scope') if isinstance(body, dict) else None
            ok, out = self.save_settings(scope, where, body.get('settings') if isinstance(body, dict) else None, body.get('reason', '') if isinstance(body, dict) else '')
            return self.send(200 if ok else 400, json.dumps(out), 'application/json')
        if route == '/admin/api/inclusion':                 # the Sessions tab: analyse this session or not (the reports rebuild when opened)
            form = self.body_form()
            ok = self.study.store.set_inclusion(form.get('pid', ''), form.get('value', ''), scope[1] if scope[0] == 'study' else None)
            return self.send(200 if ok else 404, json.dumps({'ok': ok}), 'application/json')
        if route == '/admin/reports':
            built, msg = self.study.build_reports(f, force=True)
            msg = msg or 'Reports are up to date.'
        elif route == '/admin/invites':
            form = self.body_form()
            sid = '' if form.get('study', '') == 'main' else form.get('study', '')
            if scope[0] == 'study':
                sid = scope[1]                              # a study's researchers make links for their study only
            try:
                count = max(1, min(500, int(form.get('count') or 0)))
            except ValueError:
                count = 0
            if sid and sid not in studies():
                msg = 'Unknown study %s: add it to "studies" in server/study.json first.' % sid
            elif not count:
                msg = 'Say how many links to make (1-500).'
            else:
                self.study.store.create_invites(sid, form.get('group', '').strip(), form.get('source', '').strip(), form.get('note', '').strip(), count)
                msg = 'Made %d personal link%s for %s. Download them with "Personal links (.csv)".' % (count, '' if count == 1 else 's', sid or 'the main study')
        elif route == '/admin/study-key' and scope[0] == 'owner':
            sid = self.body_form().get('study', '')
            sid = ALL_KEY if sid == 'all' else '' if sid == 'main' else sid
            self.study.store.reset_study_key(sid)
            msg = 'Made a new researcher link for %s: the old one no longer works.' % ('all studies' if sid == ALL_KEY else sid or 'the main study')
        else:
            return self.send(404, 'Not found', 'text/plain')
        # redirect so that reloading the page does not repeat the action
        return self.back(f, msg)

    def back(self, f, msg):
        """Back to the researcher page (same study and tab) with a message."""
        tab = self.arg('tab') if re.match(r'^[a-z]{1,20}$', self.arg('tab')) else ''
        return self.send(303, '', headers={'Location': '/admin?' + self.qs(f, msg=msg) + ('#' + tab if tab else '')})

    def base_url(self):
        if os.environ.get('CODESPACE_NAME'):             # the codespace's public address, whatever the proxy sends
            return public_url(self.server.server_address[1])
        host = self.headers.get('X-Forwarded-Host') or self.headers.get('Host') or 'localhost'
        proto = self.headers.get('X-Forwarded-Proto') or ('https' if host.endswith('.app.github.dev') else 'http')
        return '%s://%s' % (proto, host)

    def state(self, scope, f):
        """Everything the researcher page shows apart from the session list: who is asking, the studies with their
        counts and links, the report status of the chosen study, and the filter choices."""
        st = self.study.store
        own = scope[0] == 'owner'
        ids = [scope[1]] if scope[0] == 'study' else [''] + sorted(studies())
        counts = st.counts_by_study()
        out = []
        for sid in ids:
            cfg = load_study(sid)
            invs = st.invites(sid)
            c = counts.get(sid) or {'n': 0, 'done': 0, 'syn': 0, 'status': {k: 0 for k in STATUSES}}
            stt, syn = c['status'], c['syn']
            # status: one count per status, adding up to n (store.py STATUS_SQL); the other numbers are taken from it
            row = {'id': sid or 'main', 'title': cfg.get('title') or '', 'description': cfg.get('description') or ('The main study' if not sid else ''),
                   'n': c['n'], 'done': c['done'], 'status': stt, 'built': stt['analysed'], 'active': stt['active'] + stt['pending'], 'declined': stt['declined'],
                   'stopped': c['n'] - stt['analysed'] - stt['active'] - stt['pending'] - stt['declined'], 'last': st.last_started(sid), 'median_seconds': st.median_seconds(sid),
                   'invites': [len(invs), sum(1 for i in invs if i['stage']), sum(1 for i in invs if i['stage'] == 'done')],
                   'links': self.open_links(sid), 'nutrition': ovr.nutrition_mode(cfg), 'survey_when': cfg.get('survey_when') or 'after', 'look': cfg.get('look') or 'drawn', 'conditions': cfg.get('conditions') or [],
                   'synthetic': {'n': synthetic_n(st, sid), 'stored': syn, 'choices': SYNTHETIC_CHOICES} if sid and cfg.get('synthetic') else None}
            if own:
                row['researcher_link'] = self.base_url() + '/admin?' + urllib.parse.urlencode({'key': st.study_key(sid)})
            out.append(row)
        sel = None if f['study'] is None and not self.arg('study') else ('all' if f['study'] is None else f['study'] or 'main')
        info = self.study.reports_info({'study': f['study']}) if sel else None
        sig = st.signature({'study': f['study']})
        return {
            'server': 'python', 'scope': scope[0], 'scope_study': (scope[1] or 'main') if scope[0] == 'study' else None,
            'study': sel, 'studies': out, 'idle_minutes': 30,
            'all': {'n': sum(r['n'] for r in out), 'done': sum(r['done'] for r in out), 'built': sum(r['built'] for r in out),
                    'active': sum(r['active'] for r in out), 'stopped': sum(r['stopped'] for r in out), 'declined': sum(r['declined'] for r in out),
                    'status': {k: sum(r['status'][k] for r in out) for k in STATUSES},
                                                   'last': max([r['last'] for r in out if r['last']] or [None]),
                                                   'median_seconds': st.median_seconds(None)},
            'global_link': self.base_url() + '/admin?' + urllib.parse.urlencode({'key': st.study_key(ALL_KEY)}) if own else None,
            'reports': {'when': info[0], 'n': info[1], 'check': info[2], 'fresh': True} if info else None,
            'reports_build_on_open': True, 'signature': sig,
            'options': {c: st.distinct(c, f['study']) for c in ('grp', 'source', 'cond')},
            'stages': STAGE_NAMES, 'neuro': NEURO_NAMES, 'storage': None, 'msg': self.arg('msg'),
        }

    def open_links(self, sid):
        """(label, url) of the open links of a study: one for anyone, one per group listed for that study."""
        base = self.base_url() + '/'
        cfg = load_study(sid)
        q = {'study': sid} if sid else {}
        return [('Anyone', base + ('?' + urllib.parse.urlencode(q) if q else ''))] + \
               [('Group %s' % g, base + '?' + urllib.parse.urlencode(dict(q, group=g))) for g in cfg.get('groups') or []]


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def stored_key(data_dir):
    """The researcher password: made once, then kept in the data folder so the researcher link never changes."""
    path = os.path.join(data_dir, '.admin_key')
    try:
        with open(path, encoding='utf-8') as f:
            key = f.read().strip()
        if key:
            return key
    except OSError:
        pass
    os.makedirs(data_dir, exist_ok=True)
    key = secrets.token_urlsafe(9)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(key)
    os.chmod(path, 0o600)
    return key


def public_url(port):
    name, domain = os.environ.get('CODESPACE_NAME'), os.environ.get('GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN')
    return 'https://%s-%d.%s' % (name, port, domain) if name and domain else 'http://localhost:%d' % port


def make_port_public(port):
    """In a Codespace, forwarded ports are private (only you can open them); participants need it public."""
    if not os.environ.get('CODESPACE_NAME'):
        return
    time.sleep(3)
    try:
        r = subprocess.run(['gh', 'codespace', 'ports', 'visibility', '%d:public' % port, '-c', os.environ['CODESPACE_NAME']],
                           capture_output=True, text=True, timeout=60)
        ok = r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    print('\n  Port %d is %s.\n' % (port, 'now public: participants can open the link' if ok else
          'still private. Make it public: Ports tab -> right-click port %d -> Port Visibility -> Public' % port), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--port', type=int, default=int(os.environ.get('PORT', 8000)))
    ap.add_argument('--data', default=os.path.join(HERE, 'data'), help='where sessions are saved (default: server/data)')
    ap.add_argument('--key', default=os.environ.get('PIZZA_ADMIN_KEY'), help='researcher password (default: made once and kept in the data folder)')
    ap.add_argument('--links', action='store_true', help='print the participant and researcher links, then exit')
    a = ap.parse_args()
    if sys.version_info < (3, 10):
        sys.exit('The study server and analysis need Python 3.10 or newer (this is %d.%d).' % sys.version_info[:2])
    if a.links:
        url = public_url(a.port)
        print('\n  Participant link:  %s/\n  Researcher page:   %s/admin?key=%s\n' % (url, url, a.key or stored_key(a.data)))
        return
    key = a.key or stored_key(a.data)
    Handler.study = Study(a.data, key)
    srv = Server(('0.0.0.0', a.port), Handler)
    url = public_url(a.port)
    print('\n  Pizza study is running.\n'
          '  Participant link:  %s/            (add ?group=ASD or ?pid=... as needed)\n'
          '  Researcher page:   %s/admin?key=%s\n'
          '  Data folder:       %s\n'
          '  Stop with Ctrl-C. Sessions already saved stay in the data folder.\n' % (url, url, key, os.path.abspath(a.data)), flush=True)
    if os.environ.get('CODESPACE_NAME'):
        print('  The researcher page lists ready-to-send links. Print these again any time: python3 server/server.py --links\n', flush=True)
    threading.Thread(target=make_port_public, args=(a.port,), daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')


if __name__ == '__main__':
    main()
