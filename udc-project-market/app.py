"""UDC project market (v12, pseudonyms): choices, self-formed teams, allocation and a sealed-bid firm auction.

Students sign in with the pseudonym they chose in the Microsoft Form and a PIN they set the first time.
The app holds no real names or email addresses: the organiser imports the Forms export, and only the
pseudonyms, choices and roles are kept.

Run locally:
    pip install -r requirements.txt
    UDC_ADMINS=organiser UDC_ADMIN_PASSWORD=<password> UDC_SECRET=<random> flask --app app run
Test mode (admin needs no password, demo data allowed): add UDC_DEV_LOGIN=1.
"""
import os, re, json, sqlite3, random, string, io, datetime
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from flask import Flask, request, session, redirect, url_for, render_template_string, abort, send_file, g, flash

import allocate as A
import auction as X

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('UDC_DB', os.path.join(APP_DIR, 'udc_market.sqlite'))
ADMINS = {e.strip().lower() for e in os.environ.get('UDC_ADMINS', '').split(',') if e.strip()}   # admin sign-in names
ADMIN_PASSWORD = os.environ.get('UDC_ADMIN_PASSWORD', '')
DEV = os.environ.get('UDC_DEV_LOGIN') == '1'
MAX_FAILS = 8                                              # wrong PINs before a pseudonym is locked (admin can reset)

app = Flask(__name__)
app.secret_key = os.environ.get('UDC_SECRET', 'change-me-in-production')

DEFAULTS = dict(price='second', rent=20, max_boost=25, max_bids=3, min_bid=1, offer_mode='top', offer_n=10, run_label='', budget=100, max_rounds=3, max_team=4,
                signup_open=1, teams_open=1, reshuffle_open=0, round=0, round_open=0, course='Understanding Digital Capitalism')

# ---------------------------------------------------------------- database
def db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
        g.db.executescript("""
        create table if not exists students(email text primary key, name text, prog text, class_only int, join_project text,
            online int, prefs text, roles text, avoid int, notes text, team_code text, updated text);
        create table if not exists teams(code text primary key, name text, created_by text, created text);
        create table if not exists bids(round int, team int, bids text, boost real, by text, at text, primary key(round, team));
        create table if not exists kv(k text primary key, v text);
        create table if not exists pins(alias text primary key, hash text, fails int default 0);""")
        cols = [r[1] for r in g.db.execute('pragma table_info(students)')]
        if 'partners' not in cols: g.db.execute('alter table students add column partners text')
    return g.db

@app.teardown_appcontext
def close(_):
    d = g.pop('db', None)
    if d: d.commit(); d.close()

def get(k):
    r = db().execute('select v from kv where k=?', (k,)).fetchone()
    return json.loads(r['v']) if r else DEFAULTS.get(k)

def put(k, v):
    db().execute('insert or replace into kv values(?,?)', (k, json.dumps(v, default=_j))); db().commit()

def _j(o):
    if isinstance(o, set): return sorted(o)
    try: return int(o) if float(o) == int(o) else float(o)
    except Exception: return str(o)

# ---------------------------------------------------------------- users
def key(alias):
    """Pseudonyms are matched ignoring case and extra spaces. The key is stored in the 'email' column."""
    return re.sub(r'\s+', ' ', str(alias or '')).strip().lower()

def me():
    return session.get('user')

def display(k):
    r = db().execute('select name from students where email=?', (k,)).fetchone() if k else None
    return r['name'] if r else k

def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not me(): return redirect(url_for('login'))
        return f(*a, **k)
    return w

def admin_required(f):
    @wraps(f)
    def w(*a, **k):
        if not me(): return redirect(url_for('login'))
        if me() not in ADMINS: abort(403)
        return f(*a, **k)
    return w

def student(email=None):
    return db().execute('select * from students where email=?', ((email or me()),)).fetchone()

def to_S(rows):
    """DB rows -> the student dicts allocate.py expects. Team members name each other as partners."""
    by_team = {}
    for r in rows:
        if r['team_code']: by_team.setdefault(r['team_code'], []).append(r['email'])
    S = []
    for r in rows:
        mates = [e for e in by_team.get(r['team_code'], []) if e != r['email']] if r['team_code'] else []
        mates += [e for e in json.loads(r['partners'] or '[]') if e not in mates and e != r['email']]
        S.append(dict(name=r['name'], email=r['email'], prefs=json.loads(r['prefs'] or '[]'), roles=json.loads(r['roles'] or '[]'),
                      online=bool(r['online']), avoid=r['avoid'], other=r['notes'] or '', prog=r['prog'] or '',
                      class_only=bool(r['class_only']), join=(r['join_project'] or '').lower(), partners=mates))
    return S

