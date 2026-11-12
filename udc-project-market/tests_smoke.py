"""End-to-end smoke test with demo data and a fake Microsoft Forms export: python3 tests_smoke.py "$PWD" """
import os, sys, tempfile, re, io
d = tempfile.mkdtemp(); os.environ.update(UDC_DB=d+'/t.sqlite', UDC_ADMINS='organiser', UDC_ADMIN_PASSWORD='secret-pass')
os.environ.pop('UDC_DEV_LOGIN', None)
sys.path.insert(0, sys.argv[1]); os.chdir(sys.argv[1])
import pandas as pd
import app as M, allocate as A
c = M.app.test_client()
def login(alias, pin, pin2=''):
    return c.post('/login', data={'alias': alias, 'pin': pin, 'pin2': pin2}, follow_redirects=True).data.decode()
assert 'Wrong admin password' in login('organiser', 'nope')
assert 'Admin' in login('organiser', 'secret-pass')
assert c.post('/admin', data={'act': 'demo'}).status_code == 302
# a fake Forms export: 3 students, two formed a group in advance, one duplicate pseudonym, one blank
cols = {'Name': ['Ann Real', 'Ben Real', 'Cat Real', 'Dan Real'], 'Email': ['ann@ed.ac.uk', 'ben@ed.ac.uk', 'cat@ed.ac.uk', 'dan@ed.ac.uk'],
        'Choose a pseudonym for the online market': ['Falcon', 'Otter', 'falcon', None],
        'Which programme are you on?': ['Future Governance'] * 4, 'Are you taking this course for credit or class only?': ['For credit (assessed)'] * 4,
        'How do you usually take part in class?': ['In the room (1.55, Edinburgh Futures Institute)'] * 4,
        'For the group project only: which two roles would you be happy to take on?': ['Design Lead;Theory Specialist;'] * 4,
        'Group project only: have you already agreed to work with other students? (Optional)': ['ben@ed.ac.uk', 'ann@ed.ac.uk', '', '']}
for k, o in enumerate(['1st', '2nd', '3rd', '4th', '5th', '6th', '7th']):
    cols[f'Your {o} choice of firm'] = [f'{k+1}. {A.FIRMS[k]} — text'] * 4
buf = io.BytesIO(); pd.DataFrame(cols).to_excel(buf, index=False); buf.seek(0)
r = c.post('/admin', data={'act': 'import', 'export': (buf, 'export.xlsx')}, content_type='multipart/form-data', follow_redirects=True).data.decode()
print('import:', re.search(r'Imported[^<]*', r).group(0))
with M.app.app_context():
    rows = {x['email']: dict(x) for x in M.db().execute('select * from students')}
    assert 'falcon' in rows and 'otter' in rows and 'falcon2' in rows and 'noname04' in rows
    assert not any('Real' in str(v) or 'ed.ac.uk' in str(v) for x in rows.values() for v in x.values()), 'real names or emails stored'
    assert rows['falcon']['partners'] == '["otter"]' and rows['falcon']['roles'] == '[2, 3]'
print('no real names or emails stored: ok; partners and roles mapped: ok')
c.get('/logout')
assert 'We do not have that pseudonym' in login('Nobody', '1234')
assert 'First time' in login('Falcon', '12')
assert 'PIN set' in login('  FALCON ', '4321', '4321')
c.get('/logout'); assert 'Wrong PIN' in login('falcon', '0000')
assert 'Signed in as Falcon' in login('Falcon', '4321')
print('PIN flow: ok')
login('Otter', '1111', '1111')
for u in ['/', '/signup', '/team', '/practice', '/results', '/game-a', '/game-b']: assert c.get(u).status_code in (200, 302), u
c.get('/logout'); login('organiser', 'secret-pass')
r = c.post('/admin', data={'act': 'allocate'}, follow_redirects=True).data.decode(); print([l.strip() for l in r.split('\n') if 'Allocated' in l][:1])
with M.app.app_context():
    T = M.get('market')['T']; tf = [t['team'] for t in T if 'falcon' in t['emails']]; to = [t['team'] for t in T if 'otter' in t['emails']]
    print('group formed in advance kept together:', tf == to, '| members shown as', [t['members'] for t in T if 'falcon' in t['emails']])
c.post('/admin', data={'act': 'settings_a', 'game': 'B'})
for rnd in (1, 2, 3):
    c.post('/admin', data={'act': 'open_round'}); c.post('/admin', data={'act': 'demo_bids'})
    if rnd == 1:
        c.get('/logout'); login('Falcon', '4321'); g = c.get('/bid').data.decode(); assert 'Points left' in g
        fv = re.search(r'name=f1><option value="">None</option>\s*<option value=(\d+)', g).group(1)
        r = c.post('/bid', data={'f1': fv, 'p1': '30', 'boost': '0'}, follow_redirects=True).data.decode(); assert 'by Falcon' in r
        c.get('/logout'); login('organiser', 'secret-pass')
    c.post('/admin', data={'act': 'close_resolve', **({'final': '1'} if rnd == 3 else {})})
with M.app.app_context():
    m = M.get('market'); print('teams placed', sum(t['won'] is not None for t in m['T']), 'of', len(m['T']))
