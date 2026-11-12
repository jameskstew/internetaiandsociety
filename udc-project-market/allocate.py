"""UDC allocation: Week 3 case groups (7 firms x 5) and project groups (8 groups of 4-5).
Usage: python3 allocate.py forms_export.xlsx out.xlsx   (or --demo out.xlsx)"""
import sys, re, numpy as np, pandas as pd
from scipy.optimize import linear_sum_assignment
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

FIRMS = """Palantir|Anthropic|SoftBank|Scattered Spider|Ant Group|Hugging Face|Blue Yonder and project44|Telegram|Baillie Gifford|Bloomberg|Polymarket and Kalshi|Binance|Finding alpha: satellites and alternative data|Safaricom and M-Pesa|Sama and Scale AI|TSMC|Shein and Temu|Seeking Alpha|Tencent and WeChat|Google DeepMind|Blackboard (Anthology)|Clearview AI|Workday and AI hiring|Cybercrime as a service|Oura|Facebook and Instagram (Meta)|Compute markets|Bending Spoons|King and Tripledot|Kiva""".split('|')
LABELS = [f"{i+1}. {f}" for i, f in enumerate(FIRMS)]
ROLES = ['Group Coordinator', 'Data and Evidence Lead', 'Design Lead', 'Theory Specialist']
PROGS = ['Data and Artificial Intelligence Ethics', 'Data, Inequality and Society', 'Future Governance', 'Management of Bioeconomy, Innovation and Governance', 'Other']
K, UNR, SLACK, POOL = 7, 8, 3, 10
N_CASE, CASE_SIZE, N_PROJ = 7, 5, 9

def firm_index(v):
    if not isinstance(v, str) or not v.strip(): return None
    m = re.match(r'\s*(\d+)\.', v)
    if m: return int(m.group(1)) - 1
    for i, f in enumerate(FIRMS):
        if f.lower() in v.lower(): return i
    return None

def read_forms(path):
    df = pd.read_excel(path) if path.endswith('xlsx') else pd.read_csv(path)
    col = lambda pat: next((c for c in df.columns if re.search(pat, str(c), re.I)), None)
    name_c = col(r'full name') or col(r'^name')
    mail_c = col(r'email')
    mode_c = col(r'take part')
    choice_c = [col(rf'\b{o} choice') for o in ['1st','2nd','3rd','4th','5th','6th','7th']]
    roles_c = col(r'project roles') or col(r'two roles')
    alias_c = col(r'pseudonym')
    avoid_c = col(r'really not want')
    other_c = col(r'anything else')
    prog_c = col(r'programme are you')
    credit_c = col(r'credit or class only')
    join_c = col(r'join a group project')
    part_c = col(r'already agreed')
    S = []
    for _, r in df.iterrows():
        prefs = []
        for c in choice_c:
            f = firm_index(r.get(c)) if c else None
            if f is not None and f not in prefs: prefs.append(f)   # duplicates count as skipped
        roles = [i for i, ro in enumerate(ROLES) if isinstance(r.get(roles_c), str) and ro.lower() in r.get(roles_c).lower()]
        mode = str(r.get(mode_c, ''))
        al = r.get(alias_c) if alias_c else None
        al = al.strip() if isinstance(al, str) else ''
        S.append(dict(name=str(r.get(name_c, '')), email=str(r.get(mail_c, '')), alias=al, prefs=prefs, roles=roles,
                      online=mode.lower().startswith('online'), avoid=firm_index(r.get(avoid_c)) if avoid_c else None,
                      other=str(r.get(other_c, '')) if other_c and isinstance(r.get(other_c), str) else '',
                      prog=str(r.get(prog_c, '')) if prog_c else '',
                      class_only='class only' in str(r.get(credit_c, '')).lower(),
                      join=str(r.get(join_c, '')).strip().lower().split(' ')[0] if join_c else '',
                      partners=[e.lower() for e in re.findall(r'[\w.+-]+@[\w.-]+', str(r.get(part_c, '')))] if part_c else []))
    return S

