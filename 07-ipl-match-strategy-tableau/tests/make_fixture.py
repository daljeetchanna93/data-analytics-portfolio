"""
Generate a small, deterministic SYNTHETIC fixture in Cricsheet "CSV (Ashwin)" format.

    python tests/make_fixture.py        # writes tests/fixture/raw/

The data is simulated (fake player names, random but realistic ball outcomes).
It exists only to test the pipeline - never use it for findings.

What it covers:
  * 4 matches across 2 seasons with split-season strings "2007/08" and "2020/21"
  * renamed teams (Delhi Daredevils -> Delhi Capitals, Kings XI Punjab,
    Royal Challengers Bangalore) and venue spelling variants
    ("M.Chinnaswamy Stadium" vs "M Chinnaswamy Stadium, Bengaluru")
  * a tie decided by a super over (innings 3 and 4)
  * a no-result match abandoned during the first innings
  * both delivery-file layouts: the 22-column one (2008 files) and the newer
    27-column one with actual_delivery, non_boundary and fielder columns (2020 files),
    including one all-run four (non_boundary = true)
  * an over with 10 deliveries (ball "2.10"), wides, no-balls, byes, leg-byes,
    a non-striker run out and a 'retired hurt'
"""

import csv
import hashlib
import random
from pathlib import Path

OUT = Path(__file__).parent / "fixture" / "raw"

ROSTERS = {
    "Kings XI Punjab": ["KP Opener", "KP Anchor", "KP Hitter", "KP Keeper", "KP Allround",
                        "KP Finisher", "KP Spinner", "KP Seamer", "KP Quick", "KP Leggie", "KP Yorker"],
    "Delhi Daredevils": ["DD Opener", "DD Anchor", "DD Hitter", "DD Keeper", "DD Allround",
                         "DD Finisher", "DD Spinner", "DD Seamer", "DD Quick", "DD Leggie", "DD Yorker"],
    "Royal Challengers Bangalore": ["RCB Opener", "RCB Anchor", "RCB Hitter", "RCB Keeper", "RCB Allround",
                                    "RCB Finisher", "RCB Spinner", "RCB Seamer", "RCB Quick", "RCB Leggie",
                                    "RCB Yorker"],
}
# same franchise, new name (players keep their names)
ROSTERS["Delhi Capitals"] = ROSTERS["Delhi Daredevils"]

MATCHES = [
    dict(id="900001", season="2007/08", date="2008/04/19", number=2,
         venue="Punjab Cricket Association Stadium, Mohali", city="Chandigarh",
         teams=["Kings XI Punjab", "Delhi Daredevils"], toss=("Delhi Daredevils", "field"),
         ten_ball_over=True),
    dict(id="900002", season="2007/08", date="2008/04/22", number=5,
         venue="M.Chinnaswamy Stadium", city="Bangalore",
         teams=["Royal Challengers Bangalore", "Delhi Daredevils"],
         toss=("Royal Challengers Bangalore", "bat"), force_tie=True),
    dict(id="900003", season="2020/21", date="2020/09/20", number=2,
         venue="Dubai International Cricket Stadium", city=None,   # no city row, like some real files
         teams=["Delhi Capitals", "Kings XI Punjab"], toss=("Kings XI Punjab", "field"),
         nonstriker_runout=True, retired_hurt=True),
    dict(id="900004", season="2020/21", date="2020/10/05", number=19,
         venue="M Chinnaswamy Stadium, Bengaluru", city="Bengaluru",
         teams=["Royal Challengers Bangalore", "Delhi Capitals"], toss=("Delhi Capitals", "field"),
         abandon_after_balls=51),
]

HEADER = ["match_id", "season", "start_date", "venue", "innings", "ball", "batting_team", "bowling_team",
          "striker", "non_striker", "bowler", "runs_off_bat", "extras", "wides", "noballs", "byes",
          "legbyes", "penalty", "wicket_type", "player_dismissed", "other_wicket_type",
          "other_player_dismissed"]

HEADER27 = ["match_id", "season", "start_date", "venue", "innings", "ball", "actual_delivery", "batting_team",
            "bowling_team", "striker", "non_striker", "bowler", "runs_off_bat", "extras", "wides", "noballs",
            "byes", "legbyes", "penalty", "non_boundary", "wicket_type", "player_dismissed",
            "other_wicket_type", "other_player_dismissed", "fielder_1", "fielder_2", "fielder_3"]


def blank(n):
    return "" if n == 0 else n


def phase_of(over_idx):
    return "pp" if over_idx < 6 else ("mid" if over_idx < 15 else "death")


RUN_DIST = {  # runs off bat for a legal ball: (values, weights)
    "pp": ([0, 1, 2, 3, 4, 6], [46, 28, 6, 1, 14, 5]),
    "mid": ([0, 1, 2, 3, 4, 6], [36, 42, 9, 1, 8, 4]),
    "death": ([0, 1, 2, 3, 4, 6], [30, 32, 10, 1, 15, 12]),
}
WICKET_P = {"pp": 0.035, "mid": 0.04, "death": 0.07}


