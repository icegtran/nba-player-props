# build_daily_example_input.py

import pandas as pd
from datetime import datetime
import time
import random
import argparse

from nba_api.stats.endpoints import ScoreboardV2, CommonTeamRoster
from nba_api.stats.static import teams as teams_static

# Same headers + safe_request pattern as scrape_API.py
CUSTOM_HEADERS = {
    'Host': 'stats.nba.com',
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'en-US,en;q=0.9',
    'Referer': 'https://www.nba.com/',
    'Connection': 'keep-alive',
}

def safe_request(func, max_retries=5):
    for _ in range(max_retries):
        try:
            return func()
        except Exception as e:
            print("Request error, retrying...", e)
            time.sleep(random.uniform(1, 3))
    return None


def get_scoreboard_games(game_date_str=None):
    """
    Fetch games for a given date using ScoreboardV2.
    game_date_str: 'YYYY-MM-DD' or None (defaults to today)
    """
    if game_date_str is None:
        game_date = datetime.today()
    else:
        game_date = datetime.strptime(game_date_str, "%Y-%m-%d")

    # NBA API expects MM/DD/YYYY format
    nba_date_str = game_date.strftime("%m/%d/%Y")
    print(f"Fetching games for {nba_date_str}...")

    sb = safe_request(lambda: ScoreboardV2(game_date=nba_date_str,
                                           day_offset=0,
                                           headers=CUSTOM_HEADERS,
                                           timeout=30))
    if sb is None:
        raise RuntimeError("Failed to fetch scoreboard data.")

    games_df = sb.game_header.get_data_frame()
    return games_df


def build_daily_example_input(season="2025", game_date_str=None, output_path="example_input.xlsx"):
    # 1) Get today’s (or specified date’s) games
    games_df = get_scoreboard_games(game_date_str)

    if games_df.empty:
        print("No games found for this date.")
        return

    # 2) Map TEAM_ID -> TEAM_ABBREVIATION
    teams_list = teams_static.get_teams()
    team_id_to_abbr = {t["id"]: t["abbreviation"] for t in teams_list}

    # 3) Get the team IDs playing today
    team_ids = set(games_df["HOME_TEAM_ID"]).union(set(games_df["VISITOR_TEAM_ID"]))
    print("Teams playing:", team_ids)

    # 4) Fetch rosters for all teams playing
    roster_frames = []
    for team_id in team_ids:
        print(f"Fetching roster for team_id={team_id}...")
        roster = safe_request(lambda: CommonTeamRoster(
            team_id=team_id,
            season=season,
            headers=CUSTOM_HEADERS,
            timeout=30
        ))
        if roster is None:
            print(f"Failed to get roster for team_id={team_id}, skipping.")
            continue

        df = roster.get_data_frames()[0]

        # Some versions have 'PLAYER', some 'PLAYER_NAME'
        if "PLAYER" in df.columns:
            name_col = "PLAYER"
        else:
            name_col = "PLAYER_NAME"

        df = df[[name_col]].copy()
        df.rename(columns={name_col: "PLAYER"}, inplace=True)
        df["TEAM_ID"] = team_id
        roster_frames.append(df)

        time.sleep(random.uniform(0.2, 0.5))

    if not roster_frames:
        print("No roster data fetched.")
        return

    roster_df = pd.concat(roster_frames, ignore_index=True)

    # 5) Build PLAYER / opponent rows for every player in each game
    rows = []

    for _, game in games_df.iterrows():
        home_id = game["HOME_TEAM_ID"]
        away_id = game["VISITOR_TEAM_ID"]

        home_abbr = team_id_to_abbr.get(home_id)
        away_abbr = team_id_to_abbr.get(away_id)

        if not home_abbr or not away_abbr:
            print(f"Missing abbreviation for teams {home_id}, {away_id}, skipping game.")
            continue

        # Home team players -> opponent = away_abbr
        home_players = roster_df[roster_df["TEAM_ID"] == home_id]
        for _, p in home_players.iterrows():
            rows.append({
                "PLAYER": p["PLAYER"],
                "opponent": away_abbr
            })

        # Away team players -> opponent = home_abbr
        away_players = roster_df[roster_df["TEAM_ID"] == away_id]
        for _, p in away_players.iterrows():
            rows.append({
                "PLAYER": p["PLAYER"],
                "opponent": home_abbr
            })

    # 6) Build DataFrame, drop duplicates, save to Excel
    example_df = pd.DataFrame(rows).drop_duplicates().reset_index(drop=True)

    if example_df.empty:
        print("No player rows built.")
        return

    example_df.to_excel(output_path, index=False)
    print(f"Saved {len(example_df)} rows to {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build daily example_input.xlsx for NBA player points model.")
    parser.add_argument("--season", default="2025", help="Season string (e.g. '2025').")
    parser.add_argument(
        "--date",
        default=None,
        help="Game date in YYYY-MM-DD (defaults to today if omitted)."
    )
    parser.add_argument(
        "--output",
        default="example_input.xlsx",
        help="Output Excel file name (default: example_input.xlsx)."
    )
    args = parser.parse_args()

    build_daily_example_input(
        season=args.season,
        game_date_str=args.date,
        output_path=args.output
    )
