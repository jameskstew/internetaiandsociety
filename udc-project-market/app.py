"""UDC table auction (v14): tables bid for the firm they will study in the in-class case study.

v14 is a simpler version of the market app:
- One kind of group only: the in-class TABLES. The organiser makes the tables and pastes or uploads them
  (pseudonym, table). The app does no allocation of its own.
- Anyone can sign in with a pseudonym and a PIN, with or without the survey. When the organiser uploads
  the Microsoft Forms export, choices are matched to pseudonyms. The practice games need no sign-in at all.
- The admin page is one screen with four steps and one big "next step" button for the auction.

Run locally:
    pip install -r requirements.txt
    UDC_ADMINS=organiser UDC_ADMIN_PASSWORD=<password> UDC_SECRET=<random> flask --app app run
Test mode (admin needs no password, a "test bids" button appears): add UDC_DEV_LOGIN=1.
"""
import os, re, json, sqlite3, random, io, csv, time, datetime
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from flask import Flask, request, session, redirect, url_for, render_template_string, abort, send_file, g, flash, Response

import game_a as GA
from allocate import read_forms, LABELS

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('UDC_DB', os.path.join(APP_DIR, 'udc_market.sqlite'))
ADMINS = {e.strip().lower() for e in os.environ.get('UDC_ADMINS', '').split(',') if e.strip()}
ADMIN_PASSWORD = os.environ.get('UDC_ADMIN_PASSWORD', '')
DEV = os.environ.get('UDC_DEV_LOGIN') == '1'
MAX_FAILS = 8
ALIAS_OK = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 _-]{1,19}$')

app = Flask(__name__)
app.secret_key = os.environ.get('UDC_SECRET', 'change-me-in-production')

DEFAULTS = dict(GA.DEFAULTS)
DEFAULTS.update(offer_n_a=0, budget=100, betting_open=1, bet_cut=5.0, bet_start=100.0, run_label='',
                course='Understanding Digital Capitalism', blocking=0)

# ---------------------------------------------------------------- storage
def db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
        g.db.executescript("""
        create table if not exists users(k text primary key, name text, hash text, fails int default 0, created text);
        create table if not exists choices(k text primary key, name text, prefs text, updated text);
        create table if not exists kv(k text primary key, v text);
        create table if not exists bids(sale int, team int, amt real, t real, by text, at text, primary key(sale, team));
        create table if not exists wallet(k text primary key, tokens real);
        create table if not exists bets(id integer primary key, k text, q text, opt text, stake real, at text);""")
    return g.db

@app.teardown_appcontext
def _close(_):
    d = g.pop('db', None)
    if d: d.commit(); d.close()

def get(k):
    r = db().execute('select v from kv where k=?', (k,)).fetchone()
    return json.loads(r['v']) if r else DEFAULTS.get(k)

def put(k, v):
    db().execute('insert or replace into kv values(?,?)', (k, json.dumps(v))); db().commit()

def key(alias):
    return re.sub(r'\s+', ' ', str(alias or '')).strip().lower()

def me(): return session.get('user')
def is_admin(): return me() in ADMINS

def name_of(k):
    r = db().execute('select name from users where k=?', (k,)).fetchone() or db().execute('select name from choices where k=?', (k,)).fetchone()
    return r['name'] if r else k

def login_required(f):
    @wraps(f)
    def w(*a, **kw):
        if not me(): return redirect(url_for('login', next=request.path))
        return f(*a, **kw)
    return w

def admin_required(f):
    @wraps(f)
    def w(*a, **kw):
        if not me(): return redirect(url_for('login'))
        if not is_admin(): abort(403)
        return f(*a, **kw)
    return w

def cfg(): return {k: get(k) for k in GA.DEFAULTS}

def prefs_of(k):
    r = db().execute('select prefs from choices where k=?', (k,)).fetchone()
    return json.loads(r['prefs']) if r else None

# ---------------------------------------------------------------- tables and the auction state
def tables():
    """[{'team': 1, 'label': '1', 'members': [keys]}] in the order the organiser gave them."""
    return get('tables') or []

def my_table():
    return next((t for t in tables() if me() in t['members']), None)

def table_values(t):
    P = [p for p in (prefs_of(k) for k in t['members']) if p]
    if P: return GA.team_values(P), len(P)
    allp = [json.loads(r['prefs']) for r in db().execute('select prefs from choices')]   # nobody at the table did the survey
    return (GA.team_values(allp) if allp else [0.0] * 30), 0

def run(): return get('run')            # None until the auction starts

def start_run():
    """Fix the firms on offer, each table's values and the order of sale."""
    c = cfg(); T = []
    for t in tables():
        v, n = table_values(t)
        T.append(dict(team=t['team'], label=t['label'], values=v, with_choices=n, points=float(get('budget')), rent=0.0, paid=0.0, lost=0.0, won=None))
    allp = [json.loads(r['prefs']) for r in db().execute('select prefs from choices')]
    dem = GA.demand(allp) if allp else [0.0] * 30
    tabdem = [sum(t['values'][f] for t in T) for f in range(30)]     # what the tables in the room want
    n = int(c['offer_n_a']) or len(T) + 2
    n = max(n, len(T) + 1)
    offered = sorted(range(30), key=lambda f: (-tabdem[f], -dem[f], f))[:n]
    R = dict(T=T, offered=offered, dem=tabdem, queue=GA.sale_order(offered, tabdem, c['order'], seed=int(time.time())),
             sale=0, cur=None, log=[], ties={}, reoffer={}, unsold=[], done=False, started=datetime.datetime.now().isoformat(timespec='seconds'))
    put('run', R); return R

def active(R): return [t for t in R['T'] if t['won'] is None]

def tname(R, team):
    t = next((t for t in R['T'] if t['team'] == team), None)
    return f"Table {t['label']}" if t else f'Table {team}'

def fix_notes(R, notes):
    """game_a writes 'Team 3'; we show the organiser's table names."""
    out = []
    for n in notes:
        out.append(re.sub(r'Team (\d+)', lambda m: tname(R, int(m.group(1))), n))
    return out

