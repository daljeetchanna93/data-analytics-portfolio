-- =====================================================================
-- dashboard_results.sql
-- The numbers each dashboard chart should show with all filters cleared.
-- Exported to results/ and compared with Tableau before publishing.
-- =====================================================================


-- @export: dashboard_totals
-- Row 1 of the dashboard: matches, balls, Chase Win %, Toss Winner Win %.
SELECT
    (SELECT COUNT(*) FROM matches)                                AS matches,
    (SELECT COUNT(*) FROM deliveries WHERE is_super_over = 0)     AS balls,
    COUNT(DISTINCT season)                                        AS seasons,
    SUM(counts_for_win_rate)                                      AS matches_in_win_rates,
    ROUND(100.0 * SUM(1 - batting_first_won) / SUM(counts_for_win_rate), 1) AS chase_win_pct,
    ROUND(100.0 * SUM(toss_winner_won) / SUM(counts_for_win_rate), 1)       AS toss_winner_win_pct
FROM matches;


-- @export: run_rate_by_phase
-- Chart 1. LAG() looks up the same phase's run rate in the previous season,
-- so each row can show how much scoring changed from one year to the next.
WITH phase_totals AS (
    SELECT season, phase, phase_order,
           SUM(total_runs)    AS runs,
           SUM(is_legal_ball) AS legal_balls
    FROM deliveries
    WHERE is_super_over = 0
    GROUP BY season, phase, phase_order
),
rates AS (
    SELECT *, 6.0 * runs / legal_balls AS run_rate
    FROM phase_totals
)
SELECT
    season,
    phase,
    runs,
    legal_balls,
    ROUND(run_rate, 2)                                            AS run_rate,
    ROUND(run_rate - LAG(run_rate) OVER (PARTITION BY phase ORDER BY season), 2)
                                                                  AS change_vs_previous_season
FROM rates
ORDER BY phase_order, season;


-- @export: scores_200_plus_by_season
-- Chart 2. Share of all matches where the first innings reached 200.
SELECT
    season,
    COUNT(*)                                                      AS matches,
    SUM(CASE WHEN first_innings_runs >= 200 THEN 1 ELSE 0 END)    AS first_innings_200_plus,
    ROUND(100.0 * SUM(CASE WHEN first_innings_runs >= 200 THEN 1 ELSE 0 END) / COUNT(*), 1)
                                                                  AS pct_200_plus
FROM matches
GROUP BY season
ORDER BY season;


-- @export: chase_win_rate_by_season
-- Chart 3.
SELECT
    season,
    SUM(counts_for_win_rate)                                      AS matches_counted,
    SUM(1 - batting_first_won)                                    AS chasing_wins,
    ROUND(100.0 * SUM(1 - batting_first_won) / SUM(counts_for_win_rate), 1) AS chase_win_pct
FROM matches
GROUP BY season
ORDER BY season;


-- @export: chase_win_rate_by_venue
-- Chart 4. Grounds with at least 20 counted matches.
SELECT
    venue,
    city,
    SUM(counts_for_win_rate)                                      AS matches_counted,
    SUM(1 - batting_first_won)                                    AS chasing_wins,
    ROUND(100.0 * SUM(1 - batting_first_won) / SUM(counts_for_win_rate), 1) AS chase_win_pct
FROM matches
GROUP BY venue, city
HAVING SUM(counts_for_win_rate) >= 20
ORDER BY 1.0 * SUM(1 - batting_first_won) / SUM(counts_for_win_rate) DESC, venue;


-- @export: death_over_batters
-- Chart 5. Overs 16-20, at least 200 balls faced.
-- batting_average matches the dashboard (dismissals while on strike).
-- full_batting_average also counts run outs at the non-striker's end.
WITH death AS (
    SELECT * FROM deliveries WHERE phase = 'Death' AND is_super_over = 0
),
all_outs AS (
    SELECT player, COUNT(*) AS outs
    FROM (SELECT player_dismissed AS player FROM death WHERE is_batter_out = 1
          UNION ALL
          SELECT other_player_dismissed FROM death WHERE is_other_batter_out = 1)
    GROUP BY player
),
batting AS (
    SELECT striker,
           SUM(runs_off_bat)  AS runs,
           SUM(is_ball_faced) AS balls_faced,
           SUM(CASE WHEN is_batter_out = 1 AND player_dismissed = striker THEN 1
                    WHEN is_other_batter_out = 1 AND other_player_dismissed = striker THEN 1
                    ELSE 0 END) AS striker_outs
    FROM death
    GROUP BY striker
    HAVING SUM(is_ball_faced) >= 200
)
SELECT
    b.striker,
    b.runs,
    b.balls_faced,
    b.striker_outs,
    ROUND(100.0 * b.runs / b.balls_faced, 1)                      AS strike_rate,
    ROUND(1.0 * b.runs / NULLIF(b.striker_outs, 0), 1)            AS batting_average,
    ROUND(1.0 * b.runs / NULLIF(o.outs, 0), 1)                    AS full_batting_average
