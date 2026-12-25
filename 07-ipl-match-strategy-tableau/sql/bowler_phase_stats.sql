-- =====================================================================
-- bowler_phase_stats.sql
-- Q3 (continued): Which bowling profiles win games? Economy and dot-ball % by phase.
--
-- Rules:
--   * balls bowled = LEGAL balls only (wides and no-balls excluded)
--   * runs conceded = runs off the bat + wides + no-balls
--     (byes, leg-byes and penalty runs are NOT charged to the bowler)
--   * wickets = bowled, caught, caught and bowled, lbw, stumped, hit wicket
--     (run outs, retirements and obstructing the field are not bowler wickets)
--   * dot ball = legal ball on which the bowler concedes 0 runs
--   * super overs are excluded
-- =====================================================================


-- @export: bowler_phase_stats
-- Tableau fact table. Grain: season x venue x team (bowling side) x bowler x phase.
-- In Tableau: economy = SUM([runs_conceded]) * 6 / SUM([legal_balls]),
--             dot %   = SUM([dot_balls]) / SUM([legal_balls]).
SELECT
    season,
    venue,
    bowling_team                         AS team,
    bowler,
    phase,
    phase_order,
    COUNT(DISTINCT match_id)             AS innings,
    SUM(is_legal_ball)                   AS legal_balls,
    SUM(bowler_runs)                     AS runs_conceded,
    SUM(is_bowler_wicket)                AS wickets,
    SUM(is_bowler_dot)                   AS dot_balls,
    SUM(is_four + is_six)                AS boundaries_conceded,
    SUM(is_wide)                         AS wides,
    SUM(is_noball)                       AS noballs
FROM deliveries
WHERE is_super_over = 0
GROUP BY season, venue, bowling_team, bowler, phase, phase_order
ORDER BY season, bowler, phase_order;


-- @export: bowler_career_phase
-- All-seasons bowler profile per phase, for bowlers with at least
-- :min_bowler_balls legal balls in that phase (HAVING).
-- Death-over specialist = qualifies in the Death phase AND is in the best
-- quartile for economy (NTILE) AND has a dot-ball % at or above the
-- average of qualified death bowlers (AVG() OVER window).
WITH phase_totals AS (
    SELECT
        bowler,
        phase,
        phase_order,
        SUM(is_legal_ball)                 AS legal_balls,
        SUM(bowler_runs)                   AS runs_conceded,
        SUM(is_bowler_wicket)              AS wickets,
        SUM(is_bowler_dot)                 AS dot_balls,
        SUM(is_four + is_six)              AS boundaries_conceded,
        MIN(season)                        AS first_season,
        MAX(season)                        AS last_season
    FROM deliveries
    WHERE is_super_over = 0
    GROUP BY bowler, phase, phase_order
    HAVING SUM(is_legal_ball) >= :min_bowler_balls
),
latest_team AS (
    SELECT bowler, team
    FROM (
        SELECT bowler, bowling_team AS team,
               ROW_NUMBER() OVER (PARTITION BY bowler ORDER BY match_date DESC, match_id DESC) AS rn
        FROM deliveries
        WHERE is_super_over = 0
    )
    WHERE rn = 1
),
scored AS (
    SELECT
        p.*,
        ROUND(p.runs_conceded * 6.0 / p.legal_balls, 2)               AS economy,
        ROUND(100.0 * p.dot_balls / p.legal_balls, 1)                 AS dot_ball_pct,
        ROUND(1.0 * p.legal_balls / NULLIF(p.wickets, 0), 1)          AS balls_per_wicket,
        ROUND(1.0 * p.runs_conceded / NULLIF(p.wickets, 0), 1)        AS bowling_average
    FROM phase_totals p
),
windowed AS (
    SELECT
        s.*,
        RANK()   OVER (PARTITION BY s.phase ORDER BY s.economy ASC)    AS economy_rank_in_phase,
        NTILE(4) OVER (PARTITION BY s.phase ORDER BY s.economy ASC)    AS economy_quartile,
        ROUND(AVG(s.dot_ball_pct) OVER (PARTITION BY s.phase), 1)      AS phase_avg_dot_ball_pct,
        ROUND(AVG(s.economy)      OVER (PARTITION BY s.phase), 2)      AS phase_avg_economy
    FROM scored s
)
SELECT
    w.bowler,
    t.team                                                             AS latest_team,
    w.phase,
    w.phase_order,
    w.first_season,
    w.last_season,
    w.legal_balls,
    -- cricket notation: 26 legal balls = 4.2 overs (4 overs and 2 balls)
    (w.legal_balls / 6) + (w.legal_balls % 6) / 10.0                   AS overs,
    w.runs_conceded,
    w.wickets,
    w.dot_balls,
    w.boundaries_conceded,
    w.economy,
    w.dot_ball_pct,
    w.balls_per_wicket,
    w.bowling_average,
    w.economy_rank_in_phase,
    w.economy_quartile,
    w.phase_avg_economy,
    w.phase_avg_dot_ball_pct,
    CASE WHEN w.phase = 'Death' AND w.economy_quartile = 1
          AND w.dot_ball_pct >= w.phase_avg_dot_ball_pct
         THEN 1 ELSE 0 END                                             AS is_death_specialist
FROM windowed w
LEFT JOIN latest_team t ON t.bowler = w.bowler
ORDER BY w.phase_order, w.economy_rank_in_phase;