# ---------------------------------------------------------------- page shell
BASE = """<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{{title}}</title><style>
:root{--ink:#1a1a1a;--muted:#5b6470;--line:#d9dee3;--teal:#0f766e;--amber:#b45309;--bg:#fff;--soft:#f3f6f7;--win:#ccefe7;--warn:#fbefd9}
*{box-sizing:border-box}body{font:16px/1.5 Arial,Helvetica,sans-serif;color:var(--ink);background:var(--bg);margin:0}
header{border-left:8px solid var(--teal);padding:14px 20px;background:var(--soft)}header a{margin-right:14px;color:var(--ink)}
main{max-width:980px;margin:0 auto;padding:20px 16px}h1{font-size:26px;margin:.2em 0}h2{font-size:20px;margin-top:1.6em}
label{display:block;margin:.6em 0 .2em;font-weight:bold}select,input,textarea{font:inherit;padding:6px;width:100%;max-width:560px}
button{font:inherit;padding:8px 16px;background:var(--teal);color:#fff;border:0;border-radius:4px;cursor:pointer;margin:6px 6px 6px 0}
button.alt{background:#fff;color:var(--ink);border:1px solid var(--line)}table{border-collapse:collapse;width:100%;margin:10px 0}
th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}th{background:var(--soft)}
.win{background:var(--win);font-weight:bold}.warn{background:var(--warn)}.muted{color:var(--muted)}.flash{padding:10px;background:var(--warn);margin:10px 0}
.box{border-left:4px solid var(--amber);padding:6px 12px;margin:12px 0;background:var(--soft)}.scroll{overflow-x:auto}
</style></head><body><header><strong>{{course}}: group project market</strong><br>
<a href="{{url_for('home')}}">Home</a><a href="{{url_for('signup')}}">My choices</a><a href="{{url_for('team')}}">My team</a>
<a href="{{url_for('practice')}}">Practise</a><a href="{{url_for('game_a')}}">Game A</a><a href="{{url_for('game_b')}}">Game B</a><a href="{{url_for('bid')}}">Bid</a><a href="{{url_for('results')}}">Results</a>{% if admin %}<a href="{{url_for('admin')}}">Admin</a>{% endif %}
{% if user %}<span class=muted>Signed in as {{user}} · <a href="{{url_for('logout')}}">Sign out</a></span>{% endif %}</header><main>
{% for m in get_flashed_messages() %}<div class=flash>{{m}}</div>{% endfor %}{{body|safe}}</main></body></html>"""

def page(title, body, **ctx):
    inner = render_template_string(body, **ctx, A=A, get=get)
    return render_template_string(BASE, title=title, body=inner, user=display(me()), admin=me() in ADMINS, course=get('course'))

# ---------------------------------------------------------------- student pages
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        k = key(request.form.get('alias')); pin = request.form.get('pin', '').strip(); pin2 = request.form.get('pin2', '').strip()
        if k in ADMINS:
            if DEV or (ADMIN_PASSWORD and pin == ADMIN_PASSWORD): session['user'] = k; return redirect(url_for('admin'))
            flash('Wrong admin password.'); return redirect(url_for('login'))
        if not student(k):
            flash('We do not have that pseudonym. Use exactly the pseudonym you gave in the Microsoft Form; if it still fails, ask the course organiser.')
            return redirect(url_for('login'))
        row = db().execute('select * from pins where alias=?', (k,)).fetchone()
        if not row or not row['hash']:
            if not re.fullmatch(r'\d{4,8}', pin): flash('First time: choose a PIN of 4 to 8 digits.'); return redirect(url_for('login', first=1))
            if pin != pin2: flash('The two PINs do not match.'); return redirect(url_for('login', first=1))
            db().execute('insert or replace into pins values(?,?,0)', (k, generate_password_hash(pin))); db().commit()
            session['user'] = k; flash('PIN set. Remember it: you need it every time you sign in.'); return redirect(url_for('home'))
        if row['fails'] >= MAX_FAILS: flash('Too many wrong PINs. Ask the course organiser to reset your PIN.'); return redirect(url_for('login'))
        if not check_password_hash(row['hash'], pin):
            db().execute('update pins set fails=fails+1 where alias=?', (k,)); db().commit()
            flash('Wrong PIN.'); return redirect(url_for('login'))
        db().execute('update pins set fails=0 where alias=?', (k,)); db().commit()
        session['user'] = k; return redirect(url_for('home'))
    return page('Sign in', """<h1>Sign in with your pseudonym</h1>
    <p>Use the pseudonym you chose in the Microsoft Form. The first time, choose a PIN of 4 to 8 digits and type it twice. After that, type it once.</p>
    <p class=muted>This site does not hold your real name or email. Do not use a PIN you use anywhere else.</p>
    <form method=post><label>Pseudonym</label><input name=alias required autocomplete=username>
    <label>PIN (or admin password)</label><input name=pin type=password required autocomplete=current-password>
    <label>First time only: type the PIN again</label><input name=pin2 type=password inputmode=numeric autocomplete=new-password>
    <button>Sign in</button></form>""")

@app.route('/logout')
def logout():
    session.clear(); return redirect(url_for('login'))

@app.route('/')
@login_required
def home():
    s = student(); rnd = get('round')
    return page('Home', """<h1>Group project market</h1>
    <ol><li><a href="{{url_for('practice')}}">Try the practice market</a>: bid against simulated teams and see how every round is decided. Open to everyone from the start.</li>
    <li><a href="{{url_for('signup')}}">Fill in your choices</a> {% if s %}(done, you can still change them){% endif %}</li>
    <li><a href="{{url_for('team')}}">Form a team with others (optional)</a>{% if s and s['team_code'] %}: you are in team code <b>{{s['team_code']}}</b>{% endif %}</li>
    <li>We publish the Week 3 case groups and the project teams. If we placed you in a team, you can ask to move once (see My team).</li>
    <li><a href="{{url_for('practice')}}">Practise again as a team</a>: the practice page now uses your team's points, its blocked firms and the firms on offer. There may also be a practice run in class.</li>
    <li><a href="{{url_for('bid')}}">Your team bids for its firm</a>{% if rnd %}: round {{rnd}} is {{'open' if get('round_open') else 'closed'}}{% endif %}</li>
    <li><a href="{{url_for('results')}}">See all bids and results</a></li></ol>
    <p class=muted>The instructions on Learn explain the rules in full.</p>""", s=s, rnd=rnd)

