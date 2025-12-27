# build_player_points_recs.py

import pandas as pd
import argparse

def build_recommendations(
    predictions_path="predictions.xlsx",
    lines_path="lines.xlsx",
    output_path="player_points_recommendations.xlsx",
    min_edge=1.5
):
    # Load predictions
    preds = pd.read_excel(predictions_path)
    # Expected: Player, Opponent, Points

    # Load lines
    lines = pd.read_excel(lines_path)
    # Expected: Player, Opponent, Line, (optional: Sportsbook, etc.)

    # Normalize column names just in case
    preds.rename(columns={"PLAYER": "Player"}, inplace=True)
    lines.rename(columns={"PLAYER": "Player"}, inplace=True)

    print(f"Predictions rows: {len(preds)}")
    print(f"Lines rows: {len(lines)}")

    # Inner join on Player + Opponent
    merged = pd.merge(
        preds,
        lines,
        on=["Player", "Opponent"],
        how="inner",
        suffixes=("_pred", "_line")
    )

    print(f"Merged rows (with both pred + line): {len(merged)}")

    if merged.empty:
        print("No overlapping players between predictions and lines. Check names/opponents.")
        return

    # Compute edge
    merged["edge"] = merged["Points"] - merged["Line"]
    merged["edge_pct_of_line"] = merged["edge"] / merged["Line"].replace(0, pd.NA)

    # Decide pick
    def decide_pick(row):
        delta = row["edge"]
        if delta >= min_edge:
            return "over"
        elif delta <= -min_edge:
            return "under"
        else:
            return "no_play"

    merged["pick"] = merged.apply(decide_pick, axis=1)

    # Optional: filter to only actual plays
    plays = merged[merged["pick"] != "no_play"].copy()

    # Sort by absolute edge (biggest edges first)
    plays["abs_edge"] = plays["edge"].abs()
    plays = plays.sort_values("abs_edge", ascending=False)

    # Save both full and filtered
    merged.to_excel(output_path, index=False)
    print(f"Saved all merged rows (including no_play) to {output_path}")

    plays_output_path = output_path.replace(".xlsx", "_plays_only.xlsx")
    plays.to_excel(plays_output_path, index=False)
    print(f"Saved recommended plays to {plays_output_path}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build NBA player points recommendations from predictions + lines.")
    parser.add_argument("--predictions", default="predictions.xlsx", help="Path to predictions file.")
    parser.add_argument("--lines", default="lines.xlsx", help="Path to lines file.")
    parser.add_argument("--output", default="player_points_recommendations.xlsx", help="Output Excel file name.")
    parser.add_argument("--min-edge", type=float, default=1.5, help="Minimum points edge to make a play.")
    args = parser.parse_args()

    build_recommendations(
        predictions_path=args.predictions,
        lines_path=args.lines,
        output_path=args.output,
        min_edge=args.min_edge
    )