FROM batting b
LEFT JOIN all_outs o ON o.player = b.striker
ORDER BY 1.0 * b.runs / b.balls_faced DESC;


-- @export: death_over_bowlers
-- Chart 6. Overs 16-20, at least 300 legal balls.
SELECT
    bowler,
    SUM(is_legal_ball)                                            AS legal_balls,
    SUM(bowler_runs)                                              AS runs_conceded,
    SUM(is_bowler_dot)                                            AS dot_balls,
    ROUND(6.0 * SUM(bowler_runs) / SUM(is_legal_ball), 2)         AS economy,
    ROUND(100.0 * SUM(is_bowler_dot) / SUM(is_legal_ball), 1)     AS dot_ball_pct
FROM deliveries
WHERE phase = 'Death' AND is_super_over = 0
GROUP BY bowler
HAVING SUM(is_legal_ball) >= 300
ORDER BY 1.0 * SUM(bowler_runs) / SUM(is_legal_ball);


-- @export: defend_win_rate_by_score
-- Page 2, chart 1. How often the team batting first won, by its score.
WITH counted AS (
    SELECT CASE WHEN season >= 2023 THEN '2023 to 2026' ELSE '2008 to 2022' END AS era,
           CASE WHEN first_innings_runs < 140 THEN 'Under 140'
                WHEN first_innings_runs < 160 THEN '140-159'
                WHEN first_innings_runs < 180 THEN '160-179'
                WHEN first_innings_runs < 200 THEN '180-199'
                WHEN first_innings_runs < 220 THEN '200-219'
                ELSE '220+' END                                   AS first_innings_score,
           first_innings_runs, batting_first_won
    FROM matches
    WHERE counts_for_win_rate = 1
)
SELECT era, first_innings_score,
       COUNT(*)                                                   AS matches_counted,
       SUM(batting_first_won)                                     AS batting_first_wins,
       ROUND(100.0 * SUM(batting_first_won) / COUNT(*), 1)        AS batting_first_win_pct
FROM counted
GROUP BY era, first_innings_score
ORDER BY era, MIN(first_innings_runs);


-- @export: win_rate_by_powerplay_wickets
-- Page 2, chart 2. Each counted match gives two rows, one per team.
WITH powerplay AS (
    SELECT match_id, batting_team, SUM(is_wicket) AS wickets
    FROM deliveries
    WHERE phase = 'Powerplay' AND is_super_over = 0 AND innings <= 2
    GROUP BY match_id, batting_team
)
SELECT
    CASE WHEN p.wickets >= 4 THEN '4+' ELSE CAST(p.wickets AS TEXT) END AS powerplay_wickets_lost,
    COUNT(*)                                                      AS team_innings,
    SUM(m.winner = p.batting_team)                                AS wins,
    ROUND(100.0 * SUM(m.winner = p.batting_team) / COUNT(*), 1)   AS win_pct
FROM powerplay p
JOIN matches m ON m.match_id = p.match_id
WHERE m.counts_for_win_rate = 1
GROUP BY 1
ORDER BY 1;


-- @export: toss_win_rate_by_decision
-- Page 2, chart 3. Toss winners' win % after choosing to bat or field.
SELECT
    CASE WHEN season >= 2023 THEN '2023 to 2026' ELSE '2008 to 2022' END AS era,
    toss_decision,
    COUNT(*)                                                      AS matches_counted,
    SUM(toss_winner_won)                                          AS toss_winner_wins,
    ROUND(100.0 * SUM(toss_winner_won) / COUNT(*), 1)             AS toss_winner_win_pct
FROM matches
WHERE counts_for_win_rate = 1
GROUP BY 1, 2
ORDER BY 1, 2;


-- @export: win_rate_by_faster_phase
-- Page 2, chart 4. How often the team with the higher run rate in a phase won.
WITH rates AS (
    SELECT match_id, innings, batting_team, phase, phase_order,
           1.0 * SUM(total_runs) / NULLIF(SUM(is_legal_ball), 0)  AS rate
    FROM deliveries
    WHERE is_super_over = 0 AND innings <= 2
    GROUP BY match_id, innings, batting_team, phase, phase_order
)
SELECT
    a.phase,
    COUNT(*)                                                      AS matches_counted,
    SUM(m.winner = a.batting_team)                                AS faster_team_wins,
    ROUND(100.0 * SUM(m.winner = a.batting_team) / COUNT(*), 1)   AS faster_team_win_pct
FROM rates a
JOIN rates b ON b.match_id = a.match_id AND b.phase = a.phase AND b.innings <> a.innings
JOIN matches m ON m.match_id = a.match_id
WHERE a.rate > b.rate AND m.counts_for_win_rate = 1
GROUP BY a.phase, a.phase_order
ORDER BY a.phase_order;