@app.route('/signup', methods=['GET', 'POST'])
@login_required
def signup():
    s = student()
    if not s: return page('My choices', '<h1>My choices</h1><p>Admin accounts have no choices. Students\' choices come from the Microsoft Form import.</p>')
    if request.method == 'POST':
        if not get('signup_open'): flash('Choices are closed.'); return redirect(url_for('signup'))
        f = request.form
        prefs = []
        for k in range(1, 8):
            v = f.get(f'c{k}')
            if v and v.isdigit() and int(v) not in prefs: prefs.append(int(v))
        roles = [int(x) for x in f.getlist('roles')][:2]
        if len(prefs) < 7: flash('Please choose seven different firms.')
        if len(roles) != 2: flash('Please choose exactly two roles.')
        db().execute('update students set prog=?, class_only=?, join_project=?, online=?, prefs=?, roles=?, avoid=?, notes=?, updated=? where email=?',
                     (f['prog'], int(f['credit'] == 'class'), f.get('join', ''), int(f['mode'] == 'online'),
                      json.dumps(prefs), json.dumps(roles), int(f['avoid']) if f.get('avoid', '').isdigit() else None,
                      f.get('notes', ''), datetime.datetime.now().isoformat(timespec='seconds'), me()))
        db().commit()
        if len(prefs) == 7 and len(roles) == 2: flash('Saved. You can change your choices until the deadline.')
        return redirect(url_for('signup'))
    cur = dict(s) if s else {}
    prefs = json.loads(cur.get('prefs') or '[]'); roles = json.loads(cur.get('roles') or '[]')
    return page('My choices', """<h1>My choices</h1>{% if not get('signup_open') %}<div class=box>Choices are closed.</div>{% endif %}
    <p class=muted>These are the choices you gave in the Microsoft Form. You can change them here until the deadline.</p>
    <form method=post><label>Your pseudonym</label><p><b>{{cur.get('name','')}}</b></p>
    <label>Programme</label><select name=prog>{% for p in A.PROGS %}<option {{'selected' if cur.get('prog')==p}}>{{p}}</option>{% endfor %}</select>
    <label>Credit or class only?</label><select name=credit><option value=credit>For credit (assessed)</option>
      <option value=class {{'selected' if cur.get('class_only')}}>Class only (not assessed)</option></select>
    <label>Class only: join a group project team?</label><select name=join>{% for o in ['','yes','no','not sure'] %}
      <option value="{{o}}" {{'selected' if cur.get('join_project')==o}}>{{o or 'I am taking the course for credit'}}</option>{% endfor %}</select>
    <label>How do you usually take part?</label><select name=mode><option value=room>In the room</option>
      <option value=online {{'selected' if cur.get('online')}}>Online</option></select>
    <h2>Seven firms, favourite first</h2><p class=muted>A different firm each time. Numbers match the case study handout.</p>
    {% for k in range(7) %}<label>{{k+1}}{{['st','nd','rd','th','th','th','th'][k]}} choice</label><select name=c{{k+1}} required>
      <option value="">Choose a firm</option>{% for i in range(30) %}<option value={{i}} {{'selected' if prefs|length>k and prefs[k]==i}}>{{A.LABELS[i]}}</option>{% endfor %}</select>{% endfor %}
    <h2>Two roles you would be happy to take on (group project only)</h2>
    {% for i in range(4) %}<label style="font-weight:normal"><input type=checkbox name=roles value={{i}} style="width:auto" {{'checked' if i in roles}}> {{A.ROLES[i]}}</label>{% endfor %}
    <label>A firm you would really not want (optional)</label><select name=avoid><option value="">No</option>
      {% for i in range(30) %}<option value={{i}} {{'selected' if cur.get('avoid')==i}}>{{A.LABELS[i]}}</option>{% endfor %}</select>
    <label>Anything else we should know (optional)</label><textarea name=notes rows=3>{{cur.get('notes','')}}</textarea>
    <p><button>Save my choices</button></p></form>""", cur=cur, prefs=prefs, roles=roles)

def code():
    return ''.join(random.choice('ABCDEFGHJKMNPQRSTUVWXYZ23456789') for _ in range(5))

def placed_by_us(email):
    a = get('alloc')
    if not a: return False
    S, groups = a['S'], a['res'][4]
    idx = next((i for i, x in enumerate(S) if x['email'] == email), None)
    return idx is not None and not any(idx in g for g in groups)