def open_sale(R):
    c = cfg()
    firm = R['queue'].pop(0); R['sale'] += 1
    minp = GA.min_price(c, firm, R['dem'], R['reoffer'].pop(str(firm), None))
    R['cur'] = dict(firm=firm, sale=R['sale'], minp=minp, opened=time.time(), phase='waiting' if c['fmt'] == 'clock' else 'open', start_at=None, stopped=None)
    db().execute('delete from bids where sale=?', (R['sale'],)); db().commit()

def resolve_sale(R):
    c = cfg(); cur = R['cur']; firm = cur['firm']; act = active(R)
    if c['fmt'] == 'clock':
        st = cur.get('stopped')
        bids = {st['team']: {'amt': st['price'], 't': st['t']}} if st else {}
        res = dict(winner=st['team'], price=st['price'], pay={st['team']: st['price']}, outcome='sold',
                   notes=[f"Team {st['team']} stopped the clock at {st['price']:g}."], reoffer_min=None) if st else \
              dict(winner=None, price=0, pay={}, outcome='unsold', notes=['Nobody stopped the clock: the firm is not sold.'], reoffer_min=None)
    else:
        bids = {}
        for r in db().execute('select * from bids where sale=?', (cur['sale'],)):
            t = next((t for t in act if t['team'] == r['team']), None)
            if t and not GA.check_bid(c, t, r['amt'], cur['minp']): bids[r['team']] = {'amt': r['amt'], 't': r['t']}
        res = GA.resolve(c, act, firm, bids, cur['minp'], random.Random(), R['ties'].get(str(firm), 0))
    by = {t['team']: t for t in R['T']}
    for k, amt in res['pay'].items():
        t = by[k]; t['points'] = round(t['points'] - amt, 2)
        if k == res['winner']: t['paid'] = round(t['paid'] + amt, 2)
        else: t['lost'] = round(t['lost'] + amt, 2)
    if res['winner'] is not None: by[res['winner']]['won'] = firm
    rents = GA.charge_rent(c, [t for t in act if t['team'] != res['winner']], res['winner'], cur['sale'])
    for k, r in rents.items(): by[k]['rent'] = round(by[k]['rent'] + r, 2); by[k]['points'] = round(by[k]['points'] - r, 2)
    if res['outcome'] == 'void':
        R['ties'][str(firm)] = R['ties'].get(str(firm), 0) + 1; R['queue'].insert(0, firm)
        if res['reoffer_min']: R['reoffer'][str(firm)] = res['reoffer_min']
    elif res['outcome'] in ('unsold', 'withdrawn'): R['unsold'].append(firm)
    notes = fix_notes(R, res['notes'])
    R['log'].append(dict(sale=cur['sale'], firm=firm, minp=cur['minp'], bids={str(k): v['amt'] for k, v in bids.items()}, winner=res['winner'],
                         price=res['price'], pay={str(k): v for k, v in res['pay'].items()}, rent={str(k): v for k, v in rents.items()},
                         outcome=res['outcome'], notes=notes))
    cur['phase'] = 'closed'
    if not active(R) or not R['queue']: finish(R)
    return notes

def finish(R):
    """Tables still without a firm get one by lot: unsold firms on offer first, then any firm not taken."""
    rng = random.Random(); taken = {t['won'] for t in R['T'] if t['won'] is not None}
    pool = [f for f in R['unsold'] if f not in taken]
    rest = [f for f in R['offered'] + list(range(30)) if f not in taken and f not in pool]
    rng.shuffle(pool)
    order = pool + list(dict.fromkeys(rest))
    for t in active(R):
        f = next(f for f in order if f not in taken)
        t['won'] = f; taken.add(f)
        R['log'].append(dict(sale=None, firm=f, winner=t['team'], outcome='lot', notes=[f"{tname(R, t['team'])} is given {LABELS[f]} by lot."],
                             bids={}, pay={}, rent={}, price=0, minp=0))
    R['done'] = True
    settle_bets(R)

# ---------------------------------------------------------------- page shell
BASE = """<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{{title}}</title><style>
:root{--ink:#1b1f24;--muted:#5b6470;--line:#d9dee3;--teal:#0f766e;--amber:#b45309;--brick:#b91c1c;--soft:#f3f6f7;--tint:#e6f2f1;--warn:#fbefd9}
*{box-sizing:border-box}body{font:17px/1.5 Arial,Helvetica,sans-serif;color:var(--ink);background:#fff;margin:0}
header{border-left:8px solid var(--teal);padding:12px 18px;background:var(--soft)}header a{margin-right:16px;color:var(--ink)}
main{max-width:1000px;margin:0 auto;padding:18px 16px}h1{font-size:28px;margin:.2em 0}h2{font-size:21px;margin-top:1.4em}
label{display:block;margin:.6em 0 .2em;font-weight:bold}select,input,textarea{font:inherit;padding:7px;width:100%;max-width:560px}
button{font:inherit;padding:9px 18px;background:var(--teal);color:#fff;border:0;border-radius:4px;cursor:pointer;margin:6px 6px 6px 0}
button.alt{background:#fff;color:var(--ink);border:1px solid var(--line)}button.big{font-size:22px;padding:16px 28px;background:var(--amber)}
button.danger{background:var(--brick)}table{border-collapse:collapse;width:100%;margin:10px 0}
th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}th{background:var(--soft)}
.flash{padding:10px;background:var(--warn);margin:10px 0}.muted{color:var(--muted)}.ok{color:var(--teal);font-weight:bold}.bad{color:var(--brick);font-weight:bold}
.step{border:1px solid var(--line);border-left:6px solid var(--teal);padding:4px 16px 12px;margin:16px 0}.step.now{border-left-color:var(--amber);background:#fffaf2}
.step h2{margin-top:.6em}.box{border-left:4px solid var(--amber);padding:8px 12px;margin:12px 0;background:var(--soft)}.scroll{overflow-x:auto}
.status{font-size:20px;padding:10px 14px;background:var(--tint);margin:10px 0}details{margin:10px 0}summary{cursor:pointer;font-weight:bold}
</style></head><body><header><strong>{{course}}: table auction</strong><br>
<a href="{{url_for('home')}}">Home</a><a href="{{url_for('bid')}}">Bid</a><a href="{{url_for('results')}}">Results</a><a href="{{url_for('bets')}}">Betting</a>
<a href="{{url_for('game_a')}}">Practise: Game A</a><a href="{{url_for('game_b')}}">Practise: Game B</a>{% if admin %}<a href="{{url_for('admin')}}"><b>Admin</b></a>{% endif %}
{% if user %}<span class=muted>Signed in as {{user}} · <a href="{{url_for('logout')}}">Sign out</a></span>{% else %}<a href="{{url_for('login')}}">Sign in</a>{% endif %}</header><main>
{% for m in get_flashed_messages() %}<div class=flash>{{m}}</div>{% endfor %}{{body|safe}}</main></body></html>"""

