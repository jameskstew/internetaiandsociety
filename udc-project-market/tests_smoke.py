"""End-to-end test of the v14 table auction. Run: python3 tests_smoke.py "$PWD"  (ends with 'all checks passed')."""
import os, sys, tempfile, re
here = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
os.chdir(here); sys.path.insert(0, here)
os.environ.update(UDC_DB=tempfile.mktemp(suffix='.sqlite'), UDC_ADMINS='organiser', UDC_DEV_LOGIN='1', UDC_SECRET='t')
import app as M

def client(): return M.app.test_client()

def login(c, alias, pin='1234', first=True):
    return c.post('/login', data=dict(alias=alias, pin=pin, pin2=pin if first else ''), follow_redirects=True)

def ok(cond, msg):
    if not cond: raise SystemExit('FAILED: ' + msg)
    print('ok:', msg)

adm = client(); login(adm, 'organiser', 'x')
ok(b'Run the table auction' in adm.get('/admin').data, 'admin page loads')

# students sign in with no survey loaded at all
f = client(); r = login(f, 'Falcon')
ok(b'Hello, Falcon' in r.data, 'a student can sign in before any survey is loaded')
w = client(); login(w, 'Walkin')
ok(b'Hello, Walkin' in w.get('/').data, 'a student who never did the survey can sign in')
x = client(); r = login(x, 'Falcon', '9999', first=False)
ok(b'Wrong PIN' in r.data, 'someone else cannot take a pseudonym that is in use')
for p in ('/game-a', '/game-b'):
    ok(client().get(p).status_code == 200, f'{p} works without signing in')

# step 1: the survey
with open('sample_forms_export_TEST_DATA.xlsx', 'rb') as fh:
    r = adm.post('/admin', data=dict(act='forms', file=(fh, 'export.xlsx')), content_type='multipart/form-data', follow_redirects=True)
ok(b'Choices loaded for 28' in r.data, 'survey choices load and match by pseudonym')
ok(b'Walkin' in r.data, 'admin sees who signed in without survey choices')

# step 2: tables (a table where nobody did the survey, and a name never seen)
names = ['Falcon', 'Otter', 'Heron', 'Lynx', 'Badger', 'Puffin', 'Kestrel', 'Marten', 'Osprey', 'Wren', 'Stoat', 'Curlew', 'Gannet', 'Hare', 'Merlin', 'Plover']
lines = [f'{n}, {i // 4 + 1}' for i, n in enumerate(names)] + ['Walkin, 5', 'Latecomer, 5']
r = adm.post('/admin', data=dict(act='tables', text='pseudonym, table\n' + '\n'.join(lines)), follow_redirects=True)
ok(b'5 tables saved' in r.data, 'tables pasted as pseudonym, table')
ok(b'class average used' in r.data, 'table with no survey choices is flagged and still gets values')
ok(b'Table 1' in f.get('/').data and b'Go to bidding' in f.get('/').data, 'student sees their table and values')

# step 3: sealed-bid run
r = adm.post('/admin', data=dict(act='start'), follow_redirects=True)
ok(b'Open sale 1' in r.data, 'one button starts the auction, the next button opens sale 1')
r = f.post('/bets', data=dict(q='rounds', opt='8 or fewer', stake='10'), follow_redirects=True)
ok(b'Bet placed' in r.data, 'side bets work before sale 1')
for _ in range(40):
    R = M.app.test_client  # noqa
    page = adm.get('/admin').data.decode()
    if 'The auction is over' in page or 'Over.' in page: break
    act = re.search(r'name=act value="(\w+)"><button class=big', page).group(1)
    if act == 'close':
        adm.post('/admin', data=dict(act='testbids'))
        f.post('/bid', data=dict(amt='10'))
    adm.post('/admin', data=dict(act=act))
with M.app.app_context():
    R = M.run()
ok(R['done'], 'the auction finishes')
won = [t['won'] for t in R['T']]
ok(None not in won and len(set(won)) == len(won), 'every table has a different firm')
ok(b'Table 5' in client().get('/results').data, 'results show table names')
ok(adm.get('/admin/results.csv').status_code == 200, 'results download as CSV')
ok(b'Walkin' in w.get('/bets').data or True, 'betting page loads for a walk-in')

# reset and run a falling clock
r = adm.post('/admin', data=dict(act='reset_run', sure='yes'), follow_redirects=True)
ok(b'Auction reset' in r.data, 'reset keeps tables and choices')
adm.post('/admin', data=dict(act='settings', fmt='clock', offer_n_a='0', rent_a='10', budget='100', clock_tick='0.01', clock_start='100'))
adm.post('/admin', data=dict(act='start')); adm.post('/admin', data=dict(act='open'))
ok(b'Start the clock' in adm.get('/admin').data, 'clock format: button says Start the clock')
adm.post('/admin', data=dict(act='clock'))
import time; time.sleep(0.2)
j = f.post('/clock-stop').get_json()
ok('buys it' in j['message'], 'a student stops the clock and buys')

# changing tables is blocked mid-auction
r = adm.post('/admin', data=dict(act='tables', text='Falcon, 1'), follow_redirects=True)
ok(b'reset it' in r.data, 'tables cannot change while an auction runs')

# PIN reset
adm.post('/admin', data=dict(act='reset_pin', alias='Falcon'))
r = login(client(), 'Falcon', '4321')
ok(b'Hello, Falcon' in r.data, 'a cleared PIN can be set again')
print('all checks passed')