@app.route('/team', methods=['GET', 'POST'])
@login_required
def team():
    s = student()
    if not s: flash('Fill in your choices first.'); return redirect(url_for('signup'))
    m = market(); tno = my_team_no()
    if m and tno is not None:
        if request.method == 'POST':
            movers = set(get('movers') or [])
            if not get('reshuffle_open') or not placed_by_us(me()): flash('Moving is not open.')
            elif request.form.get('act') == 'move': movers.add(me()); flash('Noted: we will try to move you to another team when moving closes.')
            else: movers.discard(me()); flash('Noted: you stay in your team.')
            put('movers', sorted(movers)); return redirect(url_for('team'))
        t = next(t for t in m['T'] if t['team'] == tno)
        return page('My team', """<h1>Your project team: Team {{t['team']}}</h1><p>{{t['members']}}</p>
        <p>Your team cannot bid for: {{excl_names}} (studied in Week 3).</p>
        <p><a href="{{url_for('practice')}}">Practise bidding with your team</a></p>
        {% if placed %}<h2>Want a different team?</h2>
          <p>You were placed in this team by the allocation. Once, before bidding starts, you can ask to be moved. We then move everyone who asked in one go, keeping every team at 3 to 5 people with all four roles covered where possible. You will not choose your new team.</p>
          {% if get('reshuffle_open') %}<form method=post>{% if asked %}<div class=box>You have asked to move.</div><input type=hidden name=act value=stay><button class=alt>Cancel: I will stay</button>
          {% else %}<input type=hidden name=act value=move><button>Ask to move to another team</button>{% endif %}</form>
          {% else %}<div class=box>Moving is not open at the moment.</div>{% endif %}{% endif %}""", t=t, excl_names='; '.join(A.LABELS[f] for f in t['excl']) or 'no firm', placed=placed_by_us(me()), asked=me() in (get('movers') or []))
    if request.method == 'POST':
        if not get('teams_open'): flash('Teams are closed.'); return redirect(url_for('team'))
        act = request.form['act']
        if act == 'create':
            c = code(); db().execute('insert into teams values(?,?,?,?)', (c, request.form.get('tname', '')[:40], me(), datetime.datetime.now().isoformat()))
            db().execute('update students set team_code=? where email=?', (c, me()))
        elif act == 'join':
            c = request.form['code'].strip().upper()
            if not db().execute('select 1 from teams where code=?', (c,)).fetchone(): flash('No team with that code.')
            elif db().execute('select count(*) n from students where team_code=?', (c,)).fetchone()['n'] >= get('max_team'): flash('That team is full.')
            else: db().execute('update students set team_code=? where email=?', (c, me()))
        elif act == 'leave':
            db().execute('update students set team_code=null where email=?', (me(),))
        db().commit(); return redirect(url_for('team'))
    mates = db().execute('select * from students where team_code=?', (s['team_code'],)).fetchall() if s['team_code'] else []
    t = db().execute('select * from teams where code=?', (s['team_code'],)).fetchone() if s['team_code'] else None
    have = {r for m in mates for r in json.loads(m['roles'] or '[]')}
    progs = {m['prog'] for m in mates}
    miss = [A.ROLES[r] for r in range(4) if r not in have]
    mates = [dict(m, role_names=', '.join(A.ROLES[r] for r in json.loads(m['roles'] or '[]'))) for m in mates]
    return page('My team', """<h1>Form a team (optional)</h1>
    <p>Teams formed in advance have 2 to {{get('max_team')}} people. Anyone not in a team when sign-up closes is placed with people who chose similar firms. We strongly encourage teams that mix programmes.</p>
    {% if t %}<h2>Your team {{t['name'] or ''}}: code <b>{{t['code']}}</b></h2><p>Give this code to the people you want to work with.</p>
      <table><tr><th>Pseudonym</th><th>Programme</th><th>Roles</th></tr>{% for m in mates %}<tr><td>{{m['name']}}</td><td>{{m['prog']}}</td>
      <td>{{m['role_names']}}</td></tr>{% endfor %}</table>
      {% if miss %}<div class=box>Nobody has picked: {{', '.join(miss)}}. One of you will need to take this on.</div>{% endif %}
      {% if progs|length < 2 and mates|length > 1 %}<div class=box>Everyone is on the same programme. Could you add someone from another one?</div>{% endif %}
      <form method=post><input type=hidden name=act value=leave><button class=alt>Leave this team</button></form>
    {% else %}<h2>Start a team</h2><form method=post><input type=hidden name=act value=create><label>Team name (optional)</label><input name=tname><button>Start a team</button></form>
      <h2>Join a team</h2><form method=post><input type=hidden name=act value=join><label>Team code</label><input name=code required><button>Join</button></form>{% endif %}
    """, t=t, mates=mates, miss=miss, progs=progs)

def offered_firms():
    """Firms up for auction: the top N by survey popularity (Borda), or every firm at least one student chose."""
    a = get('alloc')
    if not a: return list(range(30))
    S = a['S']; sc = A.borda([s for s in S if s.get('prefs')])
    chosen = [f for f in range(30) if any(f in s['prefs'] for s in S)]
    order = sorted(chosen, key=lambda f: -sc[f])
    if get('offer_mode') == 'chosen': return order
    if get('offer_mode') == 'all': return list(range(30))
    m = market(); nteams = len(m['T']) if m else 7
    return order[:max(int(get('offer_n')), nteams + 1)]

def market():
    return get('market')     # {'T': [...], 'hist': [...], 'ledger': [...], 'notes': [...]}

def my_team_no():
    m = market()
    if not m: return None
    for t in m['T']:
        if me() in t.get('emails', []): return t['team']
    return None

@app.route('/bid', methods=['GET', 'POST'])
@login_required
def bid():
    m = market(); rnd = get('round'); tno = my_team_no()
    if not m or not rnd: return page('Bid', '<h1>Bidding</h1><p>Bidding has not started yet.</p>')
    T = {t['team']: t for t in m['T']}
    if tno is None: return page('Bid', '<h1>Bidding</h1><p>You are not in a project team.</p>')
    t = T[tno]
    taken = {u['won'] for u in m['T'] if u['won'] is not None}
    offer = m.get('offered') or offered_firms()
    free = [f for f in offer if f not in taken and f not in set(t['excl'])]
    if request.method == 'POST':
        if not get('round_open') or t['won'] is not None: flash('Bidding is closed for your team.'); return redirect(url_for('bid'))
        bids = {}
        for k in range(1, int(get('max_bids')) + 1):
            f, p = request.form.get(f'f{k}'), request.form.get(f'p{k}')
            if f and f.isdigit() and p:
                try: pv = float(p)
                except ValueError: continue
                if pv > 0: bids[int(f)] = bids.get(int(f), 0) + pv
        low = [A.LABELS[f] for f, v in bids.items() if v < get('min_bid')]
        if low: flash(f"Each bid must be at least {get('min_bid')} points (check: {', '.join(low)})."); return redirect(url_for('bid'))
        if any(f not in free for f in bids): flash('One of those firms is not on offer to your team.'); return redirect(url_for('bid'))
        boost = min(float(request.form.get('boost') or 0), get('max_boost'))
        if sum(bids.values()) + boost > t['points'] + 1e-9:
            flash(f"Your bids plus boost come to {sum(bids.values()) + boost:g}, but your team has {t['points']:g} points."); return redirect(url_for('bid'))
        db().execute('insert or replace into bids values(?,?,?,?,?,?)', (rnd, tno, json.dumps({str(k): v for k, v in bids.items()}), boost, me(), datetime.datetime.now().isoformat(timespec='seconds')))
        db().commit(); flash('Bid saved. Anyone in your team can change it until the round closes; the last one saved counts.')
        return redirect(url_for('bid'))
    cur = db().execute('select * from bids where round=? and team=?', (rnd, tno)).fetchone()
    curb = json.loads(cur['bids']) if cur else {}
    return page('Bid', """<h1>Team {{t['team']}}: round {{rnd}}{% if get('run_label') %} ({{get('run_label')}}){% endif %}</h1>
    {% if t['won'] is not none %}<div class=box>Your team has won <b>{{A.LABELS[t['won']]}}</b>.</div>{% else %}
    <p>Points left: <b>{{t['points']}}</b>. Members: {{t['members']}}.</p>
    <p class=muted>{{'Winners pay the second-highest bid + 1 (never more than their own bid).' if get('price')=='second' else 'Winners pay their own bid.'}}
      Up to {{get('max_bids')}} bids, each at least {{get('min_bid')}} points. Teams that win nothing pay {{get('rent')}} points rent and bid again. A secret boost of up to {{get('max_boost')}} points weights all your bids by (1 + boost/50) and is paid win or lose.</p>
    {% if not get('round_open') %}<div class=box>This round is closed.</div>{% endif %}
    {% if cur %}<div class=box>Saved bid ({{cur['at']}}, by {{disp(cur['by'])}}): {% for f,p in curb.items() %}{{A.LABELS[f|int]}}: {{p}}; {% endfor %} boost {{cur['boost']}}</div>{% endif %}
    <p class=muted>Firms on offer this {{'practice run' if get('run_label') else 'auction'}}: {{free|length}} still free for your team. <a href="{{url_for('practice')}}">Practise first</a>.</p>
    <form method=post>{% for k in range(1, get('max_bids')|int + 1) %}<label>Firm {{k}}</label><select name=f{{k}}><option value="">None</option>
      {% for f in free %}<option value={{f}}>{{A.LABELS[f]}}</option>{% endfor %}</select><input name=p{{k}} placeholder="points" inputmode=decimal style="max-width:140px">{% endfor %}
      <label>Secret boost (0 to {{get('max_boost')}})</label><input name=boost value=0 inputmode=decimal style="max-width:140px">
      <p><button>Save our bid</button></p></form>{% endif %}""", t=t, rnd=rnd, free=free, cur=cur, curb=curb, disp=display)