def page(title, body, **ctx):
    inner = render_template_string(body, GA=GA, L=LABELS, get=get, cfg=cfg(), name_of=name_of, **ctx)
    return render_template_string(BASE, title=title, body=inner, user=name_of(me()) if me() else None, admin=is_admin(), course=get('course'))

# ---------------------------------------------------------------- sign in (no survey needed)
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        raw = re.sub(r'\s+', ' ', request.form.get('alias', '')).strip(); k = key(raw)
        pin = request.form.get('pin', '').strip(); pin2 = request.form.get('pin2', '').strip()
        if k in ADMINS:
            if DEV or (ADMIN_PASSWORD and pin == ADMIN_PASSWORD): session['user'] = k; return redirect(url_for('admin'))
            flash('Wrong admin password.'); return redirect(url_for('login'))
        if not ALIAS_OK.match(raw): flash('A pseudonym is 2 to 20 letters or numbers (spaces, - and _ allowed).'); return redirect(url_for('login'))
        row = db().execute('select * from users where k=?', (k,)).fetchone()
        if not row:
            if not re.fullmatch(r'\d{4,8}', pin): flash('New pseudonym: choose a PIN of 4 to 8 digits and type it in both boxes.'); return redirect(url_for('login'))
            if pin != pin2: flash('New pseudonym: the two PINs do not match.'); return redirect(url_for('login'))
            db().execute('insert into users values(?,?,?,0,?)', (k, raw, generate_password_hash(pin), datetime.datetime.now().isoformat(timespec='seconds'))); db().commit()
            session['user'] = k; flash(f'Welcome, {raw}. Remember your PIN: you need it every time.'); return redirect(request.args.get('next') or url_for('home'))
        if not row['hash']:                      # PIN cleared by the organiser
            if not re.fullmatch(r'\d{4,8}', pin) or pin != pin2: flash('Your PIN was reset: choose a new PIN of 4 to 8 digits and type it in both boxes.'); return redirect(url_for('login'))
            db().execute('update users set hash=?, fails=0 where k=?', (generate_password_hash(pin), k)); db().commit()
            session['user'] = k; return redirect(url_for('home'))
        if row['fails'] >= MAX_FAILS: flash('Too many wrong PINs. Ask the organiser to reset your PIN.'); return redirect(url_for('login'))
        if not check_password_hash(row['hash'], pin):
            db().execute('update users set fails=fails+1 where k=?', (k,)); db().commit()
            flash('Wrong PIN for that pseudonym. (If this is not your pseudonym, choose a different one.)'); return redirect(url_for('login'))
        db().execute('update users set fails=0 where k=?', (k,)); db().commit()
        session['user'] = k; return redirect(request.args.get('next') or url_for('home'))
    return page('Sign in', """<h1>Sign in</h1>
    <p>Use the <b>pseudonym you gave in the survey</b>. Not done the survey? Choose a pseudonym now: you can still join a table and play.</p>
    <p class=muted>First time: choose a PIN of 4 to 8 digits and type it twice. After that, type it once. The site holds no real names or emails.</p>
    <form method=post><label>Pseudonym</label><input name=alias required autocomplete=username>
    <label>PIN</label><input name=pin type=password required inputmode=numeric autocomplete=current-password>
    <label>First time only: PIN again</label><input name=pin2 type=password inputmode=numeric autocomplete=new-password>
    <button>Sign in</button></form>
    <p>Just want to practise? <a href="{{url_for('game_a')}}">Game A</a> and <a href="{{url_for('game_b')}}">Game B</a> need no sign-in.</p>""")

@app.route('/logout')
def logout():
    session.clear(); return redirect(url_for('login'))

@app.route('/')
@login_required
def home():
    if is_admin(): return redirect(url_for('admin'))
    t = my_table(); R = run(); vals = None; n = 0
    if t:
        vals, n = table_values(t)
        top = sorted(range(30), key=lambda f: -vals[f])[:7]
    return page('Home', """<h1>Hello, {{name_of(me)}}</h1>
    {% if not t %}<div class=box>You are signed in. When the organiser shows the tables, your table will appear here.
      Meanwhile, <a href="{{url_for('game_a')}}">practise with Game A</a> (one firm per sale, as in class).</div>
    {% else %}<h2>You are at Table {{t['label']}}</h2>
      <p>With: {% for k in t['members'] %}{{name_of(k)}}{{', ' if not loop.last}}{% endfor %}</p>
      {% if n %}<p>Your table's values (out of 100, from {{n}} member{{'s' if n > 1}}' survey choices). Top seven:</p>
      <table><tr><th>Firm</th><th>Worth to your table</th></tr>{% for f in top %}<tr><td>{{L[f]}}</td><td>{{vals[f]}}</td></tr>{% endfor %}</table>
      {% else %}<p class=muted>Nobody at your table did the survey, so your values are the whole class's average.</p>{% endif %}
      <p><a href="{{url_for('bid')}}"><button class=big>Go to bidding</button></a></p>{% endif %}
    <p class=muted>{% if R and R['done'] %}The auction is over: see <a href="{{url_for('results')}}">Results</a>.{% elif R %}The auction is running.{% else %}The auction has not started.{% endif %}</p>""",
        t=t, vals=vals, n=n, top=top if t else [], R=R, me=me())

