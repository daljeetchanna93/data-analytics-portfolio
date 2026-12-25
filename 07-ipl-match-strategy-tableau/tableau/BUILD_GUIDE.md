# Tableau build guide

How `IPL Match Strategy Dashboard.twbx` is put together, so any chart can be explained or rebuilt.

## Data

1. Connect to `data/processed/matches.csv` (Text file) and drag `deliveries.csv` and `team_phases.csv` beside it.
2. Relate each one to `matches` on Match Id.
3. `matches` has one row per match, `deliveries` one row per ball, and `team_phases` one row per match, batting team and phase. A relationship keeps matches from being counted once per ball, which a join would do.
4. Make `Season` a discrete dimension. Use `Season` and `Venue` from `matches`; the copies in `deliveries` are hidden.
5. Grounds have short display names (aliases), for example "Sawai Mansingh, Jaipur". The underlying values are unchanged.

## Calculated fields

| Field | Formula |
|---|---|
| Matches | `COUNT([Match Id])` |
| Balls | `COUNT([Match Id (Deliveries.csv)])` |
| Run Rate | `SUM([Total Runs]) * 6 / SUM([Legal Ball])` |
| 200+ Score % | `SUM([First Innings 200 Plus]) / COUNT([Match Id])` |
| Chase Win % | `SUM([Chasing Team Won]) / SUM([Counts For Win Rate])` |
| Toss Winner Win % | `SUM([Toss Winner Won]) / SUM([Counts For Win Rate])` |
| Strike Rate | `100 * SUM([Runs Off Bat]) / SUM([Ball Faced])` |
| Batting Average | `SUM([Runs Off Bat]) / SUM([Striker Out])` |
| Economy | `6 * SUM([Bowler Runs]) / SUM([Legal Ball])` |
| Dot Ball % | `SUM([Dot Ball]) / SUM([Legal Ball])` |
| Top 3 Batter | `IF RANK([Strike Rate]) <= 3 THEN ATTR([Striker]) END` (compute using Striker) |
| Top 3 Bowler | `IF RANK([Economy], 'asc') <= 3 THEN ATTR([Bowler]) END` (compute using Bowler) |
| Era | `IF [Season] >= 2023 THEN "2023 to 2026" ELSE "2008 to 2022" END` |
| First Innings Score | `IF [First Innings Runs] < 140 THEN "Under 140" ELSEIF [First Innings Runs] < 160 THEN "140-159"` and so on, up to `"220+"` |
| Wickets Lost Group | `IF [Wickets Lost] >= 4 THEN "4+" ELSE STR([Wickets Lost]) END` |
| Batting First Win % | `1 - SUM([Chasing Team Won]) / SUM([Counts For Win Rate])` |
| Team Win % | `SUM([Team Won]) / SUM([Team Counts])` |
| Faster Team Win % | `SUM([Team Won] * [Scored Faster]) / SUM([Team Counts] * [Scored Faster])` |
| Batter Group, Bowler Group | same rank test, returning "Top 3" or "Others", used for colour |

`Counts For Win Rate` is 1 only for matches with a winner and no rain rule. No-results, ties and rain-rule matches are left out of win rates.

## Charts

| Sheet | Columns | Rows | Marks and filters | Check against |
|---|---|---|---|---|
| 1 Run Rate by Phase | Season | Run Rate | Line, Phase on colour | `results/run_rate_by_phase.csv` |
| 2 First Innings 200+ | Season | 200+ Score % | Bar, labelled | `results/scores_200_plus_by_season.csv` |
| 3 Chase Win % by Season | Season | Chase Win % | Bar, 50% reference line | `results/chase_win_rate_by_season.csv` |
| 4 Chase Win % by Ground | Chase Win % | Venue | Bar, high to low, SUM(Counts For Win Rate) at least 20 | `results/chase_win_rate_by_venue.csv` |
| 5 Death-over Batters | Batting Average | Strike Rate | Circle, Striker on detail, Phase = Death, SUM(Ball Faced) at least 200 | `results/death_over_batters.csv` |
| 6 Death-over Bowlers | Dot Ball % | Economy (reversed) | Circle, Bowler on detail, Phase = Death, SUM(Legal Ball) at least 300 | `results/death_over_bowlers.csv` |
| 7 Win % by First Innings Score | First Innings Score | Batting First Win % | Line, Era on colour | `results/defend_win_rate_by_score.csv` |
| 8 Win % by Powerplay Wickets | Wickets Lost Group | Team Win % | Bar, Team Phase = Powerplay, 50% line | `results/win_rate_by_powerplay_wickets.csv` |
| 9 Toss Winner Win % by Decision | Toss Winner Win % | Toss Decision, Era | Bar, Era on colour, 50% line | `results/toss_win_rate_by_decision.csv` |
| 10 Win % of Faster Team by Phase | Team Phase | Faster Team Win % | Bar, 50% line | `results/win_rate_by_faster_phase.csv` |

The four headline numbers are checked against `results/dashboard_totals.csv`.

The run-rate axis starts at 5 and the player charts use fixed ranges, so differences are easier to see. All bar charts start at zero.

The batting average axis is labelled "Runs per dismissal on strike" because run outs at the non-striker's end are not counted.

## Dashboard

- Page 1, IPL Match Strategy Dashboard: sheets 1 to 6 and the headline numbers, 1200 x 1500.
- Page 2, What Wins Matches: sheets 7 to 10, 1200 x 1090.
- A button at the top right of each page opens the other one.
- Season and Venue filters apply to all sheets on both pages.
- Chart titles state the all-seasons finding, so they do not change with the filters. With one season selected, charts 4, 5 and 6 are empty because nothing reaches the minimum sample.

## Publish

File > Save to Tableau Public, name it "IPL Match Strategy Dashboard", then open the public link in a private window and test both filters.
