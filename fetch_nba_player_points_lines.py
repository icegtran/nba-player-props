#!/usr/bin/env python3
"""
fetch_nba_player_points_lines.py

Uses The Odds API to pull NBA player_points props and writes lines.xlsx
for your NBA player points model pipeline.

Env vars:
  ODDS_API_KEY or THE_ODDS_API_KEY - your Odds API key
  NBA_POINTS_BOOKMAKER (optional)  - e.g. "draftkings", defaults to draftkings
  ODDS_REGIONS (optional)          - defaults to "us"
"""

import os
import sys
import logging
from datetime import datetime
import unicodedata
import time

import requests
import pandas as pd

SPORT = "basketball_nba"
MARKET = "player_points"

# Team name -> 3-letter code to match your training/opponent codes
TEAM_NAME_TO_ABBR = {
    "Atlanta Hawks": "ATL",
    "Boston Celtics": "BOS",
    "Brooklyn Nets": "BKN",
    "Charlotte Hornets": "CHA",
    "Chicago Bulls": "CHI",
    "Cleveland Cavaliers": "CLE",
    "Dallas Mavericks": "DAL",
    "Denver Nuggets": "DEN",
    "Detroit Pistons": "DET",
    "Golden State Warriors": "GSW",
    "Houston Rockets": "HOU",
    "Indiana Pacers": "IND",
    "Los Angeles Clippers": "LAC",
    "Los Angeles Lakers": "LAL",
    "Memphis Grizzlies": "MEM",
    "Miami Heat": "MIA",
    "Milwaukee Bucks": "MIL",
    "Minnesota Timberwolves": "MIN",
    "New Orleans Pelicans": "NOP",
    "New York Knicks": "NYK",
    "Oklahoma City Thunder": "OKC",
    "Orlando Magic": "ORL",
    "Philadelphia 76ers": "PHI",
    "Phoenix Suns": "PHX",
    "Portland Trail Blazers": "POR",
    "Sacramento Kings": "SAC",
    "San Antonio Spurs": "SAS",
    "Toronto Raptors": "TOR",
    "Utah Jazz": "UTA",
    "Washington Wizards": "WAS",
}

TRAINING_FILES = [
    "training_data-2025.xlsx",
    "training_data-2024.xlsx",
    "training_data-2023.xlsx",
    "training_data-2022.xlsx",
]


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def normalize_name(name: str) -> str:
    """
    Normalize player names so Odds API description and NBA API names match
    even with accents / punctuation differences.
    """
    if not isinstance(name, str):
        return ""

    # strip accents
    name = unicodedata.normalize("NFKD", name)
    name = "".join(c for c in name if not unicodedata.combining(c))

    # lowercase, remove dots and extra spaces
    name = name.replace(".", " ")
    name = " ".join(name.split())
    return name.lower()


def build_player_team_map() -> dict:
    """
    Build {normalized_player_name: latest_team_abbr} from your training_data-*.xlsx.
    We use MATCHUP[:3] as the team code.
    """
    frames = []
    for fname in TRAINING_FILES:
        if not os.path.exists(fname):
            logging.warning("Training file not found, skipping: %s", fname)
            continue
        logging.info("Loading training data from %s", fname)
        try:
            df = pd.read_excel(fname, usecols=["GAME_DATE", "MATCHUP", "PLAYER"])
        except Exception as e:
            logging.error("Failed to read %s: %s", fname, e)
            continue
        df["source_file"] = fname
        frames.append(df)

    if not frames:
        logging.error("No training_data-*.xlsx files found. Cannot build player->team map.")
        return {}

    all_df = pd.concat(frames, ignore_index=True)

    # Let pandas infer date (you saw the warning, but it's fine)
    all_df["GAME_DATE_PARSED"] = pd.to_datetime(all_df["GAME_DATE"], errors="coerce")
    all_df["TEAM"] = all_df["MATCHUP"].str[:3]
    all_df["name_norm"] = all_df["PLAYER"].apply(normalize_name)

    # sort so "latest row wins"
    all_df = all_df.sort_values("GAME_DATE_PARSED")

    mapping = {}
    for _, row in all_df.iterrows():
        mapping[row["name_norm"]] = row["TEAM"]

    logging.info("Built player->team map for %d players", len(mapping))
    return mapping


def get_api_key() -> str:
    api_key = os.getenv("ODDS_API_KEY") or os.getenv("THE_ODDS_API_KEY")
    if not api_key:
        logging.error("Set ODDS_API_KEY or THE_ODDS_API_KEY in your environment.")
        sys.exit(1)
    return api_key


def fetch_events(api_key: str):
    """
    Use /v4/sports/{sport}/events to get list of upcoming NBA games
    (id, home_team, away_team, commence_time).
    """
    url = f"https://api.the-odds-api.com/v4/sports/{SPORT}/events"
    params = {
        "apiKey": api_key,
        # you can add commenceTimeFrom/To later if you want "today only"
    }
    logging.info("Requesting events: %s", url)
    resp = requests.get(url, params=params, timeout=20)
    try:
        resp.raise_for_status()
    except Exception as e:
        logging.error("Events API error (%s): %s", resp.status_code, resp.text)
        raise e
    logging.info(
        "Events response: %s, x-requests-remaining=%s",
        resp.status_code,
        resp.headers.get("x-requests-remaining"),
    )
    return resp.json()


