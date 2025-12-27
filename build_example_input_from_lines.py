#!/usr/bin/env python3
"""
build_example_input_from_lines.py

Builds example_input.xlsx for the NBA player points model
based on the lines we just pulled from The Odds API (lines.xlsx).

We only need:
  - PLAYER  (must match training_data PLAYER)
  - opponent (3-letter code used by the model)
"""

import pandas as pd

def main(
    lines_path: str = "lines.xlsx",
    output_path: str = "example_input.xlsx",
):
    # Load lines from Odds API script
    df = pd.read_excel(lines_path)

    # Expect columns: Player, Opponent, Line, ...
    if "Player" not in df.columns or "Opponent" not in df.columns:
        raise ValueError("Expected columns 'Player' and 'Opponent' in lines.xlsx")

    # Build minimal example_input with PLAYER + opponent
    out = df[["Player", "Opponent"]].copy()

    # Rename to match model.py expectations
    out.rename(columns={"Player": "PLAYER", "Opponent": "opponent"}, inplace=True)

    # Drop duplicate rows (same player & opponent)
    out = out.drop_duplicates(subset=["PLAYER", "opponent"]).reset_index(drop=True)

    # Save for model.py
    out.to_excel(output_path, index=False)
    print(f"Saved {len(out)} rows to {output_path}")

if __name__ == "__main__":
    main()
