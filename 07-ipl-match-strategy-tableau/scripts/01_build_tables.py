"""
01_build_tables.py
------------------
Parse raw Cricsheet IPL files (CSV "Ashwin" format) into two clean tables:

    data/interim/deliveries.csv   one row per delivery, with derived columns
    data/interim/matches.csv      one row per match, with toss / result / innings info

It also writes two audit files so you can check the name clean-up:

    data/interim/team_name_map.csv    raw team name  -> clean team name (+ counts)
    data/interim/venue_name_map.csv   raw venue name -> clean venue name (+ counts)

Usage:
    python scripts/01_build_tables.py                    # reads data/raw
    python scripts/01_build_tables.py path/to/raw --out data/interim

Expected raw files (from https://cricsheet.org/downloads/ipl_csv2.zip):
    <match_id>.csv        ball-by-ball deliveries
    <match_id>_info.csv   key-value match information ("info,toss_winner,...")
Any other file in the folder (README.txt, all_matches.csv, ...) is ignored.
"""

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------------------
# Clean-up rules (edit these if you find more name variants in the audit files)
# ---------------------------------------------------------------------------

# Franchises that were renamed. Deccan Chargers and Sunrisers Hyderabad are
# different franchises, so they are deliberately NOT merged.
TEAM_RENAMES = {
    "Delhi Daredevils": "Delhi Capitals",
    "Kings XI Punjab": "Punjab Kings",
    "Royal Challengers Bangalore": "Royal Challengers Bengaluru",
    "Rising Pune Supergiants": "Rising Pune Supergiant",
}

# Venue clean-up happens in two steps:
#   1) drop everything after the first comma ("Eden Gardens, Kolkata" -> "Eden Gardens")
#   2) map known spelling variants / renamed grounds to one name
VENUE_ALIASES = {
    "M.Chinnaswamy Stadium": "M Chinnaswamy Stadium",
    "M. Chinnaswamy Stadium": "M Chinnaswamy Stadium",
    "Punjab Cricket Association Stadium": "Punjab Cricket Association IS Bindra Stadium",
    "Feroz Shah Kotla": "Arun Jaitley Stadium",
    "Feroz Shah Kotla Ground": "Arun Jaitley Stadium",
    "Sardar Patel Stadium": "Narendra Modi Stadium",
    "Sheikh Zayed Stadium": "Zayed Cricket Stadium",
    "Subrata Roy Sahara Stadium": "Maharashtra Cricket Association Stadium",  # Pune, renamed after 2012
    "Rajiv Gandhi Intl. Cricket Stadium": "Rajiv Gandhi International Stadium",
    "Dr. Y.S. Rajasekhara Reddy ACA-VDCA Cricket Stadium": "Dr YS Rajasekhara Reddy ACA-VDCA Cricket Stadium",
}

# Used only when the info file has no 'city' row and the venue has no ", City" suffix.
VENUE_CITY_FALLBACK = {
    "Dubai International Cricket Stadium": "Dubai",
    "Sharjah Cricket Stadium": "Sharjah",
    "Zayed Cricket Stadium": "Abu Dhabi",
}

CITY_ALIASES = {"Bangalore": "Bengaluru", "Bombay": "Mumbai", "Port Elizabeth": "Gqeberha"}

CITY_COUNTRY = {
    "Dubai": "United Arab Emirates", "Abu Dhabi": "United Arab Emirates",
    "Sharjah": "United Arab Emirates",
    "Cape Town": "South Africa", "Gqeberha": "South Africa", "Durban": "South Africa",
    "Centurion": "South Africa", "Johannesburg": "South Africa", "Kimberley": "South Africa",
    "East London": "South Africa", "Bloemfontein": "South Africa",
}

# Dismissals credited to the bowler. Everything else (run out, retired hurt,
# retired out, obstructing the field, ...) is not a bowler wicket.
BOWLER_WICKET_TYPES = {"bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"}

# Dismissals that do NOT count as the batter being out (for batting averages).
NOT_OUT_WICKET_TYPES = {"retired hurt", "retired not out"}

INT_COLS = ["runs_off_bat", "extras", "wides", "noballs", "byes", "legbyes", "penalty"]

DELIVERY_FILE = re.compile(r"^(\d+)\.csv$")
INFO_FILE = re.compile(r"^(\d+)_info\.csv$")


def clean_team(name):
    name = (name or "").strip()
    return TEAM_RENAMES.get(name, name)


def clean_venue(raw):
    raw = (raw or "").strip()
    base = raw.split(",")[0].strip()
    return VENUE_ALIASES.get(base, base)


