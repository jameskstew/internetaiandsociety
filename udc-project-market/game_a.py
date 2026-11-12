"""Game A for the live app: one firm per sale, teams bid or pass, every other team without a firm pays rent.

Pure functions only (no Flask), so the rules can be tested on their own. The rules match the market lab
(games/market_lab_game_A.html and rules_for_AI.md, Game A).
"""
import math, random

FORMATS = {'sealed': 'Sealed bids', 'clock': 'Falling clock (Dutch)', 'lottery': 'Lottery tickets'}
PRICES = {'second': 'Second-highest bid + 1 (never more than your own bid)', 'first': 'Pay your own bid',
          'allpay': 'Everyone pays their bid (losers lose their bids too)'}
TIES = {'fastest': 'Fastest bid wins', 'void': 'Tie voids the sale (offered again; a second tie withdraws it)',
        'rent': 'Team that has paid most rent wins', 'aligned': 'Most aligned team wins (highest value for the firm)',
        'points': 'Team with most points left wins', 'reoffer': 'Re-offer with a higher minimum (tied bid + one step)',
        'random': 'Random draw'}
ORDERS = {'most': 'Most wanted first', 'least': 'Least wanted first', 'random': 'Random'}

DEFAULTS = dict(fmt='sealed', price_a='second', tie='fastest', cap=0, step=10, min_bid_a=1, demand_min=0, align=0,
                rent_a=10, rent_rise=0, rent_max=50, offer_n_a=10, order='most', leftover=0.0, blocking=1,
                clock_start=100, clock_tick=2.0)


def team_values(member_prefs):
    """Each member ranks 7 firms (1st = 7 points ... 7th = 1); the team total is scaled so its favourite is worth 100."""
    v = [0.0] * 30
    for prefs in member_prefs:
        for k, f in enumerate(prefs[:7]): v[int(f)] += 7 - k
    top = max(v) or 1
    return [round(x * 100 / top, 1) for x in v]


def demand(all_prefs):
    """Survey demand per firm (Borda points over all students)."""
    d = [0.0] * 30
    for prefs in all_prefs:
        for k, f in enumerate(prefs[:7]): d[int(f)] += 7 - k
    return d


def sale_order(offered, dem, order, seed=0):
    fs = sorted(offered, key=lambda f: -dem[f])
    if order == 'least': fs = fs[::-1]
    elif order == 'random': random.Random(seed).shuffle(fs)
    return fs


def min_price(cfg, firm, dem, reoffer_min=None):
    """Minimum bid for this firm: the base minimum, or a demand-based minimum, or a re-offer minimum, whichever is highest."""
    m = float(cfg['min_bid_a'])
    if cfg['demand_min']:
        top = max(dem) or 1
        m = max(m, round(float(cfg['demand_min']) * dem[firm] / top))
    if reoffer_min: m = max(m, reoffer_min)
    return m


def cap_for(cfg, points):
    return points * cfg['cap'] / 100 if cfg['cap'] else points


def factor(cfg, value):
    return 0.5 + value / 100 if cfg['align'] else 1.0


def rent_rate(cfg, sale_no):
    return float(cfg['rent_a']) + float(cfg['rent_rise']) * (sale_no - 1)


def check_bid(cfg, team, amt, minp):
    """Returns an error message, or None if the bid is allowed."""
    if amt < minp - 1e-9: return f'The minimum bid for this firm is {minp:g}.'
    if amt > team['points'] + 1e-9: return f"Your team has only {team['points']:g} points."
    if amt > cap_for(cfg, team['points']) + 1e-9: return f"The cap is {cfg['cap']}% of your points: at most {cap_for(cfg, team['points']):g}."
    step = float(cfg['step'])
    if cfg['fmt'] != 'lottery' and abs(amt - minp) > 1e-9 and abs(amt / step - round(amt / step)) > 1e-9:
        return f'Bids go in steps of {step:g} (or exactly the minimum, {minp:g}).'
    return None


