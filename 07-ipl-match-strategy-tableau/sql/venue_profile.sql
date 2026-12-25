-- =====================================================================
-- venue_profile.sql
-- Q2 (continued): How do venues differ - par score, chasing advantage, toss calls?
--
-- All-seasons summary per venue. Only venues with at least :min_venue_matches
-- decided matches are kept (HAVING), and venues are ranked by average
-- first-innings score (RANK) and by chase win % (DENSE_RANK).
-- For season-filterable venue charts in Tableau, use match_team_results.csv
-- and innings_totals.csv instead; this table is the fixed "venue cheat sheet".
-- =====================================================================


-- @export: venue_profile
WITH decided AS (
    SELECT *
    FROM matches
    WHERE counts_for_win_rate = 1
),
venue_stats AS (
    SELECT
        venue,
        MAX(city)                                                    AS city,
        MAX(country)                                                 AS country,
        MIN(season)                                                  AS first_season,
        MAX(season)                                                  AS last_season,
        COUNT(*)                                                     AS matches_with_result,
        ROUND(AVG(first_innings_runs), 1)                            AS avg_first_innings_runs,
        ROUND(AVG(CASE WHEN batting_first_won = 0 THEN second_innings_runs END), 1)
                                                                     AS avg_winning_chase_runs,
        MAX(first_innings_runs)                                      AS highest_first_innings,
        SUM(CASE WHEN first_innings_runs >= 200 THEN 1 ELSE 0 END)   AS first_innings_200_plus,
        SUM(1 - batting_first_won)                                   AS chasing_wins,
        SUM(toss_winner_won)                                         AS toss_winner_wins,
        SUM(CASE WHEN toss_decision = 'field' THEN 1 ELSE 0 END)     AS toss_winner_chose_field
    FROM decided
    GROUP BY venue
    HAVING COUNT(*) >= :min_venue_matches
)
SELECT
    venue,
    city,
    country,
    first_season,
    last_season,
    matches_with_result,
    avg_first_innings_runs,
    avg_winning_chase_runs,
    highest_first_innings,
    first_innings_200_plus,
    ROUND(100.0 * chasing_wins / matches_with_result, 1)             AS chase_win_pct,
    ROUND(100.0 * toss_winner_wins / matches_with_result, 1)         AS toss_winner_win_pct,
    ROUND(100.0 * toss_winner_chose_field / matches_with_result, 1)  AS chose_field_pct,
    CASE WHEN 100.0 * chasing_wins / matches_with_result >= 55 THEN 'Chasing ground'
         WHEN 100.0 * chasing_wins / matches_with_result <= 45 THEN 'Defending ground'
         ELSE 'Neutral' END                                          AS venue_type,
    RANK()       OVER (ORDER BY avg_first_innings_runs DESC)         AS rank_avg_first_innings,
    DENSE_RANK() OVER (ORDER BY 1.0 * chasing_wins / matches_with_result DESC) AS rank_chase_win_pct,
    ROUND(avg_first_innings_runs - AVG(avg_first_innings_runs) OVER (), 1)     AS vs_all_venue_avg
FROM venue_stats
ORDER BY rank_avg_first_innings;