assert 'PIN reset' in c.post('/admin', data={'act': 'reset_pin', 'alias': 'Falcon'}, follow_redirects=True).data.decode()
assert c.get('/admin/allocation.xlsx').status_code == 200 and c.get('/admin/auction.xlsx').status_code == 200
# ---------------- Game A: sealed, lottery and falling clock runs
import time as _t
def run_a(settings, label):
    c.post('/admin', data={'act': 'fresh_run', 'run_label': label})
    c.post('/admin', data={'act': 'settings_a', 'game': 'A', **settings})
    for _ in range(40):
        with M.app.app_context():
            G = (M.get('market') or {}).get('A')
            if G and G['done']: break
        c.post('/admin', data={'act': 'a_open'})
        if settings.get('fmt') == 'clock':
            c.post('/admin', data={'act': 'a_clock'})
            with M.app.app_context():
                m = M.get('market'); cur = m['A']['cur']; t = [t for t in m['T'] if t['won'] is None and cur['firm'] not in t['excl']]
                if t:   # pretend the clock has run for 4 seconds, then a team member presses Stop
                    cur['start_at'] -= 4; M.put('market', m); mem = t[0]['emails'][0]
            if t:
                c.get('/logout'); c.post('/login', data={'alias': mem, 'pin': '2222', 'pin2': '2222'})
                if c.get('/bid').status_code != 200: raise SystemExit('bid page failed')
                j = c.post('/clock-stop').get_json(); c.get('/logout'); login('organiser', 'secret-pass')
                continue
        else:
            c.post('/admin', data={'act': 'a_demo'})
        c.post('/admin', data={'act': 'a_close'})
    with M.app.app_context():
        m = M.get('market'); G = m['A']
        won = [t['won'] for t in m['T']]
        assert None not in won and len(set(won)) == len(won), 'every team one firm, every firm one team'
        assert all(t['points'] >= -1e-6 for t in m['T'])
        print(label, '| sales', G['sale'], '| by lot', sum(e['outcome'] == 'lot' for e in G['log']),
              '| operator', round(sum(sum(e['pay'].values()) + sum(e['rent'].values()) for e in G['log']), 1))
    assert c.get('/results').status_code == 200
run_a({'fmt': 'sealed', 'price_a': 'second', 'tie': 'fastest', 'align': '1', 'cap': '75', 'step': '5'}, 'A sealed, second price, alignment')
run_a({'fmt': 'sealed', 'price_a': 'allpay', 'tie': 'void', 'demand_min': '40', 'step': '10', 'rent_rise': '5'}, 'A all-pay, void ties, demand minimum')
run_a({'fmt': 'lottery', 'order': 'random'}, 'A lottery')
run_a({'fmt': 'clock', 'clock_start': '100', 'clock_tick': '1', 'step': '10', 'demand_min': '0'}, 'A falling clock')
# a student sees the bid page during an open sealed sale
c.post('/admin', data={'act': 'fresh_run', 'run_label': 'check'}); c.post('/admin', data={'act': 'settings_a', 'game': 'A', 'fmt': 'sealed', 'step': '10', 'min_bid_a': '1', 'cap': '0'})
c.post('/admin', data={'act': 'a_open'}); c.get('/logout'); login('Falcon', '4321', '4321')
g = c.get('/bid').data.decode(); assert 'Worth to your team' in g or 'cannot bid' in g or 'already' in g, g[:500]
if 'Save our bid' in g:
    r = c.post('/bid', data={'amt': '7'}, follow_redirects=True).data.decode(); assert 'steps of' in r or 'minimum' in r or 'cap' in r, re.findall(r'class=flash>[^<]*', r)
    r = c.post('/bid', data={'amt': '10'}, follow_redirects=True).data.decode(); assert 'Saved bid' in r
print('student bid page and step check: ok')
# ---------------- betting, both systems
for sysm in ('pool', 'lmsr'):
    c.get('/logout'); login('organiser', 'secret-pass')
    c.post('/admin', data={'act': 'fresh_run', 'run_label': 'bet ' + sysm})
    c.post('/admin', data={'act': 'settings_a', 'game': 'A', 'fmt': 'sealed', 'step': '5', 'demand_min': '0'})
    c.post('/admin', data={'act': 'settings_bet', 'betting_open': 'on', 'bet_system': sysm, 'bet_cut': '5', 'bet_start': '100'})
    c.post('/admin', data={'act': 'a_prepare'})
    with M.app.app_context(): offered = M.get('market')['A']['offered']
    for who, opt in (('Falcon', str(offered[0])), ('Otter', str(offered[1]))):
        c.get('/logout'); login(who, {'Falcon': '4321', 'Otter': '1111'}[who])
        r = c.post('/bets', data={'q': 'top_price', 'opt': opt, 'stake': '20'}, follow_redirects=True).data.decode(); assert 'Bet placed' in r, r[:300]
        r = c.post('/bets', data={'q': 'rounds', 'opt': '9 or 10', 'stake': '10'}, follow_redirects=True).data.decode(); assert 'Bet placed' in r
    c.get('/logout'); login('organiser', 'secret-pass')
    for _ in range(30):
        with M.app.app_context():
            if M.get('market')['A']['done']: break
        c.post('/admin', data={'act': 'a_open'}); c.post('/admin', data={'act': 'a_demo'}); c.post('/admin', data={'act': 'a_close'})
    c.get('/logout'); login('Falcon', '4321'); assert 'closed' in c.get('/bets').data.decode()
    with M.app.app_context():
        w = {r['alias']: round(r['tokens'], 1) for r in M.db().execute('select * from wallet')}
        print(sysm, 'answers', M.get('market')['A']['bet_results'], '| wallets', w, '| operator betting income', M.get('bet_income'))
        assert M.db().execute('select count(*) from bets').fetchone()[0] == 0

print('all checks passed')
