-- =====================================================================
-- batter_phase_stats.sql
-- Q3: Which batting profiles win games? Strike rate vs average by phase.
--
-- Rules:
--   * balls faced EXCLUDE wides (a no-ball counts as a ball faced)
--   * runs = runs off the bat only (extras are not the batter's runs)
--   * a dismissal is credited to the player dismissed (can be the non-striker,
--     e.g. run out), and 'retired hurt' / 'retired not out' are not dismissals
--   * super overs are excluded
-- =====================================================================


-- @export: batter_phase_stats
-- Tableau fact table. Grain: season x venue x team x batter x phase.
-- In Tableau: strike rate = SUM([runs]) * 100 / SUM([balls_faced]),
--             average     = SUM([runs]) / SUM([dismissals]).
WITH balls AS (
    SELECT
        season, venue, batting_team AS team, striker AS batter, phase, phase_order,
        match_id,
        runs_off_bat                  AS runs,
        is_ball_faced                 AS balls_faced,
        is_four                       AS fours,
        is_six                        AS sixes,
        is_batter_dot                 AS dot_balls,
        0                             AS dismissals
    FROM deliveries
    WHERE is_super_over = 0
),
outs AS (
    -- main dismissal on a ball (striker OR non-striker)
    SELECT season, venue, batting_team AS team, player_dismissed AS batter, phase, phase_order,
           match_id, 0, 0, 0, 0, 0, 1
    FROM deliveries
    WHERE is_super_over = 0 AND is_batter_out = 1
    UNION ALL
    -- rare second dismissal on the same ball
    SELECT season, venue, batting_team, other_player_dismissed, phase, phase_order,
           match_id, 0, 0, 0, 0, 0, 1
    FROM deliveries
    WHERE is_super_over = 0 AND is_other_batter_out = 1
),
all_events AS (
    SELECT * FROM balls
    UNION ALL
    SELECT * FROM outs
)
SELECT
    season,
    venue,
    team,
    batter,
    phase,
    phase_order,
    COUNT(DISTINCT match_id) AS innings,
    SUM(runs)                AS runs,
    SUM(balls_faced)         AS balls_faced,
    SUM(dismissals)          AS dismissals,
    SUM(fours)               AS fours,
    SUM(sixes)               AS sixes,
    SUM(dot_balls)           AS dot_balls
FROM all_events
GROUP BY season, venue, team, batter, phase, phase_order
ORDER BY season, batter, phase_order;


-- @export: batter_career_phase
-- All-seasons batter profile per phase, for batters with at least
-- :min_batter_balls balls faced in that phase (HAVING).
-- Window functions: RANK by strike rate within each phase, NTILE quartiles,
-- ROW_NUMBER to find each batter's most recent team.
WITH phase_totals AS (
    SELECT
        striker                                AS batter,
        phase,
        phase_order,
        SUM(runs_off_bat)                      AS runs,
        SUM(is_ball_faced)                     AS balls_faced,
        SUM(is_four)                           AS fours,
        SUM(is_six)                            AS sixes,
        SUM(is_batter_dot)                     AS dot_balls,
        MIN(season)                            AS first_season,
        MAX(season)                            AS last_season
    FROM deliveries
    WHERE is_super_over = 0
    GROUP BY striker, phase, phase_order
    HAVING SUM(is_ball_faced) >= :min_batter_balls
),
phase_outs AS (
    SELECT batter, phase, SUM(n) AS dismissals
    FROM (
        SELECT player_dismissed AS batter, phase, 1 AS n
        FROM deliveries WHERE is_super_over = 0 AND is_batter_out = 1
        UNION ALL
        SELECT other_player_dismissed, phase, 1
        FROM deliveries WHERE is_super_over = 0 AND is_other_batter_out = 1
    )
    GROUP BY batter, phase
),
overall AS (
    SELECT striker AS batter,
           ROUND(SUM(runs_off_bat) * 100.0 / NULLIF(SUM(is_ball_faced), 0), 1) AS overall_strike_rate
    FROM deliveries
    WHERE is_super_over = 0
    GROUP BY striker
),
latest_team AS (
    SELECT batter, team
    FROM (
        SELECT striker AS batter, batting_team AS team,
               ROW_NUMBER() OVER (PARTITION BY striker ORDER BY match_date DESC, match_id DESC) AS rn
        FROM deliveries
        WHERE is_super_over = 0
    )
    WHERE rn = 1
),
scored AS (
    SELECT
        p.*,
        COALESCE(o.dismissals, 0)                                          AS dismissals,
        ROUND(p.runs * 100.0 / p.balls_faced, 1)                           AS strike_rate,
        ROUND(1.0 * p.runs / NULLIF(o.dismissals, 0), 1)                   AS batting_average,
        ROUND(100.0 * p.dot_balls / p.balls_faced, 1)                      AS dot_ball_pct,
        ROUND(100.0 * (p.fours + p.sixes) / p.balls_faced, 1)              AS boundary_pct
    FROM phase_totals p
    LEFT JOIN phase_outs o ON o.batter = p.batter AND o.phase = p.phase
)
SELECT
    s.batter,
    t.team                                                              AS latest_team,
    s.phase,
    s.phase_order,
    s.first_season,
    s.last_season,
    s.runs,
    s.balls_faced,
    s.dismissals,
    s.fours,
    s.sixes,
    s.strike_rate,
    s.batting_average,
    s.dot_ball_pct,
    s.boundary_pct,
    ov.overall_strike_rate,
    RANK()   OVER (PARTITION BY s.phase ORDER BY s.strike_rate DESC)    AS strike_rate_rank_in_phase,
    NTILE(4) OVER (PARTITION BY s.phase ORDER BY s.strike_rate DESC)    AS strike_rate_quartile,
    CASE WHEN s.phase = 'Death'
          AND NTILE(4) OVER (PARTITION BY s.phase ORDER BY s.strike_rate DESC) = 1
         THEN 1 ELSE 0 END                                              AS is_death_specialist
FROM scored s
LEFT JOIN overall ov    ON ov.batter = s.batter
LEFT JOIN latest_team t ON t.batter = s.batter
ORDER BY s.phase_order, strike_rate_rank_in_phase;


-- @export: batter_season_leaders
-- Top 10 run-scorers per season (RANK, so ties can give more than 10 rows).
WITH season_runs AS (
    SELECT
        season,
        striker                                AS batter,
        MAX(batting_team)                      AS team,
        SUM(runs_off_bat)                      AS runs,
        SUM(is_ball_faced)                     AS balls_faced,
        COUNT(DISTINCT match_id)               AS innings
    FROM deliveries
    WHERE is_super_over = 0
    GROUP BY season, striker
),
ranked AS (
    SELECT
        *,
        ROUND(runs * 100.0 / NULLIF(balls_faced, 0), 1)              AS strike_rate,
        RANK() OVER (PARTITION BY season ORDER BY runs DESC)         AS runs_rank_in_season
    FROM season_runs
)
SELECT *
FROM ranked
WHERE runs_rank_in_season <= 10
ORDER BY season, runs_rank_in_season;