def resolve(cfg, T, firm, bids, minp, rng, ties_seen=0):
    """One sealed or lottery sale.
    T: active teams (dicts with team, points, rent, values). bids: {team_no: {'amt': x, 't': seconds}}.
    Returns dict(winner, price, pay={team: points paid for bids}, outcome, notes, reoffer_min)."""
    by = {t['team']: t for t in T}
    B = {k: b for k, b in bids.items() if k in by}
    notes, pay = [], {}
    if not B:
        return dict(winner=None, price=0, pay={}, outcome='unsold', notes=['No bids: the firm is not sold.'], reoffer_min=None)
    eff = {k: b['amt'] * factor(cfg, by[k]['values'][firm]) for k, b in B.items()}
    if cfg['fmt'] == 'lottery':
        total = sum(eff.values()); r = rng.random() * total; acc = 0; win = None
        for k in sorted(eff):
            acc += eff[k]
            if r <= acc: win = k; break
        win = win if win is not None else max(eff, key=eff.get)
        for k, b in B.items(): pay[k] = b['amt']
        notes.append(f'Lottery: {len(B)} team(s) bought {sum(b["amt"] for b in B.values()):g} tickets; Team {win} drawn with a {eff[win] / total:.0%} chance. Everyone pays for their tickets.')
        return dict(winner=win, price=B[win]['amt'], pay=pay, outcome='sold', notes=notes, reoffer_min=None)
    top = max(eff.values())
    tied = [k for k, e in eff.items() if abs(e - top) < 1e-9]
    win = tied[0]
    if len(tied) > 1:
        names = ', '.join(f'Team {k}' for k in sorted(tied))
        rule = cfg['tie']
        if rule == 'void':
            if ties_seen >= 1:
                return dict(winner=None, price=0, pay={}, outcome='withdrawn', notes=[f'Tie between {names} again: the firm is withdrawn.'], reoffer_min=None)
            return dict(winner=None, price=0, pay={}, outcome='void', notes=[f'Tie between {names}: the sale is void and the firm is offered again next round.'], reoffer_min=None)
        if rule == 'reoffer':
            nm = max(B[k]['amt'] for k in tied) + float(cfg['step'])
            return dict(winner=None, price=0, pay={}, outcome='void', notes=[f'Tie between {names}: offered again next round with a minimum of {nm:g}.'], reoffer_min=nm)
        if rule == 'fastest': win = min(tied, key=lambda k: B[k]['t'])
        elif rule == 'rent': win = max(tied, key=lambda k: (by[k]['rent'], rng.random()))
        elif rule == 'aligned': win = max(tied, key=lambda k: (by[k]['values'][firm], rng.random()))
        elif rule == 'points': win = max(tied, key=lambda k: (by[k]['points'], rng.random()))
        else: win = rng.choice(tied)
        notes.append(f'Tie between {names}: {TIES[rule].lower()}, so Team {win} wins.')
    own = B[win]['amt']
    others = [e for k, e in eff.items() if k != win]
    if cfg['price_a'] == 'second':
        if others: price = min(own, math.floor((max(others) / factor(cfg, by[win]['values'][firm]) + 1) * 10) / 10)
        else: price = min(own, minp)
        pay[win] = price
        notes.append(f'Team {win} wins and pays {price:g} ' + ('(second-highest bid + 1).' if others else '(the only bid, so it pays the minimum).'))
    elif cfg['price_a'] == 'first':
        price = own; pay[win] = own; notes.append(f'Team {win} wins and pays its own bid, {own:g}.')
    else:
        price = own
        for k, b in B.items(): pay[k] = b['amt']
        notes.append(f'Team {win} wins and pays {own:g}; every other bidder also pays its bid.')
    if cfg['align']:
        notes.append('Alignment weighting: ' + '; '.join(f'Team {k} bid {B[k]["amt"]:g} counts as {eff[k]:.1f}' for k in sorted(B)) + '.')
    return dict(winner=win, price=price, pay=pay, outcome='sold', notes=notes, reoffer_min=None)


