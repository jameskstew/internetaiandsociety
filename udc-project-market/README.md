# UDC table auction (v14)

A small Flask app for Understanding Digital Capitalism. **Tables bid for the firm they will study in the in-class case study.** v14 replaces v13, which mixed project teams and case tables and needed the survey before anyone could sign in.

## What changed from v13

- **One kind of group: tables.** The organiser makes the tables and pastes them in (`pseudonym, table`, one per line) or uploads a two-column spreadsheet. The app does no allocation, so there are no project teams in it.
- **Anyone can sign in** with a pseudonym and a PIN (4 to 8 digits, typed twice the first time), with or without the survey. When the Microsoft Forms export is uploaded, choices are matched to pseudonyms. A table where nobody did the survey uses the class average as its values.
- **The practice games need no sign-in**: `/game-a` and `/game-b`.
- **One admin screen, four steps**, with one big button that always shows the next thing to press: *Start the auction* > *Open sale 1: firm* > *Close this sale and show the result* > ... The auction ends by itself when every table has a firm (tables left over get an unsold firm by lot). Settings are folded away.

## Running the auction in class

1. *(Optional)* **Step 1**: upload the Forms export. Can be done again later; it only updates choices.
2. Students sign in on their phones with their survey pseudonym (or a new one) and a PIN.
3. **Step 2**: paste the tables, e.g. `Falcon, 1`. The table list shows who did the survey (✓) and who has signed in (•), and lists anyone signed in but not at a table.
4. **Step 3**: press the big button repeatedly. Students bid on their **Bid** page (it updates by itself); the status box shows which tables have bid. Show **Results** on the screen.
5. **Step 4**: download the results (CSV).

Defaults: sealed bids, second price, 100 points per table, rent 10 per sale for tables without a firm, firms on offer = number of tables + 2 (most wanted by the tables in the room). Side bets (pooled) are open until sale 1. Change any of these under **Settings** before pressing *Start the auction*. To run again, use **Start the auction again** (tables and choices are kept).

## Deploying (PythonAnywhere or any host)

- Replace the old app files with this folder. Start with a **new database file** (set `UDC_DB` to a new path, or delete the old `.sqlite`): v14 does not read v13's data.
- Environment: `UDC_ADMINS=organiser` (sign-in names for staff), `UDC_ADMIN_PASSWORD=<long password>`, `UDC_SECRET=<random>`. One worker only.
- Test mode: `UDC_DEV_LOGIN=1` (no admin password, and an *Add test bids* button). Never in class.
- Test: `python3 tests_smoke.py "$PWD"` should end with `all checks passed`.

## Files

`app.py` (the app), `game_a.py` (Game A rules, unchanged), `allocate.py` (only its Forms reader and firm list are used now), `games/` (the two practice games), `rules_for_AI.md`, `sample_forms_export_TEST_DATA.xlsx` (made-up), `tests_smoke.py`.

## Data held

Pseudonyms, hashed PINs, the seven firm choices per pseudonym, the tables, bids and betting tokens. No real names or emails. Use *Delete everything* at the end of the course.