class Innings:
    def __init__(self, rng, m, inn_no, bat, bowl, target=None, max_overs=20, max_wkts=10,
                 abandon_after=None, clamp_to=None):
        self.rng, self.m, self.inn_no = rng, m, inn_no
        self.bat, self.bowl = bat, bowl
        self.target, self.max_overs, self.max_wkts = target, max_overs, max_wkts
        self.abandon_after, self.clamp_to = abandon_after, clamp_to
        self.rows, self.runs, self.wkts = [], 0, 0

    def run(self):
        rng, m = self.rng, self.m
        order = list(ROSTERS[self.bat])
        bowlers = ROSTERS[self.bowl][5:11] if self.max_overs == 20 else ROSTERS[self.bowl][-1:]
        next_in = 2
        striker, non_striker = order[0], order[1]
        overs_by = {b: 0 for b in bowlers}
        prev_bowler, deliveries_total = None, 0
        retired_done = False
        for ov in range(self.max_overs):
            choices = [b for b in bowlers if b != prev_bowler and overs_by[b] < 4] or bowlers
            bowler = rng.choice(choices)
            overs_by[bowler] += 1
            prev_bowler = bowler
            legal, seq = 0, 0
            ph = phase_of(ov)
            while legal < 6:
                if self.abandon_after is not None and deliveries_total >= self.abandon_after:
                    return
                seq += 1
                deliveries_total += 1
                r = dict(runs_off_bat=0, wides=0, noballs=0, byes=0, legbyes=0, penalty=0,
                         wicket_type="", player_dismissed="", other_wicket_type="", other_player_dismissed="")
                forced_wide = m.get("ten_ball_over") and self.inn_no == 1 and ov == 2 and seq <= 4
                u = rng.random()
                if forced_wide or u < 0.035:
                    r["wides"] = 5 if (not forced_wide and rng.random() < 0.1) else 1
                elif u < 0.042:
                    r["noballs"] = 1
                    r["runs_off_bat"] = rng.choices(*RUN_DIST[ph])[0]
                else:
                    legal += 1
                    if rng.random() < 0.03:
                        r["legbyes" if rng.random() < 0.6 else "byes"] = rng.choice([1, 1, 4])
                    else:
                        r["runs_off_bat"] = rng.choices(*RUN_DIST[ph])[0]
                        if rng.random() < WICKET_P[ph] and self.wkts < self.max_wkts:
                            r["runs_off_bat"] = 0
                            r["wicket_type"] = rng.choices(
                                ["caught", "bowled", "lbw", "run out", "stumped", "caught and bowled"],
                                [60, 17, 9, 7, 3, 4])[0]
                            r["player_dismissed"] = striker
                    # scripted events
                    if m.get("nonstriker_runout") and self.inn_no == 1 and ov == 17 and legal == 2:
                        r.update(runs_off_bat=1, wicket_type="run out", player_dismissed=non_striker,
                                 byes=0, legbyes=0)
                    if (m.get("retired_hurt") and self.inn_no == 2 and ov == 9 and legal == 6
                            and not retired_done):
                        r.update(runs_off_bat=0, wicket_type="retired hurt", player_dismissed=striker,
                                 byes=0, legbyes=0)
                        retired_done = True
                extras = r["wides"] + r["noballs"] + r["byes"] + r["legbyes"] + r["penalty"]
                total = r["runs_off_bat"] + extras
                if self.clamp_to is not None and self.runs + total > self.clamp_to:
                    # force the tie: the ball becomes a legal dot once scores would pass level
                    if r["wides"] or r["noballs"]:
                        legal += 1
                    r.update(runs_off_bat=0, byes=0, legbyes=0, wides=0, noballs=0)
                    extras, total = 0, 0
                self.rows.append([
                    m["id"], m["season"], m["date"].replace("/", "-"), m["venue"], self.inn_no,
                    f"{ov}.{seq}", self.bat, self.bowl, striker, non_striker, bowler,
                    r["runs_off_bat"], extras, blank(r["wides"]), blank(r["noballs"]), blank(r["byes"]),
                    blank(r["legbyes"]), blank(r["penalty"]), r["wicket_type"], r["player_dismissed"],
                    r["other_wicket_type"], r["other_player_dismissed"]])
                self.runs += total
                # strike rotation
                ran = r["runs_off_bat"] + r["byes"] + r["legbyes"] + max(r["wides"] - 1, 0)
                if r["player_dismissed"]:
                    if r["wicket_type"] != "retired hurt":
                        self.wkts += 1
                    if self.wkts >= self.max_wkts or next_in >= len(order):
                        return
                    newcomer = order[next_in]
                    next_in += 1
                    if r["player_dismissed"] == striker:
                        striker = newcomer
                    else:
                        non_striker = newcomer
                if ran % 2 == 1:
                    striker, non_striker = non_striker, striker
                if self.target is not None and self.runs >= self.target:
                    return
            striker, non_striker = non_striker, striker