def venue_suffix_city(raw):
    parts = [p.strip() for p in (raw or "").split(",")]
    return parts[-1] if len(parts) > 1 else ""


def clean_city(city):
    city = (city or "").strip()
    return CITY_ALIASES.get(city, city)


def phase_for_over(over):
    if over <= 6:
        return "Powerplay", 1
    if over <= 15:
        return "Middle", 2
    return "Death", 3


def season_to_year(season_raw, match_date):
    """'2007/08' -> 2008, '2020/21' -> 2020, '2023' -> 2023.

    A split season string is ambiguous (2007/08 was played in 2008, 2020/21 in 2020),
    so the year the match was actually played (from its date) is used when available.
    """
    if match_date and re.match(r"^\d{4}", match_date):
        return int(match_date[:4])
    s = (season_raw or "").strip()
    if re.fullmatch(r"\d{4}", s):
        return int(s)
    m = re.fullmatch(r"(\d{4})/(\d{2,4})", s)
    if m:  # no date: IPL is played in the second year of a split season, except 2020/21
        first = int(m.group(1))
        return first if first == 2020 else first + 1
    return None


def counts_for_win_rate(outcome, winner, method):
    """1 if a match belongs in win rates, else 0.

    Left out: no-results (no winner), ties (settled by a super over, not by
    batting first or chasing) and rain-rule matches (the target was adjusted).
    """
    return int(outcome == "result" and winner != "" and method == "")


def to_int(v):
    v = (v or "").strip()
    if v == "":
        return 0
    return int(float(v))


# ---------------------------------------------------------------------------
# Info files
# ---------------------------------------------------------------------------

def parse_info(path):
    """Read a key-value _info.csv. Keys can repeat (team x2, umpire, player, registry)."""
    info = defaultdict(list)
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if len(row) < 3 or row[0] != "info":
                continue  # e.g. the 'version,...' line
            key = row[1].strip()
            values = [v.strip() for v in row[2:]]
            info[key].append(values if len(values) > 1 else values[0])
    return info


def first(info, key, default=""):
    vals = info.get(key) or []
    if not vals:
        return default
    v = vals[0]
    return v if isinstance(v, str) else ",".join(v)


def build_match_row(match_id, info):
    teams_raw = [t for t in info.get("team", []) if isinstance(t, str)]
    teams = [clean_team(t) for t in teams_raw]
    outcome = first(info, "outcome").lower()          # '', 'no result', 'tie'
    winner = clean_team(first(info, "winner"))
    eliminator = clean_team(first(info, "eliminator"))  # super-over winner of a tie
    if outcome == "tie" and not winner and eliminator:
        winner = eliminator

    if first(info, "winner_runs"):
        result_type, margin = "runs", first(info, "winner_runs")
    elif first(info, "winner_wickets"):
        result_type, margin = "wickets", first(info, "winner_wickets")
    elif outcome == "tie":
        result_type, margin = "tie", ""
    elif outcome == "no result":
        result_type, margin = "no result", ""
    else:
        result_type, margin = outcome or "unknown", ""

    dates = [d for d in info.get("date", []) if isinstance(d, str)]
    match_date = dates[0].replace("/", "-") if dates else ""
    venue_raw = first(info, "venue")

    return {
        "match_id": match_id,
        "season_raw": first(info, "season"),
        "match_date": match_date,
        "event": first(info, "event"),
        "match_number": first(info, "match_number"),
        "stage": first(info, "stage"),
        "venue_raw": venue_raw,
        "city_raw": first(info, "city"),
        "team1_raw": teams_raw[0] if len(teams_raw) > 0 else "",
        "team2_raw": teams_raw[1] if len(teams_raw) > 1 else "",
        "team1": teams[0] if len(teams) > 0 else "",
        "team2": teams[1] if len(teams) > 1 else "",
        "toss_winner": clean_team(first(info, "toss_winner")),
        "toss_decision": first(info, "toss_decision").lower(),
        "outcome": outcome or "result",
        "winner": winner,
        "eliminator": eliminator,
        "result_type": result_type,
        "win_margin": margin,
        "method": first(info, "method"),
        "player_of_match": "; ".join(p for p in info.get("player_of_match", []) if isinstance(p, str)),
        "toss_winner_raw": first(info, "toss_winner"),
        "winner_raw": first(info, "winner"),
    }


# ---------------------------------------------------------------------------
# Main build
# ---------------------------------------------------------------------------