def demo(n=29, seed=7):
    rng = np.random.default_rng(seed)
    w = 1/np.arange(1, 31)**0.9; w = w[rng.permutation(30)]; w /= w.sum()
    rw = np.array([0.12, 0.30, 0.38, 0.20])
    S = []
    for i in range(n):
        S.append(dict(name=f'Student {i+1:02d}', email=f'student{i+1:02d}@example.ac.uk',
                      prefs=list(rng.choice(30, K, replace=False, p=w)), roles=list(rng.choice(4, 2, replace=False, p=rw)),
                      online=rng.random() < 0.15, avoid=None, other='',
                      prog=PROGS[rng.choice(len(PROGS), p=[0.52, 0.12, 0.15, 0.11, 0.10])]))
    for s in S: s.update(class_only=False, join='', partners=[])
    S[-1].update(class_only=True, join='no'); S[-2].update(class_only=True, join='yes')
    trio = [0, 5, 9]
    for i in trio:
        S[i]['partners'] = [S[j]['email'] for j in trio if j != i]
        S[i]['prefs'] = list(S[0]['prefs'])            # a group agrees its choices together
    return S

def rank(s, f):
    if f is None: return 0
    return s['prefs'].index(f) + 1 if f in s['prefs'] else UNR

def borda(S, skip=None, weight=None):
    sc = np.zeros(30)
    for i, s in enumerate(S):
        ps = [f for f in s['prefs'] if skip is None or f != skip[i]]
        for k, f in enumerate(ps): sc[f] += (weight[i] if weight is not None else 1) * (K - k)
    return sc

def assign(S, firms, sizes, weight=None, forbid=None):
    slots = [f for f, z in zip(firms, sizes) for _ in range(z)]
    C = np.zeros((len(S), len(slots)))
    for i, s in enumerate(S):
        for j, f in enumerate(slots):
            c = rank(s, f) ** 2 * (weight[i] if weight is not None else 1)
            if forbid is not None and forbid[i] == f: c += 1e6
            if s['avoid'] == f: c += 1e4
            C[i, j] = c
    r, c = linear_sum_assignment(C)
    out = [None] * len(S)
    for i, j in zip(r, c): out[i] = slots[j]
    return out

def sizes_for(n, groups):
    base, extra = divmod(n, groups)
    return [base + 1] * extra + [base] * (groups - extra)

def in_project(s):
    """Credit students always; class-only students only if they said Yes."""
    return not s.get('class_only') or s.get('join') == 'yes'

def preformed(S):
    """Groups formed in advance: every member must name all the others (by email). Returns (groups, problems)."""
    em = {s['email'].strip().lower(): i for i, s in enumerate(S)}
    groups, probs, seen = [], [], set()
    for i, s in enumerate(S):
        if i in seen or not s.get('partners'): continue
        mem = {i} | {em[e] for e in s['partners'] if e in em}
        missing = [e for e in s['partners'] if e not in em]
        mutual = all(set(S[j].get('partners', [])) | {S[j]['email'].lower()} == {S[k]['email'].lower() for k in mem} for j in mem)
        if missing: probs.append(f"{s['name']}: named someone who has not filled in the form ({', '.join(missing)})")
        elif not mutual: probs.append(f"{s['name']}: names do not match up (every member must name all the others)")
        elif len(mem) > 4: probs.append(f"{s['name']}: group of {len(mem)} is too big (max 4)")
        elif not all(in_project(S[j]) for j in mem): probs.append(f"{s['name']}: a member is not doing the group project")
        else:
            groups.append(sorted(mem)); seen |= mem; continue
        seen |= {i}
    return groups, probs

