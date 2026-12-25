-- =====================================================================
-- tableau_tables.sql
-- The three tables Tableau connects to, related on match_id:
--   matches     one row per match
--   deliveries  one row per ball (super overs removed)
--   team_phases one row per match, batting team and phase
-- Column names match the calculated fields in the dashboard, e.g.
-- counts_for_win_rate shows in Tableau as [Counts For Win Rate].
-- =====================================================================


-- @export: matches
SELECT
    match_id,
    season,
    match_date,
    venue,
    city,
    team1,
    team2,
    toss_winner,
    toss_decision,
    batting_first_team,
    chasing_team,
    winner,
    counts_for_win_rate,
    COALESCE(1 - batting_first_won, 0)                            AS chasing_team_won,
    COALESCE(toss_winner_won, 0)                                  AS toss_winner_won,
    first_innings_runs,
    CASE WHEN first_innings_runs >= 200 THEN 1 ELSE 0 END         AS first_innings_200_plus
FROM matches
ORDER BY season, match_date, match_id;


-- @export: deliveries
-- striker_out = 1 only when the batter on strike is dismissed. A batter run out
-- at the non-striker's end is not counted, because this row belongs to the striker.
SELECT
    match_id,
    season,
    venue,
    innings,
    over,
    phase,
    phase_order,
    batting_team,
    bowling_team,
    striker,
    bowler,
    total_runs,
    runs_off_bat,
    bowler_runs,
    is_legal_ball                                                 AS legal_ball,
    is_ball_faced                                                 AS ball_faced,
    is_bowler_dot                                                 AS dot_ball,
    CASE WHEN is_batter_out = 1 AND player_dismissed = striker THEN 1
         WHEN is_other_batter_out = 1 AND other_player_dismissed = striker THEN 1
         ELSE 0 END                                               AS striker_out
FROM deliveries
WHERE is_super_over = 0
ORDER BY season, match_date, match_id, innings, delivery_seq;


-- @export: team_phases
-- One row per match, batting team and phase, for the "What wins matches" page.
-- scored_faster = 1 for the team with the higher run rate in that phase of the
-- match, 0 for the other team, and empty when the rates are level or only one
-- team batted in the phase. Retired hurt is not a wicket.
WITH phase_totals AS (
    SELECT match_id, innings, batting_team, phase, phase_order,
           SUM(total_runs)                                        AS phase_runs,
           SUM(is_legal_ball)                                     AS phase_balls,
           SUM(is_wicket)                                         AS wickets_lost
    FROM deliveries
    WHERE is_super_over = 0 AND innings <= 2
    GROUP BY match_id, innings, batting_team, phase, phase_order
),
paired AS (
    SELECT a.*,
           1.0 * a.phase_runs / NULLIF(a.phase_balls, 0)          AS rate,
           1.0 * b.phase_runs / NULLIF(b.phase_balls, 0)          AS other_rate
    FROM phase_totals a
    LEFT JOIN phase_totals b
           ON b.match_id = a.match_id AND b.phase = a.phase AND b.innings <> a.innings
)
SELECT
    p.match_id,
    p.innings                                                     AS team_innings,
    p.batting_team                                                AS team,
    p.phase                                                       AS team_phase,
    p.phase_order                                                 AS team_phase_order,
    p.phase_runs,
    p.phase_balls,
    p.wickets_lost,
    CASE WHEN p.rate > p.other_rate THEN 1
         WHEN p.rate < p.other_rate THEN 0 END                    AS scored_faster,
    m.counts_for_win_rate                                         AS team_counts,
    CASE WHEN m.counts_for_win_rate = 1 AND m.winner = p.batting_team THEN 1
         ELSE 0 END                                               AS team_won
FROM paired p
JOIN matches m ON m.match_id = p.match_id
ORDER BY p.match_id, p.innings, p.phase_order;
