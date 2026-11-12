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
for u in ['/', '/signup', '/team', '/practice', '/results', '/game-a', '/game-b']: assert c.get(u).status_code == 200, u
c.get('/logout'); login('organiser', 'secret-pass')
r = c.post('/admin', data={'act': 'allocate'}, follow_redirects=True).data.decode(); print([l.strip() for l in r.split('\n') if 'Allocated' in l][:1])
with M.app.app_context():
    T = M.get('market')['T']; tf = [t['team'] for t in T if 'falcon' in t['emails']]; to = [t['team'] for t in T if 'otter' in t['emails']]
    print('group formed in advance kept together:', tf == to, '| members shown as', [t['members'] for t in T if 'falcon' in t['emails']])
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
print('all checks passed')
