#!/usr/bin/env python3
"""
Convert player_points_recommendations_plays_only.xlsx
into a Supabase-ready CSV for table nba_player_points_recommendations.
"""

import pandas as pd
from datetime import datetime
import argparse

def build_supabase_csv(
    input_path="player_points_recommendations_plays_only.xlsx",
    output_path="nba_player_points_recommendations.csv",
    model_version="v1.0-nba-points-xgb",
    source_run_id=None,
):
    df = pd.read_excel(input_path)

    # Expect these columns from build_player_points_recs.py + fetch_nba_player_points_lines.py:
    # Player, Opponent, Points, Line, Odds_Over, Odds_Under,
    # Bookmaker, Game_Time, Home_Team, Away_Team, edge, edge_pct_of_line, pick, abs_edge

    # Sanity-check columns
    required_cols = [
        "Player",
        "Opponent",
        "Points",
        "Line",
        "Odds_Over",
        "Odds_Under",
        "Bookmaker",
        "Game_Time",
        "Home_Team",
        "Away_Team",
        "edge",
        "edge_pct_of_line",
        "pick",
    ]
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns in input: {missing}")

    # Derive player's team from opponent vs home/away:
    # If opponent == Home_Team -> player's team = Away_Team, else Home_Team
    def infer_team(row):
        if row["Opponent"] == row["Home_Team"]:
            return row["Away_Team"]
        elif row["Opponent"] == row["Away_Team"]:
            return row["Home_Team"]
        # fallback: unknown, return None
        return None

    df["team"] = df.apply(infer_team, axis=1)

    # Parse Game_Time to ISO 8601 (Supabase will ingest as timestamptz)
    # Odds API already returns ISO timestamps, but we'll normalize anyway.
    def to_iso(dt_str):
        try:
            dt = pd.to_datetime(dt_str, utc=True)
            return dt.isoformat()
        except Exception:
            return None

    df["game_datetime"] = df["Game_Time"].apply(to_iso)

    if source_run_id is None:
        # e.g. "2025-12-01T16:30:00Z"
        source_run_id = datetime.utcnow().isoformat()

    # Build the exact column set for the table (excluding id/created_at which are defaulted in DB)
    out = pd.DataFrame({
        "game_datetime": df["game_datetime"],
        "league": "nba",
        "market": "player_points",
        "sportsbook": df["Bookmaker"],
        "player": df["Player"],
        "team": df["team"],
        "opponent": df["Opponent"],
        "home_team": df["Home_Team"],
        "away_team": df["Away_Team"],
        "line": df["Line"],
        "projection": df["Points"],
        "edge": df["edge"],
        "edge_pct": df["edge_pct_of_line"],
        "pick_value": df["pick"],
        "odds_over": df["Odds_Over"],
        "odds_under": df["Odds_Under"],
        "model_version": model_version,
        "source_run_id": source_run_id,
    })

    # Optional: drop any rows missing game_datetime or player
    out = out.dropna(subset=["game_datetime", "player", "opponent"])

    out.to_csv(output_path, index=False)
    print(f"Saved Supabase CSV to {output_path} with {len(out)} rows.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build Supabase CSV for NBA player points recommendations.")
    parser.add_argument("--input", default="player_points_recommendations_plays_only.xlsx", help="Input XLSX file.")
    parser.add_argument("--output", default="nba_player_points_recommendations.csv", help="Output CSV path.")
    parser.add_argument("--model-version", default="v1.0-nba-points-xgb", help="Model version string.")
    parser.add_argument("--source-run-id", default=None, help="Optional source run id (else auto-generated).")
    args = parser.parse_args()

    build_supabase_csv(
        input_path=args.input,
        output_path=args.output,
        model_version=args.model_version,
        source_run_id=args.source_run_id,
    )
