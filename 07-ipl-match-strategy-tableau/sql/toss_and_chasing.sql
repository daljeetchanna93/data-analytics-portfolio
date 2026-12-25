-- =====================================================================
-- toss_and_chasing.sql
-- Q2: Do toss and bat-first / chase decisions matter?
--
-- Rules:
--   * no-results, ties and rain-rule (D/L) matches are kept in the fact table
--     but excluded from every win %: counts_for_win_rate = 0 and won is NULL
-- =====================================================================


-- @export: match_team_results
-- Tableau fact table: one row per match per team (2 rows per match).
-- Because every match has exactly one chasing row and one toss-winner row:
--   chase win %      = SUM([won]) / COUNT([won])  filtered to chased = 1
--   toss winner win% = SUM([won]) / COUNT([won])  filtered to won_toss = 1
-- COUNT([won]) skips excluded matches automatically because won is empty for them.
WITH team_rows AS (
    SELECT match_id, team1 AS team, team2 AS opponent FROM matches
    UNION ALL
    SELECT match_id, team2 AS team, team1 AS opponent FROM matches
)
SELECT
    m.match_id,
    m.season,
    m.match_date,
    m.venue,
    m.city,
    m.country,
    m.stage,
    t.team,
    t.opponent,
    m.toss_winner,
    m.toss_decision,
    CASE WHEN m.toss_winner = t.team THEN 1 ELSE 0 END             AS won_toss,
    CASE WHEN m.toss_winner = t.team AND m.toss_decision = 'field' THEN 'Won toss, chose to field'
         WHEN m.toss_winner = t.team AND m.toss_decision = 'bat'   THEN 'Won toss, chose to bat'
         ELSE 'Lost toss' END                                       AS toss_situation,
    CASE WHEN m.batting_first_team = t.team THEN 1 ELSE 0 END      AS batted_first,
    CASE WHEN m.chasing_team = t.team THEN 1 ELSE 0 END            AS chased,
    CASE WHEN m.batting_first_team = t.team THEN 'Batting first' ELSE 'Chasing' END AS innings_label,
    CASE WHEN m.batting_first_team = t.team THEN m.first_innings_runs
         ELSE m.second_innings_runs END                             AS team_score,
    CASE WHEN m.batting_first_team = t.team THEN m.second_innings_runs
         ELSE m.first_innings_runs END                              AS opponent_score,
    m.first_innings_runs,
    m.is_no_result,
    m.is_tie,
    m.method,
    m.counts_for_win_rate,
    m.winner,
    CASE WHEN m.is_no_result = 1 OR m.winner IS NULL THEN 'No result'
         WHEN m.winner = t.team THEN 'Won'
         ELSE 'Lost' END                                            AS result,
    CASE WHEN m.counts_for_win_rate = 0 THEN NULL
         WHEN m.winner = t.team THEN 1
         ELSE 0 END                                                 AS won,
    m.impact_player_era
FROM team_rows t
JOIN matches m ON m.match_id = t.match_id
ORDER BY m.season, m.match_date, m.match_id, t.team;


-- @export: toss_chase_by_season
-- League-wide toss and chase outcomes per season, with the change versus the
-- previous season (LAG) and the cumulative all-time chase win % (running totals).
WITH decided AS (
    SELECT *
    FROM matches
    WHERE counts_for_win_rate = 1
),
season_stats AS (
    SELECT
        season,
        COUNT(*)                                                     AS matches_with_result,
        SUM(toss_winner_won)                                         AS toss_winner_wins,
        SUM(CASE WHEN toss_decision = 'field' THEN 1 ELSE 0 END)     AS toss_winner_chose_field,
        SUM(1 - batting_first_won)                                   AS chasing_wins,
        SUM(batting_first_won)                                       AS batting_first_wins,
        ROUND(AVG(first_innings_runs), 1)                            AS avg_first_innings_runs
    FROM decided
    GROUP BY season
),
all_seasons AS (
    SELECT season, SUM(is_no_result) AS no_result_matches, COUNT(*) AS matches_played
    FROM matches GROUP BY season
)
SELECT
    s.season,
    a.matches_played,
    a.no_result_matches,
    s.matches_with_result,
    s.toss_winner_wins,
    ROUND(100.0 * s.toss_winner_wins / s.matches_with_result, 1)        AS toss_winner_win_pct,
    ROUND(100.0 * s.toss_winner_chose_field / s.matches_with_result, 1) AS chose_field_pct,
    s.chasing_wins,
    ROUND(100.0 * s.chasing_wins / s.matches_with_result, 1)            AS chase_win_pct,
    ROUND(100.0 * s.chasing_wins / s.matches_with_result
          - LAG(100.0 * s.chasing_wins / s.matches_with_result) OVER (ORDER BY s.season), 1)
                                                                        AS chase_win_pct_change,
    SUM(s.chasing_wins) OVER (ORDER BY s.season
                              ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cumulative_chasing_wins,
    SUM(s.matches_with_result) OVER (ORDER BY s.season
                              ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cumulative_matches,
    ROUND(100.0 * SUM(s.chasing_wins) OVER (ORDER BY s.season ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
          / SUM(s.matches_with_result) OVER (ORDER BY s.season ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 1)
                                                                        AS cumulative_chase_win_pct,
    s.avg_first_innings_runs
FROM season_stats s
JOIN all_seasons a ON a.season = s.season
ORDER BY s.season;