def info_rows(m, winner, outcome_rows, pom):
    rows = [["version", "2.2.0"], ["info", "balls_per_over", "6"]]
    rows += [["info", "team", t] for t in m["teams"]]
    rows += [["info", "gender", "male"], ["info", "season", m["season"]], ["info", "date", m["date"]],
             ["info", "event", "Indian Premier League"], ["info", "match_number", str(m["number"])],
             ["info", "venue", m["venue"]]]
    if m["city"]:
        rows.append(["info", "city", m["city"]])
    rows += [["info", "toss_winner", m["toss"][0]], ["info", "toss_decision", m["toss"][1]]]
    if pom:
        rows.append(["info", "player_of_match", pom])
    rows += [["info", "umpire", "Umpire One"], ["info", "umpire", "Umpire Two"],
             ["info", "match_referee", "Referee One"]]
    rows += outcome_rows
    for t in m["teams"]:
        rows += [["info", "player", t, p] for p in ROSTERS[t]]
    for t in m["teams"]:
        rows += [["info", "registry", "people", p, hashlib.md5(p.encode()).hexdigest()[:8]] for p in ROSTERS[t]]
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20250101)
    for m in MATCHES:
        t1, t2 = m["teams"]
        toss_w, dec = m["toss"]
        other = t2 if toss_w == t1 else t1
        bat1, bat2 = (toss_w, other) if dec == "bat" else (other, toss_w)
        rows, outcome_rows, pom = [], [], None

        i1 = Innings(rng, m, 1, bat1, bat2, abandon_after=m.get("abandon_after_balls"))
        i1.run()
        rows += i1.rows
        if m.get("abandon_after_balls"):
            outcome_rows = [["info", "outcome", "no result"]]
        else:
            if m.get("force_tie"):
                i2 = Innings(rng, m, 2, bat2, bat1, clamp_to=i1.runs)
            else:
                i2 = Innings(rng, m, 2, bat2, bat1, target=i1.runs + 1)
            i2.run()
            rows += i2.rows
            if m.get("force_tie") and i2.runs == i1.runs:
                s3 = Innings(rng, m, 3, bat2, bat1, max_overs=1, max_wkts=2)
                s3.run()
                s4 = Innings(rng, m, 4, bat1, bat2, max_overs=1, max_wkts=2, target=s3.runs + 1)
                s4.run()
                rows += s3.rows + s4.rows
                elim = bat1 if s4.runs > s3.runs else bat2
                outcome_rows = [["info", "outcome", "tie"], ["info", "eliminator", elim]]
                pom = ROSTERS[elim][0]
            elif i2.runs > i1.runs:
                outcome_rows = [["info", "winner", bat2], ["info", "winner_wickets", str(10 - i2.wkts)]]
                pom = ROSTERS[bat2][1]
            elif i1.runs > i2.runs:
                outcome_rows = [["info", "winner", bat1], ["info", "winner_runs", str(i1.runs - i2.runs)]]
                pom = ROSTERS[bat1][2]
            else:
                outcome_rows = [["info", "outcome", "tie"]]

        with open(OUT / f"{m['id']}.csv", "w", newline="") as f:
            w = csv.writer(f)
            if m["season"] == "2020/21":
                # newer 27-column layout: extra columns the pipeline must tolerate
                w.writerow(HEADER27)
                legal_count = {}
                marked = False
                for r in rows:
                    rec = dict(zip(HEADER, r))
                    key = rec["innings"]
                    if rec["wides"] == "" and rec["noballs"] == "":
                        legal_count[key] = legal_count.get(key, 0) + 1
                    rec["actual_delivery"] = legal_count.get(key, 0)
                    rec["non_boundary"] = ""
                    if not marked and rec["runs_off_bat"] == 4:
                        rec["non_boundary"] = "true"   # an all-run four
                        marked = True
                    if rec["wicket_type"] in ("caught", "run out", "stumped"):
                        rec["fielder_1"] = ROSTERS[rec["bowling_team"]][3]
                    w.writerow([rec.get(c, "") for c in HEADER27])
            else:
                w.writerow(HEADER)
                w.writerows(rows)
        with open(OUT / f"{m['id']}_info.csv", "w", newline="") as f:
            csv.writer(f).writerows(info_rows(m, None, outcome_rows, pom))
        print(m["id"], m["season"], m["teams"], "->", outcome_rows[0][1:], f"({len(rows)} deliveries)")

    # files the pipeline must ignore
    (OUT / "README.txt").write_text("Synthetic fixture for pipeline tests. Not real data.\n")


if __name__ == "__main__":
    main()