# ---------------------------------------------------------------- bidding
@app.route('/bid', methods=['GET', 'POST'])
@login_required
def bid():
    R = run(); c = cfg(); tb = my_table()
    if not R: return page('Bid', """<h1>Bidding</h1><p>The auction has not started yet. This page will update by itself.</p>
        <p><a href="{{url_for('game_a')}}">Practise with Game A</a></p><script>setTimeout(()=>location.reload(), 5000)</script>""")
    if not tb: return page('Bid', '<h1>Bidding</h1><p>You are not at a table. Ask the organiser to add your pseudonym to your table.</p>')
    t = next((t for t in R['T'] if t['team'] == tb['team']), None)
    if not t: return page('Bid', '<h1>Bidding</h1><p>Your table joined after the auction started. Ask the organiser.</p>')
    cur = R['cur']
    if request.method == 'POST':
        if not cur or cur['phase'] != 'open' or t['won'] is not None: flash('No sale is open for your table.'); return redirect(url_for('bid'))
        if request.form.get('act') == 'pass':
            db().execute('delete from bids where sale=? and team=?', (cur['sale'], t['team'])); db().commit(); flash('Your table passes on this firm.'); return redirect(url_for('bid'))
        try: amt = float(request.form.get('amt', ''))
        except ValueError: flash('Type a number of points.'); return redirect(url_for('bid'))
        err = GA.check_bid(c, t, amt, cur['minp'])
        if err: flash(err); return redirect(url_for('bid'))
        db().execute('insert or replace into bids values(?,?,?,?,?,?)', (cur['sale'], t['team'], amt, round(time.time() - cur['opened'], 1), me(), datetime.datetime.now().isoformat(timespec='seconds')))
        db().commit(); flash(f'Bid of {amt:g} saved for Table {t["label"]}. Anyone at your table can change it until the sale closes.'); return redirect(url_for('bid'))
    mine = db().execute('select * from bids where sale=? and team=?', (cur['sale'], t['team'])).fetchone() if cur else None
    return page('Bid', """<h1>Table {{t['label']}}</h1>
    <p class=status>Points: <b>{{t['points']}}</b> · rent paid: {{t['rent']}}{% if t['won'] is not none %} · <b>your table has {{L[t['won']]}}</b>{% endif %}</p>
    {% if R['done'] %}<div class=box>The auction is over. See <a href="{{url_for('results')}}">Results</a>.</div>
    {% elif not cur or cur['phase'] == 'closed' %}<div class=box>Waiting for the next sale. This page updates by itself.</div>
    {% else %}<h2>Sale {{cur['sale']}}: {{L[cur['firm']]}}</h2>
      <p>Worth to your table: <b>{{t['values'][cur['firm']]}}</b> out of 100. Minimum bid: <b>{{cur['minp']}}</b>.{% if cfg['fmt'] == 'sealed' %} Bids in steps of {{cfg['step']}}.{% endif %}</p>
      <p class=muted>{{GA.FORMATS[cfg['fmt']]}}{% if cfg['fmt'] == 'sealed' %}: {{GA.PRICES[cfg['price_a']]|lower}}.{% endif %}
        Every table still without a firm, apart from the winner, pays {{cfg['rent_a'] + cfg['rent_rise'] * (cur['sale'] - 1)}} rent this sale.</p>
      {% if t['won'] is not none %}<div class=box>Your table already has a firm: just watch.</div>
      {% elif cfg['fmt'] == 'clock' %}
        <div id=clock style="font-size:44px;font-weight:bold;margin:12px 0">waiting for the clock</div>
        <button id=stop class=big disabled>STOP: we buy at this price</button><p id=msg class=muted></p>
        <script>
        async function tick(){ try{ const j = await (await fetch('{{url_for("api_state")}}')).json();
          const el = document.getElementById('clock'), b = document.getElementById('stop');
          if (j.sale !== {{cur['sale']}} || j.phase === 'closed') { location.reload(); return; }
          if (j.phase === 'clock' && !j.stopped) { el.textContent = j.price + ' points'; b.disabled = false; }
          else if (j.phase === 'waiting') { el.textContent = 'Starting soon'; b.disabled = true; }
        } catch(e){} }
        setInterval(tick, 500); tick();
        document.getElementById('stop').onclick = async () => { const j = await (await fetch('{{url_for("clock_stop")}}', {method:'POST'})).json(); document.getElementById('msg').textContent = j.message; };
        </script>
      {% else %}
        {% if mine %}<div class=box>Your table's bid: <b>{{mine['amt']}}</b> (saved by {{name_of(mine['by'])}}).</div>{% else %}<p>No bid saved yet: that counts as a pass.</p>{% endif %}
        <form method=post><label>Your table's bid (points)</label><input name=amt inputmode=decimal style="max-width:180px" required autofocus><button>Save bid</button></form>
        <form method=post><input type=hidden name=act value=pass><button class=alt>Pass</button></form>
      {% endif %}{% endif %}
    <p class=muted>Still to come: {{R['queue']|map('string')|list|length}} firm(s). <a href="{{url_for('results')}}">Every sale so far</a></p>
    {% if not (cur and cur['phase'] == 'clock') %}<script>
    const seen = '{{cur['sale'] if cur else 0}}-{{cur['phase'] if cur else ''}}-{{R['done']}}';
    setInterval(async () => { if (document.activeElement && document.activeElement.name === 'amt') return;
      try { const j = await (await fetch('{{url_for("api_state")}}')).json(); if (j.sale + '-' + j.phase + '-' + (j.done ? 'True' : 'False') !== seen) location.reload(); } catch(e){} }, 3000);
    </script>{% endif %}""", R=R, t=t, cur=cur, mine=mine)

@app.route('/api/state')
@login_required
def api_state():
    R = run()
    if not R: return {'sale': 0, 'phase': '', 'done': False}
    cur = R['cur'] or {}
    out = {'sale': cur.get('sale', 0), 'phase': cur.get('phase', ''), 'done': R['done'], 'stopped': cur.get('stopped')}
    if cur.get('phase') == 'clock': out['price'] = GA.clock_price(cfg(), cur['minp'], cur['start_at'], time.time())
    if is_admin() and cur.get('phase') == 'open':
        out['bids'] = [tname(R, r['team']) for r in db().execute('select team from bids where sale=?', (cur['sale'],))]
    return out