def allocate(S):
    """Project first, on the MOST popular firms; Week 3 case on the next most popular (less popular) firms.
    The two sets never overlap, so nobody can get the same firm twice."""
    N = len(S)
    P = [i for i in range(N) if in_project(S[i])]
    groups, probs = preformed(S)
    full = S
    S = [full[i] for i in P]
    loc = {i: k for k, i in enumerate(P)}
    groups_l = [[loc[i] for i in g] for g in groups]
    n = len(S)
    n_proj = max(1, round(n / 4))
    sc = borda(S)
    order = list(np.argsort(-sc))
    proj_firms = order[:n_proj]
    comp = np.ones(n)
    # exact optimisation of project teams (scipy MILP): firm choices + role cover + room/online mix
    from scipy.optimize import milp, LinearConstraint, Bounds
    G = len(proj_firms)
    nx = n * G; nu = G * 4; nv = G; nd = 2 * G; ne = G   # x[s,g], u[g,r] role missing, v[g] lonely in-room person, size above/below 4
    X = lambda s, g: s * G + g; Uv = lambda g, r: nx + g * 4 + r; Vv = lambda g: nx + nu + g
    cobj = np.zeros(nx + nu + nv + nd + ne); lb = np.zeros_like(cobj); ub = np.ones_like(cobj); ub[nx+nu+nv:] = 2; ub[nx+nu+nv+nd:] = 5
    Ev = lambda g: nx + nu + nv + nd + g
    progs = [p for p in set(x.get('prog', '') for x in S) if p]
    big = max(progs, key=lambda p: sum(x.get('prog') == p for x in S)) if progs else None
    cap = int(np.ceil(sum(x.get('prog') == big for x in S) / G)) if big else n
    Dp = lambda g: nx + nu + nv + 2 * g; Dm = lambda g: nx + nu + nv + 2 * g + 1
    for s_ in range(n):
        for g in range(G):
            f = proj_firms[g]; c = rank(S[s_], f) ** 2 * comp[s_]
            if S[s_]['avoid'] == f: c += 1e4
            cobj[X(s_, g)] = c
    cobj[nx:nx + nu] = 60; cobj[nx + nu:nx + nu + nv] = 25; cobj[nx + nu + nv:nx + nu + nv + nd] = 12; cobj[nx + nu + nv + nd:] = 15
    A, lo, hi = [], [], []
    for s_ in range(n):                                   # each student in one team
        row = np.zeros_like(cobj); row[[X(s_, g) for g in range(G)]] = 1; A.append(row); lo.append(1); hi.append(1)
    for g in range(G):                                    # team sizes 4-5 (as computed)
        row = np.zeros_like(cobj); row[[X(s_, g) for s_ in range(n)]] = 1; A.append(row); lo.append(3); hi.append(5)
        row = np.zeros_like(cobj); row[[X(s_, g) for s_ in range(n)]] = 1; row[Dp(g)] = -1; row[Dm(g)] = 1; A.append(row); lo.append(4); hi.append(4)
        for r in range(4):                                # role r covered, or u[g,r] = 1
            row = np.zeros_like(cobj); row[[X(s_, g) for s_ in range(n) if r in S[s_]['roles']]] = 1; row[Uv(g, r)] = 1
            A.append(row); lo.append(1); hi.append(np.inf)
        # in-room count must be 0 or >= 2: in_room >= 2*y - ... approximated: penalise exactly one in-room person
        inroom = [X(s_, g) for s_ in range(n) if not S[s_]['online']]
        row = np.zeros_like(cobj); row[inroom] = 1; row[Vv(g)] = 1; A.append(row); lo.append(2); hi.append(np.inf)
        # spread the largest programme: no team more than its fair share (soft, penalty 15 per extra)
        row = np.zeros_like(cobj); row[[X(s_, g) for s_ in range(n) if S[s_].get('prog') == big]] = 1; row[Ev(g)] = -1
        A.append(row); lo.append(-np.inf); hi.append(cap)
    for grp in groups_l:                                  # groups formed in advance stay together
        for a_, b_ in zip(grp, grp[1:]):
            for g in range(G):
                row = np.zeros_like(cobj); row[X(a_, g)] = 1; row[X(b_, g)] = -1; A.append(row); lo.append(0); hi.append(0)
    total = np.zeros_like(cobj); total[:nx] = 1; A.append(total); lo.append(n); hi.append(n)
    res = milp(cobj, constraints=LinearConstraint(np.array(A), lo, hi), integrality=np.ones_like(cobj), bounds=Bounds(lb, ub), options={'time_limit': 60})
    xs = res.x[:nx].reshape(n, G)
    projP = [proj_firms[int(np.argmax(xs[s_]))] for s_ in range(n)]
    S, n = full, N
    proj = [None] * n
    for k, i in enumerate(P): proj[i] = projP[k]
    order = list(np.argsort(-borda(S)))
    # Week 3 case: less popular firms; students with a poor project choice count double
    w = np.array([2.0 if f is not None and rank(s, f) > 2 else 1.0 for s, f in zip(S, proj)])
    # choose the 7 case firms from the next POOL most popular (not the project ones) that fit students best
    from itertools import combinations
    pool = [f for f in order if f not in proj_firms][:POOL]
    def cost(fs, out):
        return sum((rank(S[i], out[i]) ** 2) * w[i] + (50 if rank(S[i], out[i]) > K else 0) for i in range(n))
    best = None
    for fs in combinations(pool, N_CASE):
        out = assign(S, list(fs), sizes_for(n, N_CASE), weight=w); c = cost(fs, out)
        if best is None or c < best[0]: best = (c, list(fs), out)
    _, case_firms, case = best
    return case_firms, case, proj_firms, proj, groups, probs

