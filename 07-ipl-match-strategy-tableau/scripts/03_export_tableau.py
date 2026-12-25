"""
03_export_tableau.py
--------------------
Run every SQL file in sql/ against the SQLite database and save each result as
a Tableau-ready CSV in data/processed/.

A SQL file can hold several queries. Each query starts with a marker line
    -- @export: <name>
and its result is written to data/processed/<name>.csv.

The queries in dashboard_results.sql go to results/ instead. They hold the
numbers each dashboard chart should show, so Tableau can be checked against SQL.

Queries may use these named parameters (minimum sample sizes):
    :min_batter_balls   balls faced in a phase to appear in batter_career_phase  (default 100)
    :min_bowler_balls   legal balls in a phase to appear in bowler_career_phase  (default 120)
    :min_venue_matches  decided matches to appear in venue_profile               (default 10)

Usage:
    python scripts/03_export_tableau.py
    python scripts/03_export_tableau.py --db data/processed/ipl.db --sql sql --out data/processed --results results
"""

import argparse
import csv
import re
import sqlite3
import sys
from pathlib import Path

SQL_ORDER = [
    "season_phase_scoring.sql",
    "toss_and_chasing.sql",
    "venue_profile.sql",
    "batter_phase_stats.sql",
    "bowler_phase_stats.sql",
    "tableau_tables.sql",
    "dashboard_results.sql",
]

RESULTS_SQL = "dashboard_results.sql"  # exported to --results, not --out

EXPORT_MARKER = re.compile(r"^--\s*@export:\s*([A-Za-z0-9_]+)\s*$", re.MULTILINE)


def split_exports(sql_text):
    """Return [(name, query)] for each '-- @export: name' block."""
    marks = list(EXPORT_MARKER.finditer(sql_text))
    blocks = []
    for i, mk in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(sql_text)
        query = sql_text[mk.end():end].strip()
        # drop the trailing ';' and any comment-only lines after the query
        query = query.rstrip().rstrip(";")
        blocks.append((mk.group(1), query))
    return blocks


def main():
    ap = argparse.ArgumentParser(description="Run sql/*.sql and export Tableau CSVs")
    ap.add_argument("--db", default="data/processed/ipl.db")
    ap.add_argument("--sql", default="sql")
    ap.add_argument("--out", default="data/processed")
    ap.add_argument("--results", default="results")
    ap.add_argument("--min-batter-balls", type=int, default=100)
    ap.add_argument("--min-bowler-balls", type=int, default=120)
    ap.add_argument("--min-venue-matches", type=int, default=10)
    args = ap.parse_args()

    db, sql_dir, out_dir = Path(args.db), Path(args.sql), Path(args.out)
    results_dir = Path(args.results)
    if not db.exists():
        sys.exit(f"Missing {db}. Run scripts/02_load_sqlite.py first.")
    out_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    params = {
        "min_batter_balls": args.min_batter_balls,
        "min_bowler_balls": args.min_bowler_balls,
        "min_venue_matches": args.min_venue_matches,
    }

    files = [sql_dir / f for f in SQL_ORDER if (sql_dir / f).exists()]
    files += sorted(p for p in sql_dir.glob("*.sql") if p.name not in SQL_ORDER)

    con = sqlite3.connect(db)
    failures = 0
    try:
        for path in files:
            blocks = split_exports(path.read_text(encoding="utf-8"))
            if not blocks:
                print(f"skip {path.name}: no '-- @export:' markers")
                continue
            for name, query in blocks:
                try:
                    cur = con.execute(query, params)
                except sqlite3.Error as e:
                    failures += 1
                    print(f"ERROR in {path.name} [{name}]: {e}")
                    continue
                cols = [c[0] for c in cur.description]
                rows = cur.fetchall()
                out = (results_dir if path.name == RESULTS_SQL else out_dir) / f"{name}.csv"
                with open(out, "w", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    w.writerow(cols)
                    w.writerows(rows)
                print(f"{path.name:<26} -> {out}  ({len(rows):,} rows, {len(cols)} cols)")
    finally:
        con.close()

    if failures:
        sys.exit(f"{failures} quer{'y' if failures == 1 else 'ies'} failed")
    print("done - connect Tableau to the CSVs in", out_dir)


if __name__ == "__main__":
    main()