@app.route('/clock-stop', methods=['POST'])
@login_required
def clock_stop():
    now = time.time(); R = run(); cur = R['cur'] if R else None; tb = my_table()
    if not cur or cur['phase'] != 'clock' or not tb: return {'message': 'The clock is not running.'}
    if cur.get('stopped'): return {'message': 'Too late: another table stopped it first.'}
    t = next((t for t in R['T'] if t['team'] == tb['team']), None)
    if not t or t['won'] is not None: return {'message': 'Your table cannot buy this firm.'}
    c = cfg(); price = GA.clock_price(c, cur['minp'], cur['start_at'], now)
    if price > t['points'] + 1e-9 or price > GA.cap_for(c, t['points']) + 1e-9: return {'message': f'You cannot afford {price:g} yet. Wait for it to fall.'}
    cur['stopped'] = dict(team=t['team'], price=price, t=round(now - cur['start_at'], 1), by=me())
    resolve_sale(R); put('run', R)
    return {'message': f'Your table buys it at {price:g}.'}

# ---------------------------------------------------------------- results
@app.route('/results')
def results():
    R = run()
    if not R or not R['log']: return page('Results', '<h1>Results</h1><p>No sales yet.</p>')
    c = cfg(); op = sum(sum(e['pay'].values()) + sum(e['rent'].values()) for e in R['log'])
    return page('Results', """<h1>Results{% if get('run_label') %}: {{get('run_label')}}{% endif %}</h1>
    <table><tr><th>Table</th><th>Firm</th><th>Paid</th><th>Lost bids</th><th>Rent</th><th>Points left</th><th>Worth to the table</th></tr>
    {% for t in R['T'] %}<tr><td>Table {{t['label']}}</td><td>{{L[t['won']] if t['won'] is not none else '(still bidding)'}}</td><td>{{t['paid']}}</td><td>{{t['lost']}}</td><td>{{t['rent']}}</td>
      <td>{{t['points']|round(1)}}</td><td>{{t['values'][t['won']] if t['won'] is not none else ''}}</td></tr>{% endfor %}</table>
    <p><b>The operator has collected {{op|round(1)}} points.</b></p>
    <h2>Every sale</h2><div class=scroll><table><tr><th>Sale</th><th>Firm</th><th>Bids</th><th>What happened</th></tr>
    {% for e in R['log'] %}<tr><td>{{e['sale'] or 'lot'}}</td><td>{{L[e['firm']]}}</td>
      <td>{% for k, v in e['bids'].items() %}{{tn(R, k|int)}}: {{v}}<br>{% endfor %}</td>
      <td>{{e['notes']|join(' ')}}{% if e['rent'] %}<br><span class=muted>Rent: {% for k, v in e['rent'].items() %}{{tn(R, k|int)}} {{v}}; {% endfor %}</span>{% endif %}</td></tr>{% endfor %}</table></div>
    {% if not R['done'] %}<script>setTimeout(()=>location.reload(), 5000)</script>{% endif %}""", R=R, op=op, tn=tname)

# ---------------------------------------------------------------- betting (pooled; optional)
def tokens(k):
    r = db().execute('select tokens from wallet where k=?', (k,)).fetchone()
    if r: return r['tokens']
    db().execute('insert into wallet values(?,?)', (k, float(get('bet_start')))); db().commit(); return float(get('bet_start'))

def betting_live():
    R = run(); return bool(get('betting_open')) and R is not None and R['sale'] == 0

@app.route('/bets', methods=['GET', 'POST'])
@login_required
def bets():
    R = run(); Q = GA.questions(R['offered'], LABELS) if R else []
    if request.method == 'POST':
        if not betting_live(): flash('Betting is closed.'); return redirect(url_for('bets'))
        qid, opt = request.form.get('q'), request.form.get('opt')
        valid = {q: [o for o, _ in opts] for q, _, opts in Q}
        try: stake = float(request.form.get('stake', ''))
        except ValueError: flash('Type a number of tokens.'); return redirect(url_for('bets'))
        if qid not in valid or opt not in valid[qid] or stake <= 0: flash('Choose an answer and a stake.'); return redirect(url_for('bets'))
        if stake > tokens(me()) + 1e-9: flash(f'You have {tokens(me()):g} tokens.'); return redirect(url_for('bets'))
        db().execute('insert into bets(k, q, opt, stake, at) values(?,?,?,?,?)', (me(), qid, opt, stake, datetime.datetime.now().isoformat(timespec='seconds')))
        db().execute('update wallet set tokens=tokens-? where k=?', (stake, me())); db().commit()
        flash(f'Bet placed: {stake:g} tokens.'); return redirect(url_for('bets'))
    pots = {}
    for qid, _, opts in Q:
        st = {o: 0.0 for o, _ in opts}
        for r in db().execute('select opt, sum(stake) s from bets where q=? group by opt', (qid,)):
            if r['opt'] in st: st[r['opt']] = r['s']
        tot = sum(st.values()); pots[qid] = {o: (round(100 * v / tot) if tot else 0) for o, v in st.items()}
    mine = db().execute('select * from bets where k=?', (me(),)).fetchall()
    board = db().execute('select k, tokens from wallet order by tokens desc limit 30').fetchall()
    label = {qid: dict(opts) for qid, _, opts in Q}
    return page('Betting', """<h1>Side bets on the auction</h1>
    <p>Betting tokens are separate from your table's points. You have <b>{{tok}}</b> tokens. Winners share the pot after a {{get('bet_cut')}}% cut.
    {% if live %}Bets are open until sale 1 opens.{% else %}Betting is closed.{% endif %}</p>
    {% if not Q %}<p>Betting opens when the organiser starts the auction.</p>{% endif %}
    {% for qid, text, opts in Q %}<h2>{{text}}</h2><table><tr><th>Answer</th><th>Share of the pot</th></tr>{% for o, l in opts %}<tr><td>{{l}}</td><td>{{pots[qid][o]}}%</td></tr>{% endfor %}</table>
      {% if live %}<form method=post><input type=hidden name=q value="{{qid}}"><select name=opt style="max-width:360px">{% for o, l in opts %}<option value="{{o}}">{{l}}</option>{% endfor %}</select>
      <input name=stake placeholder=tokens inputmode=decimal style="max-width:120px"><button>Bet</button></form>{% endif %}{% endfor %}
    <h2>Your bets</h2>{% if mine %}<ul>{% for b in mine %}<li>{{label.get(b['q'], {}).get(b['opt'], b['opt'])}}: {{b['stake']}} tokens</li>{% endfor %}</ul>{% else %}<p>None open.</p>{% endif %}
    <h2>Leaderboard</h2><table><tr><th>Pseudonym</th><th>Tokens</th></tr>{% for r in board %}<tr><td>{{name_of(r['k'])}}</td><td>{{r['tokens']|round(1)}}</td></tr>{% endfor %}</table>""",
        Q=Q, pots=pots, live=betting_live(), tok=round(tokens(me()), 1), mine=mine, board=board, label=label)

