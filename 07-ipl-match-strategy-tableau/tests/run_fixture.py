"""
End-to-end test on the synthetic fixture in tests/fixture/raw/.

    python tests/run_fixture.py

Runs 01 -> 02 -> 03 into tests/_out/ (never into data/processed) and then
checks the outputs against numbers computed independently from the raw files.
"""

import csv
import importlib.util
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "tests" / "fixture" / "raw"
OUT = ROOT / "tests" / "_out"
PY = sys.executable


def run(*args):
    print("\n$", " ".join(str(a) for a in args))
    subprocess.run([PY, *map(str, args)], cwd=ROOT, check=True)


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(v):
    return int(v) if v not in ("", None) else 0


failures = []


def check(cond, msg):
    print(("  PASS  " if cond else "  FAIL  ") + msg)
    if not cond:
        failures.append(msg)


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    run("scripts/01_build_tables.py", RAW, "--out", OUT / "interim")
    run("scripts/02_load_sqlite.py", "--in", OUT / "interim", "--db", OUT / "ipl.db")
    run("scripts/03_export_tableau.py", "--db", OUT / "ipl.db", "--sql", "sql", "--out", OUT / "processed",
        "--results", OUT / "results",
        "--min-batter-balls", "5", "--min-bowler-balls", "6", "--min-venue-matches", "1")

    # ---- independent expectations straight from the raw fixture ----------
    raw_rows = []
    for p in sorted(RAW.glob("*.csv")):
        if p.name[:-4].isdigit():
            raw_rows += read(p)
    regular = [r for r in raw_rows if int(r["innings"]) <= 2]
    faced = defaultdict(int)
    bowler_runs = defaultdict(int)
    legal_by_innings = defaultdict(int)
    for r in regular:
        if num(r["wides"]) == 0:
            faced[r["striker"]] += 1
        bowler_runs[r["bowler"]] += num(r["runs_off_bat"]) + num(r["wides"]) + num(r["noballs"])
        if num(r["wides"]) == 0 and num(r["noballs"]) == 0:
            legal_by_innings[(r["match_id"], r["innings"])] += 1

    P = OUT / "processed"
    print("\nChecks")
    matches = read(OUT / "interim" / "matches.csv")
    deliveries = read(OUT / "interim" / "deliveries.csv")
    check(len(matches) == 4, f"4 matches parsed (got {len(matches)})")
    check({m["season"] for m in matches} == {"2008", "2020"},
          f"seasons '2007/08'->2008 and '2020/21'->2020 (got {sorted({m['season'] for m in matches})})")
    all_teams = {m["team1"] for m in matches} | {m["team2"] for m in matches} | \
                {d["batting_team"] for d in deliveries} | {d["bowling_team"] for d in deliveries}
    check(not ({"Delhi Daredevils", "Kings XI Punjab", "Royal Challengers Bangalore"} & all_teams),
          f"old team names normalised (teams: {sorted(all_teams)})")
    venues = {m["venue"] for m in matches}
    check("M Chinnaswamy Stadium" in venues and len([v for v in venues if "Chinnaswamy" in v]) == 1,
          f"Chinnaswamy spellings merged (venues: {sorted(venues)})")
    check(any(m["venue"] == "Dubai International Cricket Stadium" and m["city"] == "Dubai"
              and m["country"] == "United Arab Emirates" for m in matches),
          "missing city filled from venue fallback (Dubai, UAE)")
    check(any(d["ball"] == "2.10" and d["over"] == "3" and d["ball_in_over"] == "10" for d in deliveries),
          "ball '2.10' parsed as over 3, delivery 10 (not 2.1)")
    nr = [m for m in matches if m["is_no_result"] == "1"]
    check(len(nr) == 1 and nr[0]["toss_winner_won"] == "" and nr[0]["batting_first_won"] == "",
          "no-result match has empty win flags")
    tie = [m for m in matches if m["is_tie"] == "1"]
    check(len(tie) == 1 and tie[0]["winner"] != "" and tie[0]["has_super_over"] == "1",
          "tie resolved to super-over winner")
    check(len(tie) == 1 and tie[0]["counts_for_win_rate"] == "0" and tie[0]["toss_winner_won"] == "",
          "tie left out of win rates")
    spec = importlib.util.spec_from_file_location("build", ROOT / "scripts" / "01_build_tables.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    rule = build.counts_for_win_rate
    check((rule("result", "A", ""), rule("result", "A", "D/L"), rule("tie", "A", ""), rule("no result", "", ""))
          == (1, 0, 0, 0), "win-rate rule: normal result in; rain-rule, tie and no-result out")

    # Tableau tables agree with the raw balls
    tab = read(P / "deliveries.csv")
    check(len(tab) == len(regular), f"Tableau deliveries exclude super overs ({len(tab)} = {len(regular)})")
    check(sum(num(r["striker_out"]) for r in tab)
          == sum(1 for r in regular if r["player_dismissed"] == r["striker"] and r["wicket_type"] != "retired hurt"),
          "striker_out counts only the batter on strike")
    totals = read(OUT / "results" / "dashboard_totals.csv")[0]
    check(totals["matches_in_win_rates"] == "2", "dashboard totals count 2 of the 4 fixture matches in win rates")

    # team_phases: runs and wickets agree with the raw balls, one faster team per phase
    tp = read(P / "team_phases.csv")
    main_balls = [r for r in regular if r["innings"] in ("1", "2")]
    check(sum(num(r["phase_runs"]) for r in tp) == sum(num(r["runs_off_bat"]) + num(r["extras"]) for r in main_balls),
          "team_phases runs == raw runs, super overs excluded")
    check(sum(num(r["wickets_lost"]) for r in tp)
          == sum(1 for r in main_balls if r["player_dismissed"] and r["wicket_type"] != "retired hurt"),
          "team_phases wickets exclude retired hurt")
    faster = defaultdict(list)
    for r in tp:
        faster[(r["match_id"], r["team_phase"])].append(r["scored_faster"])
    check(all(sorted(v) in (["0", "1"], ["", ""], [""]) for v in faster.values()),
          "each phase has one faster team, or none when level or only one team batted")
    check(all(r["team_won"] == "0" for r in tp if r["team_counts"] == "0"),
          "team_phases gives no win in matches left out of win rates")

    # batter balls faced exclude wides
    bcp = read(P / "batter_phase_stats.csv")
    got_faced = defaultdict(int)
    for r in bcp:
        got_faced[r["batter"]] += num(r["balls_faced"])
    check(dict(got_faced) == {k: v for k, v in faced.items()},
          "batter balls_faced (all phases) == raw non-wide deliveries per striker, super overs excluded")
    total_wides = sum(1 for r in regular if num(r["wides"]) > 0)
    check(sum(got_faced.values()) == len(regular) - total_wides,
          f"total balls faced = deliveries - wides ({sum(got_faced.values())} = {len(regular)} - {total_wides})")

    # bowler runs exclude byes / leg-byes
    bps = read(P / "bowler_phase_stats.csv")
    got_br = defaultdict(int)
    for r in bps:
        got_br[r["bowler"]] += num(r["runs_conceded"])
    check(dict(got_br) == dict(bowler_runs), "bowler runs_conceded == bat runs + wides + no-balls")
    byes = sum(num(r["byes"]) + num(r["legbyes"]) for r in regular)
    check(byes > 0, f"fixture really contains byes/leg-byes ({byes})")

    # legal balls per innings <= 120 and match innings_totals
    it = read(P / "innings_totals.csv")
    check(all(num(r["legal_balls"]) <= 120 for r in it), "no innings has more than 120 legal balls")
    check(all(num(r["legal_balls"]) == legal_by_innings[(r["match_id"], r["innings"])] for r in it),
          "innings legal balls match raw count")
    check(all(r["innings"] in ("1", "2") for r in it), "super overs excluded from innings_totals")

    # match_team_results: 2 rows per match, won empty for no-result
    mtr = read(P / "match_team_results.csv")
    check(len(mtr) == 8, f"match_team_results has 2 rows per match (got {len(mtr)})")
    check(all(r["won"] == "" for r in mtr if r["result"] == "No result"), "won is empty for no-results")
    check(sum(num(r["chased"]) for r in mtr) == 4, "exactly one chasing row per match")

    tcs = read(P / "toss_chase_by_season.csv")
    s2020 = [r for r in tcs if r["season"] == "2020"][0]
    check(s2020["matches_with_result"] == "1" and s2020["no_result_matches"] == "1",
          "2020 win % uses 1 decided match, no-result excluded")

    # phase buckets
    bad_phase = [d for d in deliveries if not (
        (1 <= int(d["over"]) <= 6 and d["phase"] == "Powerplay") or
        (7 <= int(d["over"]) <= 15 and d["phase"] == "Middle") or
        (16 <= int(d["over"]) <= 20 and d["phase"] == "Death"))]
    check(not bad_phase, "phase buckets: 1-6 Powerplay, 7-15 Middle, 16-20 Death")

    # bowler wickets exclude run outs / retired hurt
    bw = sum(num(r["wickets"]) for r in bps)
    raw_bw = sum(1 for r in regular if r["wicket_type"] in
                 {"caught", "bowled", "lbw", "stumped", "caught and bowled", "hit wicket"})
    check(bw == raw_bw, f"bowler wickets exclude run outs/retired hurt ({bw} = {raw_bw})")
    outs = sum(num(r["dismissals"]) for r in bcp)
    raw_outs = sum(1 for r in regular if r["player_dismissed"] and r["wicket_type"] != "retired hurt")
    check(outs == raw_outs, f"batter dismissals exclude retired hurt ({outs} = {raw_outs})")

    raw_fours = sum(1 for r in regular if num(r["runs_off_bat"]) == 4 and r.get("non_boundary", "") != "true")
    got_fours = sum(num(r["fours"]) for r in bcp)
    check(got_fours == raw_fours and any(r.get("non_boundary") == "true" for r in regular),
          f"all-run fours (non_boundary) not counted as boundaries ({got_fours} = {raw_fours})")

    expected = ["season_phase_scoring", "season_phase_trend", "innings_totals", "match_team_results",
                "toss_chase_by_season", "venue_profile", "batter_phase_stats", "batter_career_phase",
                "batter_season_leaders", "bowler_phase_stats", "bowler_career_phase", "matches", "deliveries",
                "team_phases"]
    missing = [e for e in expected if not (P / f"{e}.csv").exists() or not read(P / f"{e}.csv")]
    check(not missing, f"all {len(expected)} exports exist and are non-empty (missing/empty: {missing})")

    print()
    if failures:
        print(f"{len(failures)} check(s) FAILED")
        sys.exit(1)
    print(f"All checks passed. Outputs in {OUT} (not data/processed).")


if __name__ == "__main__":
    main()
