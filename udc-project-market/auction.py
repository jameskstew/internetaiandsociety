"""UDC group project firm auction, one round at a time.

  python3 auction.py STATE.xlsx BIDS.xlsx OUT.xlsx [--price second|first] [--rent 10] [--final]
  python3 auction.py --demo OUT.xlsx      (runs three made-up rounds on the demo teams)

STATE.xlsx: the allocation workbook (its 'Teams' sheet) or the OUT.xlsx of the previous round.
BIDS.xlsx: the Microsoft Forms export of the bid form (team number, firm 1..5, points 1..5, secret boost).

Rules (the operator is the course organiser):
- Each team starts with 100 points. Sealed bids on up to five firms.
- Secret boost: a team may pay the operator B points (max 25) to weight all its bids by (1 + B/50).
  The boost is paid win or lose, and only revealed after the round.
- The biggest (weighted) bids are awarded first; one firm per team, one team per firm.
- Price: 'second' (default, as Google ads): the winner pays the second-highest bid for that firm + 1,
  never more than its own bid. 'first': the winner pays its own bid.
- Rent: every team that wins nothing pays the operator a rent (default 10 points) to stay in the market.
- Bids over a team's points are scaled down; bids for a firm a member studied in Week 3, or a firm
  already taken, are ignored. --final gives any team still without a firm a free firm by lot.
"""
import sys, re, random
import numpy as np, pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

sys.path.insert(0, __file__.rsplit('/', 1)[0] if '/' in __file__ else '.')
from allocate import FIRMS, LABELS, sheet, HEAD, HFONT

WIN = PatternFill('solid', fgColor='CCEFE7'); BOOST = PatternFill('solid', fgColor='FBEFD9')
MAXBOOST = 25

def firm_no(v):
    if v is None or (isinstance(v, float) and np.isnan(v)): return None
    m = re.match(r'\s*(\d+)\.', str(v))
    if m: return int(m.group(1)) - 1
    for i, f in enumerate(FIRMS):
        if f.lower() in str(v).lower(): return i
    return None

def num(v):
    try:
        x = float(v); return 0 if np.isnan(x) else x
    except (TypeError, ValueError):
        m = re.search(r'\d+(\.\d+)?', str(v)); return float(m.group()) if m else 0

def load_state(path):
    wb = load_workbook(path, data_only=True)
    ws = wb['Teams']
    T = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if r[0] is None: continue
        T.append(dict(team=int(r[0]), members=r[1] or '', excl={int(x) - 1 for x in re.findall(r'\d+', str(r[2] or ''))},
                      points=float(r[3]), won=firm_no(r[4]) if r[4] else None, paid=float(r[5] or 0), rent=float(r[6] or 0),
                      boost_paid=float(r[7] or 0) if len(r) > 7 else 0))
    hist = []
    if 'All bids' in wb.sheetnames:
        hist = [list(r) for r in wb['All bids'].iter_rows(min_row=2, values_only=True) if r[0] is not None]
    ledger = []
    if 'Operator ledger' in wb.sheetnames:
        ledger = [list(r) for r in wb['Operator ledger'].iter_rows(min_row=2, values_only=True) if r[0] is not None and str(r[0]).isdigit()]
    rnd = 1 + max([int(h[0]) for h in hist], default=0)
    return T, hist, ledger, rnd

def read_bids(path):
    df = pd.read_excel(path) if path.endswith('xlsx') else pd.read_csv(path)
    col = lambda pat: next((c for c in df.columns if re.search(pat, str(c), re.I)), None)
    tc, bc = col(r'team number'), col(r'boost')
    B = {}
    for _, r in df.iterrows():
        t = int(num(r.get(tc)))
        bids = {}
        for k in range(1, 6):
            f = firm_no(r.get(col(rf'^firm {k}\b')))
            p = num(r.get(col(rf'^points for firm {k}\b')))
            if f is not None and p > 0: bids[f] = bids.get(f, 0) + p
        B[t] = dict(bids=bids, boost=min(MAXBOOST, num(r.get(bc))) if bc else 0)   # later rows overwrite earlier: last submission counts
    return B

