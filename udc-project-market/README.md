# UDC group project market (v13: pseudonyms, Game A live, betting)

A small Flask app for Understanding Digital Capitalism (Weeks 3 to 5). Students' firm choices come from the Microsoft Form; project teams then bid for firms in a sealed-bid auction run by the course organiser (the "operator"). Everything runs without Claude: the allocation and auction are plain Python.

**What is new in v13.** The live auction can run **Game A** (one firm per sale: sealed bids, falling clock or lottery tickets, with every rule from the market lab) or **Game B** (several firms per round, secret boost), chosen on the Admin page for each run, with a live **betting market** for Game A. **From v12:** Students sign in with the **pseudonym** they chose in the Microsoft Form and a **PIN** (4 to 8 digits) they set the first time they sign in. The app holds no real names or email addresses, so it does not need the University's sign-in. In class, everyone says which pseudonym is theirs. The organiser keeps the link between names and pseudonyms in the Forms export (and the offline allocation spreadsheet), not in the app.

## Try it in a browser (GitHub Codespaces)

1. On the repository page, click **Code > Codespaces > Create codespace on master** (or the default branch).
2. Wait for it to build (a minute or two). The app starts by itself; when VS Code shows **"Your application running on port 5000 is available"**, click **Open in Browser**. (Or open the **Ports** tab and click the globe next to port 5000.)
3. Sign in as the organiser: pseudonym `organiser`, password `test-only` (test settings only; set your own for real use).
4. On **Admin**, under **0. Import the Microsoft Form**, upload `sample_forms_export_TEST_DATA.xlsx` (28 made-up students; Falcon and Otter formed a group in advance). Or use **Add 29 demo students** (pseudonyms Student01 to Student29).
5. Open a private window and sign in as a student, e.g. `Falcon`: the first time, choose a PIN and type it twice.
6. As the organiser: **Run allocation**. Game A is the default: under **3A**, press **Fix the firms on offer** (this opens betting), then for each sale **Open the next sale**, **Add demo bids (testing)** and **Close and resolve this sale**. As Falcon, try **Bid** and **Betting** in between. Check **Results**.
   - Falling clock: set Format to Falling clock and save, open a sale, open Falcon's **Bid** page in another window, press **Start the clock**, and press **Stop** on Falcon's page.
   - Game B: choose it under **Which game runs the auction?** and use the controls under **3. Auction**.
7. The two standalone practice games are at `/game-a` (Game A, the market lab: one firm per round) and `/game-b` (Game B: several firms per round). Signed-in students also have **Practise**, which uses their team's points and blocked firms.

The port is private by default: only you, signed in to GitHub, can open it. Stop the codespace when you have finished (Codespaces menu > Stop) so it does not use your free hours.

## What is in the folder

| File | What it does |
|---|---|
| `app.py` | The web app: pseudonym and PIN sign-in, Forms import, student pages, admin page, SQLite storage. |
| `allocate.py` | Allocation. Week 3 case groups and project teams. Reads the Microsoft Forms export (now including the pseudonym). Offline: `python3 allocate.py export.xlsx out.xlsx` gives the organiser's copy, with each real name followed by its pseudonym. |
| `game_a.py` | Game A rules for the live app (sales, prices, ties, rent, falling clock, lottery, betting maths). Plain Python, no web code. |
| `auction.py` | One auction round. Also works on its own: `python3 auction.py STATE.xlsx BIDS.xlsx OUT.xlsx [--price second\|first] [--rent 10] [--final]` or `--demo out.xlsx`. |
| `practice.html` | The practice market served at `/practice` with the team's own points and Week 3 exclusions. |
| `games/` | The two standalone games: `market_lab_game_A.html` (served at `/game-a`) and `practice_market_game_B.html` (served at `/game-b`). Single-player, nothing saved. |
| `rules_for_AI.md` | The complete rules in one Markdown file, for students to paste into an AI chatbot. |
| `sample_forms_export_TEST_DATA.xlsx` | Made-up Forms export for testing the import. |
| `tests_smoke.py` | End-to-end test: `python3 tests_smoke.py "$PWD"`. |