def settle_bets(R):
    op = sum(sum(e['pay'].values()) + sum(e['rent'].values()) for e in R['log'])
    ans = GA.outcomes(R['log'], op); R['bet_results'] = ans; cut = float(get('bet_cut')) / 100
    for qid, a in ans.items():
        rows = db().execute('select * from bets where q=?', (qid,)).fetchall()
        if not rows: continue
        pot = sum(r['stake'] for r in rows) * (1 - cut); win = [r for r in rows if a is not None and r['opt'] == a]
        base = sum(r['stake'] for r in (win or rows))
        for r in (win or rows):
            db().execute('update wallet set tokens=tokens+? where k=?', (pot * r['stake'] / base, r['k']))
    db().execute('delete from bets'); db().commit()

def refund_bets():
    for r in db().execute('select * from bets').fetchall():
        db().execute('update wallet set tokens=tokens+? where k=?', (r['stake'], r['k']))
    db().execute('delete from bets'); db().commit()

# ---------------------------------------------------------------- admin: one page, four steps
def parse_tables(text):
    """Lines 'pseudonym, table' (comma, tab or semicolon). Returns (tables, problems)."""
    groups, order, probs = {}, [], []
    for i, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.lower().startswith(('pseudonym', '#')): continue
        parts = [p.strip() for p in re.split(r'[,;\t]', line) if p.strip()]
        if len(parts) < 2: probs.append(f'Line {i}: "{line}" needs a pseudonym and a table.'); continue
        al, lab = parts[0], re.sub(r'^table\s*', '', parts[1], flags=re.I)
        if lab not in groups: groups[lab] = []; order.append(lab)
        if key(al) in [m for v in groups.values() for m in v]: probs.append(f'Line {i}: {al} is listed twice; kept the first.'); continue
        groups[lab].append(key(al))
    T = [dict(team=n, label=lab, members=groups[lab]) for n, lab in enumerate(order, 1)]
    return T, probs

def read_table_file(fs):
    name = fs.filename.lower()
    if name.endswith('.xlsx'):
        import openpyxl
        wb = openpyxl.load_workbook(fs, read_only=True); ws = wb.active
        return '\n'.join(f'{r[0]},{r[1]}' for r in ws.iter_rows(values_only=True) if r and r[0] is not None and len(r) > 1 and r[1] is not None)
    return fs.read().decode('utf-8-sig', 'replace')

def import_forms(fs):
    import tempfile
    ext = '.csv' if fs.filename.lower().endswith('.csv') else '.xlsx'
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp: fs.save(tmp.name); path = tmp.name
    try: S = read_forms(path)
    finally: os.unlink(path)
    n, notes = 0, []
    for i, s in enumerate(S, 1):
        al = re.sub(r'\s+', ' ', s.get('alias') or '').strip()
        if not al: notes.append(f'Row {i}: no pseudonym, skipped.'); continue
        if not s['prefs']: notes.append(f'Row {i} ({al}): no firms chosen, skipped.'); continue
        db().execute('insert or replace into choices values(?,?,?,?)', (key(al), al, json.dumps([int(x) for x in s['prefs']]), datetime.datetime.now().isoformat(timespec='seconds')))
        n += 1
    db().commit(); return n, notes

def next_step(R):
    """The one thing the organiser should press next: (action, button label, explanation)."""
    if not tables(): return None, None, 'Add the tables first (step 2).'
    if not R: return 'start', 'Start the auction', 'Fixes the firms on offer, each table\'s values and the order of sale. Betting opens until sale 1.'
    if R['done']: return None, None, 'The auction is over. Show Results on the screen.'
    cur = R['cur']
    if not cur or cur['phase'] == 'closed': return 'open', f"Open sale {R['sale'] + 1}: {LABELS[R['queue'][0]]}", 'Tables see the firm and can bid.'
    if cur['phase'] == 'waiting': return 'clock', 'Start the clock', 'The price starts falling; the first table to press STOP buys.'
    return 'close', 'Close this sale and show the result', 'The box above shows which tables have bid.'