@app.route('/practice')
@login_required
def practice():
    cfg = None
    m = market(); tno = my_team_no()
    if m and tno is not None:
        t = next(t for t in m['T'] if t['team'] == tno)
        rows = [r for r in db().execute('select * from students').fetchall() if r['email'] in t.get('emails', [])]
        score = {}
        for r in rows:
            for k, f in enumerate(json.loads(r['prefs'] or '[]')): score[f] = score.get(f, 0) + 7 - k
        taken = {u['won'] for u in m['T'] if u['won'] is not None}
        sug = [f for f in sorted(score, key=lambda f: -score[f]) if f not in t['excl'] and f not in taken][:5]
        offer = m.get('offered') or offered_firms()
        cfg = dict(team=tno, excl=t['excl'] or [], suggest=[f for f in sug if f in offer] or sug, points=t['points'],
                   offered=[f for f in offer if f not in taken], max_bids=int(get('max_bids')), min_bid=get('min_bid'), rent=get('rent'), price=get('price'))
    html = open(os.path.join(APP_DIR, 'practice.html'), encoding='utf-8').read()
    inject = f"<script>window.PRACTICE_CONFIG={json.dumps(cfg)};</script>" if cfg else ''
    return ('<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">'
            '<style>body{margin:0}[hidden]{display:none!important}</style></head><body>' + inject + html + '</body></html>')

@app.route('/results')
@login_required
def results():
    m = market()
    if not m or not m['hist']:
        arch = get('archive') or []
        return page('Results', '<h1>Results</h1><p>No rounds have been resolved yet in this auction.</p>' + ''.join(f"<p>Earlier run: {a['label']} ({len(a['hist'])} bids). Ask the course organiser for its results.</p>" for a in arch))
    rounds = sorted({h[0] for h in m['hist']})
    grids = []
    for r in rounds:
        last = [h for h in m['hist'] if h[0] == r]
        firms = sorted({h[2] for h in last}, key=lambda x: int(x.split('.')[0])); teams = sorted({h[1] for h in last})
        cell = {(h[2], h[1]): h for h in last}
        grids.append((r, firms, teams, cell))
    arch = get('archive') or []
    return page('Results', """<h1>Results{% if get('run_label') %}: {{get('run_label')}} (practice run){% endif %}</h1>{% if m.get('offered') %}<p class=muted>Firms on offer: {{m['offered']|length}}.</p>{% endif %}<table><tr><th>Team</th><th>Firm</th><th>Paid</th><th>Rent</th><th>Boosts</th><th>Points left</th></tr>
    {% for t in m['T'] %}<tr><td>{{t['team']}}</td><td>{{A.LABELS[t['won']] if t['won'] is not none else 'Bids again next round'}}</td><td>{{t['paid']}}</td><td>{{t['rent']}}</td><td>{{t['boost_paid']}}</td><td>{{t['points']|round(1)}}</td></tr>{% endfor %}</table>
    <p><b>The operator has collected {{m['ledger']|sum(attribute=3)|round(1)}} points.</b></p>
    {% for r, firms, teams, cell in grids %}<h2>Round {{r}}: every bid</h2><div class=scroll><table><tr><th>Firm</th>{% for t in teams %}<th>Team {{t}}</th>{% endfor %}</tr>
      {% for f in firms %}<tr><td>{{f}}</td>{% for t in teams %}{% set h = cell.get((f,t)) %}<td class="{{'win' if h and h[6]}}">{% if h %}{{h[3]}}{% if h[4] %} (boost {{h[4]}}){% endif %}{% endif %}</td>{% endfor %}</tr>{% endfor %}</table></div>{% endfor %}
    {% if m['notes'] %}<h2>Notes</h2><ul>{% for n in m['notes'] %}<li>{{n}}</li>{% endfor %}</ul>{% endif %}""", m=m, grids=grids)