def fetch_event_player_points(api_key: str, event_id: str, regions: str, bookmaker: str):
    """
    Use /v4/sports/{sport}/events/{eventId}/odds with markets=player_points
    to get props for a single game.
    """
    url = f"https://api.the-odds-api.com/v4/sports/{SPORT}/events/{event_id}/odds"
    params = {
        "apiKey": api_key,
        "regions": regions,
        "markets": MARKET,
        "oddsFormat": "american",
        "bookmakers": bookmaker,
    }
    logging.debug("Requesting event odds: %s %s", url, params)
    resp = requests.get(url, params=params, timeout=20)
    # If game is too far out / book has no props yet, this might be 404 or empty
    if resp.status_code == 404:
        logging.debug("No odds yet for event %s (404)", event_id)
        return None

    try:
        resp.raise_for_status()
    except Exception as e:
        logging.warning("Event odds error for %s (%s): %s", event_id, resp.status_code, resp.text)
        return None

    return resp.json()


def main():
    setup_logging()

    api_key = get_api_key()
    bookmaker = os.getenv("NBA_POINTS_BOOKMAKER", "draftkings")
    regions = os.getenv("ODDS_REGIONS", "us")

    player_team_map = build_player_team_map()
    if not player_team_map:
        logging.error("Player->team map is empty; aborting.")
        sys.exit(1)

    events = fetch_events(api_key)
    if not events:
        logging.error("No NBA events returned from Odds API.")
        sys.exit(1)

    rows = []
    skipped_unknown_teams = 0
    skipped_no_team_match = 0

    for ev in events:
        event_id = ev.get("id")
        home_name = ev.get("home_team")
        away_name = ev.get("away_team")
        commence_time = ev.get("commence_time")

        home_abbr = TEAM_NAME_TO_ABBR.get(home_name)
        away_abbr = TEAM_NAME_TO_ABBR.get(away_name)

        if not home_abbr or not away_abbr:
            skipped_unknown_teams += 1
            logging.warning(
                "Unknown team name(s) in event, skipping: home=%s away=%s", home_name, away_name
            )
            continue

        # Pull player_points for this event
        odds_data = fetch_event_player_points(api_key, event_id, regions, bookmaker)
        # If no props yet, skip
        if not odds_data:
            continue

        # odds_data is a single-event object (similar to /odds for one game)
        bk = None
        for b in odds_data.get("bookmakers", []):
            if b.get("key") == bookmaker:
                bk = b
                break
        if not bk:
            continue

        market = None
        for m in bk.get("markets", []):
            if m.get("key") == MARKET:
                market = m
                break
        if not market:
            continue

        # Combine Over/Under for each player into one row
        per_player = {}

        for outcome in market.get("outcomes", []):
            side = (outcome.get("name") or "").lower()  # "over" / "under"
            player_desc = outcome.get("description") or ""
            line = outcome.get("point")
            price = outcome.get("price")

            key = player_desc

            if key not in per_player:
                per_player[key] = {
                    "Player": player_desc,
                    "Line": line,
                    "Odds_Over": None,
                    "Odds_Under": None,
                    "Bookmaker": bookmaker,
                    "Game_Time": commence_time,
                    "Home_Team": home_abbr,
                    "Away_Team": away_abbr,
                }

            # if multiple (alt) lines exist, we keep the first we see for now
            if per_player[key]["Line"] is None:
                per_player[key]["Line"] = line

            if side == "over":
                per_player[key]["Odds_Over"] = price
            elif side == "under":
                per_player[key]["Odds_Under"] = price

        # resolve Opponent from your training-based player -> team mapping
        for player_desc, rec in per_player.items():
            norm = normalize_name(player_desc)
            player_team = player_team_map.get(norm)

            if not player_team:
                skipped_no_team_match += 1
                logging.debug("No team match for player %s (norm=%s)", player_desc, norm)
                continue

            if player_team == home_abbr:
                opponent_abbr = away_abbr
            elif player_team == away_abbr:
                opponent_abbr = home_abbr
            else:
                skipped_no_team_match += 1
                logging.debug(
                    "Player %s team=%s does not match home=%s or away=%s",
                    player_desc,
                    player_team,
                    home_abbr,
                    away_abbr,
                )
                continue

            rec["Opponent"] = opponent_abbr
            rows.append(rec)

        # Be a little polite about rate limiting
        time.sleep(0.2)

    df = pd.DataFrame(rows)
    if df.empty:
        logging.error("No player lines gathered; nothing to write.")
        logging.error("skipped_unknown_teams=%d, skipped_no_team_match=%d",
                      skipped_unknown_teams, skipped_no_team_match)
        sys.exit(1)

    cols = [
        "Player",
        "Opponent",
        "Line",
        "Odds_Over",
        "Odds_Under",
        "Bookmaker",
        "Game_Time",
        "Home_Team",
        "Away_Team",
    ]
    df = df.reindex(columns=cols)

    out_path = "lines.xlsx"
    df.to_excel(out_path, index=False)
    logging.info("Saved %s with %d rows", out_path, len(df))
    logging.info("Skipped events with unknown team names: %d", skipped_unknown_teams)
    logging.info("Skipped players with unknown/mismatched team: %d", skipped_no_team_match)


if __name__ == "__main__":
    main()