def resolve(T, B, rnd, price='second', rent=10, final=False, seed=0, pool=None):
    rng = random.Random(seed + rnd)
    taken = {t['won'] for t in T if t['won'] is not None}
    notes, rows, ledger = [], [], []
    live = [t for t in T if t['won'] is None]
    eff = {}
    for t in live:
        b = B.get(t['team'], dict(bids={}, boost=0))
        boost = min(b['boost'], max(0, t['points']))
        bids = {f: p for f, p in b['bids'].items() if f not in t['excl'] and f not in taken}
        dropped = set(b['bids']) - set(bids)
        if dropped: notes.append(f"Team {t['team']}: ignored bids for {', '.join(LABELS[f] for f in dropped)} (studied in Week 3 or already taken)")
        avail = t['points'] - boost
        tot = sum(bids.values())
        if tot > avail and tot > 0:
            k = avail / tot; bids = {f: round(p * k, 1) for f, p in bids.items()}
            notes.append(f"Team {t['team']}: bids added up to {tot:g} but only {avail:g} points left after the boost; scaled down")
        t['points'] -= boost; t['boost_paid'] += boost
        if boost: ledger.append([rnd, t['team'], 'Secret boost', boost])
        w = 1 + boost / 50
        eff[t['team']] = {f: (p, p * w) for f, p in bids.items()}
        for f, p in bids.items(): rows.append([rnd, t['team'], LABELS[f], p, boost, round(p * w, 1), ''])
    # award biggest weighted bids first
    cand = sorted([(e, rng.random(), tm, f) for tm, d in eff.items() for f, (p, e) in d.items()], reverse=True)
    won = {}
    for e, _, tm, f in cand:
        if tm in won or f in taken: continue
        others = [eff[o][f][1] for o in eff if o != tm and f in eff[o]]
        own = eff[tm][f][0]
        ownw = eff[tm][f][1] / own if own else 1          # this team's boost weight
        # second price: the smallest bid that would still have beaten the runner-up, plus 1
        pay = own if price == 'first' else min(own, (max(others) / ownw + 1) if others else 1)
        pay = round(pay, 1)
        won[tm] = (f, pay); taken.add(f)
    byteam = {t['team']: t for t in T}
    for tm, (f, pay) in won.items():
        t = byteam[tm]; t['won'] = f; t['paid'] = pay; t['points'] -= pay
        ledger.append([rnd, tm, f'Paid for {LABELS[f]}', pay])
    for t in live:
        if t['team'] not in won:
            r_ = min(rent, max(0, t['points'])); t['points'] -= r_; t['rent'] += r_
            if r_: ledger.append([rnd, t['team'], 'Rent (no firm this round)', r_])
    for row in rows:
        tm, fl = row[1], row[2]
        if tm in won and LABELS[won[tm][0]] == fl: row[6] = f'WON, paid {won[tm][1]:g}'
    if final:
        free = [f for f in (pool or range(30)) if f not in taken] + [f for f in range(30) if f not in taken and pool and f not in pool]
        left = [t for t in T if t['won'] is None]; rng.shuffle(left)
        for t in left:
            ok = [f for f in free if f not in t['excl']]
            f = ok[0]; free.remove(f); t['won'] = f
            notes.append(f"Team {t['team']}: no firm after the last round; given {LABELS[f]} by lot (it can swap if another team agrees)")
    return rows, ledger, notes