# ---------------------------------------------------------------- admin
@app.route('/admin', methods=['GET', 'POST'])
@admin_required
def admin():
    if request.method == 'POST':
        f = request.form; act = f['act']
        if act == 'settings':
            for k in ['price', 'course', 'offer_mode']:
                if k in f: put(k, f[k])
            for k in ['rent', 'max_boost', 'budget', 'max_rounds', 'max_team', 'max_bids', 'min_bid', 'offer_n']:
                if f.get(k, '').strip():
                    try: put(k, float(f[k]) if '.' in f[k] else int(f[k]))
                    except ValueError: flash(f'{k} must be a number; kept {get(k)}.')
            for k in ['signup_open', 'teams_open', 'reshuffle_open']: put(k, int(k in f))
        elif act == 'import': return do_import(request.files.get('export'))
        elif act == 'reset_pin':
            k = key(f.get('alias')); n = db().execute('delete from pins where alias=?', (k,)).rowcount; db().commit()
            flash(f'PIN reset for {f.get("alias")}: they set a new one at their next sign-in.' if n else f'No PIN found for {f.get("alias")}.')
        elif act == 'allocate': return do_allocate()
        elif act == 'reshuffle': return do_reshuffle()
        elif act == 'open_round':
            if not market(): flash('Run the allocation first.')
            else:
                m = market()
                if get('round') == 0: m['offered'] = offered_firms(); put('market', m)
                put('round', get('round') + 1); put('round_open', 1)
                flash(f"Round {get('round')} is open. Firms on offer: {len(m['offered'])}.")
        elif act == 'close_resolve': return do_resolve(final='final' in f)
        elif act == 'demo': seed_demo(); flash('Demo students added.')
        elif act == 'demo_bids': demo_bids(); flash('Demo bids added for this round.')
        elif act == 'fresh_run':
            m = market()
            if not m: flash('Run the allocation first.')
            else:
                if m['hist']:
                    arch = get('archive') or []
                    arch.append(dict(label=get('run_label') or f'Run {len(arch) + 1}', T=m['T'], hist=m['hist'], ledger=m['ledger'], notes=m['notes'], offered=m.get('offered')))
                    put('archive', arch)
                for t in m['T']: t.update(points=float(get('budget')), won=None, paid=0, rent=0, boost_paid=0)
                m.update(hist=[], ledger=[], notes=[], offered=None); put('market', m)
                put('round', 0); put('round_open', 0); put('run_label', f.get('run_label', '').strip())
                db().execute('delete from bids'); db().commit()
                flash('Fresh auction ready. Teams kept; points reset. ' + (f"Labelled \"{get('run_label')}\": firms won in it are not final." if get('run_label') else 'This is the final auction.'))
        elif act == 'reset_market': put('market', None); put('round', 0); put('round_open', 0); db().execute('delete from bids'); db().commit(); flash('Allocation and auction cleared (choices and teams kept).')
        return redirect(url_for('admin'))
    n = db().execute('select count(*) n from students').fetchone()['n']
    nt = db().execute('select count(distinct team_code) n from students where team_code is not null').fetchone()['n']
    rnd = get('round'); nb = db().execute('select count(*) n from bids where round=?', (rnd,)).fetchone()['n']
    return page('Admin', """<h1>Admin</h1><p>{{n}} students imported; {{nt}} teams formed in advance.</p>
    <h2>0. Import the Microsoft Form</h2><p>Upload the Excel export of the choices form. Only pseudonyms, programmes, choices, roles and notes are kept; real names and emails are used once, to match groups formed in advance, and then dropped. Importing again updates choices and keeps PINs and teams. {{np}} pseudonyms have set a PIN.</p>
    <form method=post enctype=multipart/form-data><input type=hidden name=act value=import><input type=file name=export accept=".xlsx,.csv" required><button>Import</button></form>
    <form method=post><input type=hidden name=act value=reset_pin><label>Reset a forgotten PIN (pseudonym)</label><input name=alias required style="max-width:300px"><button class=alt>Reset PIN</button></form>
    <details><summary>Pseudonyms ({{aliases|length}})</summary><p>{{aliases|join(', ')}}</p></details>
    <h2>1. Settings</h2><form method=post><input type=hidden name=act value=settings>
    <label>Course name</label><input name=course value="{{get('course')}}">
    <label>Price rule</label><select name=price><option value=second {{'selected' if get('price')=='second'}}>Second-highest bid + 1 (Google ads)</option><option value=first {{'selected' if get('price')=='first'}}>Pay your own bid</option></select>
    <label>Rent per round for teams with no firm</label><input name=rent value="{{get('rent')}}"><label>Maximum secret boost</label><input name=max_boost value="{{get('max_boost')}}">
    <label>Starting points</label><input name=budget value="{{get('budget')}}"><label>Rounds before firms are given by lot</label><input name=max_rounds value="{{get('max_rounds')}}">
    <label>Largest team formed in advance</label><input name=max_team value="{{get('max_team')}}">
    <label>Firms up for auction</label><select name=offer_mode>
      <option value=top {{'selected' if get('offer_mode')=='top'}}>The most popular N firms from the survey</option>
      <option value=chosen {{'selected' if get('offer_mode')=='chosen'}}>Every firm at least one student chose</option>
      <option value=all {{'selected' if get('offer_mode')=='all'}}>All 30 firms</option></select>
    <label>N (for "most popular N"; never fewer than the number of teams + 1)</label><input name=offer_n value="{{get('offer_n')}}">
    <label>Maximum bids per team per round</label><input name=max_bids value="{{get('max_bids')}}">
    <label>Minimum bid (points)</label><input name=min_bid value="{{get('min_bid')}}">
    <label style="font-weight:normal"><input type=checkbox name=signup_open style="width:auto" {{'checked' if get('signup_open')}}> Choices open</label>
    <label style="font-weight:normal"><input type=checkbox name=teams_open style="width:auto" {{'checked' if get('teams_open')}}> Team forming open</label>
    <label style="font-weight:normal"><input type=checkbox name=reshuffle_open style="width:auto" {{'checked' if get('reshuffle_open')}}> Placed students may ask to move (after allocation, before round 1)</label><button>Save settings</button></form>
    <h2>2. Allocation</h2><p>Closes choices and team forming, allocates the Week 3 case groups (less popular firms) and forms the remaining project teams around similar choices.</p>
    <form method=post><input type=hidden name=act value=allocate><button>Run allocation</button></form>
    {% if get('market') %}<p><a href="{{url_for('download')}}">Download the allocation spreadsheet</a> · <a href="{{url_for('download_auction')}}">Download the auction workbook</a></p>{% endif %}
    <h2>2b. Moves (optional)</h2><p>{{(get('movers') or [])|length}} student(s) have asked to move. Students placed by the allocation can ask once; teams formed in advance stay as they are. Practising is open to all teams on the Practise page.</p>
    <form method=post><input type=hidden name=act value=reshuffle><button>Move them now</button></form>
    <h2>3. Auction</h2><p>{% if get('run_label') %}<b>Practice run: {{get('run_label')}}</b> (firms won here are not final). {% endif %}Round {{rnd}} {{'open' if get('round_open') else 'closed'}}; {{nb}} bids received this round. Firms on offer: {{(get('market') or {}).get('offered')|length if (get('market') or {}).get('offered') else 'set when round 1 opens'}}.</p>
    <form method=post><input type=hidden name=act value=fresh_run><label>Start a fresh auction with the same teams (points reset; the current run is kept on Results). Label it to mark a practice run, or leave blank for the final auction.</label>
      <input name=run_label placeholder="e.g. Class practice 1" style="max-width:300px"><button class=alt>Start fresh auction</button></form>
    <form method=post><input type=hidden name=act value=open_round><button>Open the next round</button></form>
    <form method=post><input type=hidden name=act value=close_resolve><label style="font-weight:normal"><input type=checkbox name=final style="width:auto"> Last round: give any team still without a firm one by lot</label><button>Close and resolve this round</button></form>
    <h2>Testing</h2><form method=post style="display:inline"><input type=hidden name=act value=demo><button class=alt>Add 29 demo students</button></form>
    <form method=post style="display:inline"><input type=hidden name=act value=demo_bids><button class=alt>Add demo bids for this round</button></form>
    <form method=post style="display:inline"><input type=hidden name=act value=reset_market><button class=alt>Clear allocation and auction</button></form>""", n=n, nt=nt, rnd=rnd, nb=nb, np=db().execute('select count(*) n from pins where hash is not null').fetchone()['n'],
        aliases=[r['name'] for r in db().execute('select name from students order by name collate nocase')])

