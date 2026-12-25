-- =====================================================================
-- season_phase_scoring.sql
-- Q1: How has scoring changed from 2008 to the latest season?
--
-- Each "-- @export: <name>" block below is run by scripts/03_export_tableau.py
-- and saved as data/processed/<name>.csv
--
-- Rules used everywhere:
--   * super overs (innings 3+) are excluded
--   * run rate = runs per 6 LEGAL balls (wides and no-balls are not legal balls)
--   * phases: Powerplay = overs 1-6, Middle = 7-15, Death = 16-20
-- =====================================================================


-- @export: season_phase_scoring
-- Tableau fact table for the "Scoring evolution" line chart.
-- Grain: season x venue x batting team x opponent x phase, so the Season,
-- Team and Venue filters all work. Compute run rate in Tableau as
-- SUM([runs]) * 6 / SUM([legal_balls]).
SELECT
    d.season,
    d.venue,
    d.batting_team                              AS team,
    d.bowling_team                              AS opponent,
    d.phase,
    d.phase_order,
    CASE WHEN d.season >= 2023 THEN 'Impact Player era (2023+)'
         ELSE 'Before Impact Player' END        AS rule_era,
    COUNT(DISTINCT d.match_id || '-' || d.innings) AS innings,
    SUM(d.total_runs)                           AS runs,
    SUM(d.is_legal_ball)                        AS legal_balls,
    COUNT(*)                                    AS deliveries,
    SUM(d.is_wicket)                            AS wickets,
    SUM(d.is_four)                              AS fours,
    SUM(d.is_six)                               AS sixes,
    SUM(CASE WHEN d.is_legal_ball = 1 AND d.total_runs = 0 THEN 1 ELSE 0 END) AS dot_balls,
    SUM(d.wides + d.noballs + d.byes + d.legbyes + d.penalty) AS extras
FROM deliveries d
WHERE d.is_super_over = 0
GROUP BY d.season, d.venue, d.batting_team, d.bowling_team, d.phase, d.phase_order
ORDER BY d.season, d.phase_order, team;


-- @export: season_phase_trend
-- League-wide run rate by season and phase, with the change versus the
-- previous season (LAG) and each season's rank within the phase (RANK).
WITH phase_season AS (
    SELECT
        season,
        phase,
        phase_order,
        SUM(total_runs)    AS runs,
        SUM(is_legal_ball) AS legal_balls,
        SUM(is_wicket)     AS wickets,
        SUM(is_six)        AS sixes
    FROM deliveries
    WHERE is_super_over = 0
    GROUP BY season, phase, phase_order
),
with_rate AS (
    SELECT
        *,
        ROUND(runs * 6.0 / NULLIF(legal_balls, 0), 2) AS run_rate,
        ROUND(sixes * 6.0 / NULLIF(legal_balls, 0), 3) AS sixes_per_over
    FROM phase_season
)
SELECT
    season,
    phase,
    phase_order,
    CASE WHEN season >= 2023 THEN 'Impact Player era (2023+)'
         ELSE 'Before Impact Player' END                       AS rule_era,
    runs,
    legal_balls,
    wickets,
    run_rate,
    sixes_per_over,
    LAG(run_rate) OVER (PARTITION BY phase ORDER BY season)    AS prev_season_run_rate,
    ROUND(run_rate - LAG(run_rate) OVER (PARTITION BY phase ORDER BY season), 2) AS run_rate_change,
    ROUND(100.0 * (run_rate - LAG(run_rate) OVER (PARTITION BY phase ORDER BY season))
          / LAG(run_rate) OVER (PARTITION BY phase ORDER BY season), 1)        AS run_rate_change_pct,
    RANK() OVER (PARTITION BY phase ORDER BY run_rate DESC)    AS season_rank_in_phase,
    -- running total of runs across seasons, per phase
    SUM(runs) OVER (PARTITION BY phase ORDER BY season
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cumulative_runs
FROM with_rate
ORDER BY phase_order, season;


-- @export: innings_totals
-- One row per completed or partial innings (no super overs).
-- Used for the "200+ totals per season" bar, the average first-innings score
-- KPI and venue scoring. Includes each total's rank within its season and a
-- running count of 200+ totals through the season.
WITH innings AS (
    SELECT
        d.match_id,
        d.season,
        d.match_date,
        d.venue,
        d.innings,
        d.batting_team  AS team,
        d.bowling_team  AS opponent,
        SUM(d.total_runs)    AS total_runs,
        SUM(d.is_wicket)     AS wickets_lost,
        SUM(d.is_legal_ball) AS legal_balls
    FROM deliveries d
    WHERE d.is_super_over = 0
    GROUP BY d.match_id, d.season, d.match_date, d.venue, d.innings, d.batting_team, d.bowling_team
)
SELECT
    i.match_id,
    i.season,
    i.match_date,
    i.venue,
    m.city,
    i.innings,
    CASE i.innings WHEN 1 THEN 'Batting first' ELSE 'Chasing' END AS innings_label,
    i.team,
    i.opponent,
    i.total_runs,
    i.wickets_lost,
    i.legal_balls,
    ROUND(i.total_runs * 6.0 / NULLIF(i.legal_balls, 0), 2)  AS run_rate,
    CASE WHEN i.total_runs >= 200 THEN 1 ELSE 0 END          AS is_200_plus,
    m.is_no_result,
    CASE WHEN m.is_no_result = 1 OR m.winner IS NULL THEN 'No result'
         WHEN m.winner = i.team THEN 'Won'
         ELSE 'Lost' END                                     AS team_result,
    RANK() OVER (PARTITION BY i.season ORDER BY i.total_runs DESC) AS total_rank_in_season,
    SUM(CASE WHEN i.total_runs >= 200 THEN 1 ELSE 0 END)
        OVER (PARTITION BY i.season ORDER BY i.match_date, i.match_id, i.innings
              ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running_200_plus_in_season
FROM innings i
JOIN matches m ON m.match_id = i.match_id
ORDER BY i.season, i.match_date, i.match_id, i.innings;
