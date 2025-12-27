from nba_api.stats.endpoints import playergamelog, leaguedashplayerstats
import pandas as pd
import time
import random
import argparse
import sys
import unicodedata

CUSTOM_HEADERS = {
    "Host": "stats.nba.com",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nba.com/",
    "Connection": "keep-alive",
}

def safe_request(func, max_retries=8, base_sleep=1.0, jitter=(0.3, 1.2), label="request"):
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            return func()
        except Exception as e:
            last_err = e
            sleep_s = base_sleep * (2 ** (attempt - 1)) + random.uniform(*jitter)
            print(f"[WARN] {label} failed (attempt {attempt}/{max_retries}): {e}", flush=True)
            print(f"[WARN] sleeping {sleep_s:.2f}s then retrying...", flush=True)
            time.sleep(sleep_s)
    print(f"[ERROR] {label} failed after {max_retries} retries: {last_err}", flush=True)
    return None

def get_players_who_played(season: str) -> pd.DataFrame:
    print(f"[INFO] Fetching player list for season={season} ...", flush=True)

    req = safe_request(
        lambda: leaguedashplayerstats.LeagueDashPlayerStats(
            season=season, headers=CUSTOM_HEADERS, timeout=60
        ),
        label=f"LeagueDashPlayerStats(season={season})",
    )
    if req is None:
        raise RuntimeError(
            f"Could not fetch LeagueDashPlayerStats for season={season}. "
            f"Try season like '2025-26'. stats.nba.com may also be blocking/rate limiting."
        )

    df = req.get_data_frames()[0]
    if df.empty:
        raise RuntimeError(
            f"LeagueDashPlayerStats returned empty dataframe for season={season}. "
            f"Try a different season string like '2024-25' or '2025-26'."
        )

    players = df[["PLAYER_ID", "PLAYER_NAME"]].dropna().reset_index(drop=True)
    print(f"[INFO] Found {len(players)} players for season={season}", flush=True)
    return players

def get_all_players_stats(season: str, sleep_range=(0.25, 0.6)) -> pd.DataFrame:
    all_players = get_players_who_played(season)

    all_players_stats = []
    total = len(all_players)

    print("[INFO] Starting per-player game log fetch...", flush=True)

    for i, row in all_players.iterrows():
        player_id = int(row["PLAYER_ID"])
        player_name = row["PLAYER_NAME"]

        # This is the print you were expecting
        print(f"[{i+1}/{total}] {player_name}", flush=True)

        log = safe_request(
            lambda: playergamelog.PlayerGameLog(
                player_id=player_id, season=season, headers=CUSTOM_HEADERS, timeout=60
            ),
            label=f"PlayerGameLog(player_id={player_id}, season={season})",
        )
        if log is None:
            continue

        df = log.get_data_frames()[0]
        if not df.empty:
            stats_columns = [
                "GAME_DATE", "MATCHUP", "MIN", "FGM", "FGA", "FG_PCT",
                "FG3M", "FG3A", "FG3_PCT", "FTM", "FTA", "FT_PCT",
                "OREB", "DREB", "REB", "AST", "STL", "BLK",
                "TOV", "PF", "PTS",
            ]
            existing = [c for c in stats_columns if c in df.columns]
            df = df[existing].copy()
            df["PLAYER"] = player_name
            all_players_stats.append(df)

        time.sleep(random.uniform(*sleep_range))

    if all_players_stats:
        out = pd.concat(all_players_stats, ignore_index=True)
        print(f"[INFO] Collected {len(out)} total player-game rows", flush=True)
        return out

    print("[ERROR] No game logs collected (likely blocked/rate-limited).", flush=True)
    return pd.DataFrame()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--season",
        default="2025-26",
        help="NBA season string for API calls, e.g. '2025-26'."
    )
    args = parser.parse_args()

    season = args.season

    # Force output filename exactly how you want
    out_path = "training_data-2025.xlsx"

    print(f"[INFO] Using season={season} (API), output={out_path}", flush=True)

    df = get_all_players_stats(season=season)

    if df.empty:
        print("[ERROR] No data collected. Try rerunning later or increase sleep_range.", flush=True)
        sys.exit(1)

    df.to_excel(out_path, index=False)
    print(f"[OK] Saved {len(df)} rows to {out_path}", flush=True)

if __name__ == "__main__":
    main()