ALIAS_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.'-]{1,19}$")

def do_import(fs):
    if not fs or not fs.filename: flash('Choose the Excel export first.'); return redirect(url_for('admin'))
    import tempfile
    ext = '.csv' if fs.filename.lower().endswith('.csv') else '.xlsx'
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp: fs.save(tmp.name); path = tmp.name
    try: S = A.read_forms(path)
    except Exception as e: flash(f'Could not read that file: {e}'); return redirect(url_for('admin'))
    finally: os.unlink(path)
    notes, used, by_mail = [], {}, {}
    for i, s in enumerate(S, 1):
        al = re.sub(r'\s+', ' ', s.get('alias') or '').strip()
        if not ALIAS_OK.match(al):
            notes.append(f'Row {i}: pseudonym "{al}" missing or not allowed (3 to 20 letters or numbers); given "NoName{i:02d}". Tell the student.')
            al = f'NoName{i:02d}'
        base, n = al, 2
        while key(al) in used: al = f'{base}{n}'; n += 1
        if al != base: notes.append(f'Row {i}: pseudonym "{base}" already taken; given "{al}". Tell the student.')
        used[key(al)] = al; s['alias'] = al; by_mail[s['email'].strip().lower()] = key(al)
    unknown = 0; now = datetime.datetime.now().isoformat(timespec='seconds')
    for s in S:
        k = key(s['alias']); parts = []
        for e in s['partners']:
            if e in by_mail: parts.append(by_mail[e])
            else: unknown += 1
        old = student(k)
        vals = (s['alias'], s['prog'], int(s['class_only']), s['join'], int(s['online']), json.dumps([int(x) for x in s['prefs']]),
                json.dumps([int(x) for x in s['roles']]), s['avoid'], s['other'], json.dumps(parts), now)
        if old: db().execute('update students set name=?, prog=?, class_only=?, join_project=?, online=?, prefs=?, roles=?, avoid=?, notes=?, partners=?, updated=? where email=?', vals + (k,))
        else: db().execute('insert into students(name, prog, class_only, join_project, online, prefs, roles, avoid, notes, partners, updated, email) values(?,?,?,?,?,?,?,?,?,?,?,?)', vals + (k,))
    db().commit()
    if unknown: notes.append(f'{unknown} email address(es) named for groups formed in advance did not match anyone who filled in the form.')
    flash(f'Imported {len(S)} students by pseudonym.' + (' ' + ' '.join(notes) if notes else ''))
    return redirect(url_for('admin'))

def do_allocate():
    put('signup_open', 0); put('teams_open', 0)
    rows = db().execute('select * from students').fetchall()
    S = to_S(rows)
    S = [s for s in S if len(s['prefs']) == 7]
    res = A.allocate(S)
    case_firms, case, proj_firms, proj, groups, probs = res
    T = []
    for t, f in enumerate(proj_firms, 1):
        mem = [i for i in range(len(S)) if proj[i] == f]
        T.append(dict(team=t, members='; '.join(S[i]['name'] for i in mem), emails=[S[i]['email'] for i in mem],
                      excl=sorted({case[i] for i in mem}), points=float(get('budget')), won=None, paid=0, rent=0, boost_paid=0))
    put('alloc', dict(S=S, res=[case_firms, case, proj_firms, proj, groups, probs]))
    put('market', dict(T=T, hist=[], ledger=[], notes=[f'Allocation: {p}' for p in probs]))
    put('round', 0); put('round_open', 0)
    flash(f'Allocated {len(S)} students: {len(case_firms)} case groups, {len(T)} project teams. Download the spreadsheet to check, then open round 1.')
    return redirect(url_for('admin'))