@app.route('/admin', methods=['GET', 'POST'])
@admin_required
def admin():
    if request.method == 'POST':
        act = request.form.get('act')
        if act == 'forms':
            fs = request.files.get('file')
            if not fs or not fs.filename: flash('Choose the Microsoft Forms export first.')
            else:
                try: n, notes = import_forms(fs); flash(f'Choices loaded for {n} pseudonyms. ' + ' '.join(notes))
                except Exception as e: flash(f'Could not read that file: {e}')
        elif act == 'tables':
            if run() and not run()['done']: flash('The auction is running: reset it (step 3) before changing the tables.')
            else:
                fs = request.files.get('file'); text = read_table_file(fs) if fs and fs.filename else request.form.get('text', '')
                T, probs = parse_tables(text)
                if not T: flash('No tables found. One line per student: pseudonym, table.')
                else: put('tables', T); put('tables_text', text); flash(f'{len(T)} tables saved. ' + ' '.join(probs))
        elif act == 'settings':
            for k in GA.DEFAULTS:
                if k in request.form:
                    v = request.form[k]; d = GA.DEFAULTS[k]
                    try: put(k, type(d)(v) if not isinstance(d, str) else v)
                    except ValueError: flash(f'{k}: not a number.')
            for k in ('budget', 'bet_cut', 'bet_start'):
                if k in request.form:
                    try: put(k, float(request.form[k]))
                    except ValueError: pass
            put('betting_open', 1 if request.form.get('betting_open') else 0)
            if 'run_label' in request.form: put('run_label', request.form['run_label'])
            flash('Settings saved.')
        elif act in ('start', 'open', 'clock', 'close'):
            R = run()
            if act == 'start' and not R: start_run(); flash('Auction started. Betting is open until sale 1.')
            elif act == 'open' and R and not R['done'] and (not R['cur'] or R['cur']['phase'] == 'closed'):
                open_sale(R); put('run', R)
            elif act == 'clock' and R and R['cur'] and R['cur']['phase'] == 'waiting':
                R['cur']['phase'] = 'clock'; R['cur']['start_at'] = time.time(); put('run', R)
            elif act == 'close' and R and R['cur'] and R['cur']['phase'] in ('open', 'clock'):
                notes = resolve_sale(R); put('run', R); flash(' '.join(notes))
            else: flash('That step was already done (the page may have been out of date).')
        elif act == 'testbids' and DEV:
            R = run(); cur = R['cur'] if R else None
            if cur and cur['phase'] == 'open':
                rng = random.Random()
                for t in active(R):
                    b = GA.demo_bid(cfg(), t, cur['firm'], cur['minp'], rng)
                    if b: db().execute('insert or replace into bids values(?,?,?,?,?,?)', (cur['sale'], t['team'], b, rng.uniform(5, 60), 'test', ''))
                db().commit(); flash('Test bids added.')
        elif act == 'reset_run':
            if request.form.get('sure') != 'yes': flash('Tick the box to confirm.')
            else:
                R = run()
                if R: hist = get('archive') or []; hist.append(dict(label=get('run_label') or 'run', when=R['started'], log=R['log'])); put('archive', hist[-10:])
                refund_bets(); put('run', None); db().execute('delete from bids'); db().commit(); flash('Auction reset. Tables and choices are kept.')
        elif act == 'reset_pin':
            k = key(request.form.get('alias'))
            db().execute('update users set hash=null, fails=0 where k=?', (k,)); db().commit()
            flash(f'PIN cleared for {k}: they choose a new one at their next sign-in.')
        elif act == 'wipe':
            if request.form.get('sure') != 'DELETE': flash('Type DELETE to confirm.')
            else:
                for tb in ('users', 'choices', 'kv', 'bids', 'wallet', 'bets'): db().execute(f'delete from {tb}')
                db().commit(); flash('Everything deleted.')
        return redirect(url_for('admin'))

    R = run(); T = tables()
    users = {r['k']: r['name'] for r in db().execute('select k, name from users')}
    ch = {r['k'] for r in db().execute('select k from choices')}
    seated = {m for t in T for m in t['members']}
    signed_no_choice = sorted(users[k] for k in users if k not in ch)
    signed_no_table = sorted(users[k] for k in users if k not in seated)
    tview = []
    for t in T:
        rows = [(name_of(k), k in ch, k in users) for k in t['members']]
        tview.append(dict(label=t['label'], rows=rows, n=sum(1 for r in rows if r[1])))
    action, btn, why = next_step(R)
    cur = R['cur'] if R else None
    nbids = [tname(R, r['team']) for r in db().execute('select team from bids where sale=?', (cur['sale'],))] if cur and cur['phase'] == 'open' else []
    stage = 1 if not ch and not T else 2 if not T else 3 if not (R and R['done']) else 4
    return page('Admin', """<h1>Run the table auction</h1>
    <p class=muted>Work down the page. Students can sign in at any time with any pseudonym; choices and tables are matched by pseudonym.</p>

    <div class="step {{'now' if stage == 1}}"><h2>1. Load the survey choices <span class=muted>(optional, can be repeated)</span></h2>
      <p>{{nch}} pseudonyms have choices · {{nusers}} pseudonyms have signed in.</p>
      {% if signed_no_choice %}<p class=muted>Signed in without survey choices ({{signed_no_choice|length}}): {{signed_no_choice|join(', ')}}. They can still bid with their table.</p>{% endif %}
      <form method=post enctype=multipart/form-data><input type=hidden name=act value=forms><input type=file name=file accept=".xlsx,.csv" style="max-width:360px"><button>Upload Forms export</button></form></div>

    <div class="step {{'now' if stage == 2}}"><h2>2. The tables</h2>
      {% if tview %}<table><tr><th>Table</th><th>Members (✓ survey · • signed in)</th><th>Values from</th></tr>
        {% for t in tview %}<tr><td>{{t['label']}}</td><td>{% for n, c, s in t['rows'] %}{{n}} {{'✓' if c}}{{'•' if s}}{{', ' if not loop.last}}{% endfor %}</td>
        <td>{% if t['n'] %}{{t['n']}} member(s)' choices{% else %}<span class=bad>nobody's choices: class average used</span>{% endif %}</td></tr>{% endfor %}</table>{% endif %}
      {% if signed_no_table %}<p class=bad>Signed in but not at a table ({{signed_no_table|length}}): {{signed_no_table|join(', ')}}. Add them below and save.</p>{% endif %}
      <details {{'open' if not tview}}><summary>{{'Change the tables' if tview else 'Add the tables'}}</summary>
      <form method=post enctype=multipart/form-data><input type=hidden name=act value=tables>
        <label>One line per student: pseudonym, table (e.g. "Falcon, 3")</label><textarea name=text rows=10>{{get('tables_text') or ''}}</textarea>
        <label>or upload a spreadsheet (.xlsx or .csv, first two columns: pseudonym, table)</label><input type=file name=file accept=".xlsx,.csv" style="max-width:360px">
        <br><button>Save the tables</button> <span class=muted>Saving replaces all tables. Not possible while an auction is running.</span></form></details></div>

    <div class="step {{'now' if stage == 3}}"><h2>3. The auction</h2>
      {% if R %}<div class=status>{% if R['done'] %}<b>Over.</b> Every table has a firm.{% elif cur and cur['phase'] != 'closed' %}Sale {{cur['sale']}}: <b>{{L[cur['firm']]}}</b> ({{cur['phase']}}){% if cur['phase'] == 'open' %} · bids in: <span id=bids>{{nbids|join(', ') or 'none yet'}}</span>{% endif %}{% else %}Between sales.{% endif %}
        · tables with a firm: {{R['T']|selectattr('won', 'ne', none)|list|length}} of {{R['T']|length}} · firms left: {{R['queue']|length}}</div>{% endif %}
      {% if action %}<form method=post><input type=hidden name=act value="{{action}}"><button class=big>{{btn}}</button></form>{% endif %}
      <p class=muted>{{why}}{% if R %} Keep <a href="{{url_for('results')}}" target=_blank>Results</a> open on the screen.{% endif %}</p>
      {% if dev and cur and cur['phase'] == 'open' %}<form method=post><input type=hidden name=act value=testbids><button class=alt>Add test bids (test mode)</button></form>{% endif %}
      {% if R %}<p class=muted>Firms on offer, in order of sale: {% for f in R['offered'] %}{{L[f]}}{{', ' if not loop.last}}{% endfor %}</p>{% endif %}
      <details><summary>Settings</summary><form method=post><input type=hidden name=act value=settings>
        <label>Format</label><select name=fmt>{% for k, v in GA.FORMATS.items() %}<option value="{{k}}" {{'selected' if cfg['fmt'] == k}}>{{v}}</option>{% endfor %}</select>
        <label>Firms on offer (0 = number of tables + 2)</label><input name=offer_n_a value="{{cfg['offer_n_a']}}" style="max-width:120px">
        <label>Rent per sale for tables without a firm</label><input name=rent_a value="{{cfg['rent_a']}}" style="max-width:120px">
        <label>Points each table starts with</label><input name=budget value="{{get('budget')}}" style="max-width:120px">
        <label><input type=checkbox name=betting_open value=1 {{'checked' if get('betting_open')}} style="width:auto"> Side bets on (open until sale 1)</label>
        <details><summary>More rules (as in the market lab)</summary>
          <label>Price rule</label><select name=price_a>{% for k, v in GA.PRICES.items() %}<option value="{{k}}" {{'selected' if cfg['price_a'] == k}}>{{v}}</option>{% endfor %}</select>
          <label>If top bids tie</label><select name=tie>{% for k, v in GA.TIES.items() %}<option value="{{k}}" {{'selected' if cfg['tie'] == k}}>{{v}}</option>{% endfor %}</select>
          <label>Order of sale</label><select name=order>{% for k, v in GA.ORDERS.items() %}<option value="{{k}}" {{'selected' if cfg['order'] == k}}>{{v}}</option>{% endfor %}</select>
          {% for k, l in [('min_bid_a','Minimum bid'),('step','Bid steps'),('cap','Cap on one bid (% of points, 0 = none)'),('rent_rise','Rent rises by, each sale'),('rent_max','Most rent a table pays (0 = no limit)'),('clock_start','Falling clock: start price'),('clock_tick','Falling clock: seconds per step')] %}
          <label>{{l}}</label><input name={{k}} value="{{cfg[k]}}" style="max-width:120px">{% endfor %}
        </details><label>Label for this run (e.g. "Practice")</label><input name=run_label value="{{get('run_label')}}" style="max-width:300px">
        <br><button>Save settings</button> <span class=muted>Changes apply from the next sale.</span></form></details>
      {% if R %}<details><summary>Start the auction again</summary><form method=post><input type=hidden name=act value=reset_run>
        <label><input type=checkbox name=sure value=yes style="width:auto"> Yes: clear this run (it is archived). Tables and choices stay.</label><button class=danger>Reset the auction</button></form></details>{% endif %}
    </div>

    <div class="step {{'now' if stage == 4}}"><h2>4. Results</h2>
      <p><a href="{{url_for('results')}}">Results page</a> (show it on the screen) · <a href="{{url_for('download')}}">Download results (CSV)</a></p></div>

    <details><summary>Help a student</summary><form method=post><input type=hidden name=act value=reset_pin><label>Clear the PIN of pseudonym</label><input name=alias style="max-width:240px"><button class=alt>Clear PIN</button></form>
      <p class=muted>A student who forgot their pseudonym can simply choose a new one; then change their name in the table list (step 2).</p></details>
    <details><summary>Delete everything (end of course)</summary><form method=post><input type=hidden name=act value=wipe><label>Type DELETE</label><input name=sure style="max-width:160px"><button class=danger>Delete all data</button></form></details>
    {% if cur and cur['phase'] in ('open', 'clock') %}<script>
    setInterval(async () => { try { const j = await (await fetch('{{url_for("api_state")}}')).json();
      if (j.phase !== '{{cur['phase']}}' || j.sale !== {{cur['sale']}}) location.reload();
      else if (j.bids) document.getElementById('bids').textContent = j.bids.join(', ') || 'none yet'; } catch(e){} }, 2000);
    </script>{% endif %}""",
        stage=stage, nch=len(ch), nusers=len(users), signed_no_choice=signed_no_choice, signed_no_table=signed_no_table, tview=tview,
        R=R, cur=cur, nbids=nbids, action=action, btn=btn, why=why, dev=DEV)