def write(T, hist, ledger, notes, out, rnd, price, rent):
    wb = Workbook(); ws = wb.active; ws.title = 'Results'
    ws.append([f'Group project auction: results after round {rnd}']); ws['A1'].font = Font(name='Arial', bold=True, size=14)
    ws.append([f"Price rule: {'second-highest bid + 1 (as Google ads)' if price == 'second' else 'pay your own bid'}. Rent for teams with no firm: {rent} points a round. Secret boost: up to {MAXBOOST} points, weights all bids by (1 + boost/50)."])
    ws.append([])
    ws.append(['Team', 'Firm won', 'Paid for firm', 'Rent paid', 'Secret boosts paid', 'Points left'])
    for c in ws[4]: c.fill, c.font = HEAD, HFONT
    for t in sorted(T, key=lambda t: t['team']):
        ws.append([t['team'], LABELS[t['won']] if t['won'] is not None else 'Not yet: bids again next round', t['paid'], t['rent'], t['boost_paid'], round(t['points'], 1)])
    op = sum(x[3] for x in ledger)
    ws.append([]); ws.append(['Operator (course organiser) has collected', op, 'points in total'])
    ws.cell(ws.max_row, 1).font = Font(name='Arial', bold=True)
    for col, w in zip('ABCDEF', [44, 46, 14, 12, 18, 12]): ws.column_dimensions[col].width = w
    if notes:
        ws.append([]); ws.append(['Notes'])
        for n_ in notes: ws.append([n_])
    # all bids (revealed)
    wsB = sheet(wb, 'All bids', ['Round', 'Team', 'Firm', 'Points bid', 'Secret boost', 'Weighted bid', 'Result'], hist, [8, 8, 46, 12, 12, 14, 18])
    for r in range(2, len(hist) + 2):
        if wsB.cell(r, 7).value:
            for c in wsB[r]: c.fill = WIN
        elif wsB.cell(r, 5).value: wsB.cell(r, 5).fill = BOOST
    # display matrix for the screen: teams x firms bid on, this round
    for rr in sorted({h[0] for h in hist}):
      last = [h for h in hist if h[0] == rr]
      firms = sorted({h[2] for h in last}, key=lambda x: int(x.split('.')[0]))
      teams = sorted({h[1] for h in last})
      wsM = wb.create_sheet(f'Round {rr} on screen')
      wsM.append(['Firm'] + [f'Team {t}' for t in teams])
      for c in wsM[1]: c.fill, c.font = HEAD, HFONT
      for f in firms:
          row = [f]
          for t in teams:
              h = next((h for h in last if h[1] == t and h[2] == f), None)
              row.append((f"{h[3]:g}" + (f" (x{1 + h[4] / 50:.2f})" if h[4] else '')) if h else '')
          wsM.append(row)
          for j, t in enumerate(teams, 2):
              h = next((h for h in last if h[1] == t and h[2] == f), None)
              if h and h[6]: wsM.cell(wsM.max_row, j).fill = WIN; wsM.cell(wsM.max_row, j).font = Font(name='Arial', bold=True)
      wsM.column_dimensions['A'].width = 46
      for j in range(2, len(teams) + 2): wsM.column_dimensions[get_column_letter(j)].width = 14
    led = ledger + [['', '', 'Total collected by the operator', sum(x[3] for x in ledger)]]
    sheet(wb, 'Operator ledger', ['Round', 'Team', 'What for', 'Points'], led, [8, 8, 50, 10])
    sheet(wb, 'Teams', ['Team', 'Members', 'Cannot bid for (Week 3 case firms, by number)', 'Points left', 'Firm won', 'Paid for firm', 'Rent paid', 'Boosts paid'],
          [[t['team'], t['members'], ', '.join(str(f + 1) for f in sorted(t['excl'])), round(t['points'], 1), LABELS[t['won']] if t['won'] is not None else '', t['paid'], t['rent'], t['boost_paid']] for t in T],
          [8, 70, 22, 12, 40, 12, 10, 12])
    wb.save(out)

def demo_bids(T, rnd, seed=3):
    rng = np.random.default_rng(seed + rnd)
    pop = 1 / np.arange(1, 31) ** 0.8; pop = pop[np.random.default_rng(7).permutation(30)]
    B = {}
    for t in T:
        if t['won'] is not None: continue
        taken = {u['won'] for u in T if u['won'] is not None}
        ok = [f for f in range(30) if f not in t['excl'] and f not in taken]
        w = pop[ok] * rng.uniform(0.5, 1.5, len(ok))
        top = [ok[i] for i in np.argsort(-w)[:rng.integers(2, 6)]]
        boost = int(rng.choice([0, 0, 0, 10, 20])) if rnd == 1 else 0
        budget = t['points'] - boost
        sh = rng.dirichlet(np.ones(len(top)) * 1.5)
        pts = np.floor(sh * budget).astype(int)
        B[t['team']] = dict(bids={f: int(p) for f, p in zip(top, pts) if p > 0}, boost=boost)
    return B

if __name__ == '__main__':
    a = sys.argv[1:]
    price = a[a.index('--price') + 1] if '--price' in a else 'second'
    rent = float(a[a.index('--rent') + 1]) if '--rent' in a else 10
    if a[0] == '--demo':
        import subprocess, os
        here = os.path.dirname(os.path.abspath(__file__))
        st = os.path.join(here, '_demo_stage1.xlsx')
        subprocess.run([sys.executable, os.path.join(here, 'allocate.py'), '--demo', st], check=True, capture_output=True)
        T, hist, ledger, _ = load_state(st)
        notes = []
        for rnd in (1, 2, 3):
            B = demo_bids(T, rnd)
            rows, led, nts = resolve(T, B, rnd, price, rent, final=(rnd == 3))
            hist += rows; ledger += led; notes += [f'Round {rnd}: {x}' for x in nts]
            if all(t['won'] is not None for t in T): break
        write(T, hist, ledger, notes, a[1], rnd, price, rent)
        print('rounds', rnd, 'operator', sum(x[3] for x in ledger), [(t['team'], t['won'], t['paid'], t['rent'], t['boost_paid']) for t in T])
    else:
        T, hist, ledger, rnd = load_state(a[0])
        B = read_bids(a[1])
        rows, led, notes = resolve(T, B, rnd, price, rent, final='--final' in a)
        write(T, hist + rows, ledger + led, notes, a[2], rnd, price, rent)
        print('round', rnd, 'placed', sum(t['won'] is not None for t in T), 'of', len(T))