## Run it on your own computer

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
UDC_ADMINS=organiser UDC_ADMIN_PASSWORD=test-only flask --app app run
```

Open http://127.0.0.1:5000 and sign in as `organiser`.

## Deploying for the class

- Any small Python host works (it no longer needs the University's sign-in): `UDC_ADMINS=organiser,ta UDC_ADMIN_PASSWORD=<long password> UDC_SECRET=<random> gunicorn -w 1 -b 0.0.0.0:8000 app:app`. Use HTTPS.
- `UDC_ADMINS`: sign-in names for the organiser and TA (not pseudonyms students might choose). They all use `UDC_ADMIN_PASSWORD`.
- Use **one worker** (`-w 1`): SQLite and the allocation step are not built for concurrent writers. Load is tiny (about 30 students).
- `UDC_DB`: path to the SQLite file. Back it up before each round.
- `UDC_DEV_LOGIN=1` lets admins in without a password: testing only.

## Pseudonyms and PINs

- Pseudonyms are matched ignoring case and extra spaces. On import, a missing or unsuitable pseudonym becomes `NoName<row>`, and a pseudonym already taken gets a number added (`Falcon2`); the Admin page lists these so you can tell the students.
- Groups formed in advance are matched by the email addresses in the form at import; the emails are then dropped and only the link between pseudonyms is kept.
- After 8 wrong PINs a pseudonym is locked. **Admin > Reset a forgotten PIN** clears it, and the student sets a new PIN at their next sign-in.
- Importing again updates choices and keeps PINs and teams.

## Game A in the live app

- **Settings** (Admin, "Which game runs the auction?"): format (sealed bids, falling clock, lottery tickets), price rule (second price, pay your bid, all-pay), tie rule (fastest, void, most rent, most aligned, most points, re-offer higher, random), bid cap, bid steps, minimum bid, minimum price from survey demand, alignment weighting, rent per sale and how it rises, the most rent a team pays, firms on offer, order of sale, the worth of leftover points (for the score), Week 3 blocking, and the falling clock's starting price and speed. They match the market lab (`/game-a`). Change them between runs; the current sale uses the settings in force when it closes.
- **Team values** come from each team's members' rankings in the form (1st choice 7 points ... 7th 1; the favourite is worth 100). Each team sees its own value for the firm on sale.
- **A run**: **Fix the firms on offer** (most wanted N from the form; fixes the order of sale and opens betting) > for each sale **Open the next sale** > teams bid or pass on their Bid page (last save counts) > **Close and resolve this sale**. Every team without a firm, apart from the winner, pays rent each sale. When every team has a firm, or the firms run out, teams still without one get a leftover firm by lot and bets are settled.
- **Falling clock**: open the sale, let teams open their Bid page, press **Start the clock**. The price falls by one step every few seconds (settings) down to the minimum; the first team to press **Stop** buys at that price and the sale closes by itself. If nobody stops it, **Close and resolve** leaves the firm unsold.
- **Start fresh auction** (section 3) works for both games: points reset, teams kept, the run archived. Label practice runs.

## Betting (Game A)

- Each student has betting tokens (default 100, kept from run to run) and bets on four questions before sale 1: which firm sells for the highest price, which attracts the most bids, how many sales the auction takes, and how many points the operator collects.
- Two systems (Admin): **pooled** (winners share the pot after the operator's cut; if nobody backed the answer, stakes come back after the cut) or **live prices** (an automated market maker, liquidity 25, like Polymarket: each winning share pays 1 token).
- Betting closes when sale 1 opens and is settled when the auction ends. Starting a fresh run before the end returns open bets in full. The **Betting** page shows the odds, each student's bets and a leaderboard by pseudonym.
- Unlike the lab, there are no simulated bettors: only the class.

## Data held

Pseudonym, programme, credit or class only, in the room or online, seven firm choices, two roles, an optional firm to avoid, optional notes, team code, links to group partners (by pseudonym), a hashed PIN, the team bids, and betting tokens and bets. No real names, emails or marks. Delete the SQLite file at the end of the course.

## The process

1. **Choices** come from the Microsoft Form (with a pseudonym). The organiser imports the export on the Admin page; students can check and change their choices under `My choices` until choices close.
2. **Teams formed in advance** (optional, `My team`): one student starts a team and shares the 5-character code; 2 to 4 people (setting). The page warns if a role is missing or everyone is on the same programme.
3. **Allocation** (admin): closes choices and teams, then
   - **Project teams** (about n/4 teams): built around the most popular firms, so people with similar choices end up together. Teams formed in advance stay together (and may be topped up to 4 to 5). A MILP (scipy) balances: all four roles covered (penalty 60 per missing role), nobody the only person in the room (25), team size near 4 (12 per person off), the largest programme spread across teams (15 per person over its fair share).
   - **Week 3 case groups** (7 firms): chosen from the next 10 most popular firms not used for project teams (less popular firms), picking the 7 that best fit students' lists. Matched with the Hungarian method; students who got a poor project match count double.
   - Class-only students who said no or not sure are in a case group but not a project team. Download the spreadsheet to check; the Check sheet lists anything to follow up.
4. **Practice and moves** (after allocation, before round 1):
   - Anyone signed in can use **Practise** from the start, before the survey; once teams exist it uses the team's points, exclusions, the firms on offer and the bid limits. Every team can use **Practise**: the same rules against six simulated teams (strategies: spreader, all-in, booster, bargain hunter, top-heavy, random). Each round shows all bids and a numbered walk-through: bids in order of weighted size, which won, which were skipped and why, how each price was worked out, and who paid rent or boosts. A 500-auction test shows how often a strategy gets each firm on the team's list. Nothing is saved.
   - Students **placed by the allocation** (not those in teams formed in advance) can ask once to move (setting: "Placed students may ask to move"). Admin clicks **Move them now**: a MILP keeps everyone else fixed, puts each mover in a different team, and rebalances roles, room/online, size and programme as in the allocation. Moving closes after that, and before round 1.
5. **Firms on offer, bid limits and practice runs** (Admin › Settings):
   - **Firms up for auction**: the most popular N from the survey (default 10, never fewer than teams + 1), every firm at least one student chose, or all 30. The list is fixed when round 1 opens.
   - **Maximum bids per team per round** (default 3) and **minimum bid** (default 1). **Rent** defaults to 20.
   - In simulation (7 teams, 27 students), 10 firms with 3 bids and rent 20 gives about 1.6 rounds on average, with two thirds of firms won against a rival bid; offering all 30 firms with 5 bids settles almost everything in round 1 for 1 point.
   - **Start fresh auction** keeps the teams, resets points and bids, and archives the current run. Give it a label (e.g. "Class practice 1") to mark a practice run; leave it blank for the final auction. A typical plan: one or two live practice runs in class on a small set, then widen the firms on offer for the final auction.
6. **Auction** (admin opens and resolves each round; teams bid on `Bid`):
   - Each team starts with 100 points. Sealed bids on up to five firms still free; anyone in the team can save the bid, the last one saved counts.
   - **Secret boost** (optional): up to 25 points paid to the operator, win or lose, weighting all the team's bids by (1 + boost/50). Revealed after the round.
   - The biggest weighted bids are awarded first; one firm per team, one team per firm. Ties break at random.
   - **Price**: second-highest bid + 1, never more than the winner's own bid (Google-ads style; with a boost, the smallest bid that would still have won). Setting: pay your own bid.
   - **Rent**: each team that wins nothing pays 10 points (setting) and bids again next round.
   - Bids for a firm any member studied in the Week 3 case are ignored. Bids over the team's points are refused in the form.
   - After the last round (setting, default 3) any team still without a firm gets one by lot.
   - **Results** shows every bid and boost per round, the winners, payments, rent and the operator's total. Downloadable as Excel.

## Things to know

- The interest firm used to form project teams is only a starting point; teams still bid. Students see their team on the `Bid` page once the allocation has run.
- If a lot of teams are formed in advance (more than the number of project teams, or groups that cannot fit together within 3 to 5), the MILP can become infeasible. Either cap advance teams or raise the team count in `allocate.py` (`n_proj = round(n / 4)`).
- Constants such as the firm list, roles, programmes, number of case groups (`N_CASE = 7`) and the pool of less popular firms (`POOL = 10`) are at the top of `allocate.py`. The firm list must match the case study handout.
- Changing a student's team or firm by hand: edit the SQLite `kv` row `market` (JSON) or, simpler, adjust afterwards and tell the students; the spreadsheets are the record.