@app.route('/admin/results.csv')
@admin_required
def download():
    R = run(); buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(['Table', 'Members', 'Firm', 'Paid', 'Lost bids', 'Rent', 'Points left'])
    if R:
        mem = {t['team']: t['members'] for t in tables()}
        for t in R['T']:
            w.writerow([t['label'], '; '.join(name_of(k) for k in mem.get(t['team'], [])), LABELS[t['won']] if t['won'] is not None else '', t['paid'], t['lost'], t['rent'], t['points']])
        w.writerow([]); w.writerow(['Sale', 'Firm', 'Bids', 'What happened'])
        for e in R['log']:
            w.writerow([e['sale'] or 'lot', LABELS[e['firm']], '; '.join(f'{tname(R, int(k))}: {v}' for k, v in e['bids'].items()), ' '.join(e['notes'])])
    return Response(buf.getvalue(), mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=UDC_table_auction_results.csv'})

# ---------------------------------------------------------------- practice games (no sign-in)
@app.route('/game-a')
def game_a(): return send_file(os.path.join(APP_DIR, 'games', 'market_lab_game_A.html'))

@app.route('/game-b')
def game_b(): return send_file(os.path.join(APP_DIR, 'games', 'practice_market_game_B.html'))

@app.route('/lab')
def lab(): return redirect(url_for('game_a'))

@app.route('/rules')
def rules(): return send_file(os.path.join(APP_DIR, 'rules_for_AI.md'), mimetype='text/markdown')