def clock_price(cfg, minp, start_at, now):
    """Falling clock: starts at clock_start (or the minimum, if higher) and falls one step every clock_tick seconds, down to the minimum."""
    start = max(float(cfg['clock_start']), minp)
    k = math.floor(max(0.0, now - start_at) / float(cfg['clock_tick']))
    return max(minp, start - k * float(cfg['step']))


def charge_rent(cfg, T, winner, sale_no):
    """Every active team that did not win pays rent, up to the rent limit and its points. Returns {team: rent}."""
    rate = rent_rate(cfg, sale_no); out = {}
    for t in T:
        if t['team'] == winner: continue
        room = (float(cfg['rent_max']) - t['rent']) if cfg['rent_max'] else rate
        r = max(0.0, min(rate, room, t['points']))
        if r: out[t['team']] = r
    return out


def score(cfg, t):
    """Value of the firm won + leftover points x the leftover rate."""
    v = t['values'][t['won']] if t.get('won') is not None else 0
    return round(v + t['points'] * float(cfg['leftover']), 1)


def demo_bid(cfg, t, firm, minp, rng):
    """A simple simulated bid for testing: bids roughly what the firm is worth, sometimes passes."""
    v = t['values'][firm]
    if v < 20 or rng.random() < 0.25: return None
    amt = min(cap_for(cfg, t['points']), t['points'], max(minp, round(v * rng.uniform(0.3, 0.9) / cfg['step']) * cfg['step']))
    return amt if amt >= minp else None


# ---------------------------------------------------------------- betting on the outcome (separate tokens)
BET_SYSTEMS = {'pool': 'Pooled betting (winners share the pot after the operator\'s cut)',
               'lmsr': 'Live prices like Polymarket (automated market maker, liquidity 25)'}
ROUND_OPTS = ['8 or fewer', '9 or 10', '11 to 13', '14 or more']
REV_OPTS = ['under 300', '300 to 399', '400 to 499', '500 or more']
LIQ = 25.0


def questions(offered, labels):
    firm_opts = [(str(f), labels[f]) for f in offered]
    return [('top_price', 'Which firm will sell for the highest price?', firm_opts),
            ('most_bids', 'Which firm will attract the most bids (counting every sale it is offered)?', firm_opts),
            ('rounds', 'How many sales will the auction take?', [(o, o) for o in ROUND_OPTS]),
            ('revenue', 'How many points will the operator collect from the auction?', [(o, o) for o in REV_OPTS])]


def lmsr_prices(q):
    """q: {option: shares sold}. Returns {option: price 0..1}."""
    if not q: return {}
    m = max(q.values()); ex = {k: math.exp((v - m) / LIQ) for k, v in q.items()}; s = sum(ex.values())
    return {k: e / s for k, e in ex.items()}


def lmsr_buy(q, opt, spend):
    """Shares of `opt` bought for `spend` tokens (after the cut): solves C(q + d) - C(q) = spend."""
    m = max(q.values()); ex = {k: math.exp((v - m) / LIQ) for k, v in q.items()}; s = sum(ex.values())
    new_s = s * math.exp(spend / LIQ); ei_new = new_s - (s - ex[opt])
    return LIQ * math.log(ei_new / ex[opt])


def outcomes(log, op_total):
    """The answer to each question once the auction is over."""
    sold = [e for e in log if e.get('outcome') == 'sold']
    top = max(sold, key=lambda e: e['price'])['firm'] if sold else None
    nb = {}
    for e in log:
        if e.get('sale'): nb[e['firm']] = nb.get(e['firm'], 0) + len(e['bids'])
    most = max(nb, key=nb.get) if nb and max(nb.values()) > 0 else None
    n = len([e for e in log if e.get('sale')])
    rounds = ROUND_OPTS[0] if n <= 8 else ROUND_OPTS[1] if n <= 10 else ROUND_OPTS[2] if n <= 13 else ROUND_OPTS[3]
    rev = REV_OPTS[0] if op_total < 300 else REV_OPTS[1] if op_total < 400 else REV_OPTS[2] if op_total < 500 else REV_OPTS[3]
    return {'top_price': None if top is None else str(top), 'most_bids': None if most is None else str(most), 'rounds': rounds, 'revenue': rev}