def to_int(x): return None if x is None else int(x)

def do_reshuffle():
    if get('round'): flash('Bidding has started; moves are closed.'); return redirect(url_for('admin'))
    a, m = get('alloc'), market()
    if not a or not m: flash('Run the allocation first.'); return redirect(url_for('admin'))
    S, res = a['S'], a['res']
    case_firms, case, proj_firms, proj, groups, probs = res
    team = [proj_firms.index(p) if p is not None else None for p in proj]
    want = set(get('movers') or [])
    movers = {i for i, s in enumerate(S) if s['email'] in want and team[i] is not None and not any(i in g for g in groups)}
    new, ok, msg = A.reshuffle(S, team, movers, proj_firms)
    if ok:
        proj = [proj_firms[g] if g is not None else None for g in new]
        a['res'][3] = proj; put('alloc', a)
        for t in m['T']:
            mem = [i for i in range(len(S)) if proj[i] == proj_firms[t['team'] - 1]]
            t.update(members='; '.join(S[i]['name'] for i in mem), emails=[S[i]['email'] for i in mem], excl=sorted({case[i] for i in mem}))
        put('market', m); put('movers', []); put('reshuffle_open', 0)
    flash(msg); return redirect(url_for('admin'))

def do_resolve(final=False):
    m = market(); rnd = get('round')
    if not m or not rnd: flash('No round to resolve.'); return redirect(url_for('admin'))
    T = m['T']
    for t in T: t['excl'] = set(t['excl']); t['won'] = to_int(t['won'])
    B = {r['team']: dict(bids={int(k): v for k, v in json.loads(r['bids']).items()}, boost=r['boost'])
         for r in db().execute('select * from bids where round=?', (rnd,))}
    final = final or rnd >= get('max_rounds')
    offer = set(m.get('offered') or range(30))
    for b in B.values(): b['bids'] = {f: v for f, v in list(b['bids'].items())[:int(get('max_bids'))] if f in offer and v >= get('min_bid')}
    rows, led, notes = X.resolve(T, B, rnd, get('price'), get('rent'), final=final, pool=sorted(offer))
    for t in T: t['excl'] = sorted(t['excl'])
    m['hist'] += rows; m['ledger'] += led; m['notes'] += [f'Round {rnd}: {n}' for n in notes]
    put('market', m); put('round_open', 0)
    flash(f"Round {rnd} resolved: {sum(t['won'] is not None for t in T)} of {len(T)} teams have a firm.")
    return redirect(url_for('admin'))

@app.route('/admin/allocation.xlsx')
@admin_required
def download():
    a = get('alloc'); S = a['S']; res = a['res']
    for s in S: s['avoid'] = s.get('avoid')
    buf = io.BytesIO(); A.write(S, tuple(res), buf, False); buf.seek(0)
    return send_file(buf, as_attachment=True, download_name='UDC_allocation.xlsx')

@app.route('/admin/auction.xlsx')
@admin_required
def download_auction():
    m = market()
    T = [dict(t, excl=set(t['excl'])) for t in m['T']]
    buf = io.BytesIO(); X.write(T, m['hist'], m['ledger'], m['notes'], buf, max(get('round'), 1), get('price'), get('rent')); buf.seek(0)
    return send_file(buf, as_attachment=True, download_name='UDC_auction.xlsx')

# ---------------------------------------------------------------- demo data
def seed_demo():
    S = A.demo()
    codes = {}
    for s in S:
        tc = None
        if s['partners']:
            grp = tuple(sorted([s['email']] + s['partners']))
            if grp not in codes:
                codes[grp] = code(); db().execute('insert into teams values(?,?,?,?)', (codes[grp], 'Demo team', key(s['name'].replace(' ', '')), ''))
            tc = codes[grp]
        al = s['name'].replace(' ', '')
        db().execute('insert or replace into students(email, name, prog, class_only, join_project, online, prefs, roles, avoid, notes, team_code, updated) values(?,?,?,?,?,?,?,?,?,?,?,?)',
                     (key(al), al, s['prog'], int(s['class_only']), s['join'], int(s['online']), json.dumps([int(x) for x in s['prefs']]),
                      json.dumps([int(x) for x in s['roles']]), None, '', tc, ''))
    db().commit()

def demo_bids():
    m = market(); rnd = get('round')
    if not m or not rnd: return
    offer = set(m.get('offered') or range(30))
    T = [dict(t, excl=set(t['excl']) | (set(range(30)) - offer)) for t in m['T']]
    for tm, b in X.demo_bids(T, rnd).items():
        b['bids'] = dict(sorted(b['bids'].items(), key=lambda x: -x[1])[:int(get('max_bids'))])
        db().execute('insert or replace into bids values(?,?,?,?,?,?)', (rnd, tm, json.dumps({str(k): v for k, v in b['bids'].items()}), b['boost'], 'demo', ''))
    db().commit()

@app.route('/game-a')
def game_a():
    """Game A, the market lab (one firm per round): a standalone page, nothing saved."""
    return send_file(os.path.join(APP_DIR, 'games', 'market_lab_game_A.html'))

@app.route('/lab')
def lab():
    return redirect(url_for('game_a'))

@app.route('/game-b')
def game_b():
    """Game B, the practice market as a standalone page (several firms per round), nothing saved."""
    return send_file(os.path.join(APP_DIR, 'games', 'practice_market_game_B.html'))

if __name__ == '__main__':
    app.run(debug=DEV)
