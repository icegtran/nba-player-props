import os
import subprocess
import sys
from datetime import datetime, timezone
import pandas as pd
import psycopg2

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def run(cmd: list[str]):
    print(">>", " ".join(cmd), flush=True)
    subprocess.check_call(cmd, cwd=PROJECT_DIR)

def env_required(name: str) -> str:
    v = os.getenv(name)
    if not v:
        raise RuntimeError(f"Missing required env var: {name}")
    return v

def delete_existing_for_date(conn, game_date_utc: str):
    # game_date_utc is 'YYYY-MM-DD'
    with conn.cursor() as cur:
        cur.execute(
            """
            delete from public.nba_player_points_recommendations
            where game_datetime::date = %s::date;
            """,
            (game_date_utc,),
        )
    conn.commit()

def insert_csv(conn, csv_path: str):
    df = pd.read_csv(csv_path)

    # Normalize league to lowercase just in case
    if "league" in df.columns:
        df["league"] = df["league"].astype(str).str.lower()

    cols = [
        "game_datetime","league","market","sportsbook","player","team","opponent",
        "home_team","away_team","line","projection","edge","edge_pct","pick_value",
        "odds_over","odds_under","model_version","source_run_id"
    ]
    df = df[cols].copy()

    # Insert rows
    with conn.cursor() as cur:
        for _, r in df.iterrows():
            cur.execute(
                """
                insert into public.nba_player_points_recommendations
                (game_datetime, league, market, sportsbook, player, team, opponent,
                 home_team, away_team, line, projection, edge, edge_pct, pick_value,
                 odds_over, odds_under, model_version, source_run_id)
                values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s);
                """,
                tuple(r.values.tolist()),
            )
    conn.commit()

def main():
    # Required env
    env_required("ODDS_API_KEY")
    db_url = env_required("SUPABASE_DB_URL")  # We’ll add this in Railway

    # Optional behavior
    min_edge = os.getenv("NBA_POINTS_MIN_EDGE", "1.5")
    model_version = os.getenv("NBA_POINTS_MODEL_VERSION", "v1.0-nba-points-xgb")

    print("[INFO] Starting NBA Points daily pipeline...", flush=True)

    # 1) Fetch lines from Odds API (writes lines.xlsx)
    run([sys.executable, "fetch_nba_player_points_lines.py"])

    # 2) Build example_input from lines (writes example_input.xlsx)
    run([sys.executable, "build_example_input_from_lines.py"])

    # 3) Run model (writes predictions.xlsx)
    run([sys.executable, "model.py"])

    # 4) Build recs (writes plays-only xlsx)
    run([sys.executable, "build_player_points_recs.py", "--min-edge", str(min_edge)])

    # 5) Convert to Supabase-ready CSV (ensure league is lowercase in that script too)
    #    If your script supports args, keep default; else it uses defaults.
    #    You can also pass model_version via env by editing nba_points_recs_to_supabase_csv.py.
    run([sys.executable, "nba_points_recs_to_supabase_csv.py"])

    # 6) Push to Supabase DB (delete slate date then insert)
    # Determine slate date from the CSV game_datetime values (UTC date)
    csv_path = os.path.join(PROJECT_DIR, "nba_player_points_recommendations.csv")
    df = pd.read_csv(csv_path)
    if df.empty:
        print("[WARN] CSV is empty; nothing to insert.", flush=True)
        return

    df["game_datetime"] = pd.to_datetime(df["game_datetime"], utc=True, errors="coerce")
    game_date_utc = df["game_datetime"].dt.date.min().isoformat()

    print(f"[INFO] Connecting to Supabase DB...", flush=True)
    conn = psycopg2.connect(db_url)

    print(f"[INFO] Deleting existing rows for UTC date: {game_date_utc}", flush=True)
    delete_existing_for_date(conn, game_date_utc)

    print(f"[INFO] Inserting {len(df)} rows...", flush=True)
    insert_csv(conn, csv_path)

    conn.close()
    print("[OK] NBA Points daily pipeline complete.", flush=True)

if __name__ == "__main__":
    main()
