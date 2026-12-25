"""
02_load_sqlite.py
-----------------
Load the clean tables from 01_build_tables.py into a SQLite database so the
analysis can be written in plain SQL (sql/*.sql).

Usage:
    python scripts/02_load_sqlite.py                         # data/interim -> data/processed/ipl.db
    python scripts/02_load_sqlite.py --in data/interim --db data/processed/ipl.db

Uses only the Python standard library (sqlite3) plus pandas for reading CSVs.
"""

import argparse
import sqlite3
import sys
from pathlib import Path

import pandas as pd

TABLES = {
    "deliveries": "deliveries.csv",
    "matches": "matches.csv",
}

INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_deliv_match ON deliveries(match_id, innings)",
    "CREATE INDEX IF NOT EXISTS ix_deliv_season_phase ON deliveries(season, phase)",
    "CREATE INDEX IF NOT EXISTS ix_deliv_striker ON deliveries(striker)",
    "CREATE INDEX IF NOT EXISTS ix_deliv_bowler ON deliveries(bowler)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_match_id ON matches(match_id)",
]


def main():
    ap = argparse.ArgumentParser(description="Load interim CSVs into SQLite")
    ap.add_argument("--in", dest="in_dir", default="data/interim")
    ap.add_argument("--db", default="data/processed/ipl.db")
    args = ap.parse_args()

    in_dir, db_path = Path(args.in_dir), Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()  # always rebuild from scratch

    con = sqlite3.connect(db_path)
    try:
        for table, fname in TABLES.items():
            path = in_dir / fname
            if not path.exists():
                sys.exit(f"Missing {path}. Run scripts/01_build_tables.py first.")
            # match_id as text: Cricsheet ids are numbers but are identifiers, not quantities
            df = pd.read_csv(path, dtype={"match_id": str}, keep_default_na=False, na_values=[""])
            # columns with blanks (e.g. win flags for no-results) are read as float;
            # store whole-number columns as INTEGER so SQL sums print as 2, not 2.0
            for col in df.select_dtypes("float").columns:
                vals = df[col].dropna()
                if (vals == vals.round()).all():
                    df[col] = df[col].astype("Int64")
            df.to_sql(table, con, index=False)
            print(f"loaded {table:<11} {len(df):>9,} rows")
        for stmt in INDEXES:
            con.execute(stmt)
        con.commit()

        # quick sanity checks
        (n_legal_over,) = con.execute("""
            SELECT COUNT(*) FROM (
                SELECT match_id, innings, SUM(is_legal_ball) AS legal
                FROM deliveries WHERE is_super_over = 0
                GROUP BY match_id, innings HAVING legal > 120)""").fetchone()
        if n_legal_over:
            print(f"WARNING: {n_legal_over} innings with more than 120 legal balls - check the raw data")
    finally:
        con.close()
    print(f"database written to {db_path}")


if __name__ == "__main__":
    main()