# ---------------- spreadsheet ----------------
HEAD = PatternFill('solid', fgColor='0F766E'); HFONT = Font(bold=True, color='FFFFFF', name='Arial')
FLAG = PatternFill('solid', fgColor='FBEFD9'); BAD = PatternFill('solid', fgColor='FDECEC')
def sheet(wb, title, header, rows, widths):
    ws = wb.create_sheet(title); ws.append(header)
    for c in ws[1]: c.fill, c.font = HEAD, HFONT
    for r in rows: ws.append(r)
    for i, w in enumerate(widths, 1): ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row: c.alignment = Alignment(wrap_text=True, vertical='top'); c.font = Font(name='Arial')
    ws.freeze_panes = 'A2'
    return ws

def write(S, res, out, is_demo):
    case_firms, case, proj_firms, proj, groups, probs = res
    n = len(S)
    wb = Workbook(); ws = wb.active; ws.title = 'How to use'
    lines = ['UDC allocation: Week 3 case groups and group project teams',
             'DEMO DATA: 29 made-up students (2 class only, one of whom joins the project) and one group of 3 formed in advance. Replace with the real Forms export.' if is_demo else 'Allocation from the Microsoft Forms export.',
             '',
             'How it works',
             '1. Students rank 7 of the 30 firms and pick 2 roles in Microsoft Forms.',
             '2. Export the Forms responses to Excel (Responses > Open in Excel) and send the file to Claude, who runs the allocation and fills in this workbook.',
             '3. Popularity: 1st choice = 7 points ... 7th choice = 1 point. Project teams are formed around the 7 most popular firms, so people with similar choices end up together (aiming for 4; some 3 or 5). Teams then BID for their actual firm (see auction.py and the Teams sheet).',
             '4. The Week 3 case uses the NEXT 7 most popular firms (less popular, but still chosen by several students). The two sets never overlap, so nobody works on the same firm twice. Students who got a lower project choice count double for the case.',
             '5. Project teams are balanced: all 4 roles covered, nobody the only person in the room, and the largest programme (Data and AI Ethics) spread across teams rather than bunched. Balancing moves a few students down their list.',
             '6. Check the Students sheet: orange = got none of their 7 choices (send Round 2 form); red = below top 3 for both pieces of work (check with them).',
             '7. You can change any group by hand on the Students sheet; the Summary updates automatically.',
             '',
             'Class-only students do the Week 3 case; they join a project team only if they answered Yes.',
             'Groups formed in advance (3 or 4 people who all name each other by email) are kept together in one project team; requests that do not match up are listed on the Check sheet.',
             'Sheets: Summary, Case groups, Project teams, Teams (auction start), Students, Round 2, Check, Firms, Responses.']
    for i, t in enumerate(lines, 1):
        ws.cell(i, 1, t).font = Font(name='Arial', bold=(i in (1, 4)), size=14 if i == 1 else 11)
    ws.column_dimensions['A'].width = 140
    # Students sheet (the master; other sheets reference it)
    rows = []
    for i, s in enumerate(S):
        cr, pr = rank(s, case[i]), rank(s, proj[i])
        rows.append([s['name'], s['email'], s.get('prog', '') + (' [class only]' if s.get('class_only') else ''), 'Online' if s['online'] else 'In the room',
                     '; '.join(LABELS[f] for f in s['prefs']), ', '.join(ROLES[r] for r in s['roles']),
                     LABELS[case[i]], cr if cr <= K else 'not chosen', (f"Team {proj_firms.index(proj[i]) + 1} ({LABELS[proj[i]]})" if proj[i] is not None else 'Not doing the project (class only)'), (pr if pr <= K else 'not chosen') if proj[i] is not None else '', s['other']])
    wsS = sheet(wb, 'Students', ['Name', 'Email', 'Programme', 'Takes part', 'Choices (1st to 7th)', 'Roles (happy to take on)',
                                 'Week 3 case firm', 'Case: choice no.', 'Project team (shared interest)', 'Interest firm: choice no.', 'Notes from form'], rows,
                [18, 26, 28, 12, 60, 34, 30, 12, 30, 12, 30])
    for r in range(2, n + 2):
        g, ii = wsS.cell(r, 8).value, wsS.cell(r, 10).value
        if g == 'not chosen' or ii == 'not chosen':
            for c in wsS[r]: c.fill = FLAG
        elif isinstance(g, int) and isinstance(ii, int) and g > 3 and ii > 3:
            for c in wsS[r]: c.fill = BAD
    # Case groups
    rows = []
    for f in case_firms:
        mem = [i for i in range(n) if case[i] == f]
        rows.append([f'Team {t}', LABELS[f], len(mem), '\n'.join(f"{S[i]['name']} (choice {rank(S[i], f) if rank(S[i], f) <= K else '-'})" for i in mem)])
    sheet(wb, 'Case groups', ['Week 3 case firm', 'Students', 'Members (their choice number)'], rows, [40, 10, 60])
    # Project teams
    rows = []
    for t, f in enumerate(proj_firms, 1):
        mem = [i for i in range(n) if proj[i] == f]
        have = set(r for i in mem for r in S[i]['roles'])
        missing = [ROLES[r] for r in range(4) if r not in have]
        rows.append([f'Team {t}', LABELS[f], len(mem), '\n'.join(f"{S[i]['name']} ({', '.join(ROLES[r] for r in S[i]['roles'])}){' [online]' if S[i]['online'] else ''}" for i in mem),
                     'All 4 roles covered' if not missing else 'Missing: ' + ', '.join(missing),
                     sum(S[i]['online'] for i in mem), '; '.join(sorted(set(S[i].get('prog','') for i in mem if S[i].get('prog')))) ])
    wsP = sheet(wb, 'Project teams', ['Team', 'Shared interest (firm most members chose; teams still bid)', 'Students', 'Members (roles they are happy with)', 'Role check', 'Online', 'Programmes'], rows, [9, 40, 10, 70, 30, 8, 40])
    for r in range(2, len(rows) + 2):
        if not str(wsP.cell(r, 5).value).startswith('All'): wsP.cell(r, 5).fill = BAD
    # Teams sheet: the starting state for the auction (auction.py reads this)
    trow = []
    for t, f in enumerate(proj_firms, 1):
        mem = [i for i in range(n) if proj[i] == f]
        trow.append([t, '; '.join(S[i]['name'] for i in mem), ', '.join(str(case[i] + 1) for i in mem), 100, '', 0, 0])
    sheet(wb, 'Teams', ['Team', 'Members', 'Cannot bid for (Week 3 case firms, by number)', 'Points left', 'Firm won', 'Paid for firm', 'Rent paid'], trow, [8, 70, 22, 12, 40, 12, 10])
    # Round 2
    rows = []
    open_case = [LABELS[f] for f in case_firms]; open_proj = [LABELS[f] for f in proj_firms if sum(1 for x in proj if x == f) < 5]
    for i, s in enumerate(S):
        if rank(s, case[i]) > K: rows.append([s['name'], 'Week 3 case', LABELS[case[i]], 'Could swap into: ' + '; '.join(open_case)])
        if proj[i] is not None and rank(s, proj[i]) > K: rows.append([s['name'], 'Group project', LABELS[proj[i]], 'Teams with a free place: ' + ('; '.join(open_proj) or 'none (offer a swap)')])
    sheet(wb, 'Round 2', ['Student', 'Which allocation', 'Placed in (not one of their choices)', 'Options for the Round 2 form'], rows or [['Nobody needs Round 2', '', '', '']], [20, 16, 36, 80])
    # Check: things for the Course Organiser to follow up
    rows = [['Group formed in advance', ', '.join(S[i]['name'] for i in g), 'Kept together in project team: ' + LABELS[proj[g[0]]]] for g in groups]
    rows += [['Group request NOT used', p_, 'Contact them: placed individually for now'] for p_ in probs]
    rows += [['Class only', s['name'], 'Joins a project team' if s.get('join') == 'yes' else ('Not sure: not in a project team yet, ask them' if s.get('join') == 'not' else 'Week 3 case only')] for s in S if s.get('class_only')]
    sheet(wb, 'Check', ['What', 'Who', 'Action'], rows or [['Nothing to check', '', '']], [26, 60, 60])
    # Firms
    sheet(wb, 'Firms', ['No.', 'Firm', 'Week 3 case?', 'Project?', 'Popularity score (Borda)'],
          [[i + 1, FIRMS[i], 'Yes' if i in case_firms else '', 'Yes' if i in proj_firms else '', int(borda(S)[i])] for i in range(30)], [6, 44, 12, 10, 20])
    # Responses (raw)
    sheet(wb, 'Responses', ['Name', 'Email', 'Online?', '1st', '2nd', '3rd', '4th', '5th', '6th', '7th', 'Roles'],
          [[s['name'], s['email'], 'Yes' if s['online'] else 'No'] + [LABELS[f] for f in s['prefs']] + [''] * (K - len(s['prefs'])) + [', '.join(ROLES[r] for r in s['roles'])] for s in S],
          [18, 26, 8] + [24] * 7 + [34])
    # Summary with live formulas from Students sheet
    wsU = wb.create_sheet('Summary', 0)
    wsU['A1'] = 'Summary (updates if you edit the Students sheet)'; wsU['A1'].font = Font(name='Arial', bold=True, size=14)
    hdr = ['', 'Week 3 case', 'Group project']
    for j, h in enumerate(hdr, 1):
        c = wsU.cell(3, j, h); c.fill, c.font = HEAD, HFONT
    labels = [('Got their 1st choice', '=1'), ('Got their 2nd choice', '=2'), ('Got their 3rd choice', '=3'), ('Got their 4th to 7th choice', None), ('Got none of their 7 (Round 2)', '"not chosen"')]
    for k, (lab, crit) in enumerate(labels, 4):
        wsU.cell(k, 1, lab)
        for j, col in [(2, 'H'), (3, 'J')]:
            rng_ = f"Students!{col}2:{col}{n+1}"
            if crit is None: f = f'=COUNTIFS({rng_},">=4",{rng_},"<=7")'
            elif crit.startswith('"'): f = f'=COUNTIF({rng_},{crit})'
            else: f = f'=COUNTIF({rng_},{crit[1:]})'
            wsU.cell(k, j, f)
    wsU.cell(9, 1, 'Students'); wsU.cell(9, 2, f'=COUNTA(Students!A2:A{n+1})'); wsU.cell(9, 3, f'=COUNTA(Students!A2:A{n+1})')
    wsU.cell(11, 1, 'Below top 3 in both (check with them)')
    wsU.cell(11, 2, f'=SUMPRODUCT((Students!H2:H{n+1}>3)*(Students!J2:J{n+1}>3))')
    wsU.cell(12, 1, 'Project teams covering all 4 roles')
    wsU.cell(12, 2, f'=COUNTIF(\'Project teams\'!D2:D{len(proj_firms)+1},"All*")&" of {len(proj_firms)}"')
    wsU.column_dimensions['A'].width = 42; wsU.column_dimensions['B'].width = 16; wsU.column_dimensions['C'].width = 16
    for row in wsU.iter_rows():
        for c in row:
            if c.font != HFONT and not (c.row == 1): c.font = Font(name='Arial')
    wb.save(out)

