# IPL Match Strategy Dashboard (Tableau)

**What actually wins IPL matches, and how has the game changed?**

An analysis of every Indian Premier League match since 2008, written for a franchise strategy team that has to make three kinds of decisions: what to do at the toss, how to approach each phase of an innings, and which player profiles to target at auction.

**[Interactive dashboard on Tableau Public](https://public.tableau.com/app/profile/daljeet.kaur3488/viz/IPLMatchStrategyDashboard/IPLMatchStrategyDashboard)** · Built with Python, SQL (SQLite) and Tableau Public

**Page 1: How the game changed**

![Dashboard page 1: how the game changed](images/dashboard.png)

**Page 2: What wins matches**

![Dashboard page 2: what wins matches](images/what_wins_matches.png)

---

## Business questions

| # | Question | Charts |
|---|---|---|
| 1 | **How has scoring changed from 2008 to 2026?** | Run rate by phase; share of matches with a 200+ first innings |
| 2 | **Do the toss and the ground matter?** | Chase win % by season; chase win % by ground |
| 3 | **Who performs best in the death overs (16 to 20)?** | Batters: strike rate vs batting average; bowlers: economy vs dot-ball % |
| 4 | **What do winning teams do differently?** | Win % by first-innings score; by Powerplay wickets lost; by toss decision; by faster team in each phase |

## Key findings

1. **Scoring:** The Powerplay run rate rose from 7.70 in 2008 to 10.10 in 2026, and 51.4% of 2026 matches had a first-innings score of 200 or more (12.1% in 2008), so teams should plan for 200 as a normal total and pick openers who score quickly from the first over. Most of the Powerplay rise came after the Impact Player rule arrived in 2023 (7.82 in 2022), but this data cannot show that the rule caused it.
2. **Toss and chasing:** Chasing teams won 54.4% of 1,195 counted matches while toss winners won only 51.5%, so captains should decide by ground: chase in Jaipur (65.7% of 67 matches), but not by habit in Pune (45.1% of 51).
3. **Players:** In overs 16 to 20, AB de Villiers has the highest strike rate (222.9, at least 200 balls) and Sunil Narine the lowest economy (7.25, at least 300 legal balls), so teams should judge death-over players on death-over numbers, not on overall averages.
4. **What wins matches:** Teams batting first with 180 to 199 won 63.4% of matches up to 2022 but only 50.0% since 2023, so a target of 180 is no longer safe. Protecting early wickets also goes with winning: teams that lost none in the Powerplay won 68.6%, and teams that lost four or more won 17.0%. These are patterns, not proof of cause.

## Data

- **Source:** [Cricsheet](https://cricsheet.org/), Indian Premier League ball-by-ball data, *CSV (Ashwin format)*: https://cricsheet.org/downloads/ipl_csv2.zip
- **Licence:** Cricsheet data is released under the [Open Data Commons Attribution License](https://opendatacommons.org/licenses/by/1-0/). Data credit: **Cricsheet.org**. See https://cricsheet.org/licensing/.
- **Coverage:** 1,243 matches, 295,557 deliveries, seasons 2008–2026 (`results/dashboard_totals.csv`; 175 super-over balls are removed from the 295,732 in the raw files). Data downloaded on December 6, 2026.
- **Files:** for each match, `<match_id>.csv` (one row per delivery) and `<match_id>_info.csv` (key-value rows: teams, toss, venue, result, player of the match).

## Method

```
Cricsheet CSVs ──► 01_build_tables.py ──► 02_load_sqlite.py ──► sql/*.sql ──► 03_export_tableau.py ──► Tableau Public
 (data/raw)          clean + derive         SQLite (ipl.db)        CTEs, window      Tableau-ready CSVs
                     (data/interim)                                functions         (data/processed)
```

**1. Cleaning (Python, pandas)**: `scripts/01_build_tables.py`
- Season strings such as `2007/08` and `2020/21` converted to the year the season was played (2008, 2020), using the match date.
- Renamed franchises unified: Delhi Daredevils → Delhi Capitals, Kings XI Punjab → Punjab Kings, Royal Challengers Bangalore → Royal Challengers Bengaluru, Rising Pune Supergiants → Rising Pune Supergiant. (Deccan Chargers and Sunrisers Hyderabad are different franchises and are kept separate.)
- Venue spellings unified (e.g. `M.Chinnaswamy Stadium` and `M Chinnaswamy Stadium, Bengaluru` become one venue; Pune's Subrata Roy Sahara Stadium was renamed Maharashtra Cricket Association Stadium). Audit files `team_name_map.csv` and `venue_name_map.csv` list every raw → clean mapping.
- Derived fields: over number and phase; **legal ball** (not a wide or no-ball); **ball faced** (not a wide); **bowler runs** (excludes byes, leg-byes, penalties); **bowler wicket** (excludes run outs, retirements, obstructing the field); dot balls, fours, sixes.
- Super overs flagged and excluded from all statistics. No-results (9), ties (16) and rain-rule matches (23) are left out of every win %, leaving 1,195 matches.

**2. Analysis (SQL)**: seven query files in `sql/`, run against SQLite:

| File | What it answers | SQL techniques |
|---|---|---|
| `season_phase_scoring.sql` | Run rate by season and phase, 200+ totals | CTEs, `CASE` phase buckets, `LAG()` season-over-season change, `RANK()`, running totals with `SUM() OVER` |
| `toss_and_chasing.sql` | Toss-winner and chasing win % | `UNION ALL` unpivot, `LAG()`, cumulative win % with window frames |
| `venue_profile.sql` | Par score and chase advantage per venue | `HAVING` minimum-match threshold, `RANK()`, `DENSE_RANK()`, `AVG() OVER ()` |
| `batter_phase_stats.sql` | Strike rate vs average by phase, season leaders | `HAVING` minimum balls, `RANK()`, `NTILE(4)`, `ROW_NUMBER()` for latest team |
| `bowler_phase_stats.sql` | Economy and dot-ball % by phase, death specialists | `HAVING` minimum balls, `NTILE(4)`, `AVG() OVER (PARTITION BY ...)` |
| `tableau_tables.sql` | The match, ball and team-phase tables Tableau connects to | `CASE` flags, `COALESCE`, self-join to compare the two teams |
| `dashboard_results.sql` | The numbers each dashboard chart should show, saved in `results/` | CTEs, `LAG()`, `HAVING` minimum samples |

**3. Visualisation (Tableau Public)**: two dashboard pages. *How the game changed* has four headline numbers and six charts; *What wins matches* has four charts. Season and Venue filters apply to every chart on both pages. Tableau connects to `matches.csv`, `deliveries.csv` and `team_phases.csv` through relationships on `match_id`. Ratios such as run rate are computed in Tableau from summed runs and balls, so they stay correct under any filter. The chart values were checked against the SQL output in `results/`. How it is built: [`tableau/BUILD_GUIDE.md`](tableau/BUILD_GUIDE.md).

**Definitions**
- *Run rate* = runs ÷ legal balls × 6. *Strike rate* = runs off the bat ÷ balls faced × 100. *Batting average* = runs ÷ dismissals.
- *Economy* = runs conceded ÷ legal balls × 6. *Dot-ball %* = legal balls conceding 0 runs to the bowler ÷ legal balls.
- *Death-over specialist (SQL definition)*: batter in the top quartile for death-over strike rate (min. 100 balls); bowler in the best quartile for death-over economy with an above-average dot-ball % (min. 120 balls).

## Repository layout

```
07-ipl-match-strategy-tableau/
├── README.md
├── requirements.txt
├── data/
│   ├── raw/                  # Cricsheet files go here (not committed)
│   └── processed/            # Tableau-ready CSVs and ipl.db (not committed)
├── results/                  # numbers behind each chart, for checking Tableau
├── scripts/
│   ├── 01_build_tables.py    # raw Cricsheet CSVs -> data/interim/deliveries.csv, matches.csv
│   ├── 02_load_sqlite.py     # interim CSVs -> data/processed/ipl.db
│   └── 03_export_tableau.py  # runs sql/*.sql -> data/processed/*.csv, results/*.csv
├── sql/                      # the analysis queries
├── tableau/                  # the packaged workbook (.twbx) and its build guide
├── images/                   # dashboard screenshots
└── tests/                    # synthetic fixture + end-to-end pipeline test
```

## How to reproduce

Requires Python 3.9+ and pandas (`pip install -r requirements.txt`). SQLite comes with Python.

```bash
# 1. Get the data
#    Download https://cricsheet.org/downloads/ipl_csv2.zip and unzip it into data/raw/
#    (you should see files like data/raw/335982.csv and data/raw/335982_info.csv)

# 2. Run the pipeline from this project folder
python scripts/01_build_tables.py data/raw     # clean + derive  -> data/interim/
python scripts/02_load_sqlite.py               # load            -> data/processed/ipl.db
python scripts/03_export_tableau.py            # run SQL, export -> data/processed/, results/

# 3. Open "tableau/IPL Match Strategy Dashboard.twbx" in Tableau Public
```

After step 2, open `data/interim/team_name_map.csv` and `data/interim/venue_name_map.csv` to confirm that no team or venue variant was missed. Add any new variants to `TEAM_RENAMES` / `VENUE_ALIASES` at the top of `01_build_tables.py` and re-run.

Minimum sample sizes can be changed when exporting, e.g. `python scripts/03_export_tableau.py --min-batter-balls 150 --min-bowler-balls 150 --min-venue-matches 15`.

**Tests:** `python tests/run_fixture.py` runs the whole pipeline on a small *synthetic* fixture (4 simulated matches, not real data) and checks the cleaning rules: wides excluded from balls faced, byes excluded from bowler runs, no-results, ties and rain-rule matches excluded from win %, renamed teams and venues merged, super overs excluded. Outputs go to `tests/_out/`, never to `data/processed/`.

## Limitations

- Some groups since 2023 are small. For example, only 19 counted matches had a first innings under 140.
- Phase comparisons are affected by the match situation: the chasing team bats to a target, and a chase can end before the death overs.
- The ground and player charts need several seasons selected: no ground reaches 20 counted matches, and no player reaches the minimum balls, in a single season.
- Ball-by-ball data does not record field settings, pitch conditions or player roles, so "specialist" labels come from outcomes only.
- Player statistics are not adjusted for opposition strength or venue.
- Rain-rule (D/L) matches are left out of win % but still count in scoring and player statistics.
- The dashboard's batting average counts dismissals while on strike. Run outs at the non-striker's end are not included; `results/death_over_batters.csv` shows both versions.
- Newer venues have small samples (e.g. 17 counted matches at New Chandigarh), so their percentages move a lot. One innings in the source data (match 419155) records 121 legal balls, a scoring quirk in the raw file. Cricsheet labels the two Punjab grounds' cities inconsistently, so `01_build_tables.py` sets them to Mohali and New Chandigarh.

## Author

**Daljeet Kaur**, Data Analyst · [linkedin.com/in/daljeetkaur93](https://www.linkedin.com/in/daljeetkaur93) · [Tableau Public](https://public.tableau.com/app/profile/daljeet.kaur3488)

*Data: Cricsheet.org, used under the Open Data Commons Attribution License.*