def find_files(raw_dir):
    deliveries, infos = {}, {}
    for p in sorted(raw_dir.rglob("*.csv")):
        m = DELIVERY_FILE.match(p.name)
        if m:
            deliveries.setdefault(m.group(1), p)
            continue
        m = INFO_FILE.match(p.name)
        if m:
            infos.setdefault(m.group(1), p)
    return deliveries, infos


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw_dir", nargs="?", default="data/raw", help="folder with unzipped Cricsheet files")
    ap.add_argument("--out", default="data/interim", help="output folder (default data/interim)")
    args = ap.parse_args()

    raw_dir, out_dir = Path(args.raw_dir), Path(args.out)
    if not raw_dir.is_dir():
        sys.exit(f"Raw folder not found: {raw_dir}. Unzip ipl_csv2.zip into it first.")
    out_dir.mkdir(parents=True, exist_ok=True)

    delivery_files, info_files = find_files(raw_dir)
    if not info_files:
        sys.exit(f"No <id>_info.csv files found under {raw_dir}.")
    print(f"Found {len(info_files)} info files and {len(delivery_files)} delivery files")

    # ---- matches ---------------------------------------------------------
    matches = pd.DataFrame([build_match_row(mid, parse_info(p)) for mid, p in info_files.items()])

    # ---- deliveries --------------------------------------------------------
    frames = []
    for mid, p in delivery_files.items():
        # dtype=str keeps "0.10" (10th delivery of an over) distinct from "0.1"
        df = pd.read_csv(p, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        df["match_id"] = mid  # trust the file name
        frames.append(df)
    d = pd.concat(frames, ignore_index=True)
    d.columns = [c.strip() for c in d.columns]

    for c in INT_COLS:
        if c not in d.columns:
            d[c] = "0"
        d[c] = d[c].map(to_int)
    for c in ["wicket_type", "player_dismissed", "other_wicket_type", "other_player_dismissed"]:
        if c not in d.columns:
            d[c] = ""
        d[c] = d[c].fillna("").str.strip()

    d["innings"] = d["innings"].map(to_int)
    ball_parts = d["ball"].str.strip().str.split(".", n=1, expand=True)
    d["over"] = ball_parts[0].astype(int) + 1
    d["ball_in_over"] = ball_parts[1].fillna("0").replace("", "0").astype(int)
    d["delivery_seq"] = d.groupby(["match_id", "innings"]).cumcount() + 1
    ph = d["over"].map(phase_for_over)
    d["phase"] = ph.str[0]
    d["phase_order"] = ph.str[1]

    d["batting_team_raw"] = d["batting_team"]
    d["batting_team"] = d["batting_team"].map(clean_team)
    d["bowling_team"] = d["bowling_team"].map(clean_team)

    d["total_runs"] = d["runs_off_bat"] + d["extras"]
    d["is_wide"] = (d["wides"] > 0).astype(int)
    d["is_noball"] = (d["noballs"] > 0).astype(int)
    d["is_legal_ball"] = ((d["is_wide"] == 0) & (d["is_noball"] == 0)).astype(int)
    d["is_ball_faced"] = (d["is_wide"] == 0).astype(int)          # batter faces no-balls, not wides
    d["bowler_runs"] = d["runs_off_bat"] + d["wides"] + d["noballs"]  # byes/leg-byes/penalty excluded
    d["is_bowler_dot"] = ((d["is_legal_ball"] == 1) & (d["bowler_runs"] == 0)).astype(int)
    d["is_batter_dot"] = ((d["is_ball_faced"] == 1) & (d["runs_off_bat"] == 0)).astype(int)
    # 'non_boundary' (newer Cricsheet files) marks a 4 that was run, not hit to the rope
    if "non_boundary" not in d.columns:
        d["non_boundary"] = ""
    ran_four = d["non_boundary"].fillna("").astype(str).str.strip().str.lower().isin(["true", "1"])
    d["is_four"] = ((d["runs_off_bat"] == 4) & ~ran_four).astype(int)
    d["is_six"] = (d["runs_off_bat"] == 6).astype(int)
    d["is_bowler_wicket"] = d["wicket_type"].str.lower().isin(BOWLER_WICKET_TYPES).astype(int)
    d["is_batter_out"] = ((d["player_dismissed"] != "") &
                          ~d["wicket_type"].str.lower().isin(NOT_OUT_WICKET_TYPES)).astype(int)
    d["is_other_batter_out"] = ((d["other_player_dismissed"] != "") &
                                ~d["other_wicket_type"].str.lower().isin(NOT_OUT_WICKET_TYPES)).astype(int)
    # wickets that count against the batting side (retired hurt / retired not out do not)
    d["is_wicket"] = d["is_batter_out"] + d["is_other_batter_out"]
    d["is_super_over"] = (d["innings"] > 2).astype(int)

    bad_extras = d[d["extras"] != d[["wides", "noballs", "byes", "legbyes", "penalty"]].sum(axis=1)]

    # ---- add innings info to matches ------------------------------------------
    reg = d[d["is_super_over"] == 0]
    inn = (reg.groupby(["match_id", "innings"])
              .agg(batting_team=("batting_team", "first"), runs=("total_runs", "sum"),
                   wkts=("is_wicket", "sum"), legal_balls=("is_legal_ball", "sum"))
              .reset_index())
    i1 = inn[inn.innings == 1].set_index("match_id")
    i2 = inn[inn.innings == 2].set_index("match_id")
    m = matches.set_index("match_id")
    m["first_innings_team"] = i1["batting_team"]
    m["first_innings_runs"] = i1["runs"]
    m["first_innings_wickets"] = i1["wkts"]
    m["first_innings_legal_balls"] = i1["legal_balls"]
    m["second_innings_team"] = i2["batting_team"]
    m["second_innings_runs"] = i2["runs"]
    m["second_innings_wickets"] = i2["wkts"]
    m["second_innings_legal_balls"] = i2["legal_balls"]
    m["has_super_over"] = d[d.is_super_over == 1].groupby("match_id").size().reindex(m.index).notna().astype(int)
    m = m.reset_index()

    def bat_first(r):
        if isinstance(r.first_innings_team, str) and r.first_innings_team:
            return r.first_innings_team
        # no ball bowled: infer from the toss
        other = r.team2 if r.toss_winner == r.team1 else r.team1
        if r.toss_decision == "bat":
            return r.toss_winner
        if r.toss_decision == "field":
            return other
        return ""

    m["batting_first_team"] = m.apply(bat_first, axis=1)
    m["chasing_team"] = m.apply(
        lambda r: (r.team2 if r.batting_first_team == r.team1 else r.team1) if r.batting_first_team else "", axis=1)
    m["is_no_result"] = (m["outcome"] == "no result").astype(int)
    m["is_tie"] = (m["outcome"] == "tie").astype(int)
    m["counts_for_win_rate"] = [counts_for_win_rate(o, w, x)
                                for o, w, x in zip(m["outcome"], m["winner"], m["method"])]
    # win flags stay empty for matches that are left out of win rates
    has_result = m["counts_for_win_rate"] == 1
    m["toss_winner_won"] = pd.Series(pd.NA, index=m.index, dtype="Int64")
    m.loc[has_result, "toss_winner_won"] = (m.loc[has_result, "toss_winner"] == m.loc[has_result, "winner"]).astype(int)
    m["batting_first_won"] = pd.Series(pd.NA, index=m.index, dtype="Int64")
    m.loc[has_result, "batting_first_won"] = (m.loc[has_result, "batting_first_team"] == m.loc[has_result, "winner"]).astype(int)

    # season, venue, city, country
    first_date = d.groupby("match_id")["start_date"].first() if "start_date" in d.columns else pd.Series(dtype=str)
    m["match_date"] = m.apply(lambda r: r.match_date or str(first_date.get(r.match_id, "")).replace("/", "-"), axis=1)
    if "season" in d.columns:
        d_season = d.groupby("match_id")["season"].first()
        m["season_raw"] = m.apply(lambda r: r.season_raw or str(d_season.get(r.match_id, "")), axis=1)
    m["season"] = m.apply(lambda r: season_to_year(r.season_raw, r.match_date), axis=1).astype("Int64")

    d_venue = d.groupby("match_id")["venue"].first() if "venue" in d.columns else pd.Series(dtype=str)
    m["venue_raw"] = m.apply(lambda r: r.venue_raw or str(d_venue.get(r.match_id, "")), axis=1)
    m["venue"] = m["venue_raw"].map(clean_venue)
    m["city_guess"] = m.apply(
        lambda r: clean_city(r.city_raw or venue_suffix_city(r.venue_raw) or VENUE_CITY_FALLBACK.get(r.venue, "")),
        axis=1)
    # one city per canonical venue (most common non-empty guess)
    venue_city = (m[m.city_guess != ""].groupby("venue")["city_guess"]
                  .agg(lambda s: Counter(s).most_common(1)[0][0]))
    m["city"] = m["venue"].map(venue_city).fillna("")
    # Cricsheet labels these two Punjab grounds inconsistently; set their real cities
    VENUE_CITY_OVERRIDE = {
        "Punjab Cricket Association IS Bindra Stadium": "Mohali",
        "Maharaja Yadavindra Singh International Cricket Stadium": "New Chandigarh",
    }
    m["city"] = m.apply(lambda r: VENUE_CITY_OVERRIDE.get(r.venue, r.city), axis=1)
    m["country"] = m["city"].map(lambda c: CITY_COUNTRY.get(c, "India" if c else ""))
    m["impact_player_era"] = (m["season"] >= 2023).astype(int)

    # carry match-level clean fields onto deliveries
    d = d.merge(m[["match_id", "season", "match_date", "venue", "city"]], on="match_id", how="left",
                suffixes=("_raw", ""))

    # ---- write outputs ----------------------------------------------------
    delivery_cols = [
        "match_id", "season", "match_date", "venue", "city", "innings", "is_super_over",
        "ball", "over", "ball_in_over", "delivery_seq", "phase", "phase_order",
        "batting_team", "bowling_team", "striker", "non_striker", "bowler",
        "runs_off_bat", "extras", "wides", "noballs", "byes", "legbyes", "penalty", "total_runs",
        "is_wide", "is_noball", "is_legal_ball", "is_ball_faced", "bowler_runs",
        "is_bowler_dot", "is_batter_dot", "is_four", "is_six",
        "wicket_type", "player_dismissed", "other_wicket_type", "other_player_dismissed",
        "is_wicket", "is_bowler_wicket", "is_batter_out", "is_other_batter_out",
    ]
    match_cols = [
        "match_id", "season", "season_raw", "match_date", "event", "match_number", "stage",
        "venue", "city", "country", "venue_raw", "team1", "team2", "toss_winner", "toss_decision",
        "batting_first_team", "chasing_team", "outcome", "winner", "eliminator", "result_type",
        "win_margin", "method", "is_no_result", "is_tie", "has_super_over",
        "counts_for_win_rate", "toss_winner_won", "batting_first_won", "player_of_match", "impact_player_era",
        "first_innings_runs", "first_innings_wickets", "first_innings_legal_balls",
        "second_innings_runs", "second_innings_wickets", "second_innings_legal_balls",
    ]
    d = d.sort_values(["season", "match_date", "match_id", "innings", "delivery_seq"])
    m = m.sort_values(["season", "match_date", "match_id"])
    d[delivery_cols].to_csv(out_dir / "deliveries.csv", index=False)
    m[match_cols].to_csv(out_dir / "matches.csv", index=False)

    # audit files
    team_raw = pd.concat([m["team1_raw"], m["team2_raw"], d["batting_team_raw"]])
    team_map = (pd.DataFrame({"raw_name": team_raw})
                .assign(clean_name=lambda x: x.raw_name.map(clean_team))
                .groupby(["clean_name", "raw_name"]).size().rename("rows").reset_index())
    team_map.to_csv(out_dir / "team_name_map.csv", index=False)
    venue_map = (m.groupby(["venue", "venue_raw", "city"]).size().rename("matches").reset_index()
                 .rename(columns={"venue": "clean_venue"}))
    venue_map.to_csv(out_dir / "venue_name_map.csv", index=False)

    # ---- summary ---------------------------------------------------------
    no_deliveries = sorted(set(info_files) - set(delivery_files))
    no_info = sorted(set(delivery_files) - set(info_files))
    print(f"matches.csv     : {len(m):,} matches, seasons {m.season.min()}-{m.season.max()}")
    print(f"deliveries.csv  : {len(d):,} deliveries ({int(d.is_super_over.sum())} super-over balls flagged)")
    print(f"no-result matches: {int(m.is_no_result.sum())}, ties: {int(m.is_tie.sum())}")
    print(f"counted in win rates: {int(m.counts_for_win_rate.sum()):,} "
          f"(left out: no-results, ties, {int((m.method != '').sum())} rain-rule matches)")
    print(f"teams (clean)   : {m.team1.nunique() if len(m) else 0} | venues (clean): {m.venue.nunique()} "
          f"from {m.venue_raw.nunique()} raw spellings")
    if len(bad_extras):
        print(f"WARNING: {len(bad_extras)} deliveries where extras != wides+noballs+byes+legbyes+penalty")
    if no_deliveries:
        print(f"WARNING: {len(no_deliveries)} matches have an info file but no deliveries file "
              f"(e.g. {no_deliveries[:3]})")
    if no_info:
        print(f"WARNING: {len(no_info)} delivery files have no info file (e.g. {no_info[:3]})")
    missing_season = m[m.season.isna()]
    if len(missing_season):
        print(f"WARNING: {len(missing_season)} matches with unparseable season")
    print(f"Wrote outputs to {out_dir}/ (check team_name_map.csv and venue_name_map.csv)")


if __name__ == "__main__":
    main()