if __name__ == '__main__':
    is_demo = sys.argv[1] == '--demo'
    S = demo() if is_demo else read_forms(sys.argv[1])
    for s in S:                                   # organiser's copy: show each real name with its pseudonym
        if s.get('alias'): s['name'] = f"{s['name']} ({s['alias']})"
    res = allocate(S)
    write(S, res, sys.argv[2], is_demo)
    case_firms, case, proj_firms, proj, groups, probs = res
    cr = [rank(s, f) for s, f in zip(S, case)]; pr = [rank(s, f) for s, f in zip(S, proj) if f is not None]
    print('case top3', sum(r <= 3 for r in cr), 'none', sum(r > K for r in cr), '| proj top3', sum(r <= 3 for r in pr), 'none', sum(r > K for r in pr))


def reshuffle(S, team, movers, firms):
    """Move the students in `movers` (indices) to a different project team, keeping everyone else where they are.
    team[i] = team index (0..G-1) or None; firms[g] = the firm each team was formed around.
    Same objective as allocate(): firm rank, all four roles, nobody alone in the room, size near 4, programme spread.
    Returns (new_team, ok, message)."""
    from scipy.optimize import milp, LinearConstraint, Bounds
    P = [i for i in range(len(S)) if team[i] is not None]
    n, G = len(P), len(firms)
    if not movers: return list(team), True, 'Nobody asked to move.'
    nx, nu, nv, nd, ne = n * G, G * 4, G, 2 * G, G
    X = lambda s, g: s * G + g; Uv = lambda g, r: nx + g * 4 + r; Vv = lambda g: nx + nu + g
    Dp = lambda g: nx + nu + nv + 2 * g; Dm = lambda g: Dp(g) + 1; Ev = lambda g: nx + nu + nv + nd + g
    c = np.zeros(nx + nu + nv + nd + ne); lb = np.zeros_like(c); ub = np.ones_like(c); ub[nx + nu + nv:] = 5
    sub = [S[i] for i in P]
    progs = [p for p in set(x.get('prog', '') for x in sub) if p]
    big = max(progs, key=lambda p: sum(x.get('prog') == p for x in sub)) if progs else None
    cap = int(np.ceil(sum(x.get('prog') == big for x in sub) / G)) if big else n
    for k, i in enumerate(P):
        for g in range(G):
            c[X(k, g)] = rank(S[i], firms[g]) ** 2 + (1e4 if S[i].get('avoid') == firms[g] else 0)
            if i in movers:
                if g == team[i]: ub[X(k, g)] = 0          # a mover must change team
            else:
                lb[X(k, g)] = ub[X(k, g)] = 1.0 if g == team[i] else 0.0   # everyone else stays
    c[nx:nx + nu] = 60; c[nx + nu:nx + nu + nv] = 25; c[nx + nu + nv:nx + nu + nv + nd] = 12; c[nx + nu + nv + nd:] = 15
    A, lo, hi = [], [], []
    def row(): return np.zeros_like(c)
    for k in range(n):
        r_ = row(); r_[[X(k, g) for g in range(G)]] = 1; A.append(r_); lo.append(1); hi.append(1)
    for g in range(G):
        r_ = row(); r_[[X(k, g) for k in range(n)]] = 1; A.append(r_); lo.append(3); hi.append(5)
        r_ = row(); r_[[X(k, g) for k in range(n)]] = 1; r_[Dp(g)] = -1; r_[Dm(g)] = 1; A.append(r_); lo.append(4); hi.append(4)
        for ro in range(4):
            r_ = row(); r_[[X(k, g) for k in range(n) if ro in sub[k]['roles']]] = 1; r_[Uv(g, ro)] = 1; A.append(r_); lo.append(1); hi.append(np.inf)
        r_ = row(); r_[[X(k, g) for k in range(n) if not sub[k]['online']]] = 1; r_[Vv(g)] = 1; A.append(r_); lo.append(2); hi.append(np.inf)
        r_ = row(); r_[[X(k, g) for k in range(n) if sub[k].get('prog') == big]] = 1; r_[Ev(g)] = -1; A.append(r_); lo.append(-np.inf); hi.append(cap)
    res = milp(c, constraints=LinearConstraint(np.array(A), lo, hi), integrality=np.ones_like(c), bounds=Bounds(lb, ub), options={'time_limit': 60})
    if res.x is None:
        return list(team), False, 'No arrangement keeps every team at 3 to 5 people with these moves. Try again with more (or fewer) students moving, or move people by hand.'
    xs = res.x[:nx].reshape(n, G)
    new = list(team)
    for k, i in enumerate(P): new[i] = int(np.argmax(xs[k]))
    return new, True, f'Moved {len(movers)} student(s).'
